"""I cooked this, diet/allergy rules, cost per serving, and specific scan
names. LLM is scripted; USDA/Kroger are fakes (no network)."""
import pytest

from pantry.consume import cook_recipe, plan_deduction
from pantry.cook import format_report_markdown, generate_recipe, revise_recipe
from pantry.db import PantryDB
from pantry.diet import (
    check_report,
    clean_diet,
    parse_avoid,
    prompt_lines,
    recipe_violations,
    violations,
)
from pantry.scan import SCAN_PROMPT, normalize_candidate, specific_name
from tests.test_cook import (
    INVENTORY,
    VALID,
    FakeDB,
    ScriptedClients,
    ScriptedQwen,
)

ITEMS = [{"name": n} for n in INVENTORY]


@pytest.fixture
def db(tmp_path):
    return PantryDB(tmp_path / "pantry.db")


# -- I cooked this -----------------------------------------------------------

class TestCooked:
    def _stock(self, db):
        db.add_items([
            {"name": "eggs", "quantity": 12, "unit": "count", "days_left": 10},
            {"name": "ground beef", "quantity": 1, "unit": "lb", "days_left": 3},
            {"name": "spinach", "quantity": 150, "unit": "g", "days_left": 2},
            {"name": "salsa", "quantity": 1, "unit": "jar", "days_left": 30},
        ])

    def test_deducts_in_each_rows_own_unit(self, db):
        self._stock(db)
        recipe = {"servings": 2, "ingredients": [
            {"name": "eggs", "quantity_g": 200},          # 4 x 50 g
            {"name": "ground beef", "quantity_g": 226.8},  # half a pound
            {"name": "salt", "quantity_g": 3},             # staple: untouched
        ]}
        plan = cook_recipe(db, recipe)
        left = {i["name"]: i for i in db.list_items()}
        assert left["eggs"]["quantity"] == pytest.approx(8)
        assert left["eggs"]["unit"] == "count"
        assert left["ground beef"]["quantity"] == pytest.approx(0.5)
        assert any("eggs" in line and "12 → 8" in line for line in plan["lines"])

    def test_used_up_rows_are_removed(self, db):
        self._stock(db)
        cook_recipe(db, {"ingredients": [{"name": "spinach", "quantity_g": 150}]})
        assert "spinach" not in [i["name"] for i in db.list_items()]

    def test_using_more_than_you_have_is_reported(self, db):
        self._stock(db)
        plan = cook_recipe(db, {"ingredients": [
            {"name": "spinach", "quantity_g": 400}]})
        assert "spinach" not in [i["name"] for i in db.list_items()]
        assert "more than you had" in "\n".join(plan["lines"])

    def test_unknown_unit_is_left_alone_and_reported(self, db):
        self._stock(db)
        plan = cook_recipe(db, {"ingredients": [
            {"name": "salsa", "quantity_g": 100}]})
        assert plan["skipped"] == ["salsa"]
        salsa = [i for i in db.list_items() if i["name"] == "salsa"][0]
        assert salsa["quantity"] == 1

    def test_soonest_expiring_row_is_used_first(self):
        items = [
            {"id": 1, "name": "milk", "quantity": 1000, "unit": "ml",
             "days_left": 9},
            {"id": 2, "name": "milk", "quantity": 500, "unit": "ml",
             "days_left": 2},
        ]
        plan = plan_deduction({"ingredients": [
            {"name": "milk", "quantity_g": 600}]}, items, [])
        assert plan["deletes"] == [2]
        assert plan["updates"] == [(1, 900)]

    def test_alias_names_match_inventory(self, db):
        self._stock(db)
        cook_recipe(db, {"ingredients": [{"name": "Large Eggs",
                                          "quantity_g": 100}]})
        eggs = [i for i in db.list_items() if i["name"] == "eggs"][0]
        assert eggs["quantity"] == pytest.approx(10)


# -- diet & allergies ----------------------------------------------------------

class TestDietRules:
    @pytest.mark.parametrize("rule,bad,ok", [
        ("vegetarian", "chicken breast", "eggplant"),
        ("vegetarian", "frozen meat (ground beef or similar)", "black beans"),
        ("vegan", "Large Eggs", "coconut milk"),
        ("vegan", "honey", "peanut butter"),
        ("dairy-free", "cheddar cheese", "almond milk"),
        ("dairy-free", "sour cream", "butternut squash"),
        ("gluten-free", "flour tortilla", "corn tortilla"),
        ("gluten-free", "soy sauce", "tamari"),
        ("nut-free", "peanut butter", "nutmeg"),
        ("nut-free", "almonds", "coconut"),
        ("egg-free", "mayonnaise", "eggplant"),
        ("shellfish-free", "shrimp", "salmon"),
        ("pescatarian", "bacon", "salmon"),
    ])
    def test_rule(self, rule, bad, ok):
        diet = {"rules": [rule]}
        assert violations([bad], diet), bad
        assert not violations([ok], diet), ok

    def test_never_use_list(self):
        diet = {"avoid": parse_avoid("Peanuts; cilantro ,, ")}
        assert diet["avoid"] == ["peanuts", "cilantro"]
        assert violations(["fresh cilantro", "peanut"], diet)
        assert not violations(["parsley"], diet)

    def test_unknown_rules_dropped(self):
        assert clean_diet({"rules": ["keto", "vegan"]})["rules"] == ["vegan"]

    def test_prompt_lines(self):
        lines = prompt_lines({"rules": ["vegan"], "avoid": ["peanuts"]})
        assert "vegan" in lines[0] and "peanuts" in lines[1]
        assert prompt_lines(None) == []

    def test_db_round_trip(self, db):
        assert db.get_diet() == {"rules": [], "avoid": []}
        db.set_diet({"rules": ["vegetarian", "nope"], "avoid": [" Peanuts "]})
        assert db.get_diet() == {"rules": ["vegetarian"], "avoid": ["peanuts"]}


class TestDietInGeneration:
    def test_breaking_the_diet_regenerates(self):
        vegan = {"title": "Onion Fry", "servings": 2,
                 "ingredients": [{"name": "onions", "quantity_g": 200}],
                 "instructions": ["Fry."]}
        qwen = ScriptedQwen([VALID, vegan])  # VALID has milk + eggs
        recipe, reports = generate_recipe(
            ScriptedClients(qwen), FakeDB(ITEMS), diet={"rules": ["vegan"]})
        assert reports[0].checks["diet"].status == "failed"
        assert not reports[0].passed
        first_prompt = qwen.prompts[0][0]["content"]
        assert "DIET RULES" in first_prompt and "vegan" in first_prompt
        assert "breaks your vegan rule" in qwen.prompts[1][0]["content"]
        assert reports[-1].passed and recipe["title"] == "Onion Fry"

    def test_no_diet_no_check(self):
        _, reports = generate_recipe(ScriptedClients(ScriptedQwen([VALID])),
                                     FakeDB(ITEMS))
        assert "diet" not in reports[-1].checks

    def test_revision_respects_diet(self):
        qwen = ScriptedQwen([VALID, VALID, VALID])
        _, reports = revise_recipe(
            ScriptedClients(qwen), FakeDB(ITEMS), VALID, "swap milk",
            diet={"avoid": ["eggs"]})
        assert not reports[-1].passed
        assert "never-use list" in " ".join(reports[-1].errors)
        assert "ALLERGIES" in qwen.prompts[0][0]["content"]

    def test_check_report_marks_failed(self):
        from pantry.verify import VerifyReport
        report = VerifyReport(passed=True, checks={}, errors=[], attempts=1,
                              macros={}, cost_total=None, sources=[])
        check_report(report, VALID, {"rules": ["vegan"]})
        assert not report.passed
        assert recipe_violations(VALID, {"rules": ["vegan"]})


class TestSwapsRespectDiet:
    def test_swap_to_forbidden_item_is_rejected(self):
        from pantry.budget import cheaper_swaps
        from tests.test_cook import FakeKroger, FakeUSDA

        class Qwen:
            def chat_json(self, messages, schema=None, **kw):
                return {"swaps": [{"ingredient": "whole milk",
                                   "replacement": "butter",
                                   "reason": "cheaper"}]}

        class Clients:
            qwen = Qwen()
            usda = FakeUSDA()
            kroger = FakeKroger({"whole milk": 9.0, "eggs": 3.0,
                                 "butter": 1.0})
            embeddings = None

        class DB(FakeDB):
            def get_diet(self):
                return {"rules": ["dairy-free"], "avoid": []}

        rejected = []
        swaps = cheaper_swaps(Clients(), DB(ITEMS), VALID, rejected=rejected)
        assert swaps == []
        assert any("dairy-free" in r["why"] for r in rejected)


# -- cost per serving --------------------------------------------------------

def test_cost_per_serving_in_report():
    _, reports = generate_recipe(ScriptedClients(ScriptedQwen([VALID])),
                                 FakeDB(ITEMS), servings=4)
    report = reports[-1]
    assert report.servings == 4
    md = format_report_markdown(report)
    assert f"${report.cost_total / 4:.2f} per serving" in md


def test_single_serving_has_no_per_serving_line():
    _, reports = generate_recipe(ScriptedClients(ScriptedQwen([VALID])),
                                 FakeDB(ITEMS), servings=1)
    assert "per serving" not in format_report_markdown(reports[-1])


# -- specific scan names -------------------------------------------------------

@pytest.mark.parametrize("raw,expected", [
    ("frozen meat (ground beef or similar)", "ground beef"),
    ("Cheese (e.g. cheddar)", "cheddar cheese"),
    ("frozen fish (likely salmon)", "salmon"),
    ("bread (probably sourdough)", "sourdough bread"),
    ("frozen vegetables (mixed)", "frozen vegetables (mixed)"),
    ("meat (beef or pork)", "meat (beef or pork)"),
    ("whole milk", "whole milk"),
])
def test_specific_name(raw, expected):
    assert specific_name(raw) == expected


def test_scan_rows_get_specific_names():
    row = normalize_candidate({"name": "frozen meat (ground beef or similar)",
                               "quantity": 1, "unit": "lb"})
    assert row["name"] == "ground beef"


def test_scan_prompt_asks_for_shoppable_names():
    assert "SHOPPABLE" in SCAN_PROMPT and "or similar" in SCAN_PROMPT


def test_base_that_breaks_diet_is_refused_up_front():
    from pantry.cook import CookNowError
    qwen = ScriptedQwen([])
    with pytest.raises(CookNowError, match="vegan"):
        generate_recipe(ScriptedClients(qwen), FakeDB(ITEMS),
                        must_include=["eggs"], diet={"rules": ["vegan"]})
    assert qwen.prompts == []  # no model call wasted


def test_counted_tortillas_can_be_deducted(db):
    db.add_items([{"name": "flour tortillas", "quantity": 10,
                   "unit": "count"}])
    cook_recipe(db, {"ingredients": [{"name": "flour tortillas",
                                      "quantity_g": 180}]})
    assert db.list_items()[0]["quantity"] == pytest.approx(6)
