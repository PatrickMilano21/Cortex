"""Tests for data/file_watcher.py — hash-based change detection."""
import json
import pytest
from pathlib import Path

from data.file_watcher import FileWatcher


@pytest.fixture
def watcher(tmp_path):
    """FileWatcher with a temp hash store."""
    store = tmp_path / "hashes" / "file_hashes.json"
    return FileWatcher(store)


@pytest.fixture
def docs_dir(tmp_path):
    """A temp directory with sample files."""
    d = tmp_path / "docs"
    d.mkdir()
    (d / "file1.txt").write_text("hello world", encoding="utf-8")
    (d / "file2.txt").write_text("another file", encoding="utf-8")
    (d / "notes.docx").write_bytes(b"\x00docx-fake-content")
    return d


class TestGetChangedFiles:

    def test_all_new_on_first_scan(self, watcher, docs_dir):
        result = watcher.get_changed_files(docs_dir, extensions={".txt"})
        assert len(result["new"]) == 2
        assert result["modified"] == []
        assert result["deleted"] == []

    def test_no_changes_after_update(self, watcher, docs_dir):
        result = watcher.get_changed_files(docs_dir, extensions={".txt"})
        watcher.update_hashes(result["new"], docs_dir)

        result2 = watcher.get_changed_files(docs_dir, extensions={".txt"})
        assert result2["new"] == []
        assert result2["modified"] == []
        assert result2["deleted"] == []

    def test_modified_file_detected(self, watcher, docs_dir):
        result = watcher.get_changed_files(docs_dir, extensions={".txt"})
        watcher.update_hashes(result["new"], docs_dir)

        # Modify a file
        (docs_dir / "file1.txt").write_text("changed content", encoding="utf-8")

        result2 = watcher.get_changed_files(docs_dir, extensions={".txt"})
        assert result2["new"] == []
        assert len(result2["modified"]) == 1
        assert result2["modified"][0].name == "file1.txt"

    def test_deleted_file_detected(self, watcher, docs_dir):
        result = watcher.get_changed_files(docs_dir, extensions={".txt"})
        watcher.update_hashes(result["new"], docs_dir)

        # Delete a file
        (docs_dir / "file2.txt").unlink()

        result2 = watcher.get_changed_files(docs_dir, extensions={".txt"})
        assert result2["new"] == []
        assert result2["modified"] == []
        assert len(result2["deleted"]) == 1
        assert result2["deleted"][0].name == "file2.txt"

    def test_extension_filter(self, watcher, docs_dir):
        result = watcher.get_changed_files(docs_dir, extensions={".docx"})
        assert len(result["new"]) == 1
        assert result["new"][0].name == "notes.docx"

    def test_skip_prefixes(self, watcher, docs_dir):
        old_dir = docs_dir / "old_archive"
        old_dir.mkdir()
        (old_dir / "legacy.txt").write_text("old stuff", encoding="utf-8")

        result = watcher.get_changed_files(
            docs_dir, extensions={".txt"}, skip_prefixes={"old_"}
        )
        names = [f.name for f in result["new"]]
        assert "legacy.txt" not in names
        assert "file1.txt" in names

    def test_subdirectory_files_included(self, watcher, docs_dir):
        sub = docs_dir / "subdir"
        sub.mkdir()
        (sub / "deep.txt").write_text("deep file", encoding="utf-8")

        result = watcher.get_changed_files(docs_dir, extensions={".txt"})
        names = [f.name for f in result["new"]]
        assert "deep.txt" in names

    def test_nonexistent_directory_returns_empty(self, watcher, tmp_path):
        result = watcher.get_changed_files(
            tmp_path / "nonexistent", extensions={".txt"}
        )
        assert result == {"new": [], "modified": [], "deleted": []}

    def test_no_extension_filter_returns_all(self, watcher, docs_dir):
        result = watcher.get_changed_files(docs_dir)
        assert len(result["new"]) == 3  # .txt x2 + .docx


class TestUpdateHash:

    def test_update_single(self, watcher, docs_dir):
        filepath = docs_dir / "file1.txt"
        watcher.update_hash(filepath, docs_dir)
        assert watcher.count() == 1

    def test_update_persists(self, watcher, docs_dir, tmp_path):
        filepath = docs_dir / "file1.txt"
        watcher.update_hash(filepath, docs_dir)

        # Load a new watcher from same store
        watcher2 = FileWatcher(watcher._store_path)
        assert watcher2.count() == 1

    def test_update_hashes_batch(self, watcher, docs_dir):
        files = [docs_dir / "file1.txt", docs_dir / "file2.txt"]
        watcher.update_hashes(files, docs_dir)
        assert watcher.count() == 2


class TestClear:

    def test_clear_removes_all(self, watcher, docs_dir):
        files = [docs_dir / "file1.txt", docs_dir / "file2.txt"]
        watcher.update_hashes(files, docs_dir)
        assert watcher.count() == 2

        watcher.clear()
        assert watcher.count() == 0

    def test_clear_persists(self, watcher, docs_dir, tmp_path):
        watcher.update_hash(docs_dir / "file1.txt", docs_dir)
        watcher.clear()

        watcher2 = FileWatcher(watcher._store_path)
        assert watcher2.count() == 0


class TestRemoveHash:

    def test_remove_existing(self, watcher, docs_dir):
        watcher.update_hash(docs_dir / "file1.txt", docs_dir)
        assert watcher.count() == 1
        watcher.remove_hash("file1.txt")
        assert watcher.count() == 0

    def test_remove_nonexistent_is_noop(self, watcher):
        watcher.remove_hash("no-such-key")
        assert watcher.count() == 0


class TestCorruptedHashStore:

    def test_corrupted_json_recovers(self, tmp_path):
        """CRITICAL-3 fix: corrupted JSON should not crash, just start fresh."""
        store = tmp_path / "bad_hashes.json"
        store.write_text("{truncated", encoding="utf-8")
        watcher = FileWatcher(store)
        assert watcher.count() == 0

    def test_empty_file_recovers(self, tmp_path):
        store = tmp_path / "empty.json"
        store.write_text("", encoding="utf-8")
        watcher = FileWatcher(store)
        assert watcher.count() == 0

    def test_binary_garbage_recovers(self, tmp_path):
        store = tmp_path / "binary.json"
        store.write_bytes(b"\x00\xff\xfe\x80")
        watcher = FileWatcher(store)
        assert watcher.count() == 0
