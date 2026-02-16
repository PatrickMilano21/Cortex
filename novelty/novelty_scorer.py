"""Novelty Scorer — Call 4 in the pipeline.

Detects new topics the user hasn't seen before. Two components:
  1. Algorithmic pre-screen (free): tag frequency + semantic distance
  2. Conditional Haiku call: fires only when algorithmic novelty >= 0.3

Security: follows two-call separation. This module only sees the sanitized
summary + profile interest tags, never the raw extracted content.
"""
import json
import logging
import math
import re

import anthropic

from chat._client import get_client as _get_client

logger = logging.getLogger(__name__)

# Cache for recent item embeddings to avoid re-embedding 50 summaries per call
_item_vecs_cache: dict = {"count": -1, "vecs": None}

from config import HAIKU_MODEL, HAIKU_COST_PER_M_INPUT, HAIKU_COST_PER_M_OUTPUT
from data.database import DigestDatabase
from summarize.cost_tracker import CostTracker


# ---------------------------------------------------------------------------
# Algorithmic novelty (free, no API calls)
# ---------------------------------------------------------------------------

def compute_tag_novelty(tags: list[str], db: DigestDatabase) -> float:
    """Tag frequency novelty: 1/(1+log(count)) per tag, averaged.

    Returns 0.0-1.0. Higher = more novel tags. Empty tags → 0.0.
    """
    if not tags:
        return 0.0

    db_tags = db.get_all_tags()

    scores = []
    for tag in tags:
        t = tag.strip().lower()
        if not t:
            continue
        count = db_tags.get(t, 0)
        if count == 0:
            scores.append(1.0)
        else:
            scores.append(1.0 / (1.0 + math.log(count)))
    return sum(scores) / len(scores) if scores else 0.0


def compute_semantic_novelty(
    summary_text: str,
    db: DigestDatabase,
    embed_fn=None,
) -> float:
    """Vector distance to nearest existing DB item.

    Returns 0.0-1.0. Higher = more semantically novel.
    Empty DB → 1.0 (maximally novel).

    embed_fn signature: (texts: list[str]) -> list[list[float]]
    """
    if not summary_text or not summary_text.strip():
        return 0.0

    if db.count() == 0:
        return 1.0

    # Get embeddings for this summary
    if embed_fn is None:
        try:
            from profile.vector_store import _openai_embed
            embed_fn = _openai_embed
        except ImportError:
            return 0.5  # Can't compute, return neutral

    try:
        import numpy as np
        query_vec = np.array(embed_fn([summary_text])[0])
    except Exception:
        return 0.5

    # Get recent items' summaries and compute distances (cached by DB count)
    current_count = db.count()
    if _item_vecs_cache["count"] == current_count and _item_vecs_cache["vecs"] is not None:
        item_vecs = _item_vecs_cache["vecs"]
    else:
        recent_items = db.list_items(limit=50)
        if not recent_items:
            return 1.0

        summaries = [item.get("summary", "") for item in recent_items if item.get("summary")]
        if not summaries:
            return 1.0

        try:
            item_vecs = embed_fn(summaries)
        except Exception:
            return 0.5
        _item_vecs_cache["count"] = current_count
        _item_vecs_cache["vecs"] = item_vecs

    min_distance = 1.0
    for vec_data in item_vecs:
        try:
            item_vec = np.array(vec_data)
            dot = np.dot(query_vec, item_vec)
            norm_q = np.linalg.norm(query_vec)
            norm_i = np.linalg.norm(item_vec)
            if norm_q > 0 and norm_i > 0:
                similarity = dot / (norm_q * norm_i)
                distance = 1.0 - similarity
                min_distance = min(min_distance, distance)
        except Exception:
            continue

    # Clamp to 0.0-1.0
    return max(0.0, min(1.0, min_distance))


def compute_algorithmic_novelty(
    tags: list[str],
    summary_text: str,
    db: DigestDatabase,
    embed_fn=None,
) -> float:
    """Combined: 0.6 * tag_novelty + 0.4 * semantic_novelty. Returns 0.0-1.0."""
    tag_score = compute_tag_novelty(tags, db)
    semantic_score = compute_semantic_novelty(summary_text, db, embed_fn=embed_fn)
    return 0.6 * tag_score + 0.4 * semantic_score


# ---------------------------------------------------------------------------
# Haiku prompt for novelty scoring (Call 4)
# ---------------------------------------------------------------------------

NOVELTY_PROMPT = """You are a novelty detection system. Given a content summary and the user's known interests, determine if this content introduces genuinely new topics the user hasn't tracked before.

USER'S KNOWN INTERESTS:
High: {high_tags}
Low: {low_tags}

RECENT DATABASE TAGS (last 30 items):
{recent_tags}

CONTENT TO EVALUATE:
Title: {title}
Summary: {summary}
Tags: {tags}

Algorithmic novelty signal: {alg_novelty:.2f}/1.00

SCORING RUBRIC:
- 1-3: Familiar territory, covers topics the user already tracks closely
- 4-5: Familiar topic but a meaningfully new angle, method, or data point within it
- 6-7: Adjacent area the user doesn't currently track but connects to existing interests
- 8-9: Genuinely new domain that could expand the user's knowledge map
- 10: Entirely new strategic domain with no overlap to current interests

CALIBRATION:
- Another article about RAG pipelines for someone who tracks AI engineering → 2 (familiar)
- RL-based reasoning (new method) for someone who tracks LLMs but not RL training → 5 (new angle on known topic)
- Robotics control systems for someone focused on software AI → 7 (adjacent new area)
- Biotech drug discovery for someone in finance/AI → 8 (genuinely new domain)

Respond in exactly this format:
Novelty: [number 1-10]
New Topics: [comma-separated list of genuinely new topics, or "none"]
Why It Matters: [1-2 sentences: name what's specifically new and what it could change for the user. Not "this is a new area" — say what the user hasn't seen before and why it's worth tracking.]

RULES FOR New Topics:
- Only suggest topics if the novelty score is 5 or higher. For scores 1-4, ALWAYS respond with "none".
- Topics should be specific enough to be useful but broad enough to recur. Think "category you'd create a folder for."
- Good: "Pure RL Training", "Synthetic Data Generation", "On-Device LLMs", "Volatility Surface Modeling"
- Bad: "AI Research" (too broad — covers everything), "DeepSeek-R1" (too narrow — one paper), "Reasoning Emergence" (too vague — what does tracking this mean?), "Software Development" (too generic)
- Do NOT suggest sub-topics of things the user already tracks. If the user tracks AI agents, don't suggest "Agent Memory Systems" — that's already covered.
- Maximum 2 topics per item."""


# ---------------------------------------------------------------------------
# Parse the structured response
# ---------------------------------------------------------------------------

def _parse_novelty(raw: str) -> dict:
    """Parse Haiku's structured novelty response."""
    result = {
        "score": 0,
        "new_topics": [],
        "reason": "",
    }

    if not raw or not raw.strip():
        return result

    for line in raw.strip().split("\n"):
        line = line.strip()
        if line.startswith("Novelty:"):
            try:
                result["score"] = max(1, min(10, int(line.split(":", 1)[1].strip())))
            except (ValueError, IndexError):
                pass
        elif line.startswith("New Topics:"):
            topics_str = line.split(":", 1)[1].strip()
            if topics_str.lower() != "none":
                result["new_topics"] = [
                    t.strip() for t in topics_str.split(",") if t.strip()
                ]
        elif line.startswith("Why It Matters:"):
            result["reason"] = line.split(":", 1)[1].strip()

    return result


# ---------------------------------------------------------------------------
# Call 4: Score novelty via Haiku (conditional)
# ---------------------------------------------------------------------------

def score_novelty(
    summary: dict,
    alg_novelty: float,
    profile_manager=None,
    db: DigestDatabase | None = None,
    cost_tracker: CostTracker | None = None,
) -> dict:
    """Call 4 (Haiku): novelty score + new topics.

    Skips API call if alg_novelty < 0.3 — returns algorithmic fallback instead.
    """
    empty = {"score": 0, "new_topics": [], "reason": ""}

    if not summary or not summary.get("summary"):
        return empty

    # Below threshold → algorithmic fallback (free)
    if alg_novelty < 0.3:
        return {
            "score": max(1, round(alg_novelty * 10)),
            "new_topics": [],
            "reason": "",
        }

    # Build context
    high_tags = ""
    low_tags = ""
    if profile_manager:
        try:
            profile = profile_manager.profile
            interest_tags = profile.get("interest_tags", {})
            high_tags = ", ".join(interest_tags.get("high", []))
            low_tags = ", ".join(interest_tags.get("low", []))
        except Exception:
            pass

    recent_tags = ""
    if db:
        try:
            recent_items = db.list_items(limit=30)
            all_tags = []
            for item in recent_items:
                all_tags.extend(item.get("tags", []))
            # Unique, sorted
            recent_tags = ", ".join(sorted(set(all_tags)))
        except Exception:
            pass

    prompt = NOVELTY_PROMPT.format(
        high_tags=high_tags or "(none set)",
        low_tags=low_tags or "(none set)",
        recent_tags=recent_tags or "(empty database)",
        title=summary.get("title", "Untitled"),
        summary=summary.get("summary", "")[:1000],
        tags=" ".join(summary.get("tags", [])),
        alg_novelty=alg_novelty,
    )

    # Check budget before calling (Haiku call is ~500 input tokens)
    if cost_tracker and cost_tracker.budget_remaining() < 0.001:
        return {
            "score": max(1, round(alg_novelty * 10)),
            "new_topics": [],
            "reason": "",
        }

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
                item_label=f"novelty:{summary.get('title', '')[:30]}",
                input_price=HAIKU_COST_PER_M_INPUT,
                output_price=HAIKU_COST_PER_M_OUTPUT,
            )
            logger.info("Novelty: %s in / %s out | Cost: $%.4f", f"{response.usage.input_tokens:,}", f"{response.usage.output_tokens:,}", item_cost)

        return _parse_novelty(raw)

    except Exception as e:
        logger.error("Novelty scoring error: %s", e)
        # Fall back to algorithmic score
        return {
            "score": max(1, round(alg_novelty * 10)),
            "new_topics": [],
            "reason": "",
        }


# ---------------------------------------------------------------------------
# Topic suggestions aggregation
# ---------------------------------------------------------------------------

def update_topic_suggestions(
    new_topics: list[str],
    item_id: int,
    db: DigestDatabase,
) -> None:
    """Upsert topics into topic_suggestions table. Auto-promotes at count >= 2."""
    for topic in new_topics:
        topic = topic.strip()
        if topic:
            db.upsert_topic_suggestion(topic, item_id)
