# ImportantDigest — Build Plan

## Where We Are

The v0 pipeline works: ingest → classify → extract → summarize → output. Phase 1A added a profile system with relevance scoring. Step 2 (Input System Redesign) is complete — 145 tests passing. Step 1 (Document Organization) Phases 1-2 are complete — 200+ docs organized into `Desktop/ALL_FILES/` with 127 active files and 128 archived originals. The remaining gaps:

- ~~**Documents are a mess**~~ — **Organized.** 200+ docs from `All Progress/` sorted into `Desktop/ALL_FILES/` with a 4-domain taxonomy (engineering, trading, career, learning). Duplicates identified, overlapping files merged, originals preserved. **Next:** extract .txt for indexer or update indexer to read .docx, then run `index_all_documents()`.
- ~~**Input is hardcoded**~~ — **Solved.** `input/` folder + CLI flags (`--url`, `--text`, `--file`). Supports .txt, .docx, .md, .html.
- **No persistence** — Results are markdown files. No database, no search, no dedup across runs (basic URL hash dedup exists).
- **No sync story** — Can't work across machines without manual effort. Google Drive strategy defined.

Step 1 Phases 1-2 complete. Step 1 Phase 3 (Index & Verify) is next. Step 3 (Database) depends on it.

---

## Step 1: Document Organization

**Status:** Phases 1-2 complete (all source folders processed). Phase 3 (Index & Verify) and Phase 4 (Filing Agent) remain.

**Goal:** Give the system clean, organized source documents to build its profile context from.

### The Problem

200+ docs scattered across `Desktop/All Progress/` in double-nested zip folders. `profile/documents/` exists but is **empty**. The relevance scorer has zero context to search against — it's scoring blind.

### Final Taxonomy

```
profile/documents/
│
├── engineering/                          ← AI engineering workspace
│   ├── projects/                         ← what you're building
│   │   ├── project_ideas.txt
│   │   ├── importantdigest/
│   │   ├── news_digest_engine/
│   │   ├── morning_report/
│   │   ├── browserbase/
│   │   │   ├── core_concepts.txt         ← Stagehand, browser automation (keep)
│   │   │   └── _archive/                 ← interview prep iterations
│   │   ├── personal_assistant/
│   │   ├── trading_strategy/
│   │   └── hedge_fund_projects/
│   ├── architecture/                     ← design patterns, code structure
│   │   ├── architecture_blueprint.txt
│   │   └── canonical_code_structure.txt
│   ├── ai_and_llm/                       ← Claude practices, agent frameworks
│   │   ├── claude_best_practices.txt
│   │   └── langchain_structure.txt
│   ├── dev_environment/                  ← tool configs, references
│   │   ├── bash_knowledge.txt
│   │   ├── cursor_session.txt
│   │   └── vibe_coding.txt
│   ├── workflows/                        ← development process
│   │   └── workflow_setup.txt
│   ├── study_notes/                      ← project-related learning material
│   │   ├── nde_concept_packets.txt
│   │   ├── nde_questions.txt
│   │   └── nde_formulas.txt
│   ├── templates/                        ← .md templates, skills schemas (to build)
│   └── implementation_plans/             ← planned features, design specs (to build)
│
├── trading/
│   ├── notes/                            ← trading Q&A, general knowledge
│   ├── personal_account/                 ← watchlist, tickers, stocks to watch
│   ├── strategy/                         ← vol-arb, systems, tools
│   └── research/                         ← capex thesis, scoring logic, quant methods
│
├── career/
│   ├── narrative/                        ← pitch, what I built, why AI
│   ├── targets/                          ← career portfolio, target roles
│   ├── resume/                           ← latest resume, notes
│   └── interview_prep/                   ← one folder per company
│       ├── agentsmyth/
│       ├── browserbase/
│       ├── openai/
│       ├── walleye/
│       ├── hrt/
│       ├── trexquant/
│       └── volterra/
│
└── learning/                             ← cross-cutting study material (duplicates OK)
    ├── ai/                               ← RAG, agents, LLMs, prompting, tool use
    ├── ml_and_quant/                     ← ML fundamentals, PCA, regression, scoring, stats
    ├── trading_and_finance/              ← vol, options, market structure, risk
    ├── system_design/                    ← architecture, APIs, databases, scalability
    └── software_engineering/             ← CS fundamentals, DevOps, web dev, algorithms
```

4 top-level categories, ~25 sub-folders. Duplicates across categories are expected and OK — the search system handles cross-referencing.

### Source of Truth (SOT) Files

Each topic gets one consolidated `.txt` file:
- Named `snake_case_topic.txt`
- Contains a `Sources:` header tracking which original .docx files fed into it
- Structured with `## Section` headers for readability
- `.txt` extension required (that's what `profile_manager.py` indexes)

### Storage Strategy: Local First, Google Drive After

**Phase A (now):** Build locally in `profile/documents/`. Extract, organize, test indexer.

**Phase B (soon after):** Mirror structure in Google Drive. Move `.txt` files there. Google Drive Desktop syncs locally. Update `config.py`:
```python
PROFILE_DOCUMENTS_DIR = Path("C:/Users/Patrick Milano/Google Drive/ImportantDigest/documents")
```

**Why this order:** `.txt` files sync perfectly (no corruption risk). Verify search locally first. Folder structure is identical either way — moving is a copy + config change. Other machines can add/edit docs in Drive, ImportantDigest picks them up on next run.

### Maintenance — How to Add/Update Docs

**Adding new docs:** Drop `.txt` in the right folder (local or Drive) → run `profile_manager.index_all_documents()`

**Updating existing SOTs:** Edit the `.txt` file → re-index (detects changes, re-embeds)

**Don't know where it goes:** Drop it in the closest folder. Search finds it regardless. Or use the filing agent (Phase 4).

**New topics/folders:** Create freely. The indexer auto-discovers `**/*.txt`. The structure evolves — new folders will be added over time.

### Filing Agent (build after initial organization)

A lightweight agent built into ImportantDigest:
- Input: path to a new document
- Reads the content, knows the folder structure
- Searches existing indexed docs for duplication via vector store
- Suggests 2-3 placement options with reasoning
- **Read-only** — never moves, deletes, or edits. User decides.
- One Haiku call per doc (~$0.0003)
- CLI: `python main.py --file-doc path/to/new.docx`

Requires indexed docs to exist first → build after Phase 2.

### Execution Phases

#### Phase 1: Quick wins (establish the pattern) — COMPLETE

| Step | Folder | Files | Result |
|------|--------|-------|--------|
| 1A | Architecture_Coding Docs | 9 | 7 active in architecture/, ai_and_llm/, dev_environment/, workflows/ (2 merges) |
| 1B | Personal Account Trading | 4 | 3 active in trading/research + trading/personal_account |
| 1C | Projects Docs | 29 | 28 active in engineering/projects/ + engineering/study_notes/ |

#### Phase 2: Job Progress (152 files) — COMPLETE

| Step | Folder | Files | Result |
|------|--------|-------|--------|
| 2A | Recruiter Q&A | 5 | 3 merged docs in career/narrative/ |
| 2B | Trading Q&A | 9 | 5 docs across trading/ + learning/, 4 cross-filed |
| 2C | Organized Pitch | 16 | 5 unique + 1 Capstone merge, 6 identified as dupes |
| 2D | Resume | 20 | Latest resume + notes kept, 3 career docs refiled, 14 archived |
| 2E | Locked_Portfolio | 1 | career/targets/locked_portfolio_v1.docx |
| 2F | AI Jobs Applied | ~56 | AgentSmyth (8), BrowserBase (14 + 13 ref docs), OpenAI (5) |
| 2G | Hedge Jobs Applied | 34 | HRT (2), Trexquant (1), Volterra (4), WallEye (7), 20 dupes archived |
| 2H | Job Listings | 6 | 5 placed, 1 archived |

**Final count: 127 active files, 128 archived originals in `Desktop/ALL_FILES/`.**

#### Phase 3: Index & Verify — NOT STARTED

1. Bridge the gap: docs are `.docx` in `ALL_FILES/`, indexer expects `**/*.txt` in `profile/documents/`. Options: extract `.txt` versions, update indexer to read `.docx`, or point config at `ALL_FILES/` with updated glob.
2. Run `profile_manager.index_all_documents()`
3. Test searches against each domain
4. Update `profile.json` to reflect current state

#### Phase 4: Build Filing Agent

1. Add `--file-doc` CLI flag
2. Read new doc, classify content
3. Search vector store for similar existing docs
4. Output: 2-3 suggested placements + duplication warnings
5. Read-only — user makes final decision

### Drill-Down Process (per folder)

For each step above:
1. **Read remaining files** we haven't previewed yet
2. **Present findings** — what each file is, where it belongs, duplicates
3. **You confirm or adjust** — your content, your calls
4. **Build SOT files** — extract .docx → consolidate → write .txt
5. **Move originals to `_archive/`** — nothing deleted

### What We Do NOT Do

- Don't delete originals from `All Progress/` — they stay as backup
- Don't modify pipeline code
- Don't index PDFs, PPTX, or images
- Don't process the 4 .zip files (mirrors of extracted folders)
- Don't touch BrowserBase/Recepits/ (travel receipts)
- Don't over-consolidate distinct topics into one file

### Critical Files

- `profile/profile_manager.py` — `index_all_documents()` uses `**/*.txt` glob, parent folder = domain tag
- `profile/extract_docs.py` — has old paths, needs updating after reorg
- `config.py` line 54 — `PROFILE_DOCUMENTS_DIR = PROFILE_DIR / "documents"`

**What this unblocks:** Step 3 (memory system needs docs to index). Currently scoring with zero profile context.

---

## Step 2: Input System Redesign

**Status:** Complete — 145 tests passing.

**Goal:** Accept content from anywhere, not just one Word doc.

### What Was Built

| File | Purpose |
|------|---------|
| `ingest/input_scanner.py` | Scan `input/` folder, dispatch to correct reader by extension, dedup via URL hash |
| `ingest/markdown_reader.py` | Extract URLs from .md files (balanced-paren regex for Wikipedia URLs) |
| `ingest/html_reader.py` | Extract URLs from HTML bookmark exports (stdlib HTMLParser, no deps) |
| `tests/test_input_scanner.py` | Scanner + dedup tests |
| `tests/test_markdown_reader.py` | Markdown URL extraction tests |
| `tests/test_html_reader.py` | HTML bookmark extraction tests |

### CLI Interface

```bash
python main.py                              # process input/ folder (default)
python main.py --url "https://example.com"  # process single URL
python main.py --text "Some content..."     # process raw text
python main.py --file path/to/file.txt      # process specific file
python main.py --dry-run                    # preview all input/ items
```

### Key Decisions

- Backward compatibility: legacy `TwitterLinks.docx` / `favorites*.txt` fallback with deprecation notice
- Dedup: `output/processed.txt` (one URL hash per line, pre-database mechanism)
- Wikipedia paren URLs: balanced-paren regex handles `https://en.wikipedia.org/wiki/Topic_(disambiguation)`

**What this unblocked:** The system is usable for daily operation. Drop links in `input/`, run `python main.py`, get results.

---

## Step 3: Database + Hybrid Search

**Goal:** Give the system persistent memory with smart search.

This is fully detailed in **MEMORY_PLAN.md**. Summary:

- SQLite database with 3 tables + 2 FTS5 indexes
- Hybrid search: `0.7 * vector + 0.3 * BM25 keyword` blending
- Embedding cache (skip re-computing unchanged chunks)
- URL dedup via hash
- File watcher for change detection
- VectorStore rewrite (JSON → SQLite, same interface)

**Sub-steps** (from MEMORY_PLAN.md):

1. `data/database.py` — schema + CRUD
2. `tests/test_database.py` — prove it works
3. `profile/vector_store.py` — rewrite to SQLite backend with hybrid search
4. Run all 99 existing tests — nothing breaks
5. `data/file_watcher.py` — change detection
6. `config.py` — add DB_PATH
7. `main.py` — add dedup + save to database

**What this unblocks:** Step 4 (sync), and the system actually remembers what it's done.

---

## Step 4: Cloud Storage + Sync

**Goal:** Work from any machine. One source of truth for documents. Results available everywhere.

**Sub-steps:**

1. **Pick a cloud provider** — Google Drive or OneDrive. Both work. The choice depends on what you already use across machines.

2. **Move the project to the synced location** — The whole ImportantDigest folder lives in the cloud-synced directory. Code, config, profile, input, output — all sync.

3. **Exclude the database from sync** — The SQLite .db file stays local per machine (`.gitignore` or sync exclusion). Gets rebuilt automatically from synced source files.

4. **Cross-machine dedup** — `output/processed.txt` (one URL hash per line, append-only text file) syncs safely. Each machine checks this before processing.

5. **Profile docs in the synced location** — `profile/documents/` lives inside the synced project, so doc updates on one machine propagate to all.

6. **Test the flow** — Process URLs on machine A, verify machine B sees results and skips already-processed URLs.

**What this unblocks:** Daily multi-machine workflow. Update docs anywhere, run the pipeline anywhere, see results everywhere.

---

## Step 5: Profile Evolution (Future)

**Goal:** The system gets smarter over time based on what you read.

This is future work, but worth capturing the vision:

- **Reading patterns** — Track what you open, how long you spend, what you re-visit. Items scored "must-read" that you actually read validate the scoring. Items scored high that you skip suggest the profile is wrong.

- **Profile suggestions** — "You've processed 12 articles about Kubernetes this month but it's not in your engineering topics. Add it?"

- **Trend detection** — "Your trading domain has shifted from options vol-arb to AI infrastructure. Your profile still emphasizes vol-arb."

- **Automatic re-scoring** — When the profile changes, re-score recent items against the updated profile. Something previously scored 3 might now be a 7.

This maps directly to the "Learning & Calibration" layer from your news-digest-engine docs — binding outcomes back into the system safely.

---

## Implementation Order

| Order | Step | Effort | Status | Dependencies |
|-------|------|--------|--------|-------------|
| **1** | Document Organization | Small — mostly decisions, some scripting | **Phases 1-2 complete** (127 active, 128 archived). Phase 3 (indexing) remains. | None |
| **2** | Input System Redesign | Medium — new readers, CLI interface | **Complete** (145 tests) | None (parallel with 1) |
| **3** | Database + Hybrid Search | Medium — MEMORY_PLAN.md | Not started | Step 1 Phase 3 (needs indexed docs) |
| **4** | Cloud Storage + Sync | Small — mostly config and testing | Not started | Steps 1-3 (system needs to work first) |
| **5** | Profile Evolution | Large — future phase | Not started | Steps 1-4 |

Steps 1-2 done (organization + input). Next: Step 1 Phase 3 (index the organized docs), then Step 3 (database). Step 4 is configuration. Step 5 is the long game.

---

## What's Already Built (Don't Rebuild)

| Component | Location | Status |
|-----------|----------|--------|
| Content classification | `classify/classifier.py` | Working, tested |
| Tweet extraction | `extract/tweet_extractor.py` | Working, tested |
| Article extraction | `extract/article_extractor.py` | Working, tested |
| Video transcription | `extract/video_extractor.py` | Working, tested |
| Claude summarization | `summarize/summarizer.py` | Working, tested |
| Cost tracking | `summarize/cost_tracker.py` | Working, tested |
| Profile loading + validation | `profile/profile_manager.py` | Working, tested |
| Relevance scoring | `profile/relevance_scorer.py` | Working, tested |
| Vector store (numpy) | `profile/vector_store.py` | Working, tested — gets rewritten in Step 3 |
| Word doc ingestion | `ingest/word_reader.py` | Working, wrapped by input_scanner |
| Text file ingestion | `ingest/favorites_reader.py` | Working, wrapped by input_scanner |
| Input scanner | `ingest/input_scanner.py` | Working, tested (Step 2) |
| Markdown reader | `ingest/markdown_reader.py` | Working, tested (Step 2) |
| HTML reader | `ingest/html_reader.py` | Working, tested (Step 2) |
| Profile JSON | `profile/profile.json` | Created, may need updates in Step 1 |
| Document organization | `Desktop/ALL_FILES/` | 127 active files, 128 archived (Step 1 Phases 1-2) |
| Test suite | `tests/` | 145 tests passing |
