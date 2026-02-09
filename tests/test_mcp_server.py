"""Tests for the MCP server (mcp_server.py)."""
import pytest
from unittest.mock import patch, MagicMock

from data.database import DigestDatabase
import mcp_server


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def reset_globals():
    """Reset module-level globals between tests."""
    mcp_server._db = None
    mcp_server._pm = None
    yield
    mcp_server._db = None
    mcp_server._pm = None


@pytest.fixture
def test_db(tmp_path):
    """Create a temporary DigestDatabase and wire it into mcp_server."""
    db = DigestDatabase(tmp_path / "test.db")
    mcp_server._db = db
    yield db
    db.close()


def _insert_sample(db: DigestDatabase, **overrides) -> int:
    """Insert a sample item and return its ID."""
    item = {
        "url": "https://example.com/article",
        "content_type": "link",
        "title": "AI Capex Spending Surge",
        "summary": "Big tech companies are increasing capital expenditure on AI infrastructure.",
        "takeaways": ["GPU demand rising", "Data center buildout accelerating"],
        "tags": ["#AI", "#Capex", "#Infrastructure"],
        "relevance_score": 9,
        "relevance_priority": "must-read",
        "relevance_reason": "Directly related to AI infrastructure investing",
        "relevance_domains": ["trading", "engineering"],
        "source_file": "input/links.txt",
        "markdown_file": "2026-02-08_ai-capex-spending-surge.md",
        "extracted_text": "Full article text goes here..." + ("x" * 200),
        "input_tokens": 1500,
        "output_tokens": 400,
        "cost": 0.0105,
        "project_connections": [{"project": "ImportantDigest", "suggestion": "Use for RAG context"}],
        "trend_signal": "AI capex spending accelerating across hyperscalers",
    }
    item.update(overrides)
    return db.save_item(item)


# ===========================================================================
# TestDigestSearch
# ===========================================================================

class TestDigestSearch:
    def test_search_returns_results(self, test_db):
        _insert_sample(test_db)
        result = mcp_server.digest_search("AI capex")
        assert "AI Capex Spending Surge" in result
        assert "1 result" in result

    def test_search_no_results_no_profile(self, test_db):
        """No digest hits + no profile manager → plain 'No results'."""
        _insert_sample(test_db)
        with patch.object(mcp_server, "_get_profile_manager", return_value=None):
            result = mcp_server.digest_search("quantum computing")
        assert "No results" in result

    def test_search_fallback_to_profile(self, test_db):
        """No digest hits but profile has relevant docs → fallback results."""
        _insert_sample(test_db)
        mock_pm = MagicMock()
        mock_pm.collection.count.return_value = 757
        mock_pm.search.return_value = [
            {
                "text": "Quantum computing impact on cryptography and trading systems",
                "metadata": {"source": "engineering/quantum.txt", "domain": "engineering"},
                "distance": 0.42,
            }
        ]
        mcp_server._pm = mock_pm
        result = mcp_server.digest_search("quantum computing")
        assert "No digest items found" in result
        assert "profile documents mention" in result
        assert "quantum.txt" in result
        assert "engineering" in result
        assert "0.420" in result
        assert "digest_process" in result

    def test_search_fallback_empty_profile(self, test_db):
        """No digest hits + profile search also empty → plain 'No results'."""
        _insert_sample(test_db)
        mock_pm = MagicMock()
        mock_pm.collection.count.return_value = 757
        mock_pm.search.return_value = []
        mcp_server._pm = mock_pm
        result = mcp_server.digest_search("quantum computing")
        assert "No results" in result

    def test_search_fallback_profile_error(self, test_db):
        """No digest hits + profile search throws → graceful fallback."""
        _insert_sample(test_db)
        mock_pm = MagicMock()
        mock_pm.collection.count.return_value = 757
        mock_pm.search.side_effect = RuntimeError("embedding API down")
        mcp_server._pm = mock_pm
        result = mcp_server.digest_search("quantum computing")
        assert "No results" in result

    def test_search_no_fallback_when_digest_has_results(self, test_db):
        """When FTS5 returns results, profile fallback should NOT run."""
        _insert_sample(test_db)
        mock_pm = MagicMock()
        mock_pm.collection.count.return_value = 757
        mcp_server._pm = mock_pm
        result = mcp_server.digest_search("AI capex")
        assert "AI Capex Spending Surge" in result
        # Profile search should not have been called
        mock_pm.search.assert_not_called()

    def test_search_empty_query(self, test_db):
        result = mcp_server.digest_search("")
        assert "provide a search query" in result.lower()

    def test_search_limit(self, test_db):
        for i in range(5):
            _insert_sample(test_db, url=f"https://example.com/{i}",
                           title=f"AI Article {i}")
        result = mcp_server.digest_search("AI", limit=3)
        assert "3 results" in result


# ===========================================================================
# TestDigestList
# ===========================================================================

class TestDigestList:
    def test_list_all(self, test_db):
        _insert_sample(test_db)
        result = mcp_server.digest_list()
        assert "1 result" in result
        assert "AI Capex" in result

    def test_list_min_score(self, test_db):
        _insert_sample(test_db, url="https://a.com", relevance_score=9)
        _insert_sample(test_db, url="https://b.com", relevance_score=3, title="Low Score")
        result = mcp_server.digest_list(min_score=8)
        assert "1 result" in result
        assert "AI Capex" in result
        assert "Low Score" not in result

    def test_list_empty(self, test_db):
        result = mcp_server.digest_list()
        assert "No items found" in result


# ===========================================================================
# TestDigestGet
# ===========================================================================

class TestDigestGet:
    def test_get_found(self, test_db):
        row_id = _insert_sample(test_db)
        result = mcp_server.digest_get(row_id)
        assert "AI Capex Spending Surge" in result
        assert "9/10" in result
        assert "must-read" in result
        assert "Summary" in result
        assert "Key Takeaways" in result
        assert "GPU demand rising" in result
        assert "Project Connections" in result
        assert "ImportantDigest" in result
        assert "Trend Signal" in result

    def test_get_not_found(self, test_db):
        result = mcp_server.digest_get(9999)
        assert "not found" in result

    def test_get_truncates_text(self, test_db):
        long_text = "A" * 5000
        row_id = _insert_sample(test_db, extracted_text=long_text)
        result = mcp_server.digest_get(row_id)
        assert "first 2000 chars" in result
        assert "3000 more" in result


# ===========================================================================
# TestDigestStats
# ===========================================================================

class TestDigestStats:
    def test_stats_empty(self, test_db):
        result = mcp_server.digest_stats()
        assert "empty" in result.lower()

    def test_stats_with_items(self, test_db):
        _insert_sample(test_db, url="https://a.com", relevance_score=9, cost=0.01)
        _insert_sample(test_db, url="https://b.com", relevance_score=5, cost=0.02, title="Mid")
        result = mcp_server.digest_stats()
        assert "Total items: 2" in result
        assert "Must-read (8+): 1" in result
        assert "Mid (5-7): 1" in result


# ===========================================================================
# TestDigestProcess
# ===========================================================================

class TestDigestProcess:
    def test_process_empty_url(self, test_db):
        result = mcp_server.digest_process("")
        assert "provide a url" in result.lower()

    def test_process_duplicate(self, test_db):
        _insert_sample(test_db, url="https://example.com/dup")
        result = mcp_server.digest_process("https://example.com/dup")
        assert "Already processed" in result

    @patch("mcp_server.append_to_digest_log")
    @patch("mcp_server.score_relevance")
    @patch("mcp_server.summarize_content")
    @patch("mcp_server.process_item")
    @patch("mcp_server.collect_from_url")
    def test_process_success(self, mock_collect, mock_process, mock_summarize,
                             mock_score, mock_log, test_db, tmp_path):
        mock_collect.return_value = [{"url": "https://example.com/new", "raw": "https://example.com/new", "source": "api"}]
        mock_process.return_value = {
            "url": "https://example.com/new", "raw": "https://example.com/new",
            "type": "link", "extracted_text": "A" * 300, "source": "api",
        }
        mock_summarize.return_value = {
            "title": "New Article", "summary": "Summary here about the article",
            "takeaways": ["Point 1"], "tags": ["#test"], "skipped": False,
        }
        mock_score.return_value = {
            "score": 7, "priority": "read", "reason": "Relevant", "domains": ["engineering"],
        }

        # Mock profile manager so scoring runs
        mock_pm = MagicMock()
        mock_pm.search.return_value = []
        mock_pm.get_profile_summary.return_value = "Test profile"
        mcp_server._pm = mock_pm

        result = mcp_server.digest_process("https://example.com/new")
        assert "Processed: New Article" in result
        assert "7/10" in result
        assert "Point 1" in result
        assert "Saved:" in result

        mcp_server._pm = None


# ===========================================================================
# TestProfileSearch
# ===========================================================================

class TestProfileSearch:
    def test_no_profile(self, test_db):
        with patch.object(mcp_server, "PROFILE_JSON", MagicMock(exists=MagicMock(return_value=False))):
            mcp_server._pm = None
            result = mcp_server.profile_search("AI")
            assert "not available" in result.lower()

    def test_empty_store(self, test_db):
        mock_pm = MagicMock()
        mock_pm.collection.count.return_value = 0
        mcp_server._pm = mock_pm
        result = mcp_server.profile_search("AI")
        assert "empty" in result.lower()

    def test_search_results(self, test_db):
        mock_pm = MagicMock()
        mock_pm.collection.count.return_value = 757
        mock_pm.search.return_value = [
            {
                "text": "Volatility arbitrage options pricing document content",
                "metadata": {"source": "trading/research/vol_arb.txt", "domain": "trading"},
                "distance": 0.38,
            }
        ]
        mcp_server._pm = mock_pm
        result = mcp_server.profile_search("vol arb options pricing")
        assert "vol_arb.txt" in result
        assert "trading" in result
        assert "0.380" in result

    def test_missing_api_key(self, test_db):
        with patch.object(mcp_server, "OPENAI_API_KEY", ""):
            mcp_server._pm = None
            result = mcp_server.profile_search("AI")
            assert "OPENAI_API_KEY" in result


# ===========================================================================
# TestProfileSummary
# ===========================================================================

class TestProfileSummary:
    def test_no_profile(self, test_db):
        with patch.object(mcp_server, "PROFILE_JSON", MagicMock(exists=MagicMock(return_value=False))):
            mcp_server._pm = None
            result = mcp_server.profile_summary()
            assert "not found" in result.lower() or "not configured" in result.lower()

    def test_returns_profile(self, test_db):
        mock_pm = MagicMock()
        mock_pm.get_profile_summary.return_value = "Name: Patrick Milano\nBackground: PM/trader transitioning to AI engineering"
        mcp_server._pm = mock_pm
        result = mcp_server.profile_summary()
        assert "Patrick Milano" in result
        assert "AI engineering" in result


# ===========================================================================
# TestDigestSuggestions
# ===========================================================================

class TestDigestSuggestions:
    def test_suggestions_empty(self, test_db):
        result = mcp_server.digest_suggestions()
        assert "No topic suggestions yet" in result

    def test_suggestions_returns_topics(self, test_db):
        test_db.upsert_topic_suggestion("quantum computing", 1)
        test_db.upsert_topic_suggestion("AI safety", 1)
        result = mcp_server.digest_suggestions()
        assert "quantum computing" in result
        assert "AI safety" in result
        assert "2" in result  # 2 total

    def test_suggestions_filter_by_status(self, test_db):
        test_db.upsert_topic_suggestion("topic A", 1)
        test_db.upsert_topic_suggestion("topic B", 1)
        test_db.upsert_topic_suggestion("topic B", 2)  # auto-promotes
        result = mcp_server.digest_suggestions(status="suggested")
        assert "topic B" in result
        assert "topic A" not in result

    def test_suggestions_empty_with_filter(self, test_db):
        result = mcp_server.digest_suggestions(status="suggested")
        assert "No suggested" in result


# ===========================================================================
# TestDigestGetNovelty
# ===========================================================================

class TestDigestGetNovelty:
    def test_includes_novelty_when_scored(self, test_db):
        row_id = _insert_sample(test_db, novelty_score=8,
                                 new_topics=["quantum computing"],
                                 novelty_reason="Entirely new domain")
        result = mcp_server.digest_get(row_id)
        assert "Novelty" in result
        assert "8/10" in result
        assert "quantum computing" in result
        assert "Entirely new domain" in result

    def test_no_novelty_when_zero(self, test_db):
        row_id = _insert_sample(test_db, novelty_score=0)
        result = mcp_server.digest_get(row_id)
        # Should not have a Novelty section (0 means unscored)
        assert "## Novelty" not in result


# ===========================================================================
# TestDigestListNovelty
# ===========================================================================

class TestDigestListNovelty:
    def test_shows_novelty_in_listing(self, test_db):
        _insert_sample(test_db, novelty_score=7)
        result = mcp_server.digest_list()
        assert "novelty: 7/10" in result

    def test_filter_min_novelty(self, test_db):
        _insert_sample(test_db, url="https://a.com", novelty_score=8, title="High Novelty")
        _insert_sample(test_db, url="https://b.com", novelty_score=2, title="Low Novelty")
        result = mcp_server.digest_list(min_novelty=7)
        assert "High Novelty" in result
        assert "Low Novelty" not in result
