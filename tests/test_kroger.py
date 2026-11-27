"""Kroger Products API client tests (OAuth2 + locations + products). HTTP mocked."""
import pytest

from conftest import FakeResponse, patch_requests
from pantry.clients.kroger import KrogerClient, KrogerError, KrogerMissingKeyError

CID = "kroger_fake_id_0000"
CSEC = "kroger_fake_secret_xyz987"
TOKEN_URL = "https://api.kroger.com/v1/connect/oauth2/token"
LOC_URL = "https://api.kroger.com/v1/locations"
PROD_URL = "https://api.kroger.com/v1/products"

TOKEN_BODY = {"access_token": "kroger-fake-token-abc", "expires_in": 1800, "token_type": "bearer"}
LOC_BODY = {"data": [{"locationId": "70300451", "name": "King Soopers #51",
                      "address": {"addressLine1": "1 Main St", "city": "Denver",
                                  "state": "CO", "zipCode": "80202"}}]}
PROD_BODY = {"data": [
    {"productId": "00011100607123", "description": "Milk, Whole",
     "items": [{"price": {"regular": 3.49, "promo": None}, "size": "1gal"}]},
    {"productId": "00011100607124", "description": "Milk, 2%",
     "items": [{"price": {"regular": 3.99, "promo": None}, "size": "1gal"}]}]}
EMPTY = {"data": []}


@pytest.fixture(autouse=True)
def no_retry_sleep(no_sleep):
    return no_sleep


def make_client(cache, cid=CID, csec=CSEC, zip_code="80202"):
    return KrogerClient(cid, csec, zip_code, cache=cache)


class TestToken:
    def test_token_fetched_once_then_reused(self, monkeypatch, tmp_path):
        import pathlib
        from pantry.cache import SQLiteCache
        cache = SQLiteCache(pathlib.Path(tmp_path) / "c.db")
        token_calls, product_calls = [], []

        def handler(url, method, **kwargs):
            if url == TOKEN_URL:
                token_calls.append(kwargs)
                return FakeResponse(payload=TOKEN_BODY)
            product_calls.append(kwargs)
            return FakeResponse(payload=PROD_BODY)

        patch_requests(monkeypatch, handler)
        client = make_client(cache)
        client.products("milk", location_id="70300451")
        client.products("cheese", location_id="70300451")
        assert len(token_calls) == 1
        assert len(product_calls) == 2

    def test_token_uses_client_credentials_flow(self, monkeypatch):
        seen = {}

        def handler(url, method, **kwargs):
            if url == TOKEN_URL:
                seen["auth"] = kwargs.get("auth")
                seen["data"] = kwargs.get("data")
                return FakeResponse(payload=TOKEN_BODY)
            return FakeResponse(payload=PROD_BODY)

        patch_requests(monkeypatch, handler)
        import pathlib, tempfile
        from pantry.cache import SQLiteCache
        make_client(SQLiteCache(pathlib.Path(tempfile.mkdtemp()) / "c.db")).products(
            "milk", location_id="70300451")
        assert seen["data"]["grant_type"] == "client_credentials"
        assert seen["data"]["scope"] == "product.compact"
        username, password = seen["auth"]
        assert username == CID and password == CSEC


class TestLocationsAndProducts:
    def test_nearest_location_picks_first_store_and_caches(self, monkeypatch):
        import pathlib, tempfile
        from pantry.cache import SQLiteCache
        cache = SQLiteCache(pathlib.Path(tempfile.mkdtemp()) / "c.db")
        loc_calls = []

        def handler(url, method, **kwargs):
            if url == LOC_URL:
                loc_calls.append(kwargs.get("params"))
                return FakeResponse(payload=LOC_BODY)
            return FakeResponse(payload=TOKEN_BODY)

        patch_requests(monkeypatch, handler)
        client = make_client(cache)
        loc1 = client.nearest_location()
        assert loc1["id"] == "70300451"
        assert loc1["zip"] == "80202"
        assert client.nearest_location() == loc1
        assert len(loc_calls) == 1
        assert loc_calls[0]["filter.zipCode.near"] == "80202"

    def test_products_uses_token_and_location(self, monkeypatch):
        seen = {}

        def handler(url, method, **kwargs):
            if url == TOKEN_URL:
                return FakeResponse(payload=TOKEN_BODY)
            seen["headers"] = kwargs.get("headers")
            seen["params"] = kwargs.get("params")
            return FakeResponse(payload=PROD_BODY)

        patch_requests(monkeypatch, handler)
        import pathlib, tempfile
        from pantry.cache import SQLiteCache
        client = make_client(SQLiteCache(pathlib.Path(tempfile.mkdtemp()) / "c.db"))
        products = client.products("milk", location_id="70300451")
        assert len(products) == 2
        assert products[0]["description"] == "Milk, Whole"
        assert seen["headers"]["Authorization"] == "Bearer kroger-fake-token-abc"
        assert seen["params"]["filter.locationId"] == "70300451"
        assert seen["params"]["filter.term"] == "milk"

    def test_best_price_returns_cheapest(self, monkeypatch):
        def handler(url, method, **kwargs):
            if url == TOKEN_URL:
                return FakeResponse(payload=TOKEN_BODY)
            return FakeResponse(payload=PROD_BODY)

        patch_requests(monkeypatch, handler)
        import pathlib, tempfile
        from pantry.cache import SQLiteCache
        client = make_client(SQLiteCache(pathlib.Path(tempfile.mkdtemp()) / "c.db"))
        best = client.best_price("milk")
        assert best["price"] == 3.49
        assert best["product_id"] == "00011100607123"

    def test_best_price_with_no_products_raises(self, monkeypatch):
        def handler(url, method, **kwargs):
            if url == TOKEN_URL:
                return FakeResponse(payload=TOKEN_BODY)
            return FakeResponse(payload=EMPTY)

        patch_requests(monkeypatch, handler)
        import pathlib, tempfile
        from pantry.cache import SQLiteCache
        client = make_client(SQLiteCache(pathlib.Path(tempfile.mkdtemp()) / "c.db"))
        with pytest.raises(KrogerError, match="products found"):
            client.best_price("unicorn-steak", location_id="70300451")

    def test_missing_credentials_raise_unavailable_error(self):
        import pathlib, tempfile
        from pantry.cache import SQLiteCache
        client = make_client(SQLiteCache(pathlib.Path(tempfile.mkdtemp()) / "c.db"),
                             cid="", csec="")
        with pytest.raises(KrogerMissingKeyError):
            client.best_price("milk")
        with pytest.raises(KrogerMissingKeyError):
            client.nearest_location()

    def test_429_retried(self, monkeypatch):
        calls = []

        def handler(url, method, **kwargs):
            if url == TOKEN_URL:
                return FakeResponse(payload=TOKEN_BODY)
            calls.append(1)
            if len(calls) == 1:
                return FakeResponse(status=429, text="slow down")
            return FakeResponse(payload=PROD_BODY)

        patch_requests(monkeypatch, handler)
        import pathlib, tempfile
        from pantry.cache import SQLiteCache
        client = make_client(SQLiteCache(pathlib.Path(tempfile.mkdtemp()) / "c.db"))
        assert len(client.products("milk", location_id="70300451")) == 2
        assert len(calls) == 2
