"""Tests for Explorer: schemas, engine, and API endpoint."""

import json
from unittest.mock import MagicMock, patch

import pytest
from pydantic import ValidationError

from data.database import DigestDatabase
from explorer.schemas import DiagramNode, DiagramEdge, DiagramResponse


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def db(tmp_path):
    """Fresh DB for each test."""
    db_path = tmp_path / "test.db"
    database = DigestDatabase(db_path=db_path)
    yield database
    database.close()


VALID_DIAGRAM_JSON = json.dumps({
    "title": "URL Processing Pipeline",
    "description": "How ImportantDigest processes a URL from ingestion to storage.",
    "nodes": [
        {"id": "ingest", "label": "Ingest URL", "description": "Accept URL input from user",
         "node_type": "input", "details": "The user submits a URL.", "related_files": ["ingest/input_scanner.py"]},
        {"id": "extract", "label": "Extract Content", "description": "Pull article text from the URL",
         "node_type": "step", "details": "Uses trafilatura with newspaper4k fallback.",
         "related_files": ["extract/article_extractor.py"]},
        {"id": "summarize", "label": "Summarize", "description": "Claude generates a structured summary",
         "node_type": "step", "details": "Sonnet produces title, summary, takeaways, tags."},
        {"id": "score", "label": "Score Relevance", "description": "Rate content against user profile",
         "node_type": "decision", "details": "Haiku scores 1-10 relevance."},
        {"id": "store", "label": "Save to DB", "description": "Persist to SQLite with FTS5 index",
         "node_type": "store", "details": "Saved with all metadata."},
    ],
    "edges": [
        {"source": "ingest", "target": "extract", "label": "raw URL"},
        {"source": "extract", "target": "summarize", "label": "extracted text"},
        {"source": "summarize", "target": "score", "label": "summary"},
        {"source": "score", "target": "store", "label": "scored item"},
    ],
})


def _mock_response(text, input_tokens=500, output_tokens=300):
    """Build a mock Anthropic response object."""
    mock = MagicMock()
    mock.content = [MagicMock(text=text)]
    mock.usage.input_tokens = input_tokens
    mock.usage.output_tokens = output_tokens
    return mock


# ---------------------------------------------------------------------------
# Schema Tests
# ---------------------------------------------------------------------------

class TestDiagramSchemas:
    """Test Pydantic models and graph integrity validation."""

    def test_valid_diagram(self):
        data = json.loads(VALID_DIAGRAM_JSON)
        diagram = DiagramResponse(**data)
        assert diagram.title == "URL Processing Pipeline"
        assert len(diagram.nodes) == 5
        assert len(diagram.edges) == 4

    def test_duplicate_node_ids_rejected(self):
        data = json.loads(VALID_DIAGRAM_JSON)
        # Add a duplicate node
        data["nodes"].append({
            "id": "ingest", "label": "Duplicate", "description": "Dupe node",
        })
        with pytest.raises(ValidationError, match="Duplicate node IDs"):
            DiagramResponse(**data)

    def test_dangling_edge_source_rejected(self):
        data = json.loads(VALID_DIAGRAM_JSON)
        data["edges"].append({"source": "nonexistent", "target": "store"})
        with pytest.raises(ValidationError, match="Edge source 'nonexistent'"):
            DiagramResponse(**data)

    def test_dangling_edge_target_rejected(self):
        data = json.loads(VALID_DIAGRAM_JSON)
        data["edges"].append({"source": "store", "target": "missing"})
        with pytest.raises(ValidationError, match="Edge target 'missing'"):
            DiagramResponse(**data)

    def test_label_max_length(self):
        with pytest.raises(ValidationError):
            DiagramNode(id="x", label="A" * 61, description="ok")

    def test_description_max_length(self):
        with pytest.raises(ValidationError):
            DiagramNode(id="x", label="ok", description="A" * 201)

    def test_valid_node_types(self):
        for nt in ["step", "decision", "input", "output", "store"]:
            node = DiagramNode(id="x", label="Test", description="Test", node_type=nt)
            assert node.node_type == nt

    def test_invalid_node_type(self):
        with pytest.raises(ValidationError):
            DiagramNode(id="x", label="Test", description="Test", node_type="invalid")


# ---------------------------------------------------------------------------
# Engine Tests
# ---------------------------------------------------------------------------

class TestExplorerEngine:
    """Test diagram generation engine."""

    @patch("explorer.engine._get_client")
    @patch("explorer.engine.retrieve_sources", return_value=[])
    def test_valid_diagram_returned(self, _mock_sources, mock_client, db):
        from explorer.engine import generate_diagram

        mock_client.return_value.messages.create.return_value = _mock_response(VALID_DIAGRAM_JSON)

        result = generate_diagram("How does the pipeline work?", db)
        assert result is not None
        assert result["diagram"]["title"] == "URL Processing Pipeline"
        assert len(result["diagram"]["nodes"]) == 5
        assert len(result["diagram"]["edges"]) == 4
        assert result["input_tokens"] == 500
        assert result["output_tokens"] == 300

    @patch("explorer.engine._get_client")
    @patch("explorer.engine.retrieve_sources", return_value=[])
    def test_json_parse_error_returns_none(self, _mock_sources, mock_client, db):
        from explorer.engine import generate_diagram

        mock_client.return_value.messages.create.return_value = _mock_response("not valid json {{{")

        result = generate_diagram("question?", db)
        assert result is None

    @patch("explorer.engine._get_client")
    @patch("explorer.engine.retrieve_sources", return_value=[])
    def test_duplicate_ids_returns_none(self, _mock_sources, mock_client, db):
        from explorer.engine import generate_diagram

        bad_json = json.dumps({
            "title": "Test", "description": "Test",
            "nodes": [
                {"id": "a", "label": "A", "description": "A"},
                {"id": "a", "label": "B", "description": "B"},
            ],
            "edges": [],
        })
        mock_client.return_value.messages.create.return_value = _mock_response(bad_json)

        result = generate_diagram("question?", db)
        assert result is None

    @patch("explorer.engine._get_client")
    @patch("explorer.engine.retrieve_sources", return_value=[])
    def test_dangling_edge_returns_none(self, _mock_sources, mock_client, db):
        from explorer.engine import generate_diagram

        bad_json = json.dumps({
            "title": "Test", "description": "Test",
            "nodes": [{"id": "a", "label": "A", "description": "A"}],
            "edges": [{"source": "a", "target": "nonexistent"}],
        })
        mock_client.return_value.messages.create.return_value = _mock_response(bad_json)

        result = generate_diagram("question?", db)
        assert result is None

    @patch("explorer.engine._get_client")
    @patch("explorer.engine.retrieve_sources", return_value=[])
    def test_markdown_fence_stripping(self, _mock_sources, mock_client, db):
        from explorer.engine import generate_diagram

        fenced = f"```json\n{VALID_DIAGRAM_JSON}\n```"
        mock_client.return_value.messages.create.return_value = _mock_response(fenced)

        result = generate_diagram("question?", db)
        assert result is not None
        assert result["diagram"]["title"] == "URL Processing Pipeline"

    @patch("explorer.engine._get_client")
    @patch("explorer.engine.retrieve_sources", return_value=[])
    def test_unclosed_fence_stripping(self, _mock_sources, mock_client, db):
        from explorer.engine import generate_diagram

        # Simulate max_tokens hit — no closing ```
        unclosed = f"```json\n{VALID_DIAGRAM_JSON}"
        mock_client.return_value.messages.create.return_value = _mock_response(unclosed)

        result = generate_diagram("question?", db)
        assert result is not None
        assert result["diagram"]["title"] == "URL Processing Pipeline"

    @patch("explorer.engine.retrieve_sources", return_value=[])
    def test_budget_exhausted_returns_none(self, _mock_sources, db):
        from explorer.engine import generate_diagram
        from summarize.cost_tracker import CostTracker

        ct = CostTracker(budget=0.001)
        ct.total_cost = 0.999  # nearly exhausted
        result = generate_diagram("question?", db, cost_tracker=ct)
        assert result is None

    @patch("explorer.engine._get_client")
    @patch("explorer.engine.retrieve_sources", return_value=[])
    def test_cost_tracked(self, _mock_sources, mock_client, db):
        from explorer.engine import generate_diagram
        from summarize.cost_tracker import CostTracker

        mock_client.return_value.messages.create.return_value = _mock_response(
            VALID_DIAGRAM_JSON, input_tokens=1000, output_tokens=500,
        )

        ct = CostTracker(budget=1.0)
        result = generate_diagram("question?", db, cost_tracker=ct)
        assert result is not None
        assert result["cost_usd"] > 0
        assert ct.total_cost > 0
        assert len(ct.items) == 1
        assert ct.items[0]["label"].startswith("explorer:")


# ---------------------------------------------------------------------------
# Refine Engine Tests
# ---------------------------------------------------------------------------

VALID_REFINE_JSON = json.dumps({
    "refinements": [
        {"question": "How does the 4-call pipeline process a single URL?", "scope": "Full pipeline"},
        {"question": "How does the relevance scorer use the profile?", "scope": "Scoring"},
        {"question": "How does the RAG retriever find context?", "scope": "Retrieval"},
    ]
})


class TestRefineEngine:
    """Test question refinement engine."""

    @patch("explorer.engine._get_client")
    @patch("explorer.engine.retrieve_sources", return_value=[])
    def test_valid_refinements_returned(self, _mock_sources, mock_client, db):
        from explorer.engine import refine_question

        mock_client.return_value.messages.create.return_value = _mock_response(
            VALID_REFINE_JSON, input_tokens=200, output_tokens=100,
        )

        result = refine_question("How does the pipeline work?", db)
        assert result is not None
        assert len(result) == 3
        assert result[0]["scope"] == "Full pipeline"

    @patch("explorer.engine._get_client")
    @patch("explorer.engine.retrieve_sources", return_value=[])
    def test_json_error_returns_none(self, _mock_sources, mock_client, db):
        from explorer.engine import refine_question

        mock_client.return_value.messages.create.return_value = _mock_response("bad json")

        result = refine_question("question?", db)
        assert result is None

    @patch("explorer.engine._get_client")
    @patch("explorer.engine.retrieve_sources", return_value=[])
    def test_empty_refinements_returns_none(self, _mock_sources, mock_client, db):
        from explorer.engine import refine_question

        mock_client.return_value.messages.create.return_value = _mock_response(
            json.dumps({"refinements": []})
        )

        result = refine_question("question?", db)
        assert result is None


# ---------------------------------------------------------------------------
# API Tests
# ---------------------------------------------------------------------------

class TestExplorerAPI:
    """Test the /api/explorer/generate endpoint."""

    @patch("explorer.engine._get_client")
    @patch("explorer.engine.retrieve_sources", return_value=[])
    def test_generate_success(self, _mock_sources, mock_client):
        from fastapi.testclient import TestClient
        from api.app import app

        mock_client.return_value.messages.create.return_value = _mock_response(VALID_DIAGRAM_JSON)

        with TestClient(app) as client:
            resp = client.post("/api/explorer/generate", json={"question": "How does the pipeline work?"})
            assert resp.status_code == 200
            data = resp.json()
            assert data["title"] == "URL Processing Pipeline"
            assert len(data["nodes"]) == 5
            assert len(data["edges"]) == 4

    def test_question_too_short(self):
        from fastapi.testclient import TestClient
        from api.app import app

        with TestClient(app) as client:
            resp = client.post("/api/explorer/generate", json={"question": "Hi"})
            assert resp.status_code == 422

    @patch("explorer.engine._get_client")
    @patch("explorer.engine.retrieve_sources", return_value=[])
    def test_refine_success(self, _mock_sources, mock_client):
        from fastapi.testclient import TestClient
        from api.app import app

        mock_client.return_value.messages.create.return_value = _mock_response(VALID_REFINE_JSON)

        with TestClient(app) as client:
            resp = client.post("/api/explorer/refine", json={"question": "How does the pipeline work?"})
            assert resp.status_code == 200
            data = resp.json()
            assert len(data["refinements"]) == 3
            assert data["refinements"][0]["scope"] == "Full pipeline"

    @patch("explorer.engine._get_client")
    @patch("explorer.engine.retrieve_sources", return_value=[])
    def test_llm_failure_returns_422(self, _mock_sources, mock_client):
        from fastapi.testclient import TestClient
        from api.app import app

        mock_client.return_value.messages.create.return_value = _mock_response("broken json {{{")

        with TestClient(app) as client:
            resp = client.post("/api/explorer/generate", json={"question": "How does relevance scoring work?"})
            assert resp.status_code == 422
            assert "Could not generate diagram" in resp.json()["detail"]
