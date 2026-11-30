"""Grocery planning: 1-7 days of recipes -> ONE shopping list.

Pipeline (pure logic, fully tested):
1. aggregate_needs  — total grams per ingredient across all recipes.
2. merge            — duplicate/alias names collapse into one line
                      (scallions + green onions -> one line).
3. subtract_inventory — what the confirmed inventory already covers is
                      removed (grams, using pantry.units); staples are
                      never listed.
4. group            — lines grouped by store section (produce, dairy,
                      meat, frozen, bakery, pantry, other). A keyword table
                      places common items; whatever it can't place is sent
                      to the LLM in ONE call (validated: only known
                      sections, every item kept; falls back to "other").
5. drop-check       — every aggregated need is either kept on the list or
                      explicitly covered by inventory; nothing vanishes.

All quantities are grams (recipes are generated with quantity_g by design),
so unit normalization is exact; pantry.units only estimates the *inventory*
side when its units are countable items.
"""
from __future__ import annotations

import math

from pantry.matching import canonical_of, match_all, normalize_name
from pantry.units import to_grams

FROZEN = {"frozen", "ice cream", "freezer"}
PRODUCE = {
    "onion", "potato", "carrot", "tomato", "lettuce", "spinach", "broccoli",
    "cauliflower", "pepper", "zucchini", "cucumber", "garlic", "ginger",
    "mushroom", "peas", "corn", "green bean", "eggplant", "celery",
    "scallion", "avocado", "apple", "banana", "orange", "lemon", "lime",
    "strawberry", "blueberry", "peach", "pear", "cilantro", "parsley",
    "basil", "mint", "herbs",
}
DAIRY = {"milk", "cheese", "yogurt", "butter", "cream", "egg", "mozzarella",
         "cheddar", "parmesan", "sour cream", "feta", "ricotta"}
MEAT = {"chicken", "beef", "pork", "turkey", "sausage", "bacon", "lamb",
        "salmon", "fish", "shrimp", "ground beef", "steak", "ham", "duck"}
BAKERY = {"bread", "bun", "baguette", "tortilla", "roll", "bagel", "pita",
          "croissant", "loaf"}
PANTRY = {
    "flour", "rice", "pasta", "oil", "sugar", "salt", "pepper", "spice",
    "canned", "beans", "oats", "sauce", "stock", "broth", "peanut", "nut",
    "honey", "syrup", "vinegar", "mustard", "ketchup", "mayonnaise",
    "baking", "cornstarch", "chickpea", "lentil", "noodle", "couscous",
    "quinoa", "cereal", "crackers", "chips", "jam", "soy", "coconut milk",
}


SECTIONS = ("produce", "dairy", "meat", "frozen", "bakery", "pantry", "other")

SECTIONS_SCHEMA = {
    "type": "object",
    "properties": {
        "sections": {
            "type": "object",
            "additionalProperties": {"type": "string"},
        }
    },
    "required": ["sections"],
}


def llm_sections(names: list[str], qwen) -> dict[str, str]:
    """Ask the LLM for the store section of items the keyword table could
    not place. Returns only valid {name: section} pairs; any failure -> {}."""
    if not names or qwen is None:
        return {}
    prompt = (
        "Assign each grocery item to ONE supermarket section from this list: "
        + ", ".join(SECTIONS) + ". Return JSON {\"sections\": {item: section}} "
        "with every item exactly as written.\nItems: " + "; ".join(names)
    )
    try:
        data = qwen.chat_json([{"role": "user", "content": prompt}],
                              schema=SECTIONS_SCHEMA, temperature=0.0)
    except Exception:
        return {}
    out = {}
    for name, section in (data.get("sections") or {}).items():
        section = str(section).strip().lower()
        if name in names and section in SECTIONS:
            out[name] = section
    return out


def section_for(name: str) -> str:
    """Store section for an ingredient name (rule-based, best effort)."""
    n = name.lower()
    if any(w in n for w in FROZEN):
        return "frozen"
    if any(w in n for w in PRODUCE):
        return "produce"
    if any(w in n for w in DAIRY):
        return "dairy"
    if any(w in n for w in MEAT):
        return "meat"
    if any(w in n for w in BAKERY):
        return "bakery"
    if any(w in n for w in PANTRY):
        return "pantry"
    return "other"


def aggregate_needs(recipes: list[dict]) -> dict:
    """Total grams per ingredient, with duplicate/alias names merged."""
    raw: dict[str, float] = {}
    for recipe in recipes:
        for ing in recipe.get("ingredients", []):
            name = str(ing.get("name", "")).strip()
            if not name:
                continue
            try:
                grams = float(ing.get("quantity_g") or 0)
            except (TypeError, ValueError):
                grams = 0.0
            raw[name] = raw.get(name, 0.0) + grams
    groups: dict[str, dict] = {}
    for name, grams in raw.items():
        key = canonical_of(name) or normalize_name(name)
        group = groups.setdefault(key, {"grams": 0.0, "names": set()})
        group["grams"] += grams
        group["names"].add(name)
    return groups


def subtract_inventory(needs: dict, inventory_items: list[dict],
                       staples: list[str], *, embeddings=None
                       ) -> tuple[dict, set]:
    """Remove what the inventory covers (grams); staples are never needed.

    Returns (kept_needs, covered_keys). Only positive, finite, convertible
    stock counts toward coverage; duplicate and alias rows are summed.
    Unusable stock keeps the FULL need with covered_by=None.
    """
    inventory_grams: dict[str, float] = {}
    for item in inventory_items:
        name = item["name"]
        key = canonical_of(name) or normalize_name(name)
        inventory_grams.setdefault(key, 0.0)
        grams = to_grams(name, item.get("quantity"), item.get("unit"))
        if grams is not None and math.isfinite(grams) and grams > 0:
            inventory_grams[key] += grams
    keys = list(needs)
    results = match_all(keys, list(inventory_grams), staples,
                        embeddings=embeddings)
    kept: dict = {}
    covered: set = set()
    for key, result in zip(keys, results):
        need = needs[key]
        if not result.matched or result.matched_name is None:
            kept[key] = {"grams": need["grams"], "names": need["names"]}
            continue
        if result.matched_name in staples:
            covered.add(key)  # covered by an always-available staple
            continue
        grams = inventory_grams[result.matched_name]
        if grams <= 0:
            kept[key] = {"grams": need["grams"], "names": need["names"],
                         "covered_by": None}
            continue
        covered.add(key)
        remaining = need["grams"] - grams
        if remaining > 1.0:  # >1 g still needed -> keep partial line
            kept[key] = {"grams": remaining, "names": need["names"],
                         "covered_by": grams}
    return kept, covered


def build_shopping_list(
    recipes: list[dict],
    inventory_items: list[dict],
    staples: list[str],
    *,
    embeddings=None,
    qwen=None,
) -> dict:
    """Full pipeline: merged needs -> subtracted -> grouped list + drop-check.

    The drop-check is a hard invariant: every aggregated need must appear in
    ``kept`` or ``covered`` — nothing may silently vanish.
    """
    needs = aggregate_needs(recipes)
    kept, covered = subtract_inventory(needs, inventory_items, staples,
                                       embeddings=embeddings)

    # drop-check
    for key in needs:
        assert key in kept or key in covered, (
            f"ingredient '{key}' was dropped from the shopping list"
        )

    placed = {key: section_for(key) for key in kept}
    unplaced = [k for k, sec in placed.items() if sec == "other"]
    placed.update(llm_sections(unplaced, qwen))
    sections: dict[str, list] = {}
    for key, need in kept.items():
        sections.setdefault(placed[key], []).append(need)

    lines = []
    for section in ("produce", "dairy", "meat", "frozen", "bakery",
                    "pantry", "other"):
        items = sections.get(section)
        if not items:
            continue
        lines.append(f"\n**{section.capitalize()}**")
        for need in sorted(items, key=lambda n: sorted(n["names"])[0]):
            grams = need["grams"]
            label = sorted(need["names"])[0]
            extra = (
                f" (need {grams + need['covered_by']:g} g, you have "
                f"{need['covered_by']:g} g)"
                if need.get("covered_by") else ""
            )
            lines.append(f"- {label} — {grams:g} g{extra}")
    return {
        "needs": needs,
        "kept": kept,
        "covered": covered,
        "sections": sections,
        "merged": len(needs),
        "list": lines,
    }
