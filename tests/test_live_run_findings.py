"""Regressions for bugs found by running the app against the live class
Qwen + Nemotron services (see docs/BUG_LOG.md, "live run" rows)."""
from __future__ import annotations

import pytest

from pantry.budget import SwapsUnavailable, cheaper_swaps
from pantry.grocery import build_shopping_list
from pantry.matching import lexical_conflict, match_all, normalize_name
from pantry.reverse import compare_to_inventory
from pantry.units import to_grams


class FakeEmbeddings:
    """Scores every pair 0.95 — i.e. the model would 'match' anything, so
    only the lexical guard can stop a wrong match."""

    def embed(self, texts):
        return [[1.0, 0.0] for _ in texts]


INVENTORY = ["eggs", "spinach", "chicken breast", "white rice",
             "cheddar cheese", "yellow onion", "green onions"]
STAPLES = ["salt", "black pepper", "cooking oil", "water"]


class TestNormalizeName:
    @pytest.mark.parametrize("raw,expected", [
        ("Large Eggs", "egg"),
        ("Scallions (Green Onions)", "scallion"),
        ("Cooked Jasmine Rice (chilled)", "jasmine rice"),
        ("chicken breast, cubed", "chicken breast"),
        ("Fresh Spinach", "spinach"),
        ("whole milk", "whole milk"),      # meaning-bearing word kept
        ("ground beef", "ground beef"),
        ("large", "large"),                # never empties a name
    ])
    def test_llm_styled_names(self, raw, expected):
        assert normalize_name(raw) == expected


class TestMatching:
    def test_llm_names_match_inventory(self):
        names = ["Large Eggs", "Scallions (Green Onions)", "Fresh Spinach"]
        got = [r.matched_name for r in match_all(names, INVENTORY, STAPLES)]
        assert got == ["eggs", "green onions", "spinach"]

    def test_white_pepper_never_matches_white_rice(self):
        [r] = match_all(["White Pepper"], INVENTORY, STAPLES,
                        embeddings=FakeEmbeddings())
        assert r.matched_name != "white rice"

    def test_shared_modifier_different_head_conflicts(self):
        assert lexical_conflict("white pepper", "white rice")
        assert lexical_conflict("chicken thigh", "chicken breast")
        assert not lexical_conflict("cheddar", "cheddar cheese")
        assert not lexical_conflict("scallions", "green onions")

    def test_reverse_engineer_compare_uses_fixed_matching(self):
        recipe = {"ingredients": [
            {"name": "Large Eggs", "quantity_g": 100},
            {"name": "Scallions (Green Onions)", "quantity_g": 30},
            {"name": "White Pepper", "quantity_g": 1},
        ]}
        cmp_ = compare_to_inventory(recipe, INVENTORY, STAPLES,
                                    embeddings=FakeEmbeddings())
        have = {h["name"]: h["matched_to"] for h in cmp_["have"]}
        assert have.get("Large Eggs") == "eggs"
        assert have.get("Scallions (Green Onions)") == "green onions"
        assert have.get("White Pepper") != "white rice"


class TestUnits:
    @pytest.mark.parametrize("name,qty,unit,grams", [
        ("eggs", 6, "count", 300),
        ("eggs", 6, "ct", 300),
        ("yellow onion", 2, "count", 300),    # head noun -> onion
        ("green onions", 1, "bunch", 100),
        ("green onions", 3, "each", 45),      # alias synonym -> scallion
        ("cilantro", 1, "bunch", 60),
    ])
    def test_counts_and_bunches(self, name, qty, unit, grams):
        assert to_grams(name, qty, unit) == pytest.approx(grams)

    def test_unknown_still_unknown(self):
        assert to_grams("cheddar cheese", 1, "block") is None

    def test_shopping_list_subtracts_counted_stock(self):
        inventory = [
            {"name": "eggs", "quantity": 6, "unit": "count"},
            {"name": "yellow onion", "quantity": 2, "unit": "count"},
            {"name": "spinach", "quantity": 150, "unit": "g"},
        ]
        recipes = [{"ingredients": [
            {"name": "eggs", "quantity_g": 220},
            {"name": "onion", "quantity_g": 240},
            {"name": "spinach", "quantity_g": 250},
        ]}]
        out = build_shopping_list(recipes, inventory, STAPLES)
        text = "\n".join(out["list"])
        assert "eggs" not in text and "onion" not in text
        assert "spinach — 100 g (need 250 g, you have 150 g)" in text




class TestSwapsWithoutPrices:
    def test_missing_kroger_is_reported_not_silent(self):
        class DB:
            def list_items(self):
                return [{"name": "chicken breast"}]

            def get_staples(self):
                return []

        class Clients:
            usda = None
            kroger = None
            embeddings = None
            qwen = None

        recipe = {"title": "x", "servings": 1, "ingredients": [
            {"name": "chicken breast", "quantity_g": 200}]}
        with pytest.raises(SwapsUnavailable, match="KROGER"):
            cheaper_swaps(Clients(), DB(), recipe)


def test_cook_now_recipe_panel_can_omit_report():
    """Cook Now shows the report in its own panel; the recipe panel must not
    repeat it (it was rendered twice in the live UI)."""
    from pantry.cook import format_recipe_markdown
    from pantry.verify import CheckResult, VerifyReport

    report = VerifyReport(passed=False, checks={"inventory": CheckResult("ok")},
                          errors=[], attempts=1, macros=None,
                          cost_total=None, sources=[])
    recipe = {"title": "T", "servings": 1,
              "ingredients": [{"name": "eggs", "quantity_g": 100}]}
    assert "Verification report" in format_recipe_markdown(recipe, report)
    assert "Verification report" not in format_recipe_markdown(
        recipe, report, include_report=False)


def test_null_replacement_is_valid_and_dropped():
    """Live Qwen answers "nothing fits" with replacement: null. That must
    pass the schema (it failed 3x and errored the whole feature) and simply
    produce no suggestion."""
    import jsonschema

    from pantry.budget import SWAPS_SCHEMA
    from pantry.cook import SUBSTITUTE_SCHEMA, suggest_substitutes

    reply = {"substitutes": [
        {"ingredient": "chicken breast", "replacement": None,
         "reason": "No other protein."},
        {"ingredient": "cheddar cheese", "replacement": "eggs", "reason": None},
        {"ingredient": "eggs", "replacement": "eggs", "reason": "same"},
    ]}
    jsonschema.validate(reply, SUBSTITUTE_SCHEMA)
    jsonschema.validate({"swaps": reply["substitutes"]}, SWAPS_SCHEMA)

    class Qwen:
        def chat_json(self, messages, schema=None, **kw):
            jsonschema.validate(reply, schema)
            return reply

    class Clients:
        qwen = Qwen()

    class DB:
        def list_items(self):
            return [{"name": "eggs"}, {"name": "chicken breast"}]

    subs = suggest_substitutes(Clients(), DB(), {"ingredients": []})
    assert subs == [{"ingredient": "cheddar cheese", "replacement": "eggs",
                     "reason": ""}]


class TestUSDALive:
    """Found once a real USDA key was configured."""

    def test_query_drops_parentheses_that_usda_rejects(self):
        from pantry.clients.usda import clean_query
        assert clean_query("Cooked Jasmine Rice (chilled)") == "Cooked Jasmine Rice"
        assert clean_query("chicken breast, cubed") == "chicken breast"
        assert clean_query("(note only)") == ""

    def test_search_url_has_no_parentheses(self, monkeypatch):
        import pantry.clients.usda as usda

        seen = []

        class Resp:
            def json(self):
                return {"foods": []}

        monkeypatch.setattr(usda, "http_request",
                            lambda method, url, **kw: seen.append(url) or Resp())
        usda.USDAClient("k").search_foods("Cooked Jasmine Rice (chilled)")
        assert "%28" not in seen[0] and "(" not in seen[0]

    def test_energy_falls_back_to_atwater(self):
        from pantry.clients.usda import USDAClient
        food = {"foodNutrients": [
            {"nutrient": {"number": "958"}, "amount": 32.0},
            {"nutrient": {"number": "203"}, "amount": 1.8},
        ]}
        assert USDAClient("k")._extract_macros(food)["energy_kcal"] == 32.0

    def test_branded_hit_without_kcal_is_skipped(self):
        from pantry.verify import compute_macro_totals

        class USDA:
            def search_foods(self, name, page_size=5):
                return [{"fdc_id": 1, "data_type": "Branded"},
                        {"fdc_id": 2, "data_type": "Survey (FNDDS)"}]

            def food_nutrients(self, fdc_id):
                if fdc_id == 1:
                    return {"energy_kcal": None, "protein_g": None,
                            "carbs_g": None, "fat_g": None}
                return {"energy_kcal": 32.0, "protein_g": 1.8,
                        "carbs_g": 7.3, "fat_g": 0.2}

        out = compute_macro_totals(
            [{"name": "green onions", "quantity_g": 100}], 1, USDA())
        assert out["errors"] == []
        assert out["total"]["energy_kcal"] == pytest.approx(32.0)


@pytest.mark.parametrize("name,fdc", [
    ("Large Eggs", 171287),               # not the 571 kcal branded "EGGS"
    ("white rice", 168877),               # raw: recipes give uncooked weight
    ("Cooked Jasmine Rice (chilled)", 168878),
    ("Scallions (Green Onions)", 170005),
    ("cooking oil", 172336),              # search returned plantain
    ("bell pepper", None),                # never black pepper
    ("Toasted Sesame Oil", None),         # unknown -> search fallback
])
def test_common_ingredients_use_exact_usda_entries(name, fdc):
    from pantry.verify import common_fdc_id
    assert common_fdc_id(name) == fdc


def test_common_ingredient_skips_search():
    from pantry.verify import compute_macro_totals

    class USDA:
        def search_foods(self, *a, **k):
            raise AssertionError("search should not run for eggs")

        def food_nutrients(self, fdc_id):
            assert fdc_id == 171287
            return {"energy_kcal": 143.0, "protein_g": 12.6,
                    "carbs_g": 0.7, "fat_g": 9.5}

    out = compute_macro_totals([{"name": "eggs", "quantity_g": 200}], 2, USDA())
    assert out["per_serving"]["energy_kcal"] == pytest.approx(143.0)
