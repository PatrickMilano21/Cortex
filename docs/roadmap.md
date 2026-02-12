# Roadmap

## Current State (v1 — Complete)
- [x] Word doc ingestion (hyperlinks + paragraph text)
- [x] Text file ingestion (favorites.txt)
- [x] Markdown file ingestion
- [x] HTML bookmark ingestion
- [x] Input folder scanning with extension dispatch
- [x] Content classification (text/tweet/link/video)
- [x] Tweet extraction via syndication API
- [x] Article extraction via trafilatura + newspaper4k
- [x] Video transcription via youtube-transcript-api + yt-dlp + whisper
- [x] Claude summarization with structured output
- [x] Cost tracking with budget guardrails
- [x] Markdown output with index

---

## Phase 1A: Profile + Relevance Engine (Complete)

- [x] `profile/profile.json` — 4-domain profile (engineering, trading, career, learning)
- [x] `profile/profile_manager.py` — Load/validate profile, vector store, chunking, search
- [x] `profile/relevance_scorer.py` — Fast domain filter + vector search + Haiku scoring
- [x] `profile/vector_store.py` — OpenAI text-embedding-3-small + numpy cosine similarity
- [x] `profile/extract_docs.py` — .docx to .txt extraction for indexing
- [x] Two-call security separation (raw content never sees profile)
- [x] 757 chunks indexed from engineering, trading, career, learning docs

## Phase 1B: Data Layer (Complete)

- [x] `data/database.py` — SQLite + FTS5 (save, search, list, import, dedup)
- [x] `data/file_watcher.py` — SHA-256 hash-based change detection
- [x] Edge case audit: 3 criticals fixed, 6 mediums fixed
- [x] `profile/vector_store.py` — Rewritten from JSON to SQLite backend
  - Hybrid search: 0.7 * cosine similarity + 0.3 * BM25 keyword matching
  - `profile_chunks` + `profile_chunks_fts` tables with FTS5 triggers
  - `embedding_cache` table — skip re-embedding unchanged text
  - BM25 normalization (within result set, best match → 1.0)
  - FTS query sanitization (quote-wrap tokens, OR join)
  - Auto-migration from vectors.json to SQLite on first run
  - 38 new tests (488 total)

---

## Phase 2A: CLI Search & List (Complete)

- [x] `--search`, `--list`, `--stats` CLI commands

## Phase 2B: FastAPI Endpoints (Complete)

- [x] `api/app.py` — 10 REST endpoints
- [x] CORS enabled, Swagger UI at /docs

## Phase 2C: Connection Analysis (Complete)

- [x] `dossier/dossier_generator.py` — Map content to active projects + trend signals
- [x] 3 outputs per item: per-item .md, digest_log.md, DB entry

## Robustness Audit (Complete)

- [x] 29 issues found, all critical/medium fixed
- [x] Per-item try/except, UTF-8 error recovery, embedding retry with backoff
- [x] URL tracking param normalization for dedup
- [x] Content quality validation gates (pre-summarization + post-summarization)
- [x] Error digest log

---

## Phase 3, Step 1: MCP Server (Complete)

- [x] `mcp_server.py` — 8 tools, 2 resources, 1 prompt (morning_briefing)
- [x] `digest_search` falls back to profile vector search when FTS5 returns 0 results
- [x] `.mcp.json` for Claude Code registration (stdio transport)

## Phase 3, Step 2: Web UI Core (Complete)

- [x] `web/` — Next.js 15 + TypeScript + Tailwind v4 + shadcn/ui dark theme
- [x] 5 pages: Dashboard, Browse (TanStack Table + side panel), Upload, Profile, root redirect
- [x] ~27 custom components, 13 shadcn/ui components, SWR hooks + mutations
- [x] Dark mode only, responsive sidebar, loading skeletons, error alerts, empty states

## Novelty Scoring + Topic Suggestions (Complete)

- [x] `novelty/novelty_scorer.py` — Algorithmic pre-screen + conditional Haiku Call 4
- [x] Tag novelty (frequency-based) + semantic distance (vector cosine)
- [x] `topic_suggestions` DB table — emerging → suggested → accepted/dismissed
- [x] 3 new API endpoints for topic suggestions
- [x] `digest_suggestions` MCP tool + updated existing tools
- [x] Browse table novelty column, detail panel novelty section, dashboard emerging topics card
- [x] `--rescore-novelty` CLI flag for batch scoring existing items
- [x] 409 total tests passing (74 new tests)

## Agent 2: Implementation Agent — Phase 1 Backend (Complete)

- [x] `docs/agent2-design.md` — Full design doc (data model, API, UI, memory, guardrails)
- [x] `agent/scanner.py` — Find high-score items (>= 6) not yet processed by Agent 2
- [x] `agent/suggester.py` — Haiku generates actionable suggestions (update_thesis, create_note, etc.)
- [x] `agent/executor.py` — Write approved suggestions to ~/Desktop/Agent2_Staging/ by domain
- [x] `agent/memory.py` — 3-layer memory: raw outcomes → computed preference profile → curated insights
  - Layer 1: Full-context outcome records (title, source, target path, user reason)
  - Layer 2: Acceptance stats by type/domain, pattern detection, preference profile
  - Pre-suggestion memory check: recent decisions + rejection hotspots injected into prompt
- [x] 3 new DB tables: `agent_suggestions`, `agent_outcomes`, `agent_preference_profile`
- [x] 11 new DB methods (save/list/get/update suggestions, outcomes, preference profile)
- [x] 41 tests passing (DB, scanner, suggester, executor, memory, memory context)
- [x] 450 total tests passing

## Agent 2: Phase 2 API Layer (Complete — Refactored)

- [x] `api/agent_api.py` — FastAPI router with 10 endpoints under `/api/agent/`
  - `POST /suggest` — **NEW**: user-directed flow with item_id + optional instructions, idempotency gate
  - `POST /scan` — batch scan for unprocessed items, generate suggestions via Haiku
  - `GET /suggestions` — list suggestions (filter: status, domain, limit)
  - `GET /suggestions/{id}` — single suggestion detail
  - `POST /suggestions/{id}/approve` — **REFACTORED**: marks status only (no file write)
  - `POST /suggestions/{id}/execute` — **NEW**: writes approved suggestion to staging folder
  - `POST /suggestions/{id}/reject` — **REFACTORED**: works on pending + approved (change mind before execute)
  - `POST /suggestions/{id}/edit` — edit proposed content (stays pending)
  - `GET /history` — execution history (all outcomes)
  - `GET /profile` — learned preference profile (acceptance stats, patterns)
- [x] `user_instructions` column added to `agent_suggestions` table
- [x] USER INSTRUCTIONS section added to Haiku suggestion prompt
- [x] Router mounted in `api/app.py` (22 total routes)
- [x] Separate approve (status) from execute (file write) — explicit user control
- [x] Idempotency gate: returns existing pending suggestion instead of generating new
- [x] Guards: 404 for missing, 409 for wrong-status operations
- [x] 532 total tests passing

## Agent 2: Phase 3 Web Dashboard (Complete)

- [x] `/dashboard/agent/page.tsx` — suggestion queue with status filter tabs (All/Pending/Approved/Executed/Rejected)
- [x] `AgentSuggestionCard` — status-aware action buttons, collapsible proposed content, inline edit, reject with reason
- [x] `SendToAgentDialog` — reusable dialog with instructions textarea, result/skip/existing states
- [x] "Send to Agent 2" button in Browse detail panel (Bot icon)
- [x] "Send to Agent 2" button in Upload success card
- [x] Agent tab in sidebar navigation (Bot icon)
- [x] `dialog.tsx` shadcn/ui component (new)
- [x] 6 SWR hooks: `useAgentSuggestions`, `useSendToAgent`, `useApproveAgentSuggestion`, `useExecuteAgentSuggestion`, `useRejectAgentSuggestion`, `useEditAgentSuggestion`
- [x] TypeScript types: `AgentSuggestion`, `AgentSuggestRequest/Response`, `AgentApproveResponse`, `AgentExecuteResponse`, `AgentRejectResponse`
- [x] 532 total tests passing (16 new agent tests)

---

## Phase 3, Step 3: Chat with Digest (Not Started)

RAG-powered conversational interface for asking questions about your digest items.

- [ ] RAG retrieval combining vector store + FTS5
- [ ] Conversational UI (assistant-ui or similar)
- [ ] Grounded answers with source citations
- [ ] Context-aware follow-up questions

## Phase 3, Step 4: Smart Connections Dashboard (Not Started)

Visualize relationships between digest items, projects, and topics.

- [ ] Graph/network view of item-to-item connections
- [ ] Project connection strength visualization
- [ ] Topic cluster detection and display
- [ ] Temporal trend analysis

---

## Phase 4: Polish (Future)

- [ ] PWA support (installable, offline reading)
- [ ] Scheduled processing (daily digest via cron/task scheduler)
- [ ] Interest tracking (log what user reads/saves/skips, evolve profile)
- [ ] Docker Compose for deployment

## Input Capture (Ongoing/Separate)

- [ ] Browser extension / bookmarklet
- [ ] Share-to-file shortcut (mobile)
- [ ] Email forwarding integration
- [ ] X/Twitter bookmarks export
