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
from dataclasses import dataclass, field

from pantry.clients.base import MissingKeyError
from pantry.clients.kroger import KrogerError
from pantry.clients.usda import USDAError, USDAMissingKeyError
from pantry.matching import match_all
from pantry.units import prorated_cost

MACRO_FIELDS = ("energy_kcal", "protein_g", "carbs_g", "fat_g")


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

    def summary(self) -> str:
        states = ", ".join(f"{k}={v.status}" for k, v in self.checks.items())
        verdict = "VERIFIED" if self.passed else "UNVERIFIED"
        return f"{verdict} [{states}] attempts={self.attempts}"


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
        foods = usda_client.search_foods(name, page_size=1)
        if not foods:
            errors.append(f"no USDA food match for '{name}'")
            continue
        macros = usda_client.food_nutrients(foods[0]["fdc_id"])
        if macros["energy_kcal"] is None:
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
) -> VerifyReport:
    """Run the three checks.

    ``allow_to_buy``: ingredients missing from the inventory are recorded in
    ``report.to_buy`` instead of failing the inventory check (meal plans and
    cheaper swaps are purchase proposals). They must still be priced.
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
                        package, grams, best.get("size"), best.get("size_unit"))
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
    )
