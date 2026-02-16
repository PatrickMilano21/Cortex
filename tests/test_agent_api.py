"""Tests for the Agent 2 API endpoints (api/agent_api.py)."""
import json
import sys
from pathlib import Path
from unittest.mock import patch, MagicMock

sys.path.insert(0, str(Path(__file__).parent.parent))

import pytest
from fastapi.testclient import TestClient

from api.app import app
from data.database import DigestDatabase


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def test_db(tmp_path):
    """Create a temporary DigestDatabase and attach it to app.state."""
    db = DigestDatabase(tmp_path / "test.db")
    app.state.db = db
    app.state.profile_manager = None
    yield db
    db.close()


@pytest.fixture
def client(test_db):
    """FastAPI TestClient with test DB wired in."""
    return TestClient(app, raise_server_exceptions=False)


def _insert_item(db: DigestDatabase, **overrides) -> int:
    """Insert a sample digest item."""
    item = {
        "url": "https://example.com/ai-article",
        "content_type": "link",
        "title": "AI Capex Spending Surge",
        "summary": "Big tech companies are increasing AI infrastructure spending.",
        "takeaways": ["GPU demand rising"],
        "tags": ["#AI", "#Capex"],
        "relevance_score": 8,
        "relevance_priority": "must-read",
        "relevance_reason": "Related to AI capex thesis",
        "relevance_domains": ["trading"],
        "source_file": "input/links.txt",
        "markdown_file": "2026-02-09_ai-capex.md",
        "extracted_text": "Full article text...",
        "input_tokens": 1500,
        "output_tokens": 400,
        "cost": 0.01,
    }
    item.update(overrides)
    return db.save_item(item)


def _insert_suggestion(db: DigestDatabase, item_id: int, **overrides) -> int:
    """Insert a sample agent suggestion."""
    suggestion = {
        "digest_item_id": item_id,
        "suggestion_type": "update_thesis",
        "domain": "trading",
        "title": "Update AI Capex thesis with new data",
        "description": "Add Q4 2026 capex figures to the infrastructure section.",
        "proposed_content": "## Q4 2026 Update\n\n- AI capex: $14.2B (+23% YoY)",
        "target_path": "trading/ai-capex-thesis.md",
        "evidence": "Item reports hyperscaler spending increase",
        "confidence": "high",
        "status": "pending",
        "input_tokens": 200,
        "output_tokens": 100,
        "cost_usd": 0.001,
    }
    suggestion.update(overrides)
    return db.save_suggestion(suggestion)


# ===========================================================================
# TestSuggest (new user-directed flow)
# ===========================================================================

class TestSuggest:
    @patch("agent.suggester._get_client")
    def test_suggest_creates_suggestion(self, mock_anthropic, client, test_db):
        """POST /suggest generates a suggestion for the given item."""
        item_id = _insert_item(test_db, relevance_score=8)

        mock_response = MagicMock()
        mock_response.content = [MagicMock(text=json.dumps({
            "suggestion_type": "update_thesis",
            "domain": "trading",
            "title": "Update capex thesis",
            "description": "Add new data points.",
            "proposed_content": "## New Data\nCapex up 23%.",
            "target_path": "trading/thesis.md",
            "confidence": "high",
            "evidence": "Earnings data",
        }))]
        mock_response.usage = MagicMock(input_tokens=150, output_tokens=80)
        mock_anthropic.return_value.messages.create.return_value = mock_response

        resp = client.post("/api/agent/suggest", json={"item_id": item_id})
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "created"
        assert data["suggestion"]["title"] == "Update capex thesis"
        assert data["existing"] is False

    @patch("agent.suggester._get_client")
    def test_suggest_with_instructions(self, mock_anthropic, client, test_db):
        """Instructions are passed to Haiku prompt and stored in DB."""
        item_id = _insert_item(test_db, relevance_score=8)

        mock_response = MagicMock()
        mock_response.content = [MagicMock(text=json.dumps({
            "suggestion_type": "create_note",
            "domain": "engineering",
            "title": "Create agent pattern note",
            "description": "Document the pattern.",
            "proposed_content": "## Pattern\nContent.",
            "target_path": "engineering/patterns.md",
            "confidence": "medium",
            "evidence": "User requested focus on patterns",
        }))]
        mock_response.usage = MagicMock(input_tokens=150, output_tokens=80)
        mock_anthropic.return_value.messages.create.return_value = mock_response

        resp = client.post("/api/agent/suggest", json={
            "item_id": item_id,
            "instructions": "Focus on engineering patterns",
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "created"
        assert data["suggestion"]["user_instructions"] == "Focus on engineering patterns"

        # Verify instructions were passed to Haiku
        call_args = mock_anthropic.return_value.messages.create.call_args
        prompt_text = call_args.kwargs["messages"][0]["content"]
        assert "Focus on engineering patterns" in prompt_text

    @patch("agent.suggester._get_client")
    def test_suggest_idempotency_returns_existing(self, mock_anthropic, client, test_db):
        """If item already has a pending suggestion, return it."""
        item_id = _insert_item(test_db, relevance_score=8)
        sid = _insert_suggestion(test_db, item_id, status="pending")

        resp = client.post("/api/agent/suggest", json={"item_id": item_id})
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "existing"
        assert data["existing"] is True
        assert data["suggestion"]["id"] == sid

        # Haiku should NOT have been called
        mock_anthropic.return_value.messages.create.assert_not_called()

    def test_suggest_item_not_found(self, client, test_db):
        resp = client.post("/api/agent/suggest", json={"item_id": 9999})
        assert resp.status_code == 404

    @patch("agent.suggester._get_client")
    def test_suggest_haiku_skip(self, mock_anthropic, client, test_db):
        """When Haiku says skip, return skipped status."""
        item_id = _insert_item(test_db, relevance_score=8)

        mock_response = MagicMock()
        mock_response.content = [MagicMock(text=json.dumps({
            "skip": True, "reason": "No actionable insight."
        }))]
        mock_response.usage = MagicMock(input_tokens=150, output_tokens=30)
        mock_anthropic.return_value.messages.create.return_value = mock_response

        resp = client.post("/api/agent/suggest", json={"item_id": item_id})
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "skipped"
        assert data["suggestion"] is None

    @patch("agent.suggester._get_client")
    def test_suggest_allows_after_rejected(self, mock_anthropic, client, test_db):
        """If existing suggestion is rejected, allow generating a new one."""
        item_id = _insert_item(test_db, relevance_score=8)
        _insert_suggestion(test_db, item_id, status="rejected")

        mock_response = MagicMock()
        mock_response.content = [MagicMock(text=json.dumps({
            "suggestion_type": "update_thesis",
            "domain": "trading",
            "title": "New suggestion after reject",
            "description": "Better angle.",
            "proposed_content": "## Revised\nContent.",
            "target_path": "trading/thesis.md",
            "confidence": "high",
            "evidence": "Retry with new angle",
        }))]
        mock_response.usage = MagicMock(input_tokens=150, output_tokens=80)
        mock_anthropic.return_value.messages.create.return_value = mock_response

        resp = client.post("/api/agent/suggest", json={"item_id": item_id})
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "created"


# ===========================================================================
# TestScan
# ===========================================================================

class TestScan:
    def test_scan_no_items(self, client, test_db):
        resp = client.post("/api/agent/scan")
        assert resp.status_code == 200
        data = resp.json()
        assert data["items_scanned"] == 0
        assert data["suggestions_generated"] == 0

    def test_scan_low_score_items_skipped(self, client, test_db):
        """Items with score < 6 should not be picked up by scan."""
        _insert_item(test_db, relevance_score=3)
        resp = client.post("/api/agent/scan")
        assert resp.status_code == 200
        assert resp.json()["items_scanned"] == 0

    @patch("agent.suggester._get_client")
    def test_scan_generates_suggestions(self, mock_get_client, client, test_db):
        _insert_item(test_db, relevance_score=8)

        mock_response = MagicMock()
        mock_response.content = [MagicMock(text=json.dumps({
            "suggestion_type": "update_thesis",
            "domain": "trading",
            "title": "Update capex thesis",
            "description": "Add new data points.",
            "proposed_content": "## New Data\nCapex up 23%.",
            "target_path": "trading/thesis.md",
            "confidence": "high",
            "evidence": "Earnings data",
        }))]
        mock_response.usage = MagicMock(input_tokens=150, output_tokens=80)
        mock_get_client.return_value.messages.create.return_value = mock_response

        resp = client.post("/api/agent/scan")
        assert resp.status_code == 200
        data = resp.json()
        assert data["items_scanned"] == 1
        assert data["suggestions_generated"] == 1
        assert data["suggestions"][0]["title"] == "Update capex thesis"

    @patch("agent.suggester._get_client")
    def test_scan_skips_already_processed(self, mock_get_client, client, test_db):
        """Items with existing suggestions should not be re-scanned."""
        item_id = _insert_item(test_db, relevance_score=8)
        _insert_suggestion(test_db, item_id)

        resp = client.post("/api/agent/scan")
        assert resp.status_code == 200
        assert resp.json()["items_scanned"] == 0


# ===========================================================================
# TestListSuggestions
# ===========================================================================

class TestListSuggestions:
    def test_list_empty(self, client, test_db):
        resp = client.get("/api/agent/suggestions")
        assert resp.status_code == 200
        data = resp.json()
        assert data["count"] == 0
        assert data["suggestions"] == []

    def test_list_returns_suggestions(self, client, test_db):
        item_id = _insert_item(test_db)
        _insert_suggestion(test_db, item_id)
        _insert_suggestion(test_db, item_id,
                          title="Another suggestion",
                          suggestion_type="create_note",
                          domain="engineering")

        resp = client.get("/api/agent/suggestions")
        assert resp.status_code == 200
        data = resp.json()
        assert data["count"] == 2

    def test_list_filter_status(self, client, test_db):
        item_id = _insert_item(test_db)
        sid = _insert_suggestion(test_db, item_id)
        _insert_suggestion(test_db, item_id,
                          title="Rejected one", status="rejected")

        resp = client.get("/api/agent/suggestions", params={"status": "pending"})
        data = resp.json()
        assert data["count"] == 1
        assert data["suggestions"][0]["status"] == "pending"

    def test_list_filter_domain(self, client, test_db):
        item_id = _insert_item(test_db)
        _insert_suggestion(test_db, item_id, domain="trading")
        _insert_suggestion(test_db, item_id,
                          title="Eng suggestion",
                          domain="engineering")

        resp = client.get("/api/agent/suggestions", params={"domain": "engineering"})
        data = resp.json()
        assert data["count"] == 1
        assert data["suggestions"][0]["domain"] == "engineering"

    def test_list_respects_limit(self, client, test_db):
        item_id = _insert_item(test_db)
        for i in range(5):
            _insert_suggestion(test_db, item_id, title=f"Suggestion {i}")

        resp = client.get("/api/agent/suggestions", params={"limit": 2})
        assert resp.json()["count"] == 2


# ===========================================================================
# TestGetSuggestion
# ===========================================================================

class TestGetSuggestion:
    def test_get_found(self, client, test_db):
        item_id = _insert_item(test_db)
        sid = _insert_suggestion(test_db, item_id)

        resp = client.get(f"/api/agent/suggestions/{sid}")
        assert resp.status_code == 200
        data = resp.json()
        assert data["id"] == sid
        assert data["title"] == "Update AI Capex thesis with new data"

    def test_get_not_found(self, client, test_db):
        resp = client.get("/api/agent/suggestions/999")
        assert resp.status_code == 404


# ===========================================================================
# TestApprove (refactored: status-only, no execute)
# ===========================================================================

class TestApprove:
    def test_approve_marks_status(self, client, test_db):
        """Approve should set status to 'approved' without writing files."""
        item_id = _insert_item(test_db)
        sid = _insert_suggestion(test_db, item_id)

        resp = client.post(f"/api/agent/suggestions/{sid}/approve")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "approved"
        assert data["id"] == sid

        # Verify DB status is approved (not executed)
        s = test_db.get_suggestion(sid)
        assert s["status"] == "approved"
        assert s["decided_at"] is not None

        # Verify outcome was recorded
        outcomes = test_db.list_outcomes()
        assert len(outcomes) == 1
        assert outcomes[0]["outcome"] == "approved"

    def test_approve_with_reason(self, client, test_db):
        item_id = _insert_item(test_db)
        sid = _insert_suggestion(test_db, item_id)

        resp = client.post(
            f"/api/agent/suggestions/{sid}/approve",
            json={"reason": "Very relevant to thesis"},
        )
        assert resp.status_code == 200

        s = test_db.get_suggestion(sid)
        assert s["user_reason"] == "Very relevant to thesis"

        outcomes = test_db.list_outcomes()
        assert outcomes[0]["user_reason"] == "Very relevant to thesis"

    def test_approve_not_found(self, client, test_db):
        resp = client.post("/api/agent/suggestions/999/approve")
        assert resp.status_code == 404

    def test_approve_already_rejected(self, client, test_db):
        item_id = _insert_item(test_db)
        sid = _insert_suggestion(test_db, item_id, status="rejected")

        resp = client.post(f"/api/agent/suggestions/{sid}/approve")
        assert resp.status_code == 409

    def test_approve_already_approved(self, client, test_db):
        item_id = _insert_item(test_db)
        sid = _insert_suggestion(test_db, item_id, status="approved")

        resp = client.post(f"/api/agent/suggestions/{sid}/approve")
        assert resp.status_code == 409


# ===========================================================================
# TestExecute (new: separate endpoint for writing files)
# ===========================================================================

class TestExecute:
    def test_execute_approved_suggestion(self, client, test_db, tmp_path):
        """Execute writes files for approved suggestions."""
        item_id = _insert_item(test_db)
        sid = _insert_suggestion(test_db, item_id,
                                status="approved",
                                target_path="trading/test-thesis.md")

        with patch("agent.executor.STAGING_ROOT", tmp_path / "staging"):
            resp = client.post(f"/api/agent/suggestions/{sid}/execute")

        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "executed"
        assert "trading" in data["staging_path"]

        # Verify file was written
        target = tmp_path / "staging" / "trading" / "test-thesis.md"
        assert target.exists()

        # Verify DB status updated
        s = test_db.get_suggestion(sid)
        assert s["status"] == "executed"
        assert s["executed_at"] is not None

    def test_execute_pending_returns_409(self, client, test_db):
        """Cannot execute a suggestion that hasn't been approved."""
        item_id = _insert_item(test_db)
        sid = _insert_suggestion(test_db, item_id, status="pending")

        resp = client.post(f"/api/agent/suggestions/{sid}/execute")
        assert resp.status_code == 409
        assert "must be 'approved'" in resp.json()["detail"]

    def test_execute_rejected_returns_409(self, client, test_db):
        item_id = _insert_item(test_db)
        sid = _insert_suggestion(test_db, item_id, status="rejected")

        resp = client.post(f"/api/agent/suggestions/{sid}/execute")
        assert resp.status_code == 409

    def test_execute_not_found(self, client, test_db):
        resp = client.post("/api/agent/suggestions/999/execute")
        assert resp.status_code == 404

    def test_execute_already_executed_returns_409(self, client, test_db):
        item_id = _insert_item(test_db)
        sid = _insert_suggestion(test_db, item_id, status="executed")

        resp = client.post(f"/api/agent/suggestions/{sid}/execute")
        assert resp.status_code == 409


# ===========================================================================
# TestReject (updated: allows rejecting approved)
# ===========================================================================

class TestReject:
    def test_reject_with_reason(self, client, test_db):
        item_id = _insert_item(test_db)
        sid = _insert_suggestion(test_db, item_id)

        resp = client.post(
            f"/api/agent/suggestions/{sid}/reject",
            json={"reason": "Data is stale"},
        )
        assert resp.status_code == 200
        assert resp.json()["status"] == "rejected"

        # Verify DB
        s = test_db.get_suggestion(sid)
        assert s["status"] == "rejected"
        assert s["user_reason"] == "Data is stale"

        # Verify outcome recorded
        outcomes = test_db.list_outcomes()
        assert len(outcomes) == 1
        assert outcomes[0]["outcome"] == "rejected"
        assert outcomes[0]["user_reason"] == "Data is stale"

    def test_reject_without_reason(self, client, test_db):
        item_id = _insert_item(test_db)
        sid = _insert_suggestion(test_db, item_id)

        resp = client.post(f"/api/agent/suggestions/{sid}/reject")
        assert resp.status_code == 200

    def test_reject_not_found(self, client, test_db):
        resp = client.post("/api/agent/suggestions/999/reject")
        assert resp.status_code == 404

    def test_reject_approved_suggestion(self, client, test_db):
        """User can reject an approved suggestion before executing."""
        item_id = _insert_item(test_db)
        sid = _insert_suggestion(test_db, item_id, status="approved")

        resp = client.post(
            f"/api/agent/suggestions/{sid}/reject",
            json={"reason": "Changed my mind"},
        )
        assert resp.status_code == 200
        assert resp.json()["status"] == "rejected"

        s = test_db.get_suggestion(sid)
        assert s["status"] == "rejected"

    def test_reject_already_executed(self, client, test_db):
        """Cannot reject an already executed suggestion."""
        item_id = _insert_item(test_db)
        sid = _insert_suggestion(test_db, item_id, status="executed")

        resp = client.post(f"/api/agent/suggestions/{sid}/reject")
        assert resp.status_code == 409


# ===========================================================================
# TestEdit
# ===========================================================================

class TestEdit:
    def test_edit_content(self, client, test_db):
        item_id = _insert_item(test_db)
        sid = _insert_suggestion(test_db, item_id)

        resp = client.post(
            f"/api/agent/suggestions/{sid}/edit",
            json={"proposed_content": "## Updated content\nNew version."},
        )
        assert resp.status_code == 200
        assert resp.json()["status"] == "edited"

        # Verify content updated in DB
        s = test_db.get_suggestion(sid)
        assert "Updated content" in s["proposed_content"]
        assert s["status"] == "pending"  # stays pending after edit

    def test_edit_not_found(self, client, test_db):
        resp = client.post(
            "/api/agent/suggestions/999/edit",
            json={"proposed_content": "new"},
        )
        assert resp.status_code == 404

    def test_edit_already_executed(self, client, test_db):
        item_id = _insert_item(test_db)
        sid = _insert_suggestion(test_db, item_id, status="executed")

        resp = client.post(
            f"/api/agent/suggestions/{sid}/edit",
            json={"proposed_content": "new"},
        )
        assert resp.status_code == 409


# ===========================================================================
# TestHistory
# ===========================================================================

class TestHistory:
    def test_history_empty(self, client, test_db):
        resp = client.get("/api/agent/history")
        assert resp.status_code == 200
        data = resp.json()
        assert data["count"] == 0
        assert data["outcomes"] == []

    def test_history_with_outcomes(self, client, test_db):
        item_id = _insert_item(test_db)
        sid1 = _insert_suggestion(test_db, item_id)
        sid2 = _insert_suggestion(test_db, item_id, title="Rejected one")

        # Approve first (status only), reject second
        client.post(f"/api/agent/suggestions/{sid1}/approve")
        client.post(f"/api/agent/suggestions/{sid2}/reject",
                   json={"reason": "Not useful"})

        resp = client.get("/api/agent/history")
        data = resp.json()
        assert data["count"] == 2

    def test_history_respects_limit(self, client, test_db):
        item_id = _insert_item(test_db)
        # Create a suggestion for FK reference
        sid = test_db.save_suggestion({
            "digest_item_id": item_id,
            "suggestion_type": "update_doc",
            "domain": "engineering",
            "title": "Stub suggestion",
            "description": "For testing",
            "evidence": "test",
        })
        # Create several outcomes directly
        for i in range(5):
            test_db.save_outcome({
                "suggestion_id": sid,
                "outcome": "approved",
                "user_reason": None,
                "suggestion_type": "update_doc",
                "domain": "engineering",
                "confidence": "medium",
                "suggestion_title": f"Suggestion {i}",
                "source_item_title": "Source",
                "target_path": "eng/test.md",
            })

        resp = client.get("/api/agent/history", params={"limit": 2})
        assert resp.json()["count"] == 2


# ===========================================================================
# TestProfile
# ===========================================================================

class TestPreferenceProfile:
    def test_profile_empty(self, client, test_db):
        resp = client.get("/api/agent/profile")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total_outcomes"] == 0
        assert data["acceptance_stats"] == {}

    def test_profile_after_outcomes(self, client, test_db):
        """Profile should update after approve/reject decisions."""
        item_id = _insert_item(test_db)
        sid1 = _insert_suggestion(test_db, item_id)
        sid2 = _insert_suggestion(test_db, item_id, title="Reject me")

        client.post(f"/api/agent/suggestions/{sid1}/approve")
        client.post(f"/api/agent/suggestions/{sid2}/reject")

        resp = client.get("/api/agent/profile")
        data = resp.json()
        assert data["total_outcomes"] == 2
        assert "update_thesis" in data["acceptance_stats"]


# ===========================================================================
# TestInsights (Layer 3 API)
# ===========================================================================

class TestInsights:
    def test_get_empty(self, client, test_db):
        resp = client.get("/api/agent/insights")
        assert resp.status_code == 200
        data = resp.json()
        assert data["insights"] == []
        assert data["outcome_count_at_generation"] == 0

    def test_get_with_data(self, client, test_db):
        test_db.save_curated_insights(
            insights=[
                {"category": "preference", "text": "Prefers trading updates",
                 "confidence": "high", "supporting_evidence": "9/10"},
            ],
            outcome_count=20, patterns_hash="abc123",
            cost_usd=0.005, input_tokens=1500, output_tokens=400,
        )
        resp = client.get("/api/agent/insights")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["insights"]) == 1
        assert data["insights"][0]["text"] == "Prefers trading updates"
        assert data["outcome_count_at_generation"] == 20
        assert data["generation_cost_usd"] == 0.005
        assert data["generated_at"] is not None

    @patch("agent.memory._get_client")
    @patch("agent.memory._export_insights_markdown")
    def test_refresh_generates(self, mock_export, mock_anthropic, client, test_db):
        """POST /insights/refresh generates insights when profile exists."""
        # Need a preference profile
        test_db.update_preference_profile(
            acceptance_stats={"update_doc": {"accepted": 5, "rejected": 1, "rate": 0.83}},
            domain_stats={}, patterns={}, total_outcomes=6,
        )

        mock_response = MagicMock()
        mock_response.content = [MagicMock(text=json.dumps([
            {"category": "preference", "text": "Test insight",
             "confidence": "medium", "supporting_evidence": "test"},
        ]))]
        mock_response.usage = MagicMock(input_tokens=1500, output_tokens=300)
        mock_anthropic.return_value.messages.create.return_value = mock_response

        resp = client.post("/api/agent/insights/refresh")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "generated"
        assert data["insight_count"] == 1

    def test_refresh_no_profile_returns_skipped(self, client, test_db):
        resp = client.post("/api/agent/insights/refresh")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "skipped"
