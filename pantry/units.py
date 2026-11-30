"""Unit conversion for shopping-list subtraction.

Inventory quantities (e.g. "8 each" eggs, "0.5 kg" chicken) must be compared
against recipe needs in grams. Countable ("each") items are estimated with a
small, documented table; unknown units stay unknown (None) and Pantry then
keeps the full need on the list instead of guessing.
"""
from __future__ import annotations

from pantry.matching import ALIASES, canonical_of, normalize_name

# volume/mass units -> grams per 1 unit (density of water for liquids)
UNIT_FACTORS = {
    "g": 1.0, "gram": 1.0, "grams": 1.0, "gr": 1.0,
    "kg": 1000.0, "kilogram": 1000.0, "kilograms": 1000.0,
    "ml": 1.0, "milliliter": 1.0, "milliliters": 1.0,
    "l": 1000.0, "liter": 1000.0, "liters": 1000.0,
    "litre": 1000.0, "litres": 1000.0,
    # US mass units
    "oz": 28.3495, "ounce": 28.3495, "ounces": 28.3495,
    "lb": 453.592, "lbs": 453.592, "pound": 453.592, "pounds": 453.592,
    # US volume units (density of water, like ml above)
    "fl oz": 29.5735, "fl. oz": 29.5735, "floz": 29.5735,
    "cup": 236.588, "cups": 236.588, "c": 236.588,
    "tbsp": 14.7868, "tablespoon": 14.7868, "tablespoons": 14.7868,
    "tsp": 4.92892, "teaspoon": 4.92892, "teaspoons": 4.92892,
    "pt": 473.176, "pint": 473.176, "pints": 473.176,
    "qt": 946.353, "quart": 946.353, "quarts": 946.353,
    "gal": 3785.41, "gallon": 3785.41, "gallons": 3785.41,
}

# "a dozen eggs" = 12 single items
DOZEN_UNITS = {"dozen", "dz", "doz"}

# typical grams per single item (countable units) — documented estimates
EACH_GRAMS = {
    "egg": 50, "onion": 150, "potato": 180, "carrot": 60, "tomato": 120,
    "apple": 150, "banana": 120, "lemon": 60, "lime": 45, "garlic": 5,
    "chicken breast": 180, "chicken thigh": 120, "bell pepper": 150,
    "zucchini": 200, "cucumber": 250, "orange": 150, "shallot": 40,
    "scallion": 15, "strawberry": 12, "peach": 150, "avocado": 200,
    "pear": 170, "mushroom": 20, "pepper": 150,
    "tortilla": 45, "flour tortilla": 45, "corn tortilla": 25,
}


# typical grams per bunch — documented estimates
BUNCH_GRAMS = {
    "green onion": 100, "scallion": 100, "cilantro": 60, "parsley": 60,
    "basil": 30, "mint": 30, "dill": 30, "kale": 250, "spinach": 300,
    "baby spinach": 300, "asparagus": 450, "radish": 200, "carrot": 450,
    "celery": 450, "chard": 300,
}

# unit spellings that mean "this many single items"
COUNT_UNITS = {
    "", "each", "ea", "piece", "pieces", "pc", "pcs", "whole", "item",
    "items", "count", "ct", "unit", "units", "x", "large", "medium", "small",
}
BUNCH_UNITS = {"bunch", "bunches", "bn"}


def _lookup(name: str, table: dict) -> float | None:
    """Per-item grams: the name, its alias canonical and synonyms, then its
    head noun ("yellow onion" -> "onion")."""
    key = normalize_name(name)
    candidates = [key]
    canonical = canonical_of(name)
    if canonical:
        candidates.append(canonical)
        for raw_canonical, synonyms in ALIASES.items():
            if normalize_name(raw_canonical) == canonical:
                candidates += [normalize_name(s) for s in synonyms]
    candidates.append(key.split(" ")[-1])
    for cand in candidates:
        if cand in table:
            return table[cand]
    return None


def _each_grams_for(name: str) -> float | None:
    return _lookup(name, EACH_GRAMS)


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
    unit = " ".join((unit or "").strip().lower().split())
    if unit in UNIT_FACTORS:
        return qty * UNIT_FACTORS[unit]
    if unit in DOZEN_UNITS:
        qty *= 12
        unit = "each"
    if unit in COUNT_UNITS:
        per = _each_grams_for(name)
        if per is not None:
            return qty * per
    if unit in BUNCH_UNITS:
        per = _lookup(name, BUNCH_GRAMS)
        if per is not None:
            return qty * per
    return None


# -- store package sizes (Kroger "size" strings) -------------------------------

# grams per unit for package labels; fluid units use the density of water
PACKAGE_FACTORS = {
    "g": 1.0, "gram": 1.0, "grams": 1.0,
    "kg": 1000.0,
    "mg": 0.001,
    "oz": 28.3495, "ounce": 28.3495, "ounces": 28.3495,
    "fl oz": 29.5735, "fl. oz": 29.5735, "floz": 29.5735,
    "lb": 453.592, "lbs": 453.592, "pound": 453.592, "pounds": 453.592,
    "ml": 1.0, "l": 1000.0, "lt": 1000.0, "liter": 1000.0, "litre": 1000.0,
    "gal": 3785.41, "gallon": 3785.41,
    "qt": 946.353, "quart": 946.353,
    "pt": 473.176, "pint": 473.176,
}

_SIZE_RE = None


_COUNT_RE = None


def _count_package_grams(text: str, name) -> float | None:
    """'12 ct' eggs -> 12 x 50 g. Needs the ingredient to know item weight."""
    import re

    global _COUNT_RE
    if not name:
        return None
    if _COUNT_RE is None:
        _COUNT_RE = re.compile(
            r"(\d+(?:\.\d+)?)\s*(ct|count|pk|pack|ea|each|dozen|dz)\b",
            re.IGNORECASE)
    match = _COUNT_RE.search(text)
    if not match:
        return None
    count = float(match.group(1))
    if match.group(2).lower() in ("dozen", "dz"):
        count *= 12
    per = _each_grams_for(name)
    return count * per if per and count > 0 else None



def package_grams(size, size_unit=None, name=None) -> float | None:
    """Grams in a store package from a label like '16 oz', '1/2 gal',
    '2 lb', '32 fl oz' or ('500', 'g'). Counts ('12 ct', '1 dozen') use
    the ingredient's typical item weight when `name` is given. Anything
    unrecognised returns None (callers then use the whole package price)."""
    import re

    global _SIZE_RE
    if _SIZE_RE is None:
        units = sorted(PACKAGE_FACTORS, key=len, reverse=True)
        pattern = "|".join(re.escape(u) for u in units)
        _SIZE_RE = re.compile(
            r"(\d+(?:\.\d+)?(?:\s*/\s*\d+)?)\s*(" + pattern + r")\b",
            re.IGNORECASE)
    text = f"{size or ''} {size_unit or ''}".strip().lower()
    if not text:
        return None
    match = _SIZE_RE.search(text)
    if not match:
        return _count_package_grams(text, name)
    qty_txt, unit = match.group(1).replace(" ", ""), match.group(2).lower()
    try:
        if "/" in qty_txt:
            num, den = qty_txt.split("/")
            qty = float(num) / float(den)
        else:
            qty = float(qty_txt)
    except (ValueError, ZeroDivisionError):
        return None
    grams = qty * PACKAGE_FACTORS[unit]
    return grams if grams > 0 else None


def prorated_cost(package_price: float, grams_used: float,
                  size=None, size_unit=None, name=None) -> float:
    """Cost of the share of a package a recipe uses.

    price x (grams used / package grams). Unknown package size -> the full
    package price (an estimate that never understates the cost)."""
    import math

    price = float(package_price or 0.0)
    pkg = package_grams(size, size_unit, name)
    if (not pkg or not grams_used or not math.isfinite(grams_used)
            or grams_used <= 0):
        return price
    return price * (grams_used / pkg)
