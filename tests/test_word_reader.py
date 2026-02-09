"""Tests for ingest/word_reader.py - Word document parsing."""
import re
import tempfile
from pathlib import Path
from docx import Document

from ingest.word_reader import read_word_doc


class TestUrlCleaning:
    """Test the URL cleaning logic (rstrip bug regression tests)."""

    def test_strip_s_param(self):
        """The old rstrip('?s=20') bug: it stripped individual chars, not the literal string."""
        url = "https://x.com/user/status/2019106821244612810?s=20"
        cleaned = re.sub(r'[?&]s=\d+$', '', url)
        assert cleaned == "https://x.com/user/status/2019106821244612810"

    def test_id_ending_in_zero_preserved(self):
        """IDs ending in 0 were truncated by the old rstrip approach."""
        url = "https://x.com/user/status/1234567890?s=20"
        cleaned = re.sub(r'[?&]s=\d+$', '', url)
        assert cleaned.endswith("1234567890")

    def test_id_ending_in_two_preserved(self):
        """IDs ending in 2 were truncated by the old rstrip approach."""
        url = "https://x.com/user/status/1234567892?s=20"
        cleaned = re.sub(r'[?&]s=\d+$', '', url)
        assert cleaned.endswith("1234567892")

    def test_no_tracking_param_unchanged(self):
        url = "https://x.com/user/status/123456789"
        cleaned = re.sub(r'[?&]s=\d+$', '', url)
        assert cleaned == url

    def test_other_params_preserved(self):
        url = "https://example.com/page?foo=bar&s=20"
        cleaned = re.sub(r'[?&]s=\d+$', '', url)
        assert cleaned == "https://example.com/page?foo=bar"


class TestReadWordDoc:
    """Test Word doc reading with actual .docx files."""

    def _create_docx_with_hyperlinks(self, filepath: Path, urls: list[str]):
        """Helper: create a .docx with hyperlinks in paragraph text."""
        doc = Document()
        for url in urls:
            doc.add_paragraph(url)
        doc.save(filepath)

    def test_reads_urls_from_paragraphs(self, tmp_path):
        docx_path = tmp_path / "test.docx"
        urls = [
            "https://x.com/user/status/111111111",
            "https://x.com/user/status/222222222",
        ]
        self._create_docx_with_hyperlinks(docx_path, urls)

        items = read_word_doc(docx_path)
        found_urls = [item["url"] for item in items]
        assert "https://x.com/user/status/111111111" in found_urls
        assert "https://x.com/user/status/222222222" in found_urls

    def test_plain_text_no_url(self, tmp_path):
        docx_path = tmp_path / "test.docx"
        doc = Document()
        doc.add_paragraph("This is just some text with no URLs.")
        doc.save(docx_path)

        items = read_word_doc(docx_path)
        assert len(items) == 1
        assert items[0]["url"] is None
        assert "just some text" in items[0]["raw"]

    def test_deduplicates_urls(self, tmp_path):
        docx_path = tmp_path / "test.docx"
        doc = Document()
        # Same URL twice
        doc.add_paragraph("https://x.com/user/status/111111111")
        doc.add_paragraph("https://x.com/user/status/111111111")
        doc.save(docx_path)

        items = read_word_doc(docx_path)
        urls = [item["url"] for item in items if item["url"]]
        assert len(urls) == 1

    def test_strips_tracking_params(self, tmp_path):
        docx_path = tmp_path / "test.docx"
        doc = Document()
        doc.add_paragraph("https://x.com/user/status/9999999990?s=20")
        doc.save(docx_path)

        items = read_word_doc(docx_path)
        for item in items:
            if item["url"]:
                assert item["url"].endswith("9999999990")
                assert "?s=20" not in item["url"]

    def test_empty_doc(self, tmp_path):
        docx_path = tmp_path / "test.docx"
        doc = Document()
        doc.save(docx_path)

        items = read_word_doc(docx_path)
        assert items == []

    def test_source_is_filename(self, tmp_path):
        docx_path = tmp_path / "MyLinks.docx"
        doc = Document()
        doc.add_paragraph("https://example.com")
        doc.save(docx_path)

        items = read_word_doc(docx_path)
        assert items[0]["source"] == "MyLinks.docx"
