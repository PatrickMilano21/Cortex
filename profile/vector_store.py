"""
Lightweight vector store using numpy + JSON persistence.

Default embedding: OpenAI text-embedding-3-small (1536-dim).
Fallback: bag-of-words feature hashing (for tests / offline).

The embed function is configurable via the `embed_fn` parameter on VectorStore.
"""
import json
import re
import time
from collections import Counter
from pathlib import Path
from typing import Callable

import numpy as np


EMBED_DIM_OPENAI = 1536
EMBED_DIM_HASH = 384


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


# ---------------------------------------------------------------------------
# VectorStore
# ---------------------------------------------------------------------------

class VectorStore:
    """Simple persistent vector store with cosine similarity search.

    Data stored as JSON on disk. Loaded into memory for search.
    """

    def __init__(
        self,
        path: str | Path,
        embed_fn: Callable[[list[str]], list[list[float]]] | None = None,
    ):
        self.path = Path(path)
        self.path.mkdir(parents=True, exist_ok=True)
        self._data_file = self.path / "vectors.json"
        self._entries: list[dict] = []
        self._embed_fn = embed_fn or _openai_embed
        self._load()

    def _load(self):
        """Load vectors from disk."""
        if self._data_file.exists():
            try:
                raw = self._data_file.read_text(encoding="utf-8")
                self._entries = json.loads(raw) if raw.strip() else []
            except (json.JSONDecodeError, ValueError):
                self._entries = []
        else:
            self._entries = []

    def _save(self):
        """Persist vectors to disk."""
        self._data_file.write_text(
            json.dumps(self._entries), encoding="utf-8"
        )

    def count(self) -> int:
        return len(self._entries)

    def upsert(
        self,
        ids: list[str],
        documents: list[str],
        metadatas: list[dict] | None = None,
    ):
        """Insert or update documents by ID."""
        existing_ids = {e["id"]: i for i, e in enumerate(self._entries)}

        embeddings = self._embed_fn(documents)

        for idx, (doc_id, doc) in enumerate(zip(ids, documents)):
            meta = metadatas[idx] if metadatas else {}
            entry = {
                "id": doc_id,
                "document": doc,
                "metadata": meta,
                "embedding": embeddings[idx],
            }
            if doc_id in existing_ids:
                self._entries[existing_ids[doc_id]] = entry
            else:
                self._entries.append(entry)

        self._save()

    def get(self, where: dict | None = None) -> dict:
        """Get entries matching metadata filter. Returns {"ids": [...]}."""
        if where is None:
            return {"ids": [e["id"] for e in self._entries]}

        matched_ids = []
        for entry in self._entries:
            match = all(entry["metadata"].get(k) == v for k, v in where.items())
            if match:
                matched_ids.append(entry["id"])
        return {"ids": matched_ids}

    def delete(self, ids: list[str]):
        """Delete entries by ID."""
        id_set = set(ids)
        self._entries = [e for e in self._entries if e["id"] not in id_set]
        self._save()

    def query(
        self, query_texts: list[str], n_results: int = 5
    ) -> dict:
        """Search by similarity. Returns {"documents": [[...]], "metadatas": [[...]], "distances": [[...]]}."""
        if not self._entries or not query_texts:
            return {"documents": [[]], "metadatas": [[]], "distances": [[]]}

        query_vec = np.array(
            self._embed_fn([query_texts[0]])[0], dtype=np.float32
        )
        # Normalize query vector
        qnorm = np.linalg.norm(query_vec)
        if qnorm > 0:
            query_vec /= qnorm

        entry_vecs = np.array(
            [e["embedding"] for e in self._entries], dtype=np.float32
        )
        # Normalize entry vectors row-wise
        norms = np.linalg.norm(entry_vecs, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        entry_vecs = entry_vecs / norms

        # Cosine similarity
        similarities = entry_vecs @ query_vec

        # Sort by similarity (descending), take top-n
        n = min(n_results, len(self._entries))
        top_indices = np.argsort(similarities)[::-1][:n]

        docs = [self._entries[i]["document"] for i in top_indices]
        metas = [self._entries[i]["metadata"] for i in top_indices]
        # ChromaDB returns "distance" (lower = more similar), we convert similarity
        dists = [float(1.0 - similarities[i]) for i in top_indices]

        return {"documents": [docs], "metadatas": [metas], "distances": [dists]}
