"""Goals tab: carbs fill in, the live goal check, and Balance for Me.
Marco's goals on 2026-11-30 (600 kcal, 40 P, 100 C, 10 F, 15%) added up
on paper but failed all 7 meal-plan recipes on fat."""
from pantry.targets import balance_carbs, goal_warnings, suggest_balanced
from pantry.ui import goal_check_text


def test_carbs_fill_the_calories_left():
    assert balance_carbs(600, 40, 10) == 88          # (600-160-90)/4
    assert balance_carbs(600, 100, 40) == 0          # never negative
    assert balance_carbs(0, 40, 10) is None          # nothing to fill from


def test_marcos_goals_warn_about_fat_and_margin():
    w = goal_warnings(600, 40, 100, 10, 15)
    assert any("Fat is only 15%" in x for x in w)
    assert any("±1.5 g" in x for x in w)


def test_balanced_goals_are_clean():
    v = suggest_balanced(600, 40, 100, 10)
    assert v == {"energy_kcal": 600, "protein_g": 40, "carbs_g": 72, "fat_g": 17}
    assert goal_warnings(600, 40, 72, 17, 20) == []


def test_protein_capped_and_calories_inferred():
    v = suggest_balanced(0, 80, 20, 5)               # no calorie goal
    assert v["energy_kcal"] == 445
    assert v["protein_g"] * 4 / v["energy_kcal"] <= 0.35
    assert v["fat_g"] * 9 / v["energy_kcal"] >= 0.20


def test_numbers_that_dont_add_up_are_flagged():
    assert any("add up to about" in x for x in goal_warnings(600, 20, 20, 5, 10))


def test_goal_check_text():
    assert goal_check_text(0, 0, 0, 0, 10) == ""
    assert goal_check_text(600, 40, 72, 17, 20).startswith("✅")
    assert goal_check_text(600, 40, 100, 10, 15).startswith("⚠️")


def test_goal_boxes_are_wired(db):
    """Edits to calories/protein/fat refill carbs; Balance updates all six.
    Uses .input, so the boxes updating each other can't loop."""
    from pantry.ui import build_ui
    app = build_ui(None, db)
    names = [f.name for f in app.fns.values()]
    assert names.count("fill_carbs") == 3
    assert names.count("fill_calories") == 1
    balance = [f for f in app.fns.values() if f.name == "do_balance"]
    assert len(balance) == 1 and len(balance[0].outputs) == 6
