"""Cook Now: recipe generation from inventory, through the verification layer.

The regenerate-on-failure loop lives here: every generated recipe is verified
(inventory / macros / price); on failure the SPECIFIC errors are sent back to
the model and it tries again, up to ``attempts`` (default 3). Unavailable
verification prerequisites stop retries: the model cannot fix configuration.
The last attempt is always returned — if it did not pass, the caller must label
it UNVERIFIED and show the unresolved errors. Nothing in this module ever marks
an unverified recipe as verified.
"""
from __future__ import annotations

from pantry.clients.base import ServiceError
from pantry.verify import MACRO_FIELDS, VerifyReport, verify_recipe

RECIPE_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "servings": {"type": "integer"},
        "ingredients": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "quantity_g": {"type": "number"},
                    "note": {"type": "string"},
                },
                "required": ["name", "quantity_g"],
            },
        },
        "instructions": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["title", "servings", "ingredients", "instructions"],
}

SUBSTITUTE_SCHEMA = {
    "type": "object",
    "properties": {
        "substitutes": {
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
    "required": ["substitutes"],
}

HEAT_PHRASES = {
    0: "no heat (mild)",
    1: "very mild",
    2: "mild",
    3: "medium",
    4: "spicy",
    5: "very spicy",
}


class CookNowError(ServiceError):
    """Recoverable Cook Now failure (empty inventory, service down, ...)."""


def heat_phrase(heat: int) -> str:
    return HEAT_PHRASES.get(int(heat), HEAT_PHRASES[1])


# Sweet <-> savory slider (0-4)
FLAVOR_PHRASES = {
    0: "sweet",
    1: "mostly sweet",
    2: "a balance of sweet and savory",
    3: "mostly savory",
    4: "savory",
}

# Craving pickers. "Any" (or blank) means no preference.
BASE_PROTEINS = ["Any", "Chicken", "Beef", "Pork", "Turkey", "Fish",
                 "Shrimp", "Eggs", "Tofu", "Beans or Lentils"]
BASE_CARBS = ["Any", "Rice", "Pasta", "Bread", "Potatoes", "Tortillas",
              "Noodles", "Quinoa", "No Carbs"]


# words that show a craving made it into the recipe
CRAVING_WORDS = {
    "Chicken": ["chicken"], "Beef": ["beef", "steak"],
    "Pork": ["pork", "bacon", "ham", "sausage", "chorizo"],
    "Turkey": ["turkey"], "Fish": ["fish", "salmon", "tuna", "cod", "tilapia"],
    "Shrimp": ["shrimp", "prawn"], "Eggs": ["egg"], "Tofu": ["tofu"],
    "Beans or Lentils": ["bean", "lentil", "chickpea"],
    "Rice": ["rice"], "Pasta": ["pasta", "spaghetti", "penne", "macaroni",
                                "linguine", "fettuccine"],
    "Bread": ["bread", "toast", "bun", "bagel", "baguette", "pita"],
    "Potatoes": ["potato"], "Tortillas": ["tortilla"],
    "Noodles": ["noodle", "ramen", "udon"], "Quinoa": ["quinoa"],
}


def _mentions(word: str, text: str) -> bool:
    """Whole-word match that allows plurals: "egg" matches "eggs" but not
    "eggplant"; "ham" doesn't match "hamburger buns"."""
    import re
    return re.search(rf"\b{re.escape(word)}(e?s)?\b", text) is not None


def cravings_in_kitchen(item_names: list[str], options: list[str]) -> list[str]:
    """Which craving options (e.g. "Beef", "Rice") the kitchen can satisfy."""
    text = " | ".join(str(n).lower() for n in item_names)
    return [o for o in options
            if any(_mentions(w, text) for w in CRAVING_WORDS.get(o, []))]


def craving_choices(item_names: list[str], options: list[str], *,
                    allow_to_buy: bool) -> list[tuple[str, str]]:
    """Dropdown (label, value) pairs for a craving picker.

    Cook Now (inventory only): just "Any", what you have (✅) and "No Carbs",
    so nobody picks something the kitchen can't make. Meal plans can buy a
    few things: everything is listed, ✅ for what you have, 🛒 for the rest.
    """
    have = set(cravings_in_kitchen(item_names, options))
    out = [("Any", "Any")]
    for option in options:
        if option in ("Any", "No Carbs"):
            continue
        if option in have:
            out.append((f"✅ {option} (in your kitchen)", option))
        elif allow_to_buy:
            out.append((f"🛒 {option} (to buy)", option))
    if "No Carbs" in options:
        out.append(("No Carbs", "No Carbs"))
    return out


def unmet_cravings(recipe: dict, preferences: dict | None) -> list[str]:
    """Cravings (e.g. "Shrimp") that no recipe ingredient satisfies, so the
    UI can say "no shrimp in your kitchen" instead of silently ignoring it."""
    prefs = preferences or {}
    names = " ".join(str(i.get("name", "")).lower()
                     for i in (recipe or {}).get("ingredients", []))
    unmet = []
    for key in ("protein", "carb"):
        want = str(prefs.get(key) or "")
        words = CRAVING_WORDS.get(want)
        if words and not any(_mentions(w, names) for w in words):
            unmet.append(want)
    return unmet


def preference_lines(preferences: dict | None, *, allow_to_buy: bool) -> list[str]:
    """Prompt lines for the user's cravings and taste sliders.

    Cook Now is inventory-only, so a craving the inventory can't satisfy
    becomes "the closest thing you have", never an invented ingredient.
    """
    prefs = preferences or {}
    lines = []
    for key, label in (("protein", "main protein"), ("carb", "base carb")):
        want = str(prefs.get(key) or "").strip()
        if not want or want.lower() == "any":
            continue
        if want.lower() == "no carbs":
            lines.append("The user wants NO starchy base (no rice, pasta, "
                         "bread, potatoes or tortillas).")
        elif allow_to_buy:
            lines.append(f"The user is craving {want.lower()} as the "
                         f"{label}: build the recipe around it (buy it if "
                         "it is not available).")
        else:
            lines.append(f"The user is craving {want.lower()} as the "
                         f"{label}: build the recipe around it if it is in "
                         "the available ingredients; otherwise use the "
                         "closest available alternative (never invent it).")
    flavor = prefs.get("flavor")
    if flavor is not None:
        lines.append("Flavor profile: "
                     + FLAVOR_PHRASES.get(int(flavor), FLAVOR_PHRASES[3]) + ".")
    minutes = prefs.get("max_minutes")
    if minutes:
        lines.append(f"Total time (prep + cooking) at most {int(minutes)} "
                     "minutes.")
    servings = prefs.get("servings")
    if servings:
        lines.append(f"Make exactly {int(servings)} serving(s) "
                     "(the servings field must be this number).")
    return lines


def _ingredient_block(items, use_soon: bool) -> str:
    def sort_key(item):
        days = item.get("days_left")
        if not use_soon:
            return (False, 0)
        # None (unknown expiry) sorts AFTER known days-left in use-soon mode
        return (days is None, days if days is not None else 10**9)

    from pantry.units import to_grams

    ordered = sorted(items, key=sort_key)
    lines = []
    for item in ordered:
        name = item["name"]
        days = item.get("days_left")
        when = f" (use within {days} days)" if use_soon and days is not None else ""
        grams = to_grams(name, item.get("quantity"), item.get("unit"))
        if grams is not None:
            amount = f" — about {grams:.0f} g available"
        elif item.get("quantity") not in (None, ""):
            amount = (f" — {float(item['quantity']):g} "
                      f"{item.get('unit') or ''}".rstrip() + " available")
        else:
            amount = ""
        lines.append(f"- {name}{amount}{when}")
    return "\n".join(lines)


def build_cook_prompt(
    items,
    staples,
    *,
    heat: int = 0,
    use_soon: bool = False,
    macro_targets: dict | None = None,
    budget: dict | None = None,
    feedback: str = "",
    avoid_titles: list[str] | None = None,
    allow_to_buy: bool = False,
    preferences: dict | None = None,
    servings: int | None = None,
    must_include: list[str] | None = None,
    request: str = "",
    surprise: bool = False,
    diet: dict | None = None,
) -> str:
    """Prompt for one recipe, quantities in grams.

    Cook preferences (all optional): ``servings`` fixes the serving count,
    ``must_include`` names inventory items the dish is built around (hard
    requirement, checked after generation), ``request`` is a free-text idea
    ("potato with a protein"), and ``surprise`` asks for a less obvious dish.

    Inventory-only by default (Cook Now). ``allow_to_buy`` lets the model add
    a few store-bought ingredients (meal planning feeds the shopping list).
    """
    if allow_to_buy:
        opening = (
            "You are a home cook planning meals. Build one recipe that uses "
            "the available ingredients below as much as possible (staples are "
            "always available). You MAY add up to 4 common supermarket "
            "ingredients the user will buy — never exotic or specialty items."
        )
    else:
        opening = (
            "You are a home cook who NEVER invents ingredients. Build one "
            "recipe using ONLY the available ingredients below (you may also "
            "use the staples, which are always available)."
        )
    parts = [
        opening,
        "",
        "Available ingredients:",
        _ingredient_block(items, use_soon),
        "",
        f"Always-available staples: {', '.join(staples) if staples else 'none'}",
        "",
        f"Spiciness target: {heat_phrase(heat)} (scale 0-5).",
    ]
    parts += preference_lines(preferences, allow_to_buy=allow_to_buy)
    from pantry.diet import prompt_lines
    parts += prompt_lines(diet)
    if must_include:
        parts.append(
            "MUST INCLUDE as main components (a real amount, not a garnish): "
            + ", ".join(must_include)
            + ". Everything else is your choice.")
    if request.strip():
        parts.append(
            f'The cook asked for: "{request.strip()}". Follow it as closely '
            "as the available ingredients allow.")
    if surprise:
        parts.append(
            "SURPRISE ME: skip the most obvious dish — pick something "
            "creative but still practical for a home cook.")
    if servings and not (preferences or {}).get("servings"):
        parts.append(
            f"Make exactly {int(servings)} serving(s): set servings to "
            f"{int(servings)} and size the ingredient totals for that many.")
    if use_soon:
        parts.append(
            "PRIORITY: use the items marked '(use within N days)' first — "
            "they will spoil soonest."
        )
    if macro_targets:
        def _target(k, v):
            label = {"energy_kcal": "calories", "protein_g": "protein",
                     "carbs_g": "carbs", "fat_g": "fat"}.get(k, k)
            unit = " kcal" if k == "energy_kcal" else " g"
            return f"{label} {float(v):g}{unit}"
        parts.append(
            "Macro targets per serving: "
            + ", ".join(_target(k, v) for k, v in macro_targets.items()
                        if k != "tolerance_pct")
            + f" (within {float(macro_targets.get('tolerance_pct', 10)):g}%)."
        )
        parts.append(
            ("Adjust ingredient quantities (keep the serving count) so the "
             if servings else
             "Adjust the serving count and ingredient quantities so the ")
            + "per-serving macros land close to those targets."
        )
    if budget:
        parts.append(f"Budget: recipe should cost no more than ${budget.get('max_cost', 0):.2f}.")
    if avoid_titles:
        parts.append(
            "Already planned (make something clearly DIFFERENT): "
            + "; ".join(avoid_titles) + ".")
    name_rule = (
        "- Use the exact names of available ingredients/staples when you use "
        "them; name any ingredient to buy plainly (e.g. 'bell pepper')."
        if allow_to_buy else
        "- Every ingredient name MUST be one of the available ingredients or "
        "staples (exact names, e.g. 'whole milk', 'eggs')."
    )
    amount_rule = (
        "- If you need more than the amount available, the rest will go on "
        "the shopping list."
        if allow_to_buy else
        "- NEVER use more of an ingredient than the amount available."
    )
    parts += [
        "",
        "Requirements:",
        name_rule,
        amount_rule,
        "- EVERY ingredient has a quantity in GRAMS as quantity_g (yes, even "
        "eggs and spices).",
        "- quantity_g is the UNCOOKED weight as bought (e.g. dry rice, raw "
        "chicken), not the cooked weight.",
        "- servings is the number of servings; ingredients are totals for the "
        "whole recipe, not per serving.",
        "- Respond with JSON only: {title, servings, ingredients: "
        "[{name, quantity_g, note?}], instructions: [strings]}.",
    ]
    if feedback:
        parts += ["", "Your previous attempt failed verification. Fix it:",
                  feedback.strip()]
    return "\n".join(parts)


def scale_to_targets(recipe: dict, macro_data: dict, macro_targets: dict) -> dict:
    """Deterministically rescale ingredient quantities so per-serving macros
    satisfy ALL set targets within tolerance, when a feasible scale factor
    exists.

    Macros are linear in grams, so a uniform portion-scale factor is exact
    math — no model involved. The factor chosen is the smallest reduction
    that brings every over-target macro within its upper bound (composition
    stays the model's job via the feedback loop). Returns an unchanged deep
    copy when the recipe already fits, no targets are set, or no feasible
    factor exists.
    """
    import copy

    tolerance = float(macro_targets.get("tolerance_pct", 10.0)) / 100.0
    total = macro_data.get("total", {}) or {}
    servings = max(1, int(recipe.get("servings", 1)))
    per_serving = {
        k: (total.get(k) or 0.0) / servings for k in MACRO_FIELDS
    }
    # feasible factor must keep every macro within [low, high] bounds
    upper = None
    feasible = True
    for k in MACRO_FIELDS:
        target = macro_targets.get(k)
        if not target:
            continue
        high = target * (1 + tolerance)
        low = target * (1 - tolerance)
        actual = per_serving.get(k, 0.0)
        if low <= actual <= high:
            continue
        need = high / actual if actual > 0 else None
        if need is None:
            feasible = False
            break
        upper = need if upper is None else min(upper, need)
    if not feasible or upper is None:
        return copy.deepcopy(recipe)
    factor = min(4.0, max(0.25, upper))
    if abs(factor - 1.0) < 0.01:
        return copy.deepcopy(recipe)
    new_recipe = copy.deepcopy(recipe)
    for ing in new_recipe.get("ingredients", []):
        qty = ing.get("quantity_g")
        if qty:
            ing["quantity_g"] = round(float(qty) * factor, 1)
    return new_recipe


# Backwards-compatible alias used by earlier callers/tests.
scale_to_energy_target = scale_to_targets

# How far fit_composition may move one ingredient: half to 1.75x keeps it
# the same dish (live, 300 g beef + 30 g butter + 240 g bread was 47 g fat
# against a 30 g target; less beef and butter, more bread fixes it).
FIT_MIN, FIT_MAX = 0.5, 1.75
FIT_NOTE = ("Amounts were adjusted to fit your goals: use the amounts in "
            "the ingredient list.")


def fit_composition(recipe: dict, macro_data: dict, macro_targets: dict) -> dict:
    """Deterministically re-weight ingredients so per-serving macros land on
    the targets, when uniform scaling (scale_to_targets) can't: the recipe
    is the right size but too fatty, or short on carbs.

    Macros are linear in grams, so this is exact math on the USDA numbers
    the verifier already computed: minimise the relative miss on every set
    target, each ingredient kept between FIT_MIN and FIT_MAX of the model's
    amount (projected gradient descent; at most ~15 ingredients). Returns an
    unchanged copy when nothing can move or nothing improves. The caller
    must re-verify: the result is only shown as verified if it passes.
    """
    import copy

    keys = [k for k in MACRO_FIELDS if macro_targets.get(k)]
    rows = (macro_data or {}).get("per_ingredient") or []
    servings = max(1, int(recipe.get("servings", 1) or 1))
    if not keys or not rows:
        return copy.deepcopy(recipe)
    targets = {k: float(macro_targets[k]) for k in keys}
    # per-serving contribution of each ingredient at its current amount
    contrib = [[float(r.get(k) or 0.0) / servings for k in keys] for r in rows]
    names = [str(r.get("name", "")).strip().lower() for r in rows]
    n = len(rows)

    def loss(x):
        total = 0.0
        for j, k in enumerate(keys):
            got = sum(x[i] * contrib[i][j] for i in range(n))
            total += ((got - targets[k]) / targets[k]) ** 2
        return total

    def grad(x):
        g = [0.0] * n
        for j, k in enumerate(keys):
            got = sum(x[i] * contrib[i][j] for i in range(n))
            d = 2 * (got - targets[k]) / targets[k] ** 2
            for i in range(n):
                g[i] += d * contrib[i][j]
        return g

    x = [1.0] * n
    start = best = loss(x)
    step = 1.0
    for _ in range(400):
        g = grad(x)
        while step > 1e-9:
            trial = [min(FIT_MAX, max(FIT_MIN, x[i] - step * g[i]))
                     for i in range(n)]
            value = loss(trial)
            if value < best:
                x, best = trial, value
                step *= 1.5
                break
            step /= 2
        else:
            break
    if best >= start * 0.98:
        return copy.deepcopy(recipe)
    factor = dict(zip(names, x))
    new_recipe = copy.deepcopy(recipe)
    changed = False
    for ing in new_recipe.get("ingredients", []):
        f = factor.get(str(ing.get("name", "")).strip().lower())
        qty = ing.get("quantity_g")
        if f is None or not qty or abs(f - 1.0) < 0.02:
            continue
        ing["quantity_g"] = float(max(1, round(float(qty) * f)))
        changed = True
    if changed:
        steps = list(new_recipe.get("instructions") or [])
        if FIT_NOTE not in steps:
            new_recipe["instructions"] = [FIT_NOTE, *steps]
    return new_recipe


def targets_impossible(macro_targets: dict | None) -> bool:
    """True when per-serving targets (verify format) can't all be met at once
    (see pantry.targets.consistency_problem)."""
    if not macro_targets:
        return False
    from pantry.targets import MACRO_KEYS, MacroTargets, consistency_problem
    values = {k: macro_targets.get(k) for k in MACRO_KEYS if macro_targets.get(k)}
    targets = MacroTargets(mode="per_meal", values=values,
                           tolerance_pct=float(macro_targets.get("tolerance_pct", 10)))
    return consistency_problem(targets) is not None


def fit_servings(recipe: dict, servings: int | None) -> dict:
    """Force the requested serving count. Quantities are recipe totals, so a
    model that answers for a different count is rescaled exactly
    (2 servings -> 4 doubles every gram amount)."""
    import copy

    if not servings:
        return recipe
    want = max(1, int(servings))
    try:
        have = int(recipe.get("servings"))
    except (TypeError, ValueError):
        have = 0
    out = copy.deepcopy(recipe)
    out["servings"] = want
    if have > 0 and have != want:
        factor = want / have
        for ing in out.get("ingredients", []):
            qty = ing.get("quantity_g")
            if isinstance(qty, (int, float)):
                ing["quantity_g"] = round(float(qty) * factor, 1)
    return out


def missing_bases(recipe: dict, must_include: list[str] | None) -> list[str]:
    """Requested base ingredients the recipe does not use. Exact name or
    alias only: a fuzzy embedding match could let "beef broth" pass for
    "ground beef", and Cook Now already requires exact inventory names."""
    from pantry.matching import match_all

    if not must_include:
        return []
    names = [str(i.get("name", "")) for i in recipe.get("ingredients", [])
             if (i.get("quantity_g") or 0) > 0]
    used = {r.matched_name for r in match_all(names, list(must_include), [])
            if r.matched}
    return [b for b in must_include if b not in used]


def _check_bases(report: VerifyReport, recipe: dict,
                 must_include) -> VerifyReport:
    """Add the 'requested' check: every base ingredient must be used."""
    from pantry.verify import CheckResult

    if not must_include:
        return report
    missing = missing_bases(recipe, must_include)
    if not missing:
        report.checks["requested"] = CheckResult(
            "ok", [f"uses {', '.join(must_include)}"])
        return report
    errors = [f"Requested base ingredient not used: {m}" for m in missing]
    report.checks["requested"] = CheckResult("failed", errors)
    report.errors = [*report.errors, *errors]
    report.passed = False
    return report


def generate_recipe(
    clients,
    db,
    *,
    heat: int = 0,
    use_soon: bool = False,
    attempts: int = 3,
    macro_targets: dict | None = None,
    budget: dict | None = None,
    avoid_titles: list[str] | None = None,
    allow_to_buy: bool = False,
    preferences: dict | None = None,
    servings: int | None = None,
    must_include: list[str] | None = None,
    request: str = "",
    surprise: bool = False,
    diet: dict | None = None,
) -> tuple[dict, list[VerifyReport]]:
    """Generate + verify a recipe from the confirmed inventory.

    Returns (recipe, reports); reports[-1] is the final attempt. The caller
    must show UNVERIFIED (with reports[-1].errors) unless reports[-1].passed.
    """
    items = db.list_items()
    if not items:
        raise CookNowError(
            "Your inventory is empty. Add items in the Inventory tab first."
        )
    staples = db.get_staples()
    inventory_names = [i["name"] for i in items]
    must_include = [b for b in (must_include or []) if b]
    not_stocked = [b for b in must_include if b not in inventory_names]
    if not_stocked:
        raise CookNowError(
            "Base ingredient(s) not in your inventory: "
            + ", ".join(not_stocked) + ".")
    if must_include and diet:
        from pantry.diet import violations
        clash = violations(must_include, diet)
        if clash:
            raise CookNowError(
                "Your base pick conflicts with your diet settings: "
                + "; ".join(clash) + ". Change one of them first.")
    if servings is None and (preferences or {}).get("servings"):
        servings = int(preferences["servings"])
    prefs = dict(servings=servings, must_include=must_include,
                 request=request or "", surprise=surprise, diet=diet)
    prompt = build_cook_prompt(
        items, staples, heat=heat, use_soon=use_soon,
        macro_targets=macro_targets, budget=budget,
        avoid_titles=avoid_titles, allow_to_buy=allow_to_buy, **prefs,
        preferences=preferences,
    )

    def verify(candidate, attempt):
        report = _verify(clients, candidate, inventory_names, staples,
                         macro_targets, budget, attempt,
                         allow_to_buy=allow_to_buy, inventory_items=items)
        from pantry.diet import check_report
        report = _check_bases(report, candidate, must_include)
        return check_report(report, candidate, diet)

    reports: list[VerifyReport] = []
    recipe: dict = {}
    for attempt in range(1, attempts + 1):
        recipe = clients.qwen.chat_json(
            [{"role": "user", "content": prompt}],
            schema=RECIPE_SCHEMA,
            temperature=0.8 if surprise and attempt == 1 else 0.3,
        )
        recipe = fit_servings(recipe, servings)
        report = verify(recipe, attempt)
        reports.append(report)
        if report.passed:
            break
        fixable = _fixable_errors(report)
        if not fixable:
            # Only "unavailable" checks are left (missing key, no store ZIP,
            # service down): regenerating cannot fix configuration.
            break
        failed = {k for k, c in report.checks.items() if c.status == "failed"}
        if failed == {"macros"} and targets_impossible(macro_targets):
            # The targets can't add up (e.g. 600 kcal from 35 g protein +
            # 10 g carbs + 5 g fat = ~225 kcal): no regeneration can pass,
            # so don't make the cook wait for 2 more doomed attempts.
            break
        # Portion-size correction is exact math: rescale grams to the energy
        # target and re-verify before asking the model to try again.
        if macro_targets and report.macros:
            scaled = scale_to_targets(recipe, report.macros or {},
                                      macro_targets)
            scaled_report = verify(scaled, attempt)
            if scaled_report.passed:
                return scaled, [*reports, scaled_report]
            # Right size, wrong mix (too fatty, short on carbs): re-weight
            # the ingredients, still exact math, and re-verify.
            fitted = fit_composition(recipe, report.macros or {},
                                     macro_targets)
            if fitted != recipe:
                fitted_report = verify(fitted, attempt)
                if fitted_report.passed:
                    return fitted, [*reports, fitted_report]
        feedback = "\n".join(f"- {e}" for e in fixable)
        if macro_targets:
            feedback += (
                "\n- Rule: a passing recipe must satisfy ALL macro targets "
                "simultaneously. Composition matters: use more protein-rich "
                "or fewer heavy ingredients if a macro is too low or too high."
            )
            rows = (report.macros or {}).get("per_ingredient", [])
            if rows:
                feedback += (
                    "\n- USDA macro totals per ingredient in your last recipe "
                    "(use these to rebalance):\n"
                    + "\n".join(
                        f"    {r['name']} {r['quantity_g']:g}g: "
                        f"{r.get('energy_kcal') or 0:.0f} kcal, "
                        f"P {r.get('protein_g') or 0:.1f}g, "
                        f"C {r.get('carbs_g') or 0:.1f}g, "
                        f"F {r.get('fat_g') or 0:.1f}g"
                        for r in rows
                    )
                )
        prompt = build_cook_prompt(
            items, staples, heat=heat, use_soon=use_soon,
            macro_targets=macro_targets, budget=budget, feedback=feedback,
            avoid_titles=avoid_titles, allow_to_buy=allow_to_buy, **prefs,
            preferences=preferences,
        )
    return recipe, reports


def revise_recipe(
    clients,
    db,
    recipe: dict,
    instruction: str,
    *,
    attempts: int = 3,
    macro_targets: dict | None = None,
    budget: dict | None = None,
    diet: dict | None = None,
) -> tuple[dict, list[VerifyReport]]:
    """Apply a user instruction (swap/remove an ingredient) and re-verify."""
    from pantry.diet import check_report, prompt_lines
    items = db.list_items()
    staples = db.get_staples()
    inventory_names = [i["name"] for i in items]
    prompt = (
        "Revise this recipe exactly as instructed, keeping the JSON shape "
        f"({{title, servings, ingredients: [{{name, quantity_g, note?}}], "
        "instructions}}). Use ONLY ingredients from the available list: "
        f"{', '.join(inventory_names)} plus staples ({', '.join(staples)}). "
        "Never use more of an ingredient than this list says is available:\n"
        f"{_ingredient_block(items, False)}\n"
        "Keep every quantity in grams (uncooked weight) for the whole recipe."
        + "".join(f"\n{line}" for line in prompt_lines(diet))
        + "\n\n"
        f"Recipe: {recipe}\n\nInstruction: {instruction}"
    )
    reports: list[VerifyReport] = []
    for attempt in range(1, attempts + 1):
        revised = clients.qwen.chat_json(
            [{"role": "user", "content": prompt}],
            schema=RECIPE_SCHEMA,
            temperature=0.3,
        )
        report = _verify(clients, revised, inventory_names, staples,
                         macro_targets, budget, attempt,
                         inventory_items=items)
        report = check_report(report, revised, diet)
        reports.append(report)
        if report.passed:
            return revised, reports
        fixable = _fixable_errors(report)
        if not fixable:
            return revised, reports
        feedback = "\n".join(f"- {e}" for e in fixable)
        prompt += f"\n\nYour previous revision failed: {feedback}. Fix it."
    return revised, reports  # noqa: F821  (defined in the loop)


def suggest_substitutes(clients, db, recipe: dict) -> list[dict]:
    """Ask the model which inventory items could replace each ingredient."""
    items = db.list_items()
    inventory_names = [i["name"] for i in items]
    prompt = (
        "For each ingredient of this recipe, suggest ONE substitute from the "
        "available inventory list where one makes sense (same role in the "
        "dish: e.g. another dairy for dairy, another herb for herbs). "
        "Refuse (no entry) when nothing fits. Return JSON "
        '{substitutes: [{ingredient, replacement, reason}]}.\n'
        f"Available: {', '.join(inventory_names)}\nRecipe: {recipe}"
    )
    data = clients.qwen.chat_json(
        [{"role": "user", "content": prompt}],
        schema=SUBSTITUTE_SCHEMA,
        temperature=0.0,
    )
    subs = []
    for s in data.get("substitutes", []):
        if (s.get("ingredient") and s.get("replacement")
                and s["replacement"] in inventory_names
                and s["replacement"] != s["ingredient"]):
            subs.append({**s, "reason": s.get("reason") or ""})
    return subs


def format_recipe_markdown(recipe: dict, report, *,
                           include_report: bool = True) -> str:
    """Render a recipe (+ its verification report unless the caller shows
    the report in its own panel, as Cook Now does)."""
    if not recipe:
        return "_No recipe yet._"
    title = recipe.get("title", "Untitled")
    servings = recipe.get("servings", 1)
    lines = [f"### {title} — {servings} serving(s)"]
    lines.append("")
    lines.append("**Ingredients**")
    for ing in recipe.get("ingredients", []):
        qty = ing.get("quantity_g")
        qty_txt = f"{qty:g} g" if qty is not None else ""
        note = f"  _{ing.get('note')}_" if ing.get("note") else ""
        from pantry.text import md_escape
        lines.append(f"- {md_escape(ing['name'])} — {qty_txt}{note}")
    lines.append("")
    steps = recipe.get("instructions", [])
    if steps:
        lines.append("**Instructions**")
        for i, step in enumerate(steps, 1):
            lines.append(f"{i}. {step}")
        lines.append("")
    if include_report:
        lines.append("---")
        lines.append(format_report_markdown(report))
    return "\n".join(lines)


def format_report_markdown(report) -> str:
    """Verification report block (checks, attempts, sources, errors)."""
    if report is None:
        return "_No verification run yet._"
    status = "✅ **VERIFIED** — every check passed" if report.passed \
        else "⛔ **UNVERIFIED** — see errors below"
    lines = ["**Verification report**", status]
    lines.append(f"- attempts used: {report.attempts}")
    emoji = {"ok": "✅", "failed": "⛔", "unavailable": "🚫"}
    for name, check in report.checks.items():
        icon = emoji.get(check.status, "❔")
        details = f": {'; '.join(check.detail)}" if check.detail else ""
        lines.append(f"- {icon} {name}: {check.status}{details}")
    macros = report.macros or {}
    if macros.get("per_serving"):
        ms = macros["per_serving"]
        lines.append(
            "- macros/serving: "
            f"{ms.get('energy_kcal', 0):.0f} kcal, protein "
            f"{ms.get('protein_g', 0):.1f} g, carbs {ms.get('carbs_g', 0):.1f} g, "
            f"fat {ms.get('fat_g', 0):.1f} g (computed from USDA per 100 g)"
        )
    if report.cost_total is not None:
        per = getattr(report, "servings", None)
        per_txt = (f" — ${report.cost_total / per:.2f} per serving"
                   if per and per > 1 else "")
        lines.append(f"- estimated recipe cost: ${report.cost_total:.2f}"
                     f"{per_txt} "
                     "(share of each Kroger package used, store location)")
    to_buy = getattr(report, "to_buy", None) or []
    if to_buy:
        buy = getattr(report, "cost_to_buy", None)
        cost_txt = f" — about ${buy:.2f} at the store" if buy is not None else ""
        lines.append(f"- to buy: {', '.join(to_buy)}{cost_txt}")
    if report.sources:
        lines.append("- sources: " + "; ".join(report.sources))
    if report.errors:
        lines.append("")
        lines.append("**Unresolved errors**")
        lines.extend(f"- {e}" for e in report.errors)
    return "\n".join(lines)


def _fixable_errors(report) -> list[str]:
    """Errors the model can fix by rewriting the recipe: only checks that
    FAILED. "Unavailable" checks (missing key, no store ZIP, service down)
    are configuration problems no regeneration can repair."""
    return [d for check in report.checks.values()
            if check.status == "failed" for d in check.detail]


def _verify(clients, recipe, inventory_names, staples,
            macro_targets, budget, attempt, *,
            allow_to_buy: bool = False,
            inventory_items: list[dict] | None = None) -> VerifyReport:
    return verify_recipe(
        recipe,
        inventory=inventory_names,
        staples=staples,
        usda_client=clients.usda,
        kroger_client=clients.kroger,
        embeddings=getattr(clients, "embeddings", None),
        macro_targets=macro_targets,
        budget=budget,
        attempts=attempt,
        allow_to_buy=allow_to_buy,
        inventory_items=inventory_items,
    )
