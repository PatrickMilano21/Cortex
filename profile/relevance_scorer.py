"""
Relevance Scorer - scores content against user profile.

Security: Two-call separation.
  Call 1 (summarizer.py): raw untrusted content → Claude → summary. No profile.
  Call 2 (this file): profile + sanitized summary → Claude Haiku → relevance score.
  Raw content NEVER shares a context window with profile data.
"""
import logging

import anthropic

from chat._client import get_client as _get_client

logger = logging.getLogger(__name__)
from config import HAIKU_MODEL, HAIKU_COST_PER_M_INPUT, HAIKU_COST_PER_M_OUTPUT
from profile.profile_manager import ProfileManager
from summarize.cost_tracker import CostTracker


RELEVANCE_PROMPT = """You are a relevance scoring system for a personal intelligence briefing. Score how relevant this content is to the user — not whether it's interesting in general, but whether it matters to THIS person's active work and decisions.

USER PROFILE:
{profile}

RELEVANT CONTEXT FROM USER'S DOCUMENTS:
{context}

CONTENT TO SCORE:
Title: {title}
Summary: {summary}
Tags: {tags}

SCORING RUBRIC:
- 1-3: Not relevant. Different field, different problems, no connection to active work.
- 4-5: Loosely related. Same broad field but doesn't inform any specific project or decision.
- 6: Relevant but not urgent. Connects to an interest area but doesn't change what the user does this week.
- 7: Directly useful. Informs an active project or sharpens a current thesis. The user should read this.
- 8: Highly actionable. Contains specific data, techniques, or insights the user can apply immediately to active work.
- 9-10: Critical. Directly impacts an active decision, contradicts a current assumption, or reveals something the user needs to act on now.

CALIBRATION:
- A generic "AI is advancing" article for an AI engineer → 4 (too broad to be useful)
- A tutorial explaining fundamentals the user already knows (e.g. "how transformers work" for an AI engineer) → 4-5 (educational, not actionable — the user already knows this)
- An old/historical announcement with no new insights (e.g. a model release from 2+ years ago) → 4-5 (historical, nothing to act on)
- A blog post about RAG optimization for someone building a RAG system → 7 (directly useful technique)
- VIX term structure data for someone with an active vol trading thesis → 8 (actionable market data)
- A competitor launching a product identical to the user's project → 9 (critical strategic info)

Respond in exactly this format:
Score: [number 1-10]
Priority: [skip/skim/read/must-read]
Reason: [1-2 sentences: WHY this matters to the user and WHAT they should do with it. Not "this is relevant to AI interests" — say what specifically is useful and for which project or decision.]
Domains: [1-2 most directly relevant profile domains, or "none". Do NOT list every tangentially related domain — only the 1-2 where this content has genuine impact.]"""


def score_relevance(
    summary: dict,
    profile_manager: ProfileManager,
    cost_tracker: CostTracker | None = None,
) -> dict:
    """
    Score content relevance against user profile.

    Takes a summary dict (from summarize_content) and returns:
      score (1-10), priority (skip/skim/read/must-read), reason, domains
    """
    if not summary.get("summary") or summary.get("skipped"):
        return {
            "score": 0,
            "priority": "skip",
            "reason": "No summary available to score",
            "domains": [],
        }

    # --- Step 1: Fast domain filter ---
    domain_keywords = profile_manager.get_domain_keywords()
    search_text = (
        f"{summary.get('title', '')} {summary.get('summary', '')} "
        f"{' '.join(summary.get('tags', []))}"
    ).lower()

    matching_domains = []
    for domain, keywords in domain_keywords.items():
        matches = sum(1 for kw in keywords if kw in search_text)
        if matches >= 2:
            matching_domains.append(domain)

    # If zero domain overlap, skip the expensive API call
    if not matching_domains:
        return {
            "score": 1,
            "priority": "skip",
            "reason": "No domain overlap with profile interests",
            "domains": [],
        }

    # --- Step 2: Semantic search for deeper context ---
    context_results = profile_manager.search(search_text, n_results=3)
    if context_results:
        context_text = "\n---\n".join(r["text"][:500] for r in context_results)
    else:
        context_text = "No additional context available."

    # --- Step 3: Claude Haiku scoring call ---
    profile_text = profile_manager.get_profile_summary()

    prompt = RELEVANCE_PROMPT.format(
        profile=profile_text,
        context=context_text,
        title=summary.get("title", "Untitled"),
        summary=summary.get("summary", "")[:1000],
        tags=" ".join(summary.get("tags", [])),
    )

    client = _get_client()

    try:
        response = client.messages.create(
            model=HAIKU_MODEL,
            max_tokens=200,
            messages=[{"role": "user", "content": prompt}],
        )
        raw = response.content[0].text

        # Track cost with Haiku pricing
        if cost_tracker:
            item_cost = cost_tracker.record(
                response.usage.input_tokens,
                response.usage.output_tokens,
                item_label=f"relevance:{summary.get('title', '')[:30]}",
                input_price=HAIKU_COST_PER_M_INPUT,
                output_price=HAIKU_COST_PER_M_OUTPUT,
            )
            logger.info("Relevance: %s in / %s out | Cost: $%.4f", f"{response.usage.input_tokens:,}", f"{response.usage.output_tokens:,}", item_cost)

        return _parse_relevance(raw)

    except Exception as e:
        logger.error("Relevance scoring error: %s", e)
        return {
            "score": 5,
            "priority": "read",
            "reason": f"Scoring failed: {e}",
            "domains": matching_domains,
        }


def _parse_relevance(raw: str) -> dict:
    """Parse the structured relevance response."""
    result = {
        "score": 5,
        "priority": "read",
        "reason": "",
        "domains": [],
        "raw_response": raw,
    }

    for line in raw.strip().split("\n"):
        line = line.strip()
        if line.startswith("Score:"):
            try:
                result["score"] = max(1, min(10, int(line.split(":", 1)[1].strip())))
            except (ValueError, IndexError):
                pass
        elif line.startswith("Priority:"):
            priority = line.split(":", 1)[1].strip().lower()
            if priority in ("skip", "skim", "read", "must-read"):
                result["priority"] = priority
        elif line.startswith("Reason:"):
            result["reason"] = line.split(":", 1)[1].strip()
        elif line.startswith("Domains:"):
            domains_str = line.split(":", 1)[1].strip()
            if domains_str.lower() != "none":
                result["domains"] = [d.strip() for d in domains_str.split(",") if d.strip()]

    # --- Post-processing: enforce domain cap and priority-score alignment ---
    # Cap domains at 2 (LLM often over-lists)
    if len(result["domains"]) > 2:
        result["domains"] = result["domains"][:2]

    # Enforce deterministic priority from score (LLM is inconsistent)
    score = result["score"]
    if score <= 3:
        result["priority"] = "skip"
    elif score <= 5:
        result["priority"] = "skim"
    elif score <= 7:
        result["priority"] = "read"
    else:
        result["priority"] = "must-read"

    return result
