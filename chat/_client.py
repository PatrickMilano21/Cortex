"""Shared Anthropic client singletons for all modules.

Centralizes client configuration (timeout, retries) in one place.
Provides both sync and async clients. All pipeline modules should
import get_client() from here instead of creating their own.
"""

from __future__ import annotations

import threading

import anthropic

from config import ANTHROPIC_API_KEY

_client: anthropic.Anthropic | None = None
_async_client: anthropic.AsyncAnthropic | None = None
_lock = threading.Lock()


def get_client() -> anthropic.Anthropic:
    """Return the module-level sync Anthropic client, creating it if needed."""
    global _client
    if _client is None:
        with _lock:
            if _client is None:
                _client = anthropic.Anthropic(
                    api_key=ANTHROPIC_API_KEY,
                    timeout=120.0,
                    max_retries=1,
                )
    return _client


def get_async_client() -> anthropic.AsyncAnthropic:
    """Return the module-level async Anthropic client, creating it if needed."""
    global _async_client
    if _async_client is None:
        with _lock:
            if _async_client is None:
                _async_client = anthropic.AsyncAnthropic(
                    api_key=ANTHROPIC_API_KEY,
                    timeout=120.0,
                    max_retries=1,
                )
    return _async_client
