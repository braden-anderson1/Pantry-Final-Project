"""Reverse Engineer tests: dish identification, home recipe, inventory compare.
Vision/LLM scripted; USDA/Kroger/embeddings fake (no network)."""
import pytest

from pantry.reverse import (
    RE_DISH_SCHEMA,
    compare_to_inventory,
    identify_dish,
    reverse_engineer,
    to_buy_list,
)

DISHRECOG = {"dish": "Pad Thai", "description": "stir-fried rice noodles"}

RECIPE = {
    "title": "Home Pad Thai",
    "servings": 2,
    "ingredients": [
        {"name": "rice noodles", "quantity_g": 200},
        {"name": "eggs", "quantity_g": 50},
        {"name": "scallions", "quantity_g": 30},
        {"name": "fish sauce", "quantity_g": 15},
        {"name": "peanuts", "quantity_g": 20},
    ],
    "instructions": ["Soak noodles.", "Stir-fry everything."],
}

INVENTORY = ["eggs", "green onions", "peanuts", "chicken breast"]
STAPLES = ["salt", "water"]


class FakeUSDA:
    def search_foods(self, query, page_size=5):
        return [{"fdc_id": 1, "description": query}]

    def food_nutrients(self, fdc_id):
        return {"energy_kcal": 100.0, "protein_g": 10.0, "carbs_g": 20.0,
                "fat_g": 5.0}


class FakeKroger:
    def nearest_location(self):
        return {"id": "loc1"}

    def best_price(self, term, location_id=None):
        return {"price": 2.5, "description": term, "product_id": "p",
                "size": None, "size_unit": None}


class FakeEmbeddings:
    """Deterministic fake: only identical text pairs score >= 0.92."""

    def embed(self, texts):
        import hashlib, math

        def unit(t):
            h = hashlib.sha256(t.encode()).digest()
            v = [b / 255 for b in h[:32]]
            n = math.sqrt(sum(x * x for x in v)) or 1.0
            return [x / n for x in v]

        return [unit(t) for t in texts]


class ScriptedQwen:
    def __init__(self, responses):
        self.responses = list(responses)
        self.prompts = []

    def chat_json(self, messages, schema=None, **kw):
        self.prompts.append(messages)
        return self.responses.pop(0)

    def vision_json(self, images, prompt, schema=None, **kw):
        self.prompts.append((images, prompt))
        return self.responses.pop(0)


class ScriptedClients:
    def __init__(self, qwen):
        self.qwen = qwen
        self.usda = FakeUSDA()
        self.kroger = FakeKroger()
        self.embeddings = FakeEmbeddings()


class FakeDB:
    def list_items(self):
        return [{"name": n, "quantity": 1, "unit": "each",
                 "days_left": 10, "storage": "fridge"} for n in INVENTORY]

    def get_staples(self):
        return list(STAPLES)


class TestIdentify:
    def test_identifies_dish_from_photo(self):
        qwen = ScriptedQwen([DISHRECOG])
        clients = ScriptedClients(qwen)
        dish = identify_dish(clients, "data:image/png;base64,AA==")
        assert dish["dish"] == "Pad Thai"
        assert len(qwen.prompts) == 1

    def test_identify_schema_demands_dish_field(self):
        assert "dish" in RE_DISH_SCHEMA["properties"]


class TestCompare:
    def test_have_missing_to_buy(self):
        result = compare_to_inventory(RECIPE, INVENTORY, STAPLES,
                                      embeddings=FakeEmbeddings())
        have = {i["name"] for i in result["have"]}
        missing = {i["name"] for i in result["missing"]}
        assert have == {"eggs", "scallions", "peanuts"}  # alias scallions
        assert missing == {"rice noodles", "fish sauce"}
        assert result["to_buy"] == result["missing"]  # to-buy = what's missing

    def test_to_buy_list_format(self):
        result = compare_to_inventory(RECIPE, INVENTORY, STAPLES,
                                      embeddings=FakeEmbeddings())
        text = to_buy_list(result)
        assert "rice noodles" in text
        assert "fish sauce" in text
        assert "eggs" not in text

    def test_empty_inventory_yields_all_missing(self):
        result = compare_to_inventory(RECIPE, [], STAPLES,
                                      embeddings=FakeEmbeddings())
        assert len(result["missing"]) == len(RECIPE["ingredients"])


class TestReverseEngineer:
    def test_full_flow_generates_and_compares(self):
        qwen = ScriptedQwen([DISHRECOG, RECIPE])
        clients = ScriptedClients(qwen)
        db = FakeDB()
        out = reverse_engineer(clients, db, "data:image/png;base64,AA==")
        assert out["dish"]["dish"] == "Pad Thai"
        assert out["recipe"]["title"] == "Home Pad Thai"
        assert out["report"].passed  # macros + price verified
        assert {i["name"] for i in out["comparison"]["missing"]} == {
            "rice noodles", "fish sauce"}
        assert len(qwen.prompts) == 2

    def test_comparison_uses_aliases(self):
        qwen = ScriptedQwen([DISHRECOG, RECIPE])
        clients = ScriptedClients(qwen)
        db = FakeDB()
        out = reverse_engineer(clients, db, "x")
        have_names = {i["name"] for i in out["comparison"]["have"]}
        assert "scallions" in have_names  # matched inventory green onions
