"""Budget: per-ingredient prices, cheaper-swap proposals, re-verification.

Budget limits are already enforced inside verify_recipe (price check). This
module adds the "over budget? here are cheaper swaps" flow: the LLM proposes
swaps for the most expensive ingredients, and Pantry re-verifies EVERY
proposal against macros (within tolerance) and price (actual Kroger prices,
must actually be cheaper). Only proposals that pass both are offered.
"""
from __future__ import annotations

import copy

from pantry.cook import RECIPE_SCHEMA
from pantry.verify import verify_recipe

SWAPS_SCHEMA = {
    "type": "object",
    "properties": {
        "swaps": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "ingredient": {"type": "string"},
                    "replacement": {"type": "string"},
                    "reason": {"type": "string"},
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
    "common supermarket alternatives that fill the same role (e.g. chicken "
    "thighs for chicken breast, frozen for fresh, store-brand phrasing). "
    "Return JSON: {swaps: [{ingredient, replacement, reason}]}. Only "
    "ingredients from the recipe may appear as 'ingredient'."
)


class BudgetError(RuntimeError):
    pass


def ingredient_prices(clients, recipe: dict, location_id=None) -> list[dict]:
    """Per-ingredient Kroger prices; staples/unpriced items get price None."""
    staple_names = set(clients.db_staples) if hasattr(clients, "db_staples") else set()
    rows = []
    for ing in recipe.get("ingredients", []):
        name = str(ing.get("name", "")).strip()
        try:
            best = clients.kroger.best_price(name, location_id=location_id)
            rows.append({"name": name, "price": float(best["price"] or 0.0),
                         "description": best.get("description")})
        except Exception:
            rows.append({"name": name, "price": None, "description": None})
    return rows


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
) -> list[dict]:
    """LLM-proposed cheaper swaps, each re-verified (macros + price).

    Only swaps that (a) pass ALL verification checks with the current macro
    targets and (b) are actually cheaper at the user's store are returned.
    """
    inventory = [i["name"] for i in db.list_items()]
    staples = db.get_staples()
    prices = ingredient_prices(clients, recipe, location_id)
    priced = [p for p in prices if p["price"] is not None]
    expensive = sorted(priced, key=lambda p: p["price"], reverse=True)[:top_n]
    prompt = (
        SWAPS_PROMPT
        + f"\nRecipe: {recipe}\nPrices: "
        + "; ".join(f"{p['name']}=${p['price']:.2f}" for p in priced)
    )
    data = clients.qwen.chat_json(
        [{"role": "user", "content": prompt}],
        schema=SWAPS_SCHEMA, temperature=0.0,
    )
    old_total = sum(p["price"] or 0 for p in prices)
    results = []
    for swap in data.get("swaps", []):
        ingredient = str(swap.get("ingredient", "")).strip()
        replacement = str(swap.get("replacement", "")).strip()
        price_row = next((p for p in prices if p["name"] == ingredient), None)
        if price_row is None or not replacement:
            continue
        candidate = apply_swap(recipe, ingredient, replacement)
        # every candidate ingredient counts as "available" — this is a
        # purchase proposal, so the checks that matter are macros + price
        all_names = {i["name"] for i in candidate.get("ingredients", [])}
        report = verify_recipe(
            candidate,
            inventory=sorted(set(inventory) | all_names),
            staples=staples,
            usda_client=clients.usda,
            kroger_client=clients.kroger,
            embeddings=getattr(clients, "embeddings", None),
            macro_targets=macro_targets,
            budget=None,  # per-swap saving measured separately below
            location_id=location_id,
        )
        new_price = report.cost_total
        savings = None
        if new_price is not None:
            savings = old_total - new_price
        results.append({
            "ingredient": ingredient,
            "replacement": replacement,
            "reason": swap.get("reason", ""),
            "old_price": price_row["price"],
            "new_total_price": new_price,
            "savings": savings if savings is not None and savings > 0.001 else 0.0,
            "verified": report.passed,
            "errors": report.errors,
        })
    return [r for r in results if r["verified"] and r["savings"] > 0.001]
