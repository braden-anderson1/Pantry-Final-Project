"""Kroger client checked against the official Products / Locations API
specs (filter rules, price fields). No network: http_request is faked with
response shapes taken from the spec."""
from __future__ import annotations

import pytest

import pantry.clients.kroger as kroger
from pantry.clients.kroger import KrogerClient, KrogerError, item_price, search_term


class Resp:
    def __init__(self, body):
        self._body = body

    def json(self):
        return self._body


def fake_api(monkeypatch, products=(), stores=None):
    calls = []

    def http_request(method, url, params=None, **kw):
        calls.append((url, dict(params or {})))
        if url.endswith("/token"):
            return Resp({"access_token": "t", "expires_in": 1800})
        if url.endswith("/locations"):
            return Resp({"data": stores if stores is not None else [
                {"locationId": "01400943", "name": "Kroger Test",
                 "address": {"addressLine1": "1 Main", "city": "X",
                             "state": "CO", "zipCode": "80202"}}]})
        return Resp({"data": list(products)})

    monkeypatch.setattr(kroger, "http_request", http_request)
    return calls


def product(desc, size, regular=None, promo=0, national=None):
    item = {"size": size, "price": {"regular": regular, "promo": promo}}
    if national is not None:
        item["nationalPrice"] = {"regular": national, "promo": 0}
    return {"productId": desc, "description": desc, "items": [item]}


class TestSearchTerm:
    @pytest.mark.parametrize("raw,term", [
        ("Cooked Jasmine Rice (chilled)", "Cooked Jasmine Rice"),
        ("chicken breast, cubed", "chicken breast"),
        ("egg", "egg"),
        ("ab", ""),                                   # spec: min 3 chars
        ("one two three four five six seven eight nine ten",
         "one two three four five six seven eight"),  # spec: max 8 words
    ])
    def test_term_follows_spec(self, raw, term):
        assert search_term(raw) == term

    def test_short_term_never_hits_the_api(self, monkeypatch):
        calls = fake_api(monkeypatch)
        assert KrogerClient("id", "secret", "80202").products("ab") == []
        assert calls == []


class TestPrices:
    def test_zero_promo_is_not_free(self):
        # spec: promo is the sale price; Kroger sends 0 when there is none
        assert item_price({"price": {"regular": None, "promo": 0}}) is None
        assert item_price({"price": {"regular": 2.49, "promo": 0}}) == 2.49

    def test_national_price_fallback(self):
        item = {"price": {"regular": 0, "promo": 0},
                "nationalPrice": {"regular": 3.19, "promo": 0}}
        assert item_price(item) == 3.19

    def test_best_price_compares_per_gram(self, monkeypatch):
        fake_api(monkeypatch, products=[
            product("tiny packet", "2 oz", regular=1.99),   # $0.035/g
            product("family pack", "3 lb", regular=8.99),   # $0.0066/g
        ])
        best = KrogerClient("id", "s", "80202").best_price("chicken breast")
        assert best["description"] == "family pack"

    def test_unsized_listing_used_only_without_sized_ones(self, monkeypatch):
        fake_api(monkeypatch, products=[
            product("loose", "1 each", regular=0.50),
            product("bag", "2 lb", regular=2.99),
        ])
        assert KrogerClient("id", "s", "80202").best_price("onion")["description"] == "bag"


class TestLocation:
    def test_search_widens_default_10_mile_radius(self, monkeypatch):
        calls = fake_api(monkeypatch)
        KrogerClient("id", "s", "80202").nearest_location()
        params = [p for url, p in calls if url.endswith("/locations")][0]
        assert params["filter.zipCode.near"] == "80202"
        assert params["filter.radiusInMiles"] == 50

    def test_no_store_is_a_clear_error(self, monkeypatch):
        fake_api(monkeypatch, stores=[])
        with pytest.raises(KrogerError, match="No Kroger store"):
            KrogerClient("id", "s", "99999").nearest_location()


class TestCountPackages:
    """Live: eggs come as "12 ct"; the whole $1.79 dozen was charged for
    100 g (two eggs)."""

    def test_count_package_uses_item_weight(self):
        from pantry.units import package_grams
        assert package_grams("12 ct", None, "eggs") == 600
        assert package_grams("1 dozen", None, "Large Eggs") == 600
        assert package_grams("12 ct") is None              # no ingredient
        assert package_grams("6 ct", None, "mystery item") is None

    def test_eggs_prorated_not_full_dozen(self):
        from pantry.units import prorated_cost
        assert prorated_cost(1.79, 100, "12 ct", None, "eggs") == pytest.approx(0.30, abs=0.01)

    def test_best_price_compares_counted_packs_per_gram(self, monkeypatch):
        fake_api(monkeypatch, products=[
            product("6 pack", "6 ct", regular=1.49),     # $0.0050/g
            product("18 pack", "18 ct", regular=2.99),   # $0.0033/g
        ])
        assert KrogerClient("id", "s", "80202").best_price("eggs")["description"] == "18 pack"


def test_rejected_swaps_are_reported_with_reason(monkeypatch):
    """Live: every proposal failed (protein too low / not cheaper) and the
    UI only said "no swaps", which looked broken. Rejections now carry why."""
    import pantry.budget as budget
    from pantry.verify import CheckResult, VerifyReport

    def fake_verify(candidate, **kw):
        names = [i["name"] for i in candidate["ingredients"]]
        if "chicken thighs" in names:
            return VerifyReport(passed=False, checks={"price": CheckResult("ok")},
                                errors=["protein g is 46.5 g, target is 56.9 g"],
                                attempts=1, macros=None, cost_total=4.14, sources=[])
        cost = 9.63 if "walnuts" in names else 9.37
        return VerifyReport(passed=True, checks={"price": CheckResult("ok")},
                            errors=[], attempts=1, macros=None,
                            cost_total=cost, sources=[])

    monkeypatch.setattr(budget, "verify_recipe", fake_verify)
    monkeypatch.setattr(budget, "macros_kept_targets", lambda r: {})
    monkeypatch.setattr(budget, "ingredient_prices", lambda *a, **k: [
        {"name": "salmon", "price": 9.0}, {"name": "pine nuts", "price": 6.0}])

    class Qwen:
        def chat_json(self, *a, **k):
            return {"swaps": [
                {"ingredient": "salmon", "replacement": "chicken thighs", "reason": "r"},
                {"ingredient": "pine nuts", "replacement": "walnuts", "reason": "r"}]}

    class Clients:
        qwen, usda, kroger, embeddings = Qwen(), None, None, None

    class DB:
        def list_items(self):
            return []

        def get_staples(self):
            return []

    recipe = {"ingredients": [{"name": "salmon", "quantity_g": 300},
                              {"name": "pine nuts", "quantity_g": 40}]}
    rejected = []
    assert budget.cheaper_swaps(Clients(), DB(), recipe, rejected=rejected) == []
    why = {r["replacement"]: r["why"] for r in rejected}
    assert "protein" in why["chicken thighs"]
    assert why["walnuts"] == "not cheaper ($9.63 vs $9.37 now)"
