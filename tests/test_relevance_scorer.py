"""Tests for profile.relevance_scorer."""
import sys
import json
from pathlib import Path
from unittest.mock import patch, MagicMock

sys.path.insert(0, str(Path(__file__).parent.parent))

import pytest


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def profile_manager_with_data(tmp_path):
    """ProfileManager with test profile and indexed documents."""
    from profile.profile_manager import ProfileManager
    from profile.vector_store import feature_hash_embed

    profile = {
        "name": "Patrick Milano",
        "summary": "PM and systems leader transitioning to AI engineering",
        "domains": {
            "engineering": {
                "description": "Building AI tools and learning modern patterns",
                "active_projects": [
                    {
                        "name": "ImportantDigest",
                        "status": "active",
                        "description": "Personal intelligence briefing system using Claude API",
                        "tech_stack": ["Python", "Claude API", "ChromaDB"],
                        "current_phase": "Adding profile system",
                    },
                    {
                        "name": "Morning Report",
                        "status": "active",
                        "description": "Automated pre-market briefing system",
                        "tech_stack": ["Python"],
                        "current_phase": "Iterating",
                    },
                ],
                "skills": ["Python", "Claude API", "web scraping"],
                "topics": ["AI agent architecture", "vector databases", "RAG pipelines"],
            },
            "trading": {
                "description": "Options trading and AI capex theme",
                "strategies": ["AI infrastructure capex thesis", "options vol-arb"],
                "key_themes": [
                    {
                        "name": "AI Capex Cycle",
                        "description": "Hyperscaler capital expenditure",
                        "tickers": ["AMZN", "GOOGL", "META"],
                    }
                ],
            },
            "career": {
                "description": "Transitioning from trading to AI engineering",
                "target_roles": [
                    {"tier": 0, "role": "FDE", "company": "OpenAI"},
                    {"tier": 1, "companies": ["Scale AI", "Hebbia"], "role_type": "AI Engineering"},
                ],
                "interview_pipelines": {
                    "ai_companies": ["Browserbase", "AgentSmyth"],
                    "hedge_funds": ["WallEye", "HRT"],
                },
            },
        },
        "interest_tags": {
            "high": ["AI agents", "LLM applications", "Claude API", "trading systems"],
            "low": ["blockchain"],
        },
    }

    profile_path = tmp_path / "profile.json"
    profile_path.write_text(json.dumps(profile), encoding="utf-8")

    chroma_path = tmp_path / "chroma_db"
    docs_path = tmp_path / "documents"
    docs_path.mkdir()

    # Add a test document for semantic search
    (docs_path / "projects.txt").write_text(
        "ImportantDigest is a personal intelligence briefing system. "
        "It ingests content from tweets, articles, and videos, classifies and extracts them, "
        "then summarizes via Claude and scores relevance against a user profile. "
        "Morning Report is an automated pre-market briefing system.",
        encoding="utf-8",
    )

    pm = ProfileManager(
        profile_path=profile_path,
        chroma_path=chroma_path,
        documents_path=docs_path,
        embed_fn=feature_hash_embed,
    )
    pm.index_document(docs_path / "projects.txt", domain="engineering")
    return pm


@pytest.fixture
def ai_summary():
    """A summary about AI agents - should be highly relevant."""
    return {
        "title": "Building Production AI Agents with Claude",
        "summary": "A deep dive into building production-ready AI agents using Claude API. "
                   "Covers agent architecture, tool use, memory systems, and RAG pipelines.",
        "takeaways": [
            "Use structured outputs for reliable agent behavior",
            "Implement memory with vector databases",
            "RAG pipelines improve accuracy for domain-specific tasks",
        ],
        "tags": ["#AI", "#Agents", "#Claude", "#RAG"],
        "raw_response": "",
        "skipped": False,
    }


@pytest.fixture
def cooking_summary():
    """A summary about cooking - should be low relevance."""
    return {
        "title": "The Best Sourdough Bread Recipe",
        "summary": "A comprehensive guide to making sourdough bread at home. "
                   "Covers starter maintenance, dough hydration, and baking techniques.",
        "takeaways": [
            "Feed your starter twice daily",
            "Use 75% hydration for beginners",
        ],
        "tags": ["#Cooking", "#Bread", "#Sourdough"],
        "raw_response": "",
        "skipped": False,
    }


@pytest.fixture
def trading_summary():
    """A summary about AI capex - should be relevant to trading domain."""
    return {
        "title": "Amazon Doubles AI Capex Spending to $200B",
        "summary": "Amazon announced plans to increase AI infrastructure capital expenditure "
                   "to $200 billion, driven by demand for cloud compute and AI services. "
                   "AMZN stock rose 3% on the news.",
        "takeaways": [
            "AMZN AI capex now at $200B annually",
            "Cloud compute demand driving infrastructure buildout",
        ],
        "tags": ["#AMZN", "#AI", "#Capex", "#CloudCompute"],
        "raw_response": "",
        "skipped": False,
    }


@pytest.fixture
def mock_haiku_response():
    """Mock response from Claude Haiku for relevance scoring."""
    mock_response = MagicMock()
    mock_response.content = [MagicMock(text=(
        "Score: 9\n"
        "Priority: must-read\n"
        "Reason: Directly relevant to ImportantDigest project and AI agent architecture learning.\n"
        "Domains: engineering, career"
    ))]
    mock_response.usage = MagicMock(input_tokens=500, output_tokens=50)
    return mock_response


# ---------------------------------------------------------------------------
# Fast domain filter tests
# ---------------------------------------------------------------------------

class TestDomainFilter:
    def test_ai_content_matches_engineering(self, ai_summary, profile_manager_with_data):
        """AI content should match engineering domain keywords."""
        from profile.relevance_scorer import score_relevance

        keywords = profile_manager_with_data.get_domain_keywords()
        search_text = f"{ai_summary['title']} {ai_summary['summary']}".lower()

        eng_matches = sum(1 for kw in keywords["engineering"] if kw in search_text)
        assert eng_matches >= 2, f"Expected >= 2 keyword matches, got {eng_matches}"

    def test_cooking_content_no_domain_match(self, cooking_summary, profile_manager_with_data):
        """Cooking content should not match any domain."""
        keywords = profile_manager_with_data.get_domain_keywords()
        search_text = f"{cooking_summary['title']} {cooking_summary['summary']}".lower()

        for domain, kws in keywords.items():
            matches = sum(1 for kw in kws if kw in search_text)
            assert matches < 2, f"Domain {domain} had {matches} matches - expected < 2"

    def test_trading_content_matches_trading(self, trading_summary, profile_manager_with_data):
        """Trading content should match trading domain."""
        keywords = profile_manager_with_data.get_domain_keywords()
        search_text = f"{trading_summary['title']} {trading_summary['summary']}".lower()

        trading_matches = sum(1 for kw in keywords["trading"] if kw in search_text)
        assert trading_matches >= 2


# ---------------------------------------------------------------------------
# Score relevance integration tests (mocked API)
# ---------------------------------------------------------------------------

class TestScoreRelevance:
    @patch("profile.relevance_scorer._get_client")
    def test_relevant_content_gets_high_score(self, mock_anthropic_cls, ai_summary, profile_manager_with_data, mock_haiku_response):
        from profile.relevance_scorer import score_relevance

        mock_client = MagicMock()
        mock_client.messages.create.return_value = mock_haiku_response
        mock_anthropic_cls.return_value = mock_client

        result = score_relevance(ai_summary, profile_manager_with_data)

        assert result["score"] == 9
        assert result["priority"] == "must-read"
        assert "ImportantDigest" in result["reason"]
        assert "engineering" in result["domains"]

    def test_irrelevant_content_skips_api(self, cooking_summary, profile_manager_with_data):
        """Cooking content should be filtered by domain keywords - no API call needed."""
        from profile.relevance_scorer import score_relevance

        result = score_relevance(cooking_summary, profile_manager_with_data)

        assert result["score"] == 1
        assert result["priority"] == "skip"
        assert "No domain overlap" in result["reason"]

    def test_skipped_summary_returns_zero(self, profile_manager_with_data):
        """A skipped summary should return score 0."""
        from profile.relevance_scorer import score_relevance

        skipped = {"title": "", "summary": "", "tags": [], "skipped": True}
        result = score_relevance(skipped, profile_manager_with_data)
        assert result["score"] == 0

    @patch("profile.relevance_scorer._get_client")
    def test_cost_tracking(self, mock_anthropic_cls, ai_summary, profile_manager_with_data, mock_haiku_response):
        """Verify that Haiku costs are tracked with Haiku pricing."""
        from profile.relevance_scorer import score_relevance
        from summarize.cost_tracker import CostTracker

        mock_client = MagicMock()
        mock_client.messages.create.return_value = mock_haiku_response
        mock_anthropic_cls.return_value = mock_client

        tracker = CostTracker(budget=1.0)
        score_relevance(ai_summary, profile_manager_with_data, cost_tracker=tracker)

        assert tracker.total_cost > 0
        assert len(tracker.items) == 1
        assert "relevance:" in tracker.items[0]["label"]


# ---------------------------------------------------------------------------
# Response parsing tests
# ---------------------------------------------------------------------------

class TestParseRelevance:
    def test_parse_complete_response(self):
        from profile.relevance_scorer import _parse_relevance

        raw = (
            "Score: 8\n"
            "Priority: must-read\n"
            "Reason: Directly related to the ImportantDigest project.\n"
            "Domains: engineering, career"
        )
        result = _parse_relevance(raw)
        assert result["score"] == 8
        assert result["priority"] == "must-read"
        assert result["reason"] == "Directly related to the ImportantDigest project."
        assert result["domains"] == ["engineering", "career"]

    def test_parse_low_score(self):
        from profile.relevance_scorer import _parse_relevance

        raw = (
            "Score: 2\n"
            "Priority: skip\n"
            "Reason: Not related to any active projects or interests.\n"
            "Domains: none"
        )
        result = _parse_relevance(raw)
        assert result["score"] == 2
        assert result["priority"] == "skip"
        assert result["domains"] == []

    def test_parse_clamps_score(self):
        from profile.relevance_scorer import _parse_relevance

        raw = "Score: 15\nPriority: read\nReason: test\nDomains: none"
        result = _parse_relevance(raw)
        assert result["score"] == 10  # Clamped to max

    def test_parse_malformed_response(self):
        from profile.relevance_scorer import _parse_relevance

        raw = "This is not the expected format at all."
        result = _parse_relevance(raw)
        # Should return defaults without crashing
        assert result["score"] == 5
        assert result["priority"] == "skim"  # score 5 → deterministic priority mapping


# ---------------------------------------------------------------------------
# Two-call separation test
# ---------------------------------------------------------------------------

class TestTwoCallSeparation:
    @patch("profile.relevance_scorer._get_client")
    def test_raw_content_not_in_scoring_prompt(self, mock_anthropic_cls, profile_manager_with_data, mock_haiku_response):
        """Verify that raw content never appears in the relevance scoring call."""
        from profile.relevance_scorer import score_relevance

        mock_client = MagicMock()
        mock_client.messages.create.return_value = mock_haiku_response
        mock_anthropic_cls.return_value = mock_client

        # The raw article text that was summarized
        raw_content = "THIS_IS_RAW_UNTRUSTED_CONTENT_THAT_SHOULD_NOT_APPEAR"

        # The summary (what the scorer sees - no raw content)
        summary = {
            "title": "Building AI Agent Architecture with Python and Claude API",
            "summary": "A deep dive into building agent architecture using Python pipelines and vector databases.",
            "tags": ["#AI", "#Agents", "#Python"],
            "raw_response": raw_content,  # This should NOT be sent to scorer
            "skipped": False,
        }

        score_relevance(summary, profile_manager_with_data)

        # Check the actual prompt sent to Haiku
        call_args = mock_client.messages.create.call_args
        prompt_text = call_args.kwargs["messages"][0]["content"]

        assert raw_content not in prompt_text, \
            "Raw untrusted content leaked into the relevance scoring prompt!"
