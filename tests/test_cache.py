"""SQLiteCache persistence + TTL behavior (mocked: pure local, no network)."""
import json

import pytest

from pantry.cache import SQLiteCache


def make_cache(tmp_path, now=None):
    return SQLiteCache(tmp_path / "cache.db", now=now or (lambda: 1000.0))


class TestGetSet:
    def test_string_roundtrip(self, tmp_path):
        cache = make_cache(tmp_path)
        cache.set("ns", "k", "hello", ttl_seconds=60)
        assert cache.get("ns", "k") == "hello"

    def test_json_roundtrip(self, tmp_path):
        cache = make_cache(tmp_path)
        cache.set_json("ns", "k", {"a": [1, 2]}, ttl_seconds=60)
        assert cache.get_json("ns", "k") == {"a": [1, 2]}

    def test_missing_key_returns_none(self, tmp_path):
        assert make_cache(tmp_path).get("ns", "nope") is None

    def test_namespaces_are_isolated(self, tmp_path):
        cache = make_cache(tmp_path)
        cache.set("a", "k", "1", 60)
        cache.set("b", "k", "2", 60)
        assert cache.get("a", "k") == "1"
        assert cache.get("b", "k") == "2"

    def test_overwrite_replaces_value(self, tmp_path):
        cache = make_cache(tmp_path)
        cache.set("ns", "k", "first", 60)
        cache.set("ns", "k", "second", 60)
        assert cache.get("ns", "k") == "second"

    def test_persists_across_instances(self, tmp_path):
        path = tmp_path / "cache.db"
        SQLiteCache(path).set("ns", "k", "still-here", 3600)
        assert SQLiteCache(path).get("ns", "k") == "still-here"


class TestTtl:
    def test_expired_entry_is_not_returned(self, tmp_path):
        cache = make_cache(tmp_path, now=lambda: 1000.0)
        cache.set("ns", "k", "fresh", ttl_seconds=10)
        later = make_cache(tmp_path, now=lambda: 1011.0)
        assert later.get("ns", "k") is None

    def test_negative_ttl_expires_immediately(self, tmp_path):
        cache = make_cache(tmp_path)
        cache.set("ns", "k", "x", ttl_seconds=-5)
        assert cache.get("ns", "k") is None


class TestClear:
    def test_clear_namespace(self, tmp_path):
        cache = make_cache(tmp_path)
        cache.set("a", "k", "1", 60)
        cache.set("b", "k", "2", 60)
        cache.clear(namespace="a")
        assert cache.get("a", "k") is None
        assert cache.get("b", "k") == "2"

    def test_clear_everything(self, tmp_path):
        cache = make_cache(tmp_path)
        cache.set("a", "k", "1", 60)
        cache.set("b", "k", "2", 60)
        cache.clear()
        assert cache.get("a", "k") is None
        assert cache.get("b", "k") is None
