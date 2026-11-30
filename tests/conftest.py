"""Shared fixtures/fakes for Pantry tests. Never touches real network or keys."""
import json

import pytest


@pytest.fixture
def db(tmp_path):
    from pantry.db import PantryDB
    return PantryDB(tmp_path / "pantry.db")

FAKE_ENDPOINTS = """Class Model API Endpoints

Hermes Auxiliary Vision Model / Classification LLM — 9001
Usage: chat + vision
Base URL: http://class.example.test:9001/v1
API Key: test-class-key-9001
Model: qwen-test-35b
Hugging Face: http://example.test/models/qwen

Text Embeddings — 9002
Base URL: http://class.example.test:9002
API Key: test-class-key-9002
Model: nemotron-test-1b
License: OpenMDW-1.1
"""

FAKE_ENV = {
    "USDA_API_KEY": "usda_FAKE_KEY_abc123",
    "KROGER_CLIENT_ID": "kroger_fake_id_0000",
    "KROGER_CLIENT_SECRET": "kroger_fake_secret_xyz987",
}


class FakeResponse:
    def __init__(self, status=200, payload=None, text=None):
        self.status_code = status
        self._payload = payload
        self.text = text if text is not None else json.dumps(payload) if payload is not None else ""

    def json(self):
        if self._payload is None:
            raise ValueError("no json body")
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            from requests import HTTPError
            raise HTTPError(f"{self.status_code} error", response=self)

    def __repr__(self):  # pragma: no cover
        return f"FakeResponse(status={self.status_code})"


@pytest.fixture
def no_sleep(monkeypatch):
    """Eliminate retry backoff sleeps in tests."""
    import time
    monkeypatch.setattr("time.sleep", lambda _s: None)


@pytest.fixture
def fake_settings(tmp_path, monkeypatch):
    """Settings built from fake env + a fake class-endpoints file."""
    from pantry.config import load_settings

    env_file = tmp_path / ".env"
    env_file.write_text("".join(f"{k}={v}\n" for k, v in FAKE_ENV.items()), encoding="utf-8")
    endpoints = tmp_path / "class-endpoints.txt"
    endpoints.write_text(FAKE_ENDPOINTS, encoding="utf-8")
    for name in ("USDA_API_KEY", "KROGER_CLIENT_ID", "KROGER_CLIENT_SECRET",
                 "KROGER_ZIP_CODE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("CLASS_ENDPOINTS_FILE", str(endpoints))
    settings = load_settings(env_file=env_file)
    return settings, tmp_path


def patch_requests(monkeypatch, handler):
    """handler(url, method, **kwargs) -> FakeResponse; raises -> propagates."""
    import requests

    def fake_request(method):
        def caller(url, **kwargs):
            return handler(url, method, **kwargs)
        return caller

    monkeypatch.setattr(requests, "post", fake_request("POST"))
    monkeypatch.setattr(requests, "get", fake_request("GET"))
