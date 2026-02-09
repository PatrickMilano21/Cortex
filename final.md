# ImportantDigest — Project Report

**Date:** February 9, 2026
**Status:** Phases 1-2 Complete + Robustness Audit + Error Log

## What Was Done

Organized 200+ documents from `Desktop/all progress/` (scattered across double-nested zip folders) into a clean taxonomy at `Desktop/ALL_FILES/`. Every file was read, categorized, checked for duplicates, and placed.

**Final count: 127 active files + 128 archived originals. Nothing deleted.**

## The Taxonomy

```
ALL_FILES/
├── engineering/
│   ├── projects/           ← importantdigest, morning_report, news_digest_engine,
│   │                         trading_strategy, browserbase (+ reference_docs),
│   │                         hedge_fund_projects, personal_assistant, project_ideas
│   ├── architecture/       ← architecture_blueprint, canonical_code_structure
│   ├── ai_and_llm/         ← claude_best_practices (merged), vibe_coding (merged), langchain
│   ├── dev_environment/    ← bash_knowledge
│   ├── workflows/          ← workflow_setup
│   └── study_notes/        ← 20 NDE concept packets + formulas, questions, syllabus, week4
│
├── trading/
│   ├── personal_account/   ← stocks_to_watch, tickers.csv
│   ├── strategy/           ← final_trading_qa, policy_mapping_vs_forecasting_memo
│   └── research/           ← capex_stocks, scoring_logic_math, ai_for_trading,
│                             ml_finds_patterns_in_markets
│
├── career/
│   ├── narrative/          ← my_background (merged), why_ai_and_pitch (merged),
│   │                         recruiter_playbook (merged), final_trading_qa,
│   │                         motivation, routine
│   ├── targets/            ← locked_portfolio_v1, overall_strategic_gameplan,
│   │                         ai_roles, job_search.xlsx
│   ├── resume/             ← Resume_Milano_1_19_2026 (.docx + .pdf),
│   │                         resume_adds_and_explanations
│   └── interview_prep/
│       ├── agentsmyth/     ← 8 files (presentation script, project writeups, memo, demo)
│       ├── browserbase/    ← 15 files (study guide, slides, pitch, glossary, Q&A)
│       ├── capstone/       ← capstone_interview_prep (merged from 6 files)
│       ├── openai/         ← 7 files (residency app + FDE prep)
│       ├── walleye/        ← 8 files (interview prep + recruiter tips + options theory)
│       ├── hrt/            ← 2 files (interview Q&A + key concepts)
│       ├── trexquant/      ← 1 file (notes with Harrison)
│       └── volterra/       ← 4 files (call notes, study guide, JD)
│
└── learning/
    ├── ai/                 ← to_increase_the_curriculum, ml_finds_patterns_in_markets,
    │                         ai_for_trading
    ├── ml_and_quant/       ← extra_learning, ml_stats_definitions, scoring_logic_math,
    │                         to_increase_the_curriculum
    └── trading_and_finance/ ← ml_stats_definitions, options_theory
```

Every folder has a `_README.txt` describing what belongs there.

## Phase-by-Phase Results

### Phase 1: Quick Wins (42 source files)

| Step | Source Folder | Files In | Active Out | Action |
|------|-------------|----------|------------|--------|
| 1A | Architecture_Coding Docs | 9 | 7 | 2 merges (Claude docs, vibe coding docs) |
| 1B | Personal Account Trading | 4 | 3 | Direct placement, 1 dupe (xlsx = csv) |
| 1C | Projects Docs | 29 | 28 | Direct placement, no merges needed |

### Phase 2: Job Progress (147 source files)

| Step | Source Folder | Files In | Active Out | Archived | Cross-filed |
|------|-------------|----------|------------|----------|------------|
| 2A | Recruiter Q&A | 5 | 3 merged | 5 | 1 |
| 2B | Trading Q&A | 9 | 5 | 4 | 4 |
| 2C | Organized Pitch | 16 | 6 | 6 dupes | 0 |
| 2D | Resume | 20 | 6 | 14 | 2 |
| 2E | Locked_Portfolio | 1 | 1 | 0 | 0 |
| 2F | AI Jobs Applied | ~56 | 41 | 24 | 2 |
| 2G | Hedge Jobs Applied | 34 | 16 | 20 | 1 |
| 2H | Job Listings | 6 | 5 | 1 | 0 |

## Merges Created

Files where overlapping content was consolidated into one clean document:

| Merged File | Sources | Location |
|-------------|---------|----------|
| `claude_best_practices.docx` | Claude BorisCherny Best Practices + Claude Commands | engineering/ai_and_llm/ |
| `vibe_coding.docx` | Cursor Session + Every Live Vibe Coding | engineering/ai_and_llm/ |
| `my_background.docx` | About Questions + What I have Built | career/narrative/ |
| `why_ai_and_pitch.docx` | Pitch + Why I want to get into AI + What I have Built | career/narrative/ |
| `recruiter_playbook.docx` | Recruiter Interviews + Pitch Q&A sections | career/narrative/ |
| `ai_for_trading.docx` | AI_ML topics + Technical Questions | trading/research/ |
| `walleye_interview_prep.docx` | Interview 1 + Pitch (Walleye-specific) | career/interview_prep/walleye/ |
| `capstone_interview_prep.docx` | 6 Capstone files (Brian call, projects, pitch, systems, skills, why AI) | career/interview_prep/capstone/ |

## Cross-Filed Documents

Files copied to multiple locations because content spans domains:

| File | Locations |
|------|-----------|
| `final_trading_qa.docx` | trading/strategy/ + career/narrative/ |
| `scoring_logic_math.docx` | trading/research/ + learning/ml_and_quant/ |
| `ml_stats_definitions.docx` | learning/ml_and_quant/ + learning/trading_and_finance/ |
| `ai_for_trading.docx` | trading/research/ + learning/ai/ |
| `ml_finds_patterns_in_markets.docx` | learning/ai/ + trading/research/ |
| `to_increase_the_curriculum.docx` | learning/ai/ + learning/ml_and_quant/ |
| `options_theory.docx` | career/interview_prep/walleye/ + learning/trading_and_finance/ |
| `policy_mapping_vs_forecasting_memo.docx` | career/interview_prep/agentsmyth/ + trading/strategy/ |
| `morning_report_project_spec.docx` | career/interview_prep/browserbase/ + engineering/projects/browserbase/ |

## Key Decisions Made During Execution

1. **Files stay as .docx** — not converted to .txt. The indexer will need updating to read .docx (or we extract .txt versions for indexing).
2. **`ALL_FILES/` on Desktop** — not inside `profile/documents/`. Keeps organized docs separate from the pipeline code. Config update needed to point indexer here.
3. **`old_*_docs/` folders** — archived originals live inside each destination folder, not in a separate archive. Easy to trace where things came from.
4. **Cross-filing over consolidation** — when content spans domains, we copy to both locations rather than forcing it into one place. The search system handles dedup.
5. **BrowserBase: 40+ files → 14 active** — massive interview prep iteration chain traced and collapsed to definitive versions only. 21 superseded iterations archived.
6. **Capstone/Hedge Jobs dupes confirmed** — byte-for-byte identical files across Organized Pitch and Hedge Jobs Applied (same sizes, same timestamps).

## What's NOT Done Yet

- **Phase 3: Index & Verify** — Need to bridge .docx files to the indexer (which expects .txt), run `index_all_documents()`, test searches, update `profile.json`
- **Phase 4: Filing Agent** — Lightweight CLI tool to suggest placement for new docs
- **Repo clones** — `engineering/projects/` folders created for NGE, Morning Report, Trading Strategy, ImportantDigest but repos not yet cloned into them

## Archive Policy

- All originals remain in `Desktop/all progress/` untouched (backup)
- Archived copies in `old_*_docs/` folders within `ALL_FILES/` (traceable)
- Nothing was deleted at any point

---

# Pipeline Development — Build Log

## Phase 1A: Profile + Relevance Scoring
- `profile.json` — 4-domain structured profile (engineering, trading, career, learning)
- `profile_manager.py` — load/validate profile, vector store, chunking, semantic search
- `relevance_scorer.py` — fast domain filter + vector search + Haiku scoring (Call 2)
- `vector_store.py` — OpenAI text-embedding-3-small (1536-dim), numpy cosine similarity
- Two-call separation: raw content never shares context with profile data

## Step 2: Input System Redesign
- `input_scanner.py` — scan `input/` folder, dispatch by extension (.txt, .md, .html, .docx), dedup via URL hash
- `markdown_reader.py`, `html_reader.py` — extract URLs from markdown and HTML bookmark files
- CLI flags: `--url`, `--text`, `--file`, `--dry-run`

## Step 3: OpenAI Embeddings Upgrade
- Replaced feature hashing (384-dim, all distances 0.6+) with OpenAI text-embedding-3-small (1536-dim)
- 757 chunks indexed from ALL_FILES documents
- Search quality: "vol arb options pricing" → top hit dist=0.38

## Phase 1B: Data Layer (SQLite + FTS5)
- `database.py` — SQLite + FTS5 full-text index, WAL mode, upsert on url_hash
- `file_watcher.py` — SHA-256 hash-based incremental indexing
- 8 items in DB (6 imported + 1 failed extraction + 1 real RAG article)

## Phase 2A: CLI Search & List
- `--search "query"` — FTS5 full-text search with `--limit`
- `--list` — filtered listing with `--min-score`, `--domain`, `--priority`, `--since`, `--until`
- `--stats` — DB summary (count, score distribution, cost totals)

## Phase 2B: FastAPI REST API
- Full REST API at `127.0.0.1:8000` with Swagger UI at `/docs`
- Endpoints: search, list, get, delete, stats, process
- `POST /api/process` runs full pipeline (extract → summarize → score → connections → save)
- CORS enabled, 24 tests

## Phase 2C: Connection Analysis + Simplified Output
- `analyze_connections()` — Call 3 (Haiku): maps content to active projects + trend signals
- 3 outputs per item: per-item .md, digest_log.md (appending), DB entry
- "## How This Could Help" section in markdown with project connections + trend signal

## Robustness Audit
- 29 issues found across all layers, critical/medium fixes applied
- Per-item try/except in pipeline loop — one bad URL no longer crashes batch
- UTF-8 error handling, JSON corruption recovery, embedding API retry with backoff
- URL tracking param normalization (`?s=20` stripped before hashing)

## Error Digest Log (Latest)
- `append_to_error_log()` — persistent markdown log at `output/error_log.md`
- Logs: URL, timestamp, content type, error class name, source file, full error message
- Mirrors `append_to_digest_log()` pattern — create on first use, append thereafter
- Wired into both CLI pipeline (main.py except block) and API (`/api/process` returns 500)
- 276 total tests passing

## Current Test Count: 276

| Test File | Tests |
|-----------|-------|
| test_api.py | 24 |
| test_classifier.py | 12 |
| test_cost_tracker.py | 12 |
| test_database.py | 40 |
| test_dossier.py | 12 |
| test_favorites_reader.py | 6 |
| test_file_watcher.py | 19 |
| test_html_reader.py | 9 |
| test_input_scanner.py | 19 |
| test_main.py | 23 |
| test_markdown_reader.py | 11 |
| test_profile_manager.py | 15 |
| test_relevance_scorer.py | 9 |
| test_summarizer.py | 5 |
| test_tweet_extractor.py | 23 |
| test_word_reader.py | 6 |

## What's NOT Built Yet
- Phase 3: Web UI
