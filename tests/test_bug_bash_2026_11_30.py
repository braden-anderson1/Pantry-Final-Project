"""Regressions for the 2026-11-30 bug bash (see docs/BUG_LOG.md).

1. US units (lb, oz, cups, ...) in the inventory counted as zero.
2. Cook Now ignored how MUCH of each item you have.
3. Invented ingredients were not regenerated when USDA/Kroger were
   unavailable (missing key, no store ZIP).
4. Recipes gave cooked weights that were priced/macro'd as raw.

No network: USDA/Kroger are None ("unavailable"), the model is a fake.
"""
import pathlib
from types import SimpleNamespace

import pytest

from pantry.cook import build_cook_prompt, generate_recipe, revise_recipe
from pantry.grocery import build_shopping_list
from pantry.units import to_grams
from pantry.verify import verify_recipe

STAPLES = ["salt", "black pepper", "cooking oil", "water"]


# -- 1. US units ---------------------------------------------------------------

@pytest.mark.parametrize("name,qty,unit,expected", [
    ("chicken breast", 2, "lb", 907.184),
    ("ground beef", 1, "lbs", 453.592),
    ("cheddar cheese", 8, "oz", 226.796),
    ("milk", 1, "gallon", 3785.41),
    ("milk", 2, "cups", 473.176),
    ("olive oil", 3, "tbsp", 44.3604),
    ("vanilla", 2, "tsp", 9.85784),
    ("orange juice", 16, "fl oz", 473.176),
    ("cream", 1, "Pint", 473.176),
    ("eggs", 1, "dozen", 600.0),
])
def test_us_units_convert_to_grams(name, qty, unit, expected):
    assert to_grams(name, qty, unit) == pytest.approx(expected, rel=1e-4)


@pytest.mark.parametrize("unit", ["jar", "container", "package", "tub"])
def test_vague_units_stay_unknown(unit):
    assert to_grams("peanut butter", 1, unit) is None


def test_shopping_list_subtracts_us_unit_inventory():
    inventory = [{"name": "chicken breast", "quantity": 2, "unit": "lb"},
                 {"name": "cheddar cheese", "quantity": 8, "unit": "oz"}]
    recipes = [{"ingredients": [{"name": "chicken breast", "quantity_g": 300},
                                {"name": "cheddar cheese", "quantity_g": 50}]}]
    out = build_shopping_list(recipes, inventory, STAPLES)
    assert out["kept"] == {}  # you already own enough of both


# -- 2. Cook Now respects amounts ------------------------------------------------

INVENTORY = [
    {"name": "chicken breast", "quantity": 100, "unit": "g", "days_left": 2},
    {"name": "spinach", "quantity": 30, "unit": "g", "days_left": 1},
    {"name": "eggs", "quantity": 2, "unit": "each", "days_left": 9},
    {"name": "peanut butter", "quantity": 1, "unit": "jar", "days_left": None},
]
NAMES = [i["name"] for i in INVENTORY]


def _recipe(*ingredients):
    return {"title": "t", "servings": 1, "instructions": ["cook"],
            "ingredients": [{"name": n, "quantity_g": g} for n, g in ingredients]}


def _verify(recipe, **kw):
    return verify_recipe(recipe, inventory=NAMES, staples=STAPLES,
                         usda_client=None, kroger_client=None,
                         inventory_items=INVENTORY, **kw)


def test_using_more_than_you_have_fails_inventory_check():
    report = _verify(_recipe(("chicken breast", 300), ("spinach", 150)))
    check = report.checks["inventory"]
    assert check.status == "failed"
    assert any("300 g of 'chicken breast'" in d and "about 100 g" in d
               for d in check.detail)
    assert any("'spinach'" in d for d in check.detail)


def test_within_stock_passes_inventory_check():
    # 105 g is inside the 10% slack; eggs: 2 x 50 g; salt is a staple.
    report = _verify(_recipe(("chicken breast", 105), ("eggs", 100),
                             ("salt", 500)))
    assert report.checks["inventory"].status == "ok"


def test_unknown_amount_is_not_guessed():
    report = _verify(_recipe(("peanut butter", 400)))
    assert report.checks["inventory"].status == "ok"


def test_meal_plans_may_use_more_than_stock():
    report = _verify(_recipe(("chicken breast", 900)), allow_to_buy=True)
    assert report.checks["inventory"].status == "ok"


def test_prompt_shows_amounts_and_the_rule():
    prompt = build_cook_prompt(INVENTORY, STAPLES)
    assert "chicken breast — about 100 g available" in prompt
    assert "peanut butter — 1 jar available" in prompt
    assert "NEVER use more of an ingredient than the amount available" in prompt


# -- 3. Retry fixable failures even when services are unavailable ---------------

class FakeQwen:
    def __init__(self, *recipes):
        self.recipes = list(recipes)
        self.prompts = []

    def chat_json(self, messages, **_kw):
        self.prompts.append(messages[-1]["content"])
        return self.recipes[min(len(self.prompts), len(self.recipes)) - 1]


def _clients(qwen):
    # usda/kroger None -> macros and price are "unavailable"
    return SimpleNamespace(qwen=qwen, usda=None, kroger=None, embeddings=None)


@pytest.fixture
def stocked_db(db):
    db.add_items(INVENTORY)
    return db


def test_invented_ingredient_is_retried_without_usda_or_kroger(stocked_db):
    qwen = FakeQwen(_recipe(("chicken breast", 100), ("saffron", 1)),
                    _recipe(("chicken breast", 100)))
    recipe, reports = generate_recipe(_clients(qwen), stocked_db)
    assert len(qwen.prompts) == 2
    assert [i["name"] for i in recipe["ingredients"]] == ["chicken breast"]
    assert reports[-1].checks["inventory"].status == "ok"
    # the model is only told what it can fix, not "set USDA_API_KEY"
    assert "saffron" in qwen.prompts[1]
    assert "USDA_API_KEY" not in qwen.prompts[1]
    assert not reports[-1].passed  # still UNVERIFIED: macros/price unavailable


def test_too_much_of_an_item_is_retried(stocked_db):
    qwen = FakeQwen(_recipe(("chicken breast", 300)),
                    _recipe(("chicken breast", 100)))
    recipe, _ = generate_recipe(_clients(qwen), stocked_db)
    assert len(qwen.prompts) == 2
    assert "only have about 100 g" in qwen.prompts[1]
    assert recipe["ingredients"][0]["quantity_g"] == 100


def test_only_unavailable_checks_stop_after_one_attempt(stocked_db):
    qwen = FakeQwen(_recipe(("chicken breast", 100)))
    _, reports = generate_recipe(_clients(qwen), stocked_db)
    assert len(qwen.prompts) == 1
    assert len(reports) == 1


def test_revise_retries_fixable_failures(stocked_db):
    qwen = FakeQwen(_recipe(("chicken breast", 100), ("saffron", 1)),
                    _recipe(("chicken breast", 100)))
    revised, reports = revise_recipe(_clients(qwen), stocked_db,
                                     _recipe(("chicken breast", 100)),
                                     "add something")
    assert len(qwen.prompts) == 2
    assert reports[-1].checks["inventory"].status == "ok"


# -- 4. Uncooked weights ----------------------------------------------------------

def test_prompt_defines_quantity_as_uncooked_weight():
    prompt = build_cook_prompt(INVENTORY, STAPLES)
    assert "UNCOOKED weight" in prompt


# -- second batch: store sections, Kroger search, UI ------------------------------

@pytest.mark.parametrize("name,section", [
    ("black pepper", "pantry"), ("cornstarch", "pantry"), ("pepperoni", "meat"),
    ("chicken broth", "pantry"), ("tomato paste", "pantry"),
    ("garlic powder", "pantry"), ("corn tortilla", "bakery"),
    ("peanut butter", "pantry"), ("coconut milk", "pantry"),
    ("red pepper flakes", "pantry"), ("bell peppers", "produce"),
    ("sweet potatoes", "produce"), ("buttermilk", "dairy"),
    ("egg noodles", "pantry"), ("Organic Ground Beef", "meat"),
])
def test_store_sections_use_whole_words(name, section):
    from pantry.grocery import section_for
    assert section_for(name) == section


def test_kroger_search_falls_back_to_shorter_terms():
    from pantry.clients.kroger import fallback_terms
    assert fallback_terms("Regular Ground Beef (80/20 or 85/15)") == [
        "Regular Ground Beef", "Ground Beef"]
    assert fallback_terms("salt") == ["salt"]


def test_best_price_tries_the_shorter_term(monkeypatch):
    from pantry.clients.kroger import KrogerClient
    client = KrogerClient("id", "secret", "80202")
    seen = []

    def products(term, location_id=None, limit=5):
        seen.append(term)
        return ([{"price": 5.0, "size": "1 lb", "size_unit": None}]
                if term == "Ground Beef" else [])
    monkeypatch.setattr(client, "products", products)
    assert client.best_price("Regular Ground Beef", location_id="1")["price"] == 5.0
    assert seen == ["Regular Ground Beef", "Ground Beef"]


def test_shopping_list_counts_fresh_items_but_not_spices():
    out = build_shopping_list(
        [{"ingredients": [{"name": "eggs", "quantity_g": 100},
                          {"name": "black pepper", "quantity_g": 2}]}],
        [], [])
    text = "\n".join(out["list"])
    assert "eggs — 100 g (about 2)" in text
    assert "black pepper — 2 g\n" in text + "\n"


def test_missing_services_are_named_on_the_main_screen(db):
    from pantry.ui import degraded_services
    clients = SimpleNamespace(usda=SimpleNamespace(api_key=""),
                              kroger=SimpleNamespace(client_id="x", zip_code=None))
    notes = degraded_services(clients, db)
    assert any("USDA" in n for n in notes)
    assert any("ZIP" in n for n in notes)
    db.set_kroger_zip("80202")
    clients.usda.api_key = "k"
    assert degraded_services(clients, db) == []


def test_env_example_placeholders_count_as_missing(tmp_path, monkeypatch):
    # Professor's path: cp .env.example .env, forget a key -> "unavailable",
    # not a placeholder sent to USDA/Kroger (HTTP 401).
    from pantry.config import load_settings
    for var in ("USDA_API_KEY", "KROGER_CLIENT_ID", "KROGER_CLIENT_SECRET"):
        monkeypatch.delenv(var, raising=False)
    example = pathlib.Path(__file__).resolve().parent.parent / ".env.example"
    settings = load_settings(example)
    assert not settings.has_usda_key
    assert not settings.has_kroger_credentials


def test_theme_survives_launch_comparison():
    # launch() compares the custom theme with every built-in theme; a plain
    # string as the first font crashed the app at startup.
    import gradio as gr
    from pantry.ui import THEME
    for builtin in (gr.themes.Base(), gr.themes.Default(), gr.themes.Soft()):
        assert THEME.to_dict() != builtin.to_dict()


@pytest.mark.parametrize("name,first", [
    ("Organic Wild Classic Singles (gluten-free bread)", "gluten-free bread"),
    ("Vanilla Greek Yogurt (2g sugar)", "Vanilla Greek Yogurt"),
    ("Parmesan Cheese (shredded)", "Parmesan Cheese"),
    ("Regular Ground Beef (80/20 or 85/15)", "Regular Ground Beef"),
])
def test_descriptive_parenthetical_is_searched_first(name, first):
    from pantry.clients.kroger import fallback_terms
    assert fallback_terms(name)[0] == first


# -- cravings and taste sliders ---------------------------------------------------

def test_cravings_and_sliders_reach_the_prompt():
    from pantry.cook import build_cook_prompt
    prompt = build_cook_prompt(INVENTORY, STAPLES, preferences={
        "protein": "Beef", "carb": "No Carbs", "flavor": 0,
        "max_minutes": 20, "servings": 3})
    assert "craving beef" in prompt and "never invent it" in prompt
    assert "NO starchy base" in prompt
    assert "Flavor profile: sweet." in prompt
    assert "at most 20 minutes" in prompt
    assert "exactly 3 serving(s)" in prompt


def test_any_means_no_craving_and_meal_plans_may_buy_it():
    from pantry.cook import build_cook_prompt
    assert "craving" not in build_cook_prompt(
        INVENTORY, STAPLES, preferences={"protein": "Any", "carb": "Any"})
    assert "buy it if" in build_cook_prompt(
        INVENTORY, STAPLES, allow_to_buy=True, preferences={"protein": "Fish"})


def test_unmet_craving_is_reported():
    from pantry.cook import unmet_cravings
    recipe = _recipe(("Jimmy Dean sausage patties", 100), ("eggs", 50))
    assert unmet_cravings(recipe, {"protein": "Shrimp", "carb": "Any"}) == ["Shrimp"]
    assert unmet_cravings(recipe, {"protein": "Eggs", "carb": "Any"}) == []


# -- Home tab and per-tab photos --------------------------------------------------

def test_kitchen_snapshot(db):
    from pantry.ui import kitchen_snapshot
    assert "empty" in kitchen_snapshot(db)
    db.add_items([{"name": "spinach", "days_left": 1},
                  {"name": "rice", "days_left": None}])
    text = kitchen_snapshot(db)
    assert "2 item(s)" in text and "Use soon: spinach" in text


def test_missing_tab_photo_falls_back_to_gradient(monkeypatch, tmp_path):
    import pantry.ui as ui
    monkeypatch.setattr(ui, "ASSETS", tmp_path)
    assert ui.photo_url("plan") == ""
    (tmp_path / "plan.jpg").write_bytes(b"jpg")
    assert ui.photo_url("plan").startswith("/gradio_api/file=")


def test_home_buttons_open_their_tabs(db):
    from pantry.ui import TABS, build_ui
    app = build_ui(None, db)
    assert TABS[0] == "🏠 Home"
    opened = []
    for fn in app.fns.values():
        if fn.fn is not None and not fn.inputs and len(fn.outputs) == 1 \
                and type(fn.outputs[0]).__name__ == "Tabs":
            opened.append(fn.fn().selected)
    assert sorted(opened) == ["cook", "inventory", "plan", "targets"]


def test_meal_plan_regenerates_a_repeated_dish(db, monkeypatch):
    # live: a 2-day plan was "Sweet Cream Cheese & Egg Skillet" twice
    from pantry.ui import build_ui
    from pantry.verify import CheckResult, VerifyReport
    db.add_items([{"name": "eggs", "quantity": 6, "unit": "each"}])
    ok = VerifyReport(True, {k: CheckResult("ok") for k in
                             ("inventory", "macros", "price")}, [], 1, {}, 1.0, [])
    titles = iter(["Egg Skillet", "egg  skillet", "Egg Fried Rice"])
    seen = []

    def gen(clients, database, **kw):
        seen.append(kw["avoid_titles"])
        return {"title": next(titles), "servings": 1, "instructions": [],
                "ingredients": [{"name": "eggs", "quantity_g": 100}]}, [ok]

    monkeypatch.setattr("pantry.cook.generate_recipe", gen)
    app = build_ui(SimpleNamespace(kroger=None, qwen=None), db)
    fn = next(f for f in app.fns.values() if f.name == "do_plan").fn
    _, _, entries = fn(2, 0, False, True)
    assert [e["recipe"]["title"] for e in entries] == ["Egg Skillet", "Egg Fried Rice"]
    assert seen[-1] == ["Egg Skillet (made with eggs)"]


# -- My Kitchen cards --------------------------------------------------------------

def test_kitchen_cards_group_by_storage_soonest_first():
    from pantry.ui import kitchen_cards_html
    html = kitchen_cards_html([
        {"id": 1, "name": "milk", "quantity": 1, "unit": "carton",
         "days_left": 5, "storage": "fridge", "source": "scan"},
        {"id": 2, "name": "ground beef", "quantity": 1, "unit": "lb",
         "days_left": 1, "storage": "fridge", "source": "manual"},
        {"id": 3, "name": "rice", "quantity": 2, "unit": "kg",
         "days_left": None, "storage": "pantry", "source": "scan"},
        {"id": 4, "name": "<b>odd</b>", "quantity": None, "unit": None,
         "days_left": 30, "storage": None, "source": "scan"},
    ])
    assert html.index("🧊 Fridge") < html.index("🥫 Pantry") < html.index("📦 Other")
    assert html.index("Ground beef") < html.index("Milk")  # spoils sooner
    assert "⏳ 1 day left" in html and "🕒 5 days left" in html
    assert "No date" in html and "⏳ 1 to use soon" in html
    assert "&lt;b&gt;odd&lt;/b&gt;" in html and "<b>odd</b>" not in html
    assert "Amount not set" in html and "ID 2" in html


def test_empty_kitchen_card_and_remove_choices():
    from pantry.ui import kitchen_cards_html, remove_choices
    assert "Your kitchen is empty" in kitchen_cards_html([])
    assert remove_choices([{"id": 7, "name": "eggs", "quantity": 12,
                            "unit": "each"}]) == [("eggs · 12 each (ID 7)", "7")]


# -- dropdowns filled after startup -----------------------------------------------

@pytest.mark.parametrize("label,value", [
    ("Choose Items to Remove", ["69"]),
    ("🥔 Build It Around (Items From Your Kitchen)", ["eggs"]),
    ("Recipe Ingredient", "eggs"),
    ("Replace With (From Your Kitchen)", "tofu"),
    ("🥔 Work These In Somewhere", ["rice"]),
    ("Saved Plans", "Plan (2 days) (#5, 2026-11-30 14:00:00)"),
])
def test_live_dropdowns_accept_values_added_after_startup(db, label, value):
    # Jack's bug: removing an item errored with "Value: '69' is not in the
    # list of choices: []" -- Gradio checks the STARTUP choices.
    from pantry.ui import build_ui
    app = build_ui(None, db)
    dropdown = next(c for c in app.blocks.values()
                    if getattr(c, "label", None) == label)
    assert dropdown.preprocess(value) == value


# -- fridge / freezer / pantry photos ---------------------------------------------

class _VisionFake:
    def __init__(self):
        self.calls = 0

    def vision_json(self, images, prompt, **kw):
        self.calls += 1
        return {"items": [{"name": f"item{self.calls}", "storage": "pantry"}]}


def test_scan_by_storage_files_items_where_the_photo_was_taken(tmp_path):
    from PIL import Image
    from pantry.scan import scan_by_storage
    photo = tmp_path / "p.png"
    Image.new("RGB", (8, 8), "white").save(photo)
    qwen = _VisionFake()
    items = scan_by_storage(SimpleNamespace(qwen=qwen), {
        "fridge": [str(photo)], "freezer": [str(photo), str(photo)],
        "pantry": []})
    assert qwen.calls == 3                       # one call per photo
    assert [i["storage"] for i in items] == ["fridge", "freezer", "freezer"]


def test_scan_handler_reports_items_per_spot(db, tmp_path):
    from PIL import Image
    from pantry.ui import build_ui, empty_editor
    photo = tmp_path / "p.png"
    Image.new("RGB", (8, 8), "white").save(photo)
    app = build_ui(SimpleNamespace(qwen=_VisionFake(), kroger=None), db)
    scan = next(f for f in app.fns.values() if f.name == "do_scan").fn
    df, msg, _ = scan([str(photo)], None, [str(photo)], empty_editor(), [])
    assert len(df) == 2 and list(df["Storage"]) == ["fridge", "pantry"]
    assert "1 in the fridge, 1 in the pantry" in msg
    assert "Add at least one photo" in scan(None, None, None, empty_editor(), [])[1]



# -- cravings you actually have ----------------------------------------------------

KITCHEN = ["Organic Ground Beef", "Loheng Pasture Raised Eggs", "white rice",
           "eggplant", "hamburger buns"]


def test_cook_now_cravings_offer_only_what_you_have():
    from pantry.cook import BASE_CARBS, BASE_PROTEINS, craving_choices
    proteins = craving_choices(KITCHEN, BASE_PROTEINS, allow_to_buy=False)
    assert [v for _, v in proteins] == ["Any", "Beef", "Eggs"]  # no pork from "hamburger"
    assert proteins[1][0] == "✅ Beef (in your kitchen)"
    carbs = [v for _, v in craving_choices(KITCHEN, BASE_CARBS, allow_to_buy=False)]
    assert carbs == ["Any", "Rice", "Bread", "No Carbs"]       # "buns" count as bread


def test_meal_plan_cravings_mark_have_and_buy():
    from pantry.cook import BASE_PROTEINS, craving_choices
    labels = dict((v, l) for l, v in
                  craving_choices(KITCHEN, BASE_PROTEINS, allow_to_buy=True))
    assert labels["Beef"].startswith("✅") and labels["Shrimp"].startswith("🛒")


def test_cravings_refresh_resets_a_craving_you_no_longer_have(db):
    from pantry.ui import build_ui
    db.add_items([{"name": "eggs", "quantity": 6, "unit": "each"}])
    app = build_ui(None, db)
    fn = next(f for f in app.fns.values() if f.name == "refresh_cravings").fn
    protein, carb = fn("Shrimp", "Any")
    assert protein["value"] == "Any"
    assert [v for _, v in protein["choices"]] == ["Any", "Eggs"]


def test_cookbook_cover_is_on_the_saved_tab(db, monkeypatch, tmp_path):
    import pantry.ui as ui
    assert 'id="pantry-hero"' in ui.hero_html()         # Home keeps its hero
    cover = ui.cookbook_html()
    assert 'id="pantry-cookbook"' in cover and "USDA nutrition guidance" in cover
    app = ui.build_ui(None, db)
    saved = next(b for b in app.blocks.values()
                 if getattr(b, "label", None) == ui.TABS[6])
    html = [c.value for c in app.blocks.values()
            if type(c).__name__ == "HTML" and "pantry-cookbook" in str(c.value)]
    assert len(html) == 1                                # shown once, on Saved
    assert saved is not None
    monkeypatch.setattr(ui, "ASSETS", tmp_path)          # image missing -> nothing
    assert ui.cookbook_html() == ""


# -- hero badges link to their sources ---------------------------------------------

def test_hero_badges_link_to_sources_and_explanations():
    import re
    from pantry.ui import HEAD, HOW_IT_WORKS_HTML, hero_html
    hero = hero_html()
    assert 'href="https://fdc.nal.usda.gov/" target="_blank"' in hero
    assert 'href="https://developer.kroger.com/" target="_blank"' in hero
    assert hero.count('rel="noopener noreferrer"') == 2
    # in-app badges jump to cards that exist on the Help tab
    targets = re.findall(r'data-pantry-goto="([a-z-]+)"', hero)
    assert targets == ["how-verified", "how-waste"]
    for target in targets:
        assert f'id="{target}"' in HOW_IT_WORKS_HTML
    assert "data-pantry-goto" in HEAD           # the jump script is loaded
    assert "written by an AI model" in HOW_IT_WORKS_HTML  # honest about recipes



def test_promise_cards_link_to_how_pantry_works():
    import re
    from pantry.ui import HOW_IT_WORKS_HTML, promise_cards_html
    cards = promise_cards_html()
    targets = re.findall(r'data-pantry-goto="([a-z-]+)"', cards)
    assert targets == ["how-verified", "how-nutrition", "how-prices", "how-waste"]
    for target in targets:
        assert f'id="{target}"' in HOW_IT_WORKS_HTML
    assert cards.count("Learn more &amp; sources") == 4



# -- in-depth bug test, 2026-11-30 ----------------------------------------------

@pytest.mark.parametrize("avoid,name", [
    ("tomatoes", "tomato paste"), ("tomatoes", "tomato"), ("cherries", "cherry"),
    ("strawberries", "strawberry jam"), ("peanuts", "peanut butter"),
])
def test_never_use_list_blocks_singular_forms(avoid, name):
    # "never use tomatoes" used to allow "tomato" (stem "tomatoe" matched nothing)
    from pantry.diet import violations
    assert violations([name], {"rules": [], "avoid": [avoid]})


@pytest.mark.parametrize("rule,name,blocked", [
    ("vegetarian", "hamburger patties", True), ("vegetarian", "pastrami", True),
    ("vegetarian", "bratwurst", True), ("vegetarian", "veggie burger", False),
    ("vegetarian", "black bean burger", False), ("vegetarian", "vegetarian sausage", False),
    ("gluten-free", "udon", True), ("gluten-free", "pizza dough", True),
    ("gluten-free", "pretzels", True), ("gluten-free", "teriyaki sauce", True),
    ("gluten-free", "malt vinegar", True), ("gluten-free", "rice noodles", False),
    ("gluten-free", "gluten-free pasta", False), ("gluten-free", "pasta", True),
    ("dairy-free", "half-and-half", True), ("dairy-free", "dairy-free cheese", False),
    ("dairy-free", "coconut milk", False), ("nut-free", "pesto", True),
    ("nut-free", "nutmeg", False),
])
def test_diet_rules_catch_missed_foods(rule, name, blocked):
    from pantry.diet import violations
    assert bool(violations([name], {"rules": [rule], "avoid": []})) is blocked


def test_negative_or_absurd_amounts_are_not_saved():
    from pantry.scan import normalize_candidate
    assert normalize_candidate({"name": "rice", "quantity": -5})["quantity"] is None
    assert normalize_candidate({"name": "rice", "quantity": float("inf")})["quantity"] is None
    assert normalize_candidate({"name": "rice", "quantity": 0})["quantity"] == 0


def test_names_are_shown_literally_in_markdown(db):
    from pantry.text import md_escape
    from pantry.ui import kitchen_snapshot
    out = md_escape("**bold** [x](http://e.com) <img> www.x.com")
    assert out.startswith(r"\*\*bold\*\* \[x\]\(")
    assert r"\<img\>" in out
    assert "http://" not in out and "www." not in out  # no auto-links
    db.add_items([{"name": "[link](http://e.com)", "days_left": 1}])
    assert "\\[link\\]" in kitchen_snapshot(db)


def test_zip_must_be_five_digits_and_remove_counts_real_items(db):
    from pantry.ui import build_ui
    db.add_items([{"name": "a"}])
    app = build_ui(None, db)
    fns = {f.name: f.fn for f in app.fns.values()}
    assert "isn't a 5-digit" in fns["do_save_zip"]("abcde")
    assert db.get_kroger_zip() in (None, "")
    real = str(db.list_items()[0]["id"])
    assert "Removed 1" in fns["do_remove_inventory"](["99999", "abc", real])[2]


def test_past_date_badge():
    from pantry.ui import _freshness
    assert _freshness(-3) == ("urgent", "⚠️ Past date")
    assert _freshness(0) == ("urgent", "⏳ Use today")
