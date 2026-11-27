"""Nemotron embeddings client tests. HTTP fully mocked."""
import pytest

from conftest import FakeResponse, patch_requests
from pantry.clients.embeddings import EmbeddingsClient, EmbeddingsError

BASE = "http://class.example.test:9002"
KEY = "test-class-key-9002"


@pytest.fixture(autouse=True)
def no_retry_sleep(no_sleep):
    return no_sleep


class TestEmbed:
    def test_returns_vectors_and_sends_openai_shape(self, monkeypatch):
        seen = {}

        def handler(url, method, **kwargs):
            seen.update(kwargs.get("json", {}))
            seen["url"] = url
            return FakeResponse(payload={"object": "list", "data": [
                {"index": i, "object": "embedding", "embedding": [0.1] * (3 - i)}
                for i in range(2)]})

        patch_requests(monkeypatch, handler)
        client = EmbeddingsClient(BASE, KEY, "nemotron-test-1b")
        vectors = client.embed(["scallions", "green onions"])
        assert len(vectors) == 2
        assert len(vectors[0]) == 3
        assert seen["model"] == "nemotron-test-1b"
        assert seen["input"] == ["scallions", "green onions"]
        assert seen["url"] == f"{BASE}/v1/embeddings"

    def test_retries_on_500_then_succeeds(self, monkeypatch):
        calls = []

        def handler(url, method, **kwargs):
            calls.append(1)
            if len(calls) == 1:
                return FakeResponse(status=500, text="oops")
            return FakeResponse(payload={"data": [
                {"index": 0, "embedding": [0.5, 0.5]}]})

        patch_requests(monkeypatch, handler)
        assert EmbeddingsClient(BASE, KEY, "nemotron-test-1b").embed(["x"]) == [[0.5, 0.5]]
        assert len(calls) == 2

    def test_exhausted_raises_redacted_error(self, monkeypatch):
        def handler(url, method, **kwargs):
            return FakeResponse(status=503, text="down")

        patch_requests(monkeypatch, handler)
        with pytest.raises(EmbeddingsError) as exc:
            EmbeddingsClient(BASE, KEY, "nemotron-test-1b").embed(["x"])
        assert KEY not in str(exc.value)
