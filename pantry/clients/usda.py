"""USDA FoodData Central client: per-100g macros, cached in SQLite.

Every lookup is cached (searches 30 days, nutrient details 90 days); a missing
key raises USDAMissingKeyError so the UI can show "unavailable" instead of
inventing numbers.
"""
from __future__ import annotations

from urllib.parse import quote

from pantry.clients.base import HttpError, MissingKeyError, ServiceError, http_request

API_ROOT = "https://api.nal.usda.gov/fdc/v1"

# USDA nutrient numbers -> our macro fields (per 100 g)
NUTRIENT_IDS = {208: "energy_kcal", 203: "protein_g", 205: "carbs_g", 204: "fat_g"}

SEARCH_TTL = 30 * 86400
NUTRIENT_TTL = 90 * 86400


class USDAMissingKeyError(MissingKeyError):
    pass


class USDAError(ServiceError):
    pass


class USDAClient:
    def __init__(
        self,
        api_key: str,
        cache=None,
        *,
        timeout: float = 30,
        retries: int = 2,
        backoff: float = 0.5,
    ):
        self.api_key = api_key
        self.cache = cache
        self.timeout = timeout
        self.retries = retries
        self.backoff = backoff

    def _require_key(self):
        if not self.api_key:
            raise USDAMissingKeyError(
                "USDA API key is not configured. Macros are unavailable until "
                "USDA_API_KEY is set in .env (get a free key at "
                "https://fdc.nal.usda.gov/api-key-signup.html)."
            )

    def _get(self, url: str):
        try:
            return http_request(
                "GET",
                url,
                timeout=(5, self.timeout),
                retries=self.retries,
                backoff=self.backoff,
                secret_values=(self.api_key,),
            )
        except HttpError as exc:
            raise USDAError(str(exc)) from exc

    def search_foods(self, query: str, page_size: int = 5) -> list[dict]:
        """Search foods by name; returns [{fdc_id, description, data_type, brand}]."""
        self._require_key()
        key = f"search:{query.strip().lower()}"
        if self.cache is not None:
            hit = self.cache.get_json("usda", key)
            if hit is not None:
                return hit
        url = (
            f"{API_ROOT}/foods/search?api_key={self.api_key}"
            f"&query={quote(query)}&pageSize={page_size}"
        )
        data = self._get(url).json()
        foods = [
            {
                "fdc_id": f.get("fdcId"),
                "description": f.get("description"),
                "data_type": f.get("dataType"),
                "brand": f.get("brandOwner"),
            }
            for f in data.get("foods", [])
        ]
        if self.cache is not None:
            self.cache.set_json("usda", key, foods, SEARCH_TTL)
        return foods

    def food_nutrients(self, fdc_id) -> dict:
        """Macros per 100 g: {energy_kcal, protein_g, carbs_g, fat_g} (None if unknown)."""
        self._require_key()
        key = f"nutrients:{fdc_id}"
        if self.cache is not None:
            hit = self.cache.get_json("usda", key)
            if hit is not None:
                return hit
        data = self._get(f"{API_ROOT}/food/{fdc_id}?api_key={self.api_key}").json()
        macros = self._extract_macros(data)
        if self.cache is not None:
            self.cache.set_json("usda", key, macros, NUTRIENT_TTL)
        return macros

    def _extract_macros(self, food: dict) -> dict:
        out: dict[str, float | None] = {
            "energy_kcal": None, "protein_g": None, "carbs_g": None, "fat_g": None,
        }
        for item in food.get("foodNutrients", []):
            if "nutrient" in item:
                number = item["nutrient"].get("number")
                amount = item.get("amount")
            else:  # search-result shape
                number = item.get("nutrientId")
                amount = item.get("value")
            if number is None:
                continue
            field = NUTRIENT_IDS.get(int(number))
            if field and amount is not None:
                out[field] = float(amount)
        return out
