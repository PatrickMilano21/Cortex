# Agent 2: Implementation Agent — Design Document

> **Status**: Phase 1 (Backend) + Phase 2 (API, refactored) + Phase 3 (Web UI) complete.
> **Scope**: V1 — Suggestions + Execution
> **Location**: Same repo as ImportantDigest (`agent/` module)
> **References**: `docs/reference/nge-agent-design.md`, `docs/reference/nge-memory-design.md`

---

## 1. What Agent 2 Does

Agent 1 (ImportantDigest) answers: **"What matters and why?"**
Agent 2 answers: **"What should I do about it?"**

Agent 2 reads everything Agent 1 knows — every scored item, every connection, every trend signal — and proposes concrete actions. When approved, it executes: writing docs, updating notes, building knowledge artifacts in a staging area.

**Core loop (user-directed):**
```
User sends item to Agent 2 (from Browse or Upload, with optional instructions)
  → Idempotency gate: if pending suggestion exists, return it
  → Haiku generates suggestion with user instructions + profile + memory context
  → User reviews on /dashboard/agent (approve / reject / edit)
  → On approve → user clicks Execute → Agent 2 writes to staging folder
  → User moves from staging to ALL_FILES/ when ready
```

**Batch flow (scan):**
```
POST /api/agent/scan → finds unprocessed items (score >= 6)
  → Haiku generates suggestions for each item
  → Suggestions appear on /dashboard/agent for review
```

---

## 2. Architecture

### 2.1 System Overview

```
┌─────────────────────────────────────────────────────┐
│                   ImportantDigest                     │
│                                                       │
│  ┌─────────────┐    ┌──────────────┐                 │
│  │  Agent 1     │    │  Agent 2      │                │
│  │  (Pipeline)  │    │  (Actions)    │                │
│  │              │    │               │                │
│  │  ingest      │    │  scan         │                │
│  │  classify    │──→ │  suggest      │                │
│  │  extract     │    │  execute      │                │
│  │  summarize   │    │  learn        │                │
│  │  score       │    │               │                │
│  │  connect     │    └──────┬────────┘                │
│  │  novelty     │           │                         │
│  └──────┬───────┘           │                         │
│         │                   │                         │
│         ▼                   ▼                         │
│  ┌──────────────────────────────────┐                │
│  │         SQLite Database           │                │
│  │  digest_items | agent_suggestions │                │
│  │  topic_suggestions | agent_outcomes│               │
│  └──────────────────────────────────┘                │
│         │                   │                         │
│         ▼                   ▼                         │
│  ┌──────────────────────────────────┐                │
│  │         FastAPI (extended)        │                │
│  │  /api/items  |  /api/agent/*      │                │
│  └──────────────────────────────────┘                │
│         │                   │                         │
│         ▼                   ▼                         │
│  ┌──────────────────────────────────┐                │
│  │      Next.js Dashboard            │                │
│  │  Browse | Upload | Agent Queue    │                │
│  └──────────────────────────────────┘                │
└─────────────────────────────────────────────────────┘
                              │
                              ▼
                 ┌─────────────────────┐
                 │   Desktop Staging    │
                 │   ~/Desktop/Staging/ │
                 │   trading/           │
                 │   engineering/       │
                 │   career/            │
                 │   learning/          │
                 └─────────────────────┘
```

### 2.2 Shared Infrastructure

Agent 2 lives in the same repo and shares:
- **SQLite database** — Agent 2 reads `digest_items`, writes to new `agent_*` tables
- **Profile system** — Same `profile.json` + vector store for context
- **FastAPI app** — New `/api/agent/*` endpoints alongside existing ones
- **Web dashboard** — New pages under `/dashboard/agent`
- **Cost tracker** — Shared budget tracking (separate cap for Agent 2)

### 2.3 Module Structure

```
ImportantDigest/
├── agent/                      # NEW — Agent 2 module
│   ├── __init__.py
│   ├── scanner.py              # Scan digest DB for unprocessed high-score items
│   ├── suggester.py            # Generate suggestions via Haiku
│   ├── executor.py             # Execute approved suggestions (write files)
│   ├── memory.py               # 3-layer memory (outcomes → profiles → patterns)
│   └── prompts.py              # System prompts and suggestion templates
├── agent_api.py                # NEW — FastAPI router for /api/agent/* endpoints
├── agent/
│   └── ...
├── api/
│   └── app.py                  # Extended to mount agent_api router
├── web/
│   └── app/dashboard/
│       └── agent/              # NEW — Agent queue page
│           └── page.tsx
└── data/
    └── database.py             # Extended with agent_* tables
```

---

## 3. Data Model

### 3.1 New Tables (extend existing SQLite)

```sql
-- Suggestions generated by Agent 2
CREATE TABLE agent_suggestions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,

    -- Link to source item
    digest_item_id INTEGER NOT NULL,

    -- What is being suggested
    suggestion_type TEXT NOT NULL,    -- 'update_doc', 'create_note', 'add_to_list',
                                     -- 'update_thesis', 'flag_for_review', 'connect_project'
    domain TEXT NOT NULL,             -- 'trading', 'engineering', 'career', 'learning'
    title TEXT NOT NULL,              -- Short action title shown in queue
    description TEXT NOT NULL,        -- Full description of proposed action
    proposed_content TEXT,            -- Draft content to be written/appended
    target_path TEXT,                 -- Relative path in staging folder (e.g., "trading/ai-capex-thesis.md")

    -- Evidence and reasoning
    evidence TEXT NOT NULL,           -- JSON: why this suggestion was made
    confidence TEXT NOT NULL,         -- 'high', 'medium', 'low'

    -- Status
    status TEXT NOT NULL DEFAULT 'pending',  -- 'pending', 'approved', 'rejected', 'executed', 'failed'
    user_reason TEXT,                 -- User's reason for reject (optional)
    user_instructions TEXT DEFAULT '',-- Optional instructions from user when sending to agent

    -- Metadata
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    decided_at TEXT,
    executed_at TEXT,

    -- Cost
    input_tokens INTEGER DEFAULT 0,
    output_tokens INTEGER DEFAULT 0,
    cost_usd REAL DEFAULT 0.0,

    FOREIGN KEY (digest_item_id) REFERENCES digest_items(id)
);

CREATE INDEX idx_suggestions_status ON agent_suggestions(status);
CREATE INDEX idx_suggestions_domain ON agent_suggestions(domain);
CREATE INDEX idx_suggestions_created ON agent_suggestions(created_at);

-- Outcome history for learning (Layer 1 - Raw Events)
CREATE TABLE agent_outcomes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    suggestion_id INTEGER NOT NULL,

    outcome TEXT NOT NULL,            -- 'approved', 'rejected', 'edited_then_approved'
    user_reason TEXT,                 -- Why they approved/rejected

    -- Snapshot for learning
    suggestion_type TEXT NOT NULL,
    domain TEXT NOT NULL,
    confidence TEXT NOT NULL,

    created_at TEXT NOT NULL DEFAULT (datetime('now')),

    FOREIGN KEY (suggestion_id) REFERENCES agent_suggestions(id)
);

-- Computed preference profile (Layer 2 - Computed)
CREATE TABLE agent_preference_profile (
    id INTEGER PRIMARY KEY CHECK (id = 1),  -- Single row (single user)

    acceptance_stats TEXT NOT NULL,    -- JSON: {type: {accepted, rejected, rate, confidence}}
    domain_stats TEXT NOT NULL,        -- JSON: {domain: {accepted, rejected, rate}}
    patterns TEXT NOT NULL,            -- JSON: learned patterns (e.g., never_reduce, prefers_additions)

    total_outcomes INTEGER DEFAULT 0,
    last_outcome_at TEXT,
    computed_at TEXT NOT NULL DEFAULT (datetime('now'))
);
```

### 3.2 Suggestion Types

| Type | Domain(s) | Example Action |
|------|-----------|---------------|
| `update_thesis` | trading | "Add MSFT earnings data to AI Capex thesis" |
| `update_doc` | any | "Append this pattern to your RAG notes" |
| `create_note` | any | "Create a new note on emergent topic X" |
| `add_to_list` | trading | "Add PLTR to your watchlist with reasoning" |
| `flag_for_review` | any | "This contradicts your current thesis — review" |
| `connect_project` | engineering | "This API could help your Morning Report project" |
| `prep_material` | career | "Add this system design pattern to FDE prep" |

---

## 4. Agent Loop

### 4.1 Scanner (`agent/scanner.py`)

Runs on demand (triggered via API or dashboard button). Finds digest items that Agent 2 hasn't processed yet.

```python
def scan_for_new_items(db) -> list[dict]:
    """Find high-score items not yet processed by Agent 2."""
    return db.execute("""
        SELECT di.* FROM digest_items di
        LEFT JOIN agent_suggestions ag ON di.id = ag.digest_item_id
        WHERE ag.id IS NULL
          AND di.relevance_score >= 6
        ORDER BY di.created_at DESC
        LIMIT 20
    """)
```

**Threshold**: Only items with `relevance_score >= 6` enter Agent 2's queue. Lower-scored items were already filtered by Agent 1 as less relevant.

### 4.2 Suggester (`agent/suggester.py`)

For each unprocessed item, calls Haiku to generate suggestion(s).

**Input to Haiku:**
- Item summary + key takeaways + tags (from Agent 1)
- Connection analysis (which projects it relates to, trend signals)
- User profile summary (~500 tokens from profile.json)
- Recent suggestion outcomes (what user has approved/rejected lately)
- Preference profile patterns (learned from Layer 2)

**Prompt structure:**
```
You are an implementation analyst for a personal knowledge system.

Given this intelligence item and the user's profile, suggest ONE concrete action
the user should take. Be specific — name the file to update, the section to add to,
or the note to create.

<item>
{title, summary, key_takeaways, tags, relevance_score, connections}
</item>

<profile>
{profile_summary — domains, active_projects, strategies, learning_focus}
</profile>

<recent_patterns>
{acceptance_stats, learned_patterns from preference_profile}
</recent_patterns>

Respond with JSON:
{
  "suggestion_type": "update_doc|create_note|add_to_list|update_thesis|flag_for_review|connect_project|prep_material",
  "domain": "trading|engineering|career|learning",
  "title": "Short action title (< 80 chars)",
  "description": "What to do and why (2-3 sentences)",
  "proposed_content": "The actual markdown content to write/append",
  "target_path": "domain/filename.md",
  "confidence": "high|medium|low",
  "evidence": "Why this action is warranted based on the item + profile"
}

Rules:
- ONE suggestion per item (the highest-value action)
- proposed_content should be ready to write as-is
- target_path is relative to the staging folder
- If the item doesn't warrant any action, respond with {"skip": true, "reason": "..."}
- Reference specific parts of the user's profile to justify the suggestion
```

**Security**: Same two-call separation principle. The item summary (sanitized by Agent 1) is used, not raw extracted content. Profile data only sees Agent 1's processed output.

**Cost**: ~$0.001/suggestion (Haiku). With 20-item batches, ~$0.02/scan.

### 4.3 Executor (`agent/executor.py`)

When user approves a suggestion, the executor writes to the staging folder.

```python
STAGING_ROOT = Path.home() / "Desktop" / "Agent2_Staging"

def execute_suggestion(suggestion: dict) -> dict:
    """Write approved suggestion to staging folder."""
    target = STAGING_ROOT / suggestion["target_path"]
    target.parent.mkdir(parents=True, exist_ok=True)

    if target.exists():
        # Append to existing file with separator
        with open(target, "a", encoding="utf-8") as f:
            f.write(f"\n\n---\n_Added {datetime.now().strftime('%Y-%m-%d')} "
                    f"from: {suggestion['source_title']}_\n\n")
            f.write(suggestion["proposed_content"])
    else:
        # Create new file with header
        with open(target, "w", encoding="utf-8") as f:
            f.write(f"# {suggestion['title']}\n\n")
            f.write(f"_Created {datetime.now().strftime('%Y-%m-%d')}_\n\n")
            f.write(suggestion["proposed_content"])

    return {"status": "executed", "path": str(target)}
```

**Staging folder structure:**
```
~/Desktop/Agent2_Staging/
├── trading/
│   ├── ai-capex-thesis.md          # Running thesis updates
│   ├── watchlist-additions.md       # New tickers with reasoning
│   └── vol-arb-patterns.md          # Pattern observations
├── engineering/
│   ├── project-ideas.md             # Connections to active projects
│   ├── tools-and-patterns.md        # Useful patterns/APIs discovered
│   └── importantdigest-ideas.md     # Meta: improvements to this system
├── career/
│   ├── fde-prep.md                  # Interview prep material
│   └── role-insights.md             # Industry/role observations
└── learning/
    ├── ai-agents.md                 # Agent architecture learnings
    ├── rag-patterns.md              # RAG/retrieval learnings
    └── new-topics.md                # Emerging topics to explore
```

### 4.4 Memory System (`agent/memory.py`)

Three layers following the reference architecture:

**Layer 1 — Raw Events** (`agent_outcomes` table):
- Every approve/reject with context
- Append-only audit trail
- Source of truth

**Layer 2 — Computed Profile** (`agent_preference_profile` table):
- Updated incrementally on each outcome
- Acceptance rates by type and domain
- Learned patterns (e.g., "prefers trading suggestions", "rejects create_note for career")

**Layer 3 — Curated Patterns** (future):
- Agent-written generalizations stored in staging folder
- "User never rejects trading thesis updates"
- V2 feature — not in v1

```python
def update_preference_profile(db, outcome: dict):
    """Incrementally update Layer 2 profile after each approve/reject."""
    profile = db.get_preference_profile()

    # Update acceptance stats
    stats = profile["acceptance_stats"]
    type_key = outcome["suggestion_type"]
    if type_key not in stats:
        stats[type_key] = {"accepted": 0, "rejected": 0, "rate": 0.0}

    if outcome["outcome"] == "approved":
        stats[type_key]["accepted"] += 1
    else:
        stats[type_key]["rejected"] += 1

    total = stats[type_key]["accepted"] + stats[type_key]["rejected"]
    stats[type_key]["rate"] = stats[type_key]["accepted"] / total
    stats[type_key]["confidence"] = "high" if total >= 10 else "medium" if total >= 5 else "low"

    # Same for domain stats
    # ...

    # Detect patterns
    patterns = detect_patterns(stats, profile["domain_stats"])

    db.update_preference_profile(stats, domain_stats, patterns)
```

---

## 5. API Endpoints

New router mounted at `/api/agent/` (10 endpoints):

| Method | Endpoint | Description |
|--------|----------|-------------|
| `POST` | `/api/agent/suggest` | User-directed: generate suggestion for a specific item (with optional instructions) |
| `POST` | `/api/agent/scan` | Batch: scan for unprocessed items → generate suggestions |
| `GET` | `/api/agent/suggestions` | List suggestions (filter: status, domain, limit) |
| `GET` | `/api/agent/suggestions/{id}` | Single suggestion detail |
| `POST` | `/api/agent/suggestions/{id}/approve` | Mark as approved (status only — does NOT write files) |
| `POST` | `/api/agent/suggestions/{id}/execute` | Write approved suggestion to staging folder |
| `POST` | `/api/agent/suggestions/{id}/reject` | Reject with optional reason (works on pending + approved) |
| `POST` | `/api/agent/suggestions/{id}/edit` | Edit proposed content before approving |
| `GET` | `/api/agent/history` | Execution history (approved + rejected) |
| `GET` | `/api/agent/profile` | Preference profile (acceptance stats, patterns) |

### Suggest Endpoint Detail (primary user-directed flow)

```
POST /api/agent/suggest
Body: { "item_id": 42, "instructions": "Focus on trading implications" }

Response (created):
{
  "status": "created",
  "suggestion": { "id": 1, "title": "...", "domain": "trading", ... },
  "existing": false
}

Response (idempotency gate — pending suggestion already exists):
{
  "status": "existing",
  "suggestion": { "id": 1, ... },
  "existing": true
}

Response (Haiku skipped):
{
  "status": "skipped",
  "skip_reason": "Haiku determined no action warranted for this item.",
  "suggestion": null
}
```

### Approve → Execute Flow (two-step)

```
# Step 1: Approve (status only)
POST /api/agent/suggestions/1/approve
Body (optional): { "reason": "Relevant to thesis" }
Response: { "status": "approved", "id": 1 }

# Step 2: Execute (write to staging)
POST /api/agent/suggestions/1/execute
Response: {
  "status": "executed",
  "staging_path": "~/Desktop/Agent2_Staging/trading/ai-capex-thesis.md",
  "action": "created 247 chars"
}
```

---

## 6. Web Dashboard (Complete)

### 6.1 Entry Points: "Send to Agent 2"

Users can send items to Agent 2 from two places:
- **Browse detail panel** — Bot icon button opens SendToAgentDialog
- **Upload success card** — "Send to Agent 2" button alongside "View in Browse"

Both open a dialog where the user can optionally provide instructions, then Haiku generates a suggestion.

### 6.2 Agent Page: `/dashboard/agent`

**Layout**: Status filter tabs + suggestion cards.

- **Tabs**: All / Pending / Approved / Executed / Rejected
- **Empty state**: Bot icon + instructions to send items from Browse or Upload
- **Suggestion cards** (`AgentSuggestionCard`): Full card per suggestion with:
  - Title, description, domain/type/confidence badges
  - Source item link, user instructions (if any)
  - Collapsible proposed content (with inline edit mode)
  - Target path, evidence
  - Status-aware action buttons:
    - **Pending**: Approve, Reject (with reason input), Edit
    - **Approved**: Execute, Reject (change mind)
    - **Executed**: Read-only (shows staging path + timestamp)
    - **Rejected**: Read-only (shows reason)

### 6.3 SendToAgentDialog (Reusable)

Dialog component used in both Browse and Upload:
- Textarea for optional instructions
- Calls `POST /api/agent/suggest`
- Shows 3 result states:
  - **Created**: Suggestion preview with "View in Agent" button
  - **Existing**: Pending suggestion already exists (idempotency gate)
  - **Skipped**: Haiku determined no action warranted

### 6.4 Sidebar Navigation

Agent tab added between Upload and Profile (Bot icon).

---

## 7. Guardrails

| Guardrail | Value | Rationale |
|-----------|-------|-----------|
| Max suggestions per scan | 20 | One per unprocessed item, batch capped |
| Min relevance score to scan | 6 | Only high-value items enter Agent 2 |
| Cost cap per scan | $0.05 | ~20 Haiku calls |
| Cost cap per day | $0.25 | Prevents runaway usage |
| No auto-execute | Always | Every action requires explicit approve |
| Staging folder only | Always | Agent 2 never writes to ALL_FILES/ directly |
| Skip if no action warranted | Yes | Haiku can respond with `{"skip": true}` |
| Cooldown per item | None (v1) | Each item gets exactly one suggestion |

---

## 8. Cost Model

| Operation | Model | Cost/call | Frequency |
|-----------|-------|-----------|-----------|
| Generate suggestion | Haiku 4.5 | ~$0.001 | Per unprocessed item |
| Full scan (20 items) | Haiku 4.5 | ~$0.02 | On demand |
| Execute (file write) | None | $0.00 | On approve |
| Profile update | None | $0.00 | On approve/reject |

**Total added cost**: ~$0.02/scan. With 2-3 scans/day, ~$0.05/day on top of Agent 1's processing costs.

---

## 9. Implementation Plan

### Phase 1: Data + Core Logic (Backend) — COMPLETE
1. Add `agent_suggestions`, `agent_outcomes`, `agent_preference_profile` tables to `data/database.py`
2. Build `agent/scanner.py` — query for unprocessed items
3. Build `agent/suggester.py` — Haiku suggestion generation
4. Build `agent/executor.py` — staging folder file writes
5. Build `agent/memory.py` — outcome tracking + profile updates
6. Tests for all of the above

### Phase 2: API Layer — COMPLETE (Refactored)
7. Build `agent_api.py` — FastAPI router with 10 endpoints
8. Mount router in `api/app.py`
9. API tests
10. **Refactored**: User-directed `/suggest` endpoint, separate approve/execute, idempotency gate, user instructions

### Phase 3: Web Dashboard — COMPLETE
11. Build `/dashboard/agent/page.tsx` — suggestion queue with status filter tabs
12. Build `AgentSuggestionCard` — status-aware action buttons, collapsible content, inline edit
13. Build `SendToAgentDialog` — reusable dialog for Browse + Upload entry points
14. Add "Send to Agent 2" buttons in item detail panel + upload success card
15. Add Agent tab to sidebar navigation
16. SWR hooks for all agent endpoints (6 hooks)
17. `dialog.tsx` shadcn/ui component

### Phase 4: Memory + Learning — COMPLETE (built during Phase 1-2)
18. Wire up preference profile updates on each outcome
19. Feed preference patterns into suggestion prompt
20. Pre-suggestion memory check (recent decisions + rejection hotspots)

---

## 10. Open Decisions (Deferred to Implementation)

- **Batch approve**: V2 — allow "approve all high-confidence" in one click
- **Auto-scan**: V2 — trigger scan automatically after Agent 1 processes new items
- **Sub-agents**: V2 — domain-specific prompt tuning (trading agent vs career agent)
- **Layer 3 memory**: V2 — agent writes learned patterns to curated insights file
- **Staging → ALL_FILES/ workflow**: V2 — button to move approved files to final location
- **MCP integration**: V2 — expose Agent 2 tools via MCP server
