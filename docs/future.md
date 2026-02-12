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

## Agent 2: Implementation Agent (Complete — Same Repo)

> Design doc: `docs/agent2-design.md`
> Reference: `docs/reference/nge-agent-design.md`, `docs/reference/nge-memory-design.md`

### Current State
- **Phase 1 (Backend) — COMPLETE**: scanner, suggester, executor, 3-layer memory
- **Phase 2 (API) — COMPLETE (refactored)**: 10 endpoints, user-directed flow, separate approve/execute, idempotency gate
- **Phase 3 (Web UI) — COMPLETE**: `/dashboard/agent` page, suggestion cards, SendToAgentDialog

### Resolved Decisions
- **Where does it write?** → `~/Desktop/Agent2_Staging/` organized by domain (trading/, engineering/, career/, learning/)
- **Handoff?** → User-directed: send item from Browse/Upload with optional instructions, or batch scan
- **Approve vs Execute?** → Separated: approve marks status, execute writes files (user controls every step)
- **Same repo or separate?** → Same repo, `agent/` module
- **V1 scope?** → Suggestions + execution (full loop) with user instructions

### Future Enhancements (V2+)
- **Auto-scan**: Trigger Agent 2 automatically after Agent 1 processes new items
- **Sub-agents**: Domain-specific prompt tuning (trading agent vs career agent)
- **Layer 3 memory**: Agent writes learned generalizations to curated insights markdown
- **Batch approve**: "Approve all high-confidence" in one click
- **Staging → ALL_FILES/ workflow**: Button to move approved files to final location
- **MCP integration**: Expose Agent 2 tools via MCP server

### Reference Implementations
- **`docs/reference/nge-agent-design.md`** — Agent orchestration, tool design, guardrails
- **`docs/reference/nge-memory-design.md`** — 3-layer memory, progressive retrieval, compaction
- **OpenClaw** — User profile architecture (https://docs.openclaw.ai/)
