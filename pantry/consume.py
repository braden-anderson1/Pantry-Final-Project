"""'I cooked this': subtract a recipe's ingredients from the inventory.

Recipe amounts are grams; inventory rows keep the user's own units
("12 count" eggs, "2 lb" ground beef, "1 bunch" green onions). Each row is
converted with the same unit table the shopping list uses, reduced, and
written back in its own unit. Rows that run out are removed. Staples are
never touched (they are always available by definition). Rows whose amount
can't be converted ("1 jar") are left alone and reported, never guessed.
"""
from __future__ import annotations

import math

from pantry.matching import match_all
from pantry.text import md_escape
from pantry.units import to_grams

# below this share of the original row (or 1 g) a row counts as used up
EMPTY_FRACTION = 0.02


def _fmt_qty(qty: float) -> str:
    return f"{qty:.2f}".rstrip("0").rstrip(".") if qty % 1 else f"{qty:.0f}"


def recipe_usage(recipe: dict, inventory_names, staples) -> dict[str, float]:
    """Grams the recipe uses per inventory item name (staples excluded)."""
    ingredients = (recipe or {}).get("ingredients", [])
    names = [str(i.get("name", "")) for i in ingredients]
    results = match_all(names, list(inventory_names), list(staples))
    staple_set = set(staples)
    used: dict[str, float] = {}
    for ing, result in zip(ingredients, results):
        if not result.matched or result.matched_name in staple_set:
            continue
        try:
            grams = float(ing.get("quantity_g") or 0)
        except (TypeError, ValueError):
            continue
        if math.isfinite(grams) and grams > 0:
            used[result.matched_name] = used.get(result.matched_name, 0.0) + grams
    return used


def plan_deduction(recipe: dict, items: list[dict], staples) -> dict:
    """What cooking `recipe` does to `items` — computed, not applied.

    Returns {"updates": [(item_id, new_quantity)], "deletes": [item_id],
    "lines": [human summary], "skipped": [names with unknown amounts]}.
    Rows with the soonest days_left are used first (eat what spoils first).
    """
    inventory_names = sorted({i["name"] for i in items})
    used = recipe_usage(recipe, inventory_names, staples)
    updates, deletes, lines, skipped = [], [], [], []
    for name, need in used.items():
        rows = [i for i in items if i["name"] == name]
        rows.sort(key=lambda r: (r.get("days_left") is None,
                                 r.get("days_left") or 0, r.get("id") or 0))
        remaining = need
        changed = []
        for row in rows:
            if remaining <= 0:
                break
            per_unit = to_grams(name, 1, row.get("unit"))
            have = to_grams(name, row.get("quantity"), row.get("unit"))
            if not per_unit or have is None:
                skipped.append(name)
                continue
            take = min(have, remaining)
            remaining -= take
            left_g = have - take
            if left_g <= max(1.0, have * EMPTY_FRACTION):
                deletes.append(row["id"])
                changed.append(f"used up {_fmt_qty(row['quantity'])} "
                               f"{row.get('unit') or ''}".rstrip())
            else:
                new_qty = round(left_g / per_unit, 2)
                updates.append((row["id"], new_qty))
                unit = row.get("unit") or ""
                changed.append(f"{_fmt_qty(row['quantity'])} → "
                               f"{_fmt_qty(new_qty)} {unit}".rstrip())
        if changed:
            short = (f" (recipe wanted {need:.0f} g, about "
                     f"{remaining:.0f} g more than you had)"
                     if remaining > 1 else "")
            lines.append(f"- **{md_escape(name)}**: {'; '.join(changed)}{short}")
    skipped = sorted(set(skipped))
    for name in skipped:
        lines.append(f"- **{md_escape(name)}**: amount unknown (unit can't be "
                     "converted) — update it by hand on the Inventory tab")
    return {"updates": updates, "deletes": deletes, "lines": lines,
            "skipped": skipped}


def cook_recipe(db, recipe: dict) -> dict:
    """Apply plan_deduction to the database. Returns the plan."""
    plan = plan_deduction(recipe, db.list_items(), db.get_staples())
    for item_id, qty in plan["updates"]:
        db.update_item(item_id, quantity=qty)
    for item_id in plan["deletes"]:
        db.delete_item(item_id)
    return plan
