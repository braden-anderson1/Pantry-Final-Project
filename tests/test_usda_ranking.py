"""USDA search ranks loosely. These are the live search results that turned
7 meal-plan recipes UNVERIFIED on 2026-11-30: lettuce was priced as head
cheese and jalapeños as pepper steak, adding ~30 g of fat per recipe."""
from pantry.verify import compute_macro_totals, rank_usda_foods

HEAD_LETTUCE = [
    {"fdc_id": 2706180, "description": "Head cheese", "data_type": "Survey (FNDDS)"},
    {"fdc_id": 2705846, "description": "Beef, cow head", "data_type": "Survey (FNDDS)"},
    {"fdc_id": 577775, "description": "2 HEADS LETTUCE", "data_type": "Branded"},
    {"fdc_id": 2709789, "description": "Lettuce, raw", "data_type": "Survey (FNDDS)"},
    {"fdc_id": 2709949, "description": "Lettuce, cooked", "data_type": "Survey (FNDDS)"},
]
JALAPENO = [
    {"fdc_id": 2706747, "description": "Pepper steak", "data_type": "Survey (FNDDS)"},
    {"fdc_id": 2710096, "description": "Peppers, jalapenos", "data_type": "Survey (FNDDS)"},
    {"fdc_id": 2709798, "description": "Peppers, hot, raw", "data_type": "Survey (FNDDS)"},
]


def _ids(name, foods):
    return [f["fdc_id"] for f in rank_usda_foods(name, foods)]


def test_head_lettuce_is_lettuce_not_head_cheese():
    ranked = _ids("head lettuce", HEAD_LETTUCE)
    assert ranked[0] == 2709789
    assert 2706180 not in ranked and 2705846 not in ranked


def test_jalapeno_accent_and_plural_beat_pepper_steak():
    assert _ids("jalapeño peppers", JALAPENO)[0] == 2710096


def test_last_word_not_a_food_falls_back_to_any_word():
    foods = [
        {"fdc_id": 1, "description": "Cloves, ground", "data_type": "SR Legacy"},
        {"fdc_id": 2, "description": "Garlic, raw", "data_type": "SR Legacy"},
    ]
    # "clove" is in hit 1, so it stays the head noun; a name whose last word
    # matches nothing still gets a sensible hit.
    assert _ids("garlic bulbs", foods) == [2]


def test_nothing_relevant_means_no_match_not_a_wrong_match():
    class FakeUSDA:
        def search_foods(self, name, page_size=5):
            return [{"fdc_id": 9, "description": "Pepper steak", "data_type": "Survey (FNDDS)"}]

        def food_nutrients(self, fdc_id):
            raise AssertionError("must not use an unrelated food")

    out = compute_macro_totals(
        [{"name": "dragonfruit", "quantity_g": 100}], 1, FakeUSDA())
    assert out["errors"] == ["no USDA food match for 'dragonfruit'"]


def test_generic_beats_branded_when_equally_relevant():
    foods = [
        {"fdc_id": 1, "description": "LETTUCE", "data_type": "Branded"},
        {"fdc_id": 2, "description": "Lettuce, raw", "data_type": "Survey (FNDDS)"},
    ]
    assert _ids("lettuce", foods) == [2, 1]


# -- 2026-12-01: real USDA results (search for "potato", "zucchini", ...) ----

def _g(*descs):
    return [{"fdc_id": i, "description": d, "data_type": "Survey (FNDDS)"}
            for i, d in enumerate(descs)]


def test_potato_is_not_a_potato_patty():
    hits = _g("Potato patty", "Soup, potato", "Potato pancake",
              "Stewed potatoes", "Potato, NFS", "Bread, potato")
    assert rank_usda_foods("potato", hits)[0]["description"] == "Potato, NFS"


def test_zucchini_is_raw_squash_not_zucchini_bread():
    hits = [{"fdc_id": 99, "description": "ZUCCHINI", "data_type": "Branded"},
            *_g("Bread, zucchini", "Muffin, zucchini", "Zucchini, pickled",
                "Squash, summer, zucchini, includes skin, raw")]
    assert rank_usda_foods("zucchini", hits)[0]["description"] == \
        "Squash, summer, zucchini, includes skin, raw"


def test_bread_loaf_is_bread_not_lamb_loaf():
    from pantry.verify import usda_query
    assert usda_query("bread loaf") == "bread"
    assert usda_query("loaf of sliced white bread") == "white bread"
    assert usda_query("garlic cloves") == "garlic"
    assert usda_query("head lettuce") == "lettuce"
    hits = _g("Lamb or mutton loaf", "Luxury loaf, pork", "Bread, white")
    assert rank_usda_foods("bread loaf", hits)[0]["description"] == "Bread, white"


def test_generic_search_first_then_all_types():
    from pantry.clients.usda import GENERIC_TYPES
    from pantry.verify import compute_macro_totals
    calls = []

    class FakeUSDA:
        def search_foods(self, query, page_size=5, data_types=None):
            calls.append((query, page_size, data_types))
            if data_types:
                return []                      # nothing generic: fall back
            return [{"fdc_id": 1, "description": "TAKIS", "data_type": "Branded"}]

        def food_nutrients(self, fdc_id):
            return {"energy_kcal": 500, "protein_g": 6, "carbs_g": 60, "fat_g": 25}

    out = compute_macro_totals([{"name": "takis", "quantity_g": 100}], 1, FakeUSDA())
    assert calls == [("takis", 15, GENERIC_TYPES), ("takis", 15, None)]
    assert out["total"]["energy_kcal"] == 500


def test_client_retries_without_filter_when_usda_rejects_it(monkeypatch):
    from pantry.clients import usda
    seen = []

    class Resp:
        def __init__(self, data): self._d = data
        def json(self): return self._d

    def fake_get(self, url):
        seen.append(url)
        if "dataType=" in url:
            raise usda.USDAError("400")
        return Resp({"foods": [{"fdcId": 5, "description": "Bread, white",
                                "dataType": "SR Legacy"}]})

    monkeypatch.setattr(usda.USDAClient, "_get", fake_get)
    client = usda.USDAClient("k")
    foods = client.search_foods("bread", page_size=15,
                                data_types=usda.GENERIC_TYPES)
    assert [f["fdc_id"] for f in foods] == [5]
    assert "dataType=" in seen[0] and "dataType=" not in seen[1]
