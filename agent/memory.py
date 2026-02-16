"""Agent 2 Memory — 3-layer memory system for learning from user decisions.

Layer 1: Raw Events (agent_outcomes table) — every approve/reject with context
Layer 2: Computed Profile (agent_preference_profile table) — aggregated stats + patterns
Layer 3: Curated Insights (agent_curated_insights table + learned-patterns.md export)
         — Haiku-generated human-readable generalizations synthesized from Layers 1+2.
         Regenerated when outcome count or pattern hash changes past threshold.

Design reference: docs/reference/nge-memory-design.md
"""

import hashlib
import json
import logging
import re

import anthropic

from chat._client import get_client as _get_client
from config import HAIKU_MODEL, HAIKU_COST_PER_M_INPUT, HAIKU_COST_PER_M_OUTPUT
from data.database import DigestDatabase
from summarize.cost_tracker import CostTracker

logger = logging.getLogger(__name__)

# Staging root for markdown export (same as executor)
STAGING_ROOT = __import__("pathlib").Path.home() / "Desktop" / "Agent2_Staging"


# ---------------------------------------------------------------------------
# Layer 1: Record outcomes with full context
# ---------------------------------------------------------------------------

def record_outcome(
    suggestion: dict,
    outcome: str,
    user_reason: str | None,
    db: DigestDatabase,
) -> int:
    """Record an approve/reject outcome with rich context.

    Stores the suggestion title, source item title, and target path
    alongside the outcome so the agent can learn from specific decisions
    without re-querying the full suggestion.

    Args:
        suggestion: The full suggestion dict (from db.get_suggestion).
        outcome: 'approved', 'rejected', or 'edited_then_approved'.
        user_reason: Optional reason from the user.
        db: Database instance.

    Returns the outcome row ID.
    """
    outcome_record = {
        "suggestion_id": suggestion["id"],
        "outcome": outcome,
        "user_reason": user_reason,
        "suggestion_type": suggestion["suggestion_type"],
        "domain": suggestion["domain"],
        "confidence": suggestion["confidence"],
        "suggestion_title": suggestion.get("title", ""),
        "source_item_title": suggestion.get("source_title", ""),
        "target_path": suggestion.get("target_path", ""),
    }
    outcome_id = db.save_outcome(outcome_record)

    # Update Layer 2 incrementally
    _update_profile(db)

    return outcome_id


# ---------------------------------------------------------------------------
# Layer 2: Computed preference profile
# ---------------------------------------------------------------------------

def _update_profile(db: DigestDatabase) -> None:
    """Recompute the preference profile from all outcomes."""
    outcomes = db.list_outcomes(limit=500)
    if not outcomes:
        return

    acceptance_stats: dict = {}
    domain_stats: dict = {}

    for o in outcomes:
        stype = o["suggestion_type"]
        domain = o["domain"]
        is_accepted = o["outcome"] in ("approved", "edited_then_approved")

        # By type
        if stype not in acceptance_stats:
            acceptance_stats[stype] = {"accepted": 0, "rejected": 0, "rate": 0.0}
        if is_accepted:
            acceptance_stats[stype]["accepted"] += 1
        else:
            acceptance_stats[stype]["rejected"] += 1

        # By domain
        if domain not in domain_stats:
            domain_stats[domain] = {"accepted": 0, "rejected": 0, "rate": 0.0}
        if is_accepted:
            domain_stats[domain]["accepted"] += 1
        else:
            domain_stats[domain]["rejected"] += 1

    # Compute rates and confidence
    for stats_dict in (acceptance_stats, domain_stats):
        for key, data in stats_dict.items():
            total = data["accepted"] + data["rejected"]
            data["rate"] = data["accepted"] / total if total > 0 else 0.0
            data["confidence"] = (
                "high" if total >= 10 else "medium" if total >= 5 else "low"
            )

    patterns = _detect_patterns(acceptance_stats, domain_stats)

    db.update_preference_profile(
        acceptance_stats=acceptance_stats,
        domain_stats=domain_stats,
        patterns=patterns,
        total_outcomes=len(outcomes),
    )

    # Layer 3: conditionally regenerate curated insights
    if _should_regenerate_insights(db, len(outcomes), patterns):
        try:
            generate_curated_insights(db)
        except Exception:
            logger.warning("Layer 3 insight generation failed", exc_info=True)


def _detect_patterns(acceptance_stats: dict, domain_stats: dict) -> dict:
    """Detect behavioral patterns from acceptance stats."""
    patterns: dict = {}

    add_types = ["update_thesis", "update_doc", "create_note", "add_to_list", "prep_material"]
    remove_types = ["flag_for_review"]

    add_accepted = sum(
        acceptance_stats.get(t, {}).get("accepted", 0) for t in add_types
    )
    add_total = sum(
        acceptance_stats.get(t, {}).get("accepted", 0) +
        acceptance_stats.get(t, {}).get("rejected", 0)
        for t in add_types
    )
    remove_accepted = sum(
        acceptance_stats.get(t, {}).get("accepted", 0) for t in remove_types
    )
    remove_total = sum(
        acceptance_stats.get(t, {}).get("accepted", 0) +
        acceptance_stats.get(t, {}).get("rejected", 0)
        for t in remove_types
    )

    if add_total >= 5 and remove_total >= 3:
        add_rate = add_accepted / add_total if add_total else 0
        remove_rate = remove_accepted / remove_total if remove_total else 0
        if add_rate > remove_rate + 0.2:
            patterns["prefers_additions"] = True

    for domain, data in domain_stats.items():
        total = data["accepted"] + data["rejected"]
        if total >= 5:
            if data["rate"] >= 0.8:
                patterns[f"strong_preference_{domain}"] = True
            elif data["rate"] <= 0.2:
                patterns[f"avoid_{domain}"] = True

    for stype, data in acceptance_stats.items():
        total = data["accepted"] + data["rejected"]
        if total >= 5 and data["rate"] <= 0.1:
            patterns[f"never_{stype}"] = True

    return patterns


# ---------------------------------------------------------------------------
# Pre-suggestion memory check
# ---------------------------------------------------------------------------

def get_memory_context_for_prompt(db: DigestDatabase) -> str:
    """Build rich memory context for the suggestion prompt.

    Includes:
    1. Aggregate preference patterns (from Layer 2)
    2. Recent specific outcomes (from Layer 1) — so the agent can see
       "you rejected X yesterday because Y"
    3. High-signal rejection reasons — so the agent avoids repeating mistakes

    Returns a formatted string for injection into the Haiku prompt.
    """
    parts: list[str] = []

    # --- Layer 2: Aggregate stats ---
    profile = db.get_preference_profile()
    if profile:
        stats = profile.get("acceptance_stats", {})
        for stype, data in stats.items():
            if isinstance(data, dict) and data.get("rate") is not None:
                total = data.get("accepted", 0) + data.get("rejected", 0)
                if total > 0:
                    parts.append(f"- {stype}: {data['rate']:.0%} acceptance ({total} decisions)")

        patterns = profile.get("patterns", {})
        if patterns:
            pattern_strs = []
            for k, v in patterns.items():
                if v:
                    readable = k.replace("_", " ").replace("strong preference", "prefers")
                    pattern_strs.append(readable)
            if pattern_strs:
                parts.append(f"- Learned patterns: {', '.join(pattern_strs)}")
    else:
        parts.append("(no history yet -- first run)")

    # --- Layer 3: Curated insights ---
    curated = db.get_curated_insights()
    if curated and curated.get("insights"):
        parts.append("")
        parts.append("CURATED INSIGHTS (learned from your past decisions):")
        for insight in curated["insights"]:
            confidence = insight.get("confidence", "medium").upper()
            parts.append(f"- [{confidence}] {insight['text']}")

    # --- Layer 1: Recent specific decisions ---
    recent = db.get_recent_outcomes_for_prompt(limit=10)
    if recent:
        parts.append("")
        parts.append("RECENT DECISIONS (most recent first):")
        for o in recent:
            action = "APPROVED" if o["outcome"] in ("approved", "edited_then_approved") else "REJECTED"
            line = f"- {action} [{o['suggestion_type']}] \"{o.get('suggestion_title', '?')}\" ({o['domain']})"
            if o.get("user_reason"):
                line += f" -- reason: \"{o['user_reason']}\""
            parts.append(line)

    # --- Rejection analysis: what to avoid ---
    rejections = db.search_outcomes(outcome="rejected", limit=10)
    if rejections:
        rejection_types = {}
        for r in rejections:
            key = f"{r['suggestion_type']}:{r['domain']}"
            rejection_types[key] = rejection_types.get(key, 0) + 1
        hot_rejections = [k for k, v in rejection_types.items() if v >= 2]
        if hot_rejections:
            parts.append("")
            parts.append(f"AVOID: frequently rejected combinations: {', '.join(hot_rejections)}")

    return "\n".join(parts)


# ---------------------------------------------------------------------------
# Layer 3: Curated Insights
# ---------------------------------------------------------------------------

INSIGHT_GENERATION_PROMPT = """You are analyzing a user's decision history for a suggestion agent. Based on the \
aggregate statistics and specific recent decisions below, generate curated insights.

AGGREGATE PROFILE:
{profile_summary}

DETECTED PATTERNS:
{patterns}

RECENT DECISIONS (last 30):
{recent_decisions}

Generate 3-8 insights. Each should be a generalizable observation — not restating \
a statistic, but identifying WHY the user behaves this way and what the agent should \
do differently.

Respond with valid JSON only (no markdown fencing):
[
  {{
    "category": "preference|avoidance|style|temporal|cross_domain",
    "text": "Human-readable insight (1-2 sentences, max 200 chars)",
    "confidence": "high|medium|low",
    "supporting_evidence": "Brief evidence (max 150 chars)"
  }}
]

RULES:
- Each insight must be actionable — tell the agent what to DO
- Confidence: high = 10+ decisions support it, medium = 5-9, low = <5
- Do NOT repeat raw statistics — synthesize behavioral observations
- Weight user_reasons heavily — they reveal intent
- Look for contradictions or nuances
- If data is sparse (<15 total outcomes), generate 3-4 insights with lower confidence"""


def _compute_patterns_hash(patterns: dict) -> str:
    """Deterministic hash of pattern dict for change detection."""
    serialized = json.dumps(patterns, sort_keys=True)
    return hashlib.sha256(serialized.encode()).hexdigest()[:16]


def _should_regenerate_insights(
    db: DigestDatabase, current_outcomes: int, current_patterns: dict,
) -> bool:
    """Check if curated insights should be regenerated.

    Triggers (OR logic):
    1. No insights exist yet AND total outcomes >= 10
    2. 10+ new outcomes since last generation
    3. Patterns hash changed (new pattern detected/removed)
    """
    state = db.get_insights_generation_state()

    if state is None:
        # No insights exist — generate at 10+ outcomes
        return current_outcomes >= 10

    count_at_gen = state["outcome_count_at_generation"]
    old_hash = state["patterns_hash"]
    new_hash = _compute_patterns_hash(current_patterns)

    # Count threshold: 10+ new outcomes since last generation
    if current_outcomes - count_at_gen >= 10:
        return True

    # Patterns changed
    if new_hash != old_hash:
        return True

    return False


def generate_curated_insights(
    db: DigestDatabase,
    cost_tracker: CostTracker | None = None,
) -> list[dict] | None:
    """Generate Layer 3 curated insights via Haiku.

    Reads Layer 2 profile + Layer 1 recent outcomes, calls Haiku to synthesize
    human-readable insights, saves to DB, and exports markdown.

    Returns the list of insight dicts, or None if skipped/errored.
    """
    # Load Layer 2 profile
    profile = db.get_preference_profile()
    if not profile:
        return None

    # Build profile summary for the prompt
    parts = []
    stats = profile.get("acceptance_stats", {})
    for stype, data in stats.items():
        if isinstance(data, dict):
            total = data.get("accepted", 0) + data.get("rejected", 0)
            if total > 0:
                parts.append(f"- {stype}: {data.get('rate', 0):.0%} acceptance ({total} decisions)")
    domain_stats = profile.get("domain_stats", {})
    for domain, data in domain_stats.items():
        if isinstance(data, dict):
            total = data.get("accepted", 0) + data.get("rejected", 0)
            if total > 0:
                parts.append(f"- {domain}: {data.get('rate', 0):.0%} acceptance ({total} decisions)")
    profile_summary = "\n".join(parts) if parts else "(no aggregate data)"

    patterns = profile.get("patterns", {})
    patterns_str = json.dumps(patterns, indent=2) if patterns else "(none detected)"

    # Load recent 30 outcomes
    recent = db.get_recent_outcomes_for_prompt(limit=30)
    recent_lines = []
    for o in recent:
        action = "APPROVED" if o["outcome"] in ("approved", "edited_then_approved") else "REJECTED"
        line = f"- {action} [{o['suggestion_type']}] \"{o.get('suggestion_title', '?')}\" ({o['domain']})"
        if o.get("user_reason"):
            line += f" — reason: \"{o['user_reason']}\""
        recent_lines.append(line)
    recent_decisions = "\n".join(recent_lines) if recent_lines else "(no recent decisions)"

    prompt = INSIGHT_GENERATION_PROMPT.format(
        profile_summary=profile_summary,
        patterns=patterns_str,
        recent_decisions=recent_decisions,
    )

    # Budget check
    if cost_tracker and cost_tracker.budget_remaining() < 0.002:
        return None

    try:
        client = _get_client()
        response = client.messages.create(
            model=HAIKU_MODEL,
            max_tokens=1024,
            messages=[{"role": "user", "content": prompt}],
        )
        raw = response.content[0].text

        # Track cost
        input_tokens = response.usage.input_tokens
        output_tokens = response.usage.output_tokens
        cost = 0.0
        if cost_tracker:
            cost = cost_tracker.record(
                input_tokens, output_tokens,
                item_label="agent:insights",
                input_price=HAIKU_COST_PER_M_INPUT,
                output_price=HAIKU_COST_PER_M_OUTPUT,
            )
        else:
            cost = (
                input_tokens * HAIKU_COST_PER_M_INPUT / 1_000_000
                + output_tokens * HAIKU_COST_PER_M_OUTPUT / 1_000_000
            )

        # Parse JSON — strip markdown fences if Haiku adds them
        text = raw.strip()
        fence_match = re.search(r'```(?:json)?\s*\n?(.*?)```', text, re.DOTALL)
        if fence_match:
            text = fence_match.group(1).strip()
        insights = json.loads(text)

        if not isinstance(insights, list):
            logger.warning("Layer 3: expected list, got %s", type(insights).__name__)
            return None

        # Validate each insight has required fields
        valid_categories = {"preference", "avoidance", "style", "temporal", "cross_domain"}
        valid_confidences = {"high", "medium", "low"}
        validated = []
        for ins in insights:
            if not isinstance(ins, dict):
                continue
            if not ins.get("text") or not ins.get("category"):
                continue
            # Normalize category/confidence
            if ins["category"] not in valid_categories:
                ins["category"] = "preference"
            if ins.get("confidence") not in valid_confidences:
                ins["confidence"] = "medium"
            validated.append(ins)

        if not validated:
            return None

        # Save to DB
        total_outcomes = profile.get("total_outcomes", 0)
        patterns_hash = _compute_patterns_hash(patterns)
        db.save_curated_insights(
            insights=validated,
            outcome_count=total_outcomes,
            patterns_hash=patterns_hash,
            cost_usd=cost,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
        )

        # Export markdown
        _export_insights_markdown(validated, total_outcomes)

        return validated

    except (json.JSONDecodeError, KeyError) as e:
        logger.warning("Layer 3 insight parse error: %s", e)
        return None
    except Exception as e:
        logger.warning("Layer 3 insight generation error: %s", e)
        return None


def _export_insights_markdown(insights: list[dict], total_outcomes: int) -> None:
    """Write curated insights to a human-readable markdown file.

    File: ~/Desktop/Agent2_Staging/learned-patterns.md
    Groups insights by category with confidence badges.
    """
    from datetime import datetime

    now = datetime.now().strftime("%Y-%m-%d %H:%M")

    lines = [
        "# Agent 2: Learned Patterns",
        "",
        f"_Last updated: {now} | Based on {total_outcomes} decisions_",
        "",
    ]

    # Group by category
    category_labels = {
        "preference": "Preferences",
        "avoidance": "Avoidances",
        "style": "Style",
        "temporal": "Temporal Shifts",
        "cross_domain": "Cross-Domain",
    }
    grouped: dict[str, list[dict]] = {}
    for ins in insights:
        cat = ins.get("category", "preference")
        grouped.setdefault(cat, []).append(ins)

    # Output in canonical order
    for cat_key in ("preference", "avoidance", "style", "temporal", "cross_domain"):
        cat_insights = grouped.get(cat_key, [])
        if not cat_insights:
            continue
        lines.append(f"## {category_labels.get(cat_key, cat_key)}")
        for ins in cat_insights:
            conf = ins.get("confidence", "medium").upper()
            lines.append(f"- **[{conf}]** {ins['text']}")
            evidence = ins.get("supporting_evidence", "")
            if evidence:
                lines.append(f"  _Evidence: {evidence}_")
        lines.append("")

    # Write file
    STAGING_ROOT.mkdir(parents=True, exist_ok=True)
    output_path = STAGING_ROOT / "learned-patterns.md"
    output_path.write_text("\n".join(lines), encoding="utf-8")
