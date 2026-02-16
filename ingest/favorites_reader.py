import re
from pathlib import Path
from ingest.url_utils import clean_url


def read_favorites_file(filepath: Path) -> list[dict]:
    """Read a plain text file of URLs/text, one item per line."""
    url_pattern = re.compile(r'https?://\S+')
    items = []
    seen_urls = set()

    with open(filepath, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            urls = url_pattern.findall(line)
            if urls:
                for url in urls:
                    cleaned = clean_url(url)
                    if cleaned not in seen_urls:
                        items.append({
                            "source": str(filepath.name),
                            "raw": line,
                            "url": cleaned,
                        })
                        seen_urls.add(cleaned)
            else:
                items.append({
                    "source": str(filepath.name),
                    "raw": line,
                    "url": None,
                })

    return items
