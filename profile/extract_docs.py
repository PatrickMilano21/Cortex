"""
Extract text from .docx files into profile/documents/ for ChromaDB indexing.

Reads .docx files from the user's document archive, extracts text via python-docx,
and saves as .txt files organized by domain. These .txt files are then indexed
into ChromaDB by the ProfileManager.

Usage:
    python -m profile.extract_docs              # Extract from default paths
    python -m profile.extract_docs --index      # Extract and index into ChromaDB
"""
import sys
from pathlib import Path

import docx

from config import PROFILE_DOCUMENTS_DIR


# Map source folders to domains
SOURCE_DIRS = {
    # Add your actual paths here - these are the "all progress" folder paths
    # Format: "path": "domain_name"
}

# Default: look for common locations
DEFAULT_SOURCES = [
    (Path.home() / "Desktop" / "all progress" / "Architecture_Coding Documents" / "Architecture_Coding Documents", "engineering"),
    (Path.home() / "Desktop" / "all progress" / "Projects Docs" / "Projects Docs", "engineering"),
    (Path.home() / "Desktop" / "all progress" / "Personal Account Trading" / "Personal Account Trading", "trading"),
    (Path.home() / "Desktop" / "all progress" / "Job Progress" / "Job Progress", "career"),
]


def extract_docx_text(filepath: Path) -> str:
    """Extract all paragraph text from a .docx file."""
    try:
        doc = docx.Document(str(filepath))
        return "\n".join(p.text for p in doc.paragraphs)
    except Exception as e:
        print(f"  Error reading {filepath.name}: {e}")
        return ""


def extract_all(sources: list[tuple[Path, str]] | None = None) -> int:
    """Extract .docx files to .txt in profile/documents/. Returns file count."""
    if sources is None:
        sources = [(p, d) for p, d in DEFAULT_SOURCES if p.exists()]

    if not sources:
        print("No source directories found. Update DEFAULT_SOURCES in extract_docs.py")
        return 0

    PROFILE_DOCUMENTS_DIR.mkdir(parents=True, exist_ok=True)
    total = 0

    for source_dir, domain in sources:
        if not source_dir.exists():
            print(f"  Skipping {source_dir} (not found)")
            continue

        # Create domain subdirectory
        domain_dir = PROFILE_DOCUMENTS_DIR / domain
        domain_dir.mkdir(exist_ok=True)

        docx_files = list(source_dir.glob("**/*.docx"))
        print(f"\n  {source_dir.name} -> {domain}/ ({len(docx_files)} .docx files)")

        for docx_file in sorted(docx_files):
            text = extract_docx_text(docx_file)
            if not text.strip():
                continue

            # Save as .txt with same stem
            txt_path = domain_dir / f"{docx_file.stem}.txt"
            txt_path.write_text(text, encoding="utf-8")
            total += 1
            print(f"    {docx_file.name} -> {txt_path.name} ({len(text):,} chars)")

    print(f"\n  Total: {total} files extracted to {PROFILE_DOCUMENTS_DIR}")
    return total


def main():
    print("=" * 60)
    print("  ImportantDigest - Document Extraction")
    print("=" * 60)

    count = extract_all()

    if "--index" in sys.argv and count > 0:
        print(f"\n{'=' * 60}")
        print("  Indexing into ChromaDB...")
        print("=" * 60)
        from profile.profile_manager import ProfileManager
        pm = ProfileManager()
        chunks = pm.index_all_documents()
        print(f"\n  Total chunks indexed: {chunks}")


if __name__ == "__main__":
    main()
