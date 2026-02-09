"""Content Connection Analyzer — Call 3 in the pipeline.

Analyzes how content connects to the user's active projects and trends.

Security: follows two-call separation. This module only sees the sanitized
summary + profile data, never the raw extracted content.
"""
import re
from datetime import datetime
from pathlib import Path

import anthropic

from config import (
    ANTHROPIC_API_KEY, HAIKU_MODEL,
    HAIKU_COST_PER_M_INPUT, HAIKU_COST_PER_M_OUTPUT,
)
from profile.profile_manager import ProfileManager
from summarize.cost_tracker import CostTracker


# ---------------------------------------------------------------------------
# Haiku prompt for connection analysis
# ---------------------------------------------------------------------------

CONNECTION_PROMPT = """You are a strategic advisor analyzing content for a specific person. Given their profile, active projects, and a content summary, identify:

1. Which active projects this content helps, with a concrete suggestion for each (not vague)
2. Any new trend or signal worth tracking, even if no current project matches

USER PROFILE:
{profile}

RELEVANT CONTEXT FROM USER'S DOCUMENTS:
{context}

CONTENT:
Title: {title}
Summary: {summary}
Tags: {tags}
Relevance Score: {score}/10
Relevance Domains: {domains}

Instructions:
- Do not force connections. If the content doesn't meaningfully help a project, say so.
- Project names must match the user's actual active projects.
- Suggestions should be specific actions, not generic advice.
- Trend signals should identify emerging patterns, not restate the summary.

Respond in exactly this format:

## Project Connections
- ProjectName: one concrete suggestion for how this helps the project
- AnotherProject: another concrete suggestion
(or "None" if no meaningful connections)

## Trend Signal
One sentence describing an emerging trend or pattern worth watching, or "None" if nothing notable."""


# ---------------------------------------------------------------------------
# Parse the structured response
# ---------------------------------------------------------------------------

def _parse_connections(raw: str) -> dict:
    """Parse Haiku's structured response into project_connections + trend_signal."""
    result = {
        "project_connections": [],
        "trend_signal": "",
    }

    if not raw or not raw.strip():
        return result

    # Split on section headers
    sections = re.split(r"^##\s+", raw, flags=re.MULTILINE)

    for section in sections:
        section = section.strip()
        if section.lower().startswith("project connection"):
            lines = section.split("\n")[1:]  # skip the header line
            for line in lines:
                line = line.strip()
                if line.startswith("- ") and ":" in line:
                    # Parse "- ProjectName: suggestion"
                    content = line[2:]  # strip "- "
                    project, _, suggestion = content.partition(":")
                    project = project.strip()
                    suggestion = suggestion.strip()
                    if project.lower() != "none" and suggestion:
                        result["project_connections"].append({
                            "project": project,
                            "suggestion": suggestion,
                        })
                elif line.lower() == "none" or line.lower() == "- none":
                    pass  # no connections

        elif section.lower().startswith("trend signal"):
            lines = section.split("\n")[1:]  # skip the header line
            trend = " ".join(l.strip() for l in lines if l.strip()).strip()
            if trend.lower() != "none":
                result["trend_signal"] = trend

    return result


# ---------------------------------------------------------------------------
# Call 3: Analyze connections via Haiku
# ---------------------------------------------------------------------------

def analyze_connections(
    summary: dict,
    relevance: dict | None,
    profile_manager: ProfileManager,
    cost_tracker: CostTracker | None = None,
) -> dict:
    """Analyze how content connects to active projects and trends.

    Always runs when a profile is available — every curated item deserves
    connection analysis regardless of relevance score.

    Args:
        summary: Output from summarize_content (Call 1).
        relevance: Output from score_relevance (Call 2), or None.
        profile_manager: Loaded ProfileManager instance.
        cost_tracker: Optional cost tracker.

    Returns:
        dict with project_connections (list of {project, suggestion}) and trend_signal (str).
    """
    empty = {"project_connections": [], "trend_signal": ""}

    if not summary or not summary.get("summary"):
        return empty

    # Build context via semantic search
    search_text = (
        f"{summary.get('title', '')} {summary.get('summary', '')} "
        f"{' '.join(summary.get('tags', []))}"
    )
    context_results = profile_manager.search(search_text, n_results=3)
    if context_results:
        context_text = "\n---\n".join(r["text"][:500] for r in context_results)
    else:
        context_text = "No additional context available."

    profile_text = profile_manager.get_profile_summary()

    score = relevance.get("score", 0) if relevance else 0
    domains = ", ".join(relevance.get("domains", [])) if relevance else "none"

    prompt = CONNECTION_PROMPT.format(
        profile=profile_text,
        context=context_text,
        title=summary.get("title", "Untitled"),
        summary=summary.get("summary", "")[:1000],
        tags=" ".join(summary.get("tags", [])),
        score=score,
        domains=domains or "none",
    )

    client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)

    try:
        response = client.messages.create(
            model=HAIKU_MODEL,
            max_tokens=300,
            messages=[{"role": "user", "content": prompt}],
        )
        raw = response.content[0].text

        if cost_tracker:
            item_cost = cost_tracker.record(
                response.usage.input_tokens,
                response.usage.output_tokens,
                item_label=f"dossier:{summary.get('title', '')[:30]}",
                input_price=HAIKU_COST_PER_M_INPUT,
                output_price=HAIKU_COST_PER_M_OUTPUT,
            )
            print(f"  Dossier: {response.usage.input_tokens:,} in / {response.usage.output_tokens:,} out | Cost: ${item_cost:.4f}")

        return _parse_connections(raw)

    except Exception as e:
        print(f"  Dossier analysis error: {e}")
        return empty
