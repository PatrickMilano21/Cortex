"""Tests for the connection analysis system (Call 3)."""
import json
import sqlite3
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from dossier.dossier_generator import (
    _parse_connections,
    analyze_connections,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def sample_summary():
    return {
        "title": "RAG Pipeline Optimization Techniques",
        "summary": "An article exploring advanced techniques for optimizing RAG pipelines including chunk sizing, re-ranking, and hybrid search.",
        "takeaways": [
            "Smaller chunks with overlap improve retrieval precision",
            "Re-ranking with cross-encoders boosts relevance",
            "Hybrid search combines BM25 with vector similarity",
        ],
        "tags": ["#RAG", "#AI", "#Engineering"],
    }


@pytest.fixture
def sample_relevance():
    return {
        "score": 8,
        "priority": "must-read",
        "reason": "Directly relevant to ImportantDigest vector store",
        "domains": ["engineering"],
    }


@pytest.fixture
def sample_relevance_low():
    return {
        "score": 2,
        "priority": "skip",
        "reason": "Not relevant",
        "domains": [],
    }


@pytest.fixture
def sample_connections():
    return {
        "project_connections": [
            {"project": "ImportantDigest", "suggestion": "Apply re-ranking to profile vector search to improve relevance scoring accuracy"},
            {"project": "Morning Report", "suggestion": "Use hybrid search for source retrieval to reduce missed articles"},
        ],
        "trend_signal": "RAG optimization is shifting from retrieval-only to generation-aware pipelines that feed back quality signals.",
    }


@pytest.fixture
def haiku_response_text():
    return """## Project Connections
- ImportantDigest: Apply re-ranking to profile vector search to improve relevance scoring accuracy
- Morning Report: Use hybrid search for source retrieval to reduce missed articles

## Trend Signal
RAG optimization is shifting from retrieval-only to generation-aware pipelines that feed back quality signals."""


# ---------------------------------------------------------------------------
# TestParseConnections
# ---------------------------------------------------------------------------

class TestParseConnections:

    def test_complete_response(self, haiku_response_text):
        result = _parse_connections(haiku_response_text)
        assert len(result["project_connections"]) == 2
        assert result["project_connections"][0]["project"] == "ImportantDigest"
        assert "re-ranking" in result["project_connections"][0]["suggestion"]
        assert "shifting" in result["trend_signal"]

    def test_no_connections(self):
        raw = "## Project Connections\nNone\n\n## Trend Signal\nSome trend here."
        result = _parse_connections(raw)
        assert result["project_connections"] == []
        assert result["trend_signal"] == "Some trend here."

    def test_no_trend(self):
        raw = "## Project Connections\n- MyProject: Do something\n\n## Trend Signal\nNone"
        result = _parse_connections(raw)
        assert len(result["project_connections"]) == 1
        assert result["trend_signal"] == ""

    def test_empty_input(self):
        result = _parse_connections("")
        assert result["project_connections"] == []
        assert result["trend_signal"] == ""

    def test_single_connection(self):
        raw = "## Project Connections\n- ImportantDigest: Improve vector search\n\n## Trend Signal\nNone"
        result = _parse_connections(raw)
        assert len(result["project_connections"]) == 1
        assert result["project_connections"][0]["project"] == "ImportantDigest"

    def test_missing_sections(self):
        raw = "Some random text without proper headers."
        result = _parse_connections(raw)
        assert result["project_connections"] == []
        assert result["trend_signal"] == ""


# ---------------------------------------------------------------------------
# TestAnalyzeConnections
# ---------------------------------------------------------------------------

class TestAnalyzeConnections:

    @patch("dossier.dossier_generator._get_client")
    def test_mock_haiku_call(self, mock_anthropic_cls, sample_summary, sample_relevance, haiku_response_text):
        mock_client = MagicMock()
        mock_anthropic_cls.return_value = mock_client
        mock_response = MagicMock()
        mock_response.content = [MagicMock(text=haiku_response_text)]
        mock_response.usage.input_tokens = 1200
        mock_response.usage.output_tokens = 150
        mock_client.messages.create.return_value = mock_response

        pm = MagicMock()
        pm.search.return_value = [{"text": "some context"}]
        pm.get_profile_summary.return_value = "Profile summary text"

        result = analyze_connections(sample_summary, sample_relevance, pm)

        assert len(result["project_connections"]) == 2
        assert result["trend_signal"] != ""
        mock_client.messages.create.assert_called_once()

    @patch("dossier.dossier_generator._get_client")
    def test_low_score_still_calls_api(self, mock_anthropic_cls, sample_summary, sample_relevance_low, haiku_response_text):
        """Low relevance score should NOT skip — user already curated the content."""
        mock_client = MagicMock()
        mock_anthropic_cls.return_value = mock_client
        mock_response = MagicMock()
        mock_response.content = [MagicMock(text="## Project Connections\nNone\n\n## Trend Signal\nNone")]
        mock_response.usage.input_tokens = 1200
        mock_response.usage.output_tokens = 50
        mock_client.messages.create.return_value = mock_response

        pm = MagicMock()
        pm.search.return_value = []
        pm.get_profile_summary.return_value = "Profile"

        result = analyze_connections(sample_summary, sample_relevance_low, pm)
        mock_client.messages.create.assert_called_once()

    @patch("dossier.dossier_generator._get_client")
    def test_none_relevance_still_calls_api(self, mock_anthropic_cls, sample_summary, haiku_response_text):
        """None relevance (no profile scoring) should still analyze connections."""
        mock_client = MagicMock()
        mock_anthropic_cls.return_value = mock_client
        mock_response = MagicMock()
        mock_response.content = [MagicMock(text=haiku_response_text)]
        mock_response.usage.input_tokens = 1200
        mock_response.usage.output_tokens = 150
        mock_client.messages.create.return_value = mock_response

        pm = MagicMock()
        pm.search.return_value = []
        pm.get_profile_summary.return_value = "Profile"

        result = analyze_connections(sample_summary, None, pm)
        assert mock_client.messages.create.called

    @patch("dossier.dossier_generator._get_client")
    def test_cost_tracking(self, mock_anthropic_cls, sample_summary, sample_relevance, haiku_response_text):
        mock_client = MagicMock()
        mock_anthropic_cls.return_value = mock_client
        mock_response = MagicMock()
        mock_response.content = [MagicMock(text=haiku_response_text)]
        mock_response.usage.input_tokens = 1200
        mock_response.usage.output_tokens = 150
        mock_client.messages.create.return_value = mock_response

        pm = MagicMock()
        pm.search.return_value = []
        pm.get_profile_summary.return_value = "Profile"

        cost_tracker = MagicMock()
        cost_tracker.record.return_value = 0.002
        cost_tracker.budget_remaining.return_value = 0.50

        analyze_connections(sample_summary, sample_relevance, pm, cost_tracker)
        cost_tracker.record.assert_called_once()

    @patch("dossier.dossier_generator._get_client")
    def test_api_error_fallback(self, mock_anthropic_cls, sample_summary, sample_relevance):
        mock_client = MagicMock()
        mock_anthropic_cls.return_value = mock_client
        mock_client.messages.create.side_effect = Exception("API down")

        pm = MagicMock()
        pm.search.return_value = []
        pm.get_profile_summary.return_value = "Profile"

        result = analyze_connections(sample_summary, sample_relevance, pm)
        assert result["project_connections"] == []
        assert result["trend_signal"] == ""



# ---------------------------------------------------------------------------
# TestDatabaseIntegration
# ---------------------------------------------------------------------------

class TestDatabaseIntegration:

    def test_round_trip_new_fields(self, tmp_path):
        from data.database import DigestDatabase
        db = DigestDatabase(tmp_path / "test.db")
        row_id = db.save_item({
            "url": "https://example.com/test",
            "title": "Test Item",
            "summary": "A test summary",
            "project_connections": [
                {"project": "ImportantDigest", "suggestion": "Use this technique"},
            ],
            "trend_signal": "Growing trend in RAG",
            "dossier_file": "2026-02-09_test-item.docx",
        })
        item = db.get_by_id(row_id)
        assert item["project_connections"] == [
            {"project": "ImportantDigest", "suggestion": "Use this technique"},
        ]
        assert item["trend_signal"] == "Growing trend in RAG"
        assert item["dossier_file"] == "2026-02-09_test-item.docx"
        db.close()

    def test_json_serialization_project_connections(self, tmp_path):
        from data.database import DigestDatabase
        db = DigestDatabase(tmp_path / "test.db")
        conns = [
            {"project": "A", "suggestion": "Do X"},
            {"project": "B", "suggestion": "Do Y"},
        ]
        row_id = db.save_item({
            "url": "https://example.com/multi",
            "title": "Multi-connection",
            "project_connections": conns,
        })
        item = db.get_by_id(row_id)
        assert isinstance(item["project_connections"], list)
        assert len(item["project_connections"]) == 2
        assert item["project_connections"][0]["project"] == "A"
        assert item["project_connections"][1]["suggestion"] == "Do Y"
        db.close()
