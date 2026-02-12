"""Shared Anthropic client singleton for the chat module.

Centralizes client configuration (timeout, retries) in one place.
"""

from __future__ import annotations

import anthropic

from config import ANTHROPIC_API_KEY

_client: anthropic.Anthropic | None = None


def get_client() -> anthropic.Anthropic:
    """Return the module-level Anthropic client, creating it if needed."""
    global _client
    if _client is None:
        _client = anthropic.Anthropic(
            api_key=ANTHROPIC_API_KEY,
            timeout=120.0,
            max_retries=1,
        )
    return _client
