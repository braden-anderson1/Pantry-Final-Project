"""Diet rules and allergies: hard constraints on every generated recipe.

Stored in SQLite settings as {"rules": [...], "avoid": [...]}. The model is
told the rules, and every recipe is checked against them by ingredient name
(a deterministic word match — no model involved). A recipe that breaks a
rule fails a "diet" verification check and is regenerated, so it can never
be shown as VERIFIED.

The keyword lists are deliberately conservative for allergies: a false
alarm costs one regeneration, a miss could hurt someone. Users should still
read labels — the app only sees ingredient names.
"""
from __future__ import annotations

import re

from pantry.matching import normalize_name

_MEAT = ["beef", "steak", "chicken", "pork", "bacon", "ham", "turkey",
         "sausage", "lamb", "veal", "venison", "duck", "goose", "salami",
         "pepperoni", "prosciutto", "chorizo", "hot dog", "meatball",
         "meat", "brisket", "jerky", "gelatin", "lard"]
_FISH = ["fish", "salmon", "tuna", "cod", "tilapia", "trout", "halibut",
         "sardine", "anchovy", "mackerel", "catfish", "mahi", "pollock"]
_SHELLFISH = ["shrimp", "prawn", "crab", "lobster", "scallop", "clam",
              "mussel", "oyster", "crawfish", "crayfish", "squid",
              "calamari", "octopus"]
_DAIRY = ["milk", "cheese", "cheddar", "mozzarella", "parmesan", "feta",
          "ricotta", "butter", "cream", "yogurt", "yoghurt", "whey", "ghee",
          "half and half", "kefir", "custard", "ice cream", "casein",
          "brie", "gouda", "provolone", "queso"]
_EGG = ["egg", "mayonnaise", "mayo", "meringue", "aioli"]
_GLUTEN = ["wheat", "flour", "bread", "pasta", "spaghetti", "noodle",
           "macaroni", "tortilla", "barley", "rye", "couscous", "bulgur",
           "semolina", "soy sauce", "cracker", "breadcrumb", "panko",
           "bun", "bagel", "pita", "croissant", "cereal", "beer", "seitan",
           "farro", "orzo", "biscuit", "cake", "cookie", "dumpling"]
_NUTS = ["peanut", "almond", "cashew", "walnut", "pecan", "pistachio",
         "hazelnut", "macadamia", "brazil nut", "pine nut", "nut",
         "praline", "marzipan", "nutella"]

# name fragments that look like a forbidden word but are fine
_SAFE = {
    "dairy-free": ["coconut milk", "almond milk", "oat milk", "soy milk",
                   "rice milk", "cashew milk", "peanut butter",
                   "almond butter", "cocoa butter", "apple butter",
                   "butternut", "butter bean", "cream of tartar",
                   "coconut cream", "dairy-free", "vegan"],
    "egg-free": ["eggplant", "egg-free", "vegan mayo"],
    "gluten-free": ["rice flour", "almond flour", "coconut flour",
                    "corn flour", "cornflour", "corn tortilla",
                    "rice noodle", "gluten-free", "gluten free",
                    "buckwheat", "rice cracker", "tamari", "chickpea flour"],
    "nut-free": ["nutmeg", "butternut", "coconut", "water chestnut",
                 "donut", "doughnut", "nutritional yeast"],
    "vegetarian": ["veggie burger", "plant-based", "beyond meat",
                   "impossible", "meatless", "vegan", "eggplant"],
}
_SAFE["vegan"] = (_SAFE["vegetarian"] + _SAFE["dairy-free"]
                  + _SAFE["egg-free"])
_SAFE["pescatarian"] = _SAFE["vegetarian"]

DIET_RULES: dict[str, list[str]] = {
    "vegetarian": _MEAT + _FISH + _SHELLFISH,
    "vegan": _MEAT + _FISH + _SHELLFISH + _DAIRY + _EGG + ["honey"],
    "pescatarian": _MEAT,
    "dairy-free": _DAIRY,
    "gluten-free": _GLUTEN,
    "nut-free": _NUTS,
    "egg-free": _EGG,
    "shellfish-free": _SHELLFISH,
}
RULE_CHOICES = list(DIET_RULES)


def _has_word(text: str, word: str) -> bool:
    """Whole-word match, allowing plurals ("eggs", "peaches")."""
    pattern = r"(?<![a-z])" + re.escape(word) + r"(?:s|es)?(?![a-z])"
    return re.search(pattern, text) is not None


def _strip_safe(text: str, rule: str) -> str:
    for safe in _SAFE.get(rule, []):
        text = text.replace(safe, " ")
    return text


def clean_diet(diet: dict | None) -> dict:
    """{"rules": [known rules], "avoid": [lowercase terms]}."""
    diet = diet or {}
    rules = [r for r in (diet.get("rules") or []) if r in DIET_RULES]
    avoid = []
    for term in diet.get("avoid") or []:
        term = " ".join(str(term).lower().split())
        if term and term not in avoid:
            avoid.append(term)
    return {"rules": rules, "avoid": avoid}


def parse_avoid(text: str | None) -> list[str]:
    """'peanuts, cilantro;  mushrooms' -> ['peanuts', 'cilantro', 'mushrooms']."""
    return clean_diet({"avoid": re.split(r"[,;\n]", text or "")})["avoid"]


def is_active(diet: dict | None) -> bool:
    d = clean_diet(diet)
    return bool(d["rules"] or d["avoid"])


def describe(diet: dict | None) -> str:
    d = clean_diet(diet)
    parts = list(d["rules"])
    if d["avoid"]:
        parts.append("never " + ", ".join(d["avoid"]))
    return "; ".join(parts)


def prompt_lines(diet: dict | None) -> list[str]:
    d = clean_diet(diet)
    lines = []
    if d["rules"]:
        lines.append("DIET RULES (never break these): the recipe must be "
                     + ", ".join(d["rules"]) + ".")
    if d["avoid"]:
        lines.append("ALLERGIES / NEVER USE (not even a little): "
                     + ", ".join(d["avoid"]) + ".")
    return lines


def violations(ingredient_names, diet: dict | None) -> list[str]:
    """One message per (ingredient, rule) the recipe breaks."""
    d = clean_diet(diet)
    out = []
    for raw in ingredient_names:
        raw_text = " ".join(str(raw or "").lower().split())
        if not raw_text:
            continue
        # check the raw text AND the normalized name ("Large Eggs" -> egg)
        texts = {raw_text, normalize_name(raw)}
        for rule in d["rules"]:
            hit = next((w for w in DIET_RULES[rule]
                        for t in texts if _has_word(_strip_safe(t, rule), w)),
                       None)
            if hit:
                out.append(f"'{raw}' breaks your {rule} rule ({hit})")
        for term in d["avoid"]:
            stem = term[:-1] if term.endswith("s") and len(term) > 3 else term
            if any(_has_word(t, stem) or _has_word(t, term) for t in texts):
                out.append(f"'{raw}' is on your never-use list ({term})")
    return out


def recipe_violations(recipe: dict, diet: dict | None) -> list[str]:
    return violations(
        [i.get("name", "") for i in (recipe or {}).get("ingredients", [])],
        diet)


def check_report(report, recipe: dict, diet: dict | None):
    """Add the 'diet' check to a VerifyReport (failed -> regenerated)."""
    from pantry.verify import CheckResult

    if not is_active(diet):
        return report
    bad = recipe_violations(recipe, diet)
    if not bad:
        report.checks["diet"] = CheckResult("ok", [describe(diet)])
        return report
    report.checks["diet"] = CheckResult("failed", bad)
    report.errors = [*report.errors, *bad]
    report.passed = False
    return report
