"""Chat retriever — Layer 3 semantic memory.

Wires existing FTS5 + vector store to produce numbered sources for citation.
"""

from __future__ import annotations

import logging

from chat.schemas import ChatSource
from data.database import DigestDatabase

logger = logging.getLogger(__name__)


def retrieve_sources(
    query: str,
    db: DigestDatabase,
    profile_manager=None,
    n_digest: int = 5,
    n_profile: int = 5,
    n_conversations: int = 3,
    n_episodic: int = 3,
) -> list[ChatSource]:
    """Search all four stores and return numbered ChatSource objects.

    1. Digest items via FTS5
    2. Profile chunks via vector store
    3. Past conversation summaries via FTS5
    4. Episodic events (long-term memory) via FTS5
    """
    sources: list[ChatSource] = []
    idx = 1

    # 1. Digest items
    digest_results = db.search(query, limit=n_digest)
    for item in digest_results:
        sources.append(ChatSource(
            index=idx,
            type="digest",
            id=item["id"],
            title=item.get("title", ""),
            snippet=_truncate(item.get("summary", ""), 200),
            score=item.get("relevance_score", 0),
        ))
        idx += 1

    # 2. Profile chunks
    if profile_manager:
        try:
            profile_results = profile_manager.search(query, n_results=n_profile)
            for chunk in profile_results:
                meta = chunk.get("metadata", {})
                score = round(1 - chunk.get("distance", 1.0), 3)
                if score <= 0.2:
                    continue  # filter out low-relevance chunks
                sources.append(ChatSource(
                    index=idx,
                    type="profile",
                    id=meta.get("source", ""),
                    title=meta.get("source", ""),
                    snippet=_truncate(chunk.get("text", ""), 200),
                    score=score,
                ))
                idx += 1
        except Exception as e:
            logger.warning("Profile vector store search failed: %s", e)

    # 3. Conversation summaries
    conv_results = db.search_conversation_summaries(query, limit=n_conversations)
    for conv in conv_results:
        summary = conv.get("summary")
        if isinstance(summary, dict):
            snippet = summary.get("summary_text", "")
        elif isinstance(summary, str):
            snippet = summary[:200]
        else:
            snippet = ""
        sources.append(ChatSource(
            index=idx,
            type="conversation",
            id=conv["id"],
            title=conv.get("title", ""),
            snippet=_truncate(snippet, 200),
        ))
        idx += 1

    # 4. Episodic events (long-term memory)
    if n_episodic > 0:
        event_results = db.search_episodic_events(query, limit=n_episodic)
        for event in event_results:
            if event.get("confidence", 1.0) < 0.5:
                continue
            sources.append(ChatSource(
                index=idx,
                type="episodic",
                id=event["id"],
                title=f"[{event['type']}] {event['topic']}",
                snippet=_truncate(event.get("outcome", "") or event.get("context", ""), 200),
                score=event.get("confidence", 1.0),
            ))
            idx += 1

    return sources


def format_sources_for_prompt(sources: list[ChatSource]) -> str:
    """Format sources as numbered entries for injection into the chat prompt."""
    if not sources:
        return "(No sources retrieved)"

    lines = []
    for s in sources:
        if s.type == "digest":
            lines.append(f"[{s.index}] (Digest #{s.id}) \"{s.title}\" — Score: {s.score}/10")
            lines.append(f"    {s.snippet}")
        elif s.type == "profile":
            lines.append(f"[{s.index}] (Profile: {s.title})")
            lines.append(f"    {s.snippet}")
        elif s.type == "conversation":
            lines.append(f"[{s.index}] (Past Chat #{s.id}) \"{s.title}\"")
            lines.append(f"    {s.snippet}")
        elif s.type == "episodic":
            lines.append(f"[{s.index}] (Memory: {s.title})")
            lines.append(f"    {s.snippet}")

    return "\n".join(lines)


def _truncate(text: str, max_len: int) -> str:
    """Truncate text to max_len characters with ellipsis."""
    if len(text) <= max_len:
        return text
    return text[:max_len - 3] + "..."
