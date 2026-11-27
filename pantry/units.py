"""Unit conversion for shopping-list subtraction.

Inventory quantities (e.g. "8 each" eggs, "0.5 kg" chicken) must be compared
against recipe needs in grams. Countable ("each") items are estimated with a
small, documented table; unknown units stay unknown (None) and Pantry then
keeps the full need on the list instead of guessing.
"""
from __future__ import annotations

from pantry.matching import ALIASES, normalize_name

# volume/mass units -> grams per 1 unit (density of water for liquids)
UNIT_FACTORS = {
    "g": 1.0, "gram": 1.0, "grams": 1.0, "gr": 1.0,
    "kg": 1000.0, "kilogram": 1000.0, "kilograms": 1000.0,
    "ml": 1.0, "milliliter": 1.0, "milliliters": 1.0,
    "l": 1000.0, "liter": 1000.0, "liters": 1000.0,
    "litre": 1000.0, "litres": 1000.0,
}

# typical grams per single item (countable units) — documented estimates
EACH_GRAMS = {
    "egg": 50, "onion": 150, "potato": 180, "carrot": 60, "tomato": 120,
    "apple": 150, "banana": 120, "lemon": 60, "lime": 45, "garlic": 5,
    "chicken breast": 180, "chicken thigh": 120, "bell pepper": 150,
    "zucchini": 200, "cucumber": 250, "orange": 150, "shallot": 40,
    "scallion": 15, "strawberry": 12, "peach": 150, "avocado": 200,
    "pear": 170, "mushroom": 20, "pepper": 150,
}


def _each_grams_for(name: str) -> float | None:
    key = normalize_name(name)
    if key in EACH_GRAMS:
        return EACH_GRAMS[key]
    for canonical, synonyms in ALIASES.items():
        if key == normalize_name(canonical) or key in {
                normalize_name(s) for s in synonyms}:
            base = normalize_name(canonical)
            return EACH_GRAMS.get(base)
    return None


def to_grams(name: str, quantity, unit: str | None) -> float | None:
    """Estimate grams for an inventory quantity; None when unknowable."""
    if quantity in (None, ""):
        return None
    try:
        qty = float(quantity)
    except (TypeError, ValueError):
        return None
    if qty < 0:
        return None
    unit = (unit or "").strip().lower()
    if unit in UNIT_FACTORS:
        return qty * UNIT_FACTORS[unit]
    if unit in ("each", "piece", "pieces", "whole", "item", "items", ""):
        per = _each_grams_for(name)
        if per is not None:
            return qty * per
    return None
