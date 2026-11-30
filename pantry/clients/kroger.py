"""Kroger Products API client: OAuth2 token, store by ZIP, product prices.

All lookups cached in SQLite (token until near expiry, stores 30 days,
products 24 hours). Missing credentials raise KrogerMissingKeyError so the UI
can say "unavailable" rather than inventing prices.
"""
from __future__ import annotations

import time

from pantry.clients.base import HttpError, MissingKeyError, ServiceError, http_request
from pantry.clients.usda import clean_query

API_ROOT = "https://api.kroger.com/v1"
TOKEN_TTL_MARGIN = 60  # seconds we expire the token before Kroger does
LOCATION_TTL = 30 * 86400
PRODUCT_TTL = 24 * 3600
# Products API spec: filter.term needs >= 3 characters and <= 8 words.
TERM_MIN_CHARS = 3
TERM_MAX_WORDS = 8
# Locations API defaults to a 10-mile radius; widen it so a ZIP a little
# outside town still finds its nearest store.
LOCATION_RADIUS_MILES = 50


def search_term(name: str) -> str:
    """An ingredient name as a valid Products API search term ("" if none)."""
    words = clean_query(name).split()[:TERM_MAX_WORDS]
    term = " ".join(words)
    return term if len(term) >= TERM_MIN_CHARS else ""


def fallback_terms(name: str) -> list[str]:
    """Search terms to try in order. Kroger's search is strict: "Regular
    Ground Beef" finds nothing while "ground beef" finds five products, and
    LLM names often lead with words like "Regular" or "Fresh". So: the full
    term, then its last 3 words, then its last 2 (at most 3 searches).

    A descriptive note in parentheses goes FIRST: scanned brand names like
    "Organic Wild Classic Singles (gluten-free bread)" find nothing, and
    their shortened form ("Classic Singles") matched hummus. Notes with
    digits ("2g sugar", "80/20") or a single word ("shredded") are skipped.
    """
    import re

    terms: list[str] = []
    for note in re.findall(r"\(([^)]*)\)", str(name or "")):
        note_words = re.findall(r"[A-Za-z][A-Za-z'-]*", note)
        if len(note_words) >= 2 and not re.search(r"\d", note):
            term = search_term(" ".join(note_words))
            if term and term not in terms:
                terms.append(term)
    words = search_term(name).split()
    if words and " ".join(words) not in terms:
        terms.append(" ".join(words))
    for keep in (3, 2):
        if len(words) > keep:
            short = " ".join(words[-keep:])
            if len(short) >= TERM_MIN_CHARS and short not in terms:
                terms.append(short)
    return terms


def _positive(value):
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


def item_price(item: dict) -> float | None:
    """Shelf price of a product item. Kroger sends promo = 0 when there is
    no sale, so zero means "missing", never "free". Store price first, then
    the national price."""
    for block in ("price", "nationalPrice"):
        price = item.get(block) or {}
        value = _positive(price.get("regular")) or _positive(price.get("promo"))
        if value is not None:
            return value
    return None


class KrogerMissingKeyError(MissingKeyError):
    pass


class KrogerError(ServiceError):
    pass


class KrogerClient:
    def __init__(
        self,
        client_id: str,
        client_secret: str,
        zip_code: str | None = None,
        cache=None,
        *,
        timeout: float = 30,
        retries: int = 2,
        backoff: float = 0.5,
    ):
        self.client_id = client_id
        self.client_secret = client_secret
        self.zip_code = zip_code
        self.cache = cache
        self.timeout = timeout
        self.retries = retries
        self.backoff = backoff
        self._token_mem: tuple[str, float] | None = None  # (token, expires_at)

    def _require_creds(self):
        if not (self.client_id and self.client_secret):
            raise KrogerMissingKeyError(
                "Kroger credentials are not configured. Prices are unavailable "
                "until KROGER_CLIENT_ID and KROGER_CLIENT_SECRET are set in "
                ".env (free keys at https://developer.kroger.com)."
            )

    def _secrets(self):
        return (self.client_id, self.client_secret)

    def _token(self) -> str:
        self._require_creds()
        now = time.time()
        if self._token_mem and self._token_mem[1] > now + TOKEN_TTL_MARGIN:
            return self._token_mem[0]
        if self.cache is not None:
            cached = self.cache.get_json("kroger", "token")
            if cached and cached.get("expires_at", 0) > now + TOKEN_TTL_MARGIN:
                self._token_mem = (cached["token"], cached["expires_at"])
                return cached["token"]
        try:
            resp = http_request(
                "POST",
                f"{API_ROOT}/connect/oauth2/token",
                auth=(self.client_id, self.client_secret),
                data={"grant_type": "client_credentials", "scope": "product.compact"},
                timeout=(5, self.timeout),
                retries=self.retries,
                backoff=self.backoff,
                secret_values=self._secrets(),
            )
        except HttpError as exc:
            raise KrogerError(str(exc)) from exc
        body = resp.json()
        try:
            token = body["access_token"]
            expires_at = now + int(body.get("expires_in", 1800)) - TOKEN_TTL_MARGIN
        except (KeyError, TypeError) as exc:
            raise KrogerError(
                "Kroger token response missing access_token"
            ) from exc
        self._token_mem = (token, expires_at)
        if self.cache is not None:
            self.cache.set_json(
                "kroger", "token", {"token": token, "expires_at": expires_at},
                ttl_seconds=expires_at - now,
            )
        return token

    def _get(self, url: str, params: dict):
        try:
            return http_request(
                "GET",
                url,
                headers={"Authorization": f"Bearer {self._token()}"},
                params=params,
                timeout=(5, self.timeout),
                retries=self.retries,
                backoff=self.backoff,
                secret_values=self._secrets(),
            )
        except HttpError as exc:
            raise KrogerError(str(exc)) from exc

    def nearest_location(self) -> dict:
        """Nearest store to the configured ZIP; {id, name, address, city, state, zip}."""
        self._require_creds()
        if not self.zip_code:
            raise KrogerError(
                "No store ZIP code configured. Set KROGER_ZIP_CODE in .env or "
                "choose a location in the Targets & Budget tab."
            )
        key = f"location:{self.zip_code}"
        if self.cache is not None:
            hit = self.cache.get_json("kroger", key)
            if hit is not None:
                return hit
        data = self._get(
            f"{API_ROOT}/locations",
            {"filter.zipCode.near": self.zip_code, "filter.limit": 1,
             "filter.radiusInMiles": LOCATION_RADIUS_MILES},
        ).json()
        stores = data.get("data", [])
        if not stores:
            raise KrogerError(
                f"No Kroger store found near ZIP code {self.zip_code}."
            )
        store = stores[0]
        address = store.get("address", {})
        location = {
            "id": store.get("locationId"),
            "name": store.get("name"),
            "address": address.get("addressLine1"),
            "city": address.get("city"),
            "state": address.get("state"),
            "zip": address.get("zipCode"),
        }
        if self.cache is not None:
            self.cache.set_json("kroger", key, location, LOCATION_TTL)
        return location

    def products(self, term: str, location_id: str | None = None, limit: int = 5) -> list[dict]:
        """Search products by ingredient term at a store location."""
        self._require_creds()
        term = search_term(term)
        if not term:
            return []
        location_id = location_id or self.nearest_location()["id"]
        key = f"products:{term.lower()}:{location_id}:{limit}"
        if self.cache is not None:
            hit = self.cache.get_json("kroger", key)
            if hit is not None:
                return hit
        data = self._get(
            f"{API_ROOT}/products",
            {
                "filter.term": term,
                "filter.locationId": location_id,
                "filter.limit": limit,
            },
        ).json()
        products = []
        for p in data.get("data", []):
            items = p.get("items") or []
            if not items:
                continue
            item = items[0]
            price = item_price(item)
            products.append({
                "product_id": p.get("productId"),
                "description": p.get("description"),
                "price": price,
                "size": item.get("size"),
                "size_unit": item.get("sizeUnit"),
            })
        if self.cache is not None:
            self.cache.set_json("kroger", key, products, PRODUCT_TTL)
        return products

    def best_price(self, term: str, location_id: str | None = None) -> dict:
        """Cheapest Kroger listing for an ingredient term.

        Compared per gram when package sizes are known, so a tiny packet
        never beats a normal package just by having a lower sticker price;
        listings without a readable size are only used if no sized one is.
        """
        from pantry.units import package_grams

        priced = []
        for candidate in fallback_terms(term):
            listings = self.products(candidate, location_id=location_id)
            priced = [p for p in listings if p["price"] is not None]
            if priced:
                break
        if not priced:
            raise KrogerError(
                f"No priced Kroger products found for '{term}'."
            )
        sized = [(p["price"] / g, p) for p in priced
                 if (g := package_grams(p.get("size"), p.get("size_unit"), term))]
        if sized:
            return min(sized, key=lambda pair: pair[0])[1]
        return min(priced, key=lambda p: p["price"])
