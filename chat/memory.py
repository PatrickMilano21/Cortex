"""Chat memory — Layer 2 episodic memory management.

Generates conversation summaries via Haiku when conversations end (4+ messages).
Extracts episodic events (long-term memory) from conversations via two-phase
extract-then-reconcile pattern.
"""

from __future__ import annotations

import json
import logging
import re

import anthropic

from config import (
    HAIKU_MODEL,
    HAIKU_COST_PER_M_INPUT, HAIKU_COST_PER_M_OUTPUT,
    CHAT_SUMMARY_THRESHOLD,
)
from pydantic import ValidationError
from chat._client import get_client as _get_chat_client
from chat.schemas import ConversationSummary
from data.database import DigestDatabase
from summarize.cost_tracker import CostTracker

logger = logging.getLogger(__name__)

def _get_client() -> anthropic.Anthropic:
    """Get the shared Anthropic client (delegates to chat._client)."""
    return _get_chat_client()


SUMMARY_PROMPT = """Summarize this conversation. Be factual — describe what was discussed, NOT what it means about the user.

Respond with valid JSON only (no markdown fencing):
{{
  "topics_discussed": ["topic1", "topic2"],
  "key_outcomes": ["outcome1", "outcome2"],
  "follow_up_needed": ["follow-up1"],
  "summary_text": "One paragraph summary of what was discussed (max 300 chars)."
}}

RULES:
- Max 5 topics, 5 outcomes, 3 follow-ups
- summary_text max 300 characters
- Do NOT infer preferences or personality
- Be specific about what was discussed and decided

CONVERSATION:
{messages}"""


def end_conversation(
    conversation_id: int,
    db: DigestDatabase,
    cost_tracker: CostTracker | None = None,
) -> dict | None:
    """End a conversation and generate a summary if it has enough messages.

    Returns the summary dict, or None if below threshold or on error.
    """
    conv = db.get_conversation(conversation_id)
    if not conv:
        return None

    if conv["message_count"] < CHAT_SUMMARY_THRESHOLD:
        return None

    # Already has a summary
    if conv.get("summary"):
        return conv["summary"] if isinstance(conv["summary"], dict) else None

    # Get all messages for summary
    messages = db.get_conversation_messages(conversation_id, limit=100)
    if not messages:
        return None

    # Cap long conversations: keep first 10 + last 10 messages
    truncated = False
    if len(messages) > 20:
        messages = messages[:10] + messages[-10:]
        truncated = True

    # Format messages for prompt
    formatted = []
    for msg in messages:
        role = "User" if msg["role"] == "user" else "Assistant"
        formatted.append(f"{role}: {msg['content'][:500]}")
    messages_text = "\n\n".join(formatted)

    if truncated:
        messages_text = "[NOTE: Conversation was long — showing first 10 and last 10 messages.]\n\n" + messages_text
    prompt = SUMMARY_PROMPT.format(messages=messages_text)

    try:
        client = _get_client()
        response = client.messages.create(
            model=HAIKU_MODEL,
            max_tokens=512,
            messages=[{"role": "user", "content": prompt}],
        )
        raw = response.content[0].text

        # Track cost
        input_tokens = response.usage.input_tokens
        output_tokens = response.usage.output_tokens
        if cost_tracker:
            cost_tracker.record(
                input_tokens, output_tokens,
                item_label=f"chat_summary:{conversation_id}",
                input_price=HAIKU_COST_PER_M_INPUT,
                output_price=HAIKU_COST_PER_M_OUTPUT,
            )

        # Parse and validate — strip markdown fences via regex
        text = raw.strip()
        fence_match = re.search(r'```(?:json)?\s*\n?(.*?)```', text, re.DOTALL)
        if fence_match:
            text = fence_match.group(1).strip()

        parsed = json.loads(text)
        summary = ConversationSummary(**parsed)

        # Store as JSON in conversation
        summary_dict = summary.model_dump()
        db.update_conversation(conversation_id, summary=summary_dict)

        # Extract episodic events (best-effort, never blocks summary return)
        try:
            extracted = extract_episodic_events(
                conversation_id, summary_dict, messages_text, db,
                cost_tracker=cost_tracker,
            )
            if extracted:
                logger.info(
                    "Extracted %d episodic events from conversation %d",
                    len(extracted), conversation_id,
                )
        except Exception as e:
            logger.warning("Episodic extraction failed: %s", e)

        return summary_dict

    except (anthropic.APIError, json.JSONDecodeError, ValidationError) as e:
        logger.warning("Chat summary generation error: %s", e)
        return None
    except Exception as e:
        logger.warning("Unexpected summary error: %s", e)
        return None


# ---------------------------------------------------------------------------
# Episodic event extraction (two-phase: extract → reconcile)
# ---------------------------------------------------------------------------

EXTRACTION_PROMPT = """You are extracting long-term memory from a conversation. Extract ONLY facts that were explicitly stated or clearly decided — never infer preferences or opinions the user didn't express.

CONVERSATION SUMMARY:
{summary_text}
Topics: {topics}
Outcomes: {outcomes}

FULL CONVERSATION:
{messages}

Extract 0-3 episodic events. Each event must be something the user EXPLICITLY said, decided, or corrected. If nothing meets the bar, return an empty list.

Respond with valid JSON only (no markdown fencing):
{{
  "events": [
    {{
      "type": "preference|insight|workflow|correction|question_pattern",
      "topic": "Concise subject (max 80 chars)",
      "domain": "trading|engineering|career|learning|",
      "outcome": "What was stated/decided/corrected (max 200 chars)",
      "context": "Brief supporting quote or context from the conversation (max 150 chars)",
      "confidence": "high|medium|low",
      "reasoning": "Why this is worth remembering (1 sentence)"
    }}
  ]
}}

EVENT TYPES:
- preference: User explicitly stated they prefer/want/like/dislike something
- insight: User articulated a realization or conclusion about their work
- workflow: User described or decided on a specific process/approach
- correction: User corrected a misunderstanding or updated a previous statement
- question_pattern: User asked about a topic repeatedly (indicates ongoing interest)

CONFIDENCE (explain your reasoning BEFORE choosing):
- high: User explicitly and clearly stated this. Direct quote possible.
- medium: User clearly demonstrated this through actions/decisions in the conversation.
- low: Reasonable inference from context, but not directly stated.

EXAMPLES OF GOOD EXTRACTIONS:
Input: User says "I always want to use SQLite over Postgres for personal projects"
→ {{"type": "preference", "topic": "SQLite over Postgres for personal projects", "domain": "engineering", "outcome": "Prefers SQLite for personal projects, explicitly rejected Postgres", "confidence": "high", "reasoning": "Direct explicit preference statement"}}

Input: User says "The AI capex cycle is shifting from first to second order plays"
→ {{"type": "insight", "topic": "AI capex cycle shifting to 2nd order", "domain": "trading", "outcome": "Believes AI infrastructure spend is moving from hyperscalers to downstream beneficiaries", "confidence": "high", "reasoning": "Novel thesis articulation about market structure"}}

EXAMPLES OF BAD EXTRACTIONS (DO NOT DO THESE):
Input: User asks about trading strategies → DON'T extract "User is interested in trading" (already in profile, not new info)
Input: Assistant explains MCP servers → DON'T extract anything (assistant said it, not the user)
Input: User says "maybe we should try X" → DON'T extract as preference (vague, not a decision)

RULES:
- NEVER extract events from what the assistant said — only from what the USER explicitly stated
- Do NOT infer personality traits, emotional states, or unstated preferences
- Do NOT extract things already obvious from the user's profile (e.g., "interested in AI" — they clearly are)
- Skip events with vague qualifiers ("might", "probably", "seems like", "maybe")
- Topic must be specific and at least 15 characters
- 0 events is a valid and expected response for casual/short conversations
- Prefer fewer, high-quality events over many noisy ones"""


RECONCILIATION_PROMPT = """You are reviewing candidate memory events against existing stored memories.

For each candidate, decide:
- ADD: This is genuinely new information not captured in existing events
- SUPERSEDE: This updates/corrects an existing event (specify which one by ID)
- SKIP: This is already captured in existing events (duplicate or redundant)

EXISTING EVENTS:
{existing_events}

CANDIDATE EVENTS:
{candidate_events}

Respond with valid JSON only (no markdown fencing):
{{
  "decisions": [
    {{
      "candidate_index": 0,
      "action": "ADD|SUPERSEDE|SKIP",
      "supersedes_id": null,
      "reason": "Brief explanation"
    }}
  ]
}}"""


_VALID_EVENT_TYPES = {"preference", "insight", "workflow", "correction", "question_pattern"}
_VALID_DOMAINS = {"trading", "engineering", "career", "learning", ""}
_CONFIDENCE_MAP = {"high": 1.0, "medium": 0.8, "low": 0.65}


def extract_episodic_events(
    conversation_id: int,
    summary: dict,
    messages_text: str,
    db: DigestDatabase,
    cost_tracker: CostTracker | None = None,
) -> list[dict]:
    """Extract episodic events from a conversation via two-phase approach.

    Phase 1: Haiku extracts candidate events from conversation text.
    Phase 2: For each candidate, search existing events. If matches found,
             Haiku decides ADD / SUPERSEDE / SKIP in a single batch call.

    Returns list of saved event dicts. Empty list on error or no events.
    """
    # Budget check — need room for up to 2 Haiku calls
    if cost_tracker and cost_tracker.budget_remaining() < 0.004:
        logger.info("Skipping episodic extraction — budget low")
        return []

    try:
        # Phase 1: Extract candidates
        candidates = _extract_candidates(
            conversation_id, summary, messages_text, cost_tracker,
        )
        if not candidates:
            return []

        # Phase 2: Reconcile against existing events
        saved = _reconcile_and_save(
            conversation_id, candidates, db, cost_tracker,
        )
        return saved

    except (anthropic.APIError, json.JSONDecodeError) as e:
        logger.warning("Episodic extraction error: %s", e)
        return []
    except Exception as e:
        logger.warning("Unexpected episodic extraction error: %s", e)
        return []


def _extract_candidates(
    conversation_id: int,
    summary: dict,
    messages_text: str,
    cost_tracker: CostTracker | None,
) -> list[dict]:
    """Phase 1: Call Haiku to extract candidate events."""
    prompt = EXTRACTION_PROMPT.format(
        summary_text=summary.get("summary_text", ""),
        topics=", ".join(summary.get("topics_discussed", [])),
        outcomes=", ".join(summary.get("key_outcomes", [])),
        messages=messages_text,
    )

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
    if cost_tracker:
        cost_tracker.record(
            input_tokens, output_tokens,
            item_label=f"chat_events:{conversation_id}",
            input_price=HAIKU_COST_PER_M_INPUT,
            output_price=HAIKU_COST_PER_M_OUTPUT,
        )

    # Parse JSON — strip markdown fences
    text = raw.strip()
    fence_match = re.search(r'```(?:json)?\s*\n?(.*?)```', text, re.DOTALL)
    if fence_match:
        text = fence_match.group(1).strip()

    parsed = json.loads(text)
    events = parsed.get("events", [])
    if not isinstance(events, list):
        return []

    # Validate and normalize each candidate
    validated = []
    for event in events:
        if not isinstance(event, dict):
            continue
        if not event.get("type") or not event.get("topic"):
            continue

        # Quality gate: topic must be specific
        if len(event["topic"].strip()) < 15:
            continue

        # Normalize type
        if event["type"] not in _VALID_EVENT_TYPES:
            event["type"] = "preference"

        # Normalize domain
        if event.get("domain", "") not in _VALID_DOMAINS:
            event["domain"] = ""

        # Map confidence: discrete label → float
        raw_conf = event.get("confidence", "medium")
        mapped_conf = _CONFIDENCE_MAP.get(raw_conf, 0.8)

        # Confidence floor: reject "low" (0.65 < 0.7)
        if mapped_conf < 0.7:
            continue

        event["confidence"] = mapped_conf
        validated.append(event)

    return validated


def _reconcile_and_save(
    conversation_id: int,
    candidates: list[dict],
    db: DigestDatabase,
    cost_tracker: CostTracker | None,
) -> list[dict]:
    """Phase 2: Reconcile candidates against existing events, then save."""
    # Search for similar existing events for each candidate
    all_existing: dict[int, list[dict]] = {}  # candidate_index → matching events
    has_any_existing = False
    for i, candidate in enumerate(candidates):
        existing = db.search_episodic_events(candidate["topic"], limit=3)
        if existing:
            all_existing[i] = existing
            has_any_existing = True

    # If no existing events found, ADD all candidates directly
    if not has_any_existing:
        return _save_candidates(conversation_id, candidates, db)

    # Build reconciliation prompt and call Haiku
    existing_text = _format_existing_for_reconciliation(all_existing)
    candidate_text = _format_candidates_for_reconciliation(candidates)

    prompt = RECONCILIATION_PROMPT.format(
        existing_events=existing_text,
        candidate_events=candidate_text,
    )

    client = _get_client()
    response = client.messages.create(
        model=HAIKU_MODEL,
        max_tokens=512,
        messages=[{"role": "user", "content": prompt}],
    )
    raw = response.content[0].text

    # Track cost
    input_tokens = response.usage.input_tokens
    output_tokens = response.usage.output_tokens
    if cost_tracker:
        cost_tracker.record(
            input_tokens, output_tokens,
            item_label=f"chat_events_reconcile:{conversation_id}",
            input_price=HAIKU_COST_PER_M_INPUT,
            output_price=HAIKU_COST_PER_M_OUTPUT,
        )

    # Parse reconciliation decisions
    text = raw.strip()
    fence_match = re.search(r'```(?:json)?\s*\n?(.*?)```', text, re.DOTALL)
    if fence_match:
        text = fence_match.group(1).strip()

    parsed = json.loads(text)
    decisions = parsed.get("decisions", [])

    # Collect the set of existing event IDs we actually sent to the LLM
    valid_existing_ids: set[int] = set()
    for events in all_existing.values():
        for e in events:
            valid_existing_ids.add(e["id"])

    # Apply decisions (dedup by candidate_index to prevent double-processing)
    saved = []
    seen_indices: set[int] = set()
    for decision in decisions:
        if not isinstance(decision, dict):
            continue
        idx = decision.get("candidate_index")
        action = decision.get("action", "").upper()
        if idx is None or idx < 0 or idx >= len(candidates):
            continue
        if idx in seen_indices:
            continue
        seen_indices.add(idx)

        candidate = candidates[idx]

        if action == "ADD":
            event_id = _save_single_event(conversation_id, candidate, db)
            saved.append({"id": event_id, **candidate})

        elif action == "SUPERSEDE":
            supersedes_id = decision.get("supersedes_id")
            event_id = _save_single_event(conversation_id, candidate, db)
            # Only supersede if the ID is one we actually showed the LLM
            if (supersedes_id and isinstance(supersedes_id, int)
                    and supersedes_id in valid_existing_ids):
                db.supersede_episodic_event(supersedes_id, event_id)
            saved.append({"id": event_id, **candidate})

        # SKIP → do nothing

    return saved


def _save_candidates(
    conversation_id: int,
    candidates: list[dict],
    db: DigestDatabase,
) -> list[dict]:
    """Save all candidates directly (no reconciliation needed)."""
    saved = []
    for candidate in candidates:
        event_id = _save_single_event(conversation_id, candidate, db)
        saved.append({"id": event_id, **candidate})
    return saved


def _save_single_event(
    conversation_id: int,
    candidate: dict,
    db: DigestDatabase,
) -> int:
    """Save a single event to the database."""
    return db.save_episodic_event({
        "type": candidate["type"],
        "topic": candidate["topic"],
        "domain": candidate.get("domain", ""),
        "outcome": candidate.get("outcome", ""),
        "context": candidate.get("context", ""),
        "confidence": candidate.get("confidence", 0.8),
        "source_type": "conversation",
        "source_id": conversation_id,
    })


def _format_existing_for_reconciliation(
    all_existing: dict[int, list[dict]],
) -> str:
    """Format existing events for the reconciliation prompt."""
    lines = []
    seen_ids: set[int] = set()
    for events in all_existing.values():
        for e in events:
            if e["id"] in seen_ids:
                continue
            seen_ids.add(e["id"])
            lines.append(
                f"ID={e['id']}: [{e['type']}] {e['topic']} — {e.get('outcome', '')}"
            )
    return "\n".join(lines) if lines else "(none)"


def _format_candidates_for_reconciliation(candidates: list[dict]) -> str:
    """Format candidate events for the reconciliation prompt."""
    lines = []
    for i, c in enumerate(candidates):
        lines.append(
            f"Index {i}: [{c['type']}] {c['topic']} — {c.get('outcome', '')}"
        )
    return "\n".join(lines)
