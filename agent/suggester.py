"""Agent 2 Suggester — generate actionable suggestions from digest items."""

import json
import logging
import re

from chat._client import get_client as _get_client

logger = logging.getLogger(__name__)
from config import HAIKU_MODEL, HAIKU_COST_PER_M_INPUT, HAIKU_COST_PER_M_OUTPUT
from data.database import DigestDatabase
from summarize.cost_tracker import CostTracker
from agent.memory import get_memory_context_for_prompt


SUGGESTION_PROMPT = """You are an implementation analyst for a personal knowledge system. Given an intelligence item and the user's profile, suggest ONE concrete action the user should take.

USER PROFILE:
{profile_summary}

ACTIVE PROJECTS:
{active_projects}

MEMORY (your past decisions and learned patterns):
{memory_context}

ITEM TO ANALYZE:
Title: {title}
Summary: {summary}
Tags: {tags}
Relevance Score: {relevance_score}/10
Connections: {connections}
Trend Signal: {trend_signal}

USER INSTRUCTIONS:
{user_instructions}

Suggest a single high-value action. Respond with valid JSON only (no markdown fencing):
{{
  "suggestion_type": "update_thesis|update_doc|create_note|add_to_list|flag_for_review|connect_project|prep_material",
  "domain": "trading|engineering|career|learning",
  "title": "Short action title (under 80 chars)",
  "description": "What to do and why (2-3 sentences)",
  "proposed_content": "The actual markdown content to write or append",
  "target_path": "domain/filename.md",
  "confidence": "high|medium|low",
  "evidence": "Why this action is warranted based on the item and profile"
}}

RULES:
- proposed_content must be ready to write as-is (valid markdown)
- target_path is relative to the staging folder, organized by domain
- If USER INSTRUCTIONS are provided, ALWAYS generate a suggestion — the user explicitly chose this item. Never skip when instructions are given.
- If NO instructions are provided and the item doesn't warrant any action, respond with: {{"skip": true, "reason": "..."}}
- Be specific — name actual projects, docs, or strategies from the user's profile
- Keep proposed_content focused and concise (100-300 words)
- CHECK THE MEMORY SECTION: Do NOT repeat suggestion types or domains the user frequently rejects
- If recent decisions show the user rejected a similar suggestion, try a different angle
- User instructions override all other rules — if they ask for a study plan on a low-score item, create the study plan"""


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
                proj_names = [p.get("name", str(p)) if isinstance(p, dict) else str(p) for p in projects[:6]]
                parts.append(f"Engineering projects: {', '.join(proj_names)}")
            skills = domain_data.get("skills", [])
            if skills:
                parts.append(f"Skills: {', '.join(skills[:8])}")
        elif domain_name == "trading":
            strategies = domain_data.get("strategies", [])
            if strategies:
                parts.append(f"Trading strategies: {', '.join(strategies[:4])}")
            themes = domain_data.get("key_themes", [])
            if themes:
                theme_names = [t.get("name", "") for t in themes if isinstance(t, dict)]
                parts.append(f"Key themes: {', '.join(theme_names[:4])}")
        elif domain_name == "career":
            current = domain_data.get("current_role", {})
            if current:
                parts.append(f"Current role: {current.get('title', '')} at {current.get('company', '')}")
            targets = domain_data.get("target_roles", [])
            if targets:
                target_names = [t.get("title", "") for t in targets if isinstance(t, dict)]
                parts.append(f"Target roles: {', '.join(target_names[:3])}")
        elif domain_name == "learning":
            focus = domain_data.get("focus_areas", [])
            if focus:
                parts.append(f"Learning focus: {', '.join(focus[:5])}")

    return "\n".join(parts)


def _build_active_projects(profile_manager) -> str:
    """List active projects for the prompt."""
    if not profile_manager or not profile_manager.profile:
        return "(none)"
    projects = (
        profile_manager.profile
        .get("domains", {})
        .get("engineering", {})
        .get("active_projects", [])
    )
    if not projects:
        return "(none)"
    proj_names = [p.get("name", str(p)) if isinstance(p, dict) else str(p) for p in projects]
    return ", ".join(proj_names)


def _build_memory_context(db: DigestDatabase) -> str:
    """Get rich memory context for the prompt (Layer 1 + Layer 2)."""
    return get_memory_context_for_prompt(db)


def generate_suggestion(
    item: dict,
    db: DigestDatabase,
    profile_manager=None,
    cost_tracker: CostTracker | None = None,
    user_instructions: str | None = None,
) -> dict | None:
    """Generate a suggestion for a single digest item via Haiku.

    Returns the suggestion dict or None if skipped/errored.
    """
    summary = item.get("summary", "")
    if not summary:
        return None

    # Build prompt context
    connections = item.get("project_connections", [])
    if isinstance(connections, list) and connections:
        if isinstance(connections[0], dict):
            connections_str = ", ".join(c.get("project", str(c)) for c in connections)
        else:
            connections_str = ", ".join(str(c) for c in connections)
    else:
        connections_str = str(connections) if connections else "none"

    prompt = SUGGESTION_PROMPT.format(
        profile_summary=_build_profile_summary(profile_manager),
        active_projects=_build_active_projects(profile_manager),
        memory_context=_build_memory_context(db),
        title=item.get("title", "Untitled"),
        summary=summary[:1500],
        tags=" ".join(item.get("tags", [])),
        relevance_score=item.get("relevance_score", 0),
        connections=connections_str,
        trend_signal=item.get("trend_signal", "")[:300],
        user_instructions=user_instructions or "(none provided)",
    )

    # Budget check
    if cost_tracker and cost_tracker.budget_remaining() < 0.002:
        return None

    client = _get_client()

    try:
        response = client.messages.create(
            model=HAIKU_MODEL,
            max_tokens=1024,
            messages=[{"role": "user", "content": prompt}],
        )
        raw = response.content[0].text
        logger.debug("tokens=%d+%d, raw=%s", response.usage.input_tokens, response.usage.output_tokens, raw[:800])

        # Track cost
        input_tokens = response.usage.input_tokens
        output_tokens = response.usage.output_tokens
        cost = 0.0
        if cost_tracker:
            cost = cost_tracker.record(
                input_tokens, output_tokens,
                item_label=f"agent:{item.get('title', '')[:30]}",
                input_price=HAIKU_COST_PER_M_INPUT,
                output_price=HAIKU_COST_PER_M_OUTPUT,
            )

        # Parse JSON response — strip markdown fences if Haiku adds them
        text = raw.strip()
        fence_match = re.search(r'```(?:json)?\s*\n?(.*?)```', text, re.DOTALL)
        if fence_match:
            text = fence_match.group(1).strip()
        parsed = json.loads(text)

        # Skip if Haiku says no action needed
        if parsed.get("skip"):
            return None

        # Validate required fields
        required = ["suggestion_type", "domain", "title", "description"]
        if not all(parsed.get(f) for f in required):
            return None

        # Build suggestion record
        suggestion = {
            "digest_item_id": item["id"],
            "suggestion_type": parsed["suggestion_type"],
            "domain": parsed["domain"],
            "title": parsed["title"],
            "description": parsed["description"],
            "proposed_content": parsed.get("proposed_content", ""),
            "target_path": parsed.get("target_path", ""),
            "evidence": parsed.get("evidence", ""),
            "confidence": parsed.get("confidence", "medium"),
            "status": "pending",
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "cost_usd": cost,
        }
        return suggestion

    except (json.JSONDecodeError, KeyError) as e:
        logger.warning("Agent suggestion parse error: %s", e)
        return None
    except Exception as e:
        logger.error("Agent suggestion error: %s", e)
        return None


def generate_suggestions_batch(
    items: list[dict],
    db: DigestDatabase,
    profile_manager=None,
    cost_tracker: CostTracker | None = None,
) -> list[dict]:
    """Generate suggestions for a batch of items. Returns saved suggestions."""
    saved = []
    for item in items:
        suggestion = generate_suggestion(
            item, db,
            profile_manager=profile_manager,
            cost_tracker=cost_tracker,
        )
        if suggestion:
            row_id = db.save_suggestion(suggestion)
            suggestion["id"] = row_id
            saved.append(suggestion)
    return saved
