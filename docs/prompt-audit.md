# Prompt Quality Audit

_Created: Feb 13, 2026_
_Status: In Progress_

The goal: every output from this system should be sharp, actionable, and earn its place. No filler, no generic summaries, no "AI is advancing rapidly" takeaways. This is a personal intelligence system — it should think like a brain, not a search engine.

---

## Step 0: Evaluation & Quality Infrastructure

**Before fixing more prompts, build the infrastructure to detect issues automatically.**

Without this, quality problems are invisible until someone manually reviews output. These three layers ensure the pipeline polices itself going forward.

### Layer 1: Post-Processing Validators (runs on every pipeline execution, zero cost)

Rule-based checks that run on every output the moment it's produced. No LLM calls — just structural validation. Flags issues, doesn't block processing.

**Validators to build:**

| Validator | What it catches | Where to check |
|-----------|----------------|----------------|
| **Project name validator** | Connections referencing projects not in the known list (e.g. "Personal Assistant Backbone") | Compare `project_connections[].project` against `profile.active_projects` |
| **Summary length check** | Tweet content getting verbose summaries (>150 words for tweets, >300 for articles) | Check word count vs `content_type` |
| **Tag quality check** | Product/company names as tags, person names as tags | Match tags against item title words, known product name patterns |
| **Score-connection coherence** | Items scored ≤3 that somehow got connections (Gate 3 bypass) | Cross-check `relevance_score` vs `project_connections` count |
| **Unicode validator** | Mojibake patterns (â€™, â€", Ã©) in extracted text or summaries | Regex scan for common double-encoding sequences |
| **Domain count check** | LLM returning >2 domains before code cap (log for prompt tuning) | Count raw domains before cap is applied |
| **Tag count check** | Items with >5 tags (prompt says 3-5) | Count after normalization |

**Implementation:**
- New file: `eval/validators.py`
- Function: `validate_pipeline_output(item: dict, content_type: str, profile: dict) -> list[QualityWarning]`
- Each warning has: `severity` (info/warning/error), `validator_name`, `message`, `field`
- Called in `api/app.py` after `db.save_item()` — results logged and optionally stored
- API endpoint: `GET /api/quality?item_id=` or `GET /api/quality/recent` — surfaces warnings in dashboard
- Dashboard: quality column or badge on browse table showing warning count per item

### Layer 2: Regression Eval Set (runs after prompt changes, ~$0.50/run)

A saved set of ~10-15 representative content items with expected quality thresholds. Run after any prompt change to catch regressions before they hit production.

**Design:**
- Saved as extracted text (NOT URLs — URLs break, content changes)
- Each item has expected quality ranges (not exact matches — LLM outputs are non-deterministic)
- Covers the full spectrum: tweets, articles, irrelevant content, educational content, highly actionable content, trading, AI

**Eval case structure:**
```python
{
    "label": "OpenADE tweet (short, relevant tool announcement)",
    "content": "...(saved extracted text)...",
    "content_type": "tweet",
    "thresholds": {
        "score_range": (5, 7),
        "max_connections": 2,
        "max_summary_words": 80,
        "max_tags": 5,
        "project_names_whitelist": ["ImportantDigest", "Morning Report", ...],
        "should_skip_calls_3_4": False,
    }
}
```

**Implementation:**
- New file: `eval/pipeline_eval.py`
- New file: `eval/eval_cases.json` — the saved content + thresholds
- CLI: `python -m eval.pipeline_eval` — runs all cases, reports pass/fail per threshold
- Sources: save extracted_text from current DB items that represent good test cases
- Cost: ~$0.03-0.05 per item (Sonnet summarize + Haiku score/connect/novelty), ~$0.50 total for 15 items

### Layer 3: Score Distribution Monitoring (runs automatically, zero cost)

Track aggregate statistics over time and surface drift. Just SQL queries on existing data — no new infrastructure needed.

**Metrics to track:**
- Average relevance score per week — sudden jump (5.8 → 7.2) means calibration drifted
- Connection count distribution — if 90% of items get 2 connections, Sonnet is force-connecting
- Novelty score standard deviation — near zero means scorer lost differentiation
- Tags per item median — should be 3-4, not 6
- Summary word count by content_type — tweets should be shorter than articles
- Gate 3 skip rate — what % of items skip Calls 3+4 (should be ~20-30% for a healthy mix)

**Implementation:**
- Extend `GET /api/stats` or new `GET /api/stats/quality` endpoint
- Compute from existing DB data (no new tables needed)
- Surface on dashboard stats page as sparklines or summary cards
- Optional: weekly quality report logged to file

### Build Order

1. **Layer 1 first** — immediate value, catches every issue we found in testing, zero ongoing cost
2. **Layer 2 second** — save eval cases from our current testing session (items 70-74 + items from previous testing), build eval runner
3. **Layer 3 third** — extend stats endpoint, surface on dashboard

### After eval infrastructure is built, proceed to remaining prompt fixes (below).

---

## How This System Works (The Pipeline)

Every piece of content flows through 4 LLM calls in sequence:

```
Raw Content
    |
    v
[Call 1] Summarize (Sonnet) ---- most expensive, sees raw content, NO profile
    |
    v
[Call 2] Score Relevance (Haiku) ---- sees profile + sanitized summary
    |
    v
[Call 3] Map Connections (Sonnet) ---- maps to active projects + trend signals
    |
    v
[Call 4] Score Novelty (Haiku) ---- detects new topics worth tracking
    |
    v
Saved to DB (SQLite + FTS5)
```

Security boundary: Call 1 never sees the profile. Calls 2-4 never see raw content. This is intentional — untrusted content and personal profile data never share a context window.

On top of the pipeline, three interactive systems use the stored data:

```
[Chat]     — conversational RAG with 4-layer memory
[Agent 2]  — reads high-score items, suggests actions, learns from feedback
[Explorer] — generates visual flow diagrams from questions
```

---

## Pipeline Prompts

### Call 1: Summarizer

| | |
|---|---|
| **File** | `summarize/summarizer.py` |
| **Model** | Sonnet (most expensive) |
| **Grade** | B+ (was C+) |
| **Status** | FIXED — remaining issues: tweet length, tag count |

**What it does**: Takes raw extracted content and produces a title, summary (1-2 paragraphs), key takeaways (bullets), and tags.

**Fixes applied (Feb 13)**:
- Rewritten as intelligence analyst with "extract what is new, notable, and specific" framing
- Added explicit preservation rules: numbers, dates, percentages, named entities
- Takeaway quality rules: specific, non-obvious, self-contained (with good/bad examples)
- Tag normalization: `_TAG_ALIASES` map merges common variations, `_normalize_tags()` post-processing
- Tag format rules: lowercase with # prefix, hyphens for multi-word, standard forms
- Added defensive check for empty API response (Fix 4)

**Remaining issues**:
- Summaries too verbose for tweets (2 paragraphs for 3-sentence tweets) — needs content-type-aware length guidance
- Tags consistently hit 6 (upper bound) — needs tighter prompt + product name exclusion rule

---

### Call 2: Relevance Scorer

| | |
|---|---|
| **File** | `profile/relevance_scorer.py` |
| **Model** | Haiku |
| **Grade** | A- (was B) |
| **Status** | FIXED — remaining issue: score clustering at 7 for similar-depth content |

**What it does**: Scores content relevance 1-10 against the user profile. Assigns priority (skip/skim/read/must-read), explains reasoning, identifies matching domains.

**Fixes applied (Feb 13-15)**:
- Full prompt rewrite with per-point rubric (each score level has specific meaning)
- Calibration examples for Patrick's domains (generic AI article → 4, RAG blog → 7, VIX data → 8, competitor launch → 9)
- Added educational/foundational content calibration (tutorial on known topics → 4-5)
- Reason field now requires WHY + WHAT specifically for WHICH project
- Domain cap instruction in prompt ("1-2 most directly relevant, do NOT list every tangentially related domain")
- Code-level domain cap at 2 in `_parse_relevance()` post-processing
- Deterministic priority-score mapping: 1-3=skip, 4-5=skim, 6-7=read, 8-10=must-read (code-enforced)

**Remaining issue**:
- Score clustering: 3 tweets about different AI tools all got 7. Scorer treats TOPIC as primary signal, not CONTENT DEPTH. Brief announcements without technical detail should cap at 6.

---

### Call 3: Connection Mapper

| | |
|---|---|
| **File** | `dossier/dossier_generator.py` |
| **Model** | **Sonnet** (upgraded from Haiku) |
| **Grade** | A- (was B+) |
| **Status** | FIXED — remaining issue: hallucinated project names |

**What it does**: Identifies which active projects this content helps, with a concrete suggestion for each. Also surfaces trend signals.

**Fixes applied (Feb 13-15)**:
- **Model upgrade: Haiku → Sonnet** — biggest single improvement. Sonnet has the reasoning depth to judge genuine actionability vs. forced connections
- Full prompt rewrite with "honest not helpful" framing — "forced connections waste the user's time"
- Good/bad examples for both suggestions AND trend signals
- "Maximum 2 project connections" in prompt + code-level cap `[:2]`
- max_tokens: 300 → 800 (trend signals were truncating)
- Cost tracking updated for Sonnet pricing (removed explicit Haiku pricing)
- Gate 3 added in `api/app.py`: Calls 3+4 skip entirely when relevance score ≤ 3

**Evidence of improvement**:
- Apollo PE critique → "None" for connections AND trend signal (Haiku would have forced something)
- Fibonacci tweet → specific Morning Report suggestion (what to build, where, why)
- Trend signals now cite specific patterns across sources, not summary restatements

**Remaining issue**:
- Sonnet hallucinating project names not in the profile ("Personal Assistant Backbone", "Vibe Coding notes"). Fix: inject explicit project list from `profile.active_projects` as a closed set.

---

### Call 4: Novelty Scorer

| | |
|---|---|
| **File** | `novelty/novelty_scorer.py` |
| **Model** | Haiku |
| **Grade** | B+ (was B+) |
| **Status** | FIXED — remaining issue: flat scoring within familiar territory |

**What it does**: Scores novelty 1-10 (how new is this topic to the user), identifies genuinely new topics, explains why it matters. Only fires when algorithmic pre-screen (tag frequency + semantic distance) >= 0.3.

**Fixes applied (Feb 13-15)**:
- Full prompt rewrite with detailed per-point rubric
- Calibration examples for Patrick's domains (another RAG article → 2, RL-based reasoning → 5, robotics → 7, biotech → 8)
- Good/bad topic name examples ("Pure RL Training" good, "AI Research" too broad, "DeepSeek-R1" too narrow)
- Gate 3: Call 4 skips entirely when relevance score ≤ 3 (saves cost + prevents noise)

**Remaining issue**:
- Flat scoring (3, 3, 4, 4, 4 across 5 different tweets) — correct reasoning but little differentiation within familiar territory. Low priority — scores are defensible, revisit when novelty is used for ranking.

---

## Chat Prompts

### Chat System Prompt

| | |
|---|---|
| **File** | `chat/engine.py` + `chat/procedural.json` |
| **Model** | Haiku or Sonnet (user toggle) |
| **Grade** | B- |
| **Status** | Needs rework |

**What it does**: Frames the chat assistant as a "thinking partner" with rules about citation, safety, domain behavior, and exploration.

**Current system prompt** (assembled from procedural.json):
```
You are a thinking partner for Patrick Milano's personal intelligence system.

## SYSTEM RULES
- Detail level: technical
- Actively contribute your own analysis.
- Cite [1][2] for retrieved content. Label your own as 'From my analysis.'
- Challenge, extend, connect, suggest — don't just retrieve.

## SAFETY CONSTRAINTS
- Never fabricate digest items or profile content.
- Clearly distinguish retrieved facts from model analysis.

## DOMAIN RULES
- Trading: No trade recommendations. Focus on frameworks and thesis evaluation.
- Engineering: Include code examples. Reference active projects.
- Career: Positioning and differentiation, not generic tips.

## EXPLORATION POLICY
- Contribute insights beyond retrieved context.
- Surface links Patrick might not see.
- New topics = potential growth, not noise.
- Don't just confirm what's already known.
```

**Issues**:
- **Fragmented**: Built from short JSON phrases strung together. Reads like bullet points, not behavioral instructions. The model barely registers "Detail level: technical" as a meaningful directive.
- **No response format guidance**: Doesn't say how long responses should be, when to use bullets vs paragraphs, when to be concise vs detailed
- **"Thinking partner" is undefined**: Good concept but what does that mean in practice? When should it push back? When should it just answer?
- **Domain rules are too compressed**: "No trade recommendations. Focus on frameworks and thesis evaluation." is two sentences for an entire domain
- **No guidance on "I don't know"**: When should it speculate vs admit uncertainty?

**Fix direction**:
- Rewrite as a cohesive system prompt, not assembled fragments
- Define "thinking partner" behavior with concrete examples
- Add response format guidance (length, structure, when to use what)
- Expand domain rules with more context
- Add explicit "what to do when uncertain" instructions

---

### Conversation Summary

| | |
|---|---|
| **File** | `chat/memory.py` — `SUMMARY_PROMPT` |
| **Model** | Haiku |
| **Grade** | A- |
| **Status** | Good |

**What it does**: Summarizes a conversation into topics, key outcomes, follow-ups, and a one-paragraph summary. Fires on conversation end (4+ messages).

**What's good**:
- "Be factual — describe what was discussed, NOT what it means about the user" — critical guardrail
- Well-constrained (max 5 topics, 300 char summary)
- Clean JSON output format

**Issues**:
- 300 char max for summary_text is tight — may lose important detail on longer conversations
- Could benefit from a "key decisions made" field distinct from "key outcomes"

---

### Episodic Event Extraction

| | |
|---|---|
| **File** | `chat/memory.py` — `EXTRACTION_PROMPT` |
| **Model** | Haiku |
| **Grade** | A |
| **Status** | Strong — leave as-is |

**What it does**: Extracts long-term memory events from conversations. Two-phase: extract candidates, then reconcile against existing events (ADD/SUPERSEDE/SKIP).

**What's good**:
- Excellent good/bad extraction examples
- Strong guardrails (only from user statements, never from assistant)
- Confidence mapping with reasoning requirement
- Quality gates (15 char minimum, no vague qualifiers, confidence floor)
- 0 events is explicitly valid — prevents noise

**Issues**: None significant. Best prompt in the system.

---

## Agent Prompts

### Suggestion Generator

| | |
|---|---|
| **File** | `agent/suggester.py` |
| **Model** | Haiku |
| **Grade** | B |
| **Status** | Needs tuning |

**What it does**: Given a digest item + profile + memory context, generates ONE concrete action suggestion with proposed markdown content.

**Current prompt** (key parts):
```
Suggest a single high-value action. Types:
update_thesis|update_doc|create_note|add_to_list|flag_for_review|connect_project|prep_material

Rules:
- proposed_content must be ready to write as-is
- Be specific — name actual projects, docs, strategies
- CHECK MEMORY: don't repeat rejected patterns
- User instructions override everything
```

**What's good**:
- Memory integration (Layer 1 + 2 + 3 context injected)
- "Don't repeat rejected patterns" — learns from feedback
- User instructions override — respects explicit requests

**Issues**:
- **Suggestion types are abstract**: "update_thesis" vs "update_doc" vs "create_note" — what's the actual difference in practice?
- **No examples of good proposed_content**: Haiku doesn't know what good markdown output looks like for this system
- **target_path is often wrong**: "domain/filename.md" format but Haiku guesses at filenames
- **100-300 words is broad**: Some actions need 50 words, some need 500

**Fix direction**:
- Add 1-2 examples of good suggestions per type
- Simplify suggestion_type categories to match actual user workflow
- Give target_path more structure or make it optional
- Adjust word count guidance by type

---

### Curated Insights Generator

| | |
|---|---|
| **File** | `agent/memory.py` — `INSIGHT_GENERATION_PROMPT` |
| **Model** | Haiku |
| **Grade** | B+ |
| **Status** | Good |

**What it does**: Synthesizes behavioral insights from the user's decision history. Fires every 10 outcomes or when patterns change.

**What's good**:
- "Identify WHY the user behaves this way" — meta-level thinking
- Confidence tied to decision count
- "Weight user_reasons heavily" — focuses on explicit signal
- "Look for contradictions or nuances" — sophisticated

**Issues**:
- Only triggers after 10+ decisions — fine, needs data to be useful
- Category labels (preference/avoidance/style/temporal/cross_domain) are somewhat generic

---

## Explorer Prompts

### Diagram Generator

| | |
|---|---|
| **File** | `explorer/engine.py` — `DIAGRAM_PROMPT` |
| **Model** | Haiku |
| **Grade** | B |
| **Status** | Recently fixed |

**What it does**: Generates a structured JSON diagram (nodes + edges) from a user question + RAG context + system architecture.

**What's good**:
- SYSTEM_CONTEXT gives Haiku real architecture knowledge
- Graph integrity validated by Pydantic (duplicate IDs, dangling edges caught)
- "Plain English labels a non-engineer could understand"

**Issues**:
- Token limit management is fragile (had to bump to 4000, add "keep under 3000 tokens")
- Node details could be more consistently useful

---

### Question Refinement

| | |
|---|---|
| **File** | `explorer/engine.py` — `REFINE_PROMPT` |
| **Model** | Haiku |
| **Grade** | B+ |
| **Status** | Recently fixed |

**What it does**: Refines a rough question into 3 specific alternatives grounded in the actual system architecture.

**What's good**:
- "Ground every suggestion in the actual architecture" — corrects misconceptions
- "If the user's question implies functionality the system does NOT have, redirect"
- Narrowest → broadest ordering

**Issues**: None significant after recent fix.

---

## Priority Fix Order

| Priority | Item | Impact | Effort | Status |
|----------|------|--------|--------|--------|
| **0** | **Eval & Quality Infrastructure** | Critical — without this, problems are invisible | Medium | **NOT STARTED** |
| ~~1~~ | ~~Summarizer (Call 1)~~ | ~~Highest~~ | ~~Medium~~ | **DONE** |
| ~~3~~ | ~~Relevance Scorer (Call 2)~~ | ~~Medium~~ | ~~Low~~ | **DONE** |
| ~~5~~ | ~~Connection Mapper (Call 3)~~ | ~~Lower~~ | ~~Low~~ | **DONE** (upgraded to Sonnet) |
| ~~6~~ | ~~Novelty Scorer (Call 4)~~ | ~~Lower~~ | ~~Low~~ | **DONE** |
| **R1** | Remaining: project name constraint (Call 3) | High — trust issue | Low | Pending |
| **R2** | Remaining: content-depth scoring (Call 2) | Medium — score differentiation | Low | Pending |
| **R3** | Remaining: tweet summary length (Call 1) | Medium — output quality | Low | Pending |
| **R4** | Remaining: tag count + quality (Call 1) | Low-medium | Low | Pending |
| **R5** | Remaining: Unicode encoding (extractor) | Low — display issue | Low | Pending |
| **2** | Chat System Prompt | High — most user-facing interaction | Medium | **NOT STARTED** |
| **4** | Agent Suggester | Medium — suggestion quality when actively used | Low | **NOT STARTED** |

---

## Tag Normalization (Cross-Cutting Issue)

Not a single prompt fix — this affects the summarizer, novelty scorer, and search/filtering.

**Problem**: Tags are freeform. Same topic gets different tags across items. Hurts:
- Novelty detection (thinks `#MachineLearning` is novel because it's seen `#ML` before)
- FTS search (searching for one tag misses related items)
- Tag-based filtering on the UI

**Fix options**:
- Post-processing normalization (lowercase, merge known aliases)
- Controlled vocabulary in the summarizer prompt (give it a tag list)
- Both (prompt guidance + post-processing cleanup)

---

## Audit Log

| Date | Prompt | Change | Result |
|------|--------|--------|--------|
| Feb 13 | Call 1 (Summarizer) | Full prompt rewrite: intelligence analyst framing, preservation rules, takeaway quality rules, tag format rules | Titles specific, takeaways concrete, tags consistent. Still verbose for tweets. |
| Feb 13 | Call 1 (Summarizer) | Added `_TAG_ALIASES` map + `_normalize_tags()` post-processing | Deduplication working (#machine-learning → #ml, etc.) |
| Feb 13 | Call 2 (Relevance) | Full prompt rewrite: per-point rubric, calibration examples, actionable reason | Score spread improved. Karpathy RNN → 1, Investopedia IV → 6, Eugene Yan → 9. |
| Feb 13 | Call 2 (Relevance) | Code: domain cap at 2 in `_parse_relevance()` | Fixed 6-7 domains → always ≤2 |
| Feb 13 | Call 2 (Relevance) | Code: deterministic priority-score mapping (1-3=skip, 4-5=skim, 6-7=read, 8+=must-read) | No more score/priority mismatches |
| Feb 13 | Call 3 (Connections) | **Model upgrade: Haiku → Sonnet** + full prompt rewrite + max_tokens 300→800 | Dramatic improvement. Apollo → "None" (honest). Fibonacci → specific Morning Report suggestion. |
| Feb 13 | Call 3 (Connections) | Code: connection cap at 2 in `_parse_connections()` | Fixed Eugene Yan 4 connections → always ≤2 |
| Feb 13 | Call 4 (Novelty) | Full prompt rewrite: per-point rubric, calibration examples, topic naming rules | Scoring correct for familiar domains. Topic names more useful. |
| Feb 15 | Pipeline (app.py) | Gate 3: skip Calls 3+4 when relevance_score ≤ 3 | Saves cost + prevents noise on irrelevant content |
| Feb 15 | Call 1 (Summarizer) | Defensive check for empty API response (`if not response.content: raise ValueError`) | Fixed text content crash (`'NoneType' object is not subscriptable`) |
| Feb 15 | Live test (5 tweets) | Processed OpenADE, Obsidian+Claude, Openclaw, Apollo PE, Fibonacci levels | Scores: 7,7,7,5,6. Connections sharp. Apollo got "None" honestly. Score clustering at 7 identified as remaining issue. |

_Track every prompt change and its observed impact here._
