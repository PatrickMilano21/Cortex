# ImportantDigest

A personal intelligence briefing system. Not a generic summarizer — a system that knows
who you are, what you're working on, and whether incoming content matters to you.

## The Problem

You come across content constantly — tweets, articles, YouTube videos. Some of it is
directly relevant to your active projects, your trading thesis, your career, your learning.
Most of it isn't. You need a system that can tell the difference.

## What It Does

1. **Ingests** content from multiple sources (Word docs, text files, markdown, HTML bookmarks, URLs)
2. **Classifies** each item (tweet, article, video, plain text)
3. **Extracts** the actual content (web scraping, APIs, transcription)
4. **Summarizes** via Claude Sonnet with structured output (title, summary, takeaways, tags)
5. **Scores relevance** against your personal profile (Haiku + vector search)
6. **Analyzes connections** to your active projects and detects trend signals
7. **Scores novelty** — detects genuinely new topics you haven't seen before
8. **Tracks emerging topics** across items and suggests new interests
9. **Outputs** contextual briefings as markdown, SQLite DB, and a web dashboard

## Architecture

See [ARCHITECTURE.md](ARCHITECTURE.md) for full system design.

### Pipeline (4 AI calls)

```
Input → Classify → Extract → [Gate 1: Quality] → Call 1: Summarize (Sonnet)
  → [Gate 2: Usability] → Call 2: Score Relevance (Haiku)
  → Call 3: Analyze Connections (Haiku) → Call 4: Novelty Scoring (Haiku, conditional)
  → Save (markdown + SQLite + log)
```

### Interfaces

- **CLI** — `python main.py --url/--text/--file/--search/--list/--stats/--rescore-novelty`
- **REST API** — FastAPI with 10 endpoints at `localhost:8000`
- **MCP Server** — 8 tools for Claude Code / Claude Desktop integration
- **Web Dashboard** — Next.js 15 dark-theme UI at `localhost:3000`

## The User Profile

The system maintains a living profile across four domains:

- **Engineering** — Active projects, tech stack, architecture patterns
- **Trading** — Watchlist, thematic theses, strategies
- **Career** — Interview targets, skills, role preferences
- **Learning** — Architecture docs, best practices, reference materials

When content comes in, it's evaluated against this profile:
> "This article about agent memory patterns is relevant to your ImportantDigest project
> (engineering) and connects to concepts you're studying for AgentSmyth interviews (career).
> Priority: must-read."

The novelty system also detects genuinely new topics:
> "Novelty: 8/10 — This introduces quantum-resistant cryptography, a topic not seen in your
> previous items. New topics: post-quantum encryption, lattice-based crypto."

## Quick Start

```bash
# Install Python dependencies
pip install -r requirements.txt

# Set up .env (see SETUP.md for full guide)
ANTHROPIC_API_KEY=your-key-here
OPENAI_API_KEY=your-key-here

# Process content
python main.py --url "https://example.com/article"

# Start the API server
python -m api.app              # http://localhost:8000

# Start the web dashboard
cd web && npm install && npm run dev   # http://localhost:3000

# Run tests
python -m pytest tests/ -v     # 409 tests
```

See [SETUP.md](SETUP.md) for complete new-machine setup instructions.

## Cost

| Operation | Model | Cost per item |
|---|---|---|
| Summarize content | Claude Sonnet 4.5 | ~$0.002 |
| Score relevance | Claude Haiku 4.5 | ~$0.0003 |
| Analyze connections | Claude Haiku 4.5 | ~$0.0003 |
| Score novelty | Claude Haiku 4.5 | ~$0.0003 (conditional) |
| Embed profile docs | OpenAI text-embedding-3-small | ~$0.00002 |
| **Total per item** | | **~$0.003-0.004** |

Budget guardrails prevent runaway costs: $1.00/session, $0.25/item max.
All costs logged to `cost_log.json` with lifetime tracking.

## Tests

```bash
python -m pytest tests/ -v
# 409 tests, all passing
```

## Roadmap

See [ROADMAP.md](ROADMAP.md) for the build plan.
