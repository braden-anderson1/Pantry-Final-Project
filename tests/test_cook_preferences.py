"""Cook Now preferences: base ingredients, free-text request, surprise me,
and a fixed serving count. LLM is scripted; services are fakes."""
import pytest

from pantry.cook import (
    CookNowError,
    build_cook_prompt,
    fit_servings,
    generate_recipe,
    missing_bases,
)
from tests.test_cook import (
    INVENTORY,
    STAPLES,
    VALID,
    FakeDB,
    ScriptedClients,
    ScriptedQwen,
)

ITEMS = [{"name": n} for n in INVENTORY]

ONION_RECIPE = {
    "title": "Onion Eggs",
    "servings": 2,
    "ingredients": [{"name": "onions", "quantity_g": 150},
                    {"name": "eggs", "quantity_g": 100}],
    "instructions": ["Fry onions.", "Add eggs."],
}


class TestPrompt:
    def test_preferences_appear_in_prompt(self):
        prompt = build_cook_prompt(
            ITEMS, STAPLES, must_include=["eggs", "onions"],
            request="potato with some protein", surprise=True, servings=4)
        assert "MUST INCLUDE" in prompt and "eggs, onions" in prompt
        assert "potato with some protein" in prompt
        assert "SURPRISE" in prompt
        assert "exactly 4 serving" in prompt

    def test_no_preferences_no_extra_lines(self):
        prompt = build_cook_prompt(ITEMS, STAPLES)
        assert "MUST INCLUDE" not in prompt
        assert "SURPRISE" not in prompt
        assert "exactly" not in prompt

    def test_fixed_servings_keeps_count_for_macros(self):
        prompt = build_cook_prompt(ITEMS, STAPLES, servings=4,
                                   macro_targets={"protein_g": 30})
        assert "keep the serving count" in prompt
        assert "Adjust the serving count" not in prompt


class TestFitServings:
    def test_rescales_totals_to_requested_count(self):
        out = fit_servings(VALID, 4)  # VALID is 2 servings
        assert out["servings"] == 4
        assert [i["quantity_g"] for i in out["ingredients"]] == [200, 100]
        assert VALID["ingredients"][0]["quantity_g"] == 100  # not mutated

    def test_none_means_model_decides(self):
        assert fit_servings(VALID, None) is VALID

    def test_bad_model_count_just_sets_it(self):
        out = fit_servings({**VALID, "servings": "lots"}, 3)
        assert out["servings"] == 3
        assert out["ingredients"][0]["quantity_g"] == 100


class TestBases:
    def test_missing_bases(self):
        assert missing_bases(VALID, ["eggs"]) == []
        assert missing_bases(VALID, ["eggs", "onions"]) == ["onions"]
        assert missing_bases(VALID, None) == []

    def test_alias_names_count(self):
        recipe = {"ingredients": [{"name": "Large Eggs", "quantity_g": 100}]}
        assert missing_bases(recipe, ["eggs"]) == []

    def test_regenerates_when_base_ignored(self):
        qwen = ScriptedQwen([VALID, ONION_RECIPE])
        recipe, reports = generate_recipe(
            ScriptedClients(qwen), FakeDB(ITEMS), must_include=["onions"])
        assert not reports[0].passed
        assert "Requested base ingredient not used: onions" in reports[0].errors
        assert reports[0].checks["requested"].status == "failed"
        # the error is fed back to the model
        assert "onions" in qwen.prompts[1][0]["content"]
        assert reports[-1].passed
        assert reports[-1].checks["requested"].status == "ok"
        assert recipe["title"] == "Onion Eggs"

    def test_base_must_be_in_inventory(self):
        with pytest.raises(CookNowError, match="ground beef"):
            generate_recipe(ScriptedClients(ScriptedQwen([])), FakeDB(ITEMS),
                            must_include=["ground beef"])

    def test_unverified_if_never_used(self):
        qwen = ScriptedQwen([VALID, VALID, VALID])
        _, reports = generate_recipe(
            ScriptedClients(qwen), FakeDB(ITEMS), must_include=["butter"])
        assert len(reports) == 3 and not reports[-1].passed


class TestGenerate:
    def test_servings_enforced_and_macros_per_serving(self):
        qwen = ScriptedQwen([VALID])
        recipe, reports = generate_recipe(
            ScriptedClients(qwen), FakeDB(ITEMS), servings=4)
        assert recipe["servings"] == 4
        assert sum(i["quantity_g"] for i in recipe["ingredients"]) == 300
        # FakeUSDA: 100 kcal/100 g -> 300 g / 4 servings = 75 kcal
        assert reports[-1].macros["per_serving"]["energy_kcal"] == \
            pytest.approx(75.0)

    def test_surprise_raises_temperature_first_try_only(self):
        temps = []

        class Qwen(ScriptedQwen):
            def chat_json(self, messages, schema=None, **kw):
                temps.append(kw.get("temperature"))
                return super().chat_json(messages, schema)

        generate_recipe(ScriptedClients(Qwen([VALID, ONION_RECIPE])),
                        FakeDB(ITEMS), surprise=True, must_include=["onions"])
        assert temps == [0.8, 0.3]


def test_servings_slider_preference_is_enforced():
    """The Cook Now / Meal Plan servings slider arrives as
    preferences["servings"]; it must rescale like the servings argument."""
    qwen = ScriptedQwen([VALID])  # model answers for 2 servings
    recipe, _ = generate_recipe(ScriptedClients(qwen), FakeDB(ITEMS),
                                preferences={"servings": 6.0})
    assert recipe["servings"] == 6
    assert recipe["ingredients"][0]["quantity_g"] == 300
    prompt = qwen.prompts[0][0]["content"]
    assert prompt.count("Make exactly 6 serving") == 1
