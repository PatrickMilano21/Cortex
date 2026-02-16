import re
from pathlib import Path
from docx import Document
from ingest.url_utils import clean_url


def read_word_doc(filepath: Path) -> list[dict]:
    """Extract content items (URLs and text) from a Word document."""
    doc = Document(filepath)
    items = []
    url_pattern = re.compile(r'https?://\S+')

    # Extract hyperlinks from document relationships
    for rel in doc.part.rels.values():
        if "hyperlink" in rel.reltype:
            url = rel._target
            if url and url.startswith("http"):
                items.append({
                    "source": str(filepath.name),
                    "raw": url,
                    "url": clean_url(url),
                })

    # Also scan paragraph text for any URLs not captured as hyperlinks
    seen_urls = {item["url"] for item in items}
    for para in doc.paragraphs:
        text = para.text.strip()
        if not text:
            continue
        urls = url_pattern.findall(text)
        if urls:
            for url in urls:
                clean = clean_url(url)
                if clean not in seen_urls:
                    items.append({
                        "source": str(filepath.name),
                        "raw": text,
                        "url": clean,
                    })
                    seen_urls.add(clean)
        else:
            items.append({
                "source": str(filepath.name),
                "raw": text,
                "url": None,
            })

    return items
