"""Tests for novelty/novelty_scorer.py — novelty scoring and topic suggestions."""
import json
import math
import pytest
from unittest.mock import patch, MagicMock

from data.database import DigestDatabase
from novelty.novelty_scorer import (
    compute_tag_novelty,
    compute_semantic_novelty,
    compute_algorithmic_novelty,
    score_novelty,
    update_topic_suggestions,
    _parse_novelty,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def db(tmp_path):
    """DigestDatabase with a temp DB file."""
    db = DigestDatabase(tmp_path / "test.db")
    yield db
    db.close()


def _insert_sample(db: DigestDatabase, **overrides) -> int:
    """Insert a sample item and return its ID."""
    item = {
        "url": "https://example.com/article",
        "content_type": "link",
        "title": "AI Capex Spending Surge",
        "summary": "Big tech companies are increasing capital expenditure on AI infrastructure.",
        "takeaways": ["GPU demand rising"],
        "tags": ["#AI", "#Capex", "#Infrastructure"],
        "relevance_score": 9,
        "relevance_priority": "must-read",
    }
    item.update(overrides)
    return db.save_item(item)


def _feature_hash_embed(texts):
    """Deterministic test embedding: bag-of-words feature hashing."""
    from profile.vector_store import feature_hash_embed
    return feature_hash_embed(texts)


# ===========================================================================
# TestComputeTagNovelty
# ===========================================================================

class TestComputeTagNovelty:

    def test_all_tags_new(self, db):
        """All tags never seen in DB → score near 1.0."""
        score = compute_tag_novelty(["#quantum", "#biology", "#nanotech"], db)
        assert score == pytest.approx(1.0)

    def test_all_tags_seen_many_times(self, db):
        """All tags seen many times → score near 0.0."""
        for i in range(20):
            _insert_sample(db, url=f"https://example.com/{i}")
        score = compute_tag_novelty(["#AI", "#Capex", "#Infrastructure"], db)
        assert score < 0.4

    def test_mixed_new_old_tags(self, db):
        """Mix of new and old tags → proportional score."""
        # Insert several items with #AI so it's clearly "seen"
        for i in range(10):
            _insert_sample(db, url=f"https://example.com/{i}")
        score = compute_tag_novelty(["#AI", "#quantum", "#biology"], db)
        # #AI seen 10x → 1/(1+log(10)) ≈ 0.30, #quantum and #biology → 1.0 each
        # Average ≈ 0.77
        assert 0.5 < score < 1.0

    def test_empty_tags(self, db):
        """Empty tags list → 0.0."""
        assert compute_tag_novelty([], db) == 0.0

    def test_empty_db(self, db):
        """Empty DB → all tags score 1.0."""
        score = compute_tag_novelty(["#AI", "#Trading"], db)
        assert score == pytest.approx(1.0)

    def test_single_tag(self, db):
        """Single new tag → 1.0."""
        score = compute_tag_novelty(["#quantum"], db)
        assert score == pytest.approx(1.0)

    def test_tags_with_special_characters(self, db):
        """Tags with special characters → no crash."""
        _insert_sample(db, tags=["#AI/ML", "#C++"])
        score = compute_tag_novelty(["#AI/ML", "#Rust"], db)
        assert 0.0 <= score <= 1.0

    def test_case_insensitivity(self, db):
        """#AI and #ai treated as same tag."""
        _insert_sample(db, tags=["#AI"])
        score1 = compute_tag_novelty(["#AI"], db)
        score2 = compute_tag_novelty(["#ai"], db)
        assert score1 == pytest.approx(score2)


# ===========================================================================
# TestComputeSemanticNovelty
# ===========================================================================

class TestComputeSemanticNovelty:

    def test_far_from_db(self, db):
        """Summary far from any DB item → high distance."""
        _insert_sample(db, summary="AI infrastructure capital expenditure trends")
        score = compute_semantic_novelty(
            "Underwater basket weaving techniques from the Renaissance",
            db, embed_fn=_feature_hash_embed,
        )
        assert score > 0.5

    def test_nearly_identical(self, db):
        """Summary nearly identical to existing → low distance."""
        _insert_sample(db, summary="AI infrastructure capital expenditure trends")
        score = compute_semantic_novelty(
            "AI infrastructure capital expenditure trends in 2026",
            db, embed_fn=_feature_hash_embed,
        )
        assert score < 0.5

    def test_empty_db(self, db):
        """Empty DB → 1.0 (maximally novel)."""
        score = compute_semantic_novelty(
            "Anything at all", db, embed_fn=_feature_hash_embed,
        )
        assert score == pytest.approx(1.0)

    def test_very_short_summary(self, db):
        """Very short summary → still computes without error."""
        _insert_sample(db)
        score = compute_semantic_novelty("AI", db, embed_fn=_feature_hash_embed)
        assert 0.0 <= score <= 1.0

    def test_empty_summary(self, db):
        """Empty summary → 0.0."""
        assert compute_semantic_novelty("", db, embed_fn=_feature_hash_embed) == 0.0


# ===========================================================================
# TestComputeAlgorithmicNovelty
# ===========================================================================

class TestComputeAlgorithmicNovelty:

    def test_combined_weighting(self, db):
        """Combined 60/40 weighting is correct."""
        # Empty DB → both components are 1.0 → combined = 1.0
        score = compute_algorithmic_novelty(
            ["#new_tag"], "totally new content", db,
            embed_fn=_feature_hash_embed,
        )
        assert score == pytest.approx(0.6 * 1.0 + 0.4 * 1.0)

    def test_zero_when_no_input(self, db):
        """No tags and no summary → close to zero."""
        _insert_sample(db)
        score = compute_algorithmic_novelty([], "", db, embed_fn=_feature_hash_embed)
        assert score == pytest.approx(0.0)

    def test_between_zero_and_one(self, db):
        """Result always between 0 and 1."""
        _insert_sample(db)
        score = compute_algorithmic_novelty(
            ["#AI", "#quantum"], "quantum computing meets AI",
            db, embed_fn=_feature_hash_embed,
        )
        assert 0.0 <= score <= 1.0


# ===========================================================================
# TestScoreNovelty
# ===========================================================================

class TestScoreNovelty:

    def _mock_haiku_response(self, text="Novelty: 8\nNew Topics: quantum computing, post-quantum crypto\nWhy It Matters: Entirely new domain for user's interests."):
        """Create a mock Anthropic response."""
        mock_response = MagicMock()
        mock_response.content = [MagicMock(text=text)]
        mock_response.usage.input_tokens = 500
        mock_response.usage.output_tokens = 50
        return mock_response

    @patch("novelty.novelty_scorer.anthropic.Anthropic")
    def test_high_novelty_fires_haiku(self, mock_anthropic_cls, db):
        """High algorithmic novelty (>= 0.3) → Haiku call fires."""
        mock_client = MagicMock()
        mock_client.messages.create.return_value = self._mock_haiku_response()
        mock_anthropic_cls.return_value = mock_client

        summary = {"title": "Quantum AI", "summary": "Quantum computing for AI", "tags": ["#quantum"]}
        result = score_novelty(summary, alg_novelty=0.7, db=db)

        mock_client.messages.create.assert_called_once()
        assert result["score"] == 8
        assert "quantum computing" in result["new_topics"]

    def test_low_novelty_skips_haiku(self, db):
        """Low algorithmic novelty (< 0.3) → Haiku skipped."""
        summary = {"title": "AI News", "summary": "Regular AI news", "tags": ["#AI"]}
        result = score_novelty(summary, alg_novelty=0.2, db=db)
        assert result["score"] == 2  # round(0.2 * 10)
        assert result["new_topics"] == []

    @patch("novelty.novelty_scorer.anthropic.Anthropic")
    def test_haiku_complete_response(self, mock_anthropic_cls, db):
        """Haiku returns complete response → all fields parsed correctly."""
        mock_client = MagicMock()
        mock_client.messages.create.return_value = self._mock_haiku_response()
        mock_anthropic_cls.return_value = mock_client

        summary = {"title": "Test", "summary": "Test content", "tags": []}
        result = score_novelty(summary, alg_novelty=0.5, db=db)

        assert result["score"] == 8
        assert result["new_topics"] == ["quantum computing", "post-quantum crypto"]
        assert "Entirely new domain" in result["reason"]

    @patch("novelty.novelty_scorer.anthropic.Anthropic")
    def test_haiku_malformed_response(self, mock_anthropic_cls, db):
        """Haiku returns malformed response → safe defaults."""
        mock_client = MagicMock()
        mock_client.messages.create.return_value = self._mock_haiku_response(
            text="This is not the expected format at all"
        )
        mock_anthropic_cls.return_value = mock_client

        summary = {"title": "Test", "summary": "Test content", "tags": []}
        result = score_novelty(summary, alg_novelty=0.5, db=db)

        assert result["score"] == 0
        assert result["new_topics"] == []

    @patch("novelty.novelty_scorer.anthropic.Anthropic")
    def test_haiku_api_error_fallback(self, mock_anthropic_cls, db):
        """Haiku API error → falls back to algorithmic score."""
        mock_client = MagicMock()
        mock_client.messages.create.side_effect = RuntimeError("API down")
        mock_anthropic_cls.return_value = mock_client

        summary = {"title": "Test", "summary": "Test content", "tags": []}
        result = score_novelty(summary, alg_novelty=0.6, db=db)

        assert result["score"] == 6  # round(0.6 * 10)
        assert result["new_topics"] == []

    @patch("novelty.novelty_scorer.anthropic.Anthropic")
    def test_cost_tracked(self, mock_anthropic_cls, db):
        """Cost is tracked with Haiku pricing."""
        mock_client = MagicMock()
        mock_client.messages.create.return_value = self._mock_haiku_response()
        mock_anthropic_cls.return_value = mock_client

        from summarize.cost_tracker import CostTracker
        tracker = CostTracker(budget=1.0)

        summary = {"title": "Test", "summary": "Test content", "tags": []}
        score_novelty(summary, alg_novelty=0.5, db=db, cost_tracker=tracker)

        assert len(tracker.items) == 1
        assert tracker.items[0]["input_tokens"] == 500
        assert "novelty:" in tracker.items[0]["label"]

    def test_budget_exceeded_skips_haiku(self, db):
        """Budget exceeded → skips Haiku, uses algorithmic."""
        from summarize.cost_tracker import CostTracker
        tracker = CostTracker(budget=0.0001)
        # Spend the budget
        tracker.record(10000, 5000, "test")

        summary = {"title": "Test", "summary": "Test content", "tags": []}
        result = score_novelty(summary, alg_novelty=0.7, db=db, cost_tracker=tracker)

        assert result["score"] == 7  # round(0.7 * 10)
        assert result["new_topics"] == []

    @patch("novelty.novelty_scorer.anthropic.Anthropic")
    def test_profile_manager_none(self, mock_anthropic_cls, db):
        """Profile manager is None → still works (empty interests)."""
        mock_client = MagicMock()
        mock_client.messages.create.return_value = self._mock_haiku_response()
        mock_anthropic_cls.return_value = mock_client

        summary = {"title": "Test", "summary": "Test content", "tags": []}
        result = score_novelty(summary, alg_novelty=0.5, profile_manager=None, db=db)

        assert result["score"] == 8  # From mock response

    @patch("novelty.novelty_scorer.anthropic.Anthropic")
    def test_new_topics_none(self, mock_anthropic_cls, db):
        """'none' in new topics → empty list."""
        mock_client = MagicMock()
        mock_client.messages.create.return_value = self._mock_haiku_response(
            text="Novelty: 3\nNew Topics: none\nWhy It Matters: Familiar territory."
        )
        mock_anthropic_cls.return_value = mock_client

        summary = {"title": "Test", "summary": "Test content", "tags": []}
        result = score_novelty(summary, alg_novelty=0.5, db=db)

        assert result["score"] == 3
        assert result["new_topics"] == []

    def test_empty_summary(self, db):
        """Empty summary → empty result."""
        result = score_novelty({"summary": ""}, alg_novelty=0.8, db=db)
        assert result["score"] == 0


# ===========================================================================
# TestParseNovelty
# ===========================================================================

class TestParseNovelty:

    def test_full_response(self):
        raw = "Novelty: 8\nNew Topics: quantum computing, AI safety\nWhy It Matters: New strategic domain."
        result = _parse_novelty(raw)
        assert result["score"] == 8
        assert result["new_topics"] == ["quantum computing", "AI safety"]
        assert "New strategic domain" in result["reason"]

    def test_missing_new_topics(self):
        raw = "Novelty: 5\nWhy It Matters: Somewhat new."
        result = _parse_novelty(raw)
        assert result["score"] == 5
        assert result["new_topics"] == []

    def test_missing_reason(self):
        raw = "Novelty: 7\nNew Topics: blockchain"
        result = _parse_novelty(raw)
        assert result["score"] == 7
        assert result["new_topics"] == ["blockchain"]
        assert result["reason"] == ""

    def test_score_out_of_range(self):
        """Score is clamped to 1-10."""
        raw = "Novelty: 15\nNew Topics: none\nWhy It Matters: test"
        result = _parse_novelty(raw)
        assert result["score"] == 10

        raw2 = "Novelty: 0\nNew Topics: none\nWhy It Matters: test"
        result2 = _parse_novelty(raw2)
        assert result2["score"] == 1


# ===========================================================================
# TestUpdateTopicSuggestions
# ===========================================================================

class TestUpdateTopicSuggestions:

    def test_new_topics_created(self, db):
        """New topics create rows in topic_suggestions."""
        update_topic_suggestions(["quantum computing", "AI safety"], item_id=1, db=db)
        suggestions = db.list_topic_suggestions()
        assert len(suggestions) == 2
        topics = {s["topic"] for s in suggestions}
        assert "quantum computing" in topics
        assert "AI safety" in topics

    def test_existing_topic_incremented(self, db):
        """Existing topic from different item increments count."""
        update_topic_suggestions(["quantum computing"], item_id=1, db=db)
        update_topic_suggestions(["quantum computing"], item_id=2, db=db)
        s = db.get_topic_suggestion("quantum computing")
        assert s["item_count"] == 2

    def test_same_item_not_double_counted(self, db):
        """Same item_id not double-counted."""
        update_topic_suggestions(["topic X"], item_id=1, db=db)
        update_topic_suggestions(["topic X"], item_id=1, db=db)
        s = db.get_topic_suggestion("topic X")
        assert s["item_count"] == 1

    def test_empty_topics_ignored(self, db):
        """Empty strings and whitespace-only topics are ignored."""
        update_topic_suggestions(["", "  ", "valid topic"], item_id=1, db=db)
        suggestions = db.list_topic_suggestions()
        assert len(suggestions) == 1
        assert suggestions[0]["topic"] == "valid topic"

    def test_multiple_topics_from_one_item(self, db):
        """Multiple topics from one item all get upserted."""
        update_topic_suggestions(["topic A", "topic B", "topic C"], item_id=1, db=db)
        suggestions = db.list_topic_suggestions()
        assert len(suggestions) == 3

    def test_auto_promotes_at_two(self, db):
        """Topic auto-promotes to 'suggested' at 2 items."""
        update_topic_suggestions(["quantum"], item_id=1, db=db)
        s = db.get_topic_suggestion("quantum")
        assert s["status"] == "emerging"

        update_topic_suggestions(["quantum"], item_id=2, db=db)
        s = db.get_topic_suggestion("quantum")
        assert s["status"] == "suggested"
