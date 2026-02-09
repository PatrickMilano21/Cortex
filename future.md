# ImportantDigest — Future Implementations

## Next Up (ImportantDigest)
- **Process real content batch** — Run 30-50 URLs to fill the DB with real data for demos
- **Git init + push to GitHub** — README, architecture diagram, screenshots
- **Update profile.json** — Current phases are stale
- **Phase 3, Step 3: Chat with Digest** — RAG over digest items, conversational interface

## Mobile Access
- **Same WiFi access** — Bind API + Next.js to `0.0.0.0`, access via local IP from phone
- **Startup script** — Single `.bat` file to launch both servers in one click
- **Tunnel (ngrok/Cloudflare)** — Public URL for access from anywhere without deploying
- **Full deploy** — API on Railway/Fly.io, frontend on Vercel (always on, no PC needed)

## Phase 3, Step 4: Smart Connections Dashboard
- Visual graph of how digest items connect to active projects
- Trend analysis over time

## Hardening
- Harden web UI after real usage (layout tweaks, edge cases)
- Project-level README.md for GitHub (architecture, screenshots, setup)
- Frontend tests (lower priority — Python tests cover core logic)

---

## Agent 2: Implementation Agent (Separate Project)

### Vision
A personal AI operating system that takes flagged intelligence from ImportantDigest
and turns it into action — updating docs, building knowledge, making suggestions.
Human always in the loop. The agent is an analyst and executor, not an autonomous actor.

### Two-Agent Architecture
- **Agent 1 (ImportantDigest)** — Read-only intelligence. Ingest, summarize, score, flag.
  "This is important and here's why." Already built.
- **Agent 2 (Implementation Agent)** — Action layer. Takes approved intelligence and
  implements changes. Own dashboard, own DB, own memory, own sub-agents.

### Agent 2 Core Concepts
- **Living user profile** — OpenClaw-style structured profile that evolves with every
  interaction. Not a static profile.json — a memory system that learns from:
  - Approve/reject signals on suggestions
  - Explicit typed feedback
  - Monitoring folder changes (new/modified docs in ALL_FILES/)
  - Task history and patterns
- **Suggestion queue** — Flagged items from ImportantDigest with proposed actions:
  - "Update your AI Capex thesis with this new data point"
  - "This answers the open question in your ImportantDigest project"
  - "New pattern for FDE interview prep — add to career docs"
  - "Your morning_report project could use this API"
- **Human review** — Approve/reject each suggestion, then agent executes
- **Sub-agents** — Domain-specific agents (trading, engineering, career, learning)
  scoped to different parts of the ecosystem
- **Own dashboard** — Queue, suggestions, approve/reject, execute, history

### Open Questions
- **Where does it write?** Ideally ALL_FILES/ folder, but cross-computer sync
  (OneDrive/Google Drive) makes this complicated. Don't like viewing in Google Drive.
  Staging folder? Direct to ALL_FILES/?
- **Handoff from Agent 1 → Agent 2** — Does user review in ImportantDigest first then
  push to Agent 2? Or does Agent 2 pull flagged items automatically?
- **Sub-agent scoping** — How are domain sub-agents structured?
- **What is v1?** Minimal viable version vs full vision

### Reference Implementations (saved locally)
- **`docs/reference/nge-agent-design.md`** — Agent orchestration patterns: tool ecosystem,
  reasoning loop, suggestion format, guardrails, server-side validation philosophy
- **`docs/reference/nge-memory-design.md`** — 3-layer memory architecture: raw events ->
  computed profiles -> curated insights, progressive retrieval (75% token savings),
  compaction strategy, hybrid search design
- **OpenClaw** — User profile architecture, session/context management
  (docs: https://docs.openclaw.ai/, repo: https://github.com/openclaw/openclaw)

### Next Step
Write a proper design doc grounded in the reference implementations above.
Architecture first, code second.
