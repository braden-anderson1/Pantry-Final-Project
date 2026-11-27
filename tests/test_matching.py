"""Ingredient matching tests: exact/alias/embedding fallback, thresholds."""
import hashlib
import math

import pytest

from pantry.matching import (
    EMBED_MATCH_THRESHOLD,
    MatchResult,
    cosine,
    match_all,
    match_ingredient,
    normalize_name,
)


def _unit(text):
    h = hashlib.sha256(text.encode()).digest()
    v = [b / 255 for b in h[:48]]
    norm = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / norm for x in v]


def _blend(a, b, weight):
    v = [x + weight * y for x, y in zip(a, b)]
    norm = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / norm for x in v]


class FakeEmbeddings:
    """Deterministic fake: equivalent pairs score ~0.99, unrelated ~0."""

    def __init__(self, equivalents=()):
        self.equivalents = set(equivalents)
        self.calls = []

    def _vec(self, text):
        for a, b in self.equivalents:
            if text == a:
                return _blend(_unit(a), _unit(b), 0.9)
            if text == b:
                return _blend(_unit(b), _unit(a), 0.9)
        return _unit(text)

    def embed(self, texts):
        self.calls.append(list(texts))
        return [self._vec(t) for t in texts]


AVAILABLE = ["whole milk", "eggs", "green onions", "butter"]


class TestNormalize:
    def test_case_whitespace(self):
        assert normalize_name("  Whole Milk ") == "whole milk"

    def test_plural_singular(self):
        assert normalize_name("eggs") == "egg"
        assert normalize_name("onions") == "onion"
        assert normalize_name("bread") == "bread"
        assert normalize_name("lettuce") == "lettuce"  # -ce, not plural


class TestExactAndAlias:
    def test_exact_match(self):
        result = match_ingredient("eggs", AVAILABLE, [])
        assert result.matched
        assert result.matched_name == "eggs"
        assert result.method == "exact"

    def test_plural_matches_singular_inventory(self):
        result = match_ingredient("egg", ["eggs"], [])
        assert result.matched and result.matched_name == "eggs"

    def test_alias_match(self):
        result = match_ingredient("scallions", AVAILABLE, [])
        assert result.matched
        assert result.matched_name == "green onions"
        assert result.method == "alias"

    def test_alias_with_plural_normalization(self):
        result = match_ingredient("spring onion", AVAILABLE, [])
        assert result.matched and result.matched_name == "green onions"

    def test_staples_always_match(self):
        result = match_ingredient("salt", AVAILABLE, ["salt", "water"])
        assert result.matched
        assert result.method == "exact"
        assert result.matched_name == "salt"

    def test_no_match_without_embeddings(self):
        result = match_ingredient("dragonfruit", AVAILABLE, [])
        assert not result.matched
        assert result.method == "none"
        assert result.matched_name is None


class TestEmbeddingFallback:
    def test_equivalent_pair_matches_above_threshold(self):
        fake = FakeEmbeddings(equivalents=[("sriracha", "sriracha sauce")])
        result = match_ingredient("sriracha", ["sriracha sauce"], [],
                                  embeddings=fake)
        assert result.matched
        assert result.method == "embedding"
        assert result.matched_name == "sriracha sauce"
        assert result.similarity >= EMBED_MATCH_THRESHOLD

    def test_unrelated_pair_stays_unmatched(self):
        fake = FakeEmbeddings()
        result = match_ingredient("sriracha", AVAILABLE, [], embeddings=fake)
        assert not result.matched
        assert result.method == "embedding"
        assert result.similarity < EMBED_MATCH_THRESHOLD

    def test_alias_wins_without_embedding_call(self):
        fake = FakeEmbeddings()
        result = match_ingredient("scallions", AVAILABLE, [], embeddings=fake)
        assert result.matched and result.method == "alias"
        assert fake.calls == []  # exact/alias pass never hits embeddings

    def test_match_all_batches_one_embedding_call(self):
        fake = FakeEmbeddings()
        results = match_all(["scallions", "eggs", "truffle"],
                            AVAILABLE, [], embeddings=fake)
        assert len(results) == 3
        assert results[0].matched and results[0].method == "alias"
        assert results[1].matched and results[1].method == "exact"
        assert results[2].method == "embedding" and not results[2].matched
        assert len(fake.calls) == 1
        texts = fake.calls[0]
        # only the unmatched query is embedded, batched with all candidates
        assert len(texts) == 1 + len(AVAILABLE)


class TestMatchResult:
    def test_repr_is_compact(self):
        r = MatchResult(matched=True, matched_name="eggs", method="exact",
                        similarity=None)
        text = str(r)
        assert "eggs" in text and "exact" in text

    def test_cosine_of_identical_vectors(self):
        v = [0.3, 0.4, 0.5]
        assert cosine(v, v) == pytest.approx(1.0)
        assert cosine(v, [1.0, 0.0, 0.0]) == pytest.approx(
            0.3 / math.sqrt(0.3**2 + 0.4**2 + 0.5**2))
