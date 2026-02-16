"""Tests for data/database.py — SQLite + FTS5 digest database."""
import json
import pytest
from pathlib import Path

from data.database import DigestDatabase
from ingest.url_utils import url_hash as _url_hash


@pytest.fixture
def db(tmp_path):
    """DigestDatabase with a temp DB file."""
    db = DigestDatabase(tmp_path / "test.db")
    yield db
    db.close()


@pytest.fixture
def sample_item():
    """A complete digest item dict."""
    return {
        "url": "https://example.com/article-1",
        "content_type": "link",
        "title": "AI Capex Spending Trends in 2026",
        "summary": "Major tech companies are increasing capital expenditure on AI infrastructure.",
        "takeaways": ["Cloud spending up 40%", "GPU demand exceeds supply"],
        "tags": ["#AI", "#Capex", "#Infrastructure"],
        "relevance_score": 8,
        "relevance_priority": "must-read",
        "relevance_reason": "Directly relevant to trading thesis on AI infrastructure.",
        "relevance_domains": ["Trading", "Engineering"],
        "source_file": "links.txt",
        "markdown_file": "2026-02-08_ai-capex-spending.md",
        "extracted_text": "The full extracted article text goes here...",
        "input_tokens": 5000,
        "output_tokens": 800,
        "cost": 0.027,
    }


@pytest.fixture
def sample_item_no_url():
    """A text-only item with no URL."""
    return {
        "content_type": "text",
        "title": "Quick Note on Market Structure",
        "summary": "Notes about market microstructure changes.",
        "takeaways": ["Tick sizes changing"],
        "tags": ["#Trading"],
    }


class TestSaveItem:

    def test_save_and_retrieve(self, db, sample_item):
        row_id = db.save_item(sample_item)
        assert row_id > 0

        item = db.get_by_id(row_id)
        assert item["title"] == "AI Capex Spending Trends in 2026"
        assert item["relevance_score"] == 8
        assert item["relevance_priority"] == "must-read"
        assert isinstance(item["takeaways"], list)
        assert len(item["takeaways"]) == 2
        assert isinstance(item["tags"], list)

    def test_save_no_url(self, db, sample_item_no_url):
        row_id = db.save_item(sample_item_no_url)
        assert row_id > 0
        item = db.get_by_id(row_id)
        assert item["title"] == "Quick Note on Market Structure"

    def test_upsert_on_same_url(self, db, sample_item):
        id1 = db.save_item(sample_item)

        updated = dict(sample_item)
        updated["title"] = "Updated Title"
        updated["relevance_score"] = 10
        db.save_item(updated)

        assert db.count() == 1
        item = db.get_by_id(id1)
        assert item["title"] == "Updated Title"
        assert item["relevance_score"] == 10

    def test_different_urls_are_separate(self, db, sample_item):
        db.save_item(sample_item)

        item2 = dict(sample_item)
        item2["url"] = "https://example.com/article-2"
        item2["title"] = "Second Article"
        db.save_item(item2)

        assert db.count() == 2

    def test_json_serialization_of_lists(self, db, sample_item):
        db.save_item(sample_item)
        item = db.get_by_id(1)
        assert item["takeaways"] == ["Cloud spending up 40%", "GPU demand exceeds supply"]
        assert item["tags"] == ["#AI", "#Capex", "#Infrastructure"]
        assert item["relevance_domains"] == ["Trading", "Engineering"]

    def test_upsert_returns_correct_id(self, db, sample_item):
        """CRITICAL-2 fix: save_item should return correct ID after upsert-update."""
        id1 = db.save_item(sample_item)
        assert id1 > 0

        updated = dict(sample_item)
        updated["title"] = "Updated Title"
        id2 = db.save_item(updated)
        assert id2 == id1, f"Expected {id1} but got {id2} — lastrowid bug"

    def test_no_url_items_dedup_on_content(self, db):
        """CRITICAL-1 fix: text-only items should dedup on title+summary hash."""
        item = {"title": "My Note", "summary": "Some content", "takeaways": [], "tags": []}
        db.save_item(item)
        db.save_item(item)  # same content again
        assert db.count() == 1, "Duplicate text-only item was not deduped"

    def test_no_url_different_content_not_deduped(self, db):
        """Different text-only items should create separate rows."""
        db.save_item({"title": "Note A", "summary": "Alpha", "takeaways": [], "tags": []})
        db.save_item({"title": "Note B", "summary": "Beta", "takeaways": [], "tags": []})
        assert db.count() == 2

    def test_context_manager(self, tmp_path):
        """MEDIUM-7 fix: context manager support."""
        with DigestDatabase(tmp_path / "cm.db") as db:
            db.save_item({"url": "https://example.com", "title": "Test",
                          "takeaways": [], "tags": []})
            assert db.count() == 1
        # Connection closed after with block — no exception means success


class TestIsProcessed:

    def test_processed_url(self, db, sample_item):
        db.save_item(sample_item)
        assert db.is_processed("https://example.com/article-1") is True

    def test_unprocessed_url(self, db):
        assert db.is_processed("https://example.com/new") is False

    def test_empty_url(self, db):
        assert db.is_processed("") is False

    def test_none_url(self, db):
        assert db.is_processed(None) is False


class TestSearch:

    def test_search_by_title(self, db, sample_item):
        db.save_item(sample_item)
        results = db.search("AI Capex")
        assert len(results) == 1
        assert results[0]["title"] == "AI Capex Spending Trends in 2026"

    def test_search_by_summary(self, db, sample_item):
        db.save_item(sample_item)
        results = db.search("capital expenditure infrastructure")
        assert len(results) == 1

    def test_search_by_tag(self, db, sample_item):
        db.save_item(sample_item)
        results = db.search("Infrastructure")
        assert len(results) == 1

    def test_search_by_takeaway(self, db, sample_item):
        db.save_item(sample_item)
        results = db.search("GPU demand")
        assert len(results) == 1

    def test_search_no_results(self, db, sample_item):
        db.save_item(sample_item)
        results = db.search("quantum computing")
        assert len(results) == 0

    def test_search_empty_query(self, db, sample_item):
        db.save_item(sample_item)
        results = db.search("")
        assert results == []

    def test_search_limit(self, db):
        for i in range(5):
            db.save_item({
                "url": f"https://example.com/{i}",
                "title": f"AI Article {i}",
                "summary": "About artificial intelligence.",
                "takeaways": [],
                "tags": [],
            })
        results = db.search("AI", limit=3)
        assert len(results) == 3

    def test_search_sanitizes_fts_operators(self, db, sample_item):
        """FTS5 operators like AND, OR, NOT, *, ^ should not cause errors."""
        db.save_item(sample_item)
        # These should not raise
        db.search("AI AND capex")
        db.search("NOT something")
        db.search("test*")
        db.search('"quoted phrase"')

    def test_search_special_characters(self, db, sample_item):
        db.save_item(sample_item)
        results = db.search("AI capex $100B")
        # Should not raise, even with $ sign
        assert isinstance(results, list)


class TestListItems:

    def test_list_all(self, db, sample_item):
        db.save_item(sample_item)
        items = db.list_items()
        assert len(items) == 1

    def test_filter_min_score(self, db):
        db.save_item({"url": "https://a.com", "title": "Low", "relevance_score": 3,
                       "takeaways": [], "tags": []})
        db.save_item({"url": "https://b.com", "title": "High", "relevance_score": 9,
                       "takeaways": [], "tags": []})

        results = db.list_items(min_score=8)
        assert len(results) == 1
        assert results[0]["title"] == "High"

    def test_filter_priority(self, db):
        db.save_item({"url": "https://a.com", "title": "Skim", "relevance_priority": "skim",
                       "takeaways": [], "tags": []})
        db.save_item({"url": "https://b.com", "title": "Must", "relevance_priority": "must-read",
                       "takeaways": [], "tags": []})

        results = db.list_items(priority="must-read")
        assert len(results) == 1
        assert results[0]["title"] == "Must"

    def test_filter_domain(self, db):
        db.save_item({"url": "https://a.com", "title": "Trading",
                       "relevance_domains": ["Trading"], "takeaways": [], "tags": []})
        db.save_item({"url": "https://b.com", "title": "Engineering",
                       "relevance_domains": ["Engineering"], "takeaways": [], "tags": []})

        results = db.list_items(domain="Trading")
        assert len(results) == 1
        assert results[0]["title"] == "Trading"

    def test_filter_since(self, db):
        db.save_item({"url": "https://a.com", "title": "Old", "created_at": "2026-01-01",
                       "takeaways": [], "tags": []})
        db.save_item({"url": "https://b.com", "title": "New", "created_at": "2026-02-08",
                       "takeaways": [], "tags": []})

        results = db.list_items(since="2026-02-01")
        assert len(results) == 1
        assert results[0]["title"] == "New"

    def test_limit(self, db):
        for i in range(10):
            db.save_item({"url": f"https://x.com/{i}", "title": f"Item {i}",
                           "takeaways": [], "tags": []})
        results = db.list_items(limit=5)
        assert len(results) == 5


class TestDeleteItem:

    def test_delete_existing(self, db, sample_item):
        row_id = db.save_item(sample_item)
        assert db.delete_item(row_id) is True
        assert db.count() == 0

    def test_delete_nonexistent(self, db):
        assert db.delete_item(999) is False


class TestCount:

    def test_empty_db(self, db):
        assert db.count() == 0

    def test_after_inserts(self, db):
        for i in range(3):
            db.save_item({"url": f"https://x.com/{i}", "title": f"T{i}",
                           "takeaways": [], "tags": []})
        assert db.count() == 3


class TestUrlHash:

    def test_deterministic(self):
        h1 = _url_hash("https://example.com")
        h2 = _url_hash("https://example.com")
        assert h1 == h2

    def test_different_urls(self):
        h1 = _url_hash("https://example.com/a")
        h2 = _url_hash("https://example.com/b")
        assert h1 != h2

    def test_length(self):
        h = _url_hash("https://example.com")
        assert len(h) == 16


class TestParseMarkdownFile:

    def test_with_relevance(self, tmp_path):
        md = tmp_path / "test.md"
        md.write_text("""# Building Effective LLM Agents

**Source:** https://www.anthropic.com/research/building-effective-agents
**Type:** link
**Date Processed:** 2026-02-08
**Relevance:** 9/10 | **Priority:** must-read
**Why:** Directly addresses AI agents.
**Domains:** Engineering, Learning

## Summary

Anthropic shares insights from working with LLM agents.

## Key Takeaways

- Start simple with direct LLM API calls
- Workflows vs. Agents distinction
- Five core workflow patterns

## Tags

#AI #LLM #Agents
""", encoding="utf-8")

        item = DigestDatabase._parse_markdown_file(md)
        assert item["title"] == "Building Effective LLM Agents"
        assert item["url"] == "https://www.anthropic.com/research/building-effective-agents"
        assert item["content_type"] == "link"
        assert item["relevance_score"] == 9
        assert item["relevance_priority"] == "must-read"
        assert item["relevance_reason"] == "Directly addresses AI agents."
        assert "Engineering" in item["relevance_domains"]
        assert "Anthropic shares insights" in item["summary"]
        assert len(item["takeaways"]) == 3
        assert "#AI" in item["tags"]

    def test_without_relevance(self, tmp_path):
        md = tmp_path / "test2.md"
        md.write_text("""# Tips for Claude Code

**Source:** https://x.com/bcherny/status/123
**Type:** tweet
**Date Processed:** 2026-02-07

## Summary

Boris shares tips about Claude Code usage.

## Key Takeaways

- Different users have different workflows
- No single right way to use it

## Tags

#AI #Claude
""", encoding="utf-8")

        item = DigestDatabase._parse_markdown_file(md)
        assert item["title"] == "Tips for Claude Code"
        assert item["url"] == "https://x.com/bcherny/status/123"
        assert item["content_type"] == "tweet"
        assert item.get("relevance_score") is None
        assert len(item["takeaways"]) == 2
        assert "#Claude" in item["tags"]


    def test_summary_as_last_section(self, tmp_path):
        """MEDIUM-1 fix: regex should match even if section is last in file."""
        md = tmp_path / "last.md"
        md.write_text("""# Title Only

**Source:** https://example.com
**Type:** link
**Date Processed:** 2026-02-08

## Summary

This is the only section and it is last.
""", encoding="utf-8")
        item = DigestDatabase._parse_markdown_file(md)
        assert item is not None
        assert "only section" in item["summary"]

    def test_takeaway_with_leading_dash_in_content(self, tmp_path):
        """MEDIUM-2 fix: removeprefix should not eat dashes in content."""
        md = tmp_path / "dash.md"
        md.write_text("""# Dash Test

**Source:** https://example.com
**Type:** link
**Date Processed:** 2026-02-08

## Summary

Test.

## Key Takeaways

- -5% decline in revenue
- Normal takeaway

## Tags

#Test
""", encoding="utf-8")
        item = DigestDatabase._parse_markdown_file(md)
        assert item["takeaways"][0] == "-5% decline in revenue"
        assert item["takeaways"][1] == "Normal takeaway"

    def test_junk_file_returns_none(self, tmp_path):
        """MEDIUM-8 fix: files with no meaningful content return None."""
        md = tmp_path / "junk.md"
        md.write_text("Hello this is just random text\nwith no structure\n", encoding="utf-8")
        item = DigestDatabase._parse_markdown_file(md)
        assert item is None

    def test_import_skips_junk_files(self, db, tmp_path):
        """Junk files in output dir should not create DB rows."""
        output = tmp_path / "output"
        output.mkdir()
        (output / "junk.md").write_text("Random text no structure\n", encoding="utf-8")
        (output / "2026-02-08_real.md").write_text("""# Real Article

**Source:** https://example.com/real
**Type:** link
**Date Processed:** 2026-02-08

## Summary

Real content.

## Key Takeaways

- Point

## Tags

#Real
""", encoding="utf-8")
        count = db.import_markdown_dir(output)
        assert count == 1  # only the real file, not the junk


class TestImportMarkdownDir:

    def test_import_multiple_files(self, db, tmp_path):
        output = tmp_path / "output"
        output.mkdir()

        (output / "2026-02-08_article-one.md").write_text("""# Article One

**Source:** https://example.com/one
**Type:** link
**Date Processed:** 2026-02-08

## Summary

First article summary.

## Key Takeaways

- Point A

## Tags

#Test
""", encoding="utf-8")

        (output / "2026-02-08_article-two.md").write_text("""# Article Two

**Source:** https://example.com/two
**Type:** link
**Date Processed:** 2026-02-08

## Summary

Second article summary.

## Key Takeaways

- Point B

## Tags

#Test
""", encoding="utf-8")

        # index.md should be skipped
        (output / "index.md").write_text("# Index\n", encoding="utf-8")

        count = db.import_markdown_dir(output)
        assert count == 2
        assert db.count() == 2

    def test_import_nonexistent_dir(self, db, tmp_path):
        count = db.import_markdown_dir(tmp_path / "nope")
        assert count == 0

    def test_import_sets_markdown_file(self, db, tmp_path):
        output = tmp_path / "output"
        output.mkdir()
        (output / "2026-02-08_test.md").write_text("""# Test

**Source:** https://example.com/test
**Type:** link
**Date Processed:** 2026-02-08

## Summary

Test.

## Key Takeaways

- One

## Tags

#T
""", encoding="utf-8")

        db.import_markdown_dir(output)
        items = db.list_items()
        assert items[0]["markdown_file"] == "2026-02-08_test.md"


class TestNoveltyColumns:

    def test_novelty_columns_exist(self, db):
        """New novelty columns should exist after init."""
        row_id = db.save_item({
            "url": "https://example.com/novelty-test",
            "title": "Novelty Test",
            "takeaways": [],
            "tags": [],
        })
        item = db.get_by_id(row_id)
        assert item["novelty_score"] == 0
        assert item["new_topics"] == []
        assert item["novelty_reason"] == ""

    def test_save_item_with_novelty(self, db):
        """Save and retrieve item with novelty fields."""
        row_id = db.save_item({
            "url": "https://example.com/novel",
            "title": "Novel Item",
            "takeaways": [],
            "tags": [],
            "novelty_score": 8,
            "new_topics": ["quantum computing", "post-quantum cryptography"],
            "novelty_reason": "Entirely new domain for user",
        })
        item = db.get_by_id(row_id)
        assert item["novelty_score"] == 8
        assert item["new_topics"] == ["quantum computing", "post-quantum cryptography"]
        assert item["novelty_reason"] == "Entirely new domain for user"

    def test_new_topics_json_roundtrip(self, db):
        """new_topics list should survive JSON serialization/deserialization."""
        topics = ["AI safety", "constitutional AI", "RLHF"]
        row_id = db.save_item({
            "url": "https://example.com/topics",
            "title": "Topics Test",
            "takeaways": [],
            "tags": [],
            "new_topics": topics,
        })
        item = db.get_by_id(row_id)
        assert item["new_topics"] == topics

    def test_upsert_preserves_novelty(self, db):
        """Upsert should update novelty fields."""
        db.save_item({
            "url": "https://example.com/upsert-novelty",
            "title": "Original",
            "takeaways": [],
            "tags": [],
            "novelty_score": 5,
        })
        db.save_item({
            "url": "https://example.com/upsert-novelty",
            "title": "Updated",
            "takeaways": [],
            "tags": [],
            "novelty_score": 9,
            "new_topics": ["new topic"],
            "novelty_reason": "Updated reason",
        })
        assert db.count() == 1
        item = db.get_by_id(1)
        assert item["novelty_score"] == 9
        assert item["new_topics"] == ["new topic"]


class TestTopicSuggestions:

    def test_upsert_new_topic(self, db):
        """New topic creates row with count=1, status='emerging'."""
        db.upsert_topic_suggestion("quantum computing", item_id=1)
        suggestions = db.list_topic_suggestions()
        assert len(suggestions) == 1
        assert suggestions[0]["topic"] == "quantum computing"
        assert suggestions[0]["item_count"] == 1
        assert suggestions[0]["status"] == "emerging"
        assert suggestions[0]["item_ids"] == [1]

    def test_upsert_increments_count(self, db):
        """Same topic from different items increments count."""
        db.upsert_topic_suggestion("quantum computing", item_id=1)
        db.upsert_topic_suggestion("quantum computing", item_id=2)
        suggestions = db.list_topic_suggestions()
        assert suggestions[0]["item_count"] == 2
        assert suggestions[0]["item_ids"] == [1, 2]

    def test_auto_promotes_to_suggested(self, db):
        """Count reaching 2 auto-promotes emerging → suggested."""
        db.upsert_topic_suggestion("AI safety", item_id=1)
        db.upsert_topic_suggestion("AI safety", item_id=2)
        s = db.get_topic_suggestion("AI safety")
        assert s["status"] == "suggested"

    def test_same_item_not_double_counted(self, db):
        """Same item_id should not increment count."""
        db.upsert_topic_suggestion("topic X", item_id=1)
        db.upsert_topic_suggestion("topic X", item_id=1)
        s = db.get_topic_suggestion("topic X")
        assert s["item_count"] == 1
        assert s["item_ids"] == [1]

    def test_dismissed_stays_dismissed(self, db):
        """Dismissed topic stays dismissed on re-encounter."""
        db.upsert_topic_suggestion("old topic", item_id=1)
        db.update_topic_status("old topic", "dismissed")
        db.upsert_topic_suggestion("old topic", item_id=2)
        s = db.get_topic_suggestion("old topic")
        assert s["status"] == "dismissed"

    def test_list_with_status_filter(self, db):
        """Status filter returns only matching topics."""
        db.upsert_topic_suggestion("topic A", item_id=1)
        db.upsert_topic_suggestion("topic B", item_id=1)
        db.upsert_topic_suggestion("topic B", item_id=2)  # auto-promotes to suggested
        emerging = db.list_topic_suggestions(status="emerging")
        suggested = db.list_topic_suggestions(status="suggested")
        assert len(emerging) == 1
        assert emerging[0]["topic"] == "topic A"
        assert len(suggested) == 1
        assert suggested[0]["topic"] == "topic B"

    def test_update_topic_status(self, db):
        """Status transitions work correctly."""
        db.upsert_topic_suggestion("test topic", item_id=1)
        assert db.update_topic_status("test topic", "accepted") is True
        s = db.get_topic_suggestion("test topic")
        assert s["status"] == "accepted"

    def test_update_nonexistent_topic(self, db):
        """Updating non-existent topic returns False."""
        assert db.update_topic_status("nonexistent", "accepted") is False

    def test_get_nonexistent_topic(self, db):
        """Getting non-existent topic returns None."""
        assert db.get_topic_suggestion("nonexistent") is None

    def test_topic_suggestions_table_created(self, db):
        """topic_suggestions table should exist after init."""
        row = db._conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='topic_suggestions'"
        ).fetchone()
        assert row is not None


class TestGetAllTags:

    def test_empty_db(self, db):
        assert db.get_all_tags() == {}

    def test_counts_tags(self, db):
        db.save_item({"url": "https://a.com", "title": "A", "takeaways": [],
                       "tags": ["#AI", "#Trading"]})
        db.save_item({"url": "https://b.com", "title": "B", "takeaways": [],
                       "tags": ["#AI", "#Engineering"]})
        tags = db.get_all_tags()
        assert tags["#ai"] == 2
        assert tags["#trading"] == 1
        assert tags["#engineering"] == 1
