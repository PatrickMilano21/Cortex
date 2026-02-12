"""Chat memory — Layer 2 episodic memory management.

Generates conversation summaries via Haiku when conversations end (4+ messages).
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

        return summary_dict

    except (anthropic.APIError, json.JSONDecodeError, ValidationError) as e:
        logger.warning("Chat summary generation error: %s", e)
        return None
    except Exception as e:
        logger.warning("Unexpected summary error: %s", e)
        return None
