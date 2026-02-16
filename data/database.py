"""SQLite + FTS5 database for searchable digest history.

Stores every processed item with full-text search over titles, summaries,
tags, and takeaways. Replaces manual browsing of output/ markdown files.
"""
import json
import logging
import re
import sqlite3
from pathlib import Path

from config import DB_PATH
from ingest.url_utils import clean_url as _clean_url, url_hash as _url_hash

logger = logging.getLogger(__name__)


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


class DigestDatabase:
    """SQLite database with FTS5 full-text search for digest items."""

    def __init__(self, db_path: str | Path = DB_PATH):
        self._db_path = Path(db_path)
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(
            str(self._db_path), check_same_thread=False, cached_statements=0,
        )
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA foreign_keys = ON")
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

        # --- Agent 2 tables ---
        self._conn.executescript("""
            CREATE TABLE IF NOT EXISTS agent_suggestions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                digest_item_id INTEGER NOT NULL,
                suggestion_type TEXT NOT NULL,
                domain TEXT NOT NULL,
                title TEXT NOT NULL,
                description TEXT NOT NULL,
                proposed_content TEXT,
                target_path TEXT,
                evidence TEXT NOT NULL DEFAULT '',
                confidence TEXT NOT NULL DEFAULT 'medium',
                status TEXT NOT NULL DEFAULT 'pending',
                user_reason TEXT,
                user_instructions TEXT DEFAULT '',
                input_tokens INTEGER DEFAULT 0,
                output_tokens INTEGER DEFAULT 0,
                cost_usd REAL DEFAULT 0.0,
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                decided_at TEXT,
                executed_at TEXT,
                FOREIGN KEY (digest_item_id) REFERENCES items(id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_agent_suggestions_status ON agent_suggestions(status);
            CREATE INDEX IF NOT EXISTS idx_agent_suggestions_domain ON agent_suggestions(domain);
            CREATE INDEX IF NOT EXISTS idx_agent_suggestions_item ON agent_suggestions(digest_item_id);

            CREATE TABLE IF NOT EXISTS agent_outcomes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                suggestion_id INTEGER NOT NULL,
                outcome TEXT NOT NULL,
                user_reason TEXT,
                suggestion_type TEXT NOT NULL,
                domain TEXT NOT NULL,
                confidence TEXT NOT NULL,
                suggestion_title TEXT DEFAULT '',
                source_item_title TEXT DEFAULT '',
                target_path TEXT DEFAULT '',
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                FOREIGN KEY (suggestion_id) REFERENCES agent_suggestions(id)
            );

            -- Migration: add user_instructions column if missing (for existing DBs)
            -- Wrapped in executescript, errors ignored by the try/except below
        """)

        # Idempotent migration for user_instructions column
        try:
            self._conn.execute(
                "ALTER TABLE agent_suggestions ADD COLUMN user_instructions TEXT DEFAULT ''"
            )
        except sqlite3.OperationalError:
            pass  # column already exists

        self._conn.executescript("""
            CREATE TABLE IF NOT EXISTS agent_preference_profile (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                acceptance_stats TEXT NOT NULL DEFAULT '{}',
                domain_stats TEXT NOT NULL DEFAULT '{}',
                patterns TEXT NOT NULL DEFAULT '{}',
                total_outcomes INTEGER DEFAULT 0,
                last_outcome_at TEXT,
                computed_at TEXT NOT NULL DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS agent_curated_insights (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                insights TEXT NOT NULL DEFAULT '[]',
                outcome_count_at_generation INTEGER NOT NULL DEFAULT 0,
                patterns_hash TEXT NOT NULL DEFAULT '',
                generation_cost_usd REAL DEFAULT 0.0,
                input_tokens INTEGER DEFAULT 0,
                output_tokens INTEGER DEFAULT 0,
                generated_at TEXT NOT NULL DEFAULT (datetime('now'))
            );
        """)

        # --- Chat tables ---
        self._conn.executescript("""
            CREATE TABLE IF NOT EXISTS chat_conversations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL DEFAULT '',
                model TEXT NOT NULL DEFAULT 'haiku',
                metadata TEXT DEFAULT '{}',
                summary TEXT,
                message_count INTEGER DEFAULT 0,
                created_at TEXT DEFAULT (datetime('now')),
                updated_at TEXT DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS chat_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id INTEGER NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                sources_used TEXT DEFAULT '[]',
                model_used TEXT DEFAULT '',
                cost_usd REAL DEFAULT 0.0,
                input_tokens INTEGER DEFAULT 0,
                output_tokens INTEGER DEFAULT 0,
                created_at TEXT DEFAULT (datetime('now')),
                FOREIGN KEY (conversation_id) REFERENCES chat_conversations(id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_chat_messages_conv
                ON chat_messages(conversation_id);

            CREATE TABLE IF NOT EXISTS episodic_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                type TEXT NOT NULL,
                topic TEXT NOT NULL,
                domain TEXT DEFAULT '',
                outcome TEXT DEFAULT '',
                context TEXT DEFAULT '',
                confidence REAL DEFAULT 1.0,
                source_type TEXT DEFAULT '',
                source_id INTEGER DEFAULT 0,
                superseded_by INTEGER,
                created_at TEXT DEFAULT (datetime('now'))
            );
        """)

        # FTS5 for episodic events
        try:
            self._conn.executescript("""
                CREATE VIRTUAL TABLE IF NOT EXISTS episodic_events_fts USING fts5(
                    topic, outcome, context,
                    content='episodic_events', content_rowid='id'
                );

                CREATE TRIGGER IF NOT EXISTS episodic_ai AFTER INSERT ON episodic_events BEGIN
                    INSERT INTO episodic_events_fts(rowid, topic, outcome, context)
                    VALUES (new.id, new.topic, new.outcome, new.context);
                END;

                CREATE TRIGGER IF NOT EXISTS episodic_ad AFTER DELETE ON episodic_events BEGIN
                    INSERT INTO episodic_events_fts(episodic_events_fts, rowid, topic, outcome, context)
                    VALUES ('delete', old.id, old.topic, old.outcome, old.context);
                END;

                CREATE TRIGGER IF NOT EXISTS episodic_au AFTER UPDATE ON episodic_events BEGIN
                    INSERT INTO episodic_events_fts(episodic_events_fts, rowid, topic, outcome, context)
                    VALUES ('delete', old.id, old.topic, old.outcome, old.context);
                    INSERT INTO episodic_events_fts(rowid, topic, outcome, context)
                    VALUES (new.id, new.topic, new.outcome, new.context);
                END;
            """)
        except sqlite3.OperationalError as e:
            logger.warning("FTS5 init (episodic_events): %s", e)

        # FTS5 for conversation summaries (searches title + summary text)
        try:
            self._conn.executescript("""
                CREATE VIRTUAL TABLE IF NOT EXISTS chat_conversations_fts USING fts5(
                    title, summary,
                    content='chat_conversations', content_rowid='id'
                );

                CREATE TRIGGER IF NOT EXISTS chat_conv_ai AFTER INSERT ON chat_conversations BEGIN
                    INSERT INTO chat_conversations_fts(rowid, title, summary)
                    VALUES (new.id, COALESCE(new.title, ''),
                            COALESCE(json_extract(new.summary, '$.summary_text'), '') || ' ' ||
                            COALESCE(json_extract(new.summary, '$.topics_discussed'), ''));
                END;

                CREATE TRIGGER IF NOT EXISTS chat_conv_au AFTER UPDATE ON chat_conversations BEGIN
                    INSERT INTO chat_conversations_fts(chat_conversations_fts, rowid, title, summary)
                    VALUES ('delete', old.id, COALESCE(old.title, ''),
                            COALESCE(json_extract(old.summary, '$.summary_text'), '') || ' ' ||
                            COALESCE(json_extract(old.summary, '$.topics_discussed'), ''));
                    INSERT INTO chat_conversations_fts(rowid, title, summary)
                    VALUES (new.id, COALESCE(new.title, ''),
                            COALESCE(json_extract(new.summary, '$.summary_text'), '') || ' ' ||
                            COALESCE(json_extract(new.summary, '$.topics_discussed'), ''));
                END;

                CREATE TRIGGER IF NOT EXISTS chat_conv_ad AFTER DELETE ON chat_conversations BEGIN
                    INSERT INTO chat_conversations_fts(chat_conversations_fts, rowid, title, summary)
                    VALUES ('delete', old.id, old.title, COALESCE(old.summary, ''));
                END;
            """)
        except sqlite3.OperationalError as e:
            logger.warning("FTS5 init (chat_conversations): %s", e)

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
    # Domain metrics
    # ------------------------------------------------------------------

    def get_domain_metrics(self) -> list[dict]:
        """Per-domain computed metrics: item count, avg score, recent activity."""
        rows = self._conn.execute("""
            SELECT
                d.value AS domain,
                COUNT(DISTINCT i.id) AS item_count,
                ROUND(AVG(i.relevance_score), 1) AS avg_score,
                MAX(i.created_at) AS last_item_at
            FROM items i, json_each(i.relevance_domains) d
            WHERE i.relevance_domains IS NOT NULL
              AND i.relevance_domains != '[]'
            GROUP BY d.value
            ORDER BY item_count DESC
        """).fetchall()
        return [dict(r) for r in rows]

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

    # ------------------------------------------------------------------
    # Agent 2: Suggestions
    # ------------------------------------------------------------------

    def save_suggestion(self, suggestion: dict) -> int:
        """Insert an agent suggestion. Returns the row ID."""
        cols = [
            "digest_item_id", "suggestion_type", "domain", "title",
            "description", "proposed_content", "target_path", "evidence",
            "confidence", "status", "user_instructions",
            "input_tokens", "output_tokens", "cost_usd",
        ]
        present = [(c, suggestion[c]) for c in cols if c in suggestion]
        col_names = [c for c, _ in present]
        values = [v for _, v in present]
        placeholders = ", ".join(["?"] * len(col_names))
        sql = f"INSERT INTO agent_suggestions ({', '.join(col_names)}) VALUES ({placeholders})"
        cursor = self._conn.execute(sql, values)
        self._conn.commit()
        return cursor.lastrowid

    def list_suggestions(
        self,
        status: str | None = None,
        domain: str | None = None,
        limit: int = 50,
    ) -> list[dict]:
        """List agent suggestions with optional filters."""
        clauses: list[str] = []
        params: list = []
        if status:
            clauses.append("s.status = ?")
            params.append(status)
        if domain:
            clauses.append("s.domain = ?")
            params.append(domain)
        where = " AND ".join(clauses) if clauses else "1=1"
        sql = f"""
            SELECT s.*, i.title AS source_title, i.url AS source_url,
                   i.relevance_score AS source_score
            FROM agent_suggestions s
            JOIN items i ON s.digest_item_id = i.id
            WHERE {where}
            ORDER BY s.created_at DESC
            LIMIT ?
        """
        params.append(limit)
        rows = self._conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]

    def get_suggestion(self, suggestion_id: int) -> dict | None:
        """Get a single agent suggestion by ID, joined with source item."""
        row = self._conn.execute(
            """SELECT s.*, i.title AS source_title, i.url AS source_url,
                      i.relevance_score AS source_score
               FROM agent_suggestions s
               JOIN items i ON s.digest_item_id = i.id
               WHERE s.id = ?""",
            (suggestion_id,),
        ).fetchone()
        return dict(row) if row else None

    def update_suggestion_status(
        self,
        suggestion_id: int,
        status: str,
        user_reason: str | None = None,
        edited_content: str | None = None,
    ) -> bool:
        """Update a suggestion's status. Returns True if found."""
        updates = ["status = ?"]
        params: list = [status]

        if status in ("approved", "rejected"):
            updates.append("decided_at = datetime('now')")
        if status == "executed":
            updates.append("executed_at = datetime('now')")
        if user_reason is not None:
            updates.append("user_reason = ?")
            params.append(user_reason)
        if edited_content is not None:
            updates.append("proposed_content = ?")
            params.append(edited_content)

        params.append(suggestion_id)
        sql = f"UPDATE agent_suggestions SET {', '.join(updates)} WHERE id = ?"
        cursor = self._conn.execute(sql, params)
        self._conn.commit()
        return cursor.rowcount > 0

    def get_pending_suggestion_for_item(self, item_id: int) -> dict | None:
        """Return a pending suggestion for a given item, or None."""
        row = self._conn.execute(
            """SELECT s.*, i.title AS source_title, i.url AS source_url,
                      i.relevance_score AS source_score
               FROM agent_suggestions s
               JOIN items i ON s.digest_item_id = i.id
               WHERE s.digest_item_id = ? AND s.status = 'pending'
               ORDER BY s.created_at DESC LIMIT 1""",
            (item_id,),
        ).fetchone()
        return dict(row) if row else None

    def get_unprocessed_items(self, min_score: int = 6, limit: int = 20) -> list[dict]:
        """Find high-score items not yet processed by Agent 2."""
        sql = """
            SELECT i.* FROM items i
            LEFT JOIN agent_suggestions s ON i.id = s.digest_item_id
            WHERE s.id IS NULL
              AND i.relevance_score >= ?
            ORDER BY i.created_at DESC
            LIMIT ?
        """
        rows = self._conn.execute(sql, (min_score, limit)).fetchall()
        return [self._row_to_dict(r) for r in rows]

    # ------------------------------------------------------------------
    # Agent 2: Outcomes & Preference Profile
    # ------------------------------------------------------------------

    def save_outcome(self, outcome: dict) -> int:
        """Record an approve/reject outcome. Returns the row ID."""
        cols = [
            "suggestion_id", "outcome", "user_reason",
            "suggestion_type", "domain", "confidence",
            "suggestion_title", "source_item_title", "target_path",
        ]
        present = [(c, outcome[c]) for c in cols if c in outcome]
        col_names = [c for c, _ in present]
        values = [v for _, v in present]
        placeholders = ", ".join(["?"] * len(col_names))
        sql = f"INSERT INTO agent_outcomes ({', '.join(col_names)}) VALUES ({placeholders})"
        cursor = self._conn.execute(sql, values)
        self._conn.commit()
        return cursor.lastrowid

    def list_outcomes(self, limit: int = 50) -> list[dict]:
        """List recent outcomes for history view."""
        rows = self._conn.execute(
            "SELECT * FROM agent_outcomes ORDER BY created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]

    def get_recent_outcomes_for_prompt(self, limit: int = 10) -> list[dict]:
        """Get recent outcomes with context for feeding into the agent prompt.

        Returns compact records: outcome, type, domain, suggestion title,
        source item title, user reason, and target path.
        """
        rows = self._conn.execute(
            """SELECT outcome, suggestion_type, domain, suggestion_title,
                      source_item_title, user_reason, target_path, created_at
               FROM agent_outcomes
               ORDER BY created_at DESC LIMIT ?""",
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]

    def search_outcomes(
        self,
        suggestion_type: str | None = None,
        domain: str | None = None,
        outcome: str | None = None,
        limit: int = 20,
    ) -> list[dict]:
        """Search past outcomes by type, domain, or result."""
        clauses: list[str] = []
        params: list = []
        if suggestion_type:
            clauses.append("suggestion_type = ?")
            params.append(suggestion_type)
        if domain:
            clauses.append("domain = ?")
            params.append(domain)
        if outcome:
            clauses.append("outcome = ?")
            params.append(outcome)
        where = " AND ".join(clauses) if clauses else "1=1"
        sql = f"""SELECT * FROM agent_outcomes WHERE {where}
                  ORDER BY created_at DESC LIMIT ?"""
        params.append(limit)
        rows = self._conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]

    def get_preference_profile(self) -> dict | None:
        """Get the computed preference profile (single row)."""
        row = self._conn.execute(
            "SELECT * FROM agent_preference_profile WHERE id = 1"
        ).fetchone()
        if not row:
            return None
        d = dict(row)
        for field in ("acceptance_stats", "domain_stats", "patterns"):
            val = d.get(field)
            if isinstance(val, str):
                try:
                    d[field] = json.loads(val)
                except (json.JSONDecodeError, TypeError):
                    d[field] = {}
        return d

    def update_preference_profile(
        self,
        acceptance_stats: dict,
        domain_stats: dict,
        patterns: dict,
        total_outcomes: int,
    ) -> None:
        """Upsert the preference profile (single row, id=1)."""
        self._conn.execute(
            """INSERT INTO agent_preference_profile
                   (id, acceptance_stats, domain_stats, patterns, total_outcomes,
                    last_outcome_at, computed_at)
               VALUES (1, ?, ?, ?, ?, datetime('now'), datetime('now'))
               ON CONFLICT(id) DO UPDATE SET
                   acceptance_stats = excluded.acceptance_stats,
                   domain_stats = excluded.domain_stats,
                   patterns = excluded.patterns,
                   total_outcomes = excluded.total_outcomes,
                   last_outcome_at = excluded.last_outcome_at,
                   computed_at = excluded.computed_at""",
            (json.dumps(acceptance_stats), json.dumps(domain_stats),
             json.dumps(patterns), total_outcomes),
        )
        self._conn.commit()

    # ------------------------------------------------------------------
    # Agent 2: Curated Insights (Layer 3)
    # ------------------------------------------------------------------

    def get_curated_insights(self) -> dict | None:
        """Get the current curated insights (single row).

        Returns dict with 'insights' (list of dicts), metadata fields,
        or None if no insights have been generated yet.
        """
        row = self._conn.execute(
            "SELECT * FROM agent_curated_insights WHERE id = 1"
        ).fetchone()
        if not row:
            return None
        d = dict(row)
        val = d.get("insights")
        if isinstance(val, str):
            try:
                d["insights"] = json.loads(val)
            except (json.JSONDecodeError, TypeError):
                d["insights"] = []
        return d

    def save_curated_insights(
        self,
        insights: list[dict],
        outcome_count: int,
        patterns_hash: str,
        cost_usd: float = 0.0,
        input_tokens: int = 0,
        output_tokens: int = 0,
    ) -> None:
        """Upsert curated insights (single row, id=1)."""
        self._conn.execute(
            """INSERT INTO agent_curated_insights
                   (id, insights, outcome_count_at_generation, patterns_hash,
                    generation_cost_usd, input_tokens, output_tokens,
                    generated_at)
               VALUES (1, ?, ?, ?, ?, ?, ?, datetime('now'))
               ON CONFLICT(id) DO UPDATE SET
                   insights = excluded.insights,
                   outcome_count_at_generation = excluded.outcome_count_at_generation,
                   patterns_hash = excluded.patterns_hash,
                   generation_cost_usd = excluded.generation_cost_usd,
                   input_tokens = excluded.input_tokens,
                   output_tokens = excluded.output_tokens,
                   generated_at = excluded.generated_at""",
            (json.dumps(insights), outcome_count, patterns_hash,
             cost_usd, input_tokens, output_tokens),
        )
        self._conn.commit()

    def get_insights_generation_state(self) -> dict | None:
        """Lightweight check: returns only generation metadata (no JSON parsing).

        Returns dict with 'outcome_count_at_generation' and 'patterns_hash',
        or None if no insights exist.
        """
        row = self._conn.execute(
            "SELECT outcome_count_at_generation, patterns_hash "
            "FROM agent_curated_insights WHERE id = 1"
        ).fetchone()
        return dict(row) if row else None

    # ------------------------------------------------------------------
    # Chat: Conversations (Layer 1)
    # ------------------------------------------------------------------

    def create_conversation(self, title: str, model: str = "haiku") -> int:
        """Create a new chat conversation. Returns the conversation id."""
        cursor = self._conn.execute(
            """INSERT INTO chat_conversations (title, model)
               VALUES (?, ?)""",
            (title[:80], model),
        )
        self._conn.commit()
        return cursor.lastrowid

    def get_conversation(self, conversation_id: int) -> dict | None:
        """Get a single conversation by ID."""
        row = self._conn.execute(
            "SELECT * FROM chat_conversations WHERE id = ?",
            (conversation_id,),
        ).fetchone()
        if not row:
            return None
        d = dict(row)
        # Parse JSON fields
        for field in ("metadata",):
            val = d.get(field)
            if isinstance(val, str):
                try:
                    d[field] = json.loads(val)
                except (json.JSONDecodeError, TypeError):
                    d[field] = {}
        if d.get("summary") and isinstance(d["summary"], str):
            try:
                d["summary"] = json.loads(d["summary"])
            except (json.JSONDecodeError, TypeError):
                pass
        return d

    def list_conversations(self, limit: int = 50) -> list[dict]:
        """List conversations newest first."""
        rows = self._conn.execute(
            "SELECT * FROM chat_conversations ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        results = []
        for row in rows:
            d = dict(row)
            for field in ("metadata",):
                val = d.get(field)
                if isinstance(val, str):
                    try:
                        d[field] = json.loads(val)
                    except (json.JSONDecodeError, TypeError):
                        d[field] = {}
            if d.get("summary") and isinstance(d["summary"], str):
                try:
                    d["summary"] = json.loads(d["summary"])
                except (json.JSONDecodeError, TypeError):
                    pass
            results.append(d)
        return results

    def update_conversation(self, conversation_id: int, **fields) -> bool:
        """Update conversation fields (summary, metadata, title, model).

        JSON-serializes dict values before storing.
        """
        allowed = {"title", "model", "metadata", "summary"}
        updates = []
        params: list = []
        for key, val in fields.items():
            if key not in allowed:
                continue
            if isinstance(val, (dict, list)):
                val = json.dumps(val)
            updates.append(f"{key} = ?")
            params.append(val)
        if not updates:
            return False
        updates.append("updated_at = datetime('now')")
        params.append(conversation_id)
        sql = f"UPDATE chat_conversations SET {', '.join(updates)} WHERE id = ?"
        cursor = self._conn.execute(sql, params)
        self._conn.commit()
        return cursor.rowcount > 0

    def delete_conversation(self, conversation_id: int) -> bool:
        """Delete a conversation and its messages. Returns True if found."""
        self._conn.execute(
            "DELETE FROM chat_messages WHERE conversation_id = ?",
            (conversation_id,),
        )
        cursor = self._conn.execute(
            "DELETE FROM chat_conversations WHERE id = ?",
            (conversation_id,),
        )
        self._conn.commit()
        return cursor.rowcount > 0

    # ------------------------------------------------------------------
    # Chat: Messages (Layer 1)
    # ------------------------------------------------------------------

    def save_message(
        self,
        conversation_id: int,
        role: str,
        content: str,
        sources_used: list | None = None,
        model_used: str = "",
        cost_usd: float = 0.0,
        input_tokens: int = 0,
        output_tokens: int = 0,
    ) -> int:
        """Save a chat message and increment conversation message_count.

        Returns the message id.
        """
        sources_json = json.dumps(sources_used or [])
        cursor = self._conn.execute(
            """INSERT INTO chat_messages
                   (conversation_id, role, content, sources_used,
                    model_used, cost_usd, input_tokens, output_tokens)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (conversation_id, role, content, sources_json,
             model_used, cost_usd, input_tokens, output_tokens),
        )
        self._conn.execute(
            """UPDATE chat_conversations
               SET message_count = message_count + 1, updated_at = datetime('now')
               WHERE id = ?""",
            (conversation_id,),
        )
        self._conn.commit()
        return cursor.lastrowid

    def delete_message(self, message_id: int) -> bool:
        """Delete a single chat message and decrement the conversation's message_count."""
        row = self._conn.execute(
            "SELECT conversation_id FROM chat_messages WHERE id = ?", (message_id,),
        ).fetchone()
        if not row:
            return False
        self._conn.execute("DELETE FROM chat_messages WHERE id = ?", (message_id,))
        self._conn.execute(
            """UPDATE chat_conversations
               SET message_count = MAX(message_count - 1, 0), updated_at = datetime('now')
               WHERE id = ?""",
            (row["conversation_id"],),
        )
        self._conn.commit()
        return True

    def get_conversation_messages(
        self, conversation_id: int, limit: int = 20,
    ) -> list[dict]:
        """Get the most recent messages for a conversation (chronological).

        Returns up to `limit` messages, ordered oldest-first.
        """
        rows = self._conn.execute(
            """SELECT * FROM chat_messages
               WHERE conversation_id = ?
               ORDER BY id DESC
               LIMIT ?""",
            (conversation_id, limit),
        ).fetchall()
        results = []
        for row in reversed(rows):  # reverse to chronological (oldest first)
            d = dict(row)
            val = d.get("sources_used")
            if isinstance(val, str):
                try:
                    d["sources_used"] = json.loads(val)
                except (json.JSONDecodeError, TypeError):
                    d["sources_used"] = []
            results.append(d)
        return results

    # ------------------------------------------------------------------
    # Chat: Episodic Events (Layer 2)
    # ------------------------------------------------------------------

    def save_episodic_event(self, event: dict) -> int:
        """Insert an episodic event. Returns the row ID."""
        cols = [
            "type", "topic", "domain", "outcome", "context",
            "confidence", "source_type", "source_id",
        ]
        present = [(c, event[c]) for c in cols if c in event]
        col_names = [c for c, _ in present]
        values = [v for _, v in present]
        placeholders = ", ".join(["?"] * len(col_names))
        sql = f"INSERT INTO episodic_events ({', '.join(col_names)}) VALUES ({placeholders})"
        cursor = self._conn.execute(sql, values)
        self._conn.commit()
        return cursor.lastrowid

    def search_episodic_events(self, query: str, limit: int = 10) -> list[dict]:
        """Full-text search over episodic events."""
        if not query or not query.strip():
            return []
        words = re.findall(r"[\w]+", query)
        if not words:
            return []
        fts_query = " ".join(f'"{w}"' for w in words)
        sql = """
            SELECT e.*, rank
            FROM episodic_events_fts
            JOIN episodic_events e ON e.id = episodic_events_fts.rowid
            WHERE episodic_events_fts MATCH ?
              AND e.superseded_by IS NULL
            ORDER BY rank
            LIMIT ?
        """
        rows = self._conn.execute(sql, (fts_query, limit)).fetchall()
        results = []
        for row in rows:
            d = dict(row)
            d.pop("rank", None)
            results.append(d)
        return results

    def list_episodic_events(
        self,
        event_type: str | None = None,
        domain: str | None = None,
        limit: int = 50,
    ) -> list[dict]:
        """List episodic events with optional filters."""
        clauses: list[str] = []
        params: list = []
        if event_type:
            clauses.append("type = ?")
            params.append(event_type)
        if domain:
            clauses.append("domain = ?")
            params.append(domain)
        clauses.append("superseded_by IS NULL")
        where = " AND ".join(clauses)
        sql = f"""SELECT * FROM episodic_events
                  WHERE {where}
                  ORDER BY created_at DESC LIMIT ?"""
        params.append(limit)
        rows = self._conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]

    def delete_episodic_event(self, event_id: int) -> bool:
        """Delete an episodic event. Returns True if found."""
        cursor = self._conn.execute(
            "DELETE FROM episodic_events WHERE id = ?", (event_id,),
        )
        self._conn.commit()
        return cursor.rowcount > 0

    def supersede_episodic_event(self, old_id: int, new_id: int) -> bool:
        """Mark an event as superseded by a newer one."""
        cursor = self._conn.execute(
            "UPDATE episodic_events SET superseded_by = ? WHERE id = ?",
            (new_id, old_id),
        )
        self._conn.commit()
        return cursor.rowcount > 0

    # ------------------------------------------------------------------
    # Chat: Conversation summary FTS search (Layer 2+3)
    # ------------------------------------------------------------------

    def search_conversation_summaries(self, query: str, limit: int = 3) -> list[dict]:
        """Search conversation summaries via FTS5 for cross-conversation recall."""
        if not query or not query.strip():
            return []
        words = re.findall(r"[\w]+", query)
        if not words:
            return []
        fts_query = " ".join(f'"{w}"' for w in words)
        sql = """
            SELECT c.id, c.title, c.summary, c.model, c.message_count,
                   c.created_at, c.updated_at, rank
            FROM chat_conversations_fts
            JOIN chat_conversations c ON c.id = chat_conversations_fts.rowid
            WHERE chat_conversations_fts MATCH ?
            ORDER BY rank
            LIMIT ?
        """
        rows = self._conn.execute(sql, (fts_query, limit)).fetchall()
        results = []
        for row in rows:
            d = dict(row)
            d.pop("rank", None)
            if d.get("summary") and isinstance(d["summary"], str):
                try:
                    d["summary"] = json.loads(d["summary"])
                except (json.JSONDecodeError, TypeError):
                    pass
            results.append(d)
        return results

    # ------------------------------------------------------------------
    # Chat: Stats
    # ------------------------------------------------------------------

    def get_chat_stats(self) -> dict:
        """Get chat statistics."""
        conv_count = self._conn.execute(
            "SELECT COUNT(*) FROM chat_conversations"
        ).fetchone()[0]
        msg_count = self._conn.execute(
            "SELECT COUNT(*) FROM chat_messages"
        ).fetchone()[0]
        cost_row = self._conn.execute(
            "SELECT COALESCE(SUM(cost_usd), 0), COALESCE(SUM(input_tokens), 0), "
            "COALESCE(SUM(output_tokens), 0) FROM chat_messages"
        ).fetchone()
        event_count = self._conn.execute(
            "SELECT COUNT(*) FROM episodic_events WHERE superseded_by IS NULL"
        ).fetchone()[0]
        return {
            "conversations": conv_count,
            "messages": msg_count,
            "total_cost": round(cost_row[0], 6),
            "total_input_tokens": cost_row[1],
            "total_output_tokens": cost_row[2],
            "active_events": event_count,
        }

    # ------------------------------------------------------------------
    # Existing: import_markdown_dir
    # ------------------------------------------------------------------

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
