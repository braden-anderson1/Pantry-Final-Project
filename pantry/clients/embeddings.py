"""Nemotron text-embeddings client (class endpoint, port 9002).

Verified against the live server: POST {base_url}/v1/embeddings with an
OpenAI-compatible body ({model, input: [...]}); 2048-dim vectors. Note the
base URL has no /v1 suffix, but the endpoint path is /v1/embeddings.
"""
from __future__ import annotations

from pantry.clients.base import HttpError, ServiceError, http_request


class EmbeddingsError(ServiceError):
    pass


class EmbeddingsClient:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        *,
        timeout: float = 60,
        retries: int = 2,
        backoff: float = 0.5,
    ):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.timeout = timeout
        self.retries = retries
        self.backoff = backoff

    def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        try:
            resp = http_request(
                "POST",
                f"{self.base_url}/v1/embeddings",
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                json_body={"model": self.model, "input": list(texts)},
                timeout=(5, self.timeout),
                retries=self.retries,
                backoff=self.backoff,
                secret_values=(self.api_key,),
            )
        except HttpError as exc:
            raise EmbeddingsError(str(exc)) from exc
        data = resp.json()
        try:
            items = sorted(data["data"], key=lambda d: d["index"])
            return [d["embedding"] for d in items]
        except (KeyError, TypeError) as exc:
            raise EmbeddingsError(
                "Unexpected embeddings response shape (no data array)"
            ) from exc
