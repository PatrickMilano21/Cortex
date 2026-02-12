# Phase 1B: Memory Layer — SQLite + FTS5 + Hybrid Search

## Summary (Plain English)

Right now ImportantDigest saves its results as markdown files and stores profile data in a JSON file. That works for v0, but it means:

- **No memory** — the system forgets everything between runs. Same URL? Processes it again.
- **No keyword search** — the only search is vector similarity (bag-of-words hashing), which misses exact matches like ticker symbols or project names.
- **No persistence** — if you want to ask "what did I process last week?" there's no way to look it up.

**What we're building:** A single SQLite database that gives the system a proper memory. It stores everything the pipeline produces (summaries, scores, tags) and replaces the JSON vector store with a SQLite-backed hybrid search that combines two signals:

1. **Vector similarity** (semantic) — "this chunk is *about* a similar topic"
2. **FTS5/BM25 keyword matching** — "this chunk literally contains the word AMZN"

These two signals get blended: `finalScore = 0.7 * vector + 0.3 * keyword`. This is the same formula used by OpenClaw (a production AI memory system) and matches the design in your news-digest-engine docs. The keyword signal anchors the search so it doesn't drift on vibes alone, while the vector signal catches conceptual matches even when wording differs.

**What this means in practice:**
- Process a URL once, never again (dedup via URL hash)
- Search your processed content later ("show me everything about AI capex")
- Profile context retrieval is smarter — "AMZN capex" actually finds chunks mentioning AMZN, not just chunks vaguely about finance
- No new dependencies — SQLite and FTS5 ship with Python

**What stays the same:**
- The VectorStore class keeps the exact same interface (`upsert`, `query`, `get`, `delete`, `count`), so `profile_manager.py` and `relevance_scorer.py` don't need to change
- The `embed_text()` function stays as feature hashing for now — hybrid search with BM25 is already a big upgrade even without better embeddings
- Two-call security separation is untouched

---

## Reference Systems

This design is informed by three sources (all read-only, nothing modified):

| Source | What we took from it |
|--------|---------------------|
| `news-digest-engine/MEMORY_DESIGN.md` | 3-layer storage, hybrid search, compute-once principle |
| `clawd.memory.md` | SQLite + FTS5 + vector, 0.7/0.3 hybrid weighting |
| OpenClaw (`github.com/openclaw/openclaw`) | Production memory schema, embedding cache, FTS query sanitization, BM25 normalization formula |

---

## Design Principles

| Principle | What it means | Why it matters |
|-----------|--------------|----------------|
| Search Over Injection | Only retrieve what's relevant, don't dump everything into the prompt | Saves tokens, reduces noise |
| Filter Before Fetching | Cheap keyword match first, then expensive search | Cooking article? Skip it in 0ms instead of running vector search |
| Hybrid Over Pure | Blend vector + keyword signals | "AMZN" finds AMZN. "AI infrastructure spending" also finds AMZN capex chunks. |
| Top-K Discipline | Always cap results (default 5) | Never send 100 chunks to Haiku — send the 5 best |
| Compute Once, Query Fast | Embed + index at ingest time, not at search time | Search is just math on pre-computed data |
| Embedding Cache | Hash each chunk's text; reuse embedding if unchanged | Re-indexing a file that changed 1 paragraph doesn't re-embed the other 20 |

---

## Security Principles

1. **Two-call separation** — Raw content never shares a context window with profile data (already built, unchanged)
2. **No credentials in database** — API keys stay in `.env`, database stores only content + metadata
3. **FTS injection prevention** — Search queries are tokenized and quote-wrapped before hitting FTS5, so malicious input can't manipulate the query
4. **Embeddings are local-only** — Feature hashing runs in-process with numpy, no data leaves the machine
5. **Atomic transactions** — Database writes are wrapped in transactions, so a crash mid-write doesn't leave partial/corrupt data
6. **File hash change detection** — Only re-process files whose SHA-256 hash actually changed

---

## What Changes

### New Files
| File | Purpose |
|------|---------|
| `data/__init__.py` | Package init |
| `data/database.py` | SQLite database with 3 tables + 2 FTS5 indexes + triggers |
| `data/file_watcher.py` | Scan directories, detect new/modified files by hash |
| `tests/test_database.py` | Tests for schema, CRUD, FTS5, hybrid search, dedup, embedding cache |
| `tests/test_file_watcher.py` | Tests for file change detection |

### Modified Files
| File | What changes |
|------|-------------|
| `profile/vector_store.py` | Rewrite internals from JSON to SQLite (same public interface) |
| `main.py` | Add dedup check before processing, save results to database after |
| `config.py` | Add `DB_PATH` constant |

### Files That DON'T Change
| File | Why |
|------|-----|
| `profile/profile_manager.py` | Calls `self.collection.query()` — interface unchanged |
| `profile/relevance_scorer.py` | Calls `profile_manager.search()` — interface unchanged |
| `requirements.txt` | `sqlite3` ships with Python, no new deps |

---

## Step 1: Database Schema (`data/database.py`)

Three tables, two FTS5 indexes, and one embedding cache. Here's what each one does:

### `documents` — Pipeline Output Storage

Every URL the pipeline processes gets a row here. This is how the system remembers what it's already seen.

```sql
CREATE TABLE IF NOT EXISTS documents (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    url              TEXT,
    url_hash         TEXT UNIQUE,       -- first 16 chars of SHA-256(url) — dedup key
    source_path      TEXT,              -- which input file contained this URL
    title            TEXT,
    content_type     TEXT,              -- text / tweet / link / video
    extracted_text   TEXT,              -- the raw extracted content
    summary          TEXT,              -- Claude's summary
    tags             TEXT,              -- JSON array: ["#AI", "#Agents"]
    relevance_score  INTEGER DEFAULT 0,
    relevance_priority TEXT DEFAULT '', -- skip / skim / read / must-read
    relevance_reason TEXT DEFAULT '',
    relevance_domains TEXT DEFAULT '',  -- JSON array: ["engineering", "trading"]
    file_hash        TEXT,              -- hash of source file (for change detection)
    created_at       TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at       TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

**Why `url_hash UNIQUE`?** — If you paste the same article link into TwitterLinks.docx twice, the second run skips it instead of burning another $0.02 on Claude. The hash is 16 hex chars (64 bits of entropy) — collision-proof for our scale.

### `documents_fts` — Full-Text Search on Processed Content

This is a virtual table that FTS5 manages automatically. It lets you search your processed summaries by keyword.

```sql
CREATE VIRTUAL TABLE IF NOT EXISTS documents_fts USING fts5(
    title, summary, tags,
    content='documents',
    content_rowid='id'
);
```

**What `content='documents'` means:** FTS5 syncs its index with the `documents` table automatically. We add triggers (insert/update/delete) so the FTS index stays in sync without any manual work.

```sql
-- Auto-sync triggers (insert, delete, update)
CREATE TRIGGER documents_ai AFTER INSERT ON documents BEGIN
    INSERT INTO documents_fts(rowid, title, summary, tags)
    VALUES (new.id, new.title, new.summary, new.tags);
END;

CREATE TRIGGER documents_ad AFTER DELETE ON documents BEGIN
    INSERT INTO documents_fts(documents_fts, rowid, title, summary, tags)
    VALUES ('delete', old.id, old.title, old.summary, old.tags);
END;

CREATE TRIGGER documents_au AFTER UPDATE ON documents BEGIN
    INSERT INTO documents_fts(documents_fts, rowid, title, summary, tags)
    VALUES ('delete', old.id, old.title, old.summary, old.tags);
    INSERT INTO documents_fts(rowid, title, summary, tags)
    VALUES (new.id, new.title, new.summary, new.tags);
END;
```

### `profile_chunks` — Profile Document Storage (replaces vectors.json)

This is where chunked profile documents live. Each row is one chunk of text plus its embedding vector and metadata.

```sql
CREATE TABLE IF NOT EXISTS profile_chunks (
    id          TEXT PRIMARY KEY,     -- format: filename_hash_chunkindex
    document    TEXT NOT NULL,        -- the actual text of this chunk
    metadata    TEXT NOT NULL,        -- JSON: {"source": "arch.txt", "domain": "engineering", ...}
    embedding   BLOB NOT NULL,        -- numpy float32 array stored as raw bytes
    text_hash   TEXT NOT NULL,        -- SHA-256[:16] of document text (for embedding cache)
    created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

**Why `embedding` is `BLOB` not `TEXT`?** — A 384-dim float32 array is 1,536 bytes as binary, but ~3,000+ chars as JSON text. Binary is 2x smaller and loads directly into numpy without parsing.

### `profile_chunks_fts` — Keyword Search on Profile Chunks

This is the BM25 half of hybrid search. When you search for "AMZN capex", FTS5 finds chunks that literally contain those words.

```sql
CREATE VIRTUAL TABLE IF NOT EXISTS profile_chunks_fts USING fts5(
    document,
    content='profile_chunks',
    content_rowid='rowid'
);

-- Same trigger pattern as documents_fts
CREATE TRIGGER chunks_ai AFTER INSERT ON profile_chunks BEGIN
    INSERT INTO profile_chunks_fts(rowid, document) VALUES (new.rowid, new.document);
END;
CREATE TRIGGER chunks_ad AFTER DELETE ON profile_chunks BEGIN
    INSERT INTO profile_chunks_fts(profile_chunks_fts, rowid, document)
    VALUES ('delete', old.rowid, old.document);
END;
CREATE TRIGGER chunks_au AFTER UPDATE ON profile_chunks BEGIN
    INSERT INTO profile_chunks_fts(profile_chunks_fts, rowid, document)
    VALUES ('delete', old.rowid, old.document);
    INSERT INTO profile_chunks_fts(rowid, document) VALUES (new.rowid, new.document);
END;
```

### `embedding_cache` — Don't Re-Embed Unchanged Text

Borrowed from OpenClaw. If you re-index a file that has 20 chunks but only 1 changed, this cache means you only compute 1 new embedding instead of 20.

```sql
CREATE TABLE IF NOT EXISTS embedding_cache (
    text_hash   TEXT PRIMARY KEY,    -- SHA-256[:16] of the chunk text
    embedding   BLOB NOT NULL,       -- the computed embedding
    updated_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

### Database Class API

```python
class Database:
    def __init__(self, db_path: Path):
        """Open (or create) the SQLite database and run schema migrations."""

    # --- Documents (what the pipeline produces) ---
    def insert_document(self, url, url_hash, title, content_type,
                        extracted_text, summary, tags, relevance_score,
                        relevance_priority, relevance_reason,
                        relevance_domains, source_path, file_hash) -> int
    def get_by_url_hash(self, url_hash) -> dict | None
    def update_document(self, doc_id, **fields)
    def search_documents(self, query, limit=20) -> list[dict]   # FTS5 keyword search
    def list_documents(self, limit=50, min_score=0) -> list[dict]

    # --- Profile Chunks (vector store backend) ---
    def upsert_chunk(self, chunk_id, document, metadata, embedding, text_hash)
    def delete_chunks(self, chunk_ids: list[str])
    def get_chunks(self, where: dict) -> list[dict]
    def count_chunks(self) -> int

    # --- Embedding Cache ---
    def get_cached_embedding(self, text_hash) -> bytes | None
    def cache_embedding(self, text_hash, embedding: bytes)
```

---

## Step 2: Rewrite `profile/vector_store.py` — SQLite Backend

The VectorStore class keeps the **exact same public interface** but swaps its guts from JSON file to SQLite.

### What callers see (unchanged):

```python
store = VectorStore(path="profile/chroma_db")  # path resolves to .db file
store.upsert(ids=["doc_0"], documents=["some text"], metadatas=[{...}])
store.query(query_texts=["AI agents"], n_results=5)
# Returns: {"documents": [[...]], "metadatas": [[...]], "distances": [[...]]}
store.get(where={"source": "arch.txt"})
# Returns: {"ids": [...]}
store.delete(ids=["doc_0"])
store.count()  # int
```

### What changes inside:

| Before (JSON) | After (SQLite) |
|---------------|----------------|
| `vectors.json` file, full rewrite on every upsert | SQLite `profile_chunks` table, row-level updates |
| No keyword search | FTS5 `profile_chunks_fts` for BM25 |
| Vector-only `.query()` | Hybrid search (vector + BM25 blended) |
| No embedding cache | `embedding_cache` table skips unchanged chunks |

### Migration

On first init, if a `vectors.json` exists at the old path:
1. Read all entries from JSON
2. Insert into SQLite `profile_chunks` table
3. Rename `vectors.json` to `vectors.json.bak`

This is a one-time operation. After migration, the JSON file is never used again.

---

## Step 3: Hybrid Search — The Core Improvement

This is the most important change. Currently search only uses vector similarity. After this, every search runs two signals and blends them.

### How it works (step by step):

```
User query: "AMZN AI capex spending"
         |
         v
    ┌─────────────────────────┐
    │  1. VECTOR SEARCH       │  Embed the query, compute cosine similarity
    │     against all chunks  │  against every stored chunk embedding.
    │                         │  Result: scores like {chunk_3: 0.82, chunk_7: 0.71, ...}
    └─────────┬───────────────┘
              │
    ┌─────────────────────────┐
    │  2. FTS5/BM25 SEARCH    │  Sanitize the query, run FTS5 MATCH.
    │     keyword matching    │  Result: scores like {chunk_3: 0.65, chunk_12: 0.90, ...}
    └─────────┬───────────────┘
              │
    ┌─────────────────────────┐
    │  3. BLEND               │  For each chunk that appeared in either search:
    │     0.7 * vector        │  final = 0.7 * vector_score + 0.3 * bm25_score
    │   + 0.3 * keyword       │  (missing signal defaults to 0)
    └─────────┬───────────────┘
              │
    ┌─────────────────────────┐
    │  4. TOP-K               │  Sort by final score, take top 5.
    │     Return best 5       │  Return in ChromaDB-compatible format.
    └─────────────────────────┘
```

### FTS Query Sanitization

Before a query hits FTS5, we sanitize it to prevent injection. This is from OpenClaw's `buildFtsQuery` pattern.

```python
def _sanitize_fts_query(raw: str) -> str | None:
    """Tokenize input and wrap each word in quotes for safe FTS5 matching.

    Why: FTS5 has its own query syntax (AND, OR, NOT, NEAR, etc).
    If raw user input goes straight in, someone could craft a query
    that manipulates the search. Quote-wrapping makes every token literal.

    We use OR (not AND) because:
    - AND requires ALL words present — "AMZN AI capex spending" would MISS
      a chunk that only says "AMZN capex" (it lacks "AI" and "spending").
    - OR finds chunks containing ANY of the words, then BM25 naturally ranks
      chunks with MORE matching words higher. Best of both worlds.

    Example: 'AI agents NOT spam' -> '"AI" OR "agents" OR "NOT" OR "spam"'
    """
    tokens = re.findall(r'[a-zA-Z0-9_]+', raw)
    tokens = [t for t in tokens if len(t) > 1]  # skip single chars
    if not tokens:
        return None
    return ' OR '.join(f'"{t}"' for t in tokens)
```

### BM25 Score Normalization

FTS5's `rank` column returns negative BM25 scores (more negative = better match). We need to normalize so that the BEST keyword match gets the HIGHEST score (to blend correctly with cosine similarity where higher = better).

**Why not OpenClaw's `1/(1+abs(rank))` formula?** That formula inverts the scale — great matches (rank=-10) get low scores (0.09), weak matches (rank=-0.1) get high scores (0.91). When blended as `0.7*vector + 0.3*bm25`, strong keyword matches would contribute LESS. Wrong direction.

**Our approach: normalize within the result set.**

```python
def _normalize_bm25_scores(fts_results: list[tuple]) -> dict[str, float]:
    """Normalize FTS5 BM25 ranks to 0-1 where best match = highest score.

    FTS5 rank is negative (more negative = better match).
    We normalize across the result set so the best match gets ~1.0
    and the worst gets ~0.0.

    Example:
      rank=-10.0 (best)   -> score=1.0
      rank=-5.0  (middle) -> score=0.5
      rank=-0.5  (worst)  -> score=0.0
    """
    if not fts_results:
        return {}

    ranks = [rank for _, rank in fts_results]
    min_rank = min(ranks)  # most negative = best match
    max_rank = max(ranks)  # least negative = worst match

    if min_rank == max_rank:
        # All results have same rank — give them all score 0.5
        return {chunk_id: 0.5 for chunk_id, _ in fts_results}

    scores = {}
    for chunk_id, rank in fts_results:
        # Linear scale: best rank → 1.0, worst rank → 0.0
        scores[chunk_id] = (max_rank - rank) / (max_rank - min_rank)

    return scores
```

This way the best keyword match contributes the most to the final blend, which is what we want.

### The Hybrid Query in VectorStore

```python
def query(self, query_texts, n_results=5):
    query_text = query_texts[0]
    query_vec = np.array(embed_text(query_text), dtype=np.float32)

    # 1. Vector search — cosine similarity against all stored embeddings
    rows = self.conn.execute(
        "SELECT id, document, metadata, embedding FROM profile_chunks"
    ).fetchall()
    vec_scores = {}
    chunk_data = {}
    for chunk_id, doc, meta, emb_blob in rows:
        emb = np.frombuffer(emb_blob, dtype=np.float32)
        sim = float(np.dot(query_vec, emb))  # both normalized, so dot = cosine
        vec_scores[chunk_id] = sim
        chunk_data[chunk_id] = (doc, json.loads(meta))

    # 2. FTS5 BM25 search — keyword ranking
    fts_query = _sanitize_fts_query(query_text)
    bm25_scores = {}
    if fts_query:
        try:
            fts_rows = self.conn.execute(
                "SELECT rowid, rank FROM profile_chunks_fts "
                "WHERE document MATCH ? ORDER BY rank LIMIT 50",
                (fts_query,)
            ).fetchall()
            # Map rowid back to chunk id, collect (id, rank) pairs
            id_rank_pairs = []
            for rowid, rank in fts_rows:
                row = self.conn.execute(
                    "SELECT id FROM profile_chunks WHERE rowid = ?", (rowid,)
                ).fetchone()
                if row:
                    id_rank_pairs.append((row[0], rank))
            # Normalize: best match → highest score
            bm25_scores = _normalize_bm25_scores(id_rank_pairs)
        except Exception:
            pass  # FTS query failed (e.g., no matches) — vector-only fallback

    # 3. Blend — union of both result sets
    all_ids = set(vec_scores.keys()) | set(bm25_scores.keys())
    final_scores = {}
    for chunk_id in all_ids:
        sem = vec_scores.get(chunk_id, 0.0)
        kw = bm25_scores.get(chunk_id, 0.0)
        final_scores[chunk_id] = 0.7 * sem + 0.3 * kw

    # 4. Top-K selection
    top_k = sorted(final_scores.items(), key=lambda x: x[1], reverse=True)[:n_results]

    # 5. Format as ChromaDB-compatible response
    docs, metas, dists = [], [], []
    for chunk_id, score in top_k:
        doc, meta = chunk_data.get(chunk_id, ("", {}))
        docs.append(doc)
        metas.append(meta)
        dists.append(1.0 - score)  # distance = 1 - similarity

    return {"documents": [docs], "metadatas": [metas], "distances": [dists]}
```

**Why this works even with basic feature hashing:** The vector search is mediocre at semantics (it's bag-of-words), but BM25 is excellent at exact keyword matching. When you search "AMZN capex", BM25 finds every chunk with those exact words. The vector signal adds a boost for chunks that are topically similar even without exact matches. Together they're much better than either alone.

---

## Step 4: File Watcher (`data/file_watcher.py`)

Simple utility: "which files are new or changed since last run?"

```python
class FileWatcher:
    def __init__(self, db: Database):
        self.db = db

    def compute_hash(self, filepath: Path) -> str:
        """SHA-256[:16] of file contents."""

    def scan_directory(self, directory: Path, extensions=(".txt",)) -> list[dict]:
        """Compare current files against stored hashes.
        Returns: [{"path": Path, "hash": str, "status": "new"|"modified"|"unchanged"}]
        """

    def get_new_or_modified(self, directory: Path) -> list[Path]:
        """Convenience: return only files that need (re)processing."""
```

The database stores the last-seen hash for each file path. On each scan:
- File exists in DB with same hash → `unchanged` (skip)
- File exists in DB with different hash → `modified` (re-process)
- File not in DB → `new` (process for first time)

---

## Step 5: Wire into `main.py` — Dedup + Storage

### Before processing (dedup check):

```python
# Hash the URL to check if we've seen it before
url = item.get("url", "")
if url:
    url_hash = hashlib.sha256(url.encode()).hexdigest()[:16]
    existing = db.get_by_url_hash(url_hash)
    if existing:
        print(f"  >> Already processed, skipping")
        continue
```

### After processing (save results):

```python
db.insert_document(
    url=url,
    url_hash=url_hash,
    title=summary["title"],
    content_type=str(item["type"]),
    extracted_text=item.get("extracted_text", ""),
    summary=summary["summary"],
    tags=json.dumps(summary["tags"]),
    relevance_score=relevance.get("score", 0) if relevance else 0,
    relevance_priority=relevance.get("priority", "") if relevance else "",
    relevance_reason=relevance.get("reason", "") if relevance else "",
    relevance_domains=json.dumps(relevance.get("domains", [])) if relevance else "[]",
    source_path=str(INPUT_DOCX),
)
```

### Text-only items (no URL):

For items that are plain text (no URL), we hash the text content itself to create the dedup key:

```python
if not url:
    url_hash = hashlib.sha256(item["raw"][:500].encode()).hexdigest()[:16]
```

---

## Step 6: Config Update (`config.py`)

```python
# --- Database ---
DB_PATH = PROJECT_DIR / "data" / "importantdigest.db"
```

The `data/` directory gets created automatically by `Database.__init__()` if it doesn't exist.

---

## Cross-Machine Storage Strategy

**The problem:** You work on multiple machines. How does the database stay in sync?

**The answer: It doesn't — and it shouldn't.** SQLite on OneDrive/Dropbox WILL corrupt. Cloud sync services upload partial writes and can't handle SQLite's file-level locking (WAL files, journal files). This is a well-documented failure mode that has bitten many people.

**Our approach: The database is local. The source files are what sync.**

```
What syncs via OneDrive (source of truth):     What stays LOCAL per machine (derived state):
├── profile/profile.json                       ├── data/importantdigest.db
├── profile/documents/*.txt                    └── profile/chroma_db/store.db
├── output/*.md (processed results)
├── TwitterLinks.docx (input)
└── config.py, main.py, etc.
```

The database is a **cache/index** that can be rebuilt from source files:
- `profile_chunks` table → rebuilt by re-indexing `profile/documents/*.txt`
- `documents` table → rebuilt by re-processing URLs (or reconstructed from output markdown files)
- `embedding_cache` → rebuilt automatically as chunks are re-indexed

**What this means for multi-machine use:**
- Each machine has its own database. It starts empty and builds up.
- Profile documents sync via OneDrive → each machine can re-index them locally.
- Output markdown files sync via OneDrive → you see results on every machine.
- If you process the same URL on two machines, you get the same output (idempotent). It costs ~$0.02. That's fine.

**Why this is the right call:**
- No corruption risk. Ever.
- No distributed database to manage.
- No sync conflicts to resolve.
- The DB is just a performance optimization and queryable index — not the source of truth.
- Rebuilding takes seconds (profile docs) to minutes (re-processing URLs with Claude).

**Future upgrade path:** If cross-machine dedup becomes important, we can add a simple `processed_urls.txt` file (one hash per line, append-only) that syncs safely via OneDrive. Each machine checks this file before calling Claude. Append-only text files are cloud-sync-safe.

---

## Edge Cases & How We Handle Them

### Database

| Edge Case | How we handle it |
|-----------|-----------------|
| Database file doesn't exist | `Database.__init__()` creates it and runs full schema |
| Database exists but schema is old | `CREATE TABLE IF NOT EXISTS` + `CREATE TRIGGER IF NOT EXISTS` = idempotent |
| Crash mid-write | All inserts/updates wrapped in `with conn:` (implicit transaction) — either all rows commit or none do |
| Duplicate URL inserted | `url_hash UNIQUE` constraint raises `IntegrityError` — caught and logged, not a crash |
| FTS5 not available | Extremely unlikely (built into Python's sqlite3 since Python 3.7). If somehow missing, hybrid search degrades to vector-only |
| NULL or empty fields | Defaults in schema handle it (`DEFAULT 0`, `DEFAULT ''`). FTS5 ignores NULL gracefully |

### Hybrid Search

| Edge Case | How we handle it |
|-----------|-----------------|
| Empty collection (no chunks indexed) | `VectorStore.query()` returns empty results immediately, same as before |
| Query with no valid tokens | `_sanitize_fts_query()` returns `None`, BM25 step is skipped, vector-only search runs |
| FTS5 MATCH error | Wrapped in try/except, falls back to vector-only |
| All vector scores are 0 | BM25 scores still rank results — keyword matches surface even without semantic signal |
| All BM25 scores are 0 | Vector scores still rank results — same behavior as current system |
| Very long query text | `embed_text()` handles any length (bag of words). FTS5 tokenization handles any length. No truncation needed. |
| Special characters in query | `_sanitize_fts_query()` strips everything except `[a-zA-Z0-9_]` — safe by design |

### Embedding Cache

| Edge Case | How we handle it |
|-----------|-----------------|
| Cache miss (new text) | Compute embedding, store in cache, continue |
| Cache hit (unchanged text) | Load embedding from cache, skip computation |
| Cache grows very large | Not a concern at current scale (hundreds of chunks, not millions). Future: add LRU eviction |

### File Watcher

| Edge Case | How we handle it |
|-----------|-----------------|
| Watched directory doesn't exist | Return empty list, log warning, don't crash |
| File deleted between scan and read | Catch `FileNotFoundError`, skip that file |
| File encoding issues | Read with `encoding="utf-8", errors="replace"` to avoid crashes on malformed files |
| Very large files | Chunking already handles this (500-word chunks) |

### Migration (JSON to SQLite)

| Edge Case | How we handle it |
|-----------|-----------------|
| No `vectors.json` exists | Skip migration, start fresh with empty SQLite |
| `vectors.json` exists but is empty | Skip migration (nothing to import) |
| `vectors.json` is corrupt | Log error, skip migration, start fresh |
| Migration already happened (`.bak` exists) | Skip migration, use existing SQLite |

---

## Complexity Check — What We're NOT Overcomplicating

| Thing we COULD do | Why we're NOT doing it |
|---|---|
| sqlite-vec extension for GPU-accelerated vector search | Requires native extension that may not work on this machine (same issue as ChromaDB). In-process numpy is fast enough for hundreds of chunks. |
| Sentence-transformer embeddings | Native deps (onnxruntime) crash on this Windows machine. Feature hashing + BM25 hybrid is good enough for now. |
| Atomic reindex with temp DB swap | OpenClaw does this for crash safety during reindex. We have <100 chunks — a failed reindex just means re-running the indexer. Not worth the complexity. |
| Compaction of old data | Relevant when you have thousands of records. We're at dozens. Add later. |
| Stratification / source diversity caps | Relevant for news-digest-engine (100+ RSS feeds). ImportantDigest has one input file. Not needed. |
| Separate embedding provider config | OpenClaw supports 4 providers with fallback chains. We have one: local numpy. |
| FTS5 content-sync via external content tables | OpenClaw stores FTS metadata as `UNINDEXED` columns. Overkill for our schema — we just index the `document` column. |

**The whole thing is ~4 files of actual code** (`database.py`, rewritten `vector_store.py`, `file_watcher.py`, updates to `main.py`). No new dependencies. No new services. No config files to manage. SQLite is a single file on disk.

---

## Tests

### `tests/test_database.py`
- Schema creation succeeds (all tables + FTS5 + triggers)
- Insert document and retrieve by url_hash
- Duplicate url_hash raises/handles IntegrityError
- FTS5 search finds documents by keyword
- Profile chunk CRUD (upsert, get by metadata, delete)
- Embedding cache hit/miss
- Hybrid search returns blended results (vector + BM25)
- BM25 rank normalization produces values in 0-1 range

### `tests/test_file_watcher.py`
- New file detected correctly
- Modified file detected (content changed, hash changed)
- Unchanged file skipped
- Missing directory handled gracefully
- Deleted file between scan and read doesn't crash

### Existing tests (99 tests, all must still pass)
- `test_profile_manager.py` — VectorStore now uses SQLite in temp dir instead of JSON. Same interface, same assertions.
- `test_relevance_scorer.py` — Calls `profile_manager.search()` which calls `VectorStore.query()`. Interface unchanged, tests pass.

---

## Implementation Order

| Step | Files | What it does | Risk |
|------|-------|-------------|------|
| 1 | `data/__init__.py` + `data/database.py` | Build the database schema and CRUD methods. No deps on existing code. | Low — new code, nothing breaks |
| 2 | `tests/test_database.py` | Prove the schema, FTS5, triggers, hybrid search, and cache all work | Low — testing in isolation |
| 3 | `profile/vector_store.py` | Rewrite internals from JSON to SQLite. Keep same interface. Add hybrid search + embedding cache. | **Medium** — this is the riskiest step. All 99 existing tests must still pass. |
| 4 | Run all tests | Verify nothing broke | — |
| 5 | `data/file_watcher.py` + `tests/test_file_watcher.py` | File change detection | Low — new code |
| 6 | `config.py` | Add `DB_PATH` | Trivial |
| 7 | `main.py` | Add dedup check + save to database | Low — additive changes |

---

## What This Does NOT Include (Future Work)

- **Better embeddings** — Swap feature hashing for sentence-transformers when onnxruntime works on this machine
- **Compaction** — Summarize old records to save storage. Not needed at current scale.
- **Pre-compaction memory flush** — OpenClaw's pattern of persisting state before context pruning. Relevant when we add long-running sessions.
- **Stratification / diversity** — news-digest-engine's pattern of capping results per source. Not needed with one input file.
- **Atomic reindex** — OpenClaw's temp-DB-swap pattern. Overkill for our data size.
- **API layer** — Phase 2 (FastAPI endpoints)
- **Web UI** — Phase 3

---

## Review Findings (Issues Found & Fixed)

This plan was stress-tested against the actual codebase, SQLite feasibility tests, and reference implementations. Here's what we caught:

### Fixed Before Implementation

| Issue | Severity | What was wrong | Fix |
|-------|----------|---------------|-----|
| BM25 score inversion | **High** | OpenClaw's `1/(1+abs(rank))` maps best matches to lowest scores. When blended as `0.7*vec + 0.3*bm25`, strong keyword matches would contribute LESS. | Normalize within result set: best rank → 1.0, worst → 0.0 |
| FTS query too restrictive | **Medium** | `AND` requires ALL tokens present. "AMZN AI capex spending" misses chunks containing only "AMZN capex". | Changed to `OR`. BM25 naturally ranks more-matching chunks higher. |
| Cross-machine storage gap | **High** | Plan didn't address how DB works across machines. SQLite on OneDrive = corruption. | Added strategy: DB is local/derived, source files sync. See section above. |
| `json_extract()` index | **Low** | `CREATE INDEX ON json_extract(metadata, '$.source')` — unnecessary for <100 rows and adds fragile dependency. | Removed. Full scan is instant at this scale. |

### Validated (No Issues Found)

| Concern | Test result |
|---------|------------|
| FTS5 available on Windows Python 3.12 | Yes — SQLite 3.45.3, FTS5 works |
| TEXT PRIMARY KEY + implicit rowid + FTS5 content= triggers | Works correctly — triggers fire with `new.rowid`/`old.rowid` |
| BLOB embedding round-trip (numpy → SQLite → numpy) | Exact match confirmed via `np.allclose()` |
| Embedding cache with hash-based lookup | Hit/miss both work |
| FTS5 trigger sync (insert, update, delete) | All three trigger types work — FTS index stays in sync |

### Accepted Tradeoffs

| Tradeoff | Why it's OK |
|----------|------------|
| Feature hashing + BM25 are both keyword-level (no true semantics) | BM25 has better ranking (TF-IDF weighting vs hash collisions). Hybrid is still better than either alone. True semantics come later with sentence-transformers. |
| Vector search is O(n) — loads all embeddings per query | <100 chunks × 384 dims = tiny. numpy dot product takes <1ms. Not worth optimizing until 10K+ chunks. |
| `extracted_text` bloat (30KB/article in documents table) | DB file grows but disk is cheap. Makes the system self-contained — can rebuild outputs from DB alone. Compress later if needed. |
| Embedding cache is premature (feature hashing takes <1ms) | True today. Critical when we upgrade to sentence-transformers (50-200ms/chunk). Including it now costs nothing and avoids a future refactor. |
| Text dedup uses first 500 chars | Could false-match texts that start identically. Very unlikely in practice. Use full text hash if this becomes an issue. |
| Dedup is per-machine (no cross-machine sync) | Each re-process costs ~$0.02. Idempotent output. Add `processed_urls.txt` sync file later if needed. |
