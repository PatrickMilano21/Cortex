"""Tests for ingest/html_reader.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from ingest.html_reader import read_html_bookmarks


class TestHtmlReader:
    def test_basic_links(self, tmp_path):
        """Extracts href from <a> tags."""
        f = tmp_path / "bookmarks.html"
        f.write_text(
            '<html><body>'
            '<a href="https://example.com">Example</a>'
            '<a href="https://other.com">Other</a>'
            '</body></html>',
            encoding="utf-8",
        )
        items = read_html_bookmarks(f)
        urls = [i["url"] for i in items]
        assert "https://example.com" in urls
        assert "https://other.com" in urls

    def test_chrome_bookmark_format(self, tmp_path):
        """Handles Chrome's bookmark export format."""
        f = tmp_path / "bookmarks.html"
        f.write_text(
            '<!DOCTYPE NETSCAPE-Bookmark-file-1>\n'
            '<META HTTP-EQUIV="Content-Type" CONTENT="text/html; charset=UTF-8">\n'
            '<TITLE>Bookmarks</TITLE>\n'
            '<H1>Bookmarks</H1>\n'
            '<DL><p>\n'
            '  <DT><H3>Reading List</H3>\n'
            '  <DL><p>\n'
            '    <DT><A HREF="https://example.com" ADD_DATE="1700000000">Example</A>\n'
            '    <DT><A HREF="https://blog.example.com" ADD_DATE="1700000001">Blog</A>\n'
            '  </DL><p>\n'
            '</DL><p>\n',
            encoding="utf-8",
        )
        items = read_html_bookmarks(f)
        urls = [i["url"] for i in items]
        assert "https://example.com" in urls
        assert "https://blog.example.com" in urls

    def test_firefox_bookmark_format(self, tmp_path):
        """Handles Firefox bookmark export."""
        f = tmp_path / "bookmarks.html"
        f.write_text(
            '<!DOCTYPE NETSCAPE-Bookmark-file-1>\n'
            '<META HTTP-EQUIV="Content-Type" CONTENT="text/html; charset=UTF-8">\n'
            '<TITLE>Bookmarks</TITLE>\n'
            '<H1>Bookmarks Menu</H1>\n'
            '<DL><p>\n'
            '    <DT><A HREF="https://example.com/firefox1" LAST_MODIFIED="1700000000">FF Page</A>\n'
            '</DL><p>\n',
            encoding="utf-8",
        )
        items = read_html_bookmarks(f)
        assert len(items) == 1
        assert items[0]["url"] == "https://example.com/firefox1"

    def test_skips_non_http(self, tmp_path):
        """Filters out javascript:, mailto:, file:// links."""
        f = tmp_path / "mixed.html"
        f.write_text(
            '<html><body>'
            '<a href="https://keep.com">Keep</a>'
            '<a href="javascript:void(0)">JS</a>'
            '<a href="mailto:test@test.com">Email</a>'
            '<a href="file:///local/file">Local</a>'
            '<a href="#">Anchor</a>'
            '</body></html>',
            encoding="utf-8",
        )
        items = read_html_bookmarks(f)
        urls = [i["url"] for i in items]
        assert urls == ["https://keep.com"]

    def test_deduplicates(self, tmp_path):
        f = tmp_path / "dup.html"
        f.write_text(
            '<html><body>'
            '<a href="https://example.com">One</a>'
            '<a href="https://example.com">Two</a>'
            '</body></html>',
            encoding="utf-8",
        )
        items = read_html_bookmarks(f)
        assert len(items) == 1

    def test_empty_file(self, tmp_path):
        f = tmp_path / "empty.html"
        f.write_text("", encoding="utf-8")
        items = read_html_bookmarks(f)
        assert items == []

    def test_source_is_filename(self, tmp_path):
        f = tmp_path / "my_bookmarks.html"
        f.write_text(
            '<a href="https://example.com">Test</a>',
            encoding="utf-8",
        )
        items = read_html_bookmarks(f)
        assert items[0]["source"] == "my_bookmarks.html"

    def test_item_format(self, tmp_path):
        f = tmp_path / "test.html"
        f.write_text(
            '<a href="https://example.com">Test</a>',
            encoding="utf-8",
        )
        items = read_html_bookmarks(f)
        item = items[0]
        assert "source" in item
        assert "raw" in item
        assert "url" in item
        assert item["url"] == "https://example.com"

    def test_htm_extension(self, tmp_path):
        """Works with .htm files too."""
        f = tmp_path / "bookmarks.htm"
        f.write_text('<a href="https://example.com">Link</a>\n', encoding="utf-8")
        items = read_html_bookmarks(f)
        assert len(items) == 1

    def test_cleans_tracking_params(self, tmp_path):
        f = tmp_path / "bookmarks.html"
        f.write_text(
            '<a href="https://x.com/status/1?s=20">Link</a>',
            encoding="utf-8",
        )
        items = read_html_bookmarks(f)
        assert items[0]["url"] == "https://x.com/status/1"
