"""Qwen chat/vision client tests. HTTP fully mocked via conftest.patch_requests."""
import json

import pytest

from conftest import FakeResponse, patch_requests
from pantry.clients.qwen import QwenClient

SCHEMA = {"type": "object", "properties": {"name": {"type": "string"}},
          "required": ["name"]}

BASE = "http://class.example.test:9001/v1"
KEY = "test-class-key-9001"


def make_client(**kw):
    return QwenClient(BASE, KEY, "qwen-test-35b", **kw)


def chat_payload(payload):
    return payload["messages"][-1]["content"]


@pytest.fixture(autouse=True)
def no_retry_sleep(no_sleep):
    return no_sleep


class TestChatJson:
    def test_returns_parsed_validated_dict(self, monkeypatch):
        calls = {}

        def handler(url, method, **kwargs):
            calls.update(kwargs.get("json", {}))
            return FakeResponse(payload={"choices": [{
                "message": {"role": "assistant", "content": '{"name": "stir-fry"}'}}]})

        patch_requests(monkeypatch, handler)
        result = make_client().chat_json([{"role": "user", "content": "plan"}], schema=SCHEMA)
        assert result == {"name": "stir-fry"}
        assert calls["model"] == "qwen-test-35b"
        assert calls["reasoning_effort"] == "none"
        assert calls["response_format"] == {"type": "json_object"}

    def test_temperature_is_clamped_to_0_3(self, monkeypatch):
        seen = {}

        def handler(url, method, **kwargs):
            seen.update(kwargs["json"])
            return FakeResponse(payload={"choices": [{
                "message": {"role": "assistant", "content": '{"name": "x"}'}}]})

        patch_requests(monkeypatch, handler)
        make_client().chat_json([{"role": "user", "content": "hi"}], schema=SCHEMA, temperature=0.9)
        assert seen["temperature"] == 0.3

    def test_temperature_zero_respected(self, monkeypatch):
        seen = {}

        def handler(url, method, **kwargs):
            seen["temperature"] = kwargs["json"]["temperature"]
            return FakeResponse(payload={"choices": [{
                "message": {"role": "assistant", "content": '{"name": "x"}'}}]})

        patch_requests(monkeypatch, handler)
        make_client().chat_json([{"role": "user", "content": "hi"}], schema=SCHEMA, temperature=0.0)
        assert seen["temperature"] == 0.0

    def test_repairs_invalid_json_then_succeeds(self, monkeypatch):
        attempts = []

        def handler(url, method, **kwargs):
            attempts.append(kwargs["json"]["messages"])
            content = "not json at all" if len(attempts) == 1 else '{"name": "ok"}'
            return FakeResponse(payload={"choices": [{
                "message": {"role": "assistant", "content": content}}]})

        patch_requests(monkeypatch, handler)
        result = make_client().chat_json([{"role": "user", "content": "go"}], schema=SCHEMA)
        assert result == {"name": "ok"}
        assert len(attempts) == 2

    def test_retries_on_schema_violation(self, monkeypatch):
        attempts = []

        def handler(url, method, **kwargs):
            attempts.append(1)
            content = '{"wrong_field": 1}' if len(attempts) == 1 else '{"name": "fixed"}'
            return FakeResponse(payload={"choices": [{
                "message": {"role": "assistant", "content": content}}]})

        patch_requests(monkeypatch, handler)
        result = make_client().chat_json([{"role": "user", "content": "go"}], schema=SCHEMA)
        assert result == {"name": "fixed"}
        assert len(attempts) == 2

    def test_exhausts_attempts_then_raises(self, monkeypatch):
        calls = []

        def handler(url, method, **kwargs):
            calls.append(1)
            return FakeResponse(payload={"choices": [{
                "message": {"role": "assistant", "content": "nope"}}]})

        patch_requests(monkeypatch, handler)
        from pantry.clients.qwen import QwenError
        with pytest.raises(QwenError, match="3 attempts"):
            make_client().chat_json([{"role": "user", "content": "go"}], schema=SCHEMA, attempts=3)
        assert len(calls) == 3

    def test_recovers_from_http_429(self, monkeypatch):
        calls = []

        def handler(url, method, **kwargs):
            calls.append(1)
            if len(calls) == 1:
                return FakeResponse(status=429, text="rate limited")
            return FakeResponse(payload={"choices": [{
                "message": {"role": "assistant", "content": '{"name": "retried"}'}}]})

        patch_requests(monkeypatch, handler)
        result = make_client().chat_json([{"role": "user", "content": "go"}], schema=SCHEMA)
        assert result == {"name": "retried"}
        assert len(calls) == 2

    def test_recovers_from_timeout(self, monkeypatch):
        import requests
        calls = []

        def handler(url, method, **kwargs):
            calls.append(1)
            if len(calls) == 1:
                raise requests.Timeout("slow server")
            return FakeResponse(payload={"choices": [{
                "message": {"role": "assistant", "content": '{"name": "slow-ok"}'}}]})

        patch_requests(monkeypatch, handler)
        result = make_client().chat_json([{"role": "user", "content": "go"}], schema=SCHEMA)
        assert result == {"name": "slow-ok"}

    def test_error_message_redacts_api_key(self, monkeypatch):
        def handler(url, method, **kwargs):
            return FakeResponse(status=500, text="boom")

        patch_requests(monkeypatch, handler)
        from pantry.clients.qwen import QwenError
        with pytest.raises(QwenError) as exc:
            make_client().chat_json([{"role": "user", "content": "go"}], schema=SCHEMA)
        assert KEY not in str(exc.value)


class TestChatTextAndVision:
    def test_chat_text_returns_content(self, monkeypatch):
        def handler(url, method, **kwargs):
            return FakeResponse(payload={"choices": [{
                "message": {"role": "assistant", "content": "plain answer"}}]})

        patch_requests(monkeypatch, handler)
        assert make_client().chat_text([{"role": "user", "content": "hi"}]) == "plain answer"

    def test_vision_sends_image_parts_and_parses_json(self, monkeypatch):
        seen = {}

        def handler(url, method, **kwargs):
            seen["content"] = kwargs["json"]["messages"][0]["content"]
            return FakeResponse(payload={"choices": [{
                "message": {"role": "assistant", "content": '{"name": "milk"}'}}]})

        patch_requests(monkeypatch, handler)
        result = make_client().vision_json(
            ["data:image/png;base64,AAAA"], "what is in this photo?", schema=SCHEMA)
        assert result == {"name": "milk"}
        parts = seen["content"]
        assert parts[0] == {"type": "text", "text": "what is in this photo?"}
        assert parts[1]["type"] == "image_url"
        assert parts[1]["image_url"]["url"] == "data:image/png;base64,AAAA"

    def test_vision_text_accepts_http_image_urls(self, monkeypatch):
        def handler(url, method, **kwargs):
            assert kwargs["json"]["messages"][0]["content"][1]["image_url"]["url"] == "http://img/x.png"
            return FakeResponse(payload={"choices": [{
                "message": {"role": "assistant", "content": "a dish"}}]})

        patch_requests(monkeypatch, handler)
        assert make_client().vision_text(["http://img/x.png"], "what dish?") == "a dish"
