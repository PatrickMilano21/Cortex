"""Tests for ingest/markdown_reader.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from ingest.markdown_reader import read_markdown_file


class TestMarkdownReader:
    def test_markdown_links(self, tmp_path):
        """Extracts [text](url) style links."""
        f = tmp_path / "links.md"
        f.write_text(
            "# Links\n\n"
            "[Example](https://example.com)\n"
            "[Another](https://other.com/page)\n",
            encoding="utf-8",
        )
        items = read_markdown_file(f)
        urls = [i["url"] for i in items]
        assert "https://example.com" in urls
        assert "https://other.com/page" in urls

    def test_raw_urls(self, tmp_path):
        """Extracts bare https:// URLs in text."""
        f = tmp_path / "raw.md"
        f.write_text(
            "Check out https://example.com for more info.\n",
            encoding="utf-8",
        )
        items = read_markdown_file(f)
        urls = [i["url"] for i in items]
        assert "https://example.com" in urls

    def test_deduplicates(self, tmp_path):
        """Same URL appearing twice only produces one item."""
        f = tmp_path / "dup.md"
        f.write_text(
            "[Link](https://example.com)\n"
            "Also see https://example.com for details.\n",
            encoding="utf-8",
        )
        items = read_markdown_file(f)
        urls = [i["url"] for i in items]
        assert urls.count("https://example.com") == 1

    def test_empty_file(self, tmp_path):
        f = tmp_path / "empty.md"
        f.write_text("", encoding="utf-8")
        items = read_markdown_file(f)
        assert items == []

    def test_no_urls(self, tmp_path):
        """Markdown with no URLs returns empty list."""
        f = tmp_path / "text.md"
        f.write_text("# Just a heading\n\nSome plain text.\n", encoding="utf-8")
        items = read_markdown_file(f)
        assert items == []

    def test_source_is_filename(self, tmp_path):
        f = tmp_path / "reading_list.md"
        f.write_text("[X](https://example.com)\n", encoding="utf-8")
        items = read_markdown_file(f)
        assert items[0]["source"] == "reading_list.md"

    def test_item_format(self, tmp_path):
        f = tmp_path / "test.md"
        f.write_text("[Test](https://example.com)\n", encoding="utf-8")
        items = read_markdown_file(f)
        item = items[0]
        assert "source" in item
        assert "raw" in item
        assert "url" in item

    def test_strips_trailing_punctuation(self, tmp_path):
        f = tmp_path / "links.md"
        f.write_text("Check https://example.com/page, and also https://other.com/page.\n", encoding="utf-8")
        items = read_markdown_file(f)
        urls = [item["url"] for item in items]
        assert "https://example.com/page" in urls
        assert "https://other.com/page" in urls

    def test_multiple_urls_per_line(self, tmp_path):
        f = tmp_path / "links.md"
        f.write_text("See https://a.com and https://b.com for details\n", encoding="utf-8")
        items = read_markdown_file(f)
        urls = {item["url"] for item in items}
        assert "https://a.com" in urls
        assert "https://b.com" in urls

    def test_url_with_parentheses(self, tmp_path):
        """Wikipedia-style URLs with balanced parentheses in markdown links."""
        f = tmp_path / "wiki.md"
        f.write_text(
            "[Python](https://en.wikipedia.org/wiki/Python_(programming_language))\n",
            encoding="utf-8",
        )
        items = read_markdown_file(f)
        assert len(items) == 1
        assert items[0]["url"] == "https://en.wikipedia.org/wiki/Python_(programming_language)"

    def test_url_with_query_params_and_fragment(self, tmp_path):
        """Bare URLs with query params and fragments are preserved."""
        f = tmp_path / "params.md"
        f.write_text("https://example.com/page?foo=bar&baz=1#section\n", encoding="utf-8")
        items = read_markdown_file(f)
        assert len(items) == 1
        assert items[0]["url"] == "https://example.com/page?foo=bar&baz=1#section"

    def test_cleans_tracking_params(self, tmp_path):
        f = tmp_path / "links.md"
        f.write_text("[Link](https://x.com/status/1?s=20)\n", encoding="utf-8")
        items = read_markdown_file(f)
        assert items[0]["url"] == "https://x.com/status/1"

    def test_cleans_tracking_params_raw_url(self, tmp_path):
        f = tmp_path / "links.md"
        f.write_text("See https://x.com/status/1?s=20 for info\n", encoding="utf-8")
        items = read_markdown_file(f)
        assert items[0]["url"] == "https://x.com/status/1"
