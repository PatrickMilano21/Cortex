"""Tests for the Chat API endpoints (api/chat_api.py)."""

import json
import pytest
from unittest.mock import patch, MagicMock

from fastapi.testclient import TestClient

from api.app import app
from data.database import DigestDatabase


# ---------------------------------------------------------------------------
# Async iterator helper for mocking async chat_stream
# ---------------------------------------------------------------------------

class _AsyncIterator:
    """Wraps a list into an async iterator for mocking async for loops."""
    def __init__(self, items):
        self._iter = iter(items)

    def __aiter__(self):
        return self

    async def __anext__(self):
        try:
            return next(self._iter)
        except StopIteration:
            raise StopAsyncIteration


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def test_db(tmp_path):
    """Create a temporary DigestDatabase and attach it to app.state."""
    db = DigestDatabase(tmp_path / "test_chat_api.db")
    chat_db = DigestDatabase(tmp_path / "test_chat_api.db")  # Separate connection for async chat
    app.state.db = db
    app.state.chat_db = chat_db
    app.state.profile_manager = None
    yield db
    db.close()
    chat_db.close()


@pytest.fixture
def client(test_db):
    """FastAPI TestClient with test DB wired in."""
    return TestClient(app, raise_server_exceptions=False)


# ===========================================================================
# Conversations CRUD
# ===========================================================================

class TestConversations:
    def test_list_empty(self, client, test_db):
        resp = client.get("/api/chat/conversations")
        assert resp.status_code == 200
        data = resp.json()
        assert data["count"] == 0
        assert data["conversations"] == []

    def test_list_with_conversations(self, client, test_db):
        test_db.create_conversation("First Chat", "haiku")
        test_db.create_conversation("Second Chat", "sonnet")
        resp = client.get("/api/chat/conversations")
        assert resp.status_code == 200
        assert resp.json()["count"] == 2

    def test_get_conversation(self, client, test_db):
        cid = test_db.create_conversation("Test Chat", "haiku")
        resp = client.get(f"/api/chat/conversations/{cid}")
        assert resp.status_code == 200
        data = resp.json()
        assert data["title"] == "Test Chat"
        assert data["model"] == "haiku"
        assert data["message_count"] == 0

    def test_get_conversation_not_found(self, client, test_db):
        resp = client.get("/api/chat/conversations/9999")
        assert resp.status_code == 404

    def test_delete_conversation(self, client, test_db):
        cid = test_db.create_conversation("To Delete", "haiku")
        test_db.save_message(cid, "user", "Hello")
        resp = client.delete(f"/api/chat/conversations/{cid}")
        assert resp.status_code == 200
        assert resp.json()["deleted"] is True
        # Verify gone
        assert test_db.get_conversation(cid) is None

    def test_delete_not_found(self, client, test_db):
        resp = client.delete("/api/chat/conversations/9999")
        assert resp.status_code == 404


# ===========================================================================
# Messages
# ===========================================================================

class TestMessages:
    def test_get_messages(self, client, test_db):
        cid = test_db.create_conversation("Chat", "haiku")
        test_db.save_message(cid, "user", "Hello")
        test_db.save_message(cid, "assistant", "Hi!")
        resp = client.get(f"/api/chat/conversations/{cid}/messages")
        assert resp.status_code == 200
        data = resp.json()
        assert data["count"] == 2
        assert data["messages"][0]["role"] == "user"
        assert data["messages"][1]["role"] == "assistant"

    def test_get_messages_not_found(self, client, test_db):
        resp = client.get("/api/chat/conversations/9999/messages")
        assert resp.status_code == 404

    def test_get_messages_with_limit(self, client, test_db):
        cid = test_db.create_conversation("Chat", "haiku")
        for i in range(10):
            test_db.save_message(cid, "user", f"Message {i}")
        resp = client.get(f"/api/chat/conversations/{cid}/messages", params={"limit": 5})
        assert resp.json()["count"] == 5


# ===========================================================================
# End Conversation
# ===========================================================================

class TestEndConversation:
    @patch("chat.memory._get_client")
    def test_end_with_summary(self, mock_get_client, client, test_db):
        cid = test_db.create_conversation("Chat", "haiku")
        for i in range(5):
            test_db.save_message(cid, "user" if i % 2 == 0 else "assistant", f"Msg {i}")

        mock_response = MagicMock()
        mock_response.content = [MagicMock(text=json.dumps({
            "topics_discussed": ["test"],
            "key_outcomes": [],
            "follow_up_needed": [],
            "summary_text": "Test summary.",
        }))]
        mock_response.usage.input_tokens = 300
        mock_response.usage.output_tokens = 80
        mock_get_client.return_value.messages.create.return_value = mock_response

        resp = client.post(f"/api/chat/conversations/{cid}/end")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "summarized"
        assert data["summary"]["summary_text"] == "Test summary."

    def test_end_below_threshold(self, client, test_db):
        cid = test_db.create_conversation("Short Chat", "haiku")
        test_db.save_message(cid, "user", "Hi")
        resp = client.post(f"/api/chat/conversations/{cid}/end")
        assert resp.status_code == 200
        assert resp.json()["status"] == "ended"
        assert resp.json()["summary"] is None

    def test_end_not_found(self, client, test_db):
        resp = client.post("/api/chat/conversations/9999/end")
        assert resp.status_code == 404


# ===========================================================================
# Chat SSE Endpoint
# ===========================================================================

class TestChatSSE:
    @patch("chat.engine.chat_stream")
    def test_chat_creates_conversation(self, mock_stream, client, test_db):
        mock_stream.return_value = _AsyncIterator([
            {"type": "sources", "sources": []},
            {"type": "text", "content": "Hello!"},
            {"type": "done", "message": {
                "id": 1, "role": "assistant", "content": "Hello!",
                "sources_used": [], "model_used": "haiku",
                "cost_usd": 0.001, "input_tokens": 50, "output_tokens": 20,
            }},
        ])

        resp = client.post("/api/chat/chat", json={
            "message": "Hello, what is ImportantDigest?",
        })
        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("text/event-stream")

        # Should have created a conversation
        convs = test_db.list_conversations()
        assert len(convs) == 1
        assert convs[0]["title"].startswith("Hello")

    @patch("chat.engine.chat_stream")
    def test_chat_uses_existing_conversation(self, mock_stream, client, test_db):
        cid = test_db.create_conversation("Existing Chat", "haiku")

        mock_stream.return_value = _AsyncIterator([
            {"type": "sources", "sources": []},
            {"type": "done", "message": {
                "id": 2, "role": "assistant", "content": "Response",
                "sources_used": [], "model_used": "haiku",
                "cost_usd": 0.001, "input_tokens": 50, "output_tokens": 20,
            }},
        ])

        resp = client.post("/api/chat/chat", json={
            "conversation_id": cid,
            "message": "Continue chat",
        })
        assert resp.status_code == 200
        # Should not create a new conversation
        convs = test_db.list_conversations()
        assert len(convs) == 1

    def test_chat_conversation_not_found(self, client, test_db):
        resp = client.post("/api/chat/chat", json={
            "conversation_id": 9999,
            "message": "Hello",
        })
        assert resp.status_code == 404


# ===========================================================================
# Episodic Events
# ===========================================================================

class TestEvents:
    def test_list_empty(self, client, test_db):
        resp = client.get("/api/chat/events")
        assert resp.status_code == 200
        assert resp.json()["count"] == 0

    def test_list_with_events(self, client, test_db):
        test_db.save_episodic_event({"type": "preference", "topic": "dark mode"})
        test_db.save_episodic_event({"type": "insight", "topic": "RAG patterns"})
        resp = client.get("/api/chat/events")
        assert resp.json()["count"] == 2

    def test_list_filter_by_type(self, client, test_db):
        test_db.save_episodic_event({"type": "preference", "topic": "A"})
        test_db.save_episodic_event({"type": "insight", "topic": "B"})
        resp = client.get("/api/chat/events", params={"type": "preference"})
        assert resp.json()["count"] == 1

    def test_delete_event(self, client, test_db):
        eid = test_db.save_episodic_event({"type": "insight", "topic": "test"})
        resp = client.delete(f"/api/chat/events/{eid}")
        assert resp.status_code == 200
        assert resp.json()["deleted"] is True

    def test_delete_not_found(self, client, test_db):
        resp = client.delete("/api/chat/events/9999")
        assert resp.status_code == 404


# ===========================================================================
# Chat Stats
# ===========================================================================

class TestChatStatsAPI:
    def test_stats_empty(self, client, test_db):
        resp = client.get("/api/chat/stats")
        assert resp.status_code == 200
        data = resp.json()
        assert data["conversations"] == 0
        assert data["messages"] == 0
        assert data["total_cost"] == 0.0

    def test_stats_with_data(self, client, test_db):
        cid = test_db.create_conversation("Chat", "haiku")
        test_db.save_message(cid, "user", "Hello")
        test_db.save_message(cid, "assistant", "Hi!",
                             cost_usd=0.002, input_tokens=100, output_tokens=50)
        resp = client.get("/api/chat/stats")
        data = resp.json()
        assert data["conversations"] == 1
        assert data["messages"] == 2
        assert data["total_cost"] == 0.002


# ===========================================================================
# NEW: SSE Event Format (test coverage H1)
# ===========================================================================

class TestChatSSEParsing:
    @patch("chat.engine.chat_stream")
    def test_sse_event_format(self, mock_stream, client, test_db):
        """Verify SSE events follow event: type\ndata: json\n\n format."""
        mock_stream.return_value = _AsyncIterator([
            {"type": "sources", "sources": [{"index": 1, "type": "digest", "title": "Test"}]},
            {"type": "text", "content": "Hi!"},
            {"type": "done", "message": {"id": 1, "content": "Hi!"}},
        ])

        cid = test_db.create_conversation("Test", "haiku")
        resp = client.post("/api/chat/chat", json={
            "conversation_id": cid,
            "message": "Test",
        })
        body = resp.text

        # Should contain properly formatted SSE events
        assert "event: sources\n" in body
        assert "event: text\n" in body
        assert "event: done\n" in body

        # Each data line should be valid JSON
        for line in body.strip().split("\n"):
            if line.startswith("data: "):
                parsed = json.loads(line[6:])
                assert "type" in parsed


# ===========================================================================
# NEW: Auto-End Previous Conversation (C5)
# ===========================================================================

class TestAutoEnd:
    @patch("chat.memory._get_client")
    @patch("chat.engine.chat_stream")
    def test_auto_end_previous_conversation(self, mock_stream, mock_get_client, client, test_db):
        """Starting new conversation auto-ends previous one with summary."""
        # Create a conversation with 5+ messages
        cid = test_db.create_conversation("Old Chat", "haiku")
        for i in range(6):
            test_db.save_message(cid, "user" if i % 2 == 0 else "assistant", f"Msg {i}")

        mock_summary = MagicMock()
        mock_summary.content = [MagicMock(text=json.dumps({
            "topics_discussed": ["auto-end"],
            "key_outcomes": [],
            "follow_up_needed": [],
            "summary_text": "Auto-ended conversation.",
        }))]
        mock_summary.usage.input_tokens = 100
        mock_summary.usage.output_tokens = 50
        mock_get_client.return_value.messages.create.return_value = mock_summary

        mock_stream.return_value = _AsyncIterator([
            {"type": "sources", "sources": []},
            {"type": "done", "message": {"id": 1, "content": "New chat!"}},
        ])

        # Send message without conversation_id → triggers new conversation + auto-end
        resp = client.post("/api/chat/chat", json={
            "message": "Start fresh",
        })
        assert resp.status_code == 200

        # Old conversation should have a summary
        old_conv = test_db.get_conversation(cid)
        assert old_conv["summary"] is not None


# ===========================================================================
# NEW: Model Validation (H16)
# ===========================================================================

class TestModelValidation:
    def test_chat_invalid_model_422(self, client, test_db):
        """Invalid model string gets 422 from Pydantic validation."""
        resp = client.post("/api/chat/chat", json={
            "message": "Hello",
            "model": "gpt-4",
        })
        assert resp.status_code == 422


# ===========================================================================
# NEW: Boundary Threshold (H5)
# ===========================================================================

class TestBoundaryThreshold:
    @patch("chat.memory._get_client")
    def test_end_at_exact_threshold(self, mock_get_client, client, test_db):
        """Exactly CHAT_SUMMARY_THRESHOLD messages generates summary."""
        from config import CHAT_SUMMARY_THRESHOLD
        cid = test_db.create_conversation("Threshold Chat", "haiku")
        for i in range(CHAT_SUMMARY_THRESHOLD):
            test_db.save_message(cid, "user" if i % 2 == 0 else "assistant", f"Msg {i}")

        mock_response = MagicMock()
        mock_response.content = [MagicMock(text=json.dumps({
            "topics_discussed": ["boundary"],
            "key_outcomes": [],
            "follow_up_needed": [],
            "summary_text": "At threshold.",
        }))]
        mock_response.usage.input_tokens = 100
        mock_response.usage.output_tokens = 50
        mock_get_client.return_value.messages.create.return_value = mock_response

        resp = client.post(f"/api/chat/conversations/{cid}/end")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "summarized"
        assert data["summary"] is not None


# ===========================================================================
# NEW: Message Validation (Audit v2)
# ===========================================================================

class TestMessageValidation:
    def test_empty_message_422(self, client, test_db):
        """Empty message string returns 422 validation error."""
        resp = client.post("/api/chat/chat", json={
            "message": "",
        })
        assert resp.status_code == 422

    def test_long_message_422(self, client, test_db):
        """Message > 10000 chars returns 422 validation error."""
        resp = client.post("/api/chat/chat", json={
            "message": "x" * 10001,
        })
        assert resp.status_code == 422

    @patch("chat.engine.chat_stream")
    def test_valid_message_ok(self, mock_stream, client, test_db):
        """Normal message works fine."""
        mock_stream.return_value = _AsyncIterator([
            {"type": "sources", "sources": []},
            {"type": "done", "message": {"id": 1, "content": "Ok"}},
        ])
        resp = client.post("/api/chat/chat", json={
            "message": "Hello!",
        })
        assert resp.status_code == 200


# ===========================================================================
# NEW: Budget Pre-load (Audit v2)
# ===========================================================================

class TestBudgetPreload:
    @patch("chat.engine.chat_stream")
    def test_budget_preloads_db_cost(self, mock_stream, client, test_db):
        """Verify cost_tracker has pre-loaded cost from DB."""
        # Create some prior cost in the DB
        cid = test_db.create_conversation("Prior Chat", "haiku")
        test_db.save_message(cid, "assistant", "Response",
                             cost_usd=0.5, input_tokens=1000, output_tokens=500)

        captured_tracker = {}
        def capture_stream(*args, **kwargs):
            captured_tracker["cost_tracker"] = kwargs.get("cost_tracker")
            return _AsyncIterator([
                {"type": "sources", "sources": []},
                {"type": "done", "message": {"id": 1, "content": "Ok"}},
            ])
        mock_stream.side_effect = capture_stream

        resp = client.post("/api/chat/chat", json={
            "conversation_id": cid,
            "message": "Hello",
        })
        assert resp.status_code == 200
        # The cost tracker should have pre-loaded the 0.5 cost
        ct = captured_tracker.get("cost_tracker")
        assert ct is not None
        assert ct.total_cost >= 0.5


# ===========================================================================
# NEW: Auto-End Skips Streaming (Audit v2)
# ===========================================================================

class TestAutoEndStreaming:
    @patch("chat.engine.chat_stream")
    def test_auto_end_skips_streaming_conversation(self, mock_stream, client, test_db):
        """Auto-end should not end a conversation that is currently streaming."""
        from api.chat_api import _streaming_conversations

        # Create a conversation with messages (eligible for auto-end)
        cid = test_db.create_conversation("Active Stream", "haiku")
        for i in range(5):
            test_db.save_message(cid, "user" if i % 2 == 0 else "assistant", f"Msg {i}")

        # Simulate it being in the streaming set
        _streaming_conversations.add(cid)
        try:
            mock_stream.return_value = _AsyncIterator([
                {"type": "sources", "sources": []},
                {"type": "done", "message": {"id": 1, "content": "New!"}},
            ])

            # Start a new conversation (conversation_id=None) — should skip auto-ending cid
            resp = client.post("/api/chat/chat", json={
                "message": "Fresh start",
            })
            assert resp.status_code == 200

            # cid should NOT have a summary (was not auto-ended)
            conv = test_db.get_conversation(cid)
            assert conv["summary"] is None
        finally:
            _streaming_conversations.discard(cid)


# ===========================================================================
# NEW: FTS5 Summary Searches Text Not JSON (Audit v2)
# ===========================================================================

class TestFTS5SummarySearch:
    def test_fts5_searches_summary_text_not_json_keys(self, test_db):
        """Search should match topic words from summary, not JSON structure."""
        cid = test_db.create_conversation("ML Discussion", "haiku")
        summary = {
            "topics_discussed": ["machine learning", "neural networks"],
            "key_outcomes": ["decided on transformer approach"],
            "follow_up_needed": [],
            "summary_text": "Explored machine learning approaches for trading signals.",
        }
        test_db.update_conversation(cid, summary=summary)

        # Should find by topic word
        results = test_db.search_conversation_summaries("machine learning")
        assert len(results) >= 1
        assert results[0]["id"] == cid

        # Should find by summary text
        results = test_db.search_conversation_summaries("trading signals")
        assert len(results) >= 1


# ===========================================================================
# NEW: FK Cascade on Agent Suggestions (Audit v2)
# ===========================================================================

class TestFKCascade:
    def test_delete_item_cascades_suggestions(self, test_db):
        """Deleting a digest item should cascade to agent_suggestions."""
        item_id = test_db.save_item({
            "url": "https://example.com/cascade-test",
            "title": "Cascade Test Article",
            "summary": "Testing FK cascade.",
            "tags": ["#test"],
            "takeaways": ["cascading works"],
            "relevance_score": 8,
        })
        test_db.save_suggestion({
            "digest_item_id": item_id,
            "suggestion_type": "reference_update",
            "domain": "engineering",
            "title": "Add to docs",
            "description": "Test description",
            "evidence": "High score",
        })

        # Verify suggestion exists
        suggestions = test_db.list_suggestions()
        assert len(suggestions) == 1

        # Delete the item — should cascade
        test_db.delete_item(item_id)

        # Suggestion should be gone
        suggestions = test_db.list_suggestions()
        assert len(suggestions) == 0
