# Config Advisor Agent — Design Patterns (from news-digest-engine)

> Source: https://github.com/PatrickMilano21/news-digest-engine/AGENT_DESIGN.md
> These patterns are the architectural blueprint for Agent 2 (Implementation Agent).

## Why an Agent (Not a Script)

- **Exploratory reasoning** discovers patterns rather than executing predetermined steps
- **Iterative refinement** generates suggestions, critiques them, and improves
- **Judgment calls** determine *what* to suggest, requiring genuine reasoning
- **Expandable design** supports growing capabilities over time
- **Learning capability** adapts based on user acceptance/rejection signals

## Execution Model

Agent operates **stateless** between invocations. Each call receives a user_id, queries
fresh database data (feedback, config, history), produces scoped suggestions, and writes
to user-specific tables. No cross-user data leakage by design.

## Core Tool Ecosystem

### Phase 1 Tools

**query_user_feedback(user_id)**
- Returns curated recent items with pre-computed patterns
- Intelligent server-side selection (stratified sampling, recency weighting, diversity)
- Stays within token budgets (~2000 tokens max)
- Includes like-rate statistics and patterns from reason tags

**query_user_config(user_id)**
- Merged configuration view: base config + user overrides + learning-loop adjustments
- ~500 tokens

**get_user_profile(user_id)**
- Acceptance statistics, learned patterns, historical trends
- Enables agent to understand what this user is likely to accept

**write_suggestion(user_id, suggestion_data)**
- Server-side validation: evidence requirements, bounds, cooldowns
- Agent cannot bypass checks even if it hallucinates evidence
- Returns success/failure with details

**get_suggestion_outcomes(user_id, query)**
- 3-layer retrieval: search (~50 tokens) → timeline (~200) → detail (~500)
- Reduces token consumption by filtering before fetching

### Phase 2 Tools
- `test_suggestion()` — backtests hypothetical changes against historical items
- `self_critique()` — agent reviews own suggestions for quality issues
- `get_acceptance_history()` — tracks which suggestion types succeed/fail
- `compare_configs()` — estimates impact of proposed changes

## Reasoning Loop

1. **Check Data Sufficiency** — ≥10 feedback items, ≥7 days history
2. **Load Context** — query config, profile, feedback patterns (parallel calls)
3. **Form Hypotheses** — identify improvements from patterns
4. **Write Suggestions** — call write_suggestion(); server validates
5. **Handle Failures** — if validation fails, adjust evidence, retry once
6. **Output Summary** — present suggestions with reasoning and confidence

**Branching logic:**
- Profile shows "never_reduce_sources=true" → skip source reductions
- Profile shows "open_to_new_topics=true" → prioritize topic additions
- Insufficient data → exit early
- 50 turn hard limit → stop, save partial results

## Suggestion Format

```json
{
  "suggestion_type": "boost_source",
  "field": "source_weights",
  "target_key": "techcrunch",
  "current_value": "1.0",
  "suggested_value": "1.3",
  "reason": "You liked 8/10 articles from TechCrunch",
  "evidence_count": 8,
  "confidence": "high"
}
```

## API Endpoints

### POST /api/suggestions/generate
Idempotency checks (in order):
1. ANY pending suggestions → blocked (user must resolve first)
2. ANY suggestions today → already_generated (cost guard)
3. Check data sufficiency → skip or proceed
4. Run agent → completed

### GET /api/suggestions — pending suggestions with reasoning
### POST /api/suggestions/{id}/accept — apply + snapshot config before/after
### POST /api/suggestions/{id}/reject — store reasoning, update rejection stats
### POST /api/suggestions/accept-all — bulk accept with per-item tracking

## Guardrails & Safety

| Guardrail | Implementation |
|-----------|----------------|
| 1 run/user/day | Check runs table |
| Max 50 turns | Hard limit in agent loop |
| Daily budget | Separate ADVISOR_DAILY_CAP_USD (~$1.00) |
| Min 3 evidence items | Per suggestion |
| 10-day cooldown | Per target, regardless of outcome |
| Max 3 suggestions/run | 1 source + 1 topic + 1 flex |
| Weight bounds | ±0.3 from current, final [0.1, 2.0] |
| No auto-apply | All suggestions stay pending |

## Tool Design Philosophy

**Tools are intelligent, not dumb pipes.** They perform heavy lifting server-side
and return curated, high-signal data with confidence levels.

- Validation happens in tools layer, not repo layer
- Tools curate data to stay within token budgets
- Agent receives high-signal inputs suitable for reasoning

## Architecture

```
advisor.py
  ├─ TOOL_SCHEMAS (function definitions)
  ├─ SYSTEM_PROMPT (loaded from agents/config-advisor.md)
  ├─ run_advisor(user_id, conn) — main entry
  └─ _handle_tool_call(name, args, conn) — dispatch
        ↓
advisor_tools.py
  ├─ query_user_feedback()
  ├─ query_user_config()
  ├─ get_user_profile()
  ├─ write_suggestion() — WITH VALIDATION
  └─ get_suggestion_outcomes()
        ↓
repo.py
  └─ Pure CRUD (no business logic)
```

## Design Principles

1. **Validation is server-side** — agent cannot bypass through hallucination
2. **Tools are smart, not pipes** — heavy lifting server-side
3. **User isolation by default** — data scoped by user_id
4. **Evidence-based suggestions** — every recommendation cites specific items
5. **Graceful degradation** — clear messages when data insufficient
6. **No auto-apply** — suggestions always pending until user acts
7. **Transparent reasoning** — every suggestion explains the why
