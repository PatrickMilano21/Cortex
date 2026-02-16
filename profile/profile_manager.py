"""
Profile Manager - loads user profile and manages vector store.

Two layers:
  1. Structured core (profile.json) - always loaded, ~500 tokens
  2. Deep context (vector store) - searched on demand for relevant chunks

Default embedding: OpenAI text-embedding-3-small (1536-dim).
Fallback: feature hashing for tests/offline via embed_fn parameter.
"""
import json
import hashlib
import logging
from pathlib import Path

logger = logging.getLogger(__name__)
from typing import Callable

from profile.vector_store import VectorStore

from config import PROFILE_JSON, PROFILE_DOCUMENTS_DIR, CHROMA_DB_DIR


SUPPORTED_EXTENSIONS = {".txt", ".docx", ".csv"}
SKIP_PREFIXES = {"old_"}


class ProfileManager:
    """Loads profile.json and manages ChromaDB for semantic profile search."""

    SUPPORTED_EXTENSIONS = SUPPORTED_EXTENSIONS
    SKIP_PREFIXES = SKIP_PREFIXES

    def __init__(
        self,
        profile_path: Path = PROFILE_JSON,
        chroma_path: Path = CHROMA_DB_DIR,
        documents_path: Path = PROFILE_DOCUMENTS_DIR,
        embed_fn: Callable[[list[str]], list[list[float]]] | None = None,
    ):
        self.profile_path = Path(profile_path)
        self.chroma_path = Path(chroma_path)
        self.documents_path = Path(documents_path)
        self._embed_fn = embed_fn
        self.profile = self._load_profile()
        self._client = None
        self._collection = None

    def _load_profile(self) -> dict:
        """Load and validate profile.json."""
        if not self.profile_path.exists():
            raise FileNotFoundError(f"Profile not found: {self.profile_path}")

        with open(self.profile_path, "r", encoding="utf-8") as f:
            profile = json.load(f)

        required = ["name", "domains", "interest_tags"]
        missing = [k for k in required if k not in profile]
        if missing:
            raise ValueError(f"Profile missing required fields: {missing}")

        return profile

    @property
    def collection(self):
        if self._collection is None:
            self._collection = VectorStore(
                path=self.chroma_path, embed_fn=self._embed_fn
            )
        return self._collection

    def _extract_text(self, filepath: Path) -> str:
        """Extract text content from a file based on its extension."""
        ext = filepath.suffix.lower()
        if ext == ".txt" or ext == ".csv":
            return filepath.read_text(encoding="utf-8")
        elif ext == ".docx":
            import docx
            doc = docx.Document(str(filepath))
            return "\n".join(p.text for p in doc.paragraphs)
        else:
            return ""

    def chunk_text(self, text: str, chunk_size: int = 500, overlap: int = 50) -> list[str]:
        """Split text into overlapping word-level chunks."""
        words = text.split()
        if len(words) <= chunk_size:
            return [text] if text.strip() else []

        chunks = []
        start = 0
        while start < len(words):
            end = start + chunk_size
            chunk = " ".join(words[start:end])
            if chunk.strip():
                chunks.append(chunk)
            start = end - overlap
        return chunks

    def file_hash(self, filepath: Path) -> str:
        """Compute SHA-256 hash of a file's content."""
        content = Path(filepath).read_bytes()
        return hashlib.sha256(content).hexdigest()[:16]

    def index_document(self, filepath: Path, domain: str = "") -> int:
        """Index a single document into the vector store. Returns chunk count."""
        filepath = Path(filepath)
        text = self._extract_text(filepath)
        if not text.strip():
            return 0

        fhash = self.file_hash(filepath)
        chunks = self.chunk_text(text)
        if not chunks:
            return 0

        # Use relative path as source key so duplicates across folders stay unique
        try:
            source = str(filepath.relative_to(self.documents_path)).replace("\\", "/")
        except ValueError:
            source = filepath.name
        stem = source.replace("/", "_").rsplit(".", 1)[0]

        ids = [f"{stem}_{fhash}_{i}" for i in range(len(chunks))]
        metadatas = [
            {
                "source": source,
                "domain": domain,
                "chunk_index": i,
                "file_hash": fhash,
            }
            for i in range(len(chunks))
        ]

        # Delete old chunks from this file (if re-indexing)
        existing = self.collection.get(where={"source": source})
        if existing["ids"]:
            self.collection.delete(ids=existing["ids"])

        self.collection.upsert(ids=ids, documents=chunks, metadatas=metadatas)
        return len(chunks)

    def index_all_documents(self) -> int:
        """Index all supported files in the documents directory. Returns total chunks.

        Uses FileWatcher for incremental indexing when available — only indexes
        new or modified files. Falls back to full re-index if FileWatcher is not
        importable or if no hash store exists yet.
        """
        if not self.documents_path.exists():
            logger.warning("Documents directory not found: %s", self.documents_path)
            return 0

        # Try incremental indexing via FileWatcher
        try:
            from data.file_watcher import FileWatcher
            hash_store = self.chroma_path / "file_hashes.json"
            watcher = FileWatcher(hash_store)

            changes = watcher.get_changed_files(
                self.documents_path,
                extensions=self.SUPPORTED_EXTENSIONS,
                skip_prefixes=self.SKIP_PREFIXES,
            )

            files_to_index = changes["new"] + changes["modified"]

            if not files_to_index and not changes["deleted"]:
                logger.info("No document changes detected (incremental scan)")
                return 0

            if changes["deleted"]:
                for deleted_path in changes["deleted"]:
                    try:
                        key = str(deleted_path.relative_to(self.documents_path)).replace("\\", "/")
                    except ValueError:
                        key = deleted_path.name
                    existing = self.collection.get(where={"source": key})
                    if existing["ids"]:
                        self.collection.delete(ids=existing["ids"])
                    watcher.remove_hash(key)
                logger.info("Removed %d deleted file(s) from index", len(changes['deleted']))

            total = 0
            for filepath in sorted(files_to_index):
                rel_parts = filepath.relative_to(self.documents_path).parts
                domain = rel_parts[0] if len(rel_parts) > 1 else ""

                n = self.index_document(filepath, domain=domain)
                total += n
                watcher.update_hash(filepath, self.documents_path)
                status = "new" if filepath in changes["new"] else "modified"
                logger.info("Indexed %s: %d chunks (%s, domain: %s)", filepath.name, n, status, domain or 'general')
            return total

        except ImportError:
            pass
        except Exception as e:
            logger.warning("FileWatcher error (%s), falling back to full re-index", e)

        # Fallback: full re-index (original behavior)
        total = 0
        for filepath in sorted(self.documents_path.glob("**/*")):
            if filepath.is_dir():
                continue
            if filepath.suffix.lower() not in self.SUPPORTED_EXTENSIONS:
                continue
            # Skip old_* archive folders
            rel_parts = filepath.relative_to(self.documents_path).parts
            if any(part.startswith("old_") for part in rel_parts):
                continue

            # Domain = top-level folder (engineering, trading, career, learning)
            domain = rel_parts[0] if len(rel_parts) > 1 else ""

            n = self.index_document(filepath, domain=domain)
            total += n
            logger.info("Indexed %s: %d chunks (domain: %s)", filepath.name, n, domain or 'general')
        return total

    def search(self, query: str, n_results: int = 5) -> list[dict]:
        """Search ChromaDB for profile chunks relevant to a query."""
        if self.collection.count() == 0:
            return []

        n = min(n_results, self.collection.count())
        results = self.collection.query(query_texts=[query], n_results=n)

        return [
            {"text": doc, "metadata": meta, "distance": dist}
            for doc, meta, dist in zip(
                results["documents"][0],
                results["metadatas"][0],
                results["distances"][0],
            )
        ]

    def get_profile_summary(self) -> str:
        """Return structured profile as a prompt-ready string (~500 tokens)."""
        p = self.profile
        lines = [
            f"Name: {p['name']}",
            f"Background: {p.get('summary', '')}",
            "",
        ]

        for domain_name, domain in p["domains"].items():
            lines.append(f"## {domain_name.title()}")
            lines.append(domain["description"])
            if "active_projects" in domain:
                active = [proj for proj in domain["active_projects"] if proj["status"] == "active"]
                if active:
                    lines.append("Active projects:")
                    for proj in active:
                        desc = proj.get("description", "")
                        phase = proj.get("current_phase", "")
                        lines.append(f"- {proj['name']}: {desc} [Phase: {phase}]")
            if "strategies" in domain:
                lines.append("Strategies: " + ", ".join(domain["strategies"]))
            if "target_roles" in domain:
                targets = domain["target_roles"][:3]
                lines.append("Target roles: " + ", ".join(
                    f"{t.get('role', t.get('role_type', ''))} at {t.get('company', ', '.join(t.get('companies', [])))}"
                    for t in targets
                ))
            lines.append("")

        lines.append("High-interest tags: " + ", ".join(p["interest_tags"]["high"]))
        return "\n".join(lines)

    def get_domain_keywords(self) -> dict[str, set[str]]:
        """Extract keyword sets per domain for fast filtering."""
        stop_words = {
            "a", "an", "the", "and", "or", "for", "in", "on", "to", "of",
            "with", "is", "that", "this", "from", "by", "at", "it", "as",
            "be", "are", "was", "not", "but", "can", "has", "have", "do",
        }
        keywords = {}
        for domain_name, domain in self.profile["domains"].items():
            kws = set()
            # From active projects
            if "active_projects" in domain:
                for proj in domain["active_projects"]:
                    kws.add(proj["name"].lower())
                    for word in proj["name"].lower().split():
                        if len(word) > 2:
                            kws.add(word)
                    for word in proj.get("description", "").lower().split()[:15]:
                        if len(word) > 3:
                            kws.add(word)
                    for tech in proj.get("tech_stack", []):
                        kws.add(tech.lower())
            # From skills
            for skill in domain.get("skills", []):
                kws.add(skill.lower())
            # From strategies/themes
            for s in domain.get("strategies", []):
                for word in s.lower().split():
                    if len(word) > 3:
                        kws.add(word)
            if "key_themes" in domain:
                for theme in domain["key_themes"]:
                    kws.add(theme["name"].lower())
                    for word in theme["name"].lower().split():
                        if len(word) > 2:
                            kws.add(word)
                    for ticker in theme.get("tickers", []):
                        kws.add(ticker.lower())
            # From learning topics
            for topic in domain.get("topics", []):
                for word in topic.lower().split():
                    if len(word) > 3:
                        kws.add(word)
            # From target roles
            if "target_roles" in domain:
                for t in domain["target_roles"]:
                    company = t.get("company", "")
                    if company:
                        kws.add(company.lower())
                    for c in t.get("companies", []):
                        kws.add(c.lower())
            # From interview pipelines
            if "interview_pipelines" in domain:
                for pipeline in domain["interview_pipelines"].values():
                    for company in pipeline:
                        kws.add(company.lower())

            kws -= stop_words
            kws.discard("")
            keywords[domain_name] = kws

        return keywords
