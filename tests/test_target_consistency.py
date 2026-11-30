"""Impossible macro targets are flagged at save time."""
from pantry.targets import MacroTargets, consistency_problem, per_meal_targets


def test_macros_far_below_calories_flagged():
    t = per_meal_targets(calories=600, protein=35, carbs=10, fat=5, tolerance=15)
    msg = consistency_problem(t)
    assert msg and "225" in msg and "600" in msg


def test_macros_above_calories_flagged():
    t = per_meal_targets(calories=300, protein=60, tolerance=10)  # 240 kcal ok
    assert consistency_problem(t) is None
    t = per_meal_targets(calories=300, protein=60, fat=20, tolerance=10)  # 420
    assert "420" in consistency_problem(t)


def test_consistent_targets_pass():
    # 40*4 + 60*4 + 22*9 = 598
    t = per_meal_targets(calories=600, protein=40, carbs=60, fat=22, tolerance=10)
    assert consistency_problem(t) is None


def test_partial_macros_below_calories_not_flagged():
    # carbs/fat unset can make up the rest
    t = per_meal_targets(calories=600, protein=35, tolerance=10)
    assert consistency_problem(t) is None


def test_off_or_no_calories_not_flagged():
    assert consistency_problem(MacroTargets()) is None
    t = per_meal_targets(protein=35, carbs=10, fat=5)
    assert consistency_problem(t) is None



# -- follow-ups from Jack's review of this branch (2026-11-30) ------------------

def test_impossible_targets_stop_after_one_attempt(db):
    from types import SimpleNamespace
    from pantry.cook import generate_recipe, targets_impossible
    impossible = {"energy_kcal": 600, "protein_g": 35, "carbs_g": 10,
                  "fat_g": 5, "tolerance_pct": 10}
    assert targets_impossible(impossible)
    assert not targets_impossible({"energy_kcal": 600, "protein_g": 40,
                                   "tolerance_pct": 10})
    assert not targets_impossible(None)

    calls = []

    class Qwen:
        def chat_json(self, messages, **kw):
            calls.append(1)
            return {"title": "Chicken", "servings": 1, "instructions": ["cook"],
                    "ingredients": [{"name": "chicken breast", "quantity_g": 150}]}

    class Usda:  # 120 kcal / 100 g, so far from 600 kcal: macros fail
        def food_nutrients(self, fdc_id):
            return {"energy_kcal": 120, "protein_g": 22.5, "carbs_g": 0,
                    "fat_g": 2.6}

        def search_foods(self, name, page_size=5):
            return []

    db.add_items([{"name": "chicken breast", "quantity": 500, "unit": "g"}])
    clients = SimpleNamespace(qwen=Qwen(), usda=Usda(), kroger=None,
                              embeddings=None)
    _, reports = generate_recipe(clients, db, macro_targets=impossible)
    assert len(calls) == 1           # no doomed retries
    assert reports[-1].checks["macros"].status == "failed"


def test_clear_everything_needs_a_second_click(db):
    from pantry.ui import build_ui
    db.add_items([{"name": n} for n in ("a", "b")])
    app = build_ui(None, db)
    clear = next(f for f in app.fns.values() if f.name == "do_clear_inventory").fn
    *_, msg, button, armed = clear(0.0)
    assert len(db.list_items()) == 2 and "can't be undone" in msg
    assert "Click Again" in button["value"] and armed > 0
    *_, msg, button, armed = clear(armed)
    assert db.list_items() == [] and msg == "🧹 Kitchen cleared." and armed == 0.0
