"""Shared test fixtures for ImportantDigest tests."""
import sys
from pathlib import Path

# Ensure project root is importable
sys.path.insert(0, str(Path(__file__).parent.parent))

import pytest


# ---------------------------------------------------------------------------
# Fixture: Syndication API responses for each tweet type
# ---------------------------------------------------------------------------

@pytest.fixture
def syndication_text_only():
    """Tweet with text only (no media) - based on bcherny tweet about Claude Code tips."""
    return {
        "text": "I've been using Claude Code for a few weeks now. Here are my top tips:\n\n1. Use CLAUDE.md for project context\n2. Be specific with instructions\n3. Use /compact to save context\n4. Review diffs carefully before accepting",
        "user": {"name": "Boris Cherny", "screen_name": "bcherny"},
        "entities": {"urls": []},
        "mediaDetails": [],
    }


@pytest.fixture
def syndication_image_tweet():
    """Tweet with images and text - based on hasantoxr tweet about Claude-Mem."""
    return {
        "text": "Introducing Claude-Mem: persistent memory for Claude that actually works.\n\nYour conversations, remembered across sessions.",
        "user": {"name": "Hasan", "screen_name": "hasantoxr"},
        "entities": {"urls": []},
        "mediaDetails": [
            {"type": "photo", "media_url_https": "https://pbs.twimg.com/media/example.jpg"},
        ],
    }


@pytest.fixture
def syndication_video_tweet():
    """Tweet with native X video - based on ai_for_success tweet about Hyperbrowser."""
    return {
        "text": "Hyperbrowser lets AI agents browse the web autonomously.\n\nWatch this quick demo:",
        "user": {"name": "AI For Success", "screen_name": "ai_for_success"},
        "entities": {"urls": []},
        "mediaDetails": [
            {"type": "video", "media_url_https": "https://pbs.twimg.com/ext_tw_video/example.mp4"},
        ],
    }


@pytest.fixture
def syndication_link_tweet():
    """Tweet with an embedded article URL."""
    return {
        "text": "Great new article on transformer architecture improvements",
        "user": {"name": "MLResearcher", "screen_name": "ml_researcher"},
        "entities": {
            "urls": [
                {
                    "expanded_url": "https://arxiv.org/abs/2401.12345",
                    "display_url": "arxiv.org/abs/2401.12345",
                },
            ],
        },
        "mediaDetails": [],
    }


@pytest.fixture
def syndication_quoted_tweet():
    """Tweet that quotes another tweet."""
    return {
        "text": "This is huge for AI safety!",
        "user": {"name": "SafetyFirst", "screen_name": "safety_first"},
        "entities": {"urls": []},
        "mediaDetails": [],
        "quoted_tweet": {
            "id_str": "5555555555",
            "text": "We're releasing our new alignment paper today.",
            "user": {"name": "Anthropic", "screen_name": "AnthropicAI"},
        },
    }


@pytest.fixture
def syndication_qt_with_video():
    """Tweet quoting a tweet that has a native X video."""
    return {
        "text": "This demo is incredible, check it out",
        "user": {"name": "TechFan", "screen_name": "techfan"},
        "entities": {"urls": []},
        "mediaDetails": [],
        "quoted_tweet": {
            "id_str": "6666666666",
            "text": "Here's what we built",
            "user": {"name": "Builder", "screen_name": "builder_dev"},
        },
    }


@pytest.fixture
def syndication_qt_with_video_full():
    """Full syndication response for the quoted tweet with video."""
    return {
        "text": "Here's what we built — a full end-to-end AI agent workflow",
        "user": {"name": "Builder", "screen_name": "builder_dev"},
        "entities": {
            "urls": [],
            "media": [
                {"expanded_url": "https://x.com/builder_dev/status/6666666666/video/1"},
            ],
        },
        "mediaDetails": [
            {"type": "video", "media_url_https": "https://video.twimg.com/ext/example.mp4"},
        ],
    }


@pytest.fixture
def syndication_qt_with_urls():
    """Tweet quoting a tweet that has embedded URLs."""
    return {
        "text": "Important thread on scaling laws",
        "user": {"name": "Researcher", "screen_name": "ml_res"},
        "entities": {"urls": []},
        "mediaDetails": [],
        "quoted_tweet": {
            "id_str": "7777777777",
            "text": "Our new paper on scaling laws",
            "user": {"name": "ScaleAI", "screen_name": "scale_ai"},
        },
    }


@pytest.fixture
def syndication_qt_with_urls_full():
    """Full syndication response for the quoted tweet with URLs."""
    return {
        "text": "Our new paper on scaling laws is now available on arxiv",
        "user": {"name": "ScaleAI", "screen_name": "scale_ai"},
        "entities": {
            "urls": [
                {"expanded_url": "https://arxiv.org/abs/2501.99999"},
            ],
        },
        "mediaDetails": [],
    }


@pytest.fixture
def syndication_x_article():
    """Tweet with an X Article (long-form post)."""
    return {
        "text": "I wrote about the future of AI agents",
        "user": {"name": "Thinker", "screen_name": "thinker_ai"},
        "entities": {
            "urls": [
                {"expanded_url": "https://x.com/i/article/1234567890"},
            ],
        },
        "mediaDetails": [],
        "article": {
            "title": "The Future of AI Agents",
            "preview_text": "AI agents are evolving rapidly. In this article I explore the three key trends.",
        },
    }


@pytest.fixture
def syndication_qt_no_id():
    """Tweet quoting another tweet without an id_str (edge case)."""
    return {
        "text": "Interesting take",
        "user": {"name": "Commenter", "screen_name": "commenter"},
        "entities": {"urls": []},
        "mediaDetails": [],
        "quoted_tweet": {
            "text": "Some opinion about markets.",
            "user": {"name": "Trader", "screen_name": "trader_x"},
        },
    }


# ---------------------------------------------------------------------------
# Fixture: Content items (as returned by ingest layer)
# ---------------------------------------------------------------------------

@pytest.fixture
def item_text():
    """A plain text content item (no URL)."""
    return {
        "source": "favorites.txt",
        "raw": "Claude Code is a great tool for building software projects quickly.",
        "url": None,
    }


@pytest.fixture
def item_tweet():
    """A tweet URL content item."""
    return {
        "source": "TwitterLinks.docx",
        "raw": "https://x.com/hasantoxr/status/2017989926428778985",
        "url": "https://x.com/hasantoxr/status/2017989926428778985",
    }


@pytest.fixture
def item_youtube():
    """A YouTube video URL content item."""
    return {
        "source": "favorites.txt",
        "raw": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
    }


@pytest.fixture
def item_article():
    """A generic article URL content item."""
    return {
        "source": "favorites.txt",
        "raw": "https://arxiv.org/abs/2401.12345",
        "url": "https://arxiv.org/abs/2401.12345",
    }


@pytest.fixture
def item_tweet_with_tracking():
    """A tweet URL with ?s=20 tracking parameter (regression test for rstrip bug)."""
    return {
        "source": "TwitterLinks.docx",
        "raw": "https://x.com/heyshrutimishra/status/2019106821244612810?s=20",
        "url": "https://x.com/heyshrutimishra/status/2019106821244612810",
    }


# ---------------------------------------------------------------------------
# Fixture: Claude API mock response
# ---------------------------------------------------------------------------

@pytest.fixture
def mock_claude_response():
    """A sample Claude summarization response in the expected format."""
    return """## Title
Claude-Mem: Persistent Memory for Claude

## Summary
Claude-Mem is a new tool that adds persistent memory capabilities to Claude. It enables conversations to be remembered across sessions, solving one of the key limitations of current AI assistants.

The tool works by storing conversation context in a local database and injecting relevant memories into new sessions automatically.

## Key Takeaways
- Claude-Mem adds persistent memory across Claude sessions
- Works with a local database for privacy
- Automatically injects relevant context into new conversations
- Addresses a major limitation of current AI chat interfaces

## Tags
#AI #Claude #Memory #Tools #Productivity"""
