"""Agent 2 Scanner — find digest items that need suggestions."""

from data.database import DigestDatabase


def scan_for_new_items(
    db: DigestDatabase,
    min_score: int = 6,
    limit: int = 20,
) -> list[dict]:
    """Find high-score items not yet processed by Agent 2.

    Returns items with relevance_score >= min_score that have no
    agent_suggestions row yet, ordered by most recent first.
    """
    return db.get_unprocessed_items(min_score=min_score, limit=limit)
