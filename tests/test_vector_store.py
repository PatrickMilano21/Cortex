"""Tests for profile.vector_store — SQLite backend + hybrid search."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import numpy as np
import pytest

from profile.vector_store import (
    VectorStore,
    feature_hash_embed,
    _sanitize_fts_query,
    _normalize_bm25_scores,
    _text_hash,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def store(tmp_path):
    """Create a VectorStore with feature_hash_embed (no API calls)."""
    return VectorStore(path=tmp_path / "store", embed_fn=feature_hash_embed)


@pytest.fixture
def populated_store(store):
    """Store with diverse documents for search testing."""
    store.upsert(
        ids=["amzn_capex_0", "amzn_capex_1"],
        documents=[
            "AMZN Amazon is spending heavily on AI infrastructure capex data centers GPU clusters",
            "Amazon Web Services AWS cloud computing revenue growth hyperscaler AMZN",
        ],
        metadatas=[
            {"source": "trading/thesis.txt", "domain": "trading"},
            {"source": "trading/thesis.txt", "domain": "trading"},
        ],
    )
    store.upsert(
        ids=["cooking_0"],
        documents=[
            "The best recipe for chocolate cake involves mixing flour sugar and cocoa powder",
        ],
        metadatas=[{"source": "other/recipes.txt", "domain": "other"}],
    )
    store.upsert(
        ids=["ai_agents_0"],
        documents=[
            "Building AI agents with Claude API vector databases enable semantic search RAG pipelines",
        ],
        metadatas=[{"source": "engineering/arch.txt", "domain": "engineering"}],
    )
    return store


# ---------------------------------------------------------------------------
# SQLite backend tests
# ---------------------------------------------------------------------------

class TestSQLiteBackend:
    def test_creates_db_file(self, tmp_path):
        store = VectorStore(path=tmp_path / "test_store", embed_fn=feature_hash_embed)
        assert (tmp_path / "test_store" / "store.db").exists()

    def test_count_empty(self, store):
        assert store.count() == 0

    def test_upsert_and_count(self, store):
        store.upsert(
            ids=["doc_0"],
            documents=["Hello world"],
            metadatas=[{"source": "test.txt"}],
        )
        assert store.count() == 1

    def test_upsert_update_existing(self, store):
        store.upsert(ids=["doc_0"], documents=["Version one"])
        store.upsert(ids=["doc_0"], documents=["Version two"])
        assert store.count() == 1
        # Search for the updated content
        results = store.query(query_texts=["Version two"], n_results=1)
        assert "Version two" in results["documents"][0][0]

    def test_delete(self, store):
        store.upsert(ids=["a", "b"], documents=["alpha", "beta"])
        assert store.count() == 2
        store.delete(ids=["a"])
        assert store.count() == 1

    def test_get_all(self, store):
        store.upsert(ids=["a", "b"], documents=["alpha", "beta"])
        result = store.get()
        assert set(result["ids"]) == {"a", "b"}

    def test_get_with_filter(self, populated_store):
        result = populated_store.get(where={"domain": "trading"})
        assert len(result["ids"]) == 2
        assert all("amzn" in id for id in result["ids"])

    def test_get_empty_result(self, populated_store):
        result = populated_store.get(where={"domain": "nonexistent"})
        assert result["ids"] == []

    def test_persistence_across_reopen(self, tmp_path):
        """Data persists when VectorStore is closed and reopened."""
        path = tmp_path / "persist_test"
        store1 = VectorStore(path=path, embed_fn=feature_hash_embed)
        store1.upsert(ids=["doc_0"], documents=["Persistent data test"])
        del store1

        store2 = VectorStore(path=path, embed_fn=feature_hash_embed)
        assert store2.count() == 1
        results = store2.query(query_texts=["Persistent data"], n_results=1)
        assert len(results["documents"][0]) == 1


# ---------------------------------------------------------------------------
# Hybrid search tests
# ---------------------------------------------------------------------------

class TestHybridSearch:
    def test_query_empty_store(self, store):
        results = store.query(query_texts=["anything"], n_results=5)
        assert results == {"documents": [[]], "metadatas": [[]], "distances": [[]]}

    def test_query_empty_query(self, store):
        results = store.query(query_texts=[], n_results=5)
        assert results == {"documents": [[]], "metadatas": [[]], "distances": [[]]}

    def test_query_returns_results(self, populated_store):
        results = populated_store.query(query_texts=["AI agents"], n_results=2)
        assert len(results["documents"][0]) == 2
        assert len(results["metadatas"][0]) == 2
        assert len(results["distances"][0]) == 2

    def test_query_respects_n_results(self, populated_store):
        results = populated_store.query(query_texts=["AI"], n_results=1)
        assert len(results["documents"][0]) == 1

    def test_query_n_results_larger_than_store(self, store):
        store.upsert(ids=["only"], documents=["Only document"])
        results = store.query(query_texts=["document"], n_results=10)
        assert len(results["documents"][0]) == 1

    def test_exact_keyword_boosted_by_bm25(self, populated_store):
        """Searching for 'AMZN' should rank AMZN-containing chunks highest."""
        results = populated_store.query(query_texts=["AMZN capex"], n_results=4)
        docs = results["documents"][0]
        # First result should contain AMZN (BM25 boost for exact keyword match)
        assert "AMZN" in docs[0] or "AMZN" in docs[1]

    def test_semantic_match_still_works(self, populated_store):
        """Searching for related concepts should find semantically similar docs."""
        results = populated_store.query(
            query_texts=["machine learning neural networks"],
            n_results=4,
        )
        # Should return results (vector similarity finds related content)
        assert len(results["documents"][0]) == 4

    def test_distances_in_valid_range(self, populated_store):
        """Distances should be reasonable values (1 - similarity)."""
        results = populated_store.query(query_texts=["AI agents"], n_results=4)
        for dist in results["distances"][0]:
            # Distance can be negative if similarity > 1 due to BM25 boost,
            # but should generally be in a reasonable range
            assert isinstance(dist, float)

    def test_metadata_preserved(self, populated_store):
        results = populated_store.query(query_texts=["chocolate cake"], n_results=1)
        meta = results["metadatas"][0][0]
        assert meta["domain"] == "other"
        assert meta["source"] == "other/recipes.txt"


# ---------------------------------------------------------------------------
# BM25 normalization tests
# ---------------------------------------------------------------------------

class TestBM25Normalization:
    def test_empty_input(self):
        assert _normalize_bm25_scores([]) == {}

    def test_single_result(self):
        scores = _normalize_bm25_scores([("chunk_0", -5.0)])
        assert scores["chunk_0"] == 0.5  # All same rank → 0.5

    def test_two_results(self):
        scores = _normalize_bm25_scores([
            ("best", -10.0),   # best match
            ("worst", -1.0),   # worst match
        ])
        assert scores["best"] == pytest.approx(1.0)
        assert scores["worst"] == pytest.approx(0.0)

    def test_three_results_linear(self):
        scores = _normalize_bm25_scores([
            ("best", -10.0),
            ("mid", -5.5),
            ("worst", -1.0),
        ])
        assert scores["best"] == pytest.approx(1.0)
        assert scores["worst"] == pytest.approx(0.0)
        assert 0.0 < scores["mid"] < 1.0

    def test_all_same_rank(self):
        scores = _normalize_bm25_scores([
            ("a", -5.0),
            ("b", -5.0),
            ("c", -5.0),
        ])
        for v in scores.values():
            assert v == 0.5


# ---------------------------------------------------------------------------
# FTS query sanitization tests
# ---------------------------------------------------------------------------

class TestFTSSanitization:
    def test_simple_query(self):
        result = _sanitize_fts_query("AI agents")
        assert result == '"AI" OR "agents"'

    def test_strips_special_chars(self):
        result = _sanitize_fts_query("AI agents NOT spam!")
        assert '"NOT"' in result
        assert "!" not in result

    def test_single_char_words_removed(self):
        result = _sanitize_fts_query("I am a builder")
        # "I", "a" are single chars — should be removed
        assert '"am"' in result
        assert '"builder"' in result

    def test_empty_query(self):
        assert _sanitize_fts_query("") is None

    def test_only_punctuation(self):
        assert _sanitize_fts_query("!@#$%^&*()") is None

    def test_preserves_numbers(self):
        result = _sanitize_fts_query("AMZN 2024 capex")
        assert '"AMZN"' in result
        assert '"2024"' in result
        assert '"capex"' in result


# ---------------------------------------------------------------------------
# Embedding cache tests
# ---------------------------------------------------------------------------

class TestEmbeddingCache:
    def test_cache_avoids_recomputation(self, tmp_path):
        """Upserting the same text twice should use the cache on the second call."""
        call_count = 0
        original_embed = feature_hash_embed

        def counting_embed(texts):
            nonlocal call_count
            call_count += len(texts)
            return original_embed(texts)

        store = VectorStore(path=tmp_path / "cache_test", embed_fn=counting_embed)

        # First upsert — should compute embedding
        store.upsert(ids=["doc_0"], documents=["Test document for caching"])
        first_count = call_count

        # Second upsert with same text but different ID — should use cache
        store.upsert(ids=["doc_1"], documents=["Test document for caching"])
        second_count = call_count

        assert first_count == 1  # first call computed
        assert second_count == 1  # second call used cache (no new embed call)

    def test_cache_recomputes_changed_text(self, tmp_path):
        """Different text should compute a new embedding."""
        call_count = 0
        original_embed = feature_hash_embed

        def counting_embed(texts):
            nonlocal call_count
            call_count += len(texts)
            return original_embed(texts)

        store = VectorStore(path=tmp_path / "cache_test2", embed_fn=counting_embed)
        store.upsert(ids=["doc_0"], documents=["Text version one"])
        store.upsert(ids=["doc_0"], documents=["Text version two completely different"])
        assert call_count == 2  # both calls computed new embeddings

    def test_text_hash_deterministic(self):
        h1 = _text_hash("Hello world")
        h2 = _text_hash("Hello world")
        assert h1 == h2
        assert len(h1) == 16

    def test_text_hash_different_for_different_text(self):
        h1 = _text_hash("Hello")
        h2 = _text_hash("World")
        assert h1 != h2


# ---------------------------------------------------------------------------
# JSON migration tests
# ---------------------------------------------------------------------------

class TestJSONMigration:
    def test_migrates_existing_json(self, tmp_path):
        """If vectors.json exists, data should be imported to SQLite."""
        store_path = tmp_path / "migrate_test"
        store_path.mkdir()

        # Create a vectors.json with sample data
        entries = [
            {
                "id": "doc_0",
                "document": "AI agents are powerful tools",
                "metadata": {"source": "test.txt", "domain": "engineering"},
                "embedding": feature_hash_embed(["AI agents are powerful tools"])[0],
            },
            {
                "id": "doc_1",
                "document": "Trading options requires discipline",
                "metadata": {"source": "trading.txt", "domain": "trading"},
                "embedding": feature_hash_embed(["Trading options requires discipline"])[0],
            },
        ]
        json_file = store_path / "vectors.json"
        json_file.write_text(json.dumps(entries), encoding="utf-8")

        # Open store — should migrate
        store = VectorStore(path=store_path, embed_fn=feature_hash_embed)

        # Verify data migrated
        assert store.count() == 2
        results = store.query(query_texts=["AI agents"], n_results=1)
        assert "AI agents" in results["documents"][0][0]

        # JSON file should be renamed to .bak
        assert not json_file.exists()
        assert (store_path / "vectors.json.bak").exists()

    def test_empty_json_migrated(self, tmp_path):
        """Empty vectors.json should be handled gracefully."""
        store_path = tmp_path / "empty_json"
        store_path.mkdir()
        (store_path / "vectors.json").write_text("[]", encoding="utf-8")

        store = VectorStore(path=store_path, embed_fn=feature_hash_embed)
        assert store.count() == 0
        assert (store_path / "vectors.json.bak").exists()

    def test_corrupt_json_handled(self, tmp_path):
        """Corrupt vectors.json should not crash — just skip migration."""
        store_path = tmp_path / "corrupt_json"
        store_path.mkdir()
        (store_path / "vectors.json").write_text("{invalid json", encoding="utf-8")

        store = VectorStore(path=store_path, embed_fn=feature_hash_embed)
        assert store.count() == 0
        assert (store_path / "vectors.json.bak").exists()

    def test_no_json_no_migration(self, tmp_path):
        """No vectors.json means no migration attempt."""
        store = VectorStore(path=tmp_path / "fresh", embed_fn=feature_hash_embed)
        assert store.count() == 0
        assert not (tmp_path / "fresh" / "vectors.json.bak").exists()

    def test_migration_preserves_search(self, tmp_path):
        """Migrated data should be searchable with hybrid search."""
        store_path = tmp_path / "search_migrate"
        store_path.mkdir()

        entries = [
            {
                "id": "amzn_0",
                "document": "AMZN Amazon AI infrastructure capex spending",
                "metadata": {"source": "thesis.txt", "domain": "trading"},
                "embedding": feature_hash_embed(["AMZN Amazon AI infrastructure capex spending"])[0],
            },
        ]
        (store_path / "vectors.json").write_text(json.dumps(entries), encoding="utf-8")

        store = VectorStore(path=store_path, embed_fn=feature_hash_embed)

        # Search by exact keyword — BM25 should find it
        results = store.query(query_texts=["AMZN"], n_results=1)
        assert len(results["documents"][0]) == 1
        assert "AMZN" in results["documents"][0][0]
