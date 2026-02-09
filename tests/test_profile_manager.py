"""Tests for profile.profile_manager."""
import sys
import json
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import pytest


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def sample_profile(tmp_path):
    """Create a minimal valid profile.json for testing."""
    profile = {
        "name": "Test User",
        "summary": "A test user for unit tests",
        "domains": {
            "engineering": {
                "description": "Building AI tools and learning modern patterns",
                "active_projects": [
                    {
                        "name": "ImportantDigest",
                        "status": "active",
                        "description": "Personal intelligence briefing system",
                        "tech_stack": ["Python", "Claude API"],
                        "current_phase": "Adding profile system",
                    }
                ],
                "skills": ["Python", "Claude API", "web scraping"],
                "topics": ["AI agent architecture", "vector databases"],
            },
            "trading": {
                "description": "Options trading and AI capex theme",
                "strategies": ["AI infrastructure capex thesis", "options vol-arb"],
                "key_themes": [
                    {
                        "name": "AI Capex Cycle",
                        "description": "Hyperscaler capital expenditure",
                        "tickers": ["AMZN", "GOOGL", "META"],
                    }
                ],
            },
        },
        "interest_tags": {
            "high": ["AI agents", "LLM applications", "trading systems"],
            "low": ["blockchain"],
        },
        "content_preferences": {
            "preferred_formats": ["technical deep-dives"],
        },
    }

    profile_path = tmp_path / "profile.json"
    profile_path.write_text(json.dumps(profile), encoding="utf-8")
    return profile_path, tmp_path


@pytest.fixture
def profile_manager(sample_profile):
    """Create a ProfileManager with test profile and temp ChromaDB."""
    from profile.profile_manager import ProfileManager
    from profile.vector_store import feature_hash_embed

    profile_path, tmp_path = sample_profile
    chroma_path = tmp_path / "chroma_db"
    docs_path = tmp_path / "documents"
    docs_path.mkdir()

    return ProfileManager(
        profile_path=profile_path,
        chroma_path=chroma_path,
        documents_path=docs_path,
        embed_fn=feature_hash_embed,
    )


# ---------------------------------------------------------------------------
# Profile loading tests
# ---------------------------------------------------------------------------

class TestProfileLoading:
    def test_load_valid_profile(self, profile_manager):
        assert profile_manager.profile["name"] == "Test User"
        assert "engineering" in profile_manager.profile["domains"]
        assert "trading" in profile_manager.profile["domains"]

    def test_load_missing_profile(self, tmp_path):
        from profile.profile_manager import ProfileManager

        with pytest.raises(FileNotFoundError):
            ProfileManager(
                profile_path=tmp_path / "nonexistent.json",
                chroma_path=tmp_path / "chroma",
                documents_path=tmp_path / "docs",
            )

    def test_load_invalid_profile(self, tmp_path):
        from profile.profile_manager import ProfileManager

        bad_profile = tmp_path / "bad.json"
        bad_profile.write_text('{"name": "Test"}', encoding="utf-8")

        with pytest.raises(ValueError, match="missing required fields"):
            ProfileManager(
                profile_path=bad_profile,
                chroma_path=tmp_path / "chroma",
                documents_path=tmp_path / "docs",
            )


# ---------------------------------------------------------------------------
# Chunk text tests
# ---------------------------------------------------------------------------

class TestChunking:
    def test_short_text_single_chunk(self, profile_manager):
        chunks = profile_manager.chunk_text("Hello world this is a test")
        assert len(chunks) == 1
        assert "Hello world" in chunks[0]

    def test_empty_text(self, profile_manager):
        chunks = profile_manager.chunk_text("")
        assert chunks == []

    def test_long_text_multiple_chunks(self, profile_manager):
        # 1000 words should produce multiple chunks at default 500-word size
        text = " ".join(f"word{i}" for i in range(1000))
        chunks = profile_manager.chunk_text(text)
        assert len(chunks) > 1

    def test_overlap_between_chunks(self, profile_manager):
        text = " ".join(f"word{i}" for i in range(1000))
        chunks = profile_manager.chunk_text(text, chunk_size=100, overlap=20)
        # Check that chunks overlap by verifying shared words
        if len(chunks) >= 2:
            words_1 = set(chunks[0].split()[-20:])
            words_2 = set(chunks[1].split()[:20])
            assert words_1 & words_2  # Should have overlap


# ---------------------------------------------------------------------------
# ChromaDB indexing tests
# ---------------------------------------------------------------------------

class TestIndexing:
    def test_index_single_document(self, profile_manager):
        # Create a test document
        docs_path = profile_manager.documents_path
        test_doc = docs_path / "test.txt"
        test_doc.write_text("AI agents are transforming software engineering. "
                          "Vector databases enable semantic search. "
                          "Python is great for building data pipelines.",
                          encoding="utf-8")

        n = profile_manager.index_document(test_doc, domain="engineering")
        assert n > 0
        assert profile_manager.collection.count() > 0

    def test_index_all_documents(self, profile_manager):
        docs_path = profile_manager.documents_path

        # Create domain subdirectory with files
        eng_dir = docs_path / "engineering"
        eng_dir.mkdir()
        (eng_dir / "arch.txt").write_text("Architecture patterns for AI systems", encoding="utf-8")
        (eng_dir / "code.txt").write_text("Python best practices for LLM apps", encoding="utf-8")

        total = profile_manager.index_all_documents()
        assert total == 2

    def test_reindex_updates_chunks(self, profile_manager):
        docs_path = profile_manager.documents_path
        test_doc = docs_path / "evolving.txt"

        # Index v1
        test_doc.write_text("Version one content about trading", encoding="utf-8")
        profile_manager.index_document(test_doc, domain="trading")
        count_v1 = profile_manager.collection.count()

        # Index v2 (same file, different content)
        test_doc.write_text("Version two updated content about AI capex thesis and options trading strategies",
                          encoding="utf-8")
        profile_manager.index_document(test_doc, domain="trading")
        count_v2 = profile_manager.collection.count()

        # Should have replaced, not accumulated
        assert count_v2 == count_v1


# ---------------------------------------------------------------------------
# Search tests
# ---------------------------------------------------------------------------

class TestSearch:
    def test_search_returns_results(self, profile_manager):
        docs_path = profile_manager.documents_path
        (docs_path / "ai.txt").write_text(
            "Building AI agents with Claude API. Vector databases like ChromaDB enable "
            "semantic search over documents. RAG pipelines combine retrieval with generation.",
            encoding="utf-8",
        )
        (docs_path / "cooking.txt").write_text(
            "The best recipe for chocolate cake involves mixing flour, sugar, and cocoa powder. "
            "Bake at 350 degrees for 30 minutes.",
            encoding="utf-8",
        )
        profile_manager.index_document(docs_path / "ai.txt", domain="engineering")
        profile_manager.index_document(docs_path / "cooking.txt", domain="other")

        results = profile_manager.search("AI agent architecture", n_results=2)
        assert len(results) == 2
        # Both docs should be returned; the AI doc should be among results
        all_text = " ".join(r["text"] for r in results)
        assert "agent" in all_text.lower()

    def test_search_empty_collection(self, profile_manager):
        results = profile_manager.search("anything")
        assert results == []


# ---------------------------------------------------------------------------
# Profile summary and keywords tests
# ---------------------------------------------------------------------------

class TestProfileSummary:
    def test_get_profile_summary(self, profile_manager):
        summary = profile_manager.get_profile_summary()
        assert "Test User" in summary
        assert "engineering" in summary.lower() or "Engineering" in summary
        assert "ImportantDigest" in summary

    def test_get_domain_keywords(self, profile_manager):
        keywords = profile_manager.get_domain_keywords()
        assert "engineering" in keywords
        assert "trading" in keywords

        # Check engineering keywords include project names and skills
        eng_kws = keywords["engineering"]
        assert "python" in eng_kws
        assert "importantdigest" in eng_kws

        # Check trading keywords include tickers and strategies
        trading_kws = keywords["trading"]
        assert "amzn" in trading_kws
        assert "capex" in trading_kws

    def test_domain_keywords_exclude_stop_words(self, profile_manager):
        keywords = profile_manager.get_domain_keywords()
        for domain_kws in keywords.values():
            assert "the" not in domain_kws
            assert "and" not in domain_kws
            assert "for" not in domain_kws


# ---------------------------------------------------------------------------
# Multi-format indexing tests
# ---------------------------------------------------------------------------

class TestMultiFormat:
    def test_index_docx_document(self, profile_manager):
        """Index a .docx file and verify chunks are created."""
        import docx
        docs_path = profile_manager.documents_path
        docx_path = docs_path / "test.docx"

        doc = docx.Document()
        doc.add_paragraph("AI agents are transforming software engineering.")
        doc.add_paragraph("Vector databases enable semantic search over documents.")
        doc.save(str(docx_path))

        n = profile_manager.index_document(docx_path, domain="engineering")
        assert n > 0
        assert profile_manager.collection.count() > 0

    def test_index_all_skips_old_folders(self, profile_manager):
        """Files inside old_* directories should be skipped."""
        docs_path = profile_manager.documents_path
        old_dir = docs_path / "old_archive"
        old_dir.mkdir()
        (old_dir / "stale.txt").write_text("Old content to skip", encoding="utf-8")

        total = profile_manager.index_all_documents()
        assert total == 0

    def test_index_all_indexes_readme(self, profile_manager):
        """_README.txt files should now be indexed for domain context."""
        docs_path = profile_manager.documents_path
        (docs_path / "_README.txt").write_text("This is a readme", encoding="utf-8")

        total = profile_manager.index_all_documents()
        assert total > 0

    def test_index_all_skips_unsupported(self, profile_manager):
        """.pdf and other unsupported extensions should be skipped."""
        docs_path = profile_manager.documents_path
        (docs_path / "report.pdf").write_bytes(b"%PDF-1.4 fake content")
        (docs_path / "slides.pptx").write_bytes(b"fake pptx content")

        total = profile_manager.index_all_documents()
        assert total == 0

    def test_domain_from_top_level_folder(self, profile_manager):
        """Domain should come from top-level folder, not immediate parent."""
        docs_path = profile_manager.documents_path
        nested = docs_path / "engineering" / "projects"
        nested.mkdir(parents=True)
        (nested / "test.txt").write_text(
            "Building AI pipelines with Python and Claude API",
            encoding="utf-8",
        )

        total = profile_manager.index_all_documents()
        assert total > 0

        # Verify domain via search result metadata
        results = profile_manager.search("AI pipelines", n_results=1)
        assert len(results) == 1
        assert results[0]["metadata"]["domain"] == "engineering"
        assert results[0]["metadata"]["source"] == "engineering/projects/test.txt"

    def test_file_hash_binary(self, profile_manager):
        """file_hash should work on binary files like .docx."""
        import docx
        docs_path = profile_manager.documents_path
        docx_path = docs_path / "binary_test.docx"

        doc = docx.Document()
        doc.add_paragraph("Test content for hashing")
        doc.save(str(docx_path))

        h = profile_manager.file_hash(docx_path)
        assert isinstance(h, str)
        assert len(h) == 16
