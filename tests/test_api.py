"""Tests for the FastAPI REST API (api/app.py)."""
import pytest
from unittest.mock import patch, MagicMock

from fastapi.testclient import TestClient

from api.app import app
from data.database import DigestDatabase


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def test_db(tmp_path):
    """Create a temporary DigestDatabase and attach it to app.state."""
    from summarize.cost_tracker import CostTracker
    from config import SESSION_BUDGET_USD
    db = DigestDatabase(tmp_path / "test.db")
    app.state.db = db
    app.state.profile_manager = None
    app.state.cost_tracker = CostTracker(budget=SESSION_BUDGET_USD)
    yield db
    db.close()


@pytest.fixture
def client(test_db):
    """FastAPI TestClient with test DB wired in."""
    return TestClient(app, raise_server_exceptions=False)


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
        "extracted_text": "Full article text goes here...",
        "input_tokens": 1500,
        "output_tokens": 400,
        "cost": 0.0105,
    }
    item.update(overrides)
    return db.save_item(item)


# ===========================================================================
# TestSearch
# ===========================================================================

class TestSearch:
    def test_search_returns_results(self, client, test_db):
        _insert_sample(test_db)
        resp = client.get("/api/search", params={"q": "AI capex"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["query"] == "AI capex"
        assert data["count"] == 1
        assert data["items"][0]["title"] == "AI Capex Spending Surge"

    def test_search_no_results(self, client, test_db):
        _insert_sample(test_db)
        resp = client.get("/api/search", params={"q": "quantum computing"})
        assert resp.status_code == 200
        assert resp.json()["count"] == 0

    def test_search_missing_q(self, client, test_db):
        resp = client.get("/api/search")
        assert resp.status_code == 422

    def test_search_limit(self, client, test_db):
        for i in range(5):
            _insert_sample(test_db, url=f"https://example.com/{i}",
                           title=f"AI Article {i}")
        resp = client.get("/api/search", params={"q": "AI", "limit": 3})
        assert resp.status_code == 200
        assert resp.json()["count"] == 3

    def test_search_excludes_extracted_text(self, client, test_db):
        _insert_sample(test_db)
        resp = client.get("/api/search", params={"q": "AI capex"})
        item = resp.json()["items"][0]
        assert "extracted_text" not in item


# ===========================================================================
# TestListItems
# ===========================================================================

class TestListItems:
    def test_list_all(self, client, test_db):
        _insert_sample(test_db)
        resp = client.get("/api/items")
        assert resp.status_code == 200
        data = resp.json()
        assert data["count"] == 1

    def test_list_min_score(self, client, test_db):
        _insert_sample(test_db, url="https://a.com", relevance_score=9)
        _insert_sample(test_db, url="https://b.com", relevance_score=3, title="Low Score")
        resp = client.get("/api/items", params={"min_score": 8})
        assert resp.json()["count"] == 1
        assert resp.json()["items"][0]["relevance_score"] == 9

    def test_list_priority(self, client, test_db):
        _insert_sample(test_db, url="https://a.com", relevance_priority="must-read")
        _insert_sample(test_db, url="https://b.com", relevance_priority="skim", title="Skim")
        resp = client.get("/api/items", params={"priority": "must-read"})
        assert resp.json()["count"] == 1

    def test_list_domain(self, client, test_db):
        _insert_sample(test_db, url="https://a.com", relevance_domains=["trading"])
        _insert_sample(test_db, url="https://b.com", relevance_domains=["career"], title="Career")
        resp = client.get("/api/items", params={"domain": "trading"})
        assert resp.json()["count"] == 1

    def test_list_since(self, client, test_db):
        _insert_sample(test_db)
        resp = client.get("/api/items", params={"since": "2099-01-01"})
        assert resp.json()["count"] == 0

    def test_list_limit(self, client, test_db):
        for i in range(5):
            _insert_sample(test_db, url=f"https://example.com/{i}")
        resp = client.get("/api/items", params={"limit": 2})
        assert resp.json()["count"] == 2


# ===========================================================================
# TestGetItem
# ===========================================================================

class TestGetItem:
    def test_get_found(self, client, test_db):
        row_id = _insert_sample(test_db)
        resp = client.get(f"/api/items/{row_id}")
        assert resp.status_code == 200
        data = resp.json()
        assert data["title"] == "AI Capex Spending Surge"
        assert "extracted_text" in data
        assert data["extracted_text"] == "Full article text goes here..."

    def test_get_not_found(self, client, test_db):
        resp = client.get("/api/items/9999")
        assert resp.status_code == 404

    def test_get_includes_extracted_text(self, client, test_db):
        row_id = _insert_sample(test_db, extracted_text="Long content here")
        resp = client.get(f"/api/items/{row_id}")
        assert resp.json()["extracted_text"] == "Long content here"


# ===========================================================================
# TestDeleteItem
# ===========================================================================

class TestDeleteItem:
    def test_delete_success(self, client, test_db):
        row_id = _insert_sample(test_db)
        resp = client.delete(f"/api/items/{row_id}")
        assert resp.status_code == 200
        assert resp.json()["deleted"] is True
        # Verify gone
        assert test_db.get_by_id(row_id) is None

    def test_delete_not_found(self, client, test_db):
        resp = client.delete("/api/items/9999")
        assert resp.status_code == 404


# ===========================================================================
# TestStats
# ===========================================================================

class TestStats:
    def test_stats_empty(self, client, test_db):
        resp = client.get("/api/stats")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] == 0
        assert data["must_reads"] == 0

    def test_stats_with_items(self, client, test_db):
        _insert_sample(test_db, url="https://a.com", relevance_score=9, cost=0.01,
                        input_tokens=1000, output_tokens=300)
        _insert_sample(test_db, url="https://b.com", relevance_score=5, cost=0.02,
                        input_tokens=2000, output_tokens=500, title="Mid")
        resp = client.get("/api/stats")
        data = resp.json()
        assert data["total"] == 2
        assert data["must_reads"] == 1
        assert data["mid_score"] == 1
        assert data["total_input_tokens"] == 3000
        assert data["total_output_tokens"] == 800


# ===========================================================================
# TestProfile
# ===========================================================================

class TestProfile:
    def test_profile_returns_data(self, client, test_db):
        mock_pm = MagicMock()
        mock_pm.profile = {"name": "Test User", "domains": {}, "interest_tags": {}}
        mock_pm.collection.count.return_value = 757
        app.state.profile_manager = mock_pm

        resp = client.get("/api/profile")
        assert resp.status_code == 200
        data = resp.json()
        assert data["profile"]["name"] == "Test User"
        assert data["chunk_count"] == 757

        app.state.profile_manager = None

    def test_profile_no_manager(self, client, test_db):
        app.state.profile_manager = None
        resp = client.get("/api/profile")
        assert resp.status_code == 503


# ===========================================================================
# TestProcess
# ===========================================================================

class TestProcess:
    @patch("api.app.score_relevance")
    @patch("api.app.summarize_content")
    @patch("api.app.process_item")
    @patch("api.app.collect_from_url")
    def test_process_url(self, mock_collect, mock_process, mock_summarize,
                         mock_score, client, test_db, tmp_path):
        mock_collect.return_value = [{"url": "https://example.com/new", "raw": "https://example.com/new", "source": "api"}]
        mock_process.return_value = {
            "url": "https://example.com/new", "raw": "https://example.com/new",
            "type": "link", "extracted_text": "A" * 300, "source": "api",
        }
        mock_summarize.return_value = {
            "title": "New Article", "summary": "Summary here",
            "takeaways": ["Point 1"], "tags": ["#test"], "skipped": False,
        }
        mock_score.return_value = {
            "score": 7, "priority": "read", "reason": "Relevant", "domains": ["engineering"],
        }
        # Set up profile manager so scoring branch runs
        test_db_pm = MagicMock()
        app.state.profile_manager = test_db_pm

        resp = client.post("/api/process", json={"url": "https://example.com/new"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["title"] == "New Article"
        assert data["relevance_score"] == 7
        assert data["markdown_file"].endswith(".md")

        app.state.profile_manager = None

    @patch("api.app.summarize_content")
    @patch("api.app.process_item")
    @patch("api.app.collect_from_text")
    def test_process_text(self, mock_collect, mock_process, mock_summarize,
                          client, test_db):
        mock_collect.return_value = [{"raw": "Some text content", "url": None, "source": "api"}]
        mock_process.return_value = {
            "raw": "Some text content", "url": None,
            "type": "text", "extracted_text": "Some text content", "source": "api",
        }
        mock_summarize.return_value = {
            "title": "Text Summary", "summary": "Summarized",
            "takeaways": ["Insight"], "tags": ["#text"], "skipped": False,
        }
        resp = client.post("/api/process", json={"text": "Some text content"})
        assert resp.status_code == 200
        assert resp.json()["title"] == "Text Summary"
        # No profile → score = 0
        assert resp.json()["relevance_score"] == 0

    def test_process_no_input(self, client, test_db):
        resp = client.post("/api/process", json={})
        assert resp.status_code == 422

    def test_process_duplicate(self, client, test_db):
        _insert_sample(test_db, url="https://example.com/dup")
        resp = client.post("/api/process", json={"url": "https://example.com/dup"})
        assert resp.status_code == 409

    @patch("api.app.summarize_content")
    @patch("api.app.process_item")
    @patch("api.app.collect_from_url")
    def test_process_skipped(self, mock_collect, mock_process, mock_summarize,
                             client, test_db):
        mock_collect.return_value = [{"url": "https://example.com/skip", "raw": "url", "source": "api"}]
        mock_process.return_value = {
            "url": "https://example.com/skip", "type": "link",
            "extracted_text": "x" * 50000, "source": "api",
        }
        mock_summarize.return_value = {"skipped": True, "title": "", "summary": "", "takeaways": [], "tags": []}
        resp = client.post("/api/process", json={"url": "https://example.com/skip"})
        assert resp.status_code == 422
        assert "cost guardrails" in resp.json()["detail"]

    @patch("api.app.summarize_content")
    @patch("api.app.process_item")
    @patch("api.app.collect_from_url")
    def test_process_without_profile(self, mock_collect, mock_process,
                                     mock_summarize, client, test_db):
        mock_collect.return_value = [{"url": "https://example.com/noprof", "raw": "url", "source": "api"}]
        mock_process.return_value = {
            "url": "https://example.com/noprof", "type": "link",
            "extracted_text": "A" * 300, "source": "api",
        }
        mock_summarize.return_value = {
            "title": "No Prof", "summary": "Summary",
            "takeaways": [], "tags": [], "skipped": False,
        }
        app.state.profile_manager = None
        resp = client.post("/api/process", json={"url": "https://example.com/noprof"})
        assert resp.status_code == 200
        assert resp.json()["relevance_score"] == 0


# ===========================================================================
# TestSuggestions
# ===========================================================================

class TestSuggestions:
    def test_list_empty(self, client, test_db):
        resp = client.get("/api/suggestions")
        assert resp.status_code == 200
        data = resp.json()
        assert data["count"] == 0
        assert data["suggestions"] == []

    def test_list_with_topics(self, client, test_db):
        test_db.upsert_topic_suggestion("quantum computing", 1)
        test_db.upsert_topic_suggestion("AI safety", 1)
        resp = client.get("/api/suggestions")
        assert resp.status_code == 200
        assert resp.json()["count"] == 2

    def test_list_filter_by_status(self, client, test_db):
        test_db.upsert_topic_suggestion("topic A", 1)
        test_db.upsert_topic_suggestion("topic B", 1)
        test_db.upsert_topic_suggestion("topic B", 2)  # auto-promotes to suggested
        resp = client.get("/api/suggestions", params={"status": "suggested"})
        assert resp.json()["count"] == 1
        assert resp.json()["suggestions"][0]["topic"] == "topic B"

    def test_accept_suggestion(self, client, test_db):
        test_db.upsert_topic_suggestion("quantum computing", 1)
        resp = client.post("/api/suggestions/quantum computing/accept")
        assert resp.status_code == 200
        assert resp.json()["status"] == "accepted"
        s = test_db.get_topic_suggestion("quantum computing")
        assert s["status"] == "accepted"

    def test_dismiss_suggestion(self, client, test_db):
        test_db.upsert_topic_suggestion("quantum computing", 1)
        resp = client.post("/api/suggestions/quantum computing/dismiss")
        assert resp.status_code == 200
        assert resp.json()["status"] == "dismissed"

    def test_accept_not_found(self, client, test_db):
        resp = client.post("/api/suggestions/nonexistent/accept")
        assert resp.status_code == 404

    def test_dismiss_not_found(self, client, test_db):
        resp = client.post("/api/suggestions/nonexistent/dismiss")
        assert resp.status_code == 404


# ===========================================================================
# TestNoveltyFields
# ===========================================================================

class TestNoveltyFields:
    def test_item_includes_novelty(self, client, test_db):
        _insert_sample(test_db, novelty_score=7, new_topics=["quantum"],
                        novelty_reason="New domain")
        resp = client.get("/api/items")
        item = resp.json()["items"][0]
        assert item["novelty_score"] == 7
        assert item["new_topics"] == ["quantum"]
        assert item["novelty_reason"] == "New domain"

    def test_item_detail_includes_novelty(self, client, test_db):
        row_id = _insert_sample(test_db, novelty_score=9,
                                 new_topics=["quantum", "post-quantum crypto"],
                                 novelty_reason="Entirely new")
        resp = client.get(f"/api/items/{row_id}")
        data = resp.json()
        assert data["novelty_score"] == 9
        assert data["new_topics"] == ["quantum", "post-quantum crypto"]


class TestDomainMetrics:
    def test_domain_metrics_with_data(self, client, test_db):
        _insert_sample(test_db, url="https://example.com/1",
                       relevance_domains=["engineering", "trading"])
        _insert_sample(test_db, url="https://example.com/2",
                       relevance_domains=["engineering"], relevance_score=7)
        resp = client.get("/api/brain/domain-metrics")
        assert resp.status_code == 200
        data = resp.json()
        assert "domains" in data
        domains = {d["domain"]: d for d in data["domains"]}
        assert "engineering" in domains
        assert domains["engineering"]["item_count"] == 2
        assert "trading" in domains
        assert domains["trading"]["item_count"] == 1

    def test_domain_metrics_empty(self, client, test_db):
        resp = client.get("/api/brain/domain-metrics")
        assert resp.status_code == 200
        assert resp.json()["domains"] == []
