"""Cook Now pipeline tests: generation, verification loop, substitutions.
LLM responses are scripted; USDA/Kroger/embeddings are fakes (no network)."""
import pytest

from pantry.cook import (
    build_cook_prompt,
    generate_recipe,
    heat_phrase,
    revise_recipe,
    suggest_substitutes,
)

VALID = {
    "title": "Milk Egg Scramble",
    "servings": 2,
    "ingredients": [
        {"name": "whole milk", "quantity_g": 100},
        {"name": "eggs", "quantity_g": 50},
    ],
    "instructions": ["Mix.", "Cook until set."],
}

INVENTORY = ["whole milk", "eggs", "butter", "onions", "sour cream"]
STAPLES = ["salt", "water"]


class FakeUSDA:
    def search_foods(self, query, page_size=5):
        return [{"fdc_id": 42, "description": query}]

    def food_nutrients(self, fdc_id):
        return {"energy_kcal": 100.0, "protein_g": 10.0, "carbs_g": 20.0,
                "fat_g": 5.0}


class FakeKroger:
    def __init__(self, prices=None):
        self.prices = prices or {"whole milk": 3.0, "eggs": 3.0,
                                 "butter": 4.0, "onions": 1.5,
                                 "sour cream": 2.5}

    def nearest_location(self):
        return {"id": "loc1", "name": "Test Store"}

    def best_price(self, term, location_id=None):
        from pantry.clients.kroger import KrogerError
        if term not in self.prices:
            raise KrogerError(f"No priced Kroger products found for '{term}'.")
        return {"price": self.prices[term], "description": term,
                "product_id": "p", "size": None, "size_unit": None}


class FakeEmbeddings:
    def embed(self, texts):
        return [[0.1] * 16 for _ in texts]  # below threshold -> never matches


class ScriptedQwen:
    def __init__(self, responses):
        self.responses = list(responses)
        self.prompts = []

    def chat_json(self, messages, schema=None, **kw):
        self.prompts.append(messages)
        return self.responses.pop(0)


class ScriptedClients:
    def __init__(self, qwen):
        self.qwen = qwen
        self.usda = FakeUSDA()
        self.kroger = FakeKroger()
        self.embeddings = FakeEmbeddings()


class FakeDB:
    def __init__(self, items, staples=None):
        self.items = items
        self.staples = staples or STAPLES

    def list_items(self):
        return list(self.items)

    def get_staples(self):
        return list(self.staples)


class TestPrompt:
    def test_includes_inventory_staples_and_gram_rule(self):
        items = [{"name": "milk", "quantity": 1, "unit": "carton",
                  "days_left": 5, "storage": "fridge"}]
        prompt = build_cook_prompt(items, STAPLES, heat=0)
        assert "milk" in prompt
        assert "salt" in prompt and "water" in prompt
        assert "grams" in prompt.lower()

    def test_heat_phrases(self):
        assert "no heat" in heat_phrase(0)
        assert "very spicy" in heat_phrase(5)
        assert "medium" in heat_phrase(3)
        assert "spicy" in heat_phrase(4)

    def test_use_soon_sorts_by_days_left(self):
        items = [
            {"name": "milk", "days_left": 9},
            {"name": "yogurt", "days_left": 2},
            {"name": "eggs", "days_left": 5},
        ]
        prompt = build_cook_prompt(items, STAPLES, heat=0, use_soon=True)
        ypos, mpos, epos = prompt.index("yogurt"), prompt.index("milk"), prompt.index("eggs")
        assert ypos < epos < mpos
        assert "use within" in prompt.lower()

    def test_use_soon_with_unknown_expiry(self):
        # None days_left must not crash sorting and should sort last
        items = [
            {"name": "flour", "days_left": None},
            {"name": "milk", "days_left": 3},
        ]
        prompt = build_cook_prompt(items, STAPLES, heat=0, use_soon=True)
        assert prompt.index("milk") < prompt.index("flour")

    def test_budget_and_targets_mentioned_when_given(self):
        prompt = build_cook_prompt(
            [{"name": "milk", "days_left": 3}], STAPLES, heat=1,
            macro_targets={"protein_g": 30}, budget={"max_cost": 5})
        assert "protein" in prompt.lower()
        assert "budget" in prompt.lower() or "$" in prompt


class TestGenerate:
    def test_generates_and_verifies_first_try(self):
        qwen = ScriptedQwen([VALID])
        clients = ScriptedClients(qwen)
        db = FakeDB([{"name": n} for n in INVENTORY])
        recipe, reports = generate_recipe(clients, db)
        assert recipe["title"] == "Milk Egg Scramble"
        assert reports[-1].passed
        assert len(qwen.prompts) == 1

    def test_regenerates_with_feedback_on_failure(self):
        bad = dict(VALID)
        bad["ingredients"] = [{"name": "dragonfruit", "quantity_g": 50}]
        qwen = ScriptedQwen([bad, VALID])
        clients = ScriptedClients(qwen)
        db = FakeDB([{"name": n} for n in INVENTORY])
        recipe, reports = generate_recipe(clients, db)
        assert reports[-1].passed
        assert len(qwen.prompts) == 2
        # second prompt carries the specific error back to the model
        assert any("dragonfruit" in str(m) for m in qwen.prompts[1])

    def test_unverified_after_exhausted_attempts(self):
        bad = dict(VALID)
        bad["ingredients"] = [{"name": "dragonfruit", "quantity_g": 50}]
        qwen = ScriptedQwen([bad, bad, bad])
        clients = ScriptedClients(qwen)
        db = FakeDB([{"name": n} for n in INVENTORY])
        recipe, reports = generate_recipe(clients, db, attempts=3)
        assert not reports[-1].passed
        assert reports[-1].attempts == 3
        assert len(reports) == 3
        assert "dragonfruit" in reports[-1].errors[0]

    def test_empty_inventory_short_circuits(self):
        qwen = ScriptedQwen([])
        clients = ScriptedClients(qwen)
        db = FakeDB([])
        from pantry.cook import CookNowError
        with pytest.raises(CookNowError, match="empty"):
            generate_recipe(clients, db)


class TestScaling:
    def test_no_energy_target_returns_deep_copy(self):
        from pantry.cook import scale_to_energy_target
        out = scale_to_energy_target(VALID, {"total": {"energy_kcal": 100}},
                                     {"protein_g": 30})
        assert out == VALID and out is not VALID

    def test_scales_down_to_energy_target(self):
        from pantry.cook import scale_to_energy_target
        recipe = {"title": "Big", "servings": 1,
                  "ingredients": [{"name": "whole milk", "quantity_g": 200}],
                  "instructions": []}
        macro_data = {"total": {"energy_kcal": 200.0, "protein_g": 10.0,
                                "carbs_g": 20.0, "fat_g": 5.0}}
        out = scale_to_energy_target(recipe, macro_data,
                                     {"energy_kcal": 100, "tolerance_pct": 10})
        # factor = upper bound 110/200 = 0.55 -> 110 g (lands at 110 kcal,
        # inside 90-110)
        assert out["ingredients"][0]["quantity_g"] == 110.0
        assert out["servings"] == 1

    def test_within_tolerance_untouched(self):
        from pantry.cook import scale_to_energy_target
        recipe = {"title": "OK", "servings": 2,
                  "ingredients": [{"name": "eggs", "quantity_g": 100}],
                  "instructions": []}
        macro_data = {"total": {"energy_kcal": 500.0, "protein_g": 1.0,
                                "carbs_g": 1.0, "fat_g": 1.0}}
        out = scale_to_energy_target(recipe, macro_data,
                                     {"energy_kcal": 250, "tolerance_pct": 10})
        assert out["ingredients"][0]["quantity_g"] == 100.0

    def test_scales_on_most_constrained_macro_not_just_energy(self):
        from pantry.cook import scale_to_targets
        recipe = {"title": "Carby", "servings": 1,
                  "ingredients": [{"name": "eggs", "quantity_g": 200}],
                  "instructions": []}
        # energy already within 650 +/- 10% but carbs 55 vs target 40 +/-10%
        macro_data = {"total": {"energy_kcal": 660.0, "protein_g": 30.0,
                                "carbs_g": 55.0, "fat_g": 20.0}}
        out = scale_to_targets(recipe, macro_data,
                               {"energy_kcal": 650, "carbs_g": 40,
                                "tolerance_pct": 10})
        # carbs upper bound factor: 44/55 = 0.8 -> 160g; energy 660*0.8=528
        assert out["ingredients"][0]["quantity_g"] == 160.0

    def test_generate_scales_to_target_without_second_llm_call(self):
        big = {"title": "Huge Batch", "servings": 2,
               "ingredients": [{"name": "whole milk", "quantity_g": 600},
                               {"name": "eggs", "quantity_g": 600}],
               "instructions": ["Mix."]}
        # 120 g food -> 120 kcal? FakeUSDA gives 100 kcal/100g -> total 1200
        # kcal, per serving 600; target 300 +/- 10% = 270-330 -> scale 0.5
        qwen = ScriptedQwen([big])
        clients = ScriptedClients(qwen)
        db = FakeDB([{"name": n} for n in INVENTORY])
        recipe, reports = generate_recipe(
            clients, db,
            macro_targets={"energy_kcal": 300, "tolerance_pct": 10})
        # servings=2 -> per-serving 600; upper bound factor 330/600 = 0.55
        # -> 330 g; per-serving energy = 600*0.55 = 330 (top of tolerance)
        assert recipe["ingredients"][0]["quantity_g"] == 330.0
        assert reports[-1].passed
        assert len(qwen.prompts) == 1  # scaling is math, not a model call

    def test_revise_recipe_swaps_and_reverifies(self):
        revised = dict(VALID)
        revised["ingredients"] = [{"name": "butter", "quantity_g": 30},
                                  {"name": "eggs", "quantity_g": 50}]
        qwen = ScriptedQwen([revised])
        clients = ScriptedClients(qwen)
        db = FakeDB([{"name": n} for n in INVENTORY])
        recipe, reports = revise_recipe(
            clients, db, VALID,
            "Replace whole milk with butter from your inventory and adjust.",
        )
        assert recipe["ingredients"][0]["name"] == "butter"
        assert reports[-1].passed

    def test_suggest_substitutes_draw_from_inventory(self):
        qwen = ScriptedQwen([{
            "substitutes": [
                {"ingredient": "whole milk", "replacement": "sour cream",
                 "reason": "adds tang and creaminess"},
            ]}])
        clients = ScriptedClients(qwen)
        db = FakeDB([{"name": n} for n in INVENTORY])
        subs = suggest_substitutes(clients, db, VALID)
        assert subs[0]["ingredient"] == "whole milk"
        assert subs[0]["replacement"] in INVENTORY
