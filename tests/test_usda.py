"""USDA FoodData Central client tests. HTTP fully mocked."""
import pytest

from conftest import FakeResponse, patch_requests
from pantry.clients.usda import USDAClient, USDAMissingKeyError, USDAError

KEY = "usda_FAKE_KEY_abc123"
API = "https://api.nal.usda.gov/fdc/v1"

SEARCH_BODY = {"totalHits": 1, "foods": [{
    "fdcId": 169999, "description": "Milk, whole", "dataType": "SR Legacy",
    "brandOwner": None}]}

DETAIL_BODY = {"fdcId": 169999, "description": "Milk, whole", "foodNutrients": [
    {"nutrient": {"number": 208, "name": "Energy", "unitName": "kcal"}, "amount": 61.0},
    {"nutrient": {"number": 203, "name": "Protein", "unitName": "g"}, "amount": 3.2},
    {"nutrient": {"number": 205, "name": "Carbohydrate", "unitName": "g"}, "amount": 4.8},
    {"nutrient": {"number": 204, "name": "Total lipid (fat)", "unitName": "g"}, "amount": 3.3},
    {"nutrient": {"number": 999, "name": "Ignored", "unitName": "g"}, "amount": 42.0}]}


@pytest.fixture(autouse=True)
def no_retry_sleep(no_sleep):
    return no_sleep


class TestSearch:
    def test_maps_search_fields(self, monkeypatch):
        seen = {}

        def handler(url, method, **kwargs):
            seen["url"] = url
            return FakeResponse(payload=SEARCH_BODY)

        patch_requests(monkeypatch, handler)
        result = USDAClient(KEY).search_foods("milk")
        assert result == [{"fdc_id": 169999, "description": "Milk, whole",
                           "data_type": "SR Legacy", "brand": None}]
        assert "query=milk" in seen["url"]

    def test_search_is_cached(self, monkeypatch):
        calls = []

        def handler(url, method, **kwargs):
            calls.append(url)
            return FakeResponse(payload=SEARCH_BODY)

        patch_requests(monkeypatch, handler)
        import tempfile, pathlib
        from pantry.cache import SQLiteCache
        cache = SQLiteCache(pathlib.Path(tempfile.mkdtemp()) / "c.db")
        client = USDAClient(KEY, cache=cache)
        client.search_foods("milk")
        client.search_foods("MILK")
        assert len(calls) == 1

    def test_missing_key_raises_unavailable_error(self, monkeypatch):
        patch_requests(monkeypatch, lambda *a, **k: FakeResponse())
        with pytest.raises(USDAMissingKeyError):
            USDAClient("").search_foods("milk")


class TestNutrients:
    def test_maps_per_100g_macros_and_caches(self, monkeypatch):
        calls = []

        def handler(url, method, **kwargs):
            calls.append(url)
            return FakeResponse(payload=DETAIL_BODY)

        patch_requests(monkeypatch, handler)
        import pathlib, tempfile
        from pantry.cache import SQLiteCache
        cache = SQLiteCache(pathlib.Path(tempfile.mkdtemp()) / "c.db")
        client = USDAClient(KEY, cache=cache)
        macros = client.food_nutrients(169999)
        assert macros == {"energy_kcal": 61.0, "protein_g": 3.2,
                          "carbs_g": 4.8, "fat_g": 3.3}
        assert client.food_nutrients(169999) == macros
        assert len(calls) == 1

    def test_retries_429_then_succeeds(self, monkeypatch):
        calls = []

        def handler(url, method, **kwargs):
            calls.append(1)
            if len(calls) == 1:
                return FakeResponse(status=429, text="throttled")
            return FakeResponse(payload=DETAIL_BODY)

        patch_requests(monkeypatch, handler)
        result = USDAClient(KEY).food_nutrients(169999)
        assert result["protein_g"] == 3.2
        assert len(calls) == 2

    def test_error_redacts_key_from_url(self, monkeypatch):
        def handler(url, method, **kwargs):
            return FakeResponse(status=401, text="unauthorized")

        patch_requests(monkeypatch, handler)
        with pytest.raises(USDAError) as exc:
            USDAClient(KEY).food_nutrients(169999)
        assert KEY not in str(exc.value)
