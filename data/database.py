"""SQLite + FTS5 database for searchable digest history.

Stores every processed item with full-text search over titles, summaries,
tags, and takeaways. Replaces manual browsing of output/ markdown files.
"""
import hashlib
import json
import re
import sqlite3
from pathlib import Path

from config import DB_PATH


SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    url                 TEXT,
    url_hash            TEXT UNIQUE,
    content_type        TEXT NOT NULL DEFAULT '',
    title               TEXT NOT NULL DEFAULT '',
    summary             TEXT NOT NULL DEFAULT '',
    takeaways           TEXT NOT NULL DEFAULT '[]',
    tags                TEXT NOT NULL DEFAULT '[]',
    relevance_score     INTEGER DEFAULT 0,
    relevance_priority  TEXT DEFAULT '',
    relevance_reason    TEXT DEFAULT '',
    relevance_domains   TEXT DEFAULT '[]',
    source_file         TEXT DEFAULT '',
    markdown_file       TEXT DEFAULT '',
    extracted_text      TEXT DEFAULT '',
    input_tokens        INTEGER DEFAULT 0,
    output_tokens       INTEGER DEFAULT 0,
    cost                REAL DEFAULT 0.0,
    created_at          TEXT DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_url_hash ON items(url_hash);
"""

FTS_SCHEMA = """
CREATE VIRTUAL TABLE IF NOT EXISTS items_fts USING fts5(
    title, summary, tags, takeaways,
    content='items', content_rowid='id'
);
"""

FTS_TRIGGERS = """
CREATE TRIGGER IF NOT EXISTS items_ai AFTER INSERT ON items BEGIN
    INSERT INTO items_fts(rowid, title, summary, tags, takeaways)
    VALUES (new.id, new.title, new.summary, new.tags, new.takeaways);
END;

CREATE TRIGGER IF NOT EXISTS items_ad AFTER DELETE ON items BEGIN
    INSERT INTO items_fts(items_fts, rowid, title, summary, tags, takeaways)
    VALUES ('delete', old.id, old.title, old.summary, old.tags, old.takeaways);
END;

CREATE TRIGGER IF NOT EXISTS items_au AFTER UPDATE ON items BEGIN
    INSERT INTO items_fts(items_fts, rowid, title, summary, tags, takeaways)
    VALUES ('delete', old.id, old.title, old.summary, old.tags, old.takeaways);
    INSERT INTO items_fts(rowid, title, summary, tags, takeaways)
    VALUES (new.id, new.title, new.summary, new.tags, new.takeaways);
END;
"""


def _clean_url(url: str) -> str:
    """Strip common tracking parameters before hashing."""
    return re.sub(r'[?&]s=\d+$', '', url)


def _url_hash(url: str) -> str:
    """Compute SHA-256 hash (first 16 hex chars) of a normalized URL."""
    return hashlib.sha256(_clean_url(url).encode()).hexdigest()[:16]


class DigestDatabase:
    """SQLite database with FTS5 full-text search for digest items."""

    def __init__(self, db_path: str | Path = DB_PATH):
        self._db_path = Path(db_path)
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self._db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._init_schema()

    def _init_schema(self) -> None:
        """Create tables, indexes, FTS, and triggers if they don't exist."""
        self._conn.executescript(SCHEMA)
        self._conn.executescript(FTS_SCHEMA)
        self._conn.executescript(FTS_TRIGGERS)
        self._migrate_schema()

    def _migrate_schema(self) -> None:
        """Add columns introduced after initial schema (idempotent)."""
        migrations = [
            ("project_connections", "TEXT DEFAULT ''"),
            ("trend_signal", "TEXT DEFAULT ''"),
            ("dossier_file", "TEXT DEFAULT ''"),
            ("novelty_score", "INTEGER DEFAULT 0"),
            ("new_topics", "TEXT DEFAULT '[]'"),
            ("novelty_reason", "TEXT DEFAULT ''"),
        ]
        for col_name, col_def in migrations:
            try:
                self._conn.execute(f"ALTER TABLE items ADD COLUMN {col_name} {col_def}")
            except sqlite3.OperationalError:
                pass  # column already exists

        # Topic suggestions table
        self._conn.executescript("""
            CREATE TABLE IF NOT EXISTS topic_suggestions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                topic TEXT NOT NULL UNIQUE,
                first_seen TEXT DEFAULT (datetime('now')),
                last_seen TEXT DEFAULT (datetime('now')),
                item_count INTEGER DEFAULT 1,
                item_ids TEXT DEFAULT '[]',
                status TEXT DEFAULT 'emerging',
                created_at TEXT DEFAULT (datetime('now'))
            );
        """)

    def close(self) -> None:
        self._conn.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()
        return False

    def save_item(self, item: dict) -> int:
        """Insert or update a digest item. Returns the row ID.

        List fields (takeaways, tags, relevance_domains) are JSON-serialized.
        If the item has a URL, upserts on url_hash.
        """
        # Serialize list fields
        data = dict(item)
        for field in ("takeaways", "tags", "relevance_domains", "project_connections", "new_topics"):
            val = data.get(field)
            if isinstance(val, list):
                data[field] = json.dumps(val)

        # Compute url_hash: from URL if present, otherwise from title+summary
        url = data.get("url")
        if url:
            data["url_hash"] = _url_hash(url)
        elif not data.get("url_hash"):
            # Content-based dedup for text-only items
            content_key = (data.get("title", "") + "|" + data.get("summary", "")).strip()
            if content_key and content_key != "|":
                data["url_hash"] = _url_hash(content_key)

        columns = [
            "url", "url_hash", "content_type", "title", "summary",
            "takeaways", "tags", "relevance_score", "relevance_priority",
            "relevance_reason", "relevance_domains", "source_file",
            "markdown_file", "extracted_text", "input_tokens",
            "output_tokens", "cost", "created_at",
            "project_connections", "trend_signal", "dossier_file",
            "novelty_score", "new_topics", "novelty_reason",
        ]

        # Only include columns that are present in data
        present = [(c, data[c]) for c in columns if c in data]
        col_names = [c for c, _ in present]
        values = [v for _, v in present]

        if data.get("url_hash"):
            # Upsert: insert or replace on url_hash conflict
            placeholders = ", ".join(["?"] * len(col_names))
            updates = ", ".join(
                f"{c} = excluded.{c}" for c in col_names if c != "url_hash"
            )
            sql = (
                f"INSERT INTO items ({', '.join(col_names)}) "
                f"VALUES ({placeholders}) "
                f"ON CONFLICT(url_hash) DO UPDATE SET {updates}"
            )
        else:
            placeholders = ", ".join(["?"] * len(col_names))
            sql = (
                f"INSERT INTO items ({', '.join(col_names)}) "
                f"VALUES ({placeholders})"
            )

        cursor = self._conn.execute(sql, values)
        self._conn.commit()

        # lastrowid is unreliable after ON CONFLICT UPDATE — query the real ID
        if data.get("url_hash") and (cursor.lastrowid == 0 or cursor.lastrowid is None):
            row = self._conn.execute(
                "SELECT id FROM items WHERE url_hash = ?", (data["url_hash"],)
            ).fetchone()
            return row[0] if row else 0
        return cursor.lastrowid

    def is_processed(self, url: str) -> bool:
        """Check if a URL has already been processed (fast index lookup)."""
        if not url:
            return False
        h = _url_hash(url)
        row = self._conn.execute(
            "SELECT 1 FROM items WHERE url_hash = ?", (h,)
        ).fetchone()
        return row is not None

    def search(self, query: str, limit: int = 20) -> list[dict]:
        """Full-text search across title, summary, tags, takeaways.

        Sanitizes the query to avoid FTS5 syntax errors.
        """
        if not query or not query.strip():
            return []

        # Sanitize: strip FTS5 operators, wrap each word in double quotes
        words = re.findall(r"[\w]+", query)
        if not words:
            return []
        fts_query = " ".join(f'"{w}"' for w in words)

        sql = """
            SELECT items.*, rank
            FROM items_fts
            JOIN items ON items.id = items_fts.rowid
            WHERE items_fts MATCH ?
            ORDER BY rank
            LIMIT ?
        """
        rows = self._conn.execute(sql, (fts_query, limit)).fetchall()
        return [self._row_to_dict(r) for r in rows]

    def list_items(
        self,
        min_score: int | None = None,
        priority: str | None = None,
        domain: str | None = None,
        since: str | None = None,
        until: str | None = None,
        limit: int = 50,
    ) -> list[dict]:
        """List items with optional filters.

        Args:
            min_score: Minimum relevance score (1-10).
            priority: Exact priority match (e.g. "must-read").
            domain: Domain substring match in relevance_domains.
            since: ISO date string, items created on or after.
            until: ISO date string, items created before.
            limit: Max results.
        """
        clauses = []
        params: list = []

        if min_score is not None:
            clauses.append("relevance_score >= ?")
            params.append(min_score)
        if priority is not None:
            clauses.append("relevance_priority = ?")
            params.append(priority)
        if domain is not None:
            clauses.append("relevance_domains LIKE ?")
            params.append(f"%{domain}%")
        if since is not None:
            clauses.append("created_at >= ?")
            params.append(since)
        if until is not None:
            clauses.append("created_at < ?")
            params.append(until)

        where = " AND ".join(clauses) if clauses else "1=1"
        sql = f"""
            SELECT * FROM items
            WHERE {where}
            ORDER BY created_at DESC
            LIMIT ?
        """
        params.append(limit)
        rows = self._conn.execute(sql, params).fetchall()
        return [self._row_to_dict(r) for r in rows]

    def count(self) -> int:
        """Total number of items in the database."""
        row = self._conn.execute("SELECT COUNT(*) FROM items").fetchone()
        return row[0]

    def get_by_id(self, item_id: int) -> dict | None:
        """Retrieve a single item by its ID."""
        row = self._conn.execute(
            "SELECT * FROM items WHERE id = ?", (item_id,)
        ).fetchone()
        return self._row_to_dict(row) if row else None

    def delete_item(self, item_id: int) -> bool:
        """Delete an item by ID. Returns True if a row was deleted."""
        cursor = self._conn.execute(
            "DELETE FROM items WHERE id = ?", (item_id,)
        )
        self._conn.commit()
        return cursor.rowcount > 0

    # ------------------------------------------------------------------
    # Topic suggestions
    # ------------------------------------------------------------------

    def get_all_tags(self) -> dict[str, int]:
        """Return a dict of tag → count across all items."""
        rows = self._conn.execute("SELECT tags FROM items").fetchall()
        tag_counts: dict[str, int] = {}
        for row in rows:
            raw = row["tags"]
            if isinstance(raw, str):
                try:
                    tags = json.loads(raw)
                except (json.JSONDecodeError, TypeError):
                    tags = []
            else:
                tags = raw if isinstance(raw, list) else []
            for tag in tags:
                t = tag.strip().lower()
                if t:
                    tag_counts[t] = tag_counts.get(t, 0) + 1
        return tag_counts

    def upsert_topic_suggestion(self, topic: str, item_id: int) -> None:
        """Insert or update a topic suggestion. Auto-promotes at count >= 2."""
        topic = topic.strip()
        if not topic:
            return

        existing = self._conn.execute(
            "SELECT id, item_count, item_ids, status FROM topic_suggestions WHERE topic = ?",
            (topic,),
        ).fetchone()

        if existing is None:
            self._conn.execute(
                "INSERT INTO topic_suggestions (topic, item_ids) VALUES (?, ?)",
                (topic, json.dumps([item_id])),
            )
        else:
            # Don't double-count same item
            try:
                ids = json.loads(existing["item_ids"])
            except (json.JSONDecodeError, TypeError):
                ids = []
            if item_id in ids:
                return
            ids.append(item_id)
            new_count = existing["item_count"] + 1
            # Auto-promote emerging → suggested at 2+ items
            new_status = existing["status"]
            if new_status == "emerging" and new_count >= 2:
                new_status = "suggested"
            self._conn.execute(
                "UPDATE topic_suggestions SET item_count = ?, item_ids = ?, "
                "last_seen = datetime('now'), status = ? WHERE id = ?",
                (new_count, json.dumps(ids), new_status, existing["id"]),
            )
        self._conn.commit()

    def list_topic_suggestions(
        self, status: str | None = None, limit: int = 20,
    ) -> list[dict]:
        """List topic suggestions with optional status filter."""
        if status:
            rows = self._conn.execute(
                "SELECT * FROM topic_suggestions WHERE status = ? "
                "ORDER BY item_count DESC, last_seen DESC LIMIT ?",
                (status, limit),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM topic_suggestions "
                "ORDER BY item_count DESC, last_seen DESC LIMIT ?",
                (limit,),
            ).fetchall()
        results = []
        for row in rows:
            d = dict(row)
            try:
                d["item_ids"] = json.loads(d.get("item_ids", "[]"))
            except (json.JSONDecodeError, TypeError):
                d["item_ids"] = []
            results.append(d)
        return results

    def get_topic_suggestion(self, topic: str) -> dict | None:
        """Get a single topic suggestion by name."""
        row = self._conn.execute(
            "SELECT * FROM topic_suggestions WHERE topic = ?", (topic,),
        ).fetchone()
        if not row:
            return None
        d = dict(row)
        try:
            d["item_ids"] = json.loads(d.get("item_ids", "[]"))
        except (json.JSONDecodeError, TypeError):
            d["item_ids"] = []
        return d

    def update_topic_status(self, topic: str, status: str) -> bool:
        """Update a topic suggestion's status. Returns True if found."""
        cursor = self._conn.execute(
            "UPDATE topic_suggestions SET status = ? WHERE topic = ?",
            (status, topic),
        )
        self._conn.commit()
        return cursor.rowcount > 0

    def import_markdown_dir(self, output_dir: str | Path) -> int:
        """Rebuild database from existing output/*.md files.

        Returns the number of items imported.
        """
        output_dir = Path(output_dir)
        if not output_dir.exists():
            return 0

        count = 0
        for md_file in sorted(output_dir.glob("*.md")):
            if md_file.name == "index.md":
                continue
            item = self._parse_markdown_file(md_file)
            if item:
                item["markdown_file"] = md_file.name
                self.save_item(item)
                count += 1
        return count

    @staticmethod
    def _parse_markdown_file(filepath: Path) -> dict | None:
        """Parse an output markdown file into a dict suitable for save_item.

        Handles both formats: with and without relevance scoring.
        """
        try:
            text = filepath.read_text(encoding="utf-8")
        except Exception:
            return None

        item: dict = {}

        # Title: first line starting with "# "
        title_match = re.search(r"^# (.+)$", text, re.MULTILINE)
        item["title"] = title_match.group(1).strip() if title_match else ""

        # Source
        source_match = re.search(r"\*\*Source:\*\*\s*(.+)$", text, re.MULTILINE)
        if source_match:
            source = source_match.group(1).strip()
            if source.startswith("http"):
                item["url"] = source

        # Content type
        type_match = re.search(r"\*\*Type:\*\*\s*(.+)$", text, re.MULTILINE)
        if type_match:
            item["content_type"] = type_match.group(1).strip().split(" (")[0]

        # Date
        date_match = re.search(r"\*\*Date Processed:\*\*\s*(.+)$", text, re.MULTILINE)
        if date_match:
            item["created_at"] = date_match.group(1).strip()

        # Relevance (optional)
        rel_match = re.search(
            r"\*\*Relevance:\*\*\s*(\d+)/10\s*\|\s*\*\*Priority:\*\*\s*(\S+)",
            text,
        )
        if rel_match:
            item["relevance_score"] = int(rel_match.group(1))
            item["relevance_priority"] = rel_match.group(2)

        why_match = re.search(r"\*\*Why:\*\*\s*(.+)$", text, re.MULTILINE)
        if why_match:
            item["relevance_reason"] = why_match.group(1).strip()

        domains_match = re.search(r"\*\*Domains:\*\*\s*(.+)$", text, re.MULTILINE)
        if domains_match:
            domains_str = domains_match.group(1).strip()
            item["relevance_domains"] = [
                d.strip() for d in domains_str.split(",") if d.strip()
            ]

        # Summary section (lookahead matches next heading or end-of-string)
        summary_match = re.search(
            r"## Summary\s*\n\s*\n(.+?)(?=\n## |\Z)", text, re.DOTALL
        )
        if summary_match:
            item["summary"] = summary_match.group(1).strip()

        # Key Takeaways
        takeaways_match = re.search(
            r"## Key Takeaways\s*\n\s*\n(.+?)(?=\n## |\Z)", text, re.DOTALL
        )
        if takeaways_match:
            raw_takeaways = takeaways_match.group(1).strip()
            item["takeaways"] = [
                line.strip().removeprefix("- ").strip()
                for line in raw_takeaways.split("\n")
                if line.strip().startswith("-")
            ]

        # Tags
        tags_match = re.search(r"## Tags\s*\n\s*\n(.+?)(?=\n## |\Z)", text, re.DOTALL)
        if tags_match:
            raw_tags = tags_match.group(1).strip()
            item["tags"] = [t.strip() for t in raw_tags.split() if t.startswith("#")]

        # Return None for junk files with no meaningful content
        if not item.get("title") and not item.get("url") and not item.get("summary"):
            return None

        return item

    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> dict:
        """Convert a sqlite3.Row to a plain dict, deserializing JSON fields."""
        d = dict(row)
        for field in ("takeaways", "tags", "relevance_domains", "project_connections", "new_topics"):
            val = d.get(field)
            if isinstance(val, str):
                try:
                    parsed = json.loads(val)
                    if isinstance(parsed, list):
                        d[field] = parsed
                    else:
                        d[field] = []
                except (json.JSONDecodeError, TypeError):
                    d[field] = []
        # Remove FTS rank column if present
        d.pop("rank", None)
        return d
