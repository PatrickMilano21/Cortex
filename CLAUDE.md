# ImportantDigest - Project Conventions

## What This Project Is
A personal intelligence briefing system that ingests content (tweets, articles, videos),
understands who the user is via a living profile, and outputs contextual relevance-scored
summaries rather than generic digests.

## Tech Stack
- Python 3.12
- Anthropic Claude API (Sonnet 4.5 for summarization, Haiku 4.5 for relevance + connections + novelty scoring)
- numpy-based vector store for semantic search (OpenAI text-embedding-3-small, 1536-dim)
- SQLite with FTS5 for structured search and metadata
- FastAPI for the REST API layer (10 endpoints)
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
├── data/                   # Data layer
│   ├── database.py         # SQLite + FTS5 index
│   └── file_watcher.py     # Change detection via file hashing
├── api/                    # REST API layer
│   └── app.py              # FastAPI endpoints (10) wrapping pipeline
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
│   │       └── profile/    # 4-domain profile view
│   ├── components/         # React components (~27 custom + shadcn/ui)
│   ├── hooks/              # SWR hooks (use-digest.ts, use-debounce.ts)
│   ├── lib/                # types.ts, api.ts, utils.ts
│   └── package.json        # Dependencies
├── output/                 # Generated markdown summaries
├── tests/                  # Pytest test suite (409 tests, all passing)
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
python -m pytest tests/ -v     # 409 tests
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
- **NEVER push, commit, or modify anything on GitHub repos** - strictly read-only
- External repos (news-digest-engine, Morning Report, etc.) are reference material only
- This project is not yet a git repo - no git operations unless explicitly asked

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

## Key Design Decisions
- Two-call separation for security: summarize raw content (no profile), then score relevance (profile + sanitized summary). Raw untrusted content never shares context with profile data.
- Hybrid profile: structured JSON (always loaded, ~500 tokens) + vector store (searched on demand)
- Use Haiku for relevance scoring (~$0.0003/item), Sonnet for summarization
- Fast domain filter (keyword match) skips API call for irrelevant content
- Vector store uses OpenAI text-embedding-3-small with numpy; feature_hash_embed() fallback for tests
- Web UI fetches directly from FastAPI (CORS configured), no proxy
- Detail view uses side panel (Sheet) to stay in browse context
- Dark mode only — personal data dashboard aesthetic
- OneDrive for cross-machine file sync (local folder paths)
