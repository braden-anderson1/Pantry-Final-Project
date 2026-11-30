"""Verification-layer tests: inventory/macros/price checks, regenerate logic."""
import pytest

from pantry.clients.base import MissingKeyError
from pantry.clients.kroger import KrogerError
from pantry.clients.usda import USDAMissingKeyError
from pantry.verify import VerifyReport, verify_recipe

USDA_MACROS = {"energy_kcal": 100.0, "protein_g": 10.0, "carbs_g": 20.0, "fat_g": 5.0}

RECIPE = {
    "title": "Test Bowl",
    "servings": 2,
    "ingredients": [
        {"name": "whole milk", "quantity_g": 100},
        {"name": "eggs", "quantity_g": 50},
    ],
    "instructions": ["Mix.", "Cook."],
}

INVENTORY = ["whole milk", "eggs", "butter"]
STAPLES = ["salt", "water"]


def make_recipe(**overrides) -> dict:
    import copy
    recipe = copy.deepcopy(RECIPE)
    recipe.update(overrides)
    return recipe


class FakeUSDA:
    def __init__(self, macros=None, missing_key=False, no_data_for=()):
        self.macros = macros or USDA_MACROS
        self.missing_key = missing_key
        self.no_data_for = set(no_data_for)
        self.searched = []

    def search_foods(self, query, page_size=5):
        if self.missing_key:
            raise USDAMissingKeyError("no key")
        self.searched.append(query)
        return [{"fdc_id": 42, "description": query, "data_type": "SR", "brand": None}]

    def food_nutrients(self, fdc_id):
        if self.missing_key:
            raise USDAMissingKeyError("no key")
        # "*" = USDA has no macros for anything (exact entries included)
        if fdc_id in self.no_data_for or "*" in self.no_data_for:
            return {"energy_kcal": None, "protein_g": None, "carbs_g": None, "fat_g": None}
        return dict(self.macros)


class FakeKroger:
    def __init__(self, prices=None, missing_key=False, no_price_for=()):
        self.prices = prices or {}
        self.missing_key = missing_key
        self.no_price_for = set(no_price_for)
        self.looked = []

    def nearest_location(self):
        if self.missing_key:
            raise MissingKeyError("no creds")
        return {"id": "loc1", "name": "Test Store"}

    def best_price(self, term, location_id=None):
        if self.missing_key:
            raise MissingKeyError("no creds")
        self.looked.append(term)
        if term in self.no_price_for:
            raise KrogerError(f"No priced Kroger products found for '{term}'.")
        return {"price": self.prices.get(term, 3.0), "description": term,
                "product_id": "p1", "size": None, "size_unit": None}


class NoZipKroger(FakeKroger):
    """A Kroger client with no store ZIP configured."""

    def nearest_location(self):
        from pantry.clients.kroger import KrogerError as KE
        raise KE(
            "No store ZIP code configured. Set KROGER_ZIP_CODE in .env or "
            "choose a location in the Targets & Budget tab.")


class FakeEmbeddings:
    def embed(self, texts):
        return [[0.5] * 8 for _ in texts]  # never the deciding factor in these tests


def make_clients(usda=None, kroger=None):
    return (usda or FakeUSDA(), kroger or FakeKroger())


class TestPassingRecipe:
    def test_all_checks_pass(self):
        usda, kroger = make_clients()
        report = verify_recipe(
            RECIPE, inventory=INVENTORY, staples=STAPLES,
            usda_client=usda, kroger_client=kroger, attempts=2)
        assert report.passed
        assert report.attempts == 2
        assert report.checks["inventory"].status == "ok"
        assert report.checks["macros"].status == "ok"
        assert report.checks["price"].status == "ok"
        # totals: 100g milk + 50g eggs of the fake food
        assert report.macros["total"]["energy_kcal"] == pytest.approx(150.0)
        assert report.macros["per_serving"]["protein_g"] == pytest.approx(7.5)
        assert report.cost_total == pytest.approx(6.0)

    def test_staples_ingredients_pass_inventory(self):
        recipe = make_recipe()
        recipe["ingredients"] = [{"name": "salt", "quantity_g": 5}]
        usda, kroger = make_clients()
        report = verify_recipe(
            recipe, inventory=INVENTORY, staples=STAPLES,
            usda_client=usda, kroger_client=kroger)
        assert report.passed
        assert report.checks["inventory"].detail == []


class TestInventoryCheck:
    def test_missing_ingredient_fails_with_specific_name(self):
        recipe = make_recipe()
        recipe["ingredients"].append({"name": "dragonfruit", "quantity_g": 50})
        usda, kroger = make_clients()
        report = verify_recipe(
            recipe, inventory=INVENTORY, staples=STAPLES,
            usda_client=usda, kroger_client=kroger)
        assert not report.passed
        assert report.checks["inventory"].status == "failed"
        assert "dragonfruit" in report.checks["inventory"].detail[0]
        assert "dragonfruit" in report.errors[0]

    def test_alias_ingredient_matches_inventory(self):
        recipe = make_recipe()
        recipe["ingredients"] = [{"name": "scallions", "quantity_g": 20}]
        usda, kroger = make_clients()
        report = verify_recipe(
            recipe, inventory=["green onions"], staples=STAPLES,
            usda_client=usda, kroger_client=kroger)
        assert report.checks["inventory"].status == "ok"


class TestMacroCheck:
    def test_target_within_tolerance_passes(self):
        usda, kroger = make_clients()
        report = verify_recipe(
            RECIPE, inventory=INVENTORY, staples=STAPLES,
            usda_client=usda, kroger_client=kroger,
            macro_targets={"protein_g": 7.5, "tolerance_pct": 10})
        assert report.checks["macros"].status == "ok"
        assert report.passed

    def test_target_exceeded_fails_with_numbers(self):
        usda, kroger = make_clients()
        report = verify_recipe(
            RECIPE, inventory=INVENTORY, staples=STAPLES,
            usda_client=usda, kroger_client=kroger,
            macro_targets={"protein_g": 3.0, "tolerance_pct": 10})
        assert report.checks["macros"].status == "failed"
        detail = " ".join(report.checks["macros"].detail)
        assert "7.5" in detail and "3.0" in detail and "protein" in detail

    def test_missing_usda_data_fails_naming_ingredient(self):
        usda, kroger = make_clients(usda=FakeUSDA(no_data_for={"*"}))
        report = verify_recipe(
            RECIPE, inventory=INVENTORY, staples=STAPLES,
            usda_client=usda, kroger_client=kroger)
        assert report.checks["macros"].status == "failed"
        assert "no USDA macro data" in report.checks["macros"].detail[0]

    def test_missing_usda_key_marks_unavailable_not_failed(self):
        usda, kroger = make_clients(usda=FakeUSDA(missing_key=True))
        report = verify_recipe(
            RECIPE, inventory=INVENTORY, staples=STAPLES,
            usda_client=usda, kroger_client=kroger)
        assert report.checks["macros"].status == "unavailable"
        assert report.checks["macros"].detail[0].lower().startswith("unavailable")
        assert not report.passed  # intentional: all checks must be ok
        assert report.errors == report.checks["macros"].detail


class TestPriceCheck:
    def test_over_budget_fails_with_amounts(self):
        usda, kroger = make_clients()
        report = verify_recipe(
            RECIPE, inventory=INVENTORY, staples=STAPLES,
            usda_client=usda, kroger_client=kroger,
            budget={"max_cost": 5.0})
        assert report.checks["price"].status == "failed"
        detail = " ".join(report.checks["price"].detail)
        assert "6.0" in detail and "5.0" in detail
        assert report.cost_total == pytest.approx(6.0)

    def test_within_budget_passes(self):
        usda, kroger = make_clients()
        report = verify_recipe(
            RECIPE, inventory=INVENTORY, staples=STAPLES,
            usda_client=usda, kroger_client=kroger,
            budget={"max_cost": 10.0})
        assert report.checks["price"].status == "ok"
        assert report.passed

    def test_unpriced_ingredient_fails_naming_it(self):
        usda, kroger = make_clients(kroger=FakeKroger(
            prices={"whole milk": 3.0}, no_price_for={"eggs"}))
        report = verify_recipe(
            RECIPE, inventory=INVENTORY, staples=STAPLES,
            usda_client=usda, kroger_client=kroger)
        assert report.checks["price"].status == "failed"
        assert "eggs" in report.checks["price"].detail[0]

    def test_missing_kroger_key_marks_unavailable(self):
        usda, kroger = make_clients(kroger=FakeKroger(missing_key=True))
        report = verify_recipe(
            RECIPE, inventory=INVENTORY, staples=STAPLES,
            usda_client=usda, kroger_client=kroger)
        assert report.checks["price"].status == "unavailable"
        assert not report.passed  # incomplete verification must not pass
        assert report.errors == report.checks["price"].detail

    def test_no_store_zip_marks_unavailable_not_failed(self):
        usda, kroger = make_clients(kroger=NoZipKroger())
        report = verify_recipe(
            RECIPE, inventory=INVENTORY, staples=STAPLES,
            usda_client=usda, kroger_client=kroger)
        assert report.checks["price"].status == "unavailable"
        assert "zip" in report.checks["price"].detail[0].lower()
        assert not report.passed  # a store is required to verify prices
        assert report.errors == report.checks["price"].detail


class TestReportShape:
    def test_sources_are_documented(self):
        usda, kroger = make_clients()
        report = verify_recipe(
            RECIPE, inventory=INVENTORY, staples=STAPLES,
            usda_client=usda, kroger_client=kroger)
        assert any("USDA" in s for s in report.sources)
        assert any("Kroger" in s for s in report.sources)

    def test_errors_collect_all_failures(self):
        recipe = make_recipe()
        recipe["ingredients"] = [
            {"name": "dragonfruit", "quantity_g": 10},
            {"name": "unicorn", "quantity_g": 10},
        ]
        usda, kroger = make_clients()
        report = verify_recipe(
            recipe, inventory=INVENTORY, staples=STAPLES,
            usda_client=usda, kroger_client=kroger)
        assert len(report.errors) == 2
        assert any("dragonfruit" in e for e in report.errors)
        assert any("unicorn" in e for e in report.errors)
