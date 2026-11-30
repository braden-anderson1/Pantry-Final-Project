"""Regressions for the proposal-alignment bug sweep.

Each test pins one bug that was reproduced before the fix. External services
are small in-file fakes; nothing touches the network.
"""
import math
from types import SimpleNamespace

import pandas as pd
import pytest

from pantry.clients.kroger import KrogerError
from pantry.clients.usda import USDAError


# -- fakes ----------------------------------------------------------------------

class FakeUSDA:
    def __init__(self, macros=None, fail=False):
        self.macros = macros or {"energy_kcal": 100.0, "protein_g": 10.0,
                                 "carbs_g": 10.0, "fat_g": 5.0}
        self.fail = fail

    def search_foods(self, query, page_size=5):
        if self.fail:
            raise USDAError("USDA request failed after retries (HTTP 503)")
        return [{"fdc_id": 1, "description": query}]

    def food_nutrients(self, fdc_id):
        # an outage hits the exact-entry lookup too (common ingredients
        # skip search)
        if self.fail:
            raise USDAError("USDA request failed after retries (HTTP 503)")
        return dict(self.macros)


class FakeKroger:
    def __init__(self, prices, sizes=None):
        self.prices = prices
        self.sizes = sizes or {}
        self.asked = []

    def nearest_location(self):
        return {"id": "loc"}

    def best_price(self, term, location_id=None):
        self.asked.append(term)
        if term not in self.prices:
            raise KrogerError(f"No priced Kroger products found for '{term}'.")
        return {"price": self.prices[term], "description": term,
                "size": self.sizes.get(term), "size_unit": None}


class ScriptedQwen:
    def __init__(self, responses):
        self.responses = list(responses)
        self.prompts = []

    def chat_json(self, messages, schema=None, **kw):
        self.prompts.append(messages[0]["content"])
        return self.responses.pop(0)


def recipe(*ings, servings=1, title="Dish"):
    return {"title": title, "servings": servings,
            "ingredients": [{"name": n, "quantity_g": g} for n, g in ings],
            "instructions": ["Cook."]}


def verify(r, **kw):
    from pantry.verify import verify_recipe
    base = dict(inventory=["rice"], staples=["salt"],
                usda_client=FakeUSDA(), kroger_client=FakeKroger({"rice": 2.0}))
    base.update(kw)
    return verify_recipe(r, **base)


# -- matching -----------------------------------------------------------------

class TestMatching:
    def test_alias_matches_in_both_directions(self):
        from pantry.matching import match_all
        # proposal example: "scallions" in the inventory, "green onions" in a recipe
        res = match_all(["green onions", "spring onions"], ["scallions"], [])
        assert [r.matched_name for r in res] == ["scallions", "scallions"]
        assert all(r.method == "alias" for r in res)

    def test_alias_staple_is_found(self):
        from pantry.matching import match_all
        res = match_all(["granulated sugar"], [], ["sugar"])
        assert res[0].matched_name == "sugar"

    @pytest.mark.parametrize("a,b", [("tomatoes", "tomato"),
                                     ("potatoes", "potato"),
                                     ("berries", "berry"),
                                     ("cookies", "cookie")])
    def test_irregular_plurals(self, a, b):
        from pantry.matching import normalize_name
        assert normalize_name(a) == normalize_name(b)


# -- verification -------------------------------------------------------------

class TestVerification:
    def test_empty_recipe_is_not_verified(self):
        assert not verify(recipe()).passed

    @pytest.mark.parametrize("qty", [0, None, float("nan"), float("inf")])
    def test_missing_or_bad_quantity_is_not_verified(self, qty):
        report = verify(recipe(("rice", qty)))
        assert not report.passed
        assert any("no quantity" in e for e in report.errors)

    def test_usda_outage_is_unavailable_not_a_crash(self):
        report = verify(recipe(("rice", 100)), usda_client=FakeUSDA(fail=True))
        assert report.checks["macros"].status == "unavailable"
        assert not report.passed

    def test_alias_matched_staple_is_not_priced(self):
        kroger = FakeKroger({"rice": 2.0})
        report = verify(recipe(("rice", 100), ("granulated sugar", 5)),
                        staples=["sugar"], kroger_client=kroger)
        assert "granulated sugar" not in kroger.asked
        assert report.passed

    def test_cost_is_prorated_to_grams_used(self):
        # 100 g of a 1 lb ($4.54) bag costs about $1, not the whole bag
        kroger = FakeKroger({"rice": 4.54}, sizes={"rice": "1 lb"})
        report = verify(recipe(("rice", 100)), kroger_client=kroger)
        assert report.cost_total == pytest.approx(1.0, abs=0.01)

    def test_unknown_package_size_uses_full_price(self):
        report = verify(recipe(("rice", 100)),
                        kroger_client=FakeKroger({"rice": 3.0}))
        assert report.cost_total == pytest.approx(3.0)

    def test_allow_to_buy_lists_missing_items_and_their_cost(self):
        kroger = FakeKroger({"rice": 2.0, "bell pepper": 1.5})
        report = verify(recipe(("rice", 100), ("bell pepper", 150)),
                        kroger_client=kroger, allow_to_buy=True)
        assert report.passed
        assert report.to_buy == ["bell pepper"]
        assert report.cost_to_buy == pytest.approx(1.5)

    def test_without_allow_to_buy_missing_items_fail(self):
        report = verify(recipe(("rice", 100), ("bell pepper", 150)),
                        kroger_client=FakeKroger({"rice": 2.0, "bell pepper": 1.5}))
        assert not report.passed


class TestUnits:
    @pytest.mark.parametrize("size,grams", [("16 oz", 453.6), ("2 lb", 907.2),
                                            ("1/2 gal", 1892.7),
                                            ("32 fl oz", 946.4), ("500 g", 500)])
    def test_package_sizes(self, size, grams):
        from pantry.units import package_grams
        assert package_grams(size) == pytest.approx(grams, abs=0.1)

    def test_counts_are_unknown(self):
        from pantry.units import package_grams
        assert package_grams("12 ct") is None

    def test_prorated_nan_falls_back_to_package_price(self):
        from pantry.units import prorated_cost
        assert prorated_cost(3.0, float("nan"), "1 lb") == 3.0


# -- targets ------------------------------------------------------------------

class TestDailyTargets:
    def test_daily_targets_are_split_across_meals(self, db):
        db.set_targets({"mode": "daily", "values": {"energy_kcal": 2100,
                                                     "protein_g": 150},
                        "tolerance_pct": 10})
        t = db.get_targets()
        assert t["energy_kcal"] == 700 and t["protein_g"] == 50

    def test_per_meal_targets_unchanged(self, db):
        db.set_targets({"mode": "per_meal", "values": {"energy_kcal": 600},
                        "tolerance_pct": 10})
        assert db.get_targets()["energy_kcal"] == 600

    def test_prompt_uses_kcal_not_grams(self):
        from pantry.cook import build_cook_prompt
        prompt = build_cook_prompt(
            [{"name": "rice"}], ["salt"],
            macro_targets={"energy_kcal": 600, "protein_g": 40,
                           "tolerance_pct": 10})
        assert "calories 600 kcal" in prompt and "protein 40 g" in prompt
        assert "energy_kcal=600g" not in prompt


# -- cook / plan --------------------------------------------------------------

class TestCook:
    def _clients(self, responses, usda=None):
        return SimpleNamespace(qwen=ScriptedQwen(responses),
                               usda=usda or FakeUSDA(),
                               kroger=FakeKroger({"rice": 2.0, "chicken": 6.0}))

    def _db(self):
        return SimpleNamespace(
            list_items=lambda: [{"name": "rice", "quantity": 500, "unit": "g"}],
            get_staples=lambda: ["salt"])

    def test_retry_feedback_survives_missing_usda_nutrient(self):
        from pantry.cook import generate_recipe
        usda = FakeUSDA({"energy_kcal": 100.0, "protein_g": None,
                         "carbs_g": None, "fat_g": None})
        r = recipe(("rice", 100))
        clients = self._clients([r, r, r], usda=usda)
        out, reports = generate_recipe(
            clients, self._db(), macro_targets={"energy_kcal": 900,
                                                "tolerance_pct": 5})
        assert not reports[-1].passed  # no TypeError on the None nutrients

    def test_avoid_titles_and_shopping_reach_the_prompt(self):
        from pantry.cook import generate_recipe
        r = recipe(("rice", 100), ("chicken", 200), title="Chicken rice")
        clients = self._clients([r])
        out, reports = generate_recipe(clients, self._db(),
                                       avoid_titles=["Fried rice"],
                                       allow_to_buy=True)
        prompt = clients.qwen.prompts[0]
        assert "Fried rice" in prompt and "MAY add" in prompt
        assert reports[-1].passed and reports[-1].to_buy == ["chicken"]


class TestBudget:
    def test_staples_do_not_inflate_swap_savings(self):
        from pantry.budget import cheaper_swaps
        # salt is a staple: it must not count in the "before" total.
        r = recipe(("chicken breast", 300), ("salt", 5))
        qwen = ScriptedQwen([{"swaps": [{"ingredient": "chicken breast",
                                         "replacement": "chicken thighs",
                                         "reason": "cheaper"}]}])
        clients = SimpleNamespace(
            qwen=qwen, usda=FakeUSDA(),
            kroger=FakeKroger({"chicken breast": 8.0, "chicken thighs": 7.0,
                               "salt": 5.0}))
        db = SimpleNamespace(list_items=lambda: [], get_staples=lambda: ["salt"])
        swaps = cheaper_swaps(clients, db, r)
        assert len(swaps) == 1
        assert swaps[0]["savings"] == pytest.approx(1.0)  # not 6.0

    def test_swap_must_keep_original_macros_without_targets(self):
        from pantry.budget import cheaper_swaps

        class SplitUSDA(FakeUSDA):
            def search_foods(self, query, page_size=5):
                return [{"fdc_id": query, "description": query}]

            def food_nutrients(self, fdc_id):
                if fdc_id == "tofu":
                    return {"energy_kcal": 70.0, "protein_g": 2.0,
                            "carbs_g": 2.0, "fat_g": 4.0}
                return {"energy_kcal": 165.0, "protein_g": 31.0,
                        "carbs_g": 0.0, "fat_g": 3.6}

        r = recipe(("chicken breast", 300))
        qwen = ScriptedQwen([{"swaps": [{"ingredient": "chicken breast",
                                         "replacement": "tofu",
                                         "reason": "cheaper"}]}])
        clients = SimpleNamespace(
            qwen=qwen, usda=SplitUSDA(),
            kroger=FakeKroger({"chicken breast": 8.0, "tofu": 2.0}))
        db = SimpleNamespace(list_items=lambda: [], get_staples=lambda: [])
        assert cheaper_swaps(clients, db, r) == []  # protein collapses


# -- reverse engineer ------------------------------------------------------------

class TestReverse:
    def test_have_is_quantity_aware(self):
        from pantry.reverse import compare_to_inventory, to_buy_list
        r = recipe(("eggs", 300), ("rice", 100))
        items = [{"name": "eggs", "quantity": 1, "unit": "each"},
                 {"name": "rice", "quantity": 1, "unit": "kg"}]
        out = compare_to_inventory(r, ["eggs", "rice"], [], inventory_items=items)
        assert [s["name"] for s in out["short"]] == ["eggs"]
        assert out["short"][0]["buy_g"] == pytest.approx(250)
        assert "250 g more" in to_buy_list(out)

    def test_stops_retrying_when_a_service_is_unavailable(self):
        from pantry.reverse import reverse_engineer
        r = recipe(("rice", 100))

        class Q(ScriptedQwen):
            def vision_json(self, images, prompt, schema=None, **kw):
                return {"dish": "Rice bowl", "description": "rice"}

        qwen = Q([r, r, r])
        clients = SimpleNamespace(qwen=qwen, usda=None,
                                  kroger=FakeKroger({"rice": 2.0}))
        db = SimpleNamespace(list_items=lambda: [], get_staples=lambda: [],
                             )
        out = reverse_engineer(clients, db, "data:image/png;base64,AA")
        assert len(qwen.prompts) == 1  # no pointless retries


# -- grocery ------------------------------------------------------------------

class TestGrocery:
    def test_llm_places_items_the_keyword_table_cannot(self):
        from pantry.grocery import build_shopping_list
        qwen = ScriptedQwen([{"sections": {"tahini": "pantry",
                                            "kimchi": "nonsense-aisle"}}])
        out = build_shopping_list([recipe(("tahini", 50), ("kimchi", 100))],
                                  [], [], qwen=qwen)
        assert [n["names"] for n in out["sections"]["pantry"]] == [{"tahini"}]
        assert [n["names"] for n in out["sections"]["other"]] == [{"kimchi"}]

    def test_llm_failure_falls_back_to_other(self):
        from pantry.grocery import build_shopping_list

        class Broken:
            def chat_json(self, *a, **k):
                raise RuntimeError("down")

        out = build_shopping_list([recipe(("tahini", 50))], [], [],
                                  qwen=Broken())
        assert "tahini" in "\n".join(out["list"])

    def test_embeddings_reach_inventory_subtraction(self):
        from pantry.grocery import subtract_inventory
        calls = []

        class Emb:
            def embed(self, texts):
                calls.append(texts)
                return [[1.0, 0.0] for _ in texts]  # identical -> cosine 1.0

        needs = {"jasmine grain": {"grams": 100.0, "names": {"jasmine grain"}}}
        kept, covered = subtract_inventory(
            needs, [{"name": "fragrant rice", "quantity": 500, "unit": "g"}],
            [], embeddings=Emb())
        assert calls and "jasmine grain" in covered and not kept


# -- UI -----------------------------------------------------------------------

def callback(app, name):
    return next(f for f in app.fns.values() if f.name == name)


class TestUI:
    def test_editor_declares_numeric_columns(self, db):
        from pantry.ui import build_ui
        app = build_ui(None, db)
        editor = next(c for c in app.blocks.values()
                      if getattr(c, "label", "") ==
                      "Your List — Edit, Add or Delete Before Saving")
        assert editor.datatype == ["str", "number", "str", "number", "str"]

    def test_typed_quantity_survives_confirm(self, db):
        from pantry.ui import build_ui, empty_editor
        app = build_ui(None, db)
        df = callback(app, "do_add_row").fn(empty_editor())
        df.loc[0] = ["rice", 500, "g", 30, "pantry"]
        callback(app, "do_confirm").fn(df)
        item = db.list_items()[0]
        assert item["quantity"] == 500 and item["days_left"] == 30

    def test_inventory_remove_resets_selection(self, db):
        from pantry.ui import build_ui
        db.add_items([{"name": n} for n in ("a", "b", "c", "d")])
        app = build_ui(None, db)
        remove = callback(app, "do_remove_inventory")
        ids = {i["name"]: str(i["id"]) for i in db.list_items()}
        html, picker, msg = remove.fn([ids["a"], ids["d"]])
        assert picker["value"] == [] and "Removed 2" in msg
        assert [i["name"] for i in db.list_items()] == ["b", "c"]
        assert "A" not in html.split("pk-name")[1][:5]  # cards re-rendered
        assert remove.fn([])[2].startswith("Choose items")

    def test_inventory_remove_uses_row_id_even_when_table_is_stale(self, db):
        # Bug bash 2026-11-30: removal went by position in a fresh DB read,
        # so a stale table (another browser tab) deleted the wrong item. The
        # picker's values are item IDs, so a stale screen can't do that.
        from pantry.ui import build_ui
        db.add_items([{"name": n} for n in ("a", "b", "c")])
        app = build_ui(None, db)
        c_id = str(db.list_items()[2]["id"])        # what this tab offers
        db.delete_item(db.list_items()[0]["id"])    # another tab removes "a"
        callback(app, "do_remove_inventory").fn([c_id])  # user picks "c"
        assert [i["name"] for i in db.list_items()] == ["b"]

    def test_clicking_a_selected_row_unselects_it(self, db):
        from pantry.ui import build_ui
        app = build_ui(None, db)
        select = callback(app, "on_editor_select")
        evt = SimpleNamespace(index=[1, 0])
        assert select.fn(evt, [1, 3]) == [3]

    def test_generic_errors_name_the_real_cause(self):
        from pantry.ui import friendly_error
        msg = friendly_error("generate a recipe", USDAError("HTTP 503"))
        assert "vision" not in msg and "HTTP 503" in msg

    def test_meal_plan_keeps_days_before_a_failure(self, db, monkeypatch):
        from pantry.ui import build_ui
        from pantry.verify import CheckResult, VerifyReport
        db.add_items([{"name": "rice", "quantity": 500, "unit": "g"}])
        ok = VerifyReport(True, {k: CheckResult("ok") for k in
                                 ("inventory", "macros", "price")},
                          [], 1, {}, 1.0, [])
        seen = []

        def gen(clients, database, **kw):
            seen.append(kw["avoid_titles"])
            if len(seen) == 3:
                raise USDAError("HTTP 503")
            return {"title": f"Meal {len(seen)}", "servings": 1,
                    "ingredients": [], "instructions": []}, [ok]

        monkeypatch.setattr("pantry.cook.generate_recipe", gen)
        app = build_ui(SimpleNamespace(kroger=None, qwen=None), db)
        status, md, entries = callback(app, "do_plan").fn(5, 0, False, True)
        assert len(entries) == 2 and "2 day(s)" in status
        assert seen[1] == ["Meal 1"]  # day 2 told to differ from day 1
        assert len(db.list_plans()) == 1

    def test_shopping_list_uses_this_sessions_plan(self, db):
        from pantry.ui import build_ui
        db.save_plan([recipe(("old thing", 100))], name="someone else's")
        app = build_ui(None, db)
        mine = [{"recipe": recipe(("tahini", 50))}]
        text = callback(app, "do_list").fn(mine)
        assert "tahini" in text and "old thing" not in text
