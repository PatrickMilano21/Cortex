"""Explorer engine — generate interactive diagrams from questions via Haiku."""

from __future__ import annotations

import json
import logging
import re

from chat._client import get_client as _get_client
from chat.retriever import retrieve_sources, format_sources_for_prompt
from config import HAIKU_MODEL, HAIKU_COST_PER_M_INPUT, HAIKU_COST_PER_M_OUTPUT
from data.database import DigestDatabase
from explorer.schemas import DiagramResponse
from summarize.cost_tracker import CostTracker

logger = logging.getLogger(__name__)

# Compact system context so Haiku knows the actual architecture
SYSTEM_CONTEXT = """SYSTEM: ImportantDigest (aka Cortex) — personal intelligence briefing system.

ARCHITECTURE:
- Pipeline: ingest/ (word_reader, favorites_reader, markdown_reader, html_reader, input_scanner) → classify/ (classifier.py) → extract/ (article_extractor, tweet_extractor, video_extractor) → summarize/ (summarizer.py, cost_tracker.py) → profile/ (relevance_scorer.py scores against profile.json + vector_store.py) → dossier/ (dossier_generator.py maps to projects) → novelty/ (novelty_scorer.py tag + semantic novelty) → data/ (database.py SQLite+FTS5)
- Chat (chat/ module): 4-layer memory — Layer 1: short-term (chat_messages table, 20-msg sliding window), Layer 2: episodic (conversation summaries + episodic_events, Haiku auto-extraction on conversation end), Layer 3: semantic (retriever.py wires FTS5 + vector store for RAG), Layer 4: procedural (procedural.json — system rules, never LLM-modified). Engine: async SSE streaming via AsyncAnthropic. Memory: Haiku generates summaries on end.
- Agent 2 (agent/ module): scanner.py finds items with relevance >= 6 → suggester.py (Haiku generates suggestions with profile + 3-layer memory context) → executor.py writes to staging folder. Memory: Layer 1 raw outcomes, Layer 2 computed stats, Layer 3 Haiku-curated insights.
- Explorer (explorer/ module): question → refine → diagram via Haiku + RAG.
- API: FastAPI (api/app.py 10 endpoints, api/agent_api.py 12 endpoints, api/chat_api.py 7 endpoints, api/explorer_api.py).
- Frontend: Next.js 15 + React Flow + Tailwind + shadcn/ui. Pages: Feed, Browse, Upload, Chat, Agent, Explorer, Brain/Profile.
- MCP server: 8 tools (digest_search, digest_list, digest_get, digest_stats, digest_process, digest_suggestions, profile_search, profile_summary).
- Security: Two-call separation — raw content never sees profile data. Summarize (Sonnet, no profile) then score (Haiku, profile + sanitized summary).
- AI: Claude Sonnet 4.5 (summarization), Haiku 4.5 (relevance, connections, novelty, agent, chat, explorer). OpenAI text-embedding-3-small for vector embeddings."""


DIAGRAM_PROMPT = """You are an expert systems analyst. Given a user question and context about their system, generate a visual flow diagram as structured JSON.

SYSTEM ARCHITECTURE:
{system_context}

USER PROFILE SUMMARY:
{profile_summary}

RETRIEVED CONTEXT:
{sources}

USER QUESTION:
{question}

Respond with valid JSON only (no markdown fencing):
{{
  "title": "Short diagram title (under 60 chars)",
  "description": "Overview paragraph explaining the system/process (2-3 sentences)",
  "nodes": [
    {{
      "id": "unique_snake_case_id",
      "label": "Short Label (2-5 words)",
      "description": "What this step does (1-2 sentences, max 200 chars)",
      "node_type": "step|decision|input|output|store",
      "details": "Detailed explanation paragraph for the side panel (3-5 sentences)",
      "related_files": ["path/to/file.py"],
      "tags": ["relevant", "tags"]
    }}
  ],
  "edges": [
    {{
      "source": "source_node_id",
      "target": "target_node_id",
      "label": "relationship description"
    }}
  ]
}}

RULES:
- Generate 5-10 nodes — focused and readable, not exhaustive
- Use plain English labels a non-engineer could understand
- node_type meanings: "input" = data enters, "step" = processing, "decision" = branching logic, "output" = result produced, "store" = database/file storage
- Edge labels should explain the relationship ("on success", "if score >= 6", "raw text")
- Flow should generally go top-to-bottom
- related_files must reference actual file paths from the codebase context
- Every node ID must be unique
- Every edge source/target must reference an existing node ID
- details: 2-3 sentences max, concise but interview-ready
- tags: 1-2 per node max
- Focus on answering the user's specific question, not documenting everything
- IMPORTANT: Keep total response under 3000 tokens to avoid truncation"""


REFINE_PROMPT = """You are a question refinement assistant for ImportantDigest (aka Cortex). The user wants to explore their system visually with a flow diagram. Given their rough question and the ACTUAL system architecture below, suggest exactly 3 refined questions that are grounded in what the system REALLY does.

SYSTEM ARCHITECTURE (this is the ground truth — use it to correct any misconceptions in the user's question):
{system_context}

ADDITIONAL CONTEXT:
{sources}

USER'S ROUGH QUESTION:
{question}

Respond with valid JSON only (no markdown fencing):
{{
  "refinements": [
    {{
      "question": "The refined, specific question",
      "scope": "Brief label for what this covers (2-4 words)"
    }},
    {{
      "question": "...",
      "scope": "..."
    }},
    {{
      "question": "...",
      "scope": "..."
    }}
  ]
}}

RULES:
- CRITICAL: Ground every suggestion in the actual architecture above. Reference real modules (chat/, agent/, profile/, ingest/, etc.), real files (engine.py, retriever.py, memory.py, etc.), and real concepts (FTS5, vector store, Haiku calls, SSE streaming, etc.)
- If the user's question implies functionality the system does NOT have, gently redirect toward what it ACTUALLY does. Do not invent features.
- Each question should map to a concrete code flow that could produce a 5-10 node diagram
- Cover different angles: one narrow (single module), one medium (module interaction), one broad (end-to-end flow)
- Use plain English but include the real module/file names in parentheses
- Order from narrowest/most specific to broadest"""


def refine_question(
    question: str,
    db: DigestDatabase,
    profile_manager=None,
    cost_tracker: CostTracker | None = None,
) -> list[dict] | None:
    """Refine a rough question into 3 specific alternatives via Haiku.

    Returns list of {"question": str, "scope": str} or None on failure.
    """
    if cost_tracker and cost_tracker.budget_remaining() < 0.001:
        return None

    sources = retrieve_sources(question, db, profile_manager=profile_manager)
    sources_text = format_sources_for_prompt(sources)

    prompt = REFINE_PROMPT.format(
        system_context=SYSTEM_CONTEXT,
        sources=sources_text,
        question=question,
    )

    client = _get_client()

    try:
        response = client.messages.create(
            model=HAIKU_MODEL,
            max_tokens=400,
            messages=[{"role": "user", "content": prompt}],
        )
        raw = response.content[0].text
        input_tokens = response.usage.input_tokens
        output_tokens = response.usage.output_tokens

        if cost_tracker:
            cost_tracker.record(
                input_tokens, output_tokens,
                item_label=f"refine:{question[:30]}",
                input_price=HAIKU_COST_PER_M_INPUT,
                output_price=HAIKU_COST_PER_M_OUTPUT,
            )

        text = raw.strip()
        fence_match = re.search(r'```(?:json)?\s*\n?(.*?)```', text, re.DOTALL)
        if fence_match:
            text = fence_match.group(1).strip()
        elif text.startswith("```"):
            text = re.sub(r'^```(?:json)?\s*\n?', '', text).strip()

        parsed = json.loads(text)
        refinements = parsed.get("refinements", [])

        if not isinstance(refinements, list) or len(refinements) == 0:
            return None

        return [
            {"question": r["question"], "scope": r.get("scope", "")}
            for r in refinements[:3]
            if isinstance(r, dict) and r.get("question")
        ] or None

    except (json.JSONDecodeError, KeyError) as e:
        logger.warning("Explorer refine parse error: %s", e)
        return None
    except Exception as e:
        logger.error("Explorer refine error: %s", e)
        return None


def _build_profile_summary(profile_manager) -> str:
    """Build a compact profile summary for the prompt."""
    if not profile_manager or not profile_manager.profile:
        return "(no profile loaded)"

    p = profile_manager.profile
    parts = [f"Name: {p.get('name', 'Unknown')}"]

    domains = p.get("domains", {})
    for domain_name, domain_data in domains.items():
        if domain_name == "engineering":
            projects = domain_data.get("active_projects", [])
            if projects:
                proj_names = [
                    pr.get("name", str(pr)) if isinstance(pr, dict) else str(pr)
                    for pr in projects[:6]
                ]
                parts.append(f"Engineering projects: {', '.join(proj_names)}")
        elif domain_name == "trading":
            strategies = domain_data.get("strategies", [])
            if strategies:
                parts.append(f"Trading strategies: {', '.join(strategies[:4])}")
        elif domain_name == "career":
            current = domain_data.get("current_role", {})
            if current:
                parts.append(f"Current role: {current.get('title', '')} at {current.get('company', '')}")

    return "\n".join(parts)


def generate_diagram(
    question: str,
    db: DigestDatabase,
    profile_manager=None,
    cost_tracker: CostTracker | None = None,
) -> dict | None:
    """Generate a diagram from a question via Haiku.

    Returns dict with 'diagram', 'sources', 'cost_usd', 'input_tokens', 'output_tokens'
    or None on failure/budget exhaustion.
    """
    # Budget check
    if cost_tracker and cost_tracker.budget_remaining() < 0.003:
        logger.warning("Explorer budget exhausted")
        return None

    # Retrieve RAG context
    sources = retrieve_sources(question, db, profile_manager=profile_manager)
    sources_text = format_sources_for_prompt(sources)

    # Build prompt
    prompt = DIAGRAM_PROMPT.format(
        system_context=SYSTEM_CONTEXT,
        profile_summary=_build_profile_summary(profile_manager),
        sources=sources_text,
        question=question,
    )

    client = _get_client()

    try:
        response = client.messages.create(
            model=HAIKU_MODEL,
            max_tokens=4000,
            messages=[{"role": "user", "content": prompt}],
        )
        raw = response.content[0].text
        input_tokens = response.usage.input_tokens
        output_tokens = response.usage.output_tokens

        logger.debug(
            "explorer tokens=%d+%d, raw=%s",
            input_tokens, output_tokens, raw[:500],
        )

        # Track cost
        cost = 0.0
        if cost_tracker:
            cost = cost_tracker.record(
                input_tokens, output_tokens,
                item_label=f"explorer:{question[:30]}",
                input_price=HAIKU_COST_PER_M_INPUT,
                output_price=HAIKU_COST_PER_M_OUTPUT,
            )

        # Parse JSON — strip markdown fences if Haiku adds them
        text = raw.strip()
        fence_match = re.search(r'```(?:json)?\s*\n?(.*?)```', text, re.DOTALL)
        if fence_match:
            text = fence_match.group(1).strip()
        elif text.startswith("```"):
            # Unclosed fence (e.g. max_tokens hit before closing ```)
            text = re.sub(r'^```(?:json)?\s*\n?', '', text).strip()

        parsed = json.loads(text)
        diagram = DiagramResponse(**parsed)

        # Serialize sources for the response
        sources_used = [
            {
                "index": s.index,
                "type": s.type,
                "id": s.id,
                "title": s.title,
                "snippet": s.snippet,
                "score": s.score,
            }
            for s in sources
        ]

        return {
            "diagram": diagram.model_dump(),
            "sources_used": sources_used,
            "model_used": HAIKU_MODEL,
            "cost_usd": round(cost, 6),
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
        }

    except (json.JSONDecodeError, ValueError) as e:
        logger.warning("Explorer diagram parse error: %s", e)
        return None
    except Exception as e:
        logger.error("Explorer diagram generation error: %s", e)
        return None
