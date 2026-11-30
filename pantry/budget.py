"""Budget: per-ingredient prices, cheaper-swap proposals, re-verification.

Budget limits are already enforced inside verify_recipe (price check). This
module adds the "over budget? here are cheaper swaps" flow: the LLM proposes
swaps for the most expensive ingredients, and Pantry re-verifies EVERY
proposal against macros and price (actual Kroger prices, must actually be
cheaper). Only proposals that pass both are offered.

"Keep the macros intact": when the user has no macro targets set, each swap
is held to the ORIGINAL recipe's per-serving macros (15% tolerance), so a
cheaper swap can never quietly gut the protein.
"""
from __future__ import annotations

import copy

from pantry.verify import verify_recipe


class SwapsUnavailable(RuntimeError):
    """Prices can't be checked (no Kroger key / no store), so no swap can be
    verified as cheaper. Distinct from "no cheaper swap exists"."""

SWAPS_SCHEMA = {
    "type": "object",
    "properties": {
        "swaps": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "ingredient": {"type": "string"},
                    # null = "nothing fits" (the model does this live)
                    "replacement": {"type": ["string", "null"]},
                    "reason": {"type": ["string", "null"]},
                },
                "required": ["ingredient", "replacement", "reason"],
            },
        }
    },
    "required": ["swaps"],
}

SWAPS_PROMPT = (
    "Here is a recipe and what each ingredient costs at the user's store. "
    "Suggest cheaper swaps for up to 3 of the most expensive ingredients — "
    "common supermarket alternatives that fill the same role and have a "
    "similar nutrition profile (e.g. chicken thighs for chicken breast, "
    "frozen for fresh). Return JSON: {swaps: [{ingredient, replacement, "
    "reason}]}. Only ingredients from the recipe may appear as 'ingredient'."
)

KEEP_MACROS_TOLERANCE_PCT = 15.0


class BudgetError(RuntimeError):
    pass


def ingredient_prices(clients, recipe: dict, location_id=None,
                      staples: list[str] | None = None) -> list[dict]:
    """Per-ingredient Kroger prices; staples/unpriced items get price None.

    Staples are skipped exactly like verify_recipe skips them, so totals
    built from these rows are comparable with VerifyReport.cost_total.
    """
    from pantry.matching import match_all

    if staples is None:
        staples = sorted(getattr(clients, "db_staples", None) or [])
    names = [str(i.get("name", "")).strip()
             for i in recipe.get("ingredients", [])]
    staple_hits: set[str] = set()
    if staples and names:
        staple_hits = {n for n, r in zip(names, match_all(names, [], staples))
                       if r.matched}
    rows = []
    for name in names:
        if name in staple_hits:
            rows.append({"name": name, "price": None, "description": "staple"})
            continue
        try:
            best = clients.kroger.best_price(name, location_id=location_id)
            rows.append({"name": name, "price": float(best["price"] or 0.0),
                         "description": best.get("description")})
        except Exception:
            rows.append({"name": name, "price": None, "description": None})
    return rows


def macros_kept_targets(report,
                        tolerance_pct: float = KEEP_MACROS_TOLERANCE_PCT
                        ) -> dict | None:
    """Macro targets pinned to a recipe's own per-serving macros."""
    per_serving = (getattr(report, "macros", None) or {}).get("per_serving")
    if not per_serving:
        return None
    targets = {k: round(float(v), 1) for k, v in per_serving.items()
               if v is not None and float(v) >= 1.0}
    if not targets:
        return None
    targets["tolerance_pct"] = float(tolerance_pct)
    return targets


def apply_swap(recipe: dict, ingredient: str, replacement: str,
               grams: float | None = None) -> dict:
    """Mechanical swap: replace one ingredient's name (same grams)."""
    new_recipe = copy.deepcopy(recipe)
    for ing in new_recipe.get("ingredients", []):
        if str(ing.get("name", "")).strip() == ingredient:
            ing["name"] = replacement
            if grams is not None:
                ing["quantity_g"] = float(grams)
            break
    return new_recipe


def cheaper_swaps(
    clients,
    db,
    recipe: dict,
    *,
    location_id: str | None = None,
    macro_targets: dict | None = None,
    top_n: int = 3,
    rejected: list | None = None,
) -> list[dict]:
    """LLM-proposed cheaper swaps, each re-verified (macros + price).

    Only swaps that (a) pass ALL verification checks — against the user's
    macro targets, or the original recipe's macros when none are set — and
    (b) are actually cheaper at the user's store are returned.

    Pass a list as `rejected` to receive the proposals that were checked
    but failed (with "why"), so the UI can show its work.
    """
    inventory = [i["name"] for i in db.list_items()]
    staples = db.get_staples()

    def _check(candidate, targets):
        # A swap is a purchase proposal: items missing from the inventory
        # are "to buy", not failures; macros + price are what must hold.
        return verify_recipe(
            candidate,
            inventory=inventory,
            staples=staples,
            usda_client=clients.usda,
            kroger_client=clients.kroger,
            embeddings=getattr(clients, "embeddings", None),
            macro_targets=targets,
            budget=None,  # saving is measured against the original below
            location_id=location_id,
            allow_to_buy=True,
        )

    # Price the ORIGINAL through the same path as every candidate so the
    # saving compares like with like (same staples rule, same pro-rating).
    original = _check(recipe, None)
    price_check = original.checks.get("price")
    if price_check is not None and price_check.status == "unavailable":
        raise SwapsUnavailable(" ".join(price_check.detail)
                               or "prices are unavailable")
    old_total = original.cost_total
    if old_total is None:
        return []  # prices unavailable: no honest saving can be computed
    keep_macros = macro_targets or macros_kept_targets(original)

    prices = ingredient_prices(clients, recipe, location_id, staples=staples)
    priced = [p for p in prices if p["price"] is not None]
    expensive = sorted(priced, key=lambda p: p["price"], reverse=True)[:top_n]
    if not expensive:
        return []
    prompt = (
        SWAPS_PROMPT
        + f"\nRecipe: {recipe}\nPrices (most expensive first): "
        + "; ".join(f"{p['name']}=${p['price']:.2f}" for p in expensive)
    )
    data = clients.qwen.chat_json(
        [{"role": "user", "content": prompt}],
        schema=SWAPS_SCHEMA, temperature=0.0,
    )
    results = []
    for swap in data.get("swaps", []):
        ingredient = str(swap.get("ingredient", "")).strip()
        replacement = str(swap.get("replacement") or "").strip()
        price_row = next((p for p in prices if p["name"] == ingredient), None)
        if price_row is None or not replacement or replacement == ingredient:
            continue
        candidate = apply_swap(recipe, ingredient, replacement)
        report = _check(candidate, keep_macros)
        if hasattr(db, "get_diet"):
            from pantry.diet import check_report
            report = check_report(report, candidate, db.get_diet())
        new_price = report.cost_total
        savings = None
        if new_price is not None:
            savings = old_total - new_price
        results.append({
            "ingredient": ingredient,
            "replacement": replacement,
            "reason": swap.get("reason") or "",
            "old_price": price_row["price"],
            "new_total_price": new_price,
            "savings": savings if savings is not None and savings > 0.001 else 0.0,
            "verified": report.passed,
            "errors": report.errors,
        })
    if rejected is not None:
        for r in results:
            if r["verified"] and r["savings"] > 0.001:
                continue
            if not r["verified"]:
                why = "; ".join(r["errors"][:2]) or "did not pass verification"
            elif r["new_total_price"] is None:
                why = "price unavailable"
            else:
                why = (f"not cheaper (${r['new_total_price']:.2f} vs "
                       f"${old_total:.2f} now)")
            rejected.append({**r, "why": why})
    return [r for r in results if r["verified"] and r["savings"] > 0.001]
