"""Grocery planning tests: merging, unit normalization, inventory
subtraction, section grouping, drop-check. Pure logic, no network."""
import pytest

from pantry.grocery import (
    aggregate_needs,
    build_shopping_list,
    section_for,
    subtract_inventory,
)
from pantry.units import to_grams

RECIPES = [
    {"title": "A", "servings": 2, "ingredients": [
        {"name": "eggs", "quantity_g": 200},
        {"name": "scallions", "quantity_g": 30},
    ], "instructions": []},
    {"title": "B", "servings": 2, "ingredients": [
        {"name": "eggs", "quantity_g": 100},
        {"name": "green onions", "quantity_g": 20},
        {"name": "chicken breast", "quantity_g": 300},
    ], "instructions": []},
]

INVENTORY = [
    {"name": "eggs", "quantity": 8, "unit": "each", "days_left": 12,
     "storage": "fridge"},
    {"name": "chicken breast", "quantity": 0.5, "unit": "kg",
     "days_left": 3, "storage": "fridge"},
]
STAPLES = ["salt", "water"]


class FakeEmbeddings:
    def embed(self, texts):
        import hashlib, math

        def unit(t):
            h = hashlib.sha256(t.encode()).digest()
            v = [b / 255 for b in h[:32]]
            n = math.sqrt(sum(x * x for x in v)) or 1.0
            return [x / n for x in v]

        return [unit(t) for t in texts]


class TestUnits:
    def test_grams_and_kg(self):
        assert to_grams("eggs", 2, "kg") == 2000
        assert to_grams("eggs", 500, "g") == 500

    def test_liquids(self):
        assert to_grams("milk", 1, "liter") == 1000
        assert to_grams("milk", 500, "ml") == 500

    def test_common_each_items(self):
        assert to_grams("eggs", 8, "each") == 400  # 50 g per egg
        assert to_grams("chicken breast", 2, "each") == 360  # 180 g each
        assert to_grams("onion", 1, "each") == 150

    def test_unknown_unit_returns_none(self):
        assert to_grams("truffle", 1, "carton") is None


class TestAggregate:
    def test_merges_duplicates_and_aliases(self):
        needs = aggregate_needs(RECIPES)
        assert needs["egg"]["grams"] == 300  # normalized singular key
        # scallions + green onions merged into one canonical line
        key = next(k for k in needs if "green onion" in k)
        assert needs[key]["grams"] == 50
        assert needs[key]["names"] == {"scallions", "green onions"}
        assert needs["chicken breast"]["grams"] == 300

    def test_no_dropped_ingredients(self):
        needs = aggregate_needs(RECIPES)
        all_names = {n for group in needs.values() for n in group["names"]}
        assert all_names == {"eggs", "scallions", "green onions",
                             "chicken breast"}


class TestSubtract:
    def test_subtracts_inventory_coverage(self):
        needs = aggregate_needs(RECIPES)
        kept, covered = subtract_inventory(needs, INVENTORY, STAPLES)
        # eggs: 300g needed, 400g on hand -> fully covered line disappears
        # (needs keys are normalized: "egg")
        assert "egg" not in {k for k in kept}
        assert "egg" in covered
        # chicken: 300g needed, 500g on hand -> covered
        assert "chicken breast" not in {k for k in kept}
        # scallions not in inventory -> still needed (grouped under the
        # canonical "green onions" line after alias merging)
        scallion_key = next(k for k in kept if "green onion" in k)
        assert kept[scallion_key]["grams"] == 50

    def test_partial_coverage_reduces_grams(self):
        needs = {"peanuts": {"grams": 200, "names": {"peanuts"}}}
        inv = [{"name": "peanuts", "quantity": 50, "unit": "g", "days_left": 9,
                "storage": "pantry"}]
        kept, _ = subtract_inventory(needs, inv, STAPLES)
        assert kept["peanuts"]["grams"] == 150

    def test_staples_never_on_shopping_list(self):
        needs = {"salt": {"grams": 10, "names": {"salt"}},
                 "water": {"grams": 500, "names": {"water"}}}
        kept, covered = subtract_inventory(needs, [], STAPLES)
        assert kept == {}
        assert covered == {"salt", "water"}  # covered by staples (drop-check)

    def test_mixed_staple_and_real_needs(self):
        needs = {"salt": {"grams": 10, "names": {"salt"}},
                 "chicken breast": {"grams": 300, "names": {"chicken breast"}}}
        kept, covered = subtract_inventory(needs, [], STAPLES)
        assert "salt" not in kept
        assert "chicken breast" in kept
        assert "salt" in covered


class TestSections:
    @pytest.mark.parametrize("name,expected", [
        ("broccoli", "produce"), ("onions", "produce"),
        ("whole milk", "dairy"), ("eggs", "dairy"), ("butter", "dairy"),
        ("chicken breast", "meat"), ("ground beef", "meat"),
        ("all-purpose flour", "pantry"), ("rice", "pantry"),
        ("cooking oil", "pantry"), ("frozen peas", "frozen"),
        ("bread", "bakery"), ("truffle", "other"),
    ])
    def test_section_for(self, name, expected):
        assert section_for(name) == expected


class TestBuildShoppingList:
    def test_full_pipeline_and_drop_check(self):
        result = build_shopping_list(RECIPES, INVENTORY, STAPLES,
                                     embeddings=FakeEmbeddings())
        assert result["merged"] == 3  # eggs, green onions (aliases), chicken
        # every aggregated need is either kept on the list or was covered
        for key in result["needs"]:
            assert key in result["kept"] or key in result["covered"]

    def test_grouping_present_in_output(self):
        result = build_shopping_list(RECIPES, INVENTORY, STAPLES,
                                     embeddings=FakeEmbeddings())
        lines = result["list"]
        assert any("produce" in l.lower() for l in lines)
        # eggs + chicken are covered by inventory -> dairy/meat sections absent
        assert not any("dairy" in l.lower() for l in lines)
        assert any("green onions" in l and "50 g" in l for l in lines)
