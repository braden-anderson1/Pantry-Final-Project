"""Home page: working navigation buttons and the guided 1-2-3 path."""
from pantry.targets import per_meal_targets


def test_no_click_mixes_python_fn_and_js(db):
    # Gradio 6.32 fails such clicks in the browser ("Parameter `interrupted`
    # is not a valid keyword argument"); that broke every Home button.
    from pantry.ui import build_ui
    app = build_ui(None, db)
    bad = [f.name for f in app.fns.values() if f.fn is not None and f.js]
    assert bad == []


def test_home_steps_empty_kitchen_points_to_step_1(db):
    from pantry.ui import home_steps
    st = home_steps(db)
    assert st["next"] == 1 and "Start here" in st["kitchen"]
    assert "Optional" in st["goals"]


def test_home_steps_with_food_points_to_cooking(db):
    from pantry.ui import home_steps
    db.add_items([{"name": "eggs", "quantity": 6, "unit": "each"}])
    st = home_steps(db)
    assert st["next"] == 3 and "1 item" in st["kitchen"]


def test_home_steps_flags_impossible_targets_as_next_step(db):
    from pantry.ui import home_steps
    db.add_items([{"name": "eggs", "quantity": 6, "unit": "each"}])
    db.set_targets(per_meal_targets(calories=600, protein=35, carbs=10, fat=5,
                                    tolerance=15).to_dict())
    st = home_steps(db)
    assert st["next"] == 2 and "can't all be met" in st["goals"]


def test_home_steps_shows_goals_diet_and_budget(db):
    from pantry.ui import home_steps
    db.set_targets(per_meal_targets(calories=600, protein=40, carbs=60, fat=22,
                                    tolerance=10).to_dict())
    db.set_budget(12)
    db.set_diet({"rules": [], "avoid": ["avocado"]})
    goals = home_steps(db)["goals"]
    assert "600 kcal" in goals and "$12.00" in goals and "avocado" in goals


def test_clearing_zip_falls_back_to_env(db):
    from types import SimpleNamespace
    from pantry.ui import build_ui
    kroger = SimpleNamespace(zip_code="80202", client_id="x")
    app = build_ui(SimpleNamespace(kroger=kroger, qwen=None, usda=None,
                                   embeddings=None), db)
    fn = next(f for f in app.fns.values() if f.name == "do_save_zip").fn
    msg = fn("")
    assert kroger.zip_code == "80202" and "80202" in msg
