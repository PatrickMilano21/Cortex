"""Tests for chat system — schemas, DB tables, retriever, engine, memory."""

import json
import pytest
from unittest.mock import patch, MagicMock

from data.database import DigestDatabase
from chat.schemas import (
    ConversationSummary,
    EpisodicEvent,
    ChatSource,
    ProceduralConfig,
    ChatMessage,
    Conversation,
)
from chat.retriever import retrieve_sources, format_sources_for_prompt
from chat.engine import _build_system_prompt, _build_messages, _load_procedural_config, chat_stream, chat_sync
from chat.memory import end_conversation
from chat.eval import evaluate_response
from summarize.cost_tracker import CostTracker


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def db(tmp_path):
    """Create a temporary DigestDatabase with chat tables."""
    d = DigestDatabase(tmp_path / "test_chat.db")
    yield d
    d.close()


# ===========================================================================
# Layer 4: Procedural Config (schemas)
# ===========================================================================

class TestProceduralConfig:
    def test_default_config_validates(self):
        config = ProceduralConfig()
        assert config.schema_version == 1
        assert config.answer_policies.detail_level == "technical"
        assert config.retrieval_config.n_digest == 5
        assert config.safety_constraints.no_fabrication != ""
        assert config.exploration_policy.stale_event_decay_days == 60

    def test_load_from_json(self):
        from config import CHAT_PROCEDURAL_PATH
        raw = json.loads(CHAT_PROCEDURAL_PATH.read_text(encoding="utf-8"))
        config = ProceduralConfig(**raw)
        assert config.schema_version == 1
        assert config.answer_policies.citation_style == "numbered_inline"
        assert config.domain_rules.trading.startswith("No trade")

    def test_invalid_schema_version(self):
        config = ProceduralConfig(schema_version=2)
        assert config.schema_version == 2  # valid, just different version


class TestSchemas:
    def test_conversation_summary(self):
        s = ConversationSummary(
            topics_discussed=["AI agents", "RAG patterns"],
            key_outcomes=["Decided on streaming approach"],
            follow_up_needed=["Test SSE endpoint"],
            summary_text="Discussed RAG patterns for the chat feature.",
        )
        assert len(s.topics_discussed) == 2
        assert s.summary_text.startswith("Discussed")

    def test_episodic_event(self):
        e = EpisodicEvent(
            type="preference",
            topic="dark mode",
            domain="engineering",
            outcome="user prefers dark backgrounds",
            confidence=0.9,
        )
        assert e.type == "preference"
        assert e.confidence == 0.9

    def test_chat_source(self):
        s = ChatSource(
            index=1,
            type="digest",
            id=42,
            title="AI Capex Surge",
            snippet="Big tech increasing spend...",
            score=9,
        )
        assert s.index == 1
        assert s.type == "digest"

    def test_chat_message(self):
        m = ChatMessage(role="user", content="Hello")
        assert m.role == "user"
        assert m.sources_used == []

    def test_conversation(self):
        c = Conversation(title="Test Chat", model="sonnet")
        assert c.model == "sonnet"
        assert c.message_count == 0


# ===========================================================================
# Layer 1: Conversation DB Methods
# ===========================================================================

class TestConversationDB:
    def test_create_and_get(self, db):
        cid = db.create_conversation("Test Chat", "haiku")
        assert cid > 0
        conv = db.get_conversation(cid)
        assert conv is not None
        assert conv["title"] == "Test Chat"
        assert conv["model"] == "haiku"
        assert conv["message_count"] == 0

    def test_list_conversations(self, db):
        db.create_conversation("First", "haiku")
        db.create_conversation("Second", "sonnet")
        convs = db.list_conversations()
        assert len(convs) == 2
        # Newest first
        assert convs[0]["title"] == "Second"

    def test_update_conversation(self, db):
        cid = db.create_conversation("Original", "haiku")
        db.update_conversation(cid, title="Updated Title")
        conv = db.get_conversation(cid)
        assert conv["title"] == "Updated Title"

    def test_update_conversation_summary(self, db):
        cid = db.create_conversation("Chat", "haiku")
        summary = {
            "topics_discussed": ["RAG"],
            "key_outcomes": ["Built retriever"],
            "follow_up_needed": [],
            "summary_text": "Discussed RAG implementation.",
        }
        db.update_conversation(cid, summary=summary)
        conv = db.get_conversation(cid)
        assert isinstance(conv["summary"], dict)
        assert conv["summary"]["topics_discussed"] == ["RAG"]

    def test_delete_conversation(self, db):
        cid = db.create_conversation("To Delete", "haiku")
        db.save_message(cid, "user", "Hello")
        assert db.delete_conversation(cid) is True
        assert db.get_conversation(cid) is None
        # Messages should be gone too
        assert db.get_conversation_messages(cid) == []

    def test_delete_nonexistent(self, db):
        assert db.delete_conversation(9999) is False

    def test_get_nonexistent(self, db):
        assert db.get_conversation(9999) is None

    def test_title_truncated(self, db):
        long_title = "A" * 200
        cid = db.create_conversation(long_title, "haiku")
        conv = db.get_conversation(cid)
        assert len(conv["title"]) == 80


class TestMessageDB:
    def test_save_and_get_messages(self, db):
        cid = db.create_conversation("Chat", "haiku")
        db.save_message(cid, "user", "Hello")
        db.save_message(cid, "assistant", "Hi there!")
        msgs = db.get_conversation_messages(cid)
        assert len(msgs) == 2
        assert msgs[0]["role"] == "user"
        assert msgs[1]["role"] == "assistant"
        assert msgs[1]["content"] == "Hi there!"

    def test_message_increments_count(self, db):
        cid = db.create_conversation("Chat", "haiku")
        db.save_message(cid, "user", "First")
        db.save_message(cid, "user", "Second")
        conv = db.get_conversation(cid)
        assert conv["message_count"] == 2

    def test_message_window_limit(self, db):
        cid = db.create_conversation("Chat", "haiku")
        for i in range(25):
            db.save_message(cid, "user", f"Message {i}")
        msgs = db.get_conversation_messages(cid, limit=20)
        assert len(msgs) == 20
        # Should be the last 20 messages in chronological order
        assert msgs[0]["content"] == "Message 5"
        assert msgs[-1]["content"] == "Message 24"

    def test_message_with_sources(self, db):
        cid = db.create_conversation("Chat", "haiku")
        sources = [{"type": "digest", "id": 1, "title": "Test"}]
        mid = db.save_message(
            cid, "assistant", "Response with sources",
            sources_used=sources, model_used="haiku",
            cost_usd=0.001, input_tokens=100, output_tokens=50,
        )
        msgs = db.get_conversation_messages(cid)
        assert len(msgs) == 1
        assert msgs[0]["sources_used"] == sources
        assert msgs[0]["model_used"] == "haiku"
        assert msgs[0]["cost_usd"] == 0.001

    def test_message_returns_id(self, db):
        cid = db.create_conversation("Chat", "haiku")
        mid = db.save_message(cid, "user", "Hello")
        assert mid > 0


# ===========================================================================
# Layer 2: Episodic Events DB Methods
# ===========================================================================

class TestEpisodicEventsDB:
    def test_save_and_list(self, db):
        eid = db.save_episodic_event({
            "type": "preference",
            "topic": "dark mode UI",
            "domain": "engineering",
            "outcome": "prefers dark backgrounds",
            "context": "discussed in chat",
            "confidence": 0.9,
        })
        assert eid > 0
        events = db.list_episodic_events()
        assert len(events) == 1
        assert events[0]["topic"] == "dark mode UI"

    def test_list_filter_by_type(self, db):
        db.save_episodic_event({"type": "preference", "topic": "A"})
        db.save_episodic_event({"type": "insight", "topic": "B"})
        events = db.list_episodic_events(event_type="preference")
        assert len(events) == 1
        assert events[0]["topic"] == "A"

    def test_list_filter_by_domain(self, db):
        db.save_episodic_event({"type": "preference", "topic": "A", "domain": "trading"})
        db.save_episodic_event({"type": "preference", "topic": "B", "domain": "engineering"})
        events = db.list_episodic_events(domain="trading")
        assert len(events) == 1
        assert events[0]["topic"] == "A"

    def test_delete_event(self, db):
        eid = db.save_episodic_event({"type": "insight", "topic": "test"})
        assert db.delete_episodic_event(eid) is True
        assert db.list_episodic_events() == []

    def test_supersede_event(self, db):
        old_id = db.save_episodic_event({"type": "preference", "topic": "v1"})
        new_id = db.save_episodic_event({"type": "preference", "topic": "v2"})
        db.supersede_episodic_event(old_id, new_id)
        # List should only return non-superseded
        events = db.list_episodic_events()
        assert len(events) == 1
        assert events[0]["topic"] == "v2"

    def test_search_events(self, db):
        db.save_episodic_event({
            "type": "insight", "topic": "vector embeddings",
            "outcome": "cosine similarity works best",
        })
        db.save_episodic_event({
            "type": "insight", "topic": "database design",
            "outcome": "FTS5 is fast enough",
        })
        results = db.search_episodic_events("vector embeddings")
        assert len(results) >= 1
        assert results[0]["topic"] == "vector embeddings"


# ===========================================================================
# Chat: Conversation Summary FTS
# ===========================================================================

class TestConversationSummaryFTS:
    def test_search_summaries(self, db):
        cid = db.create_conversation("RAG Architecture", "haiku")
        summary = json.dumps({
            "topics_discussed": ["retrieval augmented generation"],
            "key_outcomes": ["decided on hybrid search"],
            "follow_up_needed": [],
            "summary_text": "Explored RAG architecture with vector store and FTS5.",
        })
        db.update_conversation(cid, summary=summary)
        results = db.search_conversation_summaries("RAG architecture")
        assert len(results) >= 1
        assert results[0]["title"] == "RAG Architecture"

    def test_search_summaries_no_results(self, db):
        results = db.search_conversation_summaries("nonexistent topic")
        assert results == []

    def test_search_summaries_empty_query(self, db):
        assert db.search_conversation_summaries("") == []
        assert db.search_conversation_summaries("   ") == []


# ===========================================================================
# Chat: Stats
# ===========================================================================

class TestChatStats:
    def test_stats_empty(self, db):
        stats = db.get_chat_stats()
        assert stats["conversations"] == 0
        assert stats["messages"] == 0
        assert stats["total_cost"] == 0.0
        assert stats["active_events"] == 0

    def test_stats_with_data(self, db):
        cid = db.create_conversation("Test", "haiku")
        db.save_message(cid, "user", "Hello")
        db.save_message(cid, "assistant", "Hi!", cost_usd=0.001,
                        input_tokens=50, output_tokens=20)
        db.save_episodic_event({"type": "insight", "topic": "test"})
        stats = db.get_chat_stats()
        assert stats["conversations"] == 1
        assert stats["messages"] == 2
        assert stats["total_cost"] == 0.001
        assert stats["total_input_tokens"] == 50
        assert stats["total_output_tokens"] == 20
        assert stats["active_events"] == 1


# ===========================================================================
# Phase B: Retriever
# ===========================================================================

class TestRetriever:
    def test_retrieve_digest_sources(self, db):
        db.save_item({
            "url": "https://example.com/ai",
            "title": "AI Infrastructure Trends",
            "summary": "Major cloud providers increasing GPU allocation.",
            "tags": ["#AI", "#Infrastructure"],
            "takeaways": ["GPU demand rising"],
            "relevance_score": 8,
        })
        sources = retrieve_sources("AI infrastructure", db)
        assert len(sources) >= 1
        assert sources[0].type == "digest"
        assert sources[0].index == 1
        assert "AI Infrastructure" in sources[0].title

    def test_retrieve_with_profile(self, db):
        mock_pm = MagicMock()
        mock_pm.search.return_value = [
            {"text": "Python ML engineer experience", "metadata": {"source": "career/resume.txt"}, "distance": 0.2},
        ]
        sources = retrieve_sources("Python experience", db, profile_manager=mock_pm)
        profile_sources = [s for s in sources if s.type == "profile"]
        assert len(profile_sources) == 1
        assert profile_sources[0].title == "career/resume.txt"

    def test_retrieve_conversation_summaries(self, db):
        cid = db.create_conversation("Trading Strategies", "haiku")
        summary = json.dumps({
            "topics_discussed": ["momentum strategies"],
            "key_outcomes": ["backtesting plan"],
            "follow_up_needed": [],
            "summary_text": "Discussed momentum trading strategies and backtesting.",
        })
        db.update_conversation(cid, summary=summary)
        sources = retrieve_sources("momentum trading", db)
        conv_sources = [s for s in sources if s.type == "conversation"]
        assert len(conv_sources) >= 1
        assert conv_sources[0].title == "Trading Strategies"

    def test_retrieve_empty_query(self, db):
        sources = retrieve_sources("", db)
        assert sources == []

    def test_retrieve_no_results(self, db):
        sources = retrieve_sources("quantum blockchain metaverse", db)
        assert sources == []

    def test_format_sources(self, db):
        sources = [
            ChatSource(index=1, type="digest", id=42, title="Test Article",
                       snippet="Some content", score=8),
            ChatSource(index=2, type="profile", id="career/resume.txt",
                       title="career/resume.txt", snippet="Experience"),
        ]
        text = format_sources_for_prompt(sources)
        assert '[1] (Digest #42) "Test Article"' in text
        assert "[2] (Profile: career/resume.txt)" in text
        assert "Some content" in text

    def test_format_no_sources(self):
        text = format_sources_for_prompt([])
        assert text == "(No sources retrieved)"


# ===========================================================================
# Phase B: Engine (prompt building, no API calls)
# ===========================================================================

class TestEngine:
    def test_load_procedural_config(self):
        config = _load_procedural_config()
        assert config.schema_version == 1
        assert config.answer_policies.detail_level == "technical"

    def test_build_system_prompt(self):
        config = ProceduralConfig()
        prompt = _build_system_prompt(config, "Name: Test User\nSkills: Python")
        assert "thinking partner" in prompt.lower()
        assert "Test User" in prompt
        assert "SAFETY CONSTRAINTS" in prompt
        assert "DOMAIN RULES" in prompt

    def test_build_messages_with_sources(self):
        history = [
            {"role": "user", "content": "Hello"},
            {"role": "assistant", "content": "Hi!"},
        ]
        sources_text = '[1] (Digest #42) "Test Article"\n    Some content'
        messages = _build_messages(history, "What about AI?", sources_text)
        assert len(messages) == 3
        assert messages[0]["role"] == "user"
        assert messages[1]["role"] == "assistant"
        assert messages[2]["role"] == "user"
        assert "<retrieved_sources>" in messages[2]["content"]
        assert "What about AI?" in messages[2]["content"]

    def test_build_messages_no_sources(self):
        messages = _build_messages([], "Hello", "(No sources retrieved)")
        assert len(messages) == 1
        assert messages[0]["content"] == "Hello"
        assert "<retrieved_sources>" not in messages[0]["content"]


# ===========================================================================
# Phase B: Memory (conversation summaries, mocked)
# ===========================================================================

class TestMemory:
    @patch("chat.memory._get_client")
    def test_end_conversation_generates_summary(self, mock_get_client, db):
        # Build a conversation with 5 messages
        cid = db.create_conversation("Test Chat", "haiku")
        db.save_message(cid, "user", "What is RAG?")
        db.save_message(cid, "assistant", "RAG is retrieval augmented generation.")
        db.save_message(cid, "user", "How does it work?")
        db.save_message(cid, "assistant", "It combines search with generation.")
        db.save_message(cid, "user", "Thanks!")

        # Mock Haiku response
        mock_response = MagicMock()
        mock_response.content = [MagicMock(text=json.dumps({
            "topics_discussed": ["RAG", "retrieval augmented generation"],
            "key_outcomes": ["Explained RAG architecture"],
            "follow_up_needed": [],
            "summary_text": "Discussed RAG concepts and architecture.",
        }))]
        mock_response.usage.input_tokens = 300
        mock_response.usage.output_tokens = 80
        mock_get_client.return_value.messages.create.return_value = mock_response

        result = end_conversation(cid, db)
        assert result is not None
        assert "RAG" in result["topics_discussed"]
        assert result["summary_text"].startswith("Discussed")

        # Verify saved to DB
        conv = db.get_conversation(cid)
        assert isinstance(conv["summary"], dict)
        assert "RAG" in conv["summary"]["topics_discussed"]

    def test_end_conversation_below_threshold(self, db):
        cid = db.create_conversation("Short Chat", "haiku")
        db.save_message(cid, "user", "Hello")
        db.save_message(cid, "assistant", "Hi!")
        result = end_conversation(cid, db)
        assert result is None

    def test_end_conversation_nonexistent(self, db):
        result = end_conversation(9999, db)
        assert result is None

    @patch("chat.memory._get_client")
    def test_end_conversation_already_summarized(self, mock_get_client, db):
        cid = db.create_conversation("Chat", "haiku")
        for i in range(5):
            db.save_message(cid, "user" if i % 2 == 0 else "assistant", f"Msg {i}")
        summary = {"topics_discussed": ["test"], "key_outcomes": [],
                    "follow_up_needed": [], "summary_text": "Existing summary."}
        db.update_conversation(cid, summary=summary)

        result = end_conversation(cid, db)
        # Should return existing summary, not call API
        assert result == summary
        mock_get_client.assert_not_called()


# ===========================================================================
# Phase E: Eval (db parameter removed)
# ===========================================================================

class TestEval:
    def test_evaluate_with_citations(self):
        response = """Based on [1], the AI infrastructure buildout is accelerating.
The article [2] suggests this connects to your trading thesis.
From my analysis, this trend will likely continue through Q2."""
        sources = [
            {"index": 1, "type": "digest", "id": 1},
            {"index": 2, "type": "digest", "id": 2},
            {"index": 3, "type": "profile", "id": "career.txt"},
        ]
        result = evaluate_response(response, sources)
        assert result["citation_count"] == 2
        assert result["source_count"] == 3
        assert result["citation_rate"] > 0
        assert result["has_model_label"] is True

    def test_evaluate_no_citations(self):
        response = "This is a general answer without any citations or sources."
        result = evaluate_response(response, [{"index": 1}])
        assert result["citation_count"] == 0
        assert result["citation_rate"] == 0.0

    def test_evaluate_no_sources(self):
        response = "Just chatting, no sources needed."
        result = evaluate_response(response, [])
        assert result["citation_count"] == 0
        assert result["source_count"] == 0
        assert result["citation_rate"] == 0.0

    def test_evaluate_detects_uncited_claims(self):
        response = """The market shows strong momentum in Q1. GDP growth indicates a slowdown.
[1] confirms the trade deficit is widening."""
        sources = [{"index": 1}]
        result = evaluate_response(response, sources)
        assert result["uncited_claims"] >= 1  # at least one uncited factual claim

    def test_evaluate_model_label_variants(self):
        for label in ["From my analysis", "Based on my knowledge", "From my perspective"]:
            response = f"{label}, this is interesting."
            result = evaluate_response(response, [])
            assert result["has_model_label"] is True


# ===========================================================================
# NEW: Chat Stream Tests (C1, C3, C4)
# ===========================================================================

class TestChatStream:
    """Tests for chat_stream() with mocked Anthropic streaming SDK."""

    def _make_mock_stream(self, texts, input_tokens=100, output_tokens=50):
        """Create a mock Anthropic streaming context manager."""
        mock_stream = MagicMock()
        mock_stream.__enter__ = MagicMock(return_value=mock_stream)
        mock_stream.__exit__ = MagicMock(return_value=False)
        mock_stream.text_stream = iter(texts)
        final_msg = MagicMock()
        final_msg.usage.input_tokens = input_tokens
        final_msg.usage.output_tokens = output_tokens
        mock_stream.get_final_message.return_value = final_msg
        return mock_stream

    @patch("chat.engine._get_client")
    @patch("chat.engine._load_procedural_config")
    def test_stream_yields_sources_text_done(self, mock_config, mock_get_client, db):
        """Verify event sequence: sources → text chunks → done."""
        mock_config.return_value = ProceduralConfig()
        mock_stream = self._make_mock_stream(["Hello", " world!"])
        mock_get_client.return_value.messages.stream.return_value = mock_stream

        cid = db.create_conversation("Test", "haiku")
        cost_tracker = CostTracker(budget=1.0)

        events = list(chat_stream(cid, "Hi", db, cost_tracker=cost_tracker))

        types = [e["type"] for e in events]
        assert types[0] == "sources"
        assert "text" in types
        assert types[-1] == "done"

        # Verify done message has expected fields
        done = events[-1]
        assert done["message"]["role"] == "assistant"
        assert done["message"]["content"] == "Hello world!"
        assert done["message"]["input_tokens"] == 100
        assert done["message"]["output_tokens"] == 50
        assert done["message"]["cost_usd"] > 0

        # Verify message persisted to DB
        msgs = db.get_conversation_messages(cid)
        assert len(msgs) == 2  # user + assistant
        assert msgs[1]["role"] == "assistant"

        # Verify cost tracked
        assert len(cost_tracker.items) == 1

    @patch("chat.engine._get_client")
    @patch("chat.engine._load_procedural_config")
    def test_stream_error_yields_error_event(self, mock_config, mock_get_client, db):
        """Verify error event on API failure."""
        import anthropic as anthropic_mod
        mock_config.return_value = ProceduralConfig()
        mock_stream = MagicMock()
        mock_stream.__enter__ = MagicMock(return_value=mock_stream)
        mock_stream.__exit__ = MagicMock(return_value=False)
        mock_stream.text_stream = iter([])
        mock_stream.get_final_message.side_effect = anthropic_mod.APIConnectionError(request=MagicMock())
        mock_get_client.return_value.messages.stream.return_value = mock_stream

        cid = db.create_conversation("Test", "haiku")
        events = list(chat_stream(cid, "Hi", db))

        error_events = [e for e in events if e["type"] == "error"]
        assert len(error_events) == 1

    @patch("chat.engine._get_client")
    @patch("chat.engine._load_procedural_config")
    def test_stream_invalid_model(self, mock_config, mock_get_client, db):
        """Invalid model yields error event immediately."""
        cid = db.create_conversation("Test", "haiku")
        events = list(chat_stream(cid, "Hi", db, model="gpt-4"))

        assert len(events) == 1
        assert events[0]["type"] == "error"
        assert "Invalid model" in events[0]["error"]
        # Should not have called Anthropic at all
        mock_get_client.assert_not_called()

    @patch("chat.engine._get_client")
    @patch("chat.engine._load_procedural_config")
    def test_stream_sonnet_model(self, mock_config, mock_get_client, db):
        """Verify sonnet model path uses correct model_id."""
        mock_config.return_value = ProceduralConfig()
        mock_stream = self._make_mock_stream(["Response"])
        mock_get_client.return_value.messages.stream.return_value = mock_stream

        cid = db.create_conversation("Test", "sonnet")
        events = list(chat_stream(cid, "Hi", db, model="sonnet"))

        # Verify model_id passed to Anthropic
        call_kwargs = mock_get_client.return_value.messages.stream.call_args[1]
        from config import CLAUDE_MODEL
        assert call_kwargs["model"] == CLAUDE_MODEL

        done = [e for e in events if e["type"] == "done"]
        assert len(done) == 1
        assert done[0]["message"]["model_used"] == "sonnet"

    @patch("chat.engine._get_client")
    @patch("chat.engine._load_procedural_config")
    def test_stream_budget_exhausted(self, mock_config, mock_get_client, db):
        """Verify error event when budget is zero."""
        mock_config.return_value = ProceduralConfig()
        cid = db.create_conversation("Test", "haiku")

        # Create a cost tracker with zero budget remaining
        cost_tracker = CostTracker(budget=0.001)
        cost_tracker.record(1000000, 0, item_label="exhaust",
                            input_price=1.0, output_price=1.0)

        events = list(chat_stream(cid, "Hi", db, cost_tracker=cost_tracker))

        error_events = [e for e in events if e["type"] == "error"]
        assert any("budget" in e["error"].lower() for e in error_events)


# ===========================================================================
# NEW: Chat Sync (C2)
# ===========================================================================

class TestChatSync:
    @patch("chat.engine._get_client")
    @patch("chat.engine._load_procedural_config")
    def test_sync_collects_all_events(self, mock_config, mock_get_client, db):
        """Verify chat_sync aggregates sources + message correctly."""
        mock_config.return_value = ProceduralConfig()

        mock_stream = MagicMock()
        mock_stream.__enter__ = MagicMock(return_value=mock_stream)
        mock_stream.__exit__ = MagicMock(return_value=False)
        mock_stream.text_stream = iter(["Hello ", "sync!"])
        final_msg = MagicMock()
        final_msg.usage.input_tokens = 80
        final_msg.usage.output_tokens = 30
        mock_stream.get_final_message.return_value = final_msg
        mock_get_client.return_value.messages.stream.return_value = mock_stream

        cid = db.create_conversation("Sync Test", "haiku")
        result = chat_sync(cid, "Test message", db)

        assert result["error"] is None
        assert result["message"] is not None
        assert result["message"]["content"] == "Hello sync!"
        assert isinstance(result["sources"], list)


# ===========================================================================
# NEW: Memory Edge Cases (C6)
# ===========================================================================

class TestMemoryEdgeCases:
    @patch("chat.memory._get_client")
    def test_summary_markdown_fences(self, mock_get_client, db):
        """JSON wrapped in ```json ... ``` with trailing newline is parsed."""
        cid = db.create_conversation("Test", "haiku")
        for i in range(5):
            db.save_message(cid, "user" if i % 2 == 0 else "assistant", f"Msg {i}")

        json_body = json.dumps({
            "topics_discussed": ["fencing"],
            "key_outcomes": ["works"],
            "follow_up_needed": [],
            "summary_text": "Tested fence stripping.",
        })
        mock_response = MagicMock()
        mock_response.content = [MagicMock(text=f"```json\n{json_body}\n```\n")]
        mock_response.usage.input_tokens = 100
        mock_response.usage.output_tokens = 50
        mock_get_client.return_value.messages.create.return_value = mock_response

        result = end_conversation(cid, db)
        assert result is not None
        assert result["topics_discussed"] == ["fencing"]

    @patch("chat.memory._get_client")
    def test_summary_invalid_json(self, mock_get_client, db):
        """Garbage text returns None gracefully."""
        cid = db.create_conversation("Test", "haiku")
        for i in range(5):
            db.save_message(cid, "user" if i % 2 == 0 else "assistant", f"Msg {i}")

        mock_response = MagicMock()
        mock_response.content = [MagicMock(text="This is not valid JSON at all!!!")]
        mock_response.usage.input_tokens = 100
        mock_response.usage.output_tokens = 50
        mock_get_client.return_value.messages.create.return_value = mock_response

        result = end_conversation(cid, db)
        assert result is None

    @patch("chat.memory._get_client")
    def test_summary_excess_topics(self, mock_get_client, db):
        """8 topics accepted now that max_length is removed."""
        cid = db.create_conversation("Test", "haiku")
        for i in range(5):
            db.save_message(cid, "user" if i % 2 == 0 else "assistant", f"Msg {i}")

        topics = [f"topic_{i}" for i in range(8)]
        mock_response = MagicMock()
        mock_response.content = [MagicMock(text=json.dumps({
            "topics_discussed": topics,
            "key_outcomes": ["ok"],
            "follow_up_needed": [],
            "summary_text": "Many topics.",
        }))]
        mock_response.usage.input_tokens = 100
        mock_response.usage.output_tokens = 50
        mock_get_client.return_value.messages.create.return_value = mock_response

        result = end_conversation(cid, db)
        assert result is not None
        assert len(result["topics_discussed"]) == 8

    @patch("chat.memory._get_client")
    def test_summary_exactly_threshold(self, mock_get_client, db):
        """Exactly CHAT_SUMMARY_THRESHOLD (4) messages triggers summary."""
        from config import CHAT_SUMMARY_THRESHOLD
        cid = db.create_conversation("Test", "haiku")
        for i in range(CHAT_SUMMARY_THRESHOLD):
            db.save_message(cid, "user" if i % 2 == 0 else "assistant", f"Msg {i}")

        mock_response = MagicMock()
        mock_response.content = [MagicMock(text=json.dumps({
            "topics_discussed": ["threshold"],
            "key_outcomes": [],
            "follow_up_needed": [],
            "summary_text": "At threshold.",
        }))]
        mock_response.usage.input_tokens = 100
        mock_response.usage.output_tokens = 50
        mock_get_client.return_value.messages.create.return_value = mock_response

        result = end_conversation(cid, db)
        assert result is not None
        assert result["topics_discussed"] == ["threshold"]


# ===========================================================================
# NEW: Typed Exception Tests (Audit v2)
# ===========================================================================

class TestTypedExceptions:
    """Tests for typed Anthropic exception handling in chat_stream."""

    def _make_mock_stream(self, texts, input_tokens=100, output_tokens=50, stop_reason="end_turn"):
        mock_stream = MagicMock()
        mock_stream.__enter__ = MagicMock(return_value=mock_stream)
        mock_stream.__exit__ = MagicMock(return_value=False)
        mock_stream.text_stream = iter(texts)
        final_msg = MagicMock()
        final_msg.usage.input_tokens = input_tokens
        final_msg.usage.output_tokens = output_tokens
        final_msg.stop_reason = stop_reason
        mock_stream.get_final_message.return_value = final_msg
        return mock_stream

    @patch("chat.engine._get_client")
    @patch("chat.engine._load_procedural_config")
    def test_stream_typed_auth_error(self, mock_config, mock_get_client, db):
        """AuthenticationError yields specific error message."""
        import anthropic as anthropic_mod
        mock_config.return_value = ProceduralConfig()
        mock_get_client.return_value.messages.stream.side_effect = (
            anthropic_mod.AuthenticationError(
                message="Invalid API key",
                response=MagicMock(status_code=401),
                body={"error": {"message": "Invalid API key"}},
            )
        )
        cid = db.create_conversation("Test", "haiku")
        events = list(chat_stream(cid, "Hi", db))
        error_events = [e for e in events if e["type"] == "error"]
        assert len(error_events) == 1
        assert "Authentication failed" in error_events[0]["error"]

    @patch("chat.engine._get_client")
    @patch("chat.engine._load_procedural_config")
    def test_stream_typed_rate_limit(self, mock_config, mock_get_client, db):
        """RateLimitError yields specific error message."""
        import anthropic as anthropic_mod
        mock_config.return_value = ProceduralConfig()
        mock_get_client.return_value.messages.stream.side_effect = (
            anthropic_mod.RateLimitError(
                message="Rate limited",
                response=MagicMock(status_code=429),
                body={"error": {"message": "Rate limited"}},
            )
        )
        cid = db.create_conversation("Test", "haiku")
        events = list(chat_stream(cid, "Hi", db))
        error_events = [e for e in events if e["type"] == "error"]
        assert len(error_events) == 1
        assert "Rate limited" in error_events[0]["error"]

    @patch("chat.engine._get_client")
    @patch("chat.engine._load_procedural_config")
    def test_stream_typed_bad_request(self, mock_config, mock_get_client, db):
        """BadRequestError yields specific error message."""
        import anthropic as anthropic_mod
        mock_config.return_value = ProceduralConfig()
        mock_get_client.return_value.messages.stream.side_effect = (
            anthropic_mod.BadRequestError(
                message="Invalid model",
                response=MagicMock(status_code=400),
                body={"error": {"message": "Invalid model"}},
            )
        )
        cid = db.create_conversation("Test", "haiku")
        events = list(chat_stream(cid, "Hi", db))
        error_events = [e for e in events if e["type"] == "error"]
        assert len(error_events) == 1
        assert "Invalid request" in error_events[0]["error"]

    @patch("chat.engine._get_client")
    @patch("chat.engine._load_procedural_config")
    def test_stream_context_overflow(self, mock_config, mock_get_client, db):
        """Messages exceeding ~180K estimated tokens yield error event."""
        mock_config.return_value = ProceduralConfig()
        cid = db.create_conversation("Test", "haiku")
        # 180,000 tokens * 4 chars/token = 720,000 chars needed
        huge_message = "x" * 800_000
        events = list(chat_stream(cid, huge_message, db))
        error_events = [e for e in events if e["type"] == "error"]
        assert any("too large" in e["error"].lower() for e in error_events)
        # Should NOT have called the Anthropic API
        mock_get_client.return_value.messages.stream.assert_not_called()

    @patch("chat.engine._get_client")
    @patch("chat.engine._load_procedural_config")
    def test_stream_stop_reason_in_done(self, mock_config, mock_get_client, db):
        """Verify stop_reason appears in done event."""
        mock_config.return_value = ProceduralConfig()
        mock_stream = self._make_mock_stream(["Response"], stop_reason="max_tokens")
        mock_get_client.return_value.messages.stream.return_value = mock_stream

        cid = db.create_conversation("Test", "haiku")
        events = list(chat_stream(cid, "Hi", db))
        done_events = [e for e in events if e["type"] == "done"]
        assert len(done_events) == 1
        assert done_events[0]["message"]["stop_reason"] == "max_tokens"

    @patch("chat.engine._get_client")
    @patch("chat.engine._load_procedural_config")
    def test_stream_eval_metrics_in_done(self, mock_config, mock_get_client, db):
        """Verify done event includes eval metrics."""
        mock_config.return_value = ProceduralConfig()
        mock_stream = self._make_mock_stream(["Based on [1], this is good."])
        mock_get_client.return_value.messages.stream.return_value = mock_stream

        cid = db.create_conversation("Test", "haiku")
        events = list(chat_stream(cid, "Hi", db))
        done_events = [e for e in events if e["type"] == "done"]
        assert len(done_events) == 1
        assert "eval" in done_events[0]
        assert "citation_count" in done_events[0]["eval"]
        assert "citation_rate" in done_events[0]["eval"]


# ===========================================================================
# NEW: Retriever Relevance Threshold (Audit v2)
# ===========================================================================

class TestRetrieverThreshold:
    def test_retriever_filters_low_relevance(self, db):
        """Profile chunks with score <= 0.2 are filtered out."""
        mock_pm = MagicMock()
        mock_pm.search.return_value = [
            {"text": "Relevant content", "metadata": {"source": "career/resume.txt"}, "distance": 0.3},  # score 0.7 — keep
            {"text": "Irrelevant noise", "metadata": {"source": "junk.txt"}, "distance": 0.9},  # score 0.1 — filter
            {"text": "Borderline", "metadata": {"source": "edge.txt"}, "distance": 0.8},  # score 0.2 — filter (<=0.2)
        ]
        sources = retrieve_sources("Python experience", db, profile_manager=mock_pm)
        profile_sources = [s for s in sources if s.type == "profile"]
        assert len(profile_sources) == 1
        assert profile_sources[0].title == "career/resume.txt"


# ===========================================================================
# NEW: Memory Long Conversation Cap (Audit v2)
# ===========================================================================

class TestMemoryLongConversation:
    @patch("chat.memory._get_client")
    def test_long_conversation_capped(self, mock_get_client, db):
        """30+ messages get capped to first 10 + last 10."""
        cid = db.create_conversation("Long Chat", "haiku")
        for i in range(30):
            db.save_message(cid, "user" if i % 2 == 0 else "assistant", f"Message {i}")

        mock_response = MagicMock()
        mock_response.content = [MagicMock(text=json.dumps({
            "topics_discussed": ["long conversation"],
            "key_outcomes": ["capped messages"],
            "follow_up_needed": [],
            "summary_text": "Long conversation was summarized.",
        }))]
        mock_response.usage.input_tokens = 200
        mock_response.usage.output_tokens = 60
        mock_get_client.return_value.messages.create.return_value = mock_response

        result = end_conversation(cid, db)
        assert result is not None
        assert result["topics_discussed"] == ["long conversation"]

        # Verify the prompt sent to Haiku mentions truncation
        call_args = mock_get_client.return_value.messages.create.call_args
        prompt_text = call_args[1]["messages"][0]["content"]
        assert "first 10 and last 10" in prompt_text


# ===========================================================================
# NEW: Episodic Search Excludes Superseded (Audit v2)
# ===========================================================================

class TestEpisodicSearchSuperseded:
    def test_search_excludes_superseded(self, db):
        """FTS search should not return superseded events."""
        old_id = db.save_episodic_event({
            "type": "insight", "topic": "vector embeddings",
            "outcome": "old approach",
        })
        new_id = db.save_episodic_event({
            "type": "insight", "topic": "vector embeddings",
            "outcome": "new improved approach",
        })
        db.supersede_episodic_event(old_id, new_id)

        results = db.search_episodic_events("vector embeddings")
        result_ids = [r["id"] for r in results]
        assert old_id not in result_ids
        assert new_id in result_ids
