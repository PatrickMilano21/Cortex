"""Scan input/ directory and collect items from all supported file types."""
import hashlib
import re
import shutil
from pathlib import Path

from config import PROJECT_DIR
from ingest.word_reader import read_word_doc
from ingest.favorites_reader import read_favorites_file
from ingest.markdown_reader import read_markdown_file
from ingest.html_reader import read_html_bookmarks

# Default paths
INPUT_DIR = PROJECT_DIR / "input"
PROCESSED_DIR = INPUT_DIR / "processed"
PROCESSED_LOG = PROJECT_DIR / "output" / "processed.txt"

# Extension → reader mapping
READERS = {
    ".txt": read_favorites_file,
    ".docx": read_word_doc,
    ".md": read_markdown_file,
    ".html": read_html_bookmarks,
    ".htm": read_html_bookmarks,
}


def collect_all_items(input_dir: Path = INPUT_DIR) -> list[dict]:
    """Scan input/ directory and collect items from all supported files.

    Supported formats: .txt, .docx, .md, .html, .htm
    Skips files inside subdirectories (including processed/).
    Returns combined list of items in standard format.
    """
    if not input_dir.exists():
        return []

    items = []

    for filepath in sorted(input_dir.iterdir()):
        # Skip directories (including processed/)
        if filepath.is_dir():
            continue

        ext = filepath.suffix.lower()
        reader = READERS.get(ext)
        if reader is None:
            print(f"  Skipping {filepath.name} (unsupported format)")
            continue

        try:
            file_items = reader(filepath)
            items.extend(file_items)
            print(f"  Reading {filepath.name}... {len(file_items)} item(s)")
        except Exception as e:
            print(f"  {filepath.name}: error reading ({e})")

    return items


def collect_from_file(filepath: Path) -> list[dict]:
    """Read items from a specific file using the appropriate reader."""
    ext = filepath.suffix.lower()
    reader = READERS.get(ext)
    if reader is None:
        raise ValueError(f"Unsupported file type: {filepath.suffix}")
    return reader(filepath)


def collect_from_url(url: str) -> list[dict]:
    """Wrap a single URL as a standard item."""
    return [{"source": "cli", "raw": url, "url": url}]


def collect_from_text(text: str) -> list[dict]:
    """Wrap raw text as a standard item."""
    return [{"source": "cli", "raw": text, "url": None}]


def move_to_processed(filepath: Path, processed_dir: Path = PROCESSED_DIR) -> Path:
    """Move a processed input file to the processed/ subdirectory.

    Creates the directory if needed. Handles name collisions by appending a number.
    Returns the new path.
    """
    processed_dir.mkdir(parents=True, exist_ok=True)
    dest = processed_dir / filepath.name

    # Handle name collision
    if dest.exists():
        stem = filepath.stem
        suffix = filepath.suffix
        counter = 1
        while dest.exists():
            dest = processed_dir / f"{stem}_{counter}{suffix}"
            counter += 1

    shutil.move(str(filepath), str(dest))
    return dest


def is_already_processed(url: str, processed_file: Path = PROCESSED_LOG) -> bool:
    """Check if a URL hash exists in the processed tracking file."""
    if not url or not processed_file.exists():
        return False
    url_hash = _url_hash(url)
    content = processed_file.read_text(encoding="utf-8", errors="replace")
    return url_hash in content


def mark_as_processed(url: str, processed_file: Path = PROCESSED_LOG) -> None:
    """Append a URL hash to the processed tracking file."""
    if not url:
        return
    processed_file.parent.mkdir(parents=True, exist_ok=True)
    url_hash = _url_hash(url)
    with open(processed_file, "a", encoding="utf-8") as f:
        f.write(f"{url_hash}  # {url}\n")


def _clean_url(url: str) -> str:
    """Strip common tracking parameters before hashing."""
    return re.sub(r'[?&]s=\d+$', '', url)


def _url_hash(url: str) -> str:
    """Compute a 16-char hex hash of a normalized URL for dedup."""
    return hashlib.sha256(_clean_url(url).encode()).hexdigest()[:16]
