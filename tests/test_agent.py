"""Tests for Agent 2: scanner, suggester, executor, memory, and DB extensions."""

import json
import os
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from data.database import DigestDatabase


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def db(tmp_path):
    """Fresh in-memory-like DB for each test."""
    db_path = tmp_path / "test.db"
    database = DigestDatabase(db_path=db_path)
    yield database
    database.close()


@pytest.fixture
def db_with_items(db):
    """DB pre-populated with digest items at various scores."""
    items = [
        {"title": "AI Agents Guide", "summary": "Guide to building agents", "url": "https://example.com/agents",
         "tags": ["#AI", "#Agents"], "relevance_score": 9, "relevance_priority": "must-read",
         "project_connections": '["ImportantDigest"]', "trend_signal": "Strong AI agent adoption trend"},
        {"title": "RAG Patterns", "summary": "RAG implementation patterns", "url": "https://example.com/rag",
         "tags": ["#RAG", "#AI"], "relevance_score": 8, "relevance_priority": "must-read",
         "project_connections": '["ImportantDigest"]', "trend_signal": ""},
        {"title": "Trading System", "summary": "Quant trading with AI", "url": "https://example.com/trading",
         "tags": ["#Trading", "#AI"], "relevance_score": 7, "relevance_priority": "worth-reading",
         "project_connections": '["TradingStrategy"]', "trend_signal": "AI in systematic trading"},
        {"title": "Random Health Article", "summary": "Vitamin D study", "url": "https://example.com/health",
         "tags": ["#Health"], "relevance_score": 2, "relevance_priority": "skip",
         "project_connections": "[]", "trend_signal": ""},
        {"title": "Low Score Tech", "summary": "Old tech news", "url": "https://example.com/old",
         "tags": ["#Tech"], "relevance_score": 4, "relevance_priority": "skim",
         "project_connections": "[]", "trend_signal": ""},
    ]
    for item in items:
        db.save_item(item)
    return db


def _ensure_suggestion_stubs(db, count=15):
    """Create executed stub suggestions so outcome FK references are valid.

    Uses 'executed' status so they don't interfere with pending/filtering tests.
    """
    for i in range(count):
        sid = db.save_suggestion({
            "digest_item_id": 1,
            "suggestion_type": "update_doc",
            "domain": "engineering",
            "title": f"Stub suggestion {i+1}",
            "description": "Stub for testing",
            "evidence": "test",
            "status": "executed",
        })
    return count


@pytest.fixture
def sample_suggestion():
    """A typical suggestion dict."""
    return {
        "id": 1,
        "digest_item_id": 1,
        "suggestion_type": "update_thesis",
        "domain": "trading",
        "title": "Update AI Capex thesis with new data",
        "description": "Add latest infrastructure spend figures to the thesis doc.",
        "proposed_content": "## Q4 2026 Update\n\n- Capex: $14.2B (+23% YoY)\n- Cloud revenue grew 30%",
        "target_path": "trading/ai-capex-thesis.md",
        "evidence": "Item reports $14.2B in capex, directly relevant to AI Capex thesis.",
        "confidence": "high",
        "status": "pending",
        "source_title": "Microsoft Q4 Earnings Report",
    }


# ---------------------------------------------------------------------------
# Database Extension Tests
# ---------------------------------------------------------------------------

class TestAgentDatabaseTables:
    """Test that Agent 2 tables are created and queryable."""

    def test_tables_exist(self, db):
        tables = db._conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        ).fetchall()
        table_names = [t[0] for t in tables]
        assert "agent_suggestions" in table_names
        assert "agent_outcomes" in table_names
        assert "agent_preference_profile" in table_names

    def test_save_and_get_suggestion(self, db_with_items):
        suggestion = {
            "digest_item_id": 1,
            "suggestion_type": "update_doc",
            "domain": "engineering",
            "title": "Add RAG pattern to notes",
            "description": "Append new pattern to engineering notes.",
            "proposed_content": "## New Pattern\n\nContent here.",
            "target_path": "engineering/rag-patterns.md",
            "evidence": "Directly relevant to ImportantDigest.",
            "confidence": "high",
        }
        row_id = db_with_items.save_suggestion(suggestion)
        assert row_id > 0

        fetched = db_with_items.get_suggestion(row_id)
        assert fetched is not None
        assert fetched["title"] == "Add RAG pattern to notes"
        assert fetched["domain"] == "engineering"
        assert fetched["status"] == "pending"
        # Joined fields from items table
        assert fetched["source_title"] == "AI Agents Guide"

    def test_list_suggestions_filter_status(self, db_with_items):
        db_with_items.save_suggestion({
            "digest_item_id": 1, "suggestion_type": "update_doc",
            "domain": "engineering", "title": "Pending one",
            "description": "Test", "evidence": "Test", "confidence": "high",
        })
        db_with_items.save_suggestion({
            "digest_item_id": 2, "suggestion_type": "create_note",
            "domain": "learning", "title": "Another one",
            "description": "Test", "evidence": "Test", "confidence": "medium",
        })

        all_items = db_with_items.list_suggestions()
        assert len(all_items) == 2

        # Update one to approved
        db_with_items.update_suggestion_status(1, "approved")
        pending = db_with_items.list_suggestions(status="pending")
        assert len(pending) == 1
        assert pending[0]["title"] == "Another one"

    def test_list_suggestions_filter_domain(self, db_with_items):
        db_with_items.save_suggestion({
            "digest_item_id": 1, "suggestion_type": "update_doc",
            "domain": "engineering", "title": "Eng one",
            "description": "Test", "evidence": "Test", "confidence": "high",
        })
        db_with_items.save_suggestion({
            "digest_item_id": 3, "suggestion_type": "update_thesis",
            "domain": "trading", "title": "Trading one",
            "description": "Test", "evidence": "Test", "confidence": "high",
        })

        eng = db_with_items.list_suggestions(domain="engineering")
        assert len(eng) == 1
        assert eng[0]["domain"] == "engineering"

    def test_update_suggestion_status_with_reason(self, db_with_items):
        row_id = db_with_items.save_suggestion({
            "digest_item_id": 1, "suggestion_type": "update_doc",
            "domain": "engineering", "title": "Test",
            "description": "Test", "evidence": "Test", "confidence": "high",
        })
        db_with_items.update_suggestion_status(
            row_id, "rejected", user_reason="Not relevant right now"
        )
        fetched = db_with_items.get_suggestion(row_id)
        assert fetched["status"] == "rejected"
        assert fetched["user_reason"] == "Not relevant right now"
        assert fetched["decided_at"] is not None

    def test_update_suggestion_with_edited_content(self, db_with_items):
        row_id = db_with_items.save_suggestion({
            "digest_item_id": 1, "suggestion_type": "update_doc",
            "domain": "engineering", "title": "Test",
            "description": "Test", "proposed_content": "Original content",
            "evidence": "Test", "confidence": "high",
        })
        db_with_items.update_suggestion_status(
            row_id, "approved", edited_content="Edited content"
        )
        fetched = db_with_items.get_suggestion(row_id)
        assert fetched["proposed_content"] == "Edited content"
        assert fetched["status"] == "approved"

    def test_get_pending_suggestion_for_item(self, db_with_items):
        """Idempotency gate helper — returns existing pending suggestion."""
        # No suggestion yet
        assert db_with_items.get_pending_suggestion_for_item(1) is None

        # Add a pending suggestion
        db_with_items.save_suggestion({
            "digest_item_id": 1, "suggestion_type": "update_doc",
            "domain": "engineering", "title": "Pending one",
            "description": "Test", "evidence": "Test", "confidence": "high",
        })
        result = db_with_items.get_pending_suggestion_for_item(1)
        assert result is not None
        assert result["title"] == "Pending one"
        assert result["status"] == "pending"

        # Approve it — should no longer return
        db_with_items.update_suggestion_status(result["id"], "approved")
        assert db_with_items.get_pending_suggestion_for_item(1) is None

    def test_save_suggestion_with_user_instructions(self, db_with_items):
        row_id = db_with_items.save_suggestion({
            "digest_item_id": 1, "suggestion_type": "update_doc",
            "domain": "engineering", "title": "With instructions",
            "description": "Test", "evidence": "Test", "confidence": "high",
            "user_instructions": "Focus on Python patterns",
        })
        fetched = db_with_items.get_suggestion(row_id)
        assert fetched["user_instructions"] == "Focus on Python patterns"

    def test_get_unprocessed_items(self, db_with_items):
        # All items with score >= 6 and no suggestions
        items = db_with_items.get_unprocessed_items(min_score=6)
        assert len(items) == 3  # scores 9, 8, 7
        assert all(i["relevance_score"] >= 6 for i in items)

        # Add a suggestion for the first item
        db_with_items.save_suggestion({
            "digest_item_id": items[0]["id"], "suggestion_type": "update_doc",
            "domain": "engineering", "title": "Test",
            "description": "Test", "evidence": "Test", "confidence": "high",
        })

        # Now only 2 unprocessed
        items2 = db_with_items.get_unprocessed_items(min_score=6)
        assert len(items2) == 2

    def test_get_unprocessed_items_min_score(self, db_with_items):
        items = db_with_items.get_unprocessed_items(min_score=8)
        assert len(items) == 2  # scores 9, 8

    def test_save_and_list_outcomes(self, db_with_items):
        _ensure_suggestion_stubs(db_with_items)
        outcome = {
            "suggestion_id": 1,
            "outcome": "approved",
            "user_reason": "Looks good",
            "suggestion_type": "update_doc",
            "domain": "engineering",
            "confidence": "high",
        }
        row_id = db_with_items.save_outcome(outcome)
        assert row_id > 0

        outcomes = db_with_items.list_outcomes()
        assert len(outcomes) == 1
        assert outcomes[0]["outcome"] == "approved"

    def test_preference_profile_upsert(self, db_with_items):
        # Initially no profile
        assert db_with_items.get_preference_profile() is None

        # Create
        db_with_items.update_preference_profile(
            acceptance_stats={"update_doc": {"accepted": 5, "rejected": 1, "rate": 0.83}},
            domain_stats={"engineering": {"accepted": 4, "rejected": 1, "rate": 0.8}},
            patterns={"prefers_additions": True},
            total_outcomes=6,
        )
        profile = db_with_items.get_preference_profile()
        assert profile is not None
        assert profile["acceptance_stats"]["update_doc"]["accepted"] == 5
        assert profile["patterns"]["prefers_additions"] is True
        assert profile["total_outcomes"] == 6

        # Update (upsert)
        db_with_items.update_preference_profile(
            acceptance_stats={"update_doc": {"accepted": 8, "rejected": 2, "rate": 0.8}},
            domain_stats={},
            patterns={},
            total_outcomes=10,
        )
        profile2 = db_with_items.get_preference_profile()
        assert profile2["total_outcomes"] == 10
        assert profile2["acceptance_stats"]["update_doc"]["accepted"] == 8


# ---------------------------------------------------------------------------
# Scanner Tests
# ---------------------------------------------------------------------------

class TestScanner:
    def test_scan_returns_high_score_items(self, db_with_items):
        from agent.scanner import scan_for_new_items
        items = scan_for_new_items(db_with_items, min_score=6)
        assert len(items) == 3
        assert all(i["relevance_score"] >= 6 for i in items)

    def test_scan_excludes_already_processed(self, db_with_items):
        from agent.scanner import scan_for_new_items
        items = scan_for_new_items(db_with_items)
        # Add suggestion for first item
        db_with_items.save_suggestion({
            "digest_item_id": items[0]["id"], "suggestion_type": "update_doc",
            "domain": "engineering", "title": "Done",
            "description": "Test", "evidence": "Test", "confidence": "high",
        })
        items2 = scan_for_new_items(db_with_items)
        assert len(items2) == len(items) - 1

    def test_scan_respects_limit(self, db_with_items):
        from agent.scanner import scan_for_new_items
        items = scan_for_new_items(db_with_items, limit=1)
        assert len(items) == 1

    def test_scan_empty_db(self, db):
        from agent.scanner import scan_for_new_items
        items = scan_for_new_items(db)
        assert items == []


# ---------------------------------------------------------------------------
# Suggester Tests
# ---------------------------------------------------------------------------

class TestSuggester:
    MOCK_HAIKU_RESPONSE = json.dumps({
        "suggestion_type": "update_thesis",
        "domain": "trading",
        "title": "Update AI Capex thesis with agent infrastructure data",
        "description": "The article reveals new infrastructure spend patterns relevant to your thesis.",
        "proposed_content": "## Agent Infrastructure\n\n- Key finding here",
        "target_path": "trading/ai-capex-thesis.md",
        "confidence": "high",
        "evidence": "Directly relevant to AI Capex thesis tracking."
    })

    MOCK_SKIP_RESPONSE = json.dumps({
        "skip": True,
        "reason": "No actionable insight for the user's active projects."
    })

    def _mock_haiku(self, response_text):
        """Build a mock Anthropic response."""
        mock_response = MagicMock()
        mock_response.content = [MagicMock(text=response_text)]
        mock_response.usage.input_tokens = 1500
        mock_response.usage.output_tokens = 200
        return mock_response

    @patch("agent.suggester._get_client")
    def test_generate_suggestion_success(self, mock_anthropic, db_with_items):
        from agent.suggester import generate_suggestion
        mock_client = MagicMock()
        mock_client.messages.create.return_value = self._mock_haiku(self.MOCK_HAIKU_RESPONSE)
        mock_anthropic.return_value = mock_client

        item = db_with_items.get_unprocessed_items()[0]
        result = generate_suggestion(item, db_with_items)

        assert result is not None
        assert result["suggestion_type"] == "update_thesis"
        assert result["domain"] == "trading"
        assert result["confidence"] == "high"
        assert result["digest_item_id"] == item["id"]
        assert "proposed_content" in result

    @patch("agent.suggester._get_client")
    def test_generate_suggestion_skip(self, mock_anthropic, db_with_items):
        from agent.suggester import generate_suggestion
        mock_client = MagicMock()
        mock_client.messages.create.return_value = self._mock_haiku(self.MOCK_SKIP_RESPONSE)
        mock_anthropic.return_value = mock_client

        item = db_with_items.get_unprocessed_items()[0]
        result = generate_suggestion(item, db_with_items)
        assert result is None

    @patch("agent.suggester._get_client")
    def test_generate_suggestion_malformed_json(self, mock_anthropic, db_with_items):
        from agent.suggester import generate_suggestion
        mock_client = MagicMock()
        mock_client.messages.create.return_value = self._mock_haiku("not json at all")
        mock_anthropic.return_value = mock_client

        item = db_with_items.get_unprocessed_items()[0]
        result = generate_suggestion(item, db_with_items)
        assert result is None

    @patch("agent.suggester._get_client")
    def test_generate_suggestion_missing_fields(self, mock_anthropic, db_with_items):
        from agent.suggester import generate_suggestion
        incomplete = json.dumps({"suggestion_type": "update_doc"})  # missing required fields
        mock_client = MagicMock()
        mock_client.messages.create.return_value = self._mock_haiku(incomplete)
        mock_anthropic.return_value = mock_client

        item = db_with_items.get_unprocessed_items()[0]
        result = generate_suggestion(item, db_with_items)
        assert result is None

    def test_generate_suggestion_empty_summary(self, db_with_items):
        from agent.suggester import generate_suggestion
        item = {"id": 99, "summary": "", "title": "Empty"}
        result = generate_suggestion(item, db_with_items)
        assert result is None

    @patch("agent.suggester._get_client")
    def test_generate_suggestion_budget_exceeded(self, mock_anthropic, db_with_items):
        from agent.suggester import generate_suggestion
        cost_tracker = MagicMock()
        cost_tracker.budget_remaining.return_value = 0.0001  # below threshold

        item = db_with_items.get_unprocessed_items()[0]
        result = generate_suggestion(item, db_with_items, cost_tracker=cost_tracker)
        assert result is None
        mock_anthropic.assert_not_called()

    @patch("agent.suggester._get_client")
    def test_generate_suggestion_tracks_cost(self, mock_anthropic, db_with_items):
        from agent.suggester import generate_suggestion
        mock_client = MagicMock()
        mock_client.messages.create.return_value = self._mock_haiku(self.MOCK_HAIKU_RESPONSE)
        mock_anthropic.return_value = mock_client

        cost_tracker = MagicMock()
        cost_tracker.budget_remaining.return_value = 1.0
        cost_tracker.record.return_value = 0.002

        item = db_with_items.get_unprocessed_items()[0]
        result = generate_suggestion(item, db_with_items, cost_tracker=cost_tracker)

        assert result is not None
        assert result["cost_usd"] == 0.002
        cost_tracker.record.assert_called_once()

    @patch("agent.suggester._get_client")
    def test_batch_generates_and_saves(self, mock_anthropic, db_with_items):
        from agent.suggester import generate_suggestions_batch
        mock_client = MagicMock()
        mock_client.messages.create.return_value = self._mock_haiku(self.MOCK_HAIKU_RESPONSE)
        mock_anthropic.return_value = mock_client

        items = db_with_items.get_unprocessed_items()
        saved = generate_suggestions_batch(items, db_with_items)

        assert len(saved) == 3  # 3 items with score >= 6
        assert all(s["id"] > 0 for s in saved)

        # Verify they're in the DB
        db_suggestions = db_with_items.list_suggestions()
        assert len(db_suggestions) == 3

    @patch("agent.suggester._get_client")
    def test_api_error_returns_none(self, mock_anthropic, db_with_items):
        from agent.suggester import generate_suggestion
        mock_client = MagicMock()
        mock_client.messages.create.side_effect = Exception("API timeout")
        mock_anthropic.return_value = mock_client

        item = db_with_items.get_unprocessed_items()[0]
        result = generate_suggestion(item, db_with_items)
        assert result is None

    @patch("agent.suggester._get_client")
    def test_generate_suggestion_with_user_instructions(self, mock_anthropic, db_with_items):
        from agent.suggester import generate_suggestion
        mock_client = MagicMock()
        mock_client.messages.create.return_value = self._mock_haiku(self.MOCK_HAIKU_RESPONSE)
        mock_anthropic.return_value = mock_client

        item = db_with_items.get_unprocessed_items()[0]
        result = generate_suggestion(
            item, db_with_items,
            user_instructions="Focus on the trading implications only",
        )

        assert result is not None
        assert result["suggestion_type"] == "update_thesis"

        # Verify instructions were included in the prompt
        call_args = mock_client.messages.create.call_args
        prompt_text = call_args.kwargs["messages"][0]["content"]
        assert "Focus on the trading implications only" in prompt_text

    @patch("agent.suggester._get_client")
    def test_generate_suggestion_without_instructions_shows_none(self, mock_anthropic, db_with_items):
        from agent.suggester import generate_suggestion
        mock_client = MagicMock()
        mock_client.messages.create.return_value = self._mock_haiku(self.MOCK_HAIKU_RESPONSE)
        mock_anthropic.return_value = mock_client

        item = db_with_items.get_unprocessed_items()[0]
        generate_suggestion(item, db_with_items)

        call_args = mock_client.messages.create.call_args
        prompt_text = call_args.kwargs["messages"][0]["content"]
        assert "(none provided)" in prompt_text


# ---------------------------------------------------------------------------
# Executor Tests
# ---------------------------------------------------------------------------

class TestExecutor:
    def test_execute_creates_new_file(self, db_with_items, tmp_path):
        from agent.executor import execute_suggestion
        import agent.executor as executor_module
        # Override staging root for test
        executor_module.STAGING_ROOT = tmp_path

        row_id = db_with_items.save_suggestion({
            "digest_item_id": 1, "suggestion_type": "update_thesis",
            "domain": "trading", "title": "Update AI Capex thesis",
            "description": "Add new data", "evidence": "Test",
            "proposed_content": "## New Data\n\n- Capex: $14B",
            "target_path": "trading/ai-capex-thesis.md",
            "confidence": "high",
        })
        suggestion = db_with_items.get_suggestion(row_id)

        result = execute_suggestion(suggestion, db_with_items)

        assert result["status"] == "executed"
        assert result["action"] == "created"
        target = tmp_path / "trading" / "ai-capex-thesis.md"
        assert target.exists()
        content = target.read_text(encoding="utf-8")
        assert "## New Data" in content
        assert "Capex: $14B" in content

        # DB status updated
        updated = db_with_items.get_suggestion(row_id)
        assert updated["status"] == "executed"
        assert updated["executed_at"] is not None

    def test_execute_appends_to_existing(self, db_with_items, tmp_path):
        from agent.executor import execute_suggestion
        import agent.executor as executor_module
        executor_module.STAGING_ROOT = tmp_path

        # Create existing file
        target = tmp_path / "trading" / "thesis.md"
        target.parent.mkdir(parents=True)
        target.write_text("# Existing Content\n\nOld data here.", encoding="utf-8")

        row_id = db_with_items.save_suggestion({
            "digest_item_id": 1, "suggestion_type": "update_thesis",
            "domain": "trading", "title": "Append data",
            "description": "Add", "evidence": "Test",
            "proposed_content": "New appended data",
            "target_path": "trading/thesis.md",
            "confidence": "high",
        })
        suggestion = db_with_items.get_suggestion(row_id)

        result = execute_suggestion(suggestion, db_with_items)

        assert result["action"] == "appended"
        content = target.read_text(encoding="utf-8")
        assert "Existing Content" in content
        assert "New appended data" in content
        assert "---" in content  # separator

    def test_execute_missing_content_fails(self, db_with_items, tmp_path):
        from agent.executor import execute_suggestion
        import agent.executor as executor_module
        executor_module.STAGING_ROOT = tmp_path

        row_id = db_with_items.save_suggestion({
            "digest_item_id": 1, "suggestion_type": "update_doc",
            "domain": "engineering", "title": "No content",
            "description": "Test", "evidence": "Test",
            "proposed_content": "",
            "target_path": "engineering/test.md",
            "confidence": "low",
        })
        suggestion = db_with_items.get_suggestion(row_id)

        result = execute_suggestion(suggestion, db_with_items)
        assert result["status"] == "failed"

    def test_execute_missing_path_fails(self, db_with_items, tmp_path):
        from agent.executor import execute_suggestion
        import agent.executor as executor_module
        executor_module.STAGING_ROOT = tmp_path

        row_id = db_with_items.save_suggestion({
            "digest_item_id": 1, "suggestion_type": "update_doc",
            "domain": "engineering", "title": "No path",
            "description": "Test", "evidence": "Test",
            "proposed_content": "Some content",
            "target_path": "",
            "confidence": "low",
        })
        suggestion = db_with_items.get_suggestion(row_id)

        result = execute_suggestion(suggestion, db_with_items)
        assert result["status"] == "failed"

    def test_execute_creates_directories(self, db_with_items, tmp_path):
        from agent.executor import execute_suggestion
        import agent.executor as executor_module
        executor_module.STAGING_ROOT = tmp_path

        row_id = db_with_items.save_suggestion({
            "digest_item_id": 1, "suggestion_type": "create_note",
            "domain": "learning", "title": "Deep nested",
            "description": "Test", "evidence": "Test",
            "proposed_content": "Content",
            "target_path": "learning/ai/agents/new-topic.md",
            "confidence": "medium",
        })
        suggestion = db_with_items.get_suggestion(row_id)

        result = execute_suggestion(suggestion, db_with_items)
        assert result["status"] == "executed"
        assert (tmp_path / "learning" / "ai" / "agents" / "new-topic.md").exists()

    def test_execute_rejects_path_traversal(self, db_with_items, tmp_path):
        """Path traversal via '../' must be rejected."""
        from agent.executor import execute_suggestion
        import agent.executor as executor_module
        executor_module.STAGING_ROOT = tmp_path

        row_id = db_with_items.save_suggestion({
            "digest_item_id": 1, "suggestion_type": "create_note",
            "domain": "engineering", "title": "Malicious path",
            "description": "Test", "evidence": "Test",
            "proposed_content": "pwned",
            "target_path": "../../etc/pwned.txt",
            "confidence": "high",
        })
        suggestion = db_with_items.get_suggestion(row_id)

        result = execute_suggestion(suggestion, db_with_items)
        assert result["status"] == "failed"
        assert "escapes staging folder" in result["error"]
        # Verify no file was written outside staging
        assert not (tmp_path.parent.parent / "etc" / "pwned.txt").exists()

    def test_execute_rejects_absolute_path(self, db_with_items, tmp_path):
        """Absolute paths that resolve outside staging must fail."""
        from agent.executor import execute_suggestion
        import agent.executor as executor_module
        executor_module.STAGING_ROOT = tmp_path

        row_id = db_with_items.save_suggestion({
            "digest_item_id": 1, "suggestion_type": "create_note",
            "domain": "engineering", "title": "Absolute path",
            "description": "Test", "evidence": "Test",
            "proposed_content": "pwned",
            "target_path": "/tmp/pwned.txt",
            "confidence": "high",
        })
        suggestion = db_with_items.get_suggestion(row_id)

        result = execute_suggestion(suggestion, db_with_items)
        assert result["status"] == "failed"


# ---------------------------------------------------------------------------
# Memory Tests
# ---------------------------------------------------------------------------

class TestMemory:
    def test_record_outcome_creates_record(self, db_with_items):
        _ensure_suggestion_stubs(db_with_items)
        from agent.memory import record_outcome
        suggestion = {
            "id": 1, "suggestion_type": "update_doc",
            "domain": "engineering", "confidence": "high",
        }
        outcome_id = record_outcome(suggestion, "approved", "Looks good", db_with_items)
        assert outcome_id > 0

        outcomes = db_with_items.list_outcomes()
        assert len(outcomes) == 1
        assert outcomes[0]["outcome"] == "approved"

    def test_record_outcome_updates_profile(self, db_with_items):
        _ensure_suggestion_stubs(db_with_items)
        from agent.memory import record_outcome

        # Record several outcomes
        for i in range(5):
            record_outcome(
                {"id": i + 1, "suggestion_type": "update_doc",
                 "domain": "engineering", "confidence": "high"},
                "approved", None, db_with_items,
            )
        for i in range(2):
            record_outcome(
                {"id": i + 10, "suggestion_type": "update_doc",
                 "domain": "engineering", "confidence": "medium"},
                "rejected", "Not useful", db_with_items,
            )

        profile = db_with_items.get_preference_profile()
        assert profile is not None
        assert profile["total_outcomes"] == 7
        stats = profile["acceptance_stats"]
        assert stats["update_doc"]["accepted"] == 5
        assert stats["update_doc"]["rejected"] == 2
        assert abs(stats["update_doc"]["rate"] - 5 / 7) < 0.01

    def test_domain_stats_computed(self, db_with_items):
        _ensure_suggestion_stubs(db_with_items)
        from agent.memory import record_outcome

        record_outcome(
            {"id": 1, "suggestion_type": "update_thesis",
             "domain": "trading", "confidence": "high"},
            "approved", None, db_with_items,
        )
        record_outcome(
            {"id": 2, "suggestion_type": "update_doc",
             "domain": "engineering", "confidence": "high"},
            "rejected", None, db_with_items,
        )

        profile = db_with_items.get_preference_profile()
        assert "trading" in profile["domain_stats"]
        assert "engineering" in profile["domain_stats"]
        assert profile["domain_stats"]["trading"]["accepted"] == 1
        assert profile["domain_stats"]["engineering"]["rejected"] == 1

    def test_pattern_detection_prefers_additions(self, db_with_items):
        from agent.memory import _detect_patterns
        acceptance_stats = {
            "update_doc": {"accepted": 8, "rejected": 1, "rate": 0.89},
            "create_note": {"accepted": 4, "rejected": 0, "rate": 1.0},
            "flag_for_review": {"accepted": 0, "rejected": 4, "rate": 0.0},
        }
        domain_stats = {}
        patterns = _detect_patterns(acceptance_stats, domain_stats)
        assert patterns.get("prefers_additions") is True

    def test_pattern_detection_strong_domain(self, db_with_items):
        from agent.memory import _detect_patterns
        acceptance_stats = {}
        domain_stats = {
            "trading": {"accepted": 9, "rejected": 1, "rate": 0.9},
            "career": {"accepted": 1, "rejected": 8, "rate": 0.11},
        }
        patterns = _detect_patterns(acceptance_stats, domain_stats)
        assert patterns.get("strong_preference_trading") is True
        assert patterns.get("avoid_career") is True

    def test_record_outcome_with_none_reason(self, db_with_items):
        _ensure_suggestion_stubs(db_with_items)
        from agent.memory import record_outcome
        outcome_id = record_outcome(
            {"id": 1, "suggestion_type": "create_note",
             "domain": "learning", "confidence": "low"},
            "approved", None, db_with_items,
        )
        assert outcome_id > 0

    def test_empty_outcomes_no_crash(self, db):
        from agent.memory import _update_profile
        # Should not crash with empty outcomes
        _update_profile(db)
        assert db.get_preference_profile() is None


# ---------------------------------------------------------------------------
# Memory Context Tests
# ---------------------------------------------------------------------------

class TestMemoryContext:
    def test_context_empty_history(self, db):
        from agent.memory import get_memory_context_for_prompt
        ctx = get_memory_context_for_prompt(db)
        assert "no history" in ctx

    def test_context_includes_aggregate_stats(self, db_with_items):
        _ensure_suggestion_stubs(db_with_items)
        from agent.memory import record_outcome, get_memory_context_for_prompt
        for _ in range(3):
            record_outcome(
                {"id": 1, "suggestion_type": "update_doc", "domain": "engineering",
                 "confidence": "high", "title": "Test", "source_title": "Source", "target_path": "eng/test.md"},
                "approved", None, db_with_items,
            )
        ctx = get_memory_context_for_prompt(db_with_items)
        assert "update_doc" in ctx
        assert "100%" in ctx  # 3/3 approved

    def test_context_includes_recent_decisions(self, db_with_items):
        _ensure_suggestion_stubs(db_with_items)
        from agent.memory import record_outcome, get_memory_context_for_prompt
        record_outcome(
            {"id": 1, "suggestion_type": "update_thesis", "domain": "trading",
             "confidence": "high", "title": "Update capex thesis", "source_title": "MSFT Q4",
             "target_path": "trading/thesis.md"},
            "rejected", "Data was stale", db_with_items,
        )
        ctx = get_memory_context_for_prompt(db_with_items)
        assert "REJECTED" in ctx
        assert "Update capex thesis" in ctx
        assert "Data was stale" in ctx

    def test_context_includes_rejection_hotspots(self, db_with_items):
        _ensure_suggestion_stubs(db_with_items)
        from agent.memory import record_outcome, get_memory_context_for_prompt
        for _ in range(3):
            record_outcome(
                {"id": 1, "suggestion_type": "flag_for_review", "domain": "career",
                 "confidence": "low", "title": "Review", "source_title": "Src", "target_path": ""},
                "rejected", None, db_with_items,
            )
        ctx = get_memory_context_for_prompt(db_with_items)
        assert "AVOID" in ctx
        assert "flag_for_review:career" in ctx

    def test_recent_outcomes_stored_with_context(self, db_with_items):
        _ensure_suggestion_stubs(db_with_items)
        from agent.memory import record_outcome
        record_outcome(
            {"id": 1, "suggestion_type": "create_note", "domain": "learning",
             "confidence": "medium", "title": "New AI pattern",
             "source_title": "Karpathy Talk", "target_path": "learning/ai.md"},
            "approved", "Good insight", db_with_items,
        )
        recent = db_with_items.get_recent_outcomes_for_prompt(limit=1)
        assert len(recent) == 1
        assert recent[0]["suggestion_title"] == "New AI pattern"
        assert recent[0]["source_item_title"] == "Karpathy Talk"
        assert recent[0]["target_path"] == "learning/ai.md"

    def test_search_outcomes_by_type(self, db_with_items):
        _ensure_suggestion_stubs(db_with_items)
        from agent.memory import record_outcome
        record_outcome(
            {"id": 1, "suggestion_type": "update_doc", "domain": "engineering",
             "confidence": "high", "title": "T1", "source_title": "S1", "target_path": ""},
            "approved", None, db_with_items,
        )
        record_outcome(
            {"id": 2, "suggestion_type": "update_thesis", "domain": "trading",
             "confidence": "high", "title": "T2", "source_title": "S2", "target_path": ""},
            "rejected", None, db_with_items,
        )
        results = db_with_items.search_outcomes(suggestion_type="update_thesis")
        assert len(results) == 1
        assert results[0]["outcome"] == "rejected"


# ---------------------------------------------------------------------------
# Curated Insights — DB Tests
# ---------------------------------------------------------------------------

class TestCuratedInsightsDB:
    def test_table_exists(self, db):
        tables = db._conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        ).fetchall()
        table_names = [t[0] for t in tables]
        assert "agent_curated_insights" in table_names

    def test_save_and_get_round_trip(self, db):
        insights = [
            {"category": "preference", "text": "User prefers trading updates",
             "confidence": "high", "supporting_evidence": "9/10 accepted"},
            {"category": "avoidance", "text": "Avoid career suggestions",
             "confidence": "medium", "supporting_evidence": "2/8 accepted"},
        ]
        db.save_curated_insights(
            insights=insights, outcome_count=20, patterns_hash="abc123",
            cost_usd=0.005, input_tokens=1500, output_tokens=400,
        )
        result = db.get_curated_insights()
        assert result is not None
        assert len(result["insights"]) == 2
        assert result["insights"][0]["text"] == "User prefers trading updates"
        assert result["outcome_count_at_generation"] == 20
        assert result["patterns_hash"] == "abc123"
        assert result["generation_cost_usd"] == 0.005
        assert result["input_tokens"] == 1500
        assert result["output_tokens"] == 400
        assert result["generated_at"] is not None

    def test_upsert_overwrites(self, db):
        db.save_curated_insights(
            insights=[{"category": "preference", "text": "First", "confidence": "low", "supporting_evidence": ""}],
            outcome_count=10, patterns_hash="aaa",
        )
        db.save_curated_insights(
            insights=[{"category": "avoidance", "text": "Second", "confidence": "high", "supporting_evidence": ""}],
            outcome_count=20, patterns_hash="bbb",
        )
        result = db.get_curated_insights()
        assert len(result["insights"]) == 1
        assert result["insights"][0]["text"] == "Second"
        assert result["outcome_count_at_generation"] == 20

    def test_generation_state_query(self, db):
        db.save_curated_insights(
            insights=[], outcome_count=15, patterns_hash="xyz789",
        )
        state = db.get_insights_generation_state()
        assert state is not None
        assert state["outcome_count_at_generation"] == 15
        assert state["patterns_hash"] == "xyz789"

    def test_empty_returns_none(self, db):
        assert db.get_curated_insights() is None
        assert db.get_insights_generation_state() is None


# ---------------------------------------------------------------------------
# Curated Insights — Memory Tests
# ---------------------------------------------------------------------------

class TestCuratedInsights:
    def test_hash_deterministic(self):
        from agent.memory import _compute_patterns_hash
        p = {"prefers_additions": True, "avoid_career": True}
        h1 = _compute_patterns_hash(p)
        h2 = _compute_patterns_hash(p)
        assert h1 == h2
        assert len(h1) == 16

    def test_hash_different_input_different_hash(self):
        from agent.memory import _compute_patterns_hash
        h1 = _compute_patterns_hash({"a": True})
        h2 = _compute_patterns_hash({"b": True})
        assert h1 != h2

    def test_should_regenerate_below_threshold_false(self, db):
        from agent.memory import _should_regenerate_insights
        # No insights + only 5 outcomes → False
        assert _should_regenerate_insights(db, 5, {}) is False

    def test_should_regenerate_at_threshold_true(self, db):
        from agent.memory import _should_regenerate_insights
        # No insights + 10 outcomes → True
        assert _should_regenerate_insights(db, 10, {}) is True

    def test_should_regenerate_count_threshold_true(self, db):
        from agent.memory import _should_regenerate_insights, _compute_patterns_hash
        # Insights exist at count 10, now at 20 → True
        patterns = {"a": True}
        db.save_curated_insights(
            insights=[], outcome_count=10,
            patterns_hash=_compute_patterns_hash(patterns),
        )
        assert _should_regenerate_insights(db, 20, patterns) is True

    def test_should_regenerate_patterns_changed_true(self, db):
        from agent.memory import _should_regenerate_insights, _compute_patterns_hash
        old_patterns = {"a": True}
        db.save_curated_insights(
            insights=[], outcome_count=10,
            patterns_hash=_compute_patterns_hash(old_patterns),
        )
        new_patterns = {"a": True, "b": True}  # changed
        assert _should_regenerate_insights(db, 12, new_patterns) is True

    def test_should_regenerate_neither_false(self, db):
        from agent.memory import _should_regenerate_insights, _compute_patterns_hash
        patterns = {"a": True}
        db.save_curated_insights(
            insights=[], outcome_count=10,
            patterns_hash=_compute_patterns_hash(patterns),
        )
        # Only 3 new outcomes, same patterns → False
        assert _should_regenerate_insights(db, 13, patterns) is False

    MOCK_INSIGHTS_RESPONSE = json.dumps([
        {"category": "preference", "text": "User prefers trading thesis updates",
         "confidence": "high", "supporting_evidence": "9/10 accepted"},
        {"category": "avoidance", "text": "Avoid career domain suggestions",
         "confidence": "medium", "supporting_evidence": "2/8 accepted"},
    ])

    def _mock_haiku(self, response_text):
        mock_response = MagicMock()
        mock_response.content = [MagicMock(text=response_text)]
        mock_response.usage.input_tokens = 2000
        mock_response.usage.output_tokens = 500
        return mock_response

    @patch("agent.memory._get_client")
    @patch("agent.memory._export_insights_markdown")
    def test_generate_success(self, mock_export, mock_anthropic, db_with_items):
        from agent.memory import generate_curated_insights
        mock_client = MagicMock()
        mock_client.messages.create.return_value = self._mock_haiku(self.MOCK_INSIGHTS_RESPONSE)
        mock_anthropic.return_value = mock_client

        # Need a preference profile
        db_with_items.update_preference_profile(
            acceptance_stats={"update_thesis": {"accepted": 9, "rejected": 1, "rate": 0.9}},
            domain_stats={"trading": {"accepted": 8, "rejected": 2, "rate": 0.8}},
            patterns={"strong_preference_trading": True},
            total_outcomes=12,
        )

        result = generate_curated_insights(db_with_items)
        assert result is not None
        assert len(result) == 2
        assert result[0]["category"] == "preference"

        # Verify saved to DB
        curated = db_with_items.get_curated_insights()
        assert curated is not None
        assert len(curated["insights"]) == 2

        # Verify markdown export was called
        mock_export.assert_called_once()

    @patch("agent.memory._get_client")
    def test_generate_no_profile_returns_none(self, mock_anthropic, db):
        from agent.memory import generate_curated_insights
        result = generate_curated_insights(db)
        assert result is None
        mock_anthropic.assert_not_called()

    @patch("agent.memory._get_client")
    def test_generate_haiku_error_returns_none(self, mock_anthropic, db_with_items):
        from agent.memory import generate_curated_insights
        mock_client = MagicMock()
        mock_client.messages.create.side_effect = Exception("API timeout")
        mock_anthropic.return_value = mock_client

        db_with_items.update_preference_profile(
            acceptance_stats={"update_doc": {"accepted": 5, "rejected": 1, "rate": 0.83}},
            domain_stats={}, patterns={}, total_outcomes=6,
        )

        result = generate_curated_insights(db_with_items)
        assert result is None

    @patch("agent.memory._get_client")
    def test_generate_bad_json_returns_none(self, mock_anthropic, db_with_items):
        from agent.memory import generate_curated_insights
        mock_client = MagicMock()
        mock_client.messages.create.return_value = self._mock_haiku("not json at all")
        mock_anthropic.return_value = mock_client

        db_with_items.update_preference_profile(
            acceptance_stats={"update_doc": {"accepted": 5, "rejected": 1, "rate": 0.83}},
            domain_stats={}, patterns={}, total_outcomes=6,
        )

        result = generate_curated_insights(db_with_items)
        assert result is None

    @patch("agent.memory._get_client")
    def test_generate_budget_exhausted_returns_none(self, mock_anthropic, db_with_items):
        from agent.memory import generate_curated_insights
        db_with_items.update_preference_profile(
            acceptance_stats={"update_doc": {"accepted": 5, "rejected": 1, "rate": 0.83}},
            domain_stats={}, patterns={}, total_outcomes=6,
        )

        cost_tracker = MagicMock()
        cost_tracker.budget_remaining.return_value = 0.0001  # below threshold

        result = generate_curated_insights(db_with_items, cost_tracker=cost_tracker)
        assert result is None
        mock_anthropic.assert_not_called()

    def test_export_markdown_creates_file(self, tmp_path, monkeypatch):
        from agent.memory import _export_insights_markdown
        import agent.memory as mem_module
        monkeypatch.setattr(mem_module, "STAGING_ROOT", tmp_path)

        insights = [
            {"category": "preference", "text": "Prefers trading updates",
             "confidence": "high", "supporting_evidence": "9/10 accepted"},
            {"category": "avoidance", "text": "Avoid career domain",
             "confidence": "medium", "supporting_evidence": "2/8 accepted"},
        ]
        _export_insights_markdown(insights, 20)

        output = tmp_path / "learned-patterns.md"
        assert output.exists()
        content = output.read_text(encoding="utf-8")
        assert "# Agent 2: Learned Patterns" in content
        assert "20 decisions" in content
        assert "Prefers trading updates" in content
        assert "**[HIGH]**" in content
        assert "## Preferences" in content
        assert "## Avoidances" in content

    def test_export_markdown_overwrites(self, tmp_path, monkeypatch):
        from agent.memory import _export_insights_markdown
        import agent.memory as mem_module
        monkeypatch.setattr(mem_module, "STAGING_ROOT", tmp_path)

        _export_insights_markdown(
            [{"category": "preference", "text": "First run",
              "confidence": "low", "supporting_evidence": ""}], 5,
        )
        _export_insights_markdown(
            [{"category": "preference", "text": "Second run",
              "confidence": "high", "supporting_evidence": ""}], 15,
        )

        output = tmp_path / "learned-patterns.md"
        content = output.read_text(encoding="utf-8")
        assert "Second run" in content
        assert "First run" not in content


# ---------------------------------------------------------------------------
# Curated Insights — Integration Tests
# ---------------------------------------------------------------------------

class TestCuratedInsightsIntegration:
    @patch("agent.memory._get_client")
    @patch("agent.memory._export_insights_markdown")
    def test_10_outcomes_triggers_generation(self, mock_export, mock_anthropic, db_with_items):
        """Recording the 10th outcome should trigger Layer 3 generation."""
        _ensure_suggestion_stubs(db_with_items)
        from agent.memory import record_outcome

        mock_client = MagicMock()
        mock_response = MagicMock()
        mock_response.content = [MagicMock(text=json.dumps([
            {"category": "preference", "text": "Auto-generated insight",
             "confidence": "low", "supporting_evidence": "10 outcomes"}
        ]))]
        mock_response.usage.input_tokens = 1500
        mock_response.usage.output_tokens = 300
        mock_client.messages.create.return_value = mock_response
        mock_anthropic.return_value = mock_client

        for i in range(10):
            record_outcome(
                {"id": i + 1, "suggestion_type": "update_doc",
                 "domain": "engineering", "confidence": "high"},
                "approved", None, db_with_items,
            )

        # Haiku should have been called for insight generation
        assert mock_client.messages.create.called
        curated = db_with_items.get_curated_insights()
        assert curated is not None

    def test_5_outcomes_does_not_trigger(self, db_with_items):
        """5 outcomes should NOT trigger Layer 3 generation."""
        _ensure_suggestion_stubs(db_with_items)
        from agent.memory import record_outcome

        for i in range(5):
            record_outcome(
                {"id": i + 1, "suggestion_type": "update_doc",
                 "domain": "engineering", "confidence": "high"},
                "approved", None, db_with_items,
            )

        curated = db_with_items.get_curated_insights()
        assert curated is None

    @patch("agent.memory._get_client")
    def test_haiku_failure_doesnt_break_layer2(self, mock_anthropic, db_with_items):
        """If Layer 3 Haiku call fails, Layer 2 should still be updated."""
        _ensure_suggestion_stubs(db_with_items)
        from agent.memory import record_outcome

        mock_client = MagicMock()
        mock_client.messages.create.side_effect = Exception("API error")
        mock_anthropic.return_value = mock_client

        for i in range(10):
            record_outcome(
                {"id": i + 1, "suggestion_type": "update_doc",
                 "domain": "engineering", "confidence": "high"},
                "approved", None, db_with_items,
            )

        # Layer 2 should still be updated
        profile = db_with_items.get_preference_profile()
        assert profile is not None
        assert profile["total_outcomes"] == 10

        # Layer 3 should NOT exist (Haiku failed)
        curated = db_with_items.get_curated_insights()
        assert curated is None


# ---------------------------------------------------------------------------
# Curated Insights — Memory Context Tests
# ---------------------------------------------------------------------------

class TestCuratedInsightsContext:
    def test_context_includes_curated_insights(self, db):
        from agent.memory import get_memory_context_for_prompt
        # Set up profile + curated insights
        db.update_preference_profile(
            acceptance_stats={"update_doc": {"accepted": 5, "rejected": 1, "rate": 0.83}},
            domain_stats={}, patterns={}, total_outcomes=6,
        )
        db.save_curated_insights(
            insights=[
                {"category": "preference", "text": "User prefers specific trading updates",
                 "confidence": "high", "supporting_evidence": "test"},
            ],
            outcome_count=6, patterns_hash="abc",
        )

        ctx = get_memory_context_for_prompt(db)
        assert "CURATED INSIGHTS" in ctx
        assert "[HIGH]" in ctx
        assert "User prefers specific trading updates" in ctx

    def test_context_works_without_insights(self, db):
        from agent.memory import get_memory_context_for_prompt
        db.update_preference_profile(
            acceptance_stats={"update_doc": {"accepted": 5, "rejected": 1, "rate": 0.83}},
            domain_stats={}, patterns={}, total_outcomes=6,
        )

        ctx = get_memory_context_for_prompt(db)
        assert "CURATED INSIGHTS" not in ctx
        assert "update_doc" in ctx  # aggregate stats still present
