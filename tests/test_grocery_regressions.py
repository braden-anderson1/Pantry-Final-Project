"""Regression coverage for inventory subtraction; no live services."""
import math

import pytest

from pantry.grocery import build_shopping_list, subtract_inventory


@pytest.mark.parametrize("quantity,unit,on_hand", [
    (1, "bag", "1 bag"),
    (2, "tubs", "2 tubs"),
    (None, "g", "some"),
])
def test_owned_stock_with_unknown_amount_is_checked_not_bought(quantity, unit, on_hand):
    # Bug bash 2026-11-30: owning "1 block" of cream cheese put 45 g of it on
    # the list to BUY; unknown amounts now go under "Check at Home".
    recipes = [{"ingredients": [{"name": "rice", "quantity_g": 100}]}]
    result = build_shopping_list(recipes, [{"name": "rice", "quantity": quantity,
                                            "unit": unit}], [])
    assert result["kept"]["rice"]["on_hand"] == on_hand
    assert "rice" in result["check"] and "rice" not in result["to_buy"]
    assert any(f"rice — need 100 g; you have {on_hand}" in line
               for line in result["list"])


@pytest.mark.parametrize("quantity,unit", [
    (0, "g"),
    (-10, "g"),
    ("unknown", "g"),
    (float("nan"), "g"),
    (float("inf"), "g"),
    (float("-inf"), "g"),
    (1e308, "kg"),  # finite input can overflow during conversion
])
def test_unusable_stock_keeps_full_need_without_claiming_coverage(quantity, unit):
    recipes = [{"ingredients": [{"name": "rice", "quantity_g": 100}]}]
    inventory = [{"name": "rice", "quantity": quantity, "unit": unit}]

    result = build_shopping_list(recipes, inventory, [])

    assert result["kept"]["rice"]["grams"] == 100
    assert result["kept"]["rice"].get("covered_by") is None
    assert "rice" not in result["covered"]
    assert any("rice — 100 g" in line for line in result["list"])


@pytest.mark.parametrize("names", [
    ("rice", "rice"),
    ("white rice", "long grain rice"),
    ("rice", "white rice"),
    (" WHITE  RICE ", "long grain rice"),
])
@pytest.mark.parametrize("second_quantity,expected_remaining", [(30, 30), (80, 0)])
def test_duplicate_and_alias_stock_is_summed(names, second_quantity, expected_remaining):
    needs = {"rice": {"grams": 100, "names": {"rice"}}}
    inventory = [
        {"name": names[0], "quantity": 40, "unit": "g"},
        {"name": names[1], "quantity": second_quantity / 1000, "unit": "kg"},
        {"name": "basmati rice", "quantity": 500, "unit": "g"},
    ]

    kept, covered = subtract_inventory(needs, inventory, [])

    assert covered == {"rice"}
    if expected_remaining:
        assert kept["rice"]["grams"] == pytest.approx(expected_remaining)
        assert kept["rice"]["covered_by"] == pytest.approx(70)
    else:
        assert kept == {}


@pytest.mark.parametrize("unusable_quantity,unusable_unit", [
    (1, "bag"), (None, "g"), (0, "g"), (-10, "g"),
    (float("nan"), "g"), (float("inf"), "g"), (1e308, "kg"),
])
@pytest.mark.parametrize("unknown_first", [True, False])
def test_mixed_stock_uses_only_positive_finite_convertible_quantities(
    unusable_quantity, unusable_unit, unknown_first,
):
    needs = {"rice": {"grams": 100, "names": {"rice"}}}
    inventory = [
        {"name": "rice", "quantity": unusable_quantity, "unit": unusable_unit},
        {"name": "rice", "quantity": 40, "unit": "g"},
        {"name": "long grain rice", "quantity": 10, "unit": "g"},
    ]
    if not unknown_first:
        inventory.reverse()

    kept, covered = subtract_inventory(needs, inventory, [])

    assert kept["rice"]["grams"] == 50
    assert kept["rice"]["covered_by"] == 50
    assert math.isfinite(kept["rice"]["grams"])
    assert covered == {"rice"}
