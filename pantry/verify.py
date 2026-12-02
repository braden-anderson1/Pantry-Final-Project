"""The verification layer.

Every generated recipe passes through verify_recipe before it may be shown
as verified. Three checks:

- INVENTORY: every ingredient is in the confirmed inventory or the staples
  list (exact + aliases first, then Nemotron embeddings with a documented
  threshold).
- MACROS: computed from USDA per-100 g data x quantity in grams. If macro
  targets are set they must be within tolerance. No USDA data for an
  ingredient => the check fails with the ingredient named (no invented
  numbers). A missing USDA key marks the check "unavailable" instead.
- PRICE: every priced ingredient has a Kroger result; if a budget is set the
  total must respect it. Staples are always available and cost $0 (not
  looked up). A missing Kroger key marks the check "unavailable".

VERIFIED requires all three checks to be "ok". An unavailable check is not
a failed constraint, but it is incomplete verification and must be UNVERIFIED.

The report carries statuses, specific errors (fed back to the LLM for
regeneration), totals, and sources. Callers own the regenerate loop
(see Cook Now, Milestone 5) and must never show an unverified recipe as
verified.
"""
from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass, field

from pantry.clients.base import MissingKeyError
from pantry.clients.kroger import KrogerError
from pantry.clients.usda import USDAError, USDAMissingKeyError, clean_query
from pantry.matching import canonical_of, match_all, normalize_name
from pantry.units import prorated_cost, to_grams

MACRO_FIELDS = ("energy_kcal", "protein_g", "carbs_g", "fat_g")

# Slack on the "do you have enough?" check: count items (eggs, onions) are
# converted with typical weights, so allow a little over the estimate.
STOCK_SLACK = 1.10


def stock_grams(inventory_items) -> dict[str, float | None]:
    """Grams on hand per inventory name (duplicate rows summed).

    None means at least one row for that name has no convertible amount
    (blank quantity or a unit like "jar"), so the amount is unknown and is
    never guessed.
    """
    stock: dict[str, float | None] = {}
    for item in inventory_items or []:
        name = item["name"]
        grams = to_grams(name, item.get("quantity"), item.get("unit"))
        prev = stock.get(name, 0.0)
        stock[name] = None if grams is None or prev is None else prev + grams
    return stock


def _servings_or_none(value) -> int | None:
    try:
        n = int(value)
    except (TypeError, ValueError):
        return None
    return n if n > 0 else None


@dataclass
class CheckResult:
    status: str  # "ok" | "failed" | "unavailable"
    detail: list[str] = field(default_factory=list)


@dataclass
class VerifyReport:
    passed: bool
    checks: dict[str, CheckResult]
    errors: list[str]
    attempts: int
    macros: dict
    cost_total: float | None
    sources: list[str]
    # Out-of-pocket cost: full package prices for ingredients NOT already in
    # the inventory (what you'd actually pay at the store). None = unknown.
    cost_to_buy: float | None = None
    # Ingredients the recipe needs that are not in the inventory (only
    # allowed when verify_recipe(allow_to_buy=True), e.g. meal plans).
    to_buy: list[str] = field(default_factory=list)
    # Servings the recipe makes (for cost per serving).
    servings: int | None = None

    def summary(self) -> str:
        states = ", ".join(f"{k}={v.status}" for k, v in self.checks.items())
        verdict = "VERIFIED" if self.passed else "UNVERIFIED"
        return f"{verdict} [{states}] attempts={self.attempts}"


# Exact USDA SR Legacy entries for common ingredients (IDs checked against
# the live API). USDA's search ranks poorly for plain names: "white rice"
# returns puffed rice, "chicken breast" lunchmeat, "eggs" a 571 kcal branded
# product. Recipes give uncooked weights, so rice maps to raw rice unless
# the name says "cooked". Anything not listed falls back to search.
_RAW_RICE, _COOKED_RICE = 168877, 168878
COMMON_FDC_IDS = {
    "egg": 171287, "whole egg": 171287,
    "rice": _RAW_RICE, "white rice": _RAW_RICE, "jasmine rice": _RAW_RICE,
    "basmati rice": _RAW_RICE, "long grain rice": _RAW_RICE,
    "cooked rice": _COOKED_RICE, "cooked white rice": _COOKED_RICE,
    "cooked jasmine rice": _COOKED_RICE, "cooked basmati rice": _COOKED_RICE,
    "chicken breast": 171077, "chicken": 171077,
    "spinach": 168462, "baby spinach": 168462,
    "onion": 170000, "yellow onion": 170000, "white onion": 170000,
    "red onion": 170000,
    "green onion": 170005, "scallion": 170005, "spring onion": 170005,
    "cheddar": 173414, "cheddar cheese": 173414,
    "cooking oil": 172336, "vegetable oil": 172336, "canola oil": 172336,
    "oil": 172336, "olive oil": 171413,
    "salt": 173468, "soy sauce": 174277,
    "black pepper": 170931, "ground black pepper": 170931,
    "milk": 171265, "whole milk": 171265, "butter": 173410,
    "garlic": 169230, "ground beef": 174036,
    "flour tortilla": 175037, "tortilla": 175037,
    "flour": 169761, "all-purpose flour": 169761,
    "tomato": 170457, "carrot": 170393, "avocado": 171705, "banana": 173944,
    "corn": 169998, "pea": 170419, "green pea": 170419,
}


def common_fdc_id(name) -> int | None:
    """USDA FDC id for a common ingredient, or None to fall back to search.

    quantity_g is defined as the UNCOOKED weight (the recipe prompt says so),
    so plain names map to raw entries. Free-text notes are deliberately not
    read: live, "uncooked; cooked weight approx. 250 g" would trip a keyword
    check. Only an explicit "cooked ..." name selects a cooked entry.
    """
    key = normalize_name(name)
    if "cooked" in str(name).lower() and "uncooked" not in str(name).lower():
        hit = COMMON_FDC_IDS.get(f"cooked {key}")
        if hit:
            return hit
    if key in COMMON_FDC_IDS:
        return COMMON_FDC_IDS[key]
    canonical = canonical_of(name)
    return COMMON_FDC_IDS.get(canonical) if canonical else None


def _food_words(text) -> list[str]:
    """Lowercase, accent-free, singular words: "Jalapeño Peppers" ->
    ["jalapeno", "pepper"]."""
    text = unicodedata.normalize("NFKD", str(text or "").lower())
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    words = []
    for word in re.findall(r"[a-z]+", text):
        if word.endswith("oes") and len(word) > 4:      # tomatoes, potatoes
            word = word[:-2]
        elif word.endswith("ies") and len(word) > 4:    # berries
            word = word[:-3] + "y"
        elif word.endswith("s") and not word.endswith("ss") and len(word) > 3:
            word = word[:-1]
        words.append(word)
    return words


# Words for the shape or amount, not the food: "bread loaf" is bread,
# "head lettuce" is lettuce, "garlic cloves" is garlic. Live, "bread loaf"
# matched "Lamb or mutton loaf" and "head lettuce" matched "Head cheese".
_FORM_WORDS = {"loaf", "loave", "slice", "sliced", "clove", "head", "bunch",
               "stalk", "sprig", "piece", "chunk", "fillet", "filet", "block",
               "stick", "wedge", "leave", "of", "a", "an"}
# Prepared dishes that share a food's name: "Potato patty", "Bread,
# zucchini", "Pepper steak". Skipped unless the ingredient says so.
_DISH_WORDS = {"patty", "soup", "pancake", "stewed", "muffin", "cake",
               "cupcake", "pie", "cobbler", "crisp", "strudel", "bread",
               "flour", "gnocchi", "tot", "casserole", "salad", "sandwich",
               "pickled", "fried", "breaded", "battered", "guacamole",
               "steak", "dressing", "sauce", "chip", "baby", "formula",
               "frozen", "canned", "dried", "wilted", "puree", "juice",
               "candied", "glazed", "dip", "spread"}


def usda_query(name) -> str:
    """The food to search USDA for: notes and shape words dropped
    ("bread loaf" -> "bread", "garlic cloves" -> "garlic"). Keeps the name
    when it's nothing but a shape word."""
    text = clean_query(name)
    words = text.split()
    kept = [w for w in words if _food_words(w)[:1] and
            _food_words(w)[0] not in _FORM_WORDS]
    return " ".join(kept) if kept else text


def rank_usda_foods(name, foods: list[dict]) -> list[dict]:
    """USDA search hits, most relevant first, dropping hits that don't name
    the food. The last real word of the ingredient is the food itself
    ("head lettuce" -> lettuce), so a hit must contain it. Order: generic
    before branded; hits naming more of the words; plain foods before
    prepared dishes ("Potato patty"); fewest extra words in the main name
    ("Potatoes, raw" before "Potato pancake"); raw before cooked unless the
    ingredient says cooked; then USDA's order."""
    query = _food_words(usda_query(name))
    if not query:
        return list(foods)
    head = query[-1]
    wants_cooked = any(w in ("cooked", "fried", "roasted", "baked", "boiled",
                             "grilled") for w in query)
    described = [(i, f, _food_words(f.get("description")))
                 for i, f in enumerate(foods)]
    if not any(head in desc for _, _, desc in described):
        # The last word matched nothing: any hit naming one of the words
        # will do.
        head = None
    scored = []
    for index, food, desc in described:
        matched = sum(1 for w in set(query) if w in desc)
        if (head is not None and head not in desc) or matched == 0:
            continue
        first_part = _food_words(str(food.get("description") or "").split(",")[0])
        dish = sum(1 for w in set(desc) if w in _DISH_WORDS and w not in query)
        extra = sum(1 for w in first_part if w not in query)
        scored.append((
            1 if food.get("data_type") == "Branded" else 0,
            -matched,
            dish,
            extra,
            0 if ("raw" in desc) != wants_cooked else 1,
            index,
            food,
        ))
    scored.sort(key=lambda row: row[:6])
    return [row[-1] for row in scored]


def _search_usda(usda_client, name) -> list[dict]:
    """Generic entries first (15 of them), all types if none fit."""
    import inspect
    from pantry.clients.usda import GENERIC_TYPES
    query = usda_query(name)
    try:
        params = inspect.signature(usda_client.search_foods).parameters
    except (TypeError, ValueError):
        params = {}
    if "data_types" in params:
        foods = rank_usda_foods(name, usda_client.search_foods(
            query, page_size=15, data_types=GENERIC_TYPES))
        if foods:
            return foods
        return rank_usda_foods(name, usda_client.search_foods(
            query, page_size=15))
    return rank_usda_foods(name, usda_client.search_foods(query, page_size=5))


def compute_macro_totals(ingredients: list[dict], servings: int, usda_client):
    """USDA-based macros for a recipe.

    Returns dict(total, per_serving, per_ingredient, errors). Raises
    USDAMissingKeyError upward when the USDA key is missing (caller marks the
    check "unavailable").
    """
    total = {k: 0.0 for k in MACRO_FIELDS}
    per_ingredient: list[dict] = []
    errors: list[str] = []
    for ing in ingredients:
        name = str(ing.get("name", "")).strip()
        try:
            qty = float(ing.get("quantity_g") or 0)
        except (TypeError, ValueError):
            qty = 0.0
        if not math.isfinite(qty):
            qty = 0.0
        fdc_id = common_fdc_id(name)
        if fdc_id is not None:
            macros = usda_client.food_nutrients(fdc_id)
            if macros.get("energy_kcal") is not None:
                scale = qty / 100.0
                row = {k: (macros[k] * scale if macros[k] is not None else None)
                       for k in MACRO_FIELDS}
                per_ingredient.append({"name": name, "quantity_g": qty, **row})
                for k in MACRO_FIELDS:
                    total[k] += row[k] or 0.0
                continue
        # Most relevant first: USDA ranks loosely ("head lettuce" ->
        # "Head cheese", "potato" -> "Potato patty"), so hits that don't name
        # the food are skipped and plain generic entries come first. Branded
        # hits often lack calories ("GREEN ONIONS" brand had none live).
        foods = _search_usda(usda_client, name)
        if not foods:
            errors.append(f"no USDA food match for '{name}'")
            continue
        macros = None
        for food in foods[:3]:
            candidate = usda_client.food_nutrients(food["fdc_id"])
            if candidate.get("energy_kcal") is not None:
                macros = candidate
                break
        if macros is None:
            errors.append(f"no USDA macro data for '{name}'")
            continue
        scale = qty / 100.0
        row = {k: (macros[k] * scale if macros[k] is not None else None)
               for k in MACRO_FIELDS}
        per_ingredient.append({"name": name, "quantity_g": qty, **row})
        for k in MACRO_FIELDS:
            total[k] += row[k] or 0.0
    servings = max(1, int(servings or 1))
    per_serving = {k: total[k] / servings for k in MACRO_FIELDS}
    return {
        "total": total,
        "per_serving": per_serving,
        "per_ingredient": per_ingredient,
        "errors": errors,
    }


def _fmt(value) -> str:
    return f"{value:.1f}"


def _check_macro_targets(per_serving: dict, targets: dict) -> list[str]:
    tolerance = float(targets.get("tolerance_pct", 10.0))
    errors = []
    for k in MACRO_FIELDS:
        if targets.get(k) is None:
            continue
        unit = "kcal" if k == "energy_kcal" else "g"
        target = float(targets[k])
        actual = per_serving.get(k, 0.0)
        allowed = target * tolerance / 100.0
        if actual is None or not math.isfinite(actual) \
                or abs(actual - target) > allowed:
            errors.append(
                f"{k.replace('_', ' ')} is {_fmt(actual)} {unit}, target is "
                f"{_fmt(target)} {unit} +/- {_fmt(allowed)} {unit} "
                f"({tolerance:g}% tolerance)"
            )
    return errors


def verify_recipe(
    recipe: dict,
    *,
    inventory: list[str],
    staples: list[str],
    usda_client,
    kroger_client,
    embeddings=None,
    macro_targets: dict | None = None,
    budget: dict | None = None,
    location_id: str | None = None,
    attempts: int = 1,
    allow_to_buy: bool = False,
    inventory_items: list[dict] | None = None,
) -> VerifyReport:
    """Run the three checks.

    ``allow_to_buy``: ingredients missing from the inventory are recorded in
    ``report.to_buy`` instead of failing the inventory check (meal plans and
    cheaper swaps are purchase proposals). They must still be priced.

    ``inventory_items``: full inventory rows (name/quantity/unit). When given
    and ``allow_to_buy`` is False, the inventory check also fails if the
    recipe uses more of an item than you have (when that amount is known).
    """
    ingredients = recipe.get("ingredients", []) or []
    names = [str(i.get("name", "")).strip() for i in ingredients]
    servings = recipe.get("servings", 1)
    sources = ["Inventory (confirmed items + staples)"]
    errors: list[str] = []

    # -- inventory check ----------------------------------------------------
    inventory_check = CheckResult("ok")
    staple_matched: set[str] = set()
    to_buy: list[str] = []
    if not names or not any(names):
        inventory_check.detail.append("recipe has no ingredients")
    for ing, name in zip(ingredients, names):
        try:
            qty = float(ing.get("quantity_g") or 0)
        except (TypeError, ValueError):
            qty = 0.0
        if name and not (math.isfinite(qty) and qty > 0):
            inventory_check.detail.append(
                f"ingredient '{name}' has no quantity in grams")
    if any(names):
        results = match_all(
            names, inventory, staples,
            embeddings=embeddings,
        )
        for name, result in zip(names, results):
            if not name:
                continue
            if not result.matched:
                if allow_to_buy:
                    to_buy.append(name)
                else:
                    inventory_check.detail.append(
                        f"ingredient '{name}' is not in your inventory or "
                        "staples"
                    )
            elif result.matched_name in staples:
                staple_matched.add(name)
        if inventory_items and not allow_to_buy:
            # Do you have ENOUGH? Sum what the recipe uses per inventory item.
            stock = stock_grams(inventory_items)
            used: dict[str, float] = {}
            for ing, name, result in zip(ingredients, names, results):
                if not name or not result.matched or name in staple_matched:
                    continue
                try:
                    grams = float(ing.get("quantity_g") or 0)
                except (TypeError, ValueError):
                    continue
                if math.isfinite(grams) and grams > 0:
                    used[result.matched_name] = (
                        used.get(result.matched_name, 0.0) + grams)
            for item_name, grams in used.items():
                have = stock.get(item_name)
                if have is not None and grams > have * STOCK_SLACK:
                    inventory_check.detail.append(
                        f"recipe uses {grams:g} g of '{item_name}' but you "
                        f"only have about {have:.0f} g")
    if inventory_check.detail:
        inventory_check.status = "failed"
        errors.extend(inventory_check.detail)

    # -- macro check --------------------------------------------------------
    macros_check = CheckResult("ok")
    macro_data: dict = {}
    if usda_client is None:
        macros_check.status = "unavailable"
        macros_check.detail = ["Unavailable: set USDA_API_KEY in .env to verify macros."]
    else:
        try:
            macro_data = compute_macro_totals(ingredients, servings, usda_client)
            sources.append("Macros: USDA FoodData Central (per 100 g)")
            if macro_data["errors"]:
                macros_check.status = "failed"
                macros_check.detail = macro_data["errors"]
                errors.extend(macro_data["errors"])
            elif macro_targets:
                target_errors = _check_macro_targets(
                    macro_data["per_serving"], macro_targets)
                if target_errors:
                    macros_check.status = "failed"
                    macros_check.detail = target_errors
                    errors.extend(target_errors)
        except USDAMissingKeyError:
            macros_check.status = "unavailable"
            macros_check.detail = [
                "Unavailable: set USDA_API_KEY in .env to verify macros."
            ]
        except MissingKeyError:
            macros_check.status = "unavailable"
            macros_check.detail = ["Unavailable: set USDA_API_KEY in .env to verify macros."]
        except USDAError as exc:
            macro_data = {}
            macros_check.status = "unavailable"
            macros_check.detail = [
                f"Unavailable: USDA FoodData Central did not respond ({exc}). "
                "Try again in a minute."
            ]

    # -- price check --------------------------------------------------------
    price_check = CheckResult("ok")
    cost_total: float | None = None
    cost_to_buy: float | None = None
    if kroger_client is None:
        price_check.status = "unavailable"
        price_check.detail = ["Unavailable: set KROGER_CLIENT_ID and KROGER_CLIENT_SECRET "
                              "in .env to verify prices."]
    else:
        try:
            location_id = location_id or kroger_client.nearest_location()["id"]
        except MissingKeyError:
            price_check.status = "unavailable"
            price_check.detail = [
                "Unavailable: set KROGER_CLIENT_ID and KROGER_CLIENT_SECRET "
                "in .env to verify prices."
            ]
        except KrogerError as exc:  # no ZIP configured / no store nearby
            price_check.status = "unavailable"
            price_check.detail = [f"Unavailable: {exc}"]
        else:
            for ing in ingredients:
                name = str(ing.get("name", "")).strip()
                if not name or name in staple_matched:
                    continue  # always available -> costs nothing
                try:
                    best = kroger_client.best_price(name, location_id=location_id)
                    package = float(best.get("price") or 0.0)
                    try:
                        grams = float(ing.get("quantity_g") or 0)
                    except (TypeError, ValueError):
                        grams = 0.0
                    # Recipe cost = share of the package actually used
                    # (falls back to the full package when its size is
                    # unknown, so the estimate never understates).
                    cost_total = (cost_total or 0.0) + prorated_cost(
                        package, grams, best.get("size"), best.get("size_unit"),
                        name)
                    if name in to_buy:
                        cost_to_buy = (cost_to_buy or 0.0) + package
                except MissingKeyError:
                    price_check.status = "unavailable"
                    price_check.detail = [
                        "Unavailable: set KROGER_CLIENT_ID and KROGER_CLIENT_SECRET "
                        "in .env to verify prices."
                    ]
                    cost_total = None
                    cost_to_buy = None
                    break
                except KrogerError:
                    price_check.detail.append(
                        f"no Kroger price found for '{name}'"
                    )
            if price_check.detail and price_check.status != "unavailable":
                price_check.status = "failed"
                errors.extend(price_check.detail)
            elif price_check.status == "ok":
                sources.append("Prices: Kroger Products API (store location)")
            if (price_check.status != "unavailable" and budget
                    and budget.get("max_cost") is not None):
                limit = float(budget["max_cost"])
                if (cost_total or 0.0) > limit:
                    over = (f"recipe costs ${cost_total:.2f}, budget is "
                            f"${limit:.2f}")
                    price_check.status = "failed"
                    price_check.detail.append(over)
                    errors.append(over)

    checks = (inventory_check, macros_check, price_check)
    for check in checks:
        if check.status == "unavailable":
            errors.extend(check.detail)
    passed = all(c.status == "ok" for c in checks)
    if errors and passed:  # unreachable, but keep the invariant honest
        passed = False
    return VerifyReport(
        passed=passed,
        checks={
            "inventory": inventory_check,
            "macros": macros_check,
            "price": price_check,
        },
        errors=errors,
        attempts=attempts,
        macros=macro_data,
        cost_total=cost_total,
        sources=sources,
        cost_to_buy=cost_to_buy,
        to_buy=to_buy,
        servings=_servings_or_none(servings),
    )
