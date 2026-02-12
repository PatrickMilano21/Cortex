# Architecture

## System Overview

```
┌──────────────────────────────────────────────────────────────────────┐
│                         INPUT SOURCES                                │
│  Word docs │ Text files │ Markdown │ HTML bookmarks │ URLs (direct)  │
└─────────────────────────────────┬────────────────────────────────────┘
                                  │
                                  v
┌──────────────────────────────────────────────────────────────────────┐
│                       PIPELINE (main.py)                             │
│                                                                      │
│  1. INGEST ──> 2. CLASSIFY ──> 3. EXTRACT ──> [Gate 1: Quality]     │
│  word_reader    classifier      article_ext                          │
│  fav_reader     (text/tweet/    tweet_ext                            │
│  md_reader       link/video)    video_ext                            │
│  html_reader                                                         │
│                                          │                           │
│                                          v                           │
│                              4. SUMMARIZE (Call 1)                   │
│                              Claude Sonnet — no profile data         │
│                                          │                           │
│                                   [Gate 2: Usability]                │
│                                          │                           │
│                                          v                           │
│                              5. SCORE RELEVANCE (Call 2)             │
│                              Claude Haiku + profile context          │
│                                          │                           │
│                                          v                           │
│                              6. ANALYZE CONNECTIONS (Call 3)         │
│                              Claude Haiku — projects + trends        │
│                                          │                           │
│                                          v                           │
│                              7. SCORE NOVELTY (Call 4)               │
│                              Algorithmic pre-screen (free)           │
│                              + conditional Haiku call                │
│                                          │                           │
│                                          v                           │
│                              8. SAVE                                 │
│                              markdown + SQLite + digest_log          │
│                              + topic_suggestions upsert              │
└──────────────────────────────────────────────────────────────────────┘
                                  │
              ┌───────────────────┼───────────────────┐
              v                   v                   v
       ┌─────────────┐   ┌──────────────┐   ┌──────────────┐
       │  REST API    │   │  MCP Server  │   │  Web UI      │
       │  FastAPI     │   │  8 tools     │   │  Next.js 15  │
       │  10 endpoints│   │  stdio       │   │  dark theme  │
       └─────────────┘   └──────────────┘   └──────────────┘
```

## Profile System

The profile has two layers that work together:

### Layer 1: Structured Core (`profile/profile.json`)
- Always loaded into the scoring prompt (~500 tokens)
- User-editable JSON file
- Contains: domains, active projects, interest tags, career status
- Used for fast keyword-based domain matching before expensive searches

### Layer 2: Deep Context (numpy vector store)
- Your actual documents chunked and embedded with OpenAI text-embedding-3-small (1536-dim)
- 757 chunks indexed from engineering, trading, career, and learning documents
- Searched on demand when scoring content
- Returns the most relevant ~500 tokens of profile context
- Source docs organized by domain in `profile/documents/` and `ALL_FILES/`
- Stored in `profile/chroma_db/vectors.json` (numpy + JSON persistence)

### How Scoring Works

```
Content comes in
      │
      v
[Call 1] Summarize with Sonnet ── No profile data in this call (security)
      │
      v
[Gate 2] Summary usable? ──────── Skip remaining calls if extraction failed
      │
      v
[Call 2] Fast domain filter ────── Keyword match against profile.json
      │                             Skip if zero domain overlap (score=1)
      │
      │   Semantic search ────────── Vector store finds relevant profile chunks
      │
      │   Score with Haiku ────────  Profile JSON + retrieved chunks + summary
      │                              Returns: score (1-10), reason, priority, domains
      │
      v
[Call 3] Connections with Haiku ── Maps to active projects + trend signals
      │
      v
[Call 4] Novelty scoring ────────── Algorithmic: 0.6*tag_novelty + 0.4*semantic_distance
      │                              Haiku only if algorithmic >= 0.3
      │                              Returns: novelty score (1-10), new topics, reason
      │
      v
[Save] Output with metadata ────── Markdown + SQLite + digest_log + topic_suggestions
```

### Security: Two-Call Separation

Raw untrusted content (articles, tweets) NEVER shares a context window with
profile data. This prevents prompt injection from extracting profile info.

- Call 1 (Summarize): raw content → Claude → summary (no profile)
- Calls 2-4 (Score/Connect/Novelty): profile + sanitized summary → Claude → scores

## Data Layer

### SQLite + FTS5 (`data/database.py`)
- Metadata storage: source path, URL, title, content type, tags, timestamps
- Full-text search via FTS5 for keyword queries
- Relevance fields: score, priority, reason, domains
- Novelty fields: novelty_score, new_topics, novelty_reason
- Connection fields: project_connections, trend_signal
- Topic suggestions table: tracks emerging topics across items
- Cost tracking: input/output tokens, cost per item

### numpy Vector Store (`profile/vector_store.py`)
- OpenAI text-embedding-3-small embeddings (1536-dim)
- Cosine similarity search via numpy
- Stored as JSON (`vectors.json`, ~28 MB for 757 chunks)
- `feature_hash_embed()` fallback for tests (no API calls)
- Used for both profile search and novelty semantic distance

### Why Both?
- SQLite FTS5: "find everything mentioning transformer" (exact keyword)
- Vector store: "find everything related to ML model architecture" (semantic meaning)
- Different tools for different search needs

## API Layer (`api/app.py`)

FastAPI with 10 endpoints:

- `GET /api/search?q=...&limit=N` — FTS5 full-text search
- `GET /api/items?min_score=&domain=&priority=&since=&until=&limit=` — filtered listing
- `GET /api/items/{id}` — single item detail (includes extracted_text + novelty)
- `DELETE /api/items/{id}` — delete item
- `GET /api/stats` — DB summary (count, score distribution, cost totals)
- `GET /api/profile` — profile.json contents + vector store chunk count
- `POST /api/process {url/text}` — full pipeline (all 4 calls), 409 on dups, 422 on quality/cost
- `GET /api/suggestions?status=&limit=` — list emerging/suggested topic suggestions
- `POST /api/suggestions/{topic}/accept` — mark accepted, add to profile interest_tags
- `POST /api/suggestions/{topic}/dismiss` — mark dismissed

CORS enabled (allow_origins=["*"]), Swagger UI at /docs.

## MCP Server (`mcp_server.py`)

8 tools via FastMCP (stdio transport), registered in `.mcp.json`:

- `digest_search` — FTS5 search with vector fallback
- `digest_list` — filtered listing (supports min_novelty filter)
- `digest_get` — single item detail with novelty section
- `digest_stats` — DB summary statistics
- `digest_process` — full pipeline on a URL
- `digest_suggestions` — list emerging/suggested topics
- `profile_search` — semantic vector search over profile documents
- `profile_summary` — structured 4-domain profile overview

`morning_briefing` prompt generates an intelligence briefing from recent high-score items
with an emerging topics section.

## Web Dashboard (`web/`)

Next.js 15 + TypeScript + Tailwind v4 + shadcn/ui (dark theme only):

- **Dashboard** — Stats cards, search, emerging topics, recent items
- **Browse** — TanStack Table with sortable columns (score, novelty, date, cost), filters, side panel detail view
- **Upload** — URL/text processing form with real-time pipeline feedback
- **Profile** — 4-domain profile view with vector store stats

SWR for data fetching, direct fetch to FastAPI (CORS configured, no proxy).

## Cost Model

| Operation | Model | Cost per item |
|---|---|---|
| Summarize content | Claude Sonnet 4.5 | ~$0.002 |
| Score relevance | Claude Haiku 4.5 | ~$0.0003 |
| Analyze connections | Claude Haiku 4.5 | ~$0.0003 |
| Score novelty (conditional) | Claude Haiku 4.5 | ~$0.0003 |
| Embed profile docs | OpenAI text-embedding-3-small | ~$0.00002 |
| SQLite queries | Local | $0.00 |
| **Total per item** | | **~$0.003-0.004** |

Budget guardrails:
- Session budget: $1.00 (configurable via SESSION_BUDGET_USD)
- Per-item cap: $0.25 (configurable via PER_ITEM_MAX_USD)
- All costs logged to cost_log.json with lifetime tracking

## File Sync Strategy

### Source Documents
- Primary: OneDrive folder (syncs across Windows machines automatically)
- Config paths in `config.py` point to OneDrive locations

### Change Detection
- File watcher computes SHA-256 hashes of source documents
- On each run, compares current hashes to stored hashes
- Only re-processes documents that actually changed
- Stores hashes in SQLite
