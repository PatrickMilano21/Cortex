# Living Brain Dashboard

## Context

The Brain page (`/dashboard/profile`) already has a polished bento grid layout with 6 custom components, framer-motion animations, nivo radar, and heatmap. But everything it shows is either static profile.json data or aggregate item stats. The user wants this to become a **living dashboard** that surfaces what the system has actually learned: Agent 2's behavioral patterns, chat episodic memory, and per-domain intelligence computed from real data.

The key insight: **all backend endpoints already exist**. `GET /api/agent/profile`, `GET /api/agent/insights`, and `GET /api/chat/events` are fully wired. We just need frontend hooks + components to surface them, plus one backend endpoint for domain-level metrics computed across all items.

## What Changes

| File | Action | Why |
|------|--------|-----|
| `data/database.py` | Add `get_domain_metrics()` method | Compute per-domain item stats via SQL `json_each` |
| `api/app.py` | Add `GET /api/brain/domain-metrics` endpoint | Expose domain metrics to frontend |
| `web/lib/types.ts` | Add 4 response types | TypeScript types for agent/chat/brain data |
| `web/hooks/use-digest.ts` | Add 4 SWR hooks | Fetch agent profile, insights, events, domain metrics |
| `web/components/brain-learned-preferences.tsx` | New component | Agent 2 behavioral portrait |
| `web/components/brain-memory-events.tsx` | New component | Episodic events from chat |
| `web/components/brain-domain-summary.tsx` | Enhance existing | Replace static domain cards with data-rich versions |
| `web/app/dashboard/profile/page.tsx` | Integrate new tiles | Wire new components into bento grid |
| `tests/test_api.py` | Add test | Test domain-metrics endpoint |

---

## Step 1: Backend — Domain Metrics Endpoint

### `data/database.py` — Add `get_domain_metrics()`

Uses SQLite `json_each()` to compute per-domain stats across all items:

```python
def get_domain_metrics(self) -> list[dict]:
    """Per-domain computed metrics: item count, avg score, recent activity."""
    rows = self._conn.execute("""
        SELECT
            d.value AS domain,
            COUNT(DISTINCT i.id) AS item_count,
            ROUND(AVG(i.relevance_score), 1) AS avg_score,
            MAX(i.created_at) AS last_item_at
        FROM items i, json_each(i.relevance_domains) d
        WHERE i.relevance_domains IS NOT NULL
          AND i.relevance_domains != '[]'
        GROUP BY d.value
        ORDER BY item_count DESC
    """).fetchall()
    return [dict(r) for r in rows]
```

### `api/app.py` — Add endpoint

```python
@app.get("/api/brain/domain-metrics")
def domain_metrics(request: Request):
    db = request.app.state.db
    metrics = db.get_domain_metrics()
    return {"domains": metrics}
```

---

## Step 2: Frontend Types (`web/lib/types.ts`)

Add these types matching the existing API response shapes:

```typescript
// Agent 2 Profile (from GET /api/agent/profile)
export interface AgentProfileResponse {
  acceptance_stats: Record<string, unknown>;
  domain_stats: Record<string, unknown>;
  patterns: Record<string, unknown>;
  total_outcomes: number;
}

// Agent 2 Insights (from GET /api/agent/insights)
export interface AgentInsight {
  pattern: string;
  insight: string;
  confidence: string;
  evidence_count: number;
}

export interface AgentInsightsResponse {
  insights: AgentInsight[];
  outcome_count_at_generation: number;
  patterns_hash: string;
  generation_cost_usd: number;
  generated_at: string | null;
}

// Episodic Events list (from GET /api/chat/events)
export interface EpisodicEventListResponse {
  count: number;
  events: EpisodicEvent[];
}

// Domain Metrics (from GET /api/brain/domain-metrics)
export interface DomainMetric {
  domain: string;
  item_count: number;
  avg_score: number;
  last_item_at: string | null;
}

export interface DomainMetricsResponse {
  domains: DomainMetric[];
}
```

---

## Step 3: SWR Hooks (`web/hooks/use-digest.ts`)

4 new hooks using existing `fetcher`:

```typescript
export function useAgentProfile() {
  return useSWR<AgentProfileResponse>("/api/agent/profile", fetcher);
}

export function useAgentInsights() {
  return useSWR<AgentInsightsResponse>("/api/agent/insights", fetcher);
}

export function useEpisodicEvents(type?: string, domain?: string) {
  const params = new URLSearchParams();
  if (type) params.set("type", type);
  if (domain) params.set("domain", domain);
  const qs = params.toString();
  return useSWR<EpisodicEventListResponse>(
    `/api/chat/events${qs ? `?${qs}` : ""}`, fetcher,
  );
}

export function useDomainMetrics() {
  return useSWR<DomainMetricsResponse>("/api/brain/domain-metrics", fetcher);
}
```

---

## Step 4: `brain-learned-preferences.tsx` — Agent 2 Behavioral Portrait

What Agent 2 has learned from approve/reject decisions. Uses `useAgentProfile()` + `useAgentInsights()`.

**Layout** — Two sections:
1. **Stats bar**: Total outcomes, acceptance rate, top domain, top suggestion type (from agent profile `acceptance_stats` + `domain_stats`)
2. **Curated insights list**: Each insight shows pattern name, insight text, confidence badge, evidence count (from agent insights)

**Empty state**: "Process items through Agent 2 and approve/reject suggestions to build behavioral patterns."

**Design**: Matches `tileCard` class. Badge + progress bars for acceptance stats. Framer-motion `listVariants` pattern (same as `brain-discovery-feed.tsx`).

---

## Step 5: `brain-memory-events.tsx` — Episodic Memory Events

What the system remembers from chat conversations. Uses `useEpisodicEvents()`.

**Layout** — Compact event list:
- Each event: type badge (color-coded), topic, outcome text, domain badge, confidence dot, relative timestamp
- Type colors: preference=blue, insight=green, workflow=purple, correction=amber, question_pattern=cyan
- Shows 5-8 events at a glance

**Empty state**: "Chat with your digest to build long-term memory. Events are extracted from conversations."

**Design**: Same tile animations. Compact 2-line event cards.

---

## Step 6: Enhanced `brain-domain-summary.tsx`

Currently shows only static profile.json fields (description + skill count). Enhance with computed metrics.

**Additions per card**:
- Item count badge ("34 items") from matched `DomainMetric`
- Average relevance score — small colored number
- Last activity — relative time ("2d ago")

**Props change**: Accept optional `metrics?: DomainMetric` alongside existing `name` and `domain`. Page maps metrics by domain name.

---

## Step 7: Page Layout Integration (`profile/page.tsx`)

**New hooks** at top:
```typescript
const { data: agentProfile } = useAgentProfile();
const { data: agentInsights } = useAgentInsights();
const { data: episodicEvents } = useEpisodicEvents();
const { data: domainMetrics } = useDomainMetrics();
```

**Replace System Pulse** tile (Row 1, col 4) with **Profile Strength** indicator — shows signal source completeness: items processed, conversations had, agent decisions made, events extracted. 4 small mini-bars with labels.

**Add new Row** between Activity Heatmap and Domain Cards:
- Left 2 cols: `BrainLearnedPreferences` (agent profile + insights data)
- Right 2 cols: `BrainMemoryEvents` (episodic events data)

**Enhance Domain Cards** (Row 5): pass matched `DomainMetric` to each `BrainDomainCard` via lookup from `domainMetrics?.domains`.

---

## Step 8: Test

```python
# tests/test_api.py
def test_domain_metrics_endpoint(client):
    db = app.state.db
    db.save_item({
        "url": "https://example.com",
        "title": "Test",
        "summary": "Test",
        "relevance_score": 8,
        "relevance_domains": ["engineering", "trading"],
    })
    resp = client.get("/api/brain/domain-metrics")
    assert resp.status_code == 200
    data = resp.json()
    assert "domains" in data
    assert any(d["domain"] == "engineering" for d in data["domains"])
```

---

## Implementation Order

1. `data/database.py` — add `get_domain_metrics()` (~10 lines)
2. `api/app.py` — add endpoint (~8 lines)
3. `tests/test_api.py` — add test, verify passing
4. `web/lib/types.ts` — add 6 new types
5. `web/hooks/use-digest.ts` — add 4 hooks
6. `web/components/brain-learned-preferences.tsx` — new component (~120 lines)
7. `web/components/brain-memory-events.tsx` — new component (~100 lines)
8. `web/components/brain-domain-summary.tsx` — enhance existing (~30 lines added)
9. `web/app/dashboard/profile/page.tsx` — wire everything + Profile Strength + new row
10. Run full test suite: `python -m pytest tests/ -v`

## Verification

1. `python -m pytest tests/ -v` — all tests pass
2. Start API + Web, navigate to Brain page
3. Domain cards show computed metrics (item counts, avg scores, last activity)
4. Agent 2 section shows learned preferences (or empty state if no outcomes yet)
5. Episodic memory section shows extracted events (or empty state if no events yet)
6. Profile Strength indicator shows signal sources
7. Responsive layout on mobile (sm breakpoint)
