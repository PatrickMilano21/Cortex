"""
Relevance Scorer - scores content against user profile.

Security: Two-call separation.
  Call 1 (summarizer.py): raw untrusted content → Claude → summary. No profile.
  Call 2 (this file): profile + sanitized summary → Claude Haiku → relevance score.
  Raw content NEVER shares a context window with profile data.
"""
import anthropic

from config import ANTHROPIC_API_KEY, HAIKU_MODEL, HAIKU_COST_PER_M_INPUT, HAIKU_COST_PER_M_OUTPUT
from profile.profile_manager import ProfileManager
from summarize.cost_tracker import CostTracker


RELEVANCE_PROMPT = """You are a relevance scoring system. Given a user profile and a content summary, score how relevant this content is to the user.

USER PROFILE:
{profile}

RELEVANT CONTEXT FROM USER'S DOCUMENTS:
{context}

CONTENT TO SCORE:
Title: {title}
Summary: {summary}
Tags: {tags}

Score this content's relevance on a scale of 1-10:
- 1-3: Low relevance, not related to user's interests or projects
- 4-6: Moderate relevance, tangentially related to interests
- 7-8: High relevance, directly related to active interests or projects
- 9-10: Critical, directly impacts an active project or decision

Respond in exactly this format:
Score: [number 1-10]
Priority: [skip/skim/read/must-read]
Reason: [1-2 sentences explaining why this is or isn't relevant to the user]
Domains: [comma-separated list of matching profile domains, or "none"]"""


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

    client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)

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
            print(f"  Relevance: {response.usage.input_tokens:,} in / {response.usage.output_tokens:,} out | Cost: ${item_cost:.4f}")

        return _parse_relevance(raw)

    except Exception as e:
        print(f"  Relevance scoring error: {e}")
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

    return result
