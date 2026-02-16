"""
Lightweight vector store using SQLite + FTS5 hybrid search.

Storage: SQLite database with profile_chunks, profile_chunks_fts, and
embedding_cache tables. Replaces the original JSON persistence.

Search: Hybrid blend of 0.7 * cosine similarity + 0.3 * BM25 keyword matching.
This finds both semantically similar chunks AND exact keyword matches.

Default embedding: OpenAI text-embedding-3-small (1536-dim).
Fallback: bag-of-words feature hashing (for tests / offline).

The embed function is configurable via the `embed_fn` parameter on VectorStore.
"""
import hashlib
import json
import re
import sqlite3
import time
from collections import Counter
from pathlib import Path
from typing import Callable

import numpy as np


EMBED_DIM_OPENAI = 1536
EMBED_DIM_HASH = 384

VECTOR_WEIGHT = 0.7
BM25_WEIGHT = 0.3


# ---------------------------------------------------------------------------
# Embedding functions
# ---------------------------------------------------------------------------

def _openai_embed(texts: list[str], max_retries: int = 3) -> list[list[float]]:
    """Batch-embed texts via OpenAI text-embedding-3-small with retry."""
    from openai import OpenAI

    client = OpenAI()  # reads OPENAI_API_KEY from env
    results: list[list[float]] = []
    for i in range(0, len(texts), 100):
        batch = texts[i : i + 100]
        for attempt in range(max_retries):
            try:
                response = client.embeddings.create(
                    input=batch, model="text-embedding-3-small"
                )
                results.extend([item.embedding for item in response.data])
                break
            except Exception:
                if attempt == max_retries - 1:
                    raise
                time.sleep(2 ** attempt)  # 1s, 2s backoff
    return results


def feature_hash_embed(texts: list[str]) -> list[list[float]]:
    """Bag-of-words feature hashing. No API call — for tests and offline use."""
    vectors = []
    for text in texts:
        words = re.findall(r"[a-z0-9]+", text.lower())
        counts = Counter(words)
        vec = np.zeros(EMBED_DIM_HASH, dtype=np.float32)
        for word, count in counts.items():
            idx = hash(word) % EMBED_DIM_HASH
            vec[idx] += count
        norm = np.linalg.norm(vec)
        if norm > 0:
            vec /= norm
        vectors.append(vec.tolist())
    return vectors


def _text_hash(text: str) -> str:
    """SHA-256[:16] of text content, used for embedding cache keys."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


# ---------------------------------------------------------------------------
# FTS helpers
# ---------------------------------------------------------------------------

def _sanitize_fts_query(raw: str) -> str | None:
    """Tokenize input and wrap each word in quotes for safe FTS5 matching.

    Uses OR so that partial matches still surface — BM25 naturally ranks
    chunks with more matching words higher.

    Example: 'AMZN AI capex spending' -> '"AMZN" OR "AI" OR "capex" OR "spending"'
    """
    tokens = re.findall(r"[a-zA-Z0-9_]+", raw)
    tokens = [t for t in tokens if len(t) > 1]
    if not tokens:
        return None
    return " OR ".join(f'"{t}"' for t in tokens)


def _normalize_bm25_scores(fts_results: list[tuple[str, float]]) -> dict[str, float]:
    """Normalize FTS5 BM25 ranks to 0-1 where best match = highest score.

    FTS5 rank is negative (more negative = better match).
    We normalize across the result set so the best match gets ~1.0
    and the worst gets ~0.0.
    """
    if not fts_results:
        return {}

    ranks = [rank for _, rank in fts_results]
    min_rank = min(ranks)  # most negative = best match
    max_rank = max(ranks)  # least negative = worst match

    if min_rank == max_rank:
        return {chunk_id: 0.5 for chunk_id, _ in fts_results}

    scores = {}
    for chunk_id, rank in fts_results:
        scores[chunk_id] = (max_rank - rank) / (max_rank - min_rank)

    return scores


# ---------------------------------------------------------------------------
# Schema
# ---------------------------------------------------------------------------

_SCHEMA = """
CREATE TABLE IF NOT EXISTS profile_chunks (
    id          TEXT PRIMARY KEY,
    document    TEXT NOT NULL,
    metadata    TEXT NOT NULL,
    embedding   BLOB NOT NULL,
    text_hash   TEXT NOT NULL,
    created_at  TEXT DEFAULT (datetime('now'))
);

CREATE VIRTUAL TABLE IF NOT EXISTS profile_chunks_fts USING fts5(
    document,
    content='profile_chunks',
    content_rowid='rowid'
);

CREATE TRIGGER IF NOT EXISTS chunks_ai AFTER INSERT ON profile_chunks BEGIN
    INSERT INTO profile_chunks_fts(rowid, document)
    VALUES (new.rowid, new.document);
END;

CREATE TRIGGER IF NOT EXISTS chunks_ad AFTER DELETE ON profile_chunks BEGIN
    INSERT INTO profile_chunks_fts(profile_chunks_fts, rowid, document)
    VALUES ('delete', old.rowid, old.document);
END;

CREATE TRIGGER IF NOT EXISTS chunks_au AFTER UPDATE ON profile_chunks BEGIN
    INSERT INTO profile_chunks_fts(profile_chunks_fts, rowid, document)
    VALUES ('delete', old.rowid, old.document);
    INSERT INTO profile_chunks_fts(rowid, document)
    VALUES (new.rowid, new.document);
END;

CREATE TABLE IF NOT EXISTS embedding_cache (
    text_hash   TEXT PRIMARY KEY,
    embedding   BLOB NOT NULL,
    updated_at  TEXT DEFAULT (datetime('now'))
);
"""


# ---------------------------------------------------------------------------
# VectorStore
# ---------------------------------------------------------------------------

class VectorStore:
    """Persistent vector store with SQLite backend and hybrid search.

    Combines cosine similarity (vector) with BM25 keyword matching (FTS5)
    using a 0.7/0.3 blend for smarter retrieval.
    """

    def __init__(
        self,
        path: str | Path,
        embed_fn: Callable[[list[str]], list[list[float]]] | None = None,
    ):
        self.path = Path(path)
        self.path.mkdir(parents=True, exist_ok=True)
        self._db_file = self.path / "store.db"
        self._json_file = self.path / "vectors.json"
        self._embed_fn = embed_fn or _openai_embed
        self._conn = self._init_db()
        self._maybe_migrate_json()

    def _init_db(self) -> sqlite3.Connection:
        """Create SQLite database and ensure schema exists."""
        conn = sqlite3.connect(str(self._db_file), check_same_thread=False)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.executescript(_SCHEMA)
        return conn

    def _maybe_migrate_json(self):
        """One-time migration from vectors.json to SQLite."""
        if not self._json_file.exists():
            return

        try:
            raw = self._json_file.read_text(encoding="utf-8")
            entries = json.loads(raw) if raw.strip() else []
        except (json.JSONDecodeError, ValueError):
            entries = []

        if not entries:
            self._json_file.rename(self._json_file.with_suffix(".json.bak"))
            return

        # Import entries into SQLite
        for entry in entries:
            chunk_id = entry["id"]
            document = entry["document"]
            metadata = json.dumps(entry.get("metadata", {}))
            embedding = np.array(entry["embedding"], dtype=np.float32).tobytes()
            thash = _text_hash(document)

            self._conn.execute(
                "INSERT OR REPLACE INTO profile_chunks (id, document, metadata, embedding, text_hash) "
                "VALUES (?, ?, ?, ?, ?)",
                (chunk_id, document, metadata, embedding, thash),
            )
            # Cache the embedding for future skip-unchanged optimization
            self._conn.execute(
                "INSERT OR REPLACE INTO embedding_cache (text_hash, embedding) VALUES (?, ?)",
                (thash, embedding),
            )

        self._conn.commit()
        self._json_file.rename(self._json_file.with_suffix(".json.bak"))

    def count(self) -> int:
        row = self._conn.execute("SELECT COUNT(*) FROM profile_chunks").fetchone()
        return row[0]

    def upsert(
        self,
        ids: list[str],
        documents: list[str],
        metadatas: list[dict] | None = None,
    ):
        """Insert or update documents by ID. Uses embedding cache to skip unchanged text."""
        # Check embedding cache — only compute embeddings for new/changed text
        to_embed_indices: list[int] = []
        cached_embeddings: dict[int, np.ndarray] = {}

        for idx, doc in enumerate(documents):
            thash = _text_hash(doc)
            row = self._conn.execute(
                "SELECT embedding FROM embedding_cache WHERE text_hash = ?",
                (thash,),
            ).fetchone()
            if row:
                cached_embeddings[idx] = np.frombuffer(row[0], dtype=np.float32).copy()
            else:
                to_embed_indices.append(idx)

        # Compute only the uncached embeddings
        if to_embed_indices:
            texts_to_embed = [documents[i] for i in to_embed_indices]
            new_embeddings = self._embed_fn(texts_to_embed)
            for i, emb_idx in enumerate(to_embed_indices):
                cached_embeddings[emb_idx] = np.array(new_embeddings[i], dtype=np.float32)

        # Write all entries to DB
        for idx, (doc_id, doc) in enumerate(zip(ids, documents)):
            meta = metadatas[idx] if metadatas else {}
            emb_vec = cached_embeddings[idx]
            emb_blob = emb_vec.tobytes()
            thash = _text_hash(doc)

            self._conn.execute(
                "INSERT OR REPLACE INTO profile_chunks (id, document, metadata, embedding, text_hash) "
                "VALUES (?, ?, ?, ?, ?)",
                (doc_id, doc, json.dumps(meta), emb_blob, thash),
            )
            self._conn.execute(
                "INSERT OR REPLACE INTO embedding_cache (text_hash, embedding) VALUES (?, ?)",
                (thash, emb_blob),
            )

        self._conn.commit()

    def get(self, where: dict | None = None) -> dict:
        """Get entries matching metadata filter. Returns {"ids": [...]}."""
        rows = self._conn.execute(
            "SELECT id, metadata FROM profile_chunks"
        ).fetchall()

        if where is None:
            return {"ids": [row[0] for row in rows]}

        matched_ids = []
        for chunk_id, meta_json in rows:
            meta = json.loads(meta_json)
            if all(meta.get(k) == v for k, v in where.items()):
                matched_ids.append(chunk_id)
        return {"ids": matched_ids}

    def delete(self, ids: list[str]):
        """Delete entries by ID."""
        for chunk_id in ids:
            self._conn.execute(
                "DELETE FROM profile_chunks WHERE id = ?", (chunk_id,)
            )
        self._conn.commit()

    def query(
        self, query_texts: list[str], n_results: int = 5
    ) -> dict:
        """Hybrid search: 0.7 * cosine similarity + 0.3 * BM25 keyword matching.

        Returns {"documents": [[...]], "metadatas": [[...]], "distances": [[...]]}.
        """
        if not query_texts:
            return {"documents": [[]], "metadatas": [[]], "distances": [[]]}

        rows = self._conn.execute(
            "SELECT id, document, metadata, embedding FROM profile_chunks"
        ).fetchall()

        if not rows:
            return {"documents": [[]], "metadatas": [[]], "distances": [[]]}

        query_text = query_texts[0]
        query_vec = np.array(
            self._embed_fn([query_text])[0], dtype=np.float32
        )
        qnorm = np.linalg.norm(query_vec)
        if qnorm > 0:
            query_vec /= qnorm

        # 1. Vector search — cosine similarity against all stored embeddings
        vec_scores: dict[str, float] = {}
        chunk_data: dict[str, tuple[str, dict]] = {}
        for chunk_id, doc, meta_json, emb_blob in rows:
            emb = np.frombuffer(emb_blob, dtype=np.float32)
            enorm = np.linalg.norm(emb)
            if enorm > 0:
                emb = emb / enorm
            sim = float(np.dot(query_vec, emb))
            vec_scores[chunk_id] = sim
            chunk_data[chunk_id] = (doc, json.loads(meta_json))

        # 2. FTS5/BM25 search — keyword ranking
        bm25_scores: dict[str, float] = {}
        fts_query = _sanitize_fts_query(query_text)
        if fts_query:
            try:
                fts_rows = self._conn.execute(
                    "SELECT rowid, rank FROM profile_chunks_fts "
                    "WHERE document MATCH ? ORDER BY rank LIMIT 50",
                    (fts_query,),
                ).fetchall()
                # Map rowid back to chunk id
                id_rank_pairs = []
                for rowid, rank in fts_rows:
                    row = self._conn.execute(
                        "SELECT id FROM profile_chunks WHERE rowid = ?",
                        (rowid,),
                    ).fetchone()
                    if row:
                        id_rank_pairs.append((row[0], rank))
                bm25_scores = _normalize_bm25_scores(id_rank_pairs)
            except Exception:
                pass  # FTS query failed — vector-only fallback

        # 3. Blend — union of both result sets
        all_ids = set(vec_scores.keys()) | set(bm25_scores.keys())
        final_scores: dict[str, float] = {}
        for chunk_id in all_ids:
            sem = vec_scores.get(chunk_id, 0.0)
            kw = bm25_scores.get(chunk_id, 0.0)
            final_scores[chunk_id] = VECTOR_WEIGHT * sem + BM25_WEIGHT * kw

        # 4. Top-K selection
        n = min(n_results, len(final_scores))
        top_k = sorted(final_scores.items(), key=lambda x: x[1], reverse=True)[:n]

        # 5. Format as ChromaDB-compatible response
        docs, metas, dists = [], [], []
        for chunk_id, score in top_k:
            doc, meta = chunk_data.get(chunk_id, ("", {}))
            docs.append(doc)
            metas.append(meta)
            dists.append(1.0 - score)  # distance = 1 - similarity

        return {"documents": [docs], "metadatas": [metas], "distances": [dists]}
