"""Client assembly: wires Settings into ready-to-use service clients.

build_clients(settings) -> Clients(qwen, embeddings, usda, kroger, cache).
Raises ClassEndpointsError when the class-endpoints.txt handout is missing;
USDA/Kroger clients construct fine without keys and raise MissingKeyError at
call time so each UI feature can show "unavailable" independently.
"""
from __future__ import annotations

from dataclasses import dataclass

from pantry.cache import SQLiteCache
from pantry.clients.embeddings import EmbeddingsClient
from pantry.clients.kroger import KrogerClient
from pantry.clients.qwen import QwenClient
from pantry.clients.usda import USDAClient
from pantry.config import PROJECT_ROOT, Settings, load_class_endpoints

DEFAULT_CACHE_PATH = PROJECT_ROOT / "data" / "cache.db"


@dataclass
class Clients:
    qwen: QwenClient
    embeddings: EmbeddingsClient
    usda: USDAClient
    kroger: KrogerClient
    cache: SQLiteCache


def build_clients(settings: Settings, cache_path=None, *, seed: int = 42) -> Clients:
    cache = SQLiteCache(cache_path or DEFAULT_CACHE_PATH)
    endpoints = load_class_endpoints(settings)
    chat = endpoints.get(9001)
    embeddings_ep = endpoints.get(9002)
    if not chat.base_url or not embeddings_ep.base_url:
        from pantry.config import ClassEndpointsError
        raise ClassEndpointsError(
            "class-endpoints.txt is missing Base URL/Model details for ports "
            "9001/9002; the handout may be out of date."
        )
    return Clients(
        qwen=QwenClient(chat.base_url, chat.api_key, chat.model, seed=seed),
        embeddings=EmbeddingsClient(
            embeddings_ep.base_url, embeddings_ep.api_key, embeddings_ep.model
        ),
        usda=USDAClient(settings.usda_api_key, cache=cache),
        kroger=KrogerClient(
            settings.kroger_client_id,
            settings.kroger_client_secret,
            settings.kroger_zip_code,
            cache=cache,
        ),
        cache=cache,
    )
