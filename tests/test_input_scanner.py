"""Tests for ingest/input_scanner.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import pytest
from docx import Document

from ingest.input_scanner import (
    collect_all_items,
    collect_from_file,
    collect_from_url,
    collect_from_text,
    move_to_processed,
    is_already_processed,
    mark_as_processed,
    _url_hash,
)


class TestCollectAllItems:
    def test_empty_input_dir(self, tmp_path):
        """Empty directory returns empty list."""
        items = collect_all_items(tmp_path)
        assert items == []

    def test_missing_input_dir(self, tmp_path):
        """Non-existent directory returns empty list."""
        items = collect_all_items(tmp_path / "nonexistent")
        assert items == []

    def test_txt_file(self, tmp_path):
        """Picks up .txt files via favorites_reader."""
        (tmp_path / "urls.txt").write_text(
            "https://example.com\nhttps://other.com\n", encoding="utf-8"
        )
        items = collect_all_items(tmp_path)
        urls = [i["url"] for i in items if i["url"]]
        assert "https://example.com" in urls
        assert "https://other.com" in urls

    def test_md_file(self, tmp_path):
        """Picks up .md files via markdown_reader."""
        (tmp_path / "links.md").write_text(
            "# Reading List\n\n[Example](https://example.com)\n", encoding="utf-8"
        )
        items = collect_all_items(tmp_path)
        urls = [i["url"] for i in items if i["url"]]
        assert "https://example.com" in urls

    def test_html_file(self, tmp_path):
        """Picks up .html files via html_reader."""
        (tmp_path / "bookmarks.html").write_text(
            '<a href="https://example.com">Link</a>\n', encoding="utf-8"
        )
        items = collect_all_items(tmp_path)
        urls = [i["url"] for i in items if i["url"]]
        assert "https://example.com" in urls

    def test_docx_file(self, tmp_path):
        """Picks up .docx files via word_reader."""
        docx_path = tmp_path / "links.docx"
        doc = Document()
        doc.add_paragraph("https://example.com/from-docx")
        doc.save(docx_path)

        items = collect_all_items(tmp_path)
        urls = {i["url"] for i in items if i["url"]}
        assert "https://example.com/from-docx" in urls

    def test_skips_processed_subdir(self, tmp_path):
        """Files in processed/ subdirectory are ignored."""
        proc = tmp_path / "processed"
        proc.mkdir()
        (proc / "old.txt").write_text("https://old.com\n", encoding="utf-8")
        (tmp_path / "new.txt").write_text("https://new.com\n", encoding="utf-8")
        items = collect_all_items(tmp_path)
        urls = [i["url"] for i in items if i["url"]]
        assert "https://new.com" in urls
        assert "https://old.com" not in urls

    def test_skips_unsupported_extension(self, tmp_path):
        """Unknown file types are skipped without error."""
        (tmp_path / "data.csv").write_text("a,b,c\n1,2,3\n", encoding="utf-8")
        items = collect_all_items(tmp_path)
        assert items == []

    def test_mixed_files(self, tmp_path):
        """Multiple file types combined into one list."""
        (tmp_path / "a.txt").write_text("https://one.com\n", encoding="utf-8")
        (tmp_path / "b.md").write_text("[Two](https://two.com)\n", encoding="utf-8")
        items = collect_all_items(tmp_path)
        urls = [i["url"] for i in items if i["url"]]
        assert "https://one.com" in urls
        assert "https://two.com" in urls

    def test_handles_reader_error(self, tmp_path):
        """Bad file doesn't crash the scan; good files still processed."""
        (tmp_path / "bad.docx").write_text("not a real docx", encoding="utf-8")
        (tmp_path / "good.txt").write_text("https://example.com\n", encoding="utf-8")
        items = collect_all_items(tmp_path)
        assert len(items) >= 1
        assert items[0]["url"] == "https://example.com"


class TestCollectFromFile:
    def test_txt_file(self, tmp_path):
        f = tmp_path / "test.txt"
        f.write_text("https://example.com\n", encoding="utf-8")
        items = collect_from_file(f)
        assert len(items) == 1
        assert items[0]["url"] == "https://example.com"

    def test_unsupported_extension(self, tmp_path):
        f = tmp_path / "data.csv"
        f.write_text("a,b,c\n", encoding="utf-8")
        with pytest.raises(ValueError, match="Unsupported"):
            collect_from_file(f)


class TestCollectFromUrl:
    def test_returns_single_item(self):
        items = collect_from_url("https://example.com")
        assert len(items) == 1
        assert items[0]["source"] == "cli"
        assert items[0]["url"] == "https://example.com"
        assert items[0]["raw"] == "https://example.com"


class TestCollectFromText:
    def test_returns_single_item(self):
        items = collect_from_text("Some interesting content")
        assert len(items) == 1
        assert items[0]["source"] == "cli"
        assert items[0]["url"] is None
        assert items[0]["raw"] == "Some interesting content"


class TestMoveToProcessed:
    def test_moves_file(self, tmp_path):
        src = tmp_path / "input"
        src.mkdir()
        proc = src / "processed"

        f = src / "urls.txt"
        f.write_text("https://example.com\n", encoding="utf-8")

        new_path = move_to_processed(f, proc)
        assert not f.exists()
        assert new_path.exists()
        assert new_path.parent == proc

    def test_creates_processed_dir(self, tmp_path):
        src = tmp_path / "input"
        src.mkdir()
        proc = src / "processed"

        f = src / "urls.txt"
        f.write_text("content\n", encoding="utf-8")

        assert not proc.exists()
        move_to_processed(f, proc)
        assert proc.exists()

    def test_handles_name_collision(self, tmp_path):
        src = tmp_path / "input"
        src.mkdir()
        proc = src / "processed"
        proc.mkdir()

        # Create existing file in processed/
        (proc / "urls.txt").write_text("old\n", encoding="utf-8")

        f = src / "urls.txt"
        f.write_text("new\n", encoding="utf-8")

        new_path = move_to_processed(f, proc)
        assert not f.exists()
        assert new_path.exists()
        assert new_path.name != "urls.txt"  # renamed to avoid collision


class TestDedup:
    def test_new_url_not_processed(self, tmp_path):
        log = tmp_path / "processed.txt"
        assert is_already_processed("https://new.com", log) is False

    def test_known_url_is_processed(self, tmp_path):
        log = tmp_path / "processed.txt"
        mark_as_processed("https://seen.com", log)
        assert is_already_processed("https://seen.com", log) is True

    def test_different_url_not_matched(self, tmp_path):
        log = tmp_path / "processed.txt"
        mark_as_processed("https://one.com", log)
        assert is_already_processed("https://two.com", log) is False

    def test_missing_file_returns_false(self, tmp_path):
        log = tmp_path / "nonexistent" / "processed.txt"
        assert is_already_processed("https://x.com", log) is False

    def test_mark_creates_file(self, tmp_path):
        log = tmp_path / "processed.txt"
        assert not log.exists()
        mark_as_processed("https://example.com", log)
        assert log.exists()

    def test_mark_appends(self, tmp_path):
        log = tmp_path / "processed.txt"
        mark_as_processed("https://a.com", log)
        mark_as_processed("https://b.com", log)
        content = log.read_text(encoding="utf-8")
        lines = [l for l in content.strip().split("\n") if l]
        assert len(lines) == 2

    def test_empty_url_not_processed(self, tmp_path):
        log = tmp_path / "processed.txt"
        assert is_already_processed("", log) is False

    def test_empty_url_mark_is_noop(self, tmp_path):
        log = tmp_path / "processed.txt"
        mark_as_processed("", log)
        assert not log.exists()

    def test_url_hash_deterministic(self):
        h1 = _url_hash("https://example.com")
        h2 = _url_hash("https://example.com")
        assert h1 == h2
        assert len(h1) == 16
