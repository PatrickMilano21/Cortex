# Memory Architecture — Design Patterns (from news-digest-engine)

> Source: https://github.com/PatrickMilano21/news-digest-engine/MEMORY_DESIGN.md
> These patterns define the memory system for Agent 2 (Implementation Agent).

## Design Principles

1. **Search Over Injection** — Don't stuff context with everything. Agent searches for what's relevant.
2. **Filter Before Fetching** — Use lightweight search first, expand only what matters. 10x token savings.
3. **Progressive Disclosure** — 3 layers: snippets -> timeline -> full detail. Agent controls depth.
4. **Persistence Over Session** — Important information survives in DB/files, not just conversation history.
5. **Hybrid Over Pure** — Combine tag-based (exact) + semantic (meaning) search for best results.
6. **Compute Once, Query Fast** — Pre-aggregate patterns into profiles. Raw data stays for audit, profiles serve queries.

## Storage Architecture (3 Layers)

```
Layer 1: Raw Events (Database)
  - suggestion_outcomes table
  - Every accept/reject with full context
  - Append-only, never delete (audit trail)
  - Cheap to store, expensive to query in bulk
  - Source of truth for all derived data

Layer 2: Computed Profiles (Database)
  - user_preference_profiles table
  - Aggregated patterns from Layer 1
  - Source affinities, tag patterns, trend signals
  - Pre-computed = fast retrieval, low tokens
  - Updated incrementally on each outcome

Layer 3: Curated Insights (Markdown)
  - Agent-written generalizations
  - Cross-user patterns (anonymized)
  - "Users who reject X tend to also reject Y"
  - Human-reviewable, version-controlled
```

## Database Schema

### suggestion_outcomes (Layer 1 - Raw Events)

```sql
CREATE TABLE suggestion_outcomes (
    outcome_id INTEGER PRIMARY KEY,
    suggestion_id INTEGER NOT NULL,
    user_id TEXT NOT NULL,

    -- What was suggested
    suggestion_type TEXT NOT NULL,  -- 'add_topic', 'remove_topic', 'boost_source', 'reduce_source'
    suggestion_value TEXT NOT NULL, -- The TARGET (topic name or source name)

    -- What happened
    outcome TEXT NOT NULL,          -- 'accepted', 'rejected', 'expired', 'superseded'
    user_reason TEXT,               -- Optional: why user accepted/rejected

    -- Context snapshot (for learning)
    config_before TEXT,             -- JSON: config state when suggested
    config_after TEXT,              -- JSON: config state after (if accepted)
    evidence_summary TEXT,          -- JSON: [{url, title, feedback, reason_tag, item_id?}]

    -- Metadata
    created_at TEXT NOT NULL,
    decided_at TEXT,

    FOREIGN KEY (suggestion_id) REFERENCES config_suggestions(suggestion_id)
);

CREATE INDEX idx_outcomes_user ON suggestion_outcomes(user_id);
CREATE INDEX idx_outcomes_type ON suggestion_outcomes(suggestion_type, outcome);
CREATE INDEX idx_outcomes_date ON suggestion_outcomes(created_at);
```

### user_preference_profiles (Layer 2 - Computed)

```sql
CREATE TABLE user_preference_profiles (
    profile_id INTEGER PRIMARY KEY,
    user_id TEXT NOT NULL UNIQUE,

    acceptance_stats TEXT NOT NULL,  -- JSON: {type: {accepted, rejected, rate}}
    patterns TEXT NOT NULL,          -- JSON: {pattern_name: bool/value}
    trends TEXT,                     -- JSON: {engagement, stability, velocity}

    total_outcomes INTEGER DEFAULT 0,
    last_outcome_at TEXT,
    computed_at TEXT NOT NULL
);
```

## Retrieval Pattern (3-Layer)

All three layers consolidated into a single tool: `get_suggestion_outcomes(user_id, layer, query)`

### Layer 1: SEARCH (~50 tokens/result)
- Compact snippets: `"reduce_source: theverge -> rejected"`
- Agent sees list, decides which to explore

### Layer 2: TIMELINE (~200 tokens/result)
- Context around decisions, config state changes
- Surrounding suggestions for pattern context

### Layer 3: DETAIL (~500 tokens/result)
- Complete picture: user_reason, full evidence, config before/after
- Only fetched for critical items needing deep reasoning

### Token Savings

```
Naive: 20 outcomes x 500 tokens = 10,000 tokens
3-Layer: Layer 1 (1,000) + Layer 2 (1,000) + Layer 3 (500) = 2,500 tokens
Savings: 75%
```

## Profile Evolution

### On Each Accept/Reject
1. Store raw outcome (Layer 1)
2. Update preference profile incrementally (Layer 2)
3. Check for pattern emergence -> agent writes to learned-patterns.md (Layer 3)

### Profile Structure

```json
{
  "acceptance_stats": {
    "add_topic": { "accepted": 8, "rejected": 2, "rate": 0.80, "confidence": "high" },
    "remove_topic": { "accepted": 1, "rejected": 5, "rate": 0.17, "confidence": "medium" },
    "boost_source": { "accepted": 4, "rejected": 3, "rate": 0.57, "confidence": "medium" },
    "reduce_source": { "accepted": 0, "rejected": 6, "rate": 0.00, "confidence": "high" }
  },
  "patterns": {
    "never_reduce_sources": true,
    "open_to_new_topics": true,
    "protective_of_existing_config": true,
    "prefers_additions_over_removals": true
  },
  "trends": {
    "engagement": "increasing",
    "preference_stability": "stable",
    "suggestion_velocity": "2.3/week"
  }
}
```

## Pre-Suggestion Memory Check

Before generating suggestions, agent queries memory to avoid repeating mistakes:

```
Agent considers: "reduce_source: theverge"
  -> get_user_profile() -> reduce_source rate = 0%
  -> search_outcomes({types: ["reduce_source"]}) -> 6 rejections, 0 acceptances
  -> Decision: Skip. Focus on topic additions instead.
```

## Compaction (Long-term Efficiency)

### When to Compact
- After N outcomes (e.g., 100 per user)
- On scheduled maintenance (weekly)
- When storage exceeds threshold

### Process
1. Ensure profile is fully up-to-date
2. Archive old outcomes (keep last 30 days full)
3. For archived: keep core fields (id, type, value, outcome, date), drop large context
4. Update profile with "compacted_through" marker

### Result
```
Before: 150 rows x ~500 tokens = 75,000 tokens
After:  25 recent (12,500) + 125 archived (6,250) + profile (500) = 19,250 tokens
Savings: 74%
```

## Search Strategy (Phased)

### Phase 1: Tag-Based (MVP)
- SQL queries by type, outcome, date range
- Sufficient for single-user MVP

### Phase 2: Hybrid Search
- `final_score = (0.7 * semantic_score) + (0.3 * tag_score)`
- Embed: suggestion type+value, user reason, evidence summary
- Enables "find outcomes similar to this suggestion"

### Phase 3: Semantic with sqlite-vec
- Vector column on suggestion_outcomes
- Full semantic search over outcomes

## Key Takeaways for Agent 2

1. **3-layer storage** (raw events -> computed profiles -> curated insights) maps directly
   to Agent 2's needs: raw approve/reject events -> user preference model -> learned patterns
2. **Progressive retrieval** saves 75% tokens — agent fetches depth on demand
3. **Incremental profile updates** on each feedback event keeps the model fresh
4. **Compaction** handles long-term scaling without losing insights
5. **Hybrid search** (semantic + keyword) is the right balance for rich outcome data
