"""Content Connection Analyzer — Call 3 in the pipeline.

Analyzes how content connects to the user's active projects and trends.

Security: follows two-call separation. This module only sees the sanitized
summary + profile data, never the raw extracted content.
"""
import logging
import re

logger = logging.getLogger(__name__)
from datetime import datetime
from pathlib import Path

import anthropic

from chat._client import get_client as _get_client
from config import CLAUDE_MODEL
from profile.profile_manager import ProfileManager
from summarize.cost_tracker import CostTracker


# ---------------------------------------------------------------------------
# Haiku prompt for connection analysis
# ---------------------------------------------------------------------------

CONNECTION_PROMPT = """You are a strategic analyst evaluating whether content is genuinely actionable for a specific person's projects. Your job is to be honest, not helpful — forced connections waste the user's time.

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

INSTRUCTIONS:
- Most content helps 0-1 projects. Maximum 2 project connections. If you're tempted to list 3+, you're forcing connections — pick only the 2 strongest or fewer.
- A real connection means: reading this content should change what the user DOES on the project this week. If it's just "related to the same topic," that's not a connection — skip it.
- Project names must match the user's actual active projects exactly.
- If no project is genuinely helped, say "None." This is the RIGHT answer most of the time.

WHAT MAKES A GOOD SUGGESTION:
- Good: "Add DeepSeek's RL reward-signal approach to your eval harness comparison doc — it's a third paradigm alongside supervised fine-tuning and RLHF that your current framework doesn't cover."
- Good: "The 22.3 vs 19.8 put/call skew data contradicts your current thesis that skew is compressing — update your vol dashboard assumptions."
- Bad: "Consider how this research could inform your AI engineering work." (vague, no specific action)
- Bad: "Integrate these findings into your pipeline." (which findings? which part of the pipeline? why?)
- Bad: "Track this as a signal for your trading strategy." (what signal? what would you actually change?)

WHAT MAKES A GOOD TREND SIGNAL:
A trend signal names a specific shift, who's driving it, and why it matters now. Not a restatement of the summary.
- Good: "Three major labs (DeepSeek, Google, Meta) have now published RL-only reasoning results in 6 months — the field is moving away from supervised demonstrations faster than expected, which matters for how you design eval pipelines."
- Bad: "AI reasoning capabilities are advancing." (restates the obvious)
- Bad: "This could have implications for the industry." (says nothing)

Respond in exactly this format:

## Project Connections
- ProjectName: [specific action — what to do, where to do it, and why this content changes it]
(or "None" if no project is genuinely helped — this is the right answer most of the time)

## Trend Signal
[What shift is happening, who's driving it, and why it matters to the user now — or "None" if the content doesn't reveal a broader pattern]"""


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

    # Cap project connections at 2 (LLM often over-connects)
    if len(result["project_connections"]) > 2:
        result["project_connections"] = result["project_connections"][:2]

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

    if cost_tracker and cost_tracker.budget_remaining() < 0.001:
        return empty

    client = _get_client()

    try:
        response = client.messages.create(
            model=CLAUDE_MODEL,
            max_tokens=800,
            messages=[{"role": "user", "content": prompt}],
        )
        raw = response.content[0].text

        if cost_tracker:
            item_cost = cost_tracker.record(
                response.usage.input_tokens,
                response.usage.output_tokens,
                item_label=f"dossier:{summary.get('title', '')[:30]}",
            )
            logger.info("Dossier: %s in / %s out | Cost: $%.4f", f"{response.usage.input_tokens:,}", f"{response.usage.output_tokens:,}", item_cost)

        return _parse_connections(raw)

    except Exception as e:
        logger.error("Dossier analysis error: %s", e)
        return empty
