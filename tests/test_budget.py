"""Budget & cheaper-swaps tests: pricing, swap proposals, re-verification."""
import pytest

from pantry.budget import apply_swap, cheaper_swaps, ingredient_prices

RECIPE = {
    "title": "Chicken Bowl",
    "servings": 2,
    "ingredients": [
        {"name": "chicken breast", "quantity_g": 300},
        {"name": "potatoes", "quantity_g": 300},
        {"name": "whole milk", "quantity_g": 100},
    ],
    "instructions": ["Cook."],
}

PRICES = {"chicken breast": 8.0, "potatoes": 1.5, "whole milk": 2.5}


class FakeUSDA:
    def search_foods(self, query, page_size=5):
        return [{"fdc_id": 1, "description": query}]

    def food_nutrients(self, fdc_id):
        return {"energy_kcal": 100.0, "protein_g": 10.0, "carbs_g": 20.0,
                "fat_g": 5.0}


class FakeKroger:
    def __init__(self, prices=None):
        self.prices = prices or PRICES

    def nearest_location(self):
        return {"id": "loc1"}

    def best_price(self, term, location_id=None):
        from pantry.clients.kroger import KrogerError
        if term not in self.prices:
            raise KrogerError(f"No priced Kroger products found for '{term}'.")
        return {"price": self.prices[term], "description": term,
                "product_id": "p", "size": None, "size_unit": None}


class FakeEmbeddings:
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


class ScriptedClients:
    def __init__(self, qwen):
        self.qwen = qwen
        self.usda = FakeUSDA()
        self.kroger = FakeKroger()
        self.embeddings = FakeEmbeddings()
        self.db_staples = {"salt", "water"}


class FakeDB:
    def list_items(self):
        return [{"name": "chicken breast", "quantity": 2, "unit": "each",
                 "days_left": 3, "storage": "fridge"}]

    def get_staples(self):
        return ["salt", "water"]


class TestIngredientPrices:
    def test_prices_listed_with_unknowns(self):
        clients = ScriptedClients(ScriptedQwen([]))
        rows = ingredient_prices(clients, RECIPE)
        by_name = {r["name"]: r["price"] for r in rows}
        assert by_name["chicken breast"] == 8.0
        assert by_name["potatoes"] == 1.5

    def test_total_implied(self):
        clients = ScriptedClients(ScriptedQwen([]))
        rows = ingredient_prices(clients, RECIPE)
        assert sum(r["price"] for r in rows) == pytest.approx(12.0)


class TestApplySwap:
    def test_swaps_name_keeps_grams(self):
        out = apply_swap(RECIPE, "chicken breast", "chicken thighs")
        names = [i["name"] for i in out["ingredients"]]
        assert "chicken thighs" in names and "chicken breast" not in names
        chicken = next(i for i in out["ingredients"]
                       if i["name"] == "chicken thighs")
        assert chicken["quantity_g"] == 300

    def test_unknown_ingredient_unchanged(self):
        out = apply_swap(RECIPE, "truffle", "mushroom")
        assert [i["name"] for i in out["ingredients"]] == [
            "chicken breast", "potatoes", "whole milk"]


class TestCheaperSwaps:
    def test_only_verified_cheaper_swaps_returned(self):
        qwen = ScriptedQwen([{"swaps": [
            {"ingredient": "chicken breast", "replacement": "chicken thighs",
             "reason": "cheaper and juicier"},
            {"ingredient": "whole milk", "replacement": "truffle",
             "reason": "random bad swap (no Kroger price)"}]}])
        # chicken thighs priced 5.0 (cheaper); truffle has NO price -> fails
        clients = ScriptedClients(qwen)
        clients.kroger = FakeKroger({**PRICES, "chicken thighs": 5.0})
        results = cheaper_swaps(clients, FakeDB(), RECIPE)
        assert len(results) == 1
        assert results[0]["ingredient"] == "chicken breast"
        assert results[0]["replacement"] == "chicken thighs"
        assert results[0]["savings"] == pytest.approx(3.0)
        assert results[0]["verified"]

    def test_swap_breaking_macro_targets_is_rejected(self):
        qwen = ScriptedQwen([{"swaps": [
            {"ingredient": "chicken breast", "replacement": "whole milk",
             "reason": "cheap"}]}])
        clients = ScriptedClients(qwen)
        clients.kroger = FakeKroger({**PRICES, "whole milk": 2.5})
        # protein target far above what milk-only composition achieves
        results = cheaper_swaps(
            clients, FakeDB(), RECIPE,
            macro_targets={"protein_g": 40, "tolerance_pct": 10})
        assert results == []

    def test_no_swaps_proposed(self):
        qwen = ScriptedQwen([{"swaps": []}])
        clients = ScriptedClients(qwen)
        assert cheaper_swaps(clients, FakeDB(), RECIPE) == []

    def test_prompt_mentions_prices(self):
        qwen = ScriptedQwen([{"swaps": []}])
        clients = ScriptedClients(qwen)
        cheaper_swaps(clients, FakeDB(), RECIPE)
        text = str(qwen.prompts[0])
        assert "chicken breast=$8.00" in text
