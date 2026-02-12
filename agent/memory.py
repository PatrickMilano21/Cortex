"""Agent 2 Memory — 3-layer memory system for learning from user decisions.

Layer 1: Raw Events (agent_outcomes table) — every approve/reject with context
Layer 2: Computed Profile (agent_preference_profile table) — aggregated stats + patterns
Layer 3: Curated Insights (staging folder) — agent-written learned patterns (future)

Design reference: docs/reference/nge-memory-design.md
"""

from data.database import DigestDatabase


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
