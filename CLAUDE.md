# ImportantDigest - Project Conventions

## What This Project Is
A personal intelligence briefing system that ingests content (tweets, articles, videos),
understands who the user is via a living profile, and outputs contextual relevance-scored
summaries rather than generic digests.

## Tech Stack
- Python 3.12
- Anthropic Claude API (Sonnet 4.5 for summarization, Haiku 4.5 for relevance + connections + novelty scoring + chat)
- numpy-based vector store for semantic search (OpenAI text-embedding-3-small, 1536-dim)
- SQLite with FTS5 for structured search and metadata
- FastAPI for the REST API layer (10 core + 12 agent + 7 chat endpoints)
- MCP server (8 tools, stdio transport)
- Next.js 15 + TypeScript + Tailwind v4 + shadcn/ui (dark theme web dashboard)
- SWR for client-side data fetching, TanStack Table v8 for data tables
- python-docx for Word document ingestion

## Project Structure
```
ImportantDigest/
├── main.py                 # Pipeline orchestrator + CLI
├── config.py               # All configuration, API keys, paths, costs
├── validate.py             # Side-by-side validation tool
├── ingest/                 # Content ingestion
│   ├── word_reader.py      # Read URLs from .docx files
│   ├── favorites_reader.py # Read URLs from .txt files
│   ├── markdown_reader.py  # Read URLs from .md files
│   ├── html_reader.py      # Read URLs from HTML bookmarks
│   └── input_scanner.py    # Scan input/ folder, dispatch by extension
├── classify/               # Content classification
│   └── classifier.py       # Rule-based URL classifier (text/tweet/link/video)
├── extract/                # Content extraction
│   ├── article_extractor.py  # trafilatura + newspaper4k fallback
│   ├── tweet_extractor.py    # Twitter syndication API + yt-dlp + whisper
│   └── video_extractor.py    # youtube-transcript-api + yt-dlp + whisper
├── summarize/              # AI summarization
│   ├── summarizer.py       # Claude API calls with structured prompt
│   └── cost_tracker.py     # Token/cost tracking with budget guardrails
├── profile/                # User profile system
│   ├── profile.json        # Structured core profile (user-editable)
│   ├── profile_manager.py  # Load profile, manage vector store, search
│   ├── relevance_scorer.py # Score content relevance against profile
│   ├── vector_store.py     # Lightweight numpy vector store
│   ├── extract_docs.py     # Extract .docx files to .txt for indexing
│   └── documents/          # Source docs for deep context (by domain)
├── novelty/                # Novelty scoring (Call 4)
│   └── novelty_scorer.py   # Tag novelty + semantic distance + Haiku scoring + topic suggestions
├── dossier/                # Connection analysis
│   └── dossier_generator.py # Map content to active projects + trend signals
├── chat/                   # Chat with Digest (4-layer memory)
│   ├── schemas.py          # Pydantic models (messages, events, procedural config)
│   ├── procedural.json     # Layer 4: system rules, policies, exploration config
│   ├── retriever.py        # Layer 3: wire FTS5 + vector store for RAG sources
│   ├── engine.py           # Streaming chat with structured prompt assembly
│   ├── memory.py           # Layer 2: conversation summary generation (Haiku)
│   └── eval.py             # Citation rate + groundedness evaluation
├── agent/                  # Agent 2: Implementation Agent
│   ├── scanner.py          # Find unprocessed high-score items for Agent 2
│   ├── suggester.py        # Haiku generates actionable suggestions
│   ├── executor.py         # Write approved suggestions to staging folder
│   └── memory.py           # 3-layer memory: outcomes → profile → curated insights (Haiku)
├── data/                   # Data layer
│   ├── database.py         # SQLite + FTS5 index + Agent 2 tables
│   └── file_watcher.py     # Change detection via file hashing
├── api/                    # REST API layer
│   ├── app.py              # FastAPI endpoints (10) wrapping pipeline
│   ├── agent_api.py        # Agent 2 endpoints (12) — suggest, approve, execute, insights, etc.
│   └── chat_api.py         # Chat endpoints (7) — SSE streaming, conversations, events
├── mcp_server.py           # MCP server (8 tools, 2 resources, 1 prompt)
├── .mcp.json               # Claude Code MCP registration (stdio)
├── web/                    # Web dashboard (Next.js 15)
│   ├── app/                # App Router pages
│   │   ├── layout.tsx      # Root layout (dark mode, Inter font)
│   │   ├── page.tsx        # Redirect → /dashboard
│   │   └── dashboard/      # Dashboard pages
│   │       ├── layout.tsx  # Shell (sidebar + main content)
│   │       ├── page.tsx    # Stats cards + recent items + search
│   │       ├── browse/     # Data table + filters + side panel
│   │       ├── upload/     # URL/text processing form
│   │       ├── chat/       # Chat with Digest (SSE streaming, conversation sidebar)
│   │       ├── agent/      # Agent 2 suggestion queue + cards
│   │       └── profile/    # 4-domain profile view
│   ├── components/         # React components (~30 custom + shadcn/ui)
│   ├── hooks/              # SWR hooks (use-digest.ts, use-debounce.ts)
│   ├── lib/                # types.ts, api.ts, utils.ts
│   └── package.json        # Dependencies
├── output/                 # Generated markdown summaries
├── tests/                  # Pytest test suite (664 tests, all passing)
├── docs/                   # Planning & reference docs
│   ├── reference/          # External reference material
│   ├── architecture.md     # System architecture diagram
│   ├── setup.md            # New machine setup guide
│   ├── roadmap.md          # Feature roadmap & phase history
│   └── future.md           # Future implementation ideas
├── .venv/                  # Python virtual environment
└── .env                    # API keys (never commit)
```

## Running the App
```bash
# Terminal 1 — API backend
.\.venv\Scripts\Activate.ps1
python -m api.app              # http://localhost:8000

# Terminal 2 — Web frontend
cd web
npm run dev                    # http://localhost:3000

# Tests
python -m pytest tests/ -v     # 606 tests
```

## API Endpoints (api/app.py)
- `GET /api/search?q=...&limit=N` — FTS5 full-text search
- `GET /api/items?min_score=&domain=&priority=&since=&until=&limit=` — filtered listing
- `GET /api/items/{id}` — single item detail (includes extracted_text + novelty)
- `DELETE /api/items/{id}` — delete item
- `GET /api/stats` — DB summary (count, score distribution, cost totals)
- `GET /api/profile` — profile.json contents + vector store chunk count
- `POST /api/process {url/text}` — full pipeline (includes novelty scoring), 409 on dups, 422 on quality/cost
- `GET /api/suggestions?status=&limit=` — list emerging/suggested topic suggestions
- `POST /api/suggestions/{topic}/accept` — mark accepted, add to profile interest_tags
- `POST /api/suggestions/{topic}/dismiss` — mark dismissed
- CORS enabled (allow_origins=["*"]), Swagger UI at /docs

## Chat API Endpoints (api/chat_api.py)
- `POST /api/chat/chat` — SSE streaming chat (creates conversation if needed, auto-ends previous)
- `GET /api/chat/conversations?limit=` — list conversations (newest first)
- `GET /api/chat/conversations/{id}` — single conversation detail
- `GET /api/chat/conversations/{id}/messages?limit=` — conversation messages
- `DELETE /api/chat/conversations/{id}` — delete conversation + messages
- `POST /api/chat/conversations/{id}/end` — end conversation, generate summary (4+ messages)
- `GET /api/chat/events?type=&domain=&limit=` — list episodic events
- `DELETE /api/chat/events/{id}` — delete episodic event
- `GET /api/chat/stats` — chat statistics (conversations, messages, cost, events)

## Agent 2 API Endpoints (api/agent_api.py)
- `POST /api/agent/suggest {item_id, instructions?}` — user-directed: generate suggestion for a specific item (idempotency gate returns existing pending)
- `POST /api/agent/scan` — batch scan for new items + generate suggestions via Haiku
- `GET /api/agent/suggestions?status=&domain=&limit=` — list agent suggestions
- `GET /api/agent/suggestions/{id}` — single suggestion detail
- `POST /api/agent/suggestions/{id}/approve` — mark status as approved (does NOT execute)
- `POST /api/agent/suggestions/{id}/execute` — write approved suggestion to staging folder
- `POST /api/agent/suggestions/{id}/reject` — reject with optional reason (works on pending + approved)
- `POST /api/agent/suggestions/{id}/edit` — edit proposed content (stays pending)
- `GET /api/agent/history?limit=` — execution history (outcomes)
- `GET /api/agent/profile` — learned preference profile (stats + patterns)
- `GET /api/agent/insights` — curated Layer 3 insights (Haiku-generated generalizations)
- `POST /api/agent/insights/refresh` — force-regenerate curated insights

## MCP Server (importantdigest)
Registered in `.mcp.json` (stdio transport). Provides 8 tools for querying the digest system:
- `digest_search` / `digest_list` (supports min_novelty filter) / `digest_get` (includes novelty section) / `digest_stats` — read from SQLite+FTS5 database
- `digest_process` — run full pipeline on a URL (extract → validate → summarize → score → novelty → save)
- `digest_suggestions` — list emerging/suggested topics detected across items
- `profile_search` — semantic vector search over indexed profile documents (757 chunks)
- `profile_summary` — structured 4-domain profile overview

Use these tools when the user asks about their digest items, wants to process a URL, or queries their profile.
The `morning_briefing` prompt generates an intelligence briefing from recent high-score items.

## Git Policy
- Repo: https://github.com/PatrickMilano21/Cortex (private)
- Do NOT run git commands unless explicitly asked by the user
- External repos (news-digest-engine, Morning Report, etc.) are reference material only

## Code Conventions
- Type hints on all public functions
- Every API call must go through cost_tracker
- Per-item cost cap: $0.25, session budget: $1.00
- Use `re.sub(r'[?&]s=\d+$', '', url)` for URL cleaning (NOT rstrip)
- All extracted content truncated to MAX_CONTENT_CHARS (30,000)
- Output is markdown files with structured sections (Title, Summary, Key Takeaways, Tags)

## Testing
- Run tests: `python -m pytest tests/ -v`
- All tests must pass before committing
- Use mocks for external API calls (syndication API, Claude API)
- Test fixtures are in tests/conftest.py

## Agent 2: Implementation Agent (`agent/` module)
Agent 2 reads high-score items from Agent 1's DB and suggests concrete actions.
Design doc: `docs/agent2-design.md`. Reference: `docs/reference/nge-*.md`.

**Status**: Phase 1 (Backend) + Phase 2 (API) + Phase 3 (Web UI) complete.

- **Scanner** (`agent/scanner.py`): Finds items with relevance >= 6 not yet processed
- **Suggester** (`agent/suggester.py`): Haiku generates suggestions with optional user instructions
- **Executor** (`agent/executor.py`): Writes to `~/Desktop/Agent2_Staging/` by domain
- **Memory** (`agent/memory.py`): 3-layer system — raw outcomes, computed profile, curated insights (Haiku-generated generalizations, auto-triggered every 10 outcomes or on pattern change, exported to learned-patterns.md)
- **DB Tables**: `agent_suggestions` (incl. `user_instructions`), `agent_outcomes`, `agent_preference_profile`, `agent_curated_insights`
- **Cost**: ~$0.001/suggestion (Haiku), ~$0.02/scan (20 items)
- **Guardrails**: No auto-execute, staging folder only, min_score=6
- **Workflow**: User-directed (send item → get suggestion → approve → execute) with idempotency gate
- **Web UI**: `/dashboard/agent` page with status filter tabs, suggestion cards, "Send to Agent 2" from Browse + Upload

## Chat with Digest (`chat/` module)
4-layer memory architecture for conversational RAG.
Design doc: `chat-architecture.md`. Procedural config: `chat/procedural.json`.

**Status**: Complete (Phases A-E) + async migration. 664 tests passing.

- **Layer 1 (Short-term)**: `chat_conversations` + `chat_messages` tables. 20-message sliding window.
- **Layer 2 (Episodic)**: Conversation summaries (auto-generated on end, 4+ messages). `episodic_events` table exists but stays empty until trained on real data.
- **Layer 3 (Semantic)**: Retriever wires existing FTS5 + vector store. 5 digest items + 5 profile chunks + 3 conversation summaries per turn.
- **Layer 4 (Procedural)**: `chat/procedural.json` — system rules, domain rules, safety constraints, exploration policy. Pydantic validated. Never LLM-modified.
- **Engine**: Async streaming via SSE using `AsyncAnthropic`. Frees threads between token chunks. Prompt assembly: system rules → profile → sources → history → message.
- **Memory**: Haiku generates ConversationSummary on conversation end. FTS5-searchable for cross-conversation recall.
- **Eval**: Citation rate + groundedness checks (`chat/eval.py`).
- **Client**: `chat/_client.py` provides both sync (`get_client()`) and async (`get_async_client()`) Anthropic singletons.
- **Frontend**: Chat page with SSE streaming, conversation sidebar, model toggle (Haiku/Sonnet), source panel, "Ask about this" from Browse.
- **DB**: Separate `DigestDatabase` connection for async chat (`app.state.chat_db`). WAL mode handles concurrent access. `cached_statements=0` on all connections (Python 3.12 cache bug fix, CPython #118172).
- **DB Tables**: `chat_conversations`, `chat_messages`, `episodic_events` + FTS5, `chat_conversations_fts`
- **Disconnect detection**: `await request.is_disconnected()` in async SSE generator stops streaming when client navigates away.

## Key Design Decisions
- Two-call separation for security: summarize raw content (no profile), then score relevance (profile + sanitized summary). Raw untrusted content never shares context with profile data.
- Hybrid profile: structured JSON (always loaded, ~500 tokens) + vector store (searched on demand)
- Use Haiku for relevance scoring (~$0.0003/item), Sonnet for summarization
- Fast domain filter (keyword match) skips API call for irrelevant content
- Vector store uses SQLite backend with hybrid search (0.7 cosine + 0.3 BM25). Embeddings via OpenAI text-embedding-3-small; feature_hash_embed() fallback for tests. Embedding cache skips unchanged text.
- Agent 2 memory: Layer 1 (raw outcomes with full context), Layer 2 (computed stats + patterns), Layer 3 (Haiku-generated curated insights, auto-triggered every 10 outcomes or on pattern change, exported to learned-patterns.md), pre-suggestion check (aggregate stats + curated insights + recent decisions + rejection hotspots fed to Haiku prompt)
- Agent 2 workflow: separate approve (status only) from execute (file write) — user has explicit control at every step. Idempotency gate prevents duplicate suggestions for the same item.
- Web UI fetches directly from FastAPI (CORS configured), no proxy
- Detail view uses side panel (Sheet) to stay in browse context
- Dark mode only — personal data dashboard aesthetic
- OneDrive for cross-machine file sync (local folder paths)
