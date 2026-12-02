"""Scan clean-up from the 2026-12-01 photo bug bash: three real fridge and
pantry photos gave "eggs" + "whole eggs", "orange juice" + "orange juice
bottle" + "orange juice carton (lying down)", and "salt shaker"."""
from pantry.scan import merge_duplicates, normalize_candidate


def _name(raw):
    return normalize_candidate({"name": raw})["name"]


def test_packaging_and_photo_notes_are_dropped():
    assert _name("orange juice carton (lying down)") == "orange juice"
    assert _name("orange juice carton (third one)") == "orange juice"
    assert _name("tomato sauce in plastic container") == "tomato sauce"
    assert _name("bag of tortilla chips") == "tortilla chips"
    assert _name("plastic bag of bread slices") == "bread slices"
    assert _name("loaf of sliced white bread") == "sliced white bread"
    assert _name("salt shaker") == "salt"
    assert _name("sparkling water bottles") == "sparkling water"
    assert _name("yogurt cups (small)") == "yogurt cups"


def test_real_names_are_kept():
    for name in ("peanut butter", "meat loaf", "string cheese singles",
                 "frozen vegetables (mixed)", "jam or honey", "can"):
        assert _name(name) == name
    assert _name("frozen meat (ground beef or similar)") == "ground beef"


def test_same_item_from_two_photos_is_one_row():
    rows = merge_duplicates([
        {"name": "eggs", "quantity": 6, "unit": "each", "days_left": 14,
         "storage": "fridge"},
        {"name": "whole eggs", "quantity": 3, "unit": "each", "days_left": 10,
         "storage": "fridge"},
        {"name": "eggs", "quantity": 12, "unit": "each", "storage": "pantry"},
        {"name": "cream cheese", "quantity": 1, "unit": "block",
         "storage": "fridge"},
        {"name": "cream cheese", "quantity": 1, "unit": "container",
         "storage": "fridge"},
    ])
    eggs = [r for r in rows if r["name"] == "eggs" and r["storage"] == "fridge"]
    assert eggs == [{"name": "eggs", "quantity": 9, "unit": "each",
                     "days_left": 10, "storage": "fridge"}]
    assert len(rows) == 4          # pantry eggs and the block/tub stay apart


def test_scan_by_storage_merges(monkeypatch):
    from types import SimpleNamespace
    import pantry.scan as scan
    monkeypatch.setattr(scan, "image_to_data_url", lambda p, max_side=1024: p)
    answers = {"a.jpg": [{"name": "orange juice", "quantity": 1,
                          "unit": "bottle"}],
               "b.jpg": [{"name": "orange juice bottle", "quantity": 1,
                          "unit": "bottle"}]}
    qwen = SimpleNamespace(vision_json=lambda urls, *a, **k:
                           {"items": answers[urls[0]]})
    rows = scan.scan_by_storage(SimpleNamespace(qwen=qwen),
                                {"fridge": ["a.jpg", "b.jpg"]})
    assert [(r["name"], r["quantity"]) for r in rows] == [("orange juice", 2)]
