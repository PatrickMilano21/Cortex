"""Extract URLs from markdown files."""
import re
from pathlib import Path
from ingest.url_utils import clean_url


def read_markdown_file(filepath: Path) -> list[dict]:
    """Extract URLs from a markdown file.

    Finds:
    - Markdown links: [text](url)
    - Raw URLs: https://... in plain text

    Returns list of items in standard format.
    Deduplicates URLs within the file.
    """
    # Allows one level of balanced parentheses in URLs (e.g. Wikipedia links)
    md_link_pattern = re.compile(r'\[([^\]]*)\]\((https?://(?:[^()\s]|\([^()\s]*\))+)\)')
    url_pattern = re.compile(r'https?://\S+')

    text = filepath.read_text(encoding="utf-8", errors="replace")
    items = []
    seen_urls = set()

    # First pass: extract markdown links [text](url)
    # Also remove matched markdown links from text so second pass doesn't re-scan them
    stripped_text = text
    for match in md_link_pattern.finditer(text):
        url = clean_url(match.group(2).strip())
        if url not in seen_urls:
            items.append({
                "source": str(filepath.name),
                "raw": match.group(0),
                "url": url,
            })
            seen_urls.add(url)
        stripped_text = stripped_text.replace(match.group(0), "")

    # Second pass: extract raw URLs not already captured via markdown links
    for line in stripped_text.split("\n"):
        line = line.strip()
        if not line:
            continue
        for match in url_pattern.finditer(line):
            url = match.group(0)
            # Clean trailing punctuation that isn't part of the URL
            url = clean_url(url.rstrip(".,;:!?)\"'>"))
            if url not in seen_urls:
                items.append({
                    "source": str(filepath.name),
                    "raw": line,
                    "url": url,
                })
                seen_urls.add(url)

    return items
