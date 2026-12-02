"""fit_composition: re-weight ingredients (exact math) when a recipe is the
right size but the wrong mix. Live on 2026-12-01 Cook Now gave 852 kcal,
40 g protein, 68 g carbs, 47 g fat against 810/35/100/30 (20%): beef and
butter heavy, bread light. Every one of 3 attempts failed on macros."""
import pytest

from pantry.cook import FIT_MAX, FIT_MIN, FIT_NOTE, fit_composition, generate_recipe

KEYS = ("energy_kcal", "protein_g", "carbs_g", "fat_g")
PER100 = {"ground beef": (254, 17.2, 0, 20), "white bread": (266, 7.6, 49, 3.3),
          "butter": (717, 0.85, 0.06, 81), "baby spinach": (23, 2.9, 3.6, 0.4),
          "cherry tomatoes": (18, 0.9, 3.9, 0.2), "garlic": (149, 6.4, 33, 0.5),
          "salt": (0, 0, 0, 0)}
QTY = {"ground beef": 300, "white bread": 240, "butter": 30, "baby spinach": 150,
       "cherry tomatoes": 150, "garlic": 10, "salt": 5}
TARGETS = {"energy_kcal": 810, "protein_g": 35, "carbs_g": 100, "fat_g": 30,
           "tolerance_pct": 20}


def _rows(qty):
    return [{"name": n, "quantity_g": q,
             **{k: PER100[n][j] * q / 100 for j, k in enumerate(KEYS)}}
            for n, q in qty.items()]


def _per_serving(recipe):
    q = {i["name"]: i["quantity_g"] for i in recipe["ingredients"]}
    return {k: sum(PER100[n][j] * q[n] / 100 for n in q) / recipe["servings"]
            for j, k in enumerate(KEYS)}


def _recipe():
    return {"title": "Beef & Bread Skillet", "servings": 2,
            "ingredients": [{"name": n, "quantity_g": q} for n, q in QTY.items()],
            "instructions": ["Brown the beef."]}


def test_live_recipe_lands_inside_every_target():
    out = fit_composition(_recipe(), {"per_ingredient": _rows(QTY)}, TARGETS)
    got = _per_serving(out)
    for k in KEYS:
        assert abs(got[k] - TARGETS[k]) <= TARGETS[k] * 0.20, (k, got[k])
    for ing in out["ingredients"]:
        if QTY[ing["name"]] >= 10:
            ratio = ing["quantity_g"] / QTY[ing["name"]]
            assert FIT_MIN - 0.01 <= ratio <= FIT_MAX + 0.01
    assert out["instructions"][0] == FIT_NOTE
    assert out["title"] == "Beef & Bread Skillet"


def test_nothing_to_fix_or_nothing_to_move_returns_same_recipe():
    r = _recipe()
    assert fit_composition(r, {"per_ingredient": []}, TARGETS) == r
    assert fit_composition(r, {"per_ingredient": _rows(QTY)}, {}) == r


def test_generate_recipe_uses_the_fit_before_asking_again():
    """One model call: the fitted recipe passes, so no second attempt."""
    from tests.test_cook import FakeDB, ScriptedClients, ScriptedQwen
    import tests.test_cook as tc

    class USDA:
        def search_foods(self, query, page_size=5):
            return [{"fdc_id": query, "description": query}]

        def food_nutrients(self, fdc_id):
            from pantry.verify import COMMON_FDC_IDS
            by_id = {v: k for k, v in COMMON_FDC_IDS.items() if k in PER100}
            e, p, c, f = PER100[by_id.get(fdc_id, fdc_id)]
            return {"energy_kcal": e, "protein_g": p, "carbs_g": c, "fat_g": f}

    qwen = ScriptedQwen([_recipe(), _recipe(), _recipe()])
    clients = ScriptedClients(qwen)
    clients.usda = USDA()
    clients.kroger = tc.FakeKroger({n: 2.0 for n in QTY})
    db = FakeDB([{"name": n} for n in QTY])
    recipe, reports = generate_recipe(clients, db, macro_targets=TARGETS)
    assert reports[-1].passed
    assert len(qwen.prompts) == 1
    assert recipe["instructions"][0] == FIT_NOTE
