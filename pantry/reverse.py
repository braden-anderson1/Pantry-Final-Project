"""Reverse Engineer: restaurant photo -> identified dish -> home recipe ->
inventory comparison (have / missing / to-buy).

Reverse-engineered recipes are NOT limited to the inventory (their whole
point is finding what to buy). The recipe is still verified for macros
(USDA) and price (Kroger); the inventory relation is reported as a
comparison, with missing items becoming the to-buy list.
"""
from __future__ import annotations

from pantry.cook import RECIPE_SCHEMA
from pantry.matching import match_all
from pantry.verify import VerifyReport, verify_recipe

RE_DISH_SCHEMA = {
    "type": "object",
    "properties": {
        "dish": {"type": "string"},
        "description": {"type": "string"},
    },
    "required": ["dish"],
}

IDENTIFY_PROMPT = (
    "Look at this photo of a restaurant dish. Identify it and describe it "
    "briefly for a home cook. Return JSON: {dish: \"dish name\", "
    "description: \"one short sentence about the dish\"}. No markdown."
)

RE_PROMPT_TEMPLATE = (
    "Write a home-cookable version of the dish \"{dish}\" ({description}). "
    "You MAY include ingredients the cook does not have yet — the missing "
    "ones become the shopping list. Requirements: every ingredient has a "
    "quantity in GRAMS as quantity_g (totals for the whole recipe, not per "
    "serving); servings is the number of servings; use common supermarket "
    "ingredients; cooking time under 60 minutes. JSON only: {{title, "
    "servings, ingredients: [{{name, quantity_g, note?}}], instructions: "
    "[strings]}}."
)


def identify_dish(clients, image_data_url: str) -> dict:
    """Vision step: name + describe the dish in the photo."""
    return clients.qwen.vision_json(
        [image_data_url], IDENTIFY_PROMPT,
        schema=RE_DISH_SCHEMA, temperature=0.0,
    )


def compare_to_inventory(recipe: dict, inventory: list[str], staples: list[str],
                         *, embeddings=None) -> dict:
    """Match every recipe ingredient against the inventory + staples.

    Returns {have: [ingredient rows], missing: [ingredient rows],
             have_names: set, missing_names: set, to_buy: same rows as missing}.
    """
    names = [str(i.get("name", "")).strip() for i in recipe.get("ingredients", [])]
    results = match_all(names, inventory, staples, embeddings=embeddings)
    have, missing = [], []
    for ing, result in zip(recipe.get("ingredients", []), results):
        row = {"name": ing["name"], "quantity_g": ing.get("quantity_g"),
               "matched_to": result.matched_name if result.matched else None}
        (have if result.matched else missing).append(row)
    return {
        "have": have,
        "missing": missing,
        "have_names": {r["name"] for r in have},
        "missing_names": {r["name"] for r in missing},
        "to_buy": missing,
    }


def to_buy_list(comparison: dict) -> str:
    if not comparison["missing"]:
        return "✅ Nothing missing — you have everything this recipe needs."
    lines = ["🛒 **To buy:**"]
    lines += [f"- {m['name']}" for m in comparison["missing"]]
    return "\n".join(lines)


def format_dish_markdown(dish: dict) -> str:
    name = dish.get("dish", "Dish")
    description = dish.get("description", "")
    return f"### {name}\n_{description}_" if description else f"### {name}"


def reverse_engineer(
    clients,
    db,
    image_data_url: str,
    *,
    attempts: int = 3,
    macro_targets: dict | None = None,
    budget: dict | None = None,
) -> dict:
    """Photo -> dish -> home recipe -> verified + compared to inventory.

    Returns {dish, recipe, comparison, report, errored}. ``report`` covers
    macros + price (inventory is a comparison, not a gate, here); an
    UNVERIFIED macro/price report is shown with its errors.
    """
    dish = identify_dish(clients, image_data_url)
    prompt = RE_PROMPT_TEMPLATE.format(
        dish=dish.get("dish", "the dish"),
        description=dish.get("description", ""),
    )
    inventory = [i["name"] for i in db.list_items()]
    staples = db.get_staples()
    recipe: dict = {}
    reports: list[VerifyReport] = []
    for _ in range(attempts):
        recipe = clients.qwen.chat_json(
            [{"role": "user", "content": prompt}],
            schema=RECIPE_SCHEMA, temperature=0.3,
        )
        # inventory check is informational here: pass with the union so only
        # macros/price decide VERIFIED; have/missing is reported separately.
        report = verify_recipe(
            recipe,
            inventory=sorted(set(inventory) | {i["name"] for i in recipe.get("ingredients", [])}),
            staples=staples,
            usda_client=clients.usda,
            kroger_client=clients.kroger,
            embeddings=getattr(clients, "embeddings", None),
            macro_targets=macro_targets,
            budget=budget,
            attempts=len(reports) + 1,
        )
        reports.append(report)
        if report.passed:
            break
        errors = "\n".join(f"- {e}" for e in report.errors)
        prompt += f"\n\nYour previous version failed verification: {errors}. Fix it."
    comparison = compare_to_inventory(
        recipe, inventory, staples,
        embeddings=getattr(clients, "embeddings", None),
    )
    return {
        "dish": dish,
        "recipe": recipe,
        "comparison": comparison,
        "report": reports[-1],
        "reports": reports,
    }
