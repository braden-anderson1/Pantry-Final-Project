"""Scan pipeline tests: image resizing/data URLs, vision parse, confirm save.
Vision calls are mocked; images are tiny generated (original) PNGs."""
import base64
import io

import pytest
from PIL import Image

from conftest import FakeResponse
from pantry.scan import (
    ScanError,
    confirm_rows,
    image_to_data_url,
    normalize_candidate,
    scan_images,
)

RED_1PX = "data:image/png;base64," + (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQ"
    "AAAABJRU5ErkJggg=="
)

SCHEMA = {"type": "object", "properties": {"items": {"type": "array"}},
          "required": ["items"]}


def make_image(path, size=(2000, 1200), color=(200, 30, 30)):
    Image.new("RGB", size, color).save(path, format="PNG")
    return path


class FakeQwen:
    def __init__(self, payloads):
        self.payloads = list(payloads)  # one response per call
        self.calls = []

    def vision_json(self, images, prompt, schema=None, **kw):
        self.calls.append((images, prompt))
        return self.payloads.pop(0)


class FakeClients:
    def __init__(self, qwen):
        self.qwen = qwen


def fake_rows():
    return [{"name": "milk", "quantity": 1, "unit": "carton",
             "days_left": 5, "storage": "fridge"}]


class TestImageToDataUrl:
    def test_resizes_large_images(self, tmp_path):
        path = make_image(tmp_path / "big.png")
        url = image_to_data_url(str(path), max_side=1024)
        assert url.startswith("data:image/png;base64,")
        img = Image.open(io.BytesIO(base64.b64decode(url.split(",", 1)[1])))
        assert max(img.size) <= 1024  # 2000x1200 downscaled keeping aspect
        assert img.size[0] / img.size[1] == pytest.approx(2000 / 1200, rel=0.02)

    def test_small_image_unchanged(self, tmp_path):
        path = make_image(tmp_path / "small.png", size=(64, 64))
        url = image_to_data_url(str(path), max_side=1024)
        img = Image.open(io.BytesIO(base64.b64decode(url.split(",", 1)[1])))
        assert img.size == (64, 64)

    def test_invalid_image_raises_friendly_error(self, tmp_path):
        bad = tmp_path / "bad.png"
        bad.write_bytes(b"not an image at all")
        with pytest.raises(ScanError, match="Couldn't read \"bad.png\" as a photo") as err:
            image_to_data_url(str(bad))
        assert str(tmp_path) not in str(err.value)  # no temp-folder path shown


class TestNormalize:
    def test_coerces_types(self):
        row = normalize_candidate(
            {"name": "  eggs ", "quantity": "6", "unit": "each",
             "days_left": "12", "storage": "FRIDGE"})
        assert row["name"] == "eggs"
        assert row["quantity"] == 6.0
        assert row["days_left"] == 12
        assert row["storage"] == "fridge"

    def test_missing_optional_fields(self):
        row = normalize_candidate({"name": "water"})
        assert row["quantity"] is None
        assert row["unit"] is None
        assert row["days_left"] is None
        assert row["storage"] is None

    def test_bad_numbers_do_not_crash(self):
        row = normalize_candidate({"name": "mystery", "quantity": "a lot",
                                   "days_left": "soon"})
        assert row["quantity"] is None
        assert row["days_left"] is None
        assert row["name"] == "mystery"


class TestScanImages:
    def test_merges_candidates_from_all_photos(self, tmp_path):
        p1 = make_image(tmp_path / "p1.png", size=(100, 100))
        p2 = make_image(tmp_path / "p2.png", size=(100, 100))
        qwen = FakeQwen([
            {"items": [{"name": "milk", "quantity": 1, "unit": "carton"}]},
            {"items": [{"name": "onions", "quantity": 4, "unit": "each"},
                       {"name": "", "quantity": None}]},
        ])
        results = scan_images(FakeClients(qwen), [str(p1), str(p2)])
        assert len(results) == 2  # empty name dropped
        assert results[0]["name"] == "milk"
        assert results[1]["name"] == "onions"
        assert len(qwen.calls) == 2
        for images, prompt in qwen.calls:
            assert images[0].startswith("data:image/png;base64,")
            assert "items" in prompt

    def test_no_items_returns_empty_list(self, tmp_path):
        p = make_image(tmp_path / "p.png", size=(100, 100))
        qwen = FakeQwen([{"items": []}])
        assert scan_images(FakeClients(qwen), [str(p)]) == []


class TestConfirmRows:
    def test_saves_valid_rows_and_skips_blank_names(self, db, tmp_path):
        rows = [{"name": "milk", "quantity": 1, "unit": "carton", "source": "scan"},
                {"name": "   ", "quantity": None, "source": "scan"}]
        saved, skipped = confirm_rows(rows, db, source="scan")
        assert saved == 1
        assert skipped == 1
        assert [i["name"] for i in db.list_items()] == ["milk"]

    def test_stores_manual_rows_with_manual_source(self, db):
        confirm_rows([{"name": "olive oil", "quantity": 1, "unit": "bottle"}],
                     db, source="manual")
        assert db.list_items()[0]["source"] == "manual"

    def test_duplicate_names_are_allowed(self, db):
        confirm_rows([fake_rows()[0], fake_rows()[0]], db, source="scan")
        assert len(db.list_items()) == 2
