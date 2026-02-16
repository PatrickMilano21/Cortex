"""Tests for ingest/favorites_reader.py - plain text file reading."""
from ingest.favorites_reader import read_favorites_file


class TestReadFavoritesFile:

    def test_reads_urls(self, tmp_path):
        f = tmp_path / "favorites.txt"
        f.write_text("https://x.com/user/status/111\nhttps://x.com/user/status/222\n")

        items = read_favorites_file(f)
        assert len(items) == 2
        assert items[0]["url"] == "https://x.com/user/status/111"
        assert items[1]["url"] == "https://x.com/user/status/222"

    def test_plain_text_lines(self, tmp_path):
        f = tmp_path / "favorites.txt"
        f.write_text("Just a thought about AI\nAnother thought\n")

        items = read_favorites_file(f)
        assert len(items) == 2
        assert items[0]["url"] is None
        assert items[0]["raw"] == "Just a thought about AI"

    def test_skips_blank_lines(self, tmp_path):
        f = tmp_path / "favorites.txt"
        f.write_text("https://example.com\n\n\nhttps://example2.com\n")

        items = read_favorites_file(f)
        assert len(items) == 2

    def test_deduplicates_urls(self, tmp_path):
        f = tmp_path / "favorites.txt"
        f.write_text("https://example.com\nhttps://example.com\n")

        items = read_favorites_file(f)
        urls = [i["url"] for i in items if i["url"]]
        assert len(urls) == 1

    def test_mixed_content(self, tmp_path):
        f = tmp_path / "favorites.txt"
        f.write_text("https://x.com/status/123\nSome plain text\nhttps://youtube.com/watch?v=abc\n")

        items = read_favorites_file(f)
        assert len(items) == 3
        assert items[0]["url"] == "https://x.com/status/123"
        assert items[1]["url"] is None
        assert items[2]["url"] == "https://youtube.com/watch?v=abc"

    def test_source_is_filename(self, tmp_path):
        f = tmp_path / "my_links.txt"
        f.write_text("https://example.com\n")

        items = read_favorites_file(f)
        assert items[0]["source"] == "my_links.txt"

    def test_cleans_tracking_params(self, tmp_path):
        f = tmp_path / "links.txt"
        f.write_text("https://x.com/user/status/123?s=20\n")

        items = read_favorites_file(f)
        assert items[0]["url"] == "https://x.com/user/status/123"

    def test_deduplicates_after_cleaning(self, tmp_path):
        """URLs that differ only by tracking params should dedup."""
        f = tmp_path / "links.txt"
        f.write_text("https://x.com/status/1?s=20\nhttps://x.com/status/1\n")

        items = read_favorites_file(f)
        urls = [i["url"] for i in items if i["url"]]
        assert len(urls) == 1
