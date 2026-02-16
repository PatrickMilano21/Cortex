"""Extract URLs from HTML bookmark exports (Chrome, Firefox, etc.)."""
from pathlib import Path
from html.parser import HTMLParser
from ingest.url_utils import clean_url


class _BookmarkParser(HTMLParser):
    """Parse HTML bookmark files and extract href URLs from <a> tags."""

    def __init__(self):
        super().__init__()
        self.urls = []
        self._current_href = None

    def handle_starttag(self, tag, attrs):
        if tag.lower() == "a":
            for name, value in attrs:
                if name.lower() == "href" and value:
                    if value.startswith("http://") or value.startswith("https://"):
                        self._current_href = value

    def handle_data(self, data):
        # Capture link text for the raw field if we just saw an <a> with a valid href
        if self._current_href:
            self.urls.append((self._current_href, data.strip()))
            self._current_href = None

    def handle_endtag(self, tag):
        # If we hit </a> without any data, still capture the URL
        if tag.lower() == "a" and self._current_href:
            self.urls.append((self._current_href, self._current_href))
            self._current_href = None


def read_html_bookmarks(filepath: Path) -> list[dict]:
    """Extract bookmark URLs from an HTML file.

    Supports Chrome and Firefox bookmark export format (Netscape Bookmark File).
    Uses stdlib html.parser — no external dependencies.

    Returns list of items in standard format.
    Deduplicates URLs within the file.
    """
    text = filepath.read_text(encoding="utf-8", errors="replace")

    parser = _BookmarkParser()
    try:
        parser.feed(text)
    except Exception:
        return []

    items = []
    seen_urls = set()

    for url, link_text in parser.urls:
        cleaned = clean_url(url)
        if cleaned not in seen_urls:
            items.append({
                "source": str(filepath.name),
                "raw": link_text or url,
                "url": cleaned,
            })
            seen_urls.add(cleaned)

    return items
