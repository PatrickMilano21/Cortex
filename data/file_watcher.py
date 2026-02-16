"""Hash-based file change detection for incremental re-indexing.

Stores SHA-256 hashes in a JSON file. On each scan, compares current
file hashes against stored hashes to identify new, modified, and deleted files.
"""
import hashlib
import logging

logger = logging.getLogger(__name__)
import json
import os
import tempfile
from pathlib import Path


class FileWatcher:
    """Detects file changes by comparing SHA-256 hashes."""

    def __init__(self, hash_store_path: str | Path):
        self._store_path = Path(hash_store_path)
        self._hashes: dict[str, str] = self._load()

    def _load(self) -> dict[str, str]:
        """Load hash store from disk. Returns empty dict on corruption."""
        if self._store_path.exists():
            try:
                raw = self._store_path.read_text(encoding="utf-8")
                return json.loads(raw) if raw.strip() else {}
            except (json.JSONDecodeError, ValueError):
                logger.warning("Corrupted hash store at %s, starting fresh", self._store_path)
                return {}
        return {}

    def _save(self) -> None:
        """Persist hash store to disk atomically (write temp then rename)."""
        self._store_path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(
            dir=str(self._store_path.parent), suffix=".tmp"
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(self._hashes, f, indent=2)
            os.replace(tmp, str(self._store_path))
        except BaseException:
            # Clean up temp file if rename fails
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    @staticmethod
    def _file_hash(filepath: Path) -> str:
        """Compute SHA-256 hash (first 16 hex chars) of a file."""
        content = filepath.read_bytes()
        return hashlib.sha256(content).hexdigest()[:16]

    @staticmethod
    def _relative_key(filepath: Path, base_dir: Path) -> str:
        """Get a consistent forward-slash relative key for a file."""
        try:
            return str(filepath.relative_to(base_dir)).replace("\\", "/")
        except ValueError:
            return filepath.name

    def get_changed_files(
        self,
        directory: str | Path,
        extensions: set[str] | None = None,
        skip_prefixes: set[str] | None = None,
    ) -> dict[str, list[Path]]:
        """Scan directory and return new, modified, and deleted files.

        Args:
            directory: Root directory to scan.
            extensions: Set of extensions to include (e.g. {".txt", ".docx"}).
            skip_prefixes: Set of path-part prefixes to skip (e.g. {"old_"}).

        Returns:
            {"new": [Path, ...], "modified": [Path, ...], "deleted": [Path, ...]}
        """
        directory = Path(directory)
        if not directory.exists():
            return {"new": [], "modified": [], "deleted": []}

        skip_prefixes = skip_prefixes or set()
        current_files: dict[str, Path] = {}

        for filepath in sorted(directory.glob("**/*")):
            if filepath.is_dir():
                continue
            if extensions and filepath.suffix.lower() not in extensions:
                continue
            # Skip files in directories matching skip_prefixes
            rel_parts = filepath.relative_to(directory).parts
            if any(
                part.startswith(prefix)
                for part in rel_parts
                for prefix in skip_prefixes
            ):
                continue

            key = self._relative_key(filepath, directory)
            current_files[key] = filepath

        new = []
        modified = []
        for key, filepath in current_files.items():
            current_hash = self._file_hash(filepath)
            stored_hash = self._hashes.get(key)
            if stored_hash is None:
                new.append(filepath)
            elif stored_hash != current_hash:
                modified.append(filepath)

        deleted_keys = set(self._hashes.keys()) - set(current_files.keys())
        deleted = [Path(directory / k) for k in sorted(deleted_keys)]

        return {"new": new, "modified": modified, "deleted": deleted}

    def update_hash(self, filepath: str | Path, base_dir: str | Path) -> None:
        """Record the current hash of a file after successful indexing."""
        filepath = Path(filepath)
        base_dir = Path(base_dir)
        key = self._relative_key(filepath, base_dir)
        self._hashes[key] = self._file_hash(filepath)
        self._save()

    def update_hashes(self, filepaths: list[Path], base_dir: str | Path) -> None:
        """Batch update hashes after successful indexing."""
        base_dir = Path(base_dir)
        for filepath in filepaths:
            key = self._relative_key(filepath, base_dir)
            self._hashes[key] = self._file_hash(filepath)
        self._save()

    def remove_hash(self, key: str) -> None:
        """Remove a single hash entry (e.g. for a deleted file)."""
        self._hashes.pop(key, None)
        self._save()

    def clear(self) -> None:
        """Clear all stored hashes to force a full re-index."""
        self._hashes.clear()
        self._save()

    def count(self) -> int:
        """Number of tracked files."""
        return len(self._hashes)
