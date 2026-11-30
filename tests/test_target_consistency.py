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
