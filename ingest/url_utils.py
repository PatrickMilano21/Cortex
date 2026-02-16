"""Shared URL cleaning and hashing utilities.

Used by both data/database.py (dedup on save) and ingest/ readers (dedup on read).
"""
import hashlib
import re


def clean_url(url: str) -> str:
    """Strip common tracking parameters before hashing."""
    return re.sub(r'[?&]s=\d+$', '', url)


def url_hash(url: str) -> str:
    """Compute a 16-char hex hash of a normalized URL for dedup."""
    return hashlib.sha256(clean_url(url).encode()).hexdigest()[:16]
