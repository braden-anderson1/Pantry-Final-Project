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
