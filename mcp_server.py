"""MCP server for ImportantDigest.

Exposes the digest database, profile system, and full pipeline as MCP tools
so Claude Code can search/query/process items directly via natural language.

Transport: stdio (subprocess, no network)
Run: python mcp_server.py
"""
from __future__ import annotations

import contextlib
import json
import sys
from datetime import datetime
from pathlib import Path

from mcp.server.fastmcp import FastMCP

from config import (
    DB_PATH, OUTPUT_DIR, PROFILE_JSON, SESSION_BUDGET_USD,
    DIGEST_LOG, ERROR_LOG, OPENAI_API_KEY,
)
from data.database import DigestDatabase
from ingest.input_scanner import collect_from_url
from main import (
    process_item, validate_extraction, generate_markdown,
    append_to_digest_log, append_to_error_log, slugify,
)
from summarize.summarizer import summarize_content
from summarize.cost_tracker import CostTracker
from profile.relevance_scorer import score_relevance

# ---------------------------------------------------------------------------
# MCP app
# ---------------------------------------------------------------------------

mcp = FastMCP("ImportantDigest")

# ---------------------------------------------------------------------------
# Shared state (lazy init)
# ---------------------------------------------------------------------------

_db: DigestDatabase | None = None
_pm = None  # ProfileManager or None


def _get_db() -> DigestDatabase:
    global _db
    if _db is None:
        _db = DigestDatabase(DB_PATH)
    return _db


def _get_profile_manager():
    global _pm
    if _pm is not None:
        return _pm
    if not PROFILE_JSON.exists():
        return None
    if not OPENAI_API_KEY:
        return None
    try:
        from profile.profile_manager import ProfileManager
        _pm = ProfileManager()
        return _pm
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Stdout suppression — critical for stdio MCP servers
# ---------------------------------------------------------------------------

@contextlib.contextmanager
def _suppress_stdout():
    """Redirect stdout to stderr so print() calls from imported modules
    don't corrupt the JSON-RPC stream."""
    old_stdout = sys.stdout
    sys.stdout = sys.stderr
    try:
        yield
    finally:
        sys.stdout = old_stdout


# ---------------------------------------------------------------------------
# Formatting helpers
# ---------------------------------------------------------------------------

def _format_item_line(item: dict) -> str:
    """Format a DB row as a compact text line for LLM consumption."""
    score = item.get("relevance_score", 0)
    priority = item.get("relevance_priority", "")
    novelty = item.get("novelty_score", 0)
    title = item.get("title", "Untitled") or "Untitled"
    url = item.get("url", "")
    item_id = item.get("id", "?")
    snippet = (item.get("summary") or "")[:120]
    if len(item.get("summary") or "") > 120:
        snippet += "..."

    score_part = f"[{score}/10 {priority}]"
    if novelty > 0:
        score_part += f" [novelty: {novelty}/10]"
    parts = [f"{score_part} {title}"]
    if url:
        parts.append(f"  URL: {url}")
    parts.append(f"  {snippet}")
    parts.append(f"  ID: {item_id}")
    return "\n".join(parts)


def _format_stats(db: DigestDatabase) -> str:
    """Format DB stats as readable text."""
    total = db.count()
    if total == 0:
        return "Database is empty (0 items)."

    row = db._conn.execute("""
        SELECT
            COUNT(*) as total,
            SUM(CASE WHEN relevance_score >= 8 THEN 1 ELSE 0 END) as must_reads,
            SUM(CASE WHEN relevance_score BETWEEN 5 AND 7 THEN 1 ELSE 0 END) as mid_score,
            SUM(CASE WHEN relevance_score BETWEEN 1 AND 4 THEN 1 ELSE 0 END) as low_score,
            SUM(CASE WHEN relevance_score = 0 THEN 1 ELSE 0 END) as unscored,
            ROUND(SUM(cost), 4) as total_cost,
            SUM(input_tokens) as total_input,
            SUM(output_tokens) as total_output
        FROM items
    """).fetchone()

    cost = row["total_cost"] or 0
    inp = row["total_input"] or 0
    out = row["total_output"] or 0

    lines = [
        f"Total items: {row['total']}",
        f"Must-read (8+): {row['must_reads']}",
        f"Mid (5-7): {row['mid_score']}",
        f"Low (1-4): {row['low_score']}",
        f"Unscored: {row['unscored']}",
        f"Total cost: ${cost:.4f}",
        f"Tokens: {inp:,} in / {out:,} out",
    ]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Tools (8)
# ---------------------------------------------------------------------------

@mcp.tool()
def digest_search(query: str, limit: int = 10) -> str:
    """Search the digest database using full-text search.

    Finds items matching the query across titles, summaries, tags, and takeaways.
    Returns titles, scores, priorities, summary snippets, URLs, and IDs.

    When no digest items match, automatically falls back to semantic search
    over the user's indexed profile documents (~750 chunks from engineering,
    trading, career, and learning docs) so relevant personal knowledge is
    still surfaced.
    """
    if not query or not query.strip():
        return "Please provide a search query."

    try:
        db = _get_db()
        results = db.search(query, limit=limit)
    except Exception as e:
        return f"Database error: {type(e).__name__}: {e}"

    if results:
        lines = [f'Search: "{query}" ({len(results)} result{"s" if len(results) != 1 else ""})\n']
        for item in results:
            lines.append(_format_item_line(item))
            lines.append("")
        return "\n".join(lines)

    # Fallback: no digest results → try profile vector search
    pm = _get_profile_manager()
    if pm is not None and pm.collection.count() > 0:
        try:
            profile_results = pm.search(query, n_results=min(limit, 5))
        except Exception:
            profile_results = []

        if profile_results:
            lines = [
                f'No digest items found for "{query}", '
                f"but your profile documents mention this:\n"
            ]
            for r in profile_results:
                meta = r.get("metadata", {})
                source = meta.get("source", "unknown")
                domain = meta.get("domain", "")
                dist = r.get("distance", 0)
                text = r.get("text", "")[:300]
                if len(r.get("text", "")) > 300:
                    text += "..."
                lines.append(f"[dist={dist:.3f}] {source} (domain: {domain or 'general'})")
                lines.append(f"  {text}")
                lines.append("")
            lines.append("Tip: use digest_process to add relevant articles to your digest.")
            return "\n".join(lines)

    return f'No results found for "{query}".'


@mcp.tool()
def digest_list(
    min_score: int | None = None,
    min_novelty: int | None = None,
    domain: str | None = None,
    priority: str | None = None,
    since: str | None = None,
    until: str | None = None,
    limit: int = 20,
) -> str:
    """List digest items with optional filters.

    Filters: min_score (1-10), min_novelty (1-10), domain (e.g. "trading"),
    priority (e.g. "must-read"), since/until (ISO dates like "2026-02-01").
    Returns items sorted by date descending.
    """
    try:
        db = _get_db()
        results = db.list_items(
            min_score=min_score, domain=domain, priority=priority,
            since=since, until=until, limit=limit,
        )
        # Post-filter by min_novelty (DB doesn't have this as a native filter)
        if min_novelty is not None:
            results = [r for r in results if r.get("novelty_score", 0) >= min_novelty]
    except Exception as e:
        return f"Database error: {type(e).__name__}: {e}"

    filters = []
    if min_score is not None:
        filters.append(f"score>={min_score}")
    if min_novelty is not None:
        filters.append(f"novelty>={min_novelty}")
    if domain:
        filters.append(f"domain={domain}")
    if priority:
        filters.append(f"priority={priority}")
    if since:
        filters.append(f"since={since}")
    if until:
        filters.append(f"until={until}")
    filter_label = f" ({', '.join(filters)})" if filters else ""

    if not results:
        return f"No items found{filter_label}."

    lines = [f'Items{filter_label}: {len(results)} result{"s" if len(results) != 1 else ""}\n']
    for item in results:
        lines.append(_format_item_line(item))
        lines.append("")
    return "\n".join(lines)


@mcp.tool()
def digest_get(item_id: int) -> str:
    """Get full details of a single digest item by its database ID.

    Returns: title, URL, summary, key takeaways, relevance info, connections,
    trend signal, tags, and the first 2000 characters of extracted text.
    """
    try:
        db = _get_db()
        item = db.get_by_id(item_id)
    except Exception as e:
        return f"Database error: {type(e).__name__}: {e}"

    if not item:
        return f"Item {item_id} not found."

    lines = [f"# {item.get('title', 'Untitled')}"]
    if item.get("url"):
        lines.append(f"URL: {item['url']}")
    lines.append(f"Type: {item.get('content_type', '')}")
    lines.append(f"Date: {(item.get('created_at') or '')[:10]}")
    lines.append(f"Relevance: {item.get('relevance_score', 0)}/10 | Priority: {item.get('relevance_priority', '')}")
    if item.get("relevance_reason"):
        lines.append(f"Why: {item['relevance_reason']}")
    domains = item.get("relevance_domains", [])
    if domains:
        lines.append(f"Domains: {', '.join(domains)}")

    lines.append(f"\n## Summary\n{item.get('summary', '')}")

    takeaways = item.get("takeaways", [])
    if takeaways:
        lines.append("\n## Key Takeaways")
        for t in takeaways:
            lines.append(f"- {t}")

    conns = item.get("project_connections", [])
    if conns:
        lines.append("\n## Project Connections")
        for c in conns:
            if isinstance(c, dict):
                lines.append(f"- **{c.get('project', '')}**: {c.get('suggestion', '')}")

    trend = item.get("trend_signal", "")
    if trend:
        lines.append(f"\n## Trend Signal\n{trend}")

    novelty_score = item.get("novelty_score", 0)
    if novelty_score > 0:
        lines.append(f"\n## Novelty\nScore: {novelty_score}/10")
        new_topics = item.get("new_topics", [])
        if new_topics:
            lines.append(f"New Topics: {', '.join(new_topics)}")
        novelty_reason = item.get("novelty_reason", "")
        if novelty_reason:
            lines.append(f"Why It's New: {novelty_reason}")

    tags = item.get("tags", [])
    if tags:
        lines.append(f"\nTags: {' '.join(tags)}")

    lines.append(f"\nCost: ${item.get('cost', 0):.4f} ({item.get('input_tokens', 0):,} in / {item.get('output_tokens', 0):,} out)")
    if item.get("markdown_file"):
        lines.append(f"File: output/{item['markdown_file']}")

    # Truncated extracted text
    ext_text = item.get("extracted_text", "")
    if ext_text:
        max_chars = 2000
        if len(ext_text) > max_chars:
            lines.append(f"\n## Extracted Text (first {max_chars} chars, {len(ext_text) - max_chars} more)")
            lines.append(ext_text[:max_chars])
        else:
            lines.append(f"\n## Extracted Text")
            lines.append(ext_text)

    return "\n".join(lines)


@mcp.tool()
def digest_stats() -> str:
    """Get database statistics: item count, score distribution, and cost totals."""
    try:
        db = _get_db()
        return _format_stats(db)
    except Exception as e:
        return f"Database error: {type(e).__name__}: {e}"


@mcp.tool()
def digest_suggestions(status: str | None = None, limit: int = 20) -> str:
    """List emerging and suggested topics detected across processed items.

    Filters by status: 'emerging' (1 item), 'suggested' (2+ items),
    'accepted', 'dismissed'. Returns topic name, item count, and status.
    """
    try:
        db = _get_db()
        suggestions = db.list_topic_suggestions(status=status, limit=limit)
    except Exception as e:
        return f"Database error: {type(e).__name__}: {e}"

    if not suggestions:
        if status:
            return f"No {status} topic suggestions found."
        return "No topic suggestions yet. Process more items to discover new topics."

    filter_label = f" ({status})" if status else ""
    lines = [f"Topic Suggestions{filter_label}: {len(suggestions)}\n"]
    for s in suggestions:
        lines.append(f"- **{s['topic']}** [{s['status']}] ({s['item_count']} item{'s' if s['item_count'] != 1 else ''})")
        ids = s.get("item_ids", [])
        if ids:
            lines.append(f"  Item IDs: {', '.join(str(i) for i in ids)}")
    return "\n".join(lines)


@mcp.tool()
def digest_process(url: str) -> str:
    """Process a URL through the full ImportantDigest pipeline.

    Extracts content, validates quality, summarizes with Claude, scores relevance
    against your profile, analyzes connections to active projects, and saves to DB.
    Returns a summary of results including score, priority, and key takeaways.
    """
    if not url or not url.strip():
        return "Please provide a URL to process."

    with _suppress_stdout():
        try:
            db = _get_db()

            # Dedup check
            if db.is_processed(url):
                return f"Already processed: {url}\nUse digest_search to find existing results."

            # Collect item
            items = collect_from_url(url)
            if not items:
                return f"Could not collect item from URL: {url}"
            item = items[0]

            # Extract content
            item = process_item(item)

            # Gate 1: Pre-summarization quality check
            is_valid, fail_reason = validate_extraction(item)
            if not is_valid:
                append_to_error_log(item, ValueError(f"Quality gate: {fail_reason}"), ERROR_LOG)
                return f"Quality check failed: {fail_reason}"

            # Summarize (Call 1 - no profile data)
            cost_tracker = CostTracker(budget=SESSION_BUDGET_USD)
            pre_cost_count = len(cost_tracker.items)

            summary = summarize_content(
                text=item.get("extracted_text", ""),
                source_url=item.get("url", ""),
                content_type=str(item.get("type", "")),
                cost_tracker=cost_tracker,
            )

            if summary.get("skipped"):
                return "Item skipped due to cost guardrails."

            # Gate 2: Post-summarization quality
            summary_usable = (
                summary.get("title") not in ("Extraction Failed", "Summarization Failed", "")
                and bool(summary.get("summary"))
            )

            # Score relevance (Call 2 - profile + summary)
            relevance = None
            pm = _get_profile_manager()
            if pm and summary_usable:
                relevance = score_relevance(summary, pm, cost_tracker)

            # Analyze connections (Call 3 - profile + summary)
            connections = None
            if pm and summary_usable:
                from dossier.dossier_generator import analyze_connections
                connections = analyze_connections(summary, relevance, pm, cost_tracker)

            # Score novelty (Call 4 — algorithmic + conditional Haiku)
            from novelty.novelty_scorer import (
                compute_algorithmic_novelty, score_novelty as score_novelty_fn,
                update_topic_suggestions,
            )
            from profile.vector_store import feature_hash_embed
            novelty_result = None
            summary_usable = (
                summary.get("title") not in ("Extraction Failed", "Summarization Failed", "")
                and bool(summary.get("summary"))
            )
            if summary_usable:
                try:
                    alg_novelty = compute_algorithmic_novelty(
                        summary.get("tags", []),
                        summary.get("summary", ""),
                        db,
                        embed_fn=feature_hash_embed,
                    )
                    novelty_result = score_novelty_fn(
                        summary, alg_novelty,
                        profile_manager=pm,
                        db=db,
                        cost_tracker=cost_tracker,
                    )
                except Exception:
                    novelty_result = None

            # Generate markdown
            title = summary["title"] or "Untitled"
            slug = slugify(title)
            date = datetime.now().strftime("%Y-%m-%d")
            filename = f"{date}_{slug}.md"

            md_content = generate_markdown(item, summary, relevance=relevance,
                                           connections=connections, novelty=novelty_result)
            output_path = OUTPUT_DIR / filename
            output_path.write_text(md_content, encoding="utf-8")

            # Compute per-item cost
            item_cost = sum(e["cost"] for e in cost_tracker.items[pre_cost_count:])
            item_input_tokens = sum(e["input_tokens"] for e in cost_tracker.items[pre_cost_count:])
            item_output_tokens = sum(e["output_tokens"] for e in cost_tracker.items[pre_cost_count:])

            # Save to DB
            row_id = db.save_item({
                "url": item.get("url"),
                "content_type": str(item.get("type", "")),
                "title": summary.get("title", ""),
                "summary": summary.get("summary", ""),
                "takeaways": summary.get("takeaways", []),
                "tags": summary.get("tags", []),
                "relevance_score": relevance.get("score", 0) if relevance else 0,
                "relevance_priority": relevance.get("priority", "") if relevance else "",
                "relevance_reason": relevance.get("reason", "") if relevance else "",
                "relevance_domains": relevance.get("domains", []) if relevance else [],
                "source_file": item.get("source", ""),
                "markdown_file": filename,
                "extracted_text": item.get("extracted_text", "")[:50000],
                "input_tokens": item_input_tokens,
                "output_tokens": item_output_tokens,
                "cost": item_cost,
                "project_connections": connections.get("project_connections", []) if connections else [],
                "trend_signal": connections.get("trend_signal", "") if connections else "",
                "dossier_file": "",
                "novelty_score": novelty_result.get("score", 0) if novelty_result else 0,
                "new_topics": novelty_result.get("new_topics", []) if novelty_result else [],
                "novelty_reason": novelty_result.get("reason", "") if novelty_result else "",
            })

            # Update topic suggestions
            if novelty_result and novelty_result.get("new_topics"):
                update_topic_suggestions(novelty_result["new_topics"], row_id, db)

            # Append to digest log
            append_to_digest_log(item, summary, relevance, connections, item_cost, DIGEST_LOG,
                                 novelty=novelty_result)

            # Build response
            score = relevance.get("score", 0) if relevance else 0
            priority = relevance.get("priority", "") if relevance else ""
            resp_lines = [
                f"Processed: {title}",
                f"Score: {score}/10 | Priority: {priority}",
                f"Summary: {summary.get('summary', '')[:200]}",
            ]

            takeaways = summary.get("takeaways", [])
            if takeaways:
                resp_lines.append("Key takeaways:")
                for t in takeaways:
                    resp_lines.append(f"  - {t}")

            tags = summary.get("tags", [])
            if tags:
                resp_lines.append(f"Tags: {' '.join(tags)}")

            conns = (connections or {}).get("project_connections", [])
            if conns:
                resp_lines.append("Connections:")
                for c in conns:
                    resp_lines.append(f"  - {c['project']}: {c['suggestion']}")

            trend = (connections or {}).get("trend_signal", "")
            if trend:
                resp_lines.append(f"Trend: {trend}")

            if novelty_result and novelty_result.get("score", 0) > 0:
                resp_lines.append(f"Novelty: {novelty_result['score']}/10")
                new_topics = novelty_result.get("new_topics", [])
                if new_topics:
                    resp_lines.append(f"New topics: {', '.join(new_topics)}")

            resp_lines.append(f"Cost: ${item_cost:.4f}")
            resp_lines.append(f"Saved: output/{filename} (DB ID: {row_id})")

            return "\n".join(resp_lines)

        except Exception as e:
            try:
                append_to_error_log(item, e, ERROR_LOG)
            except Exception:
                pass
            return f"Error processing {url}: {type(e).__name__}: {e}"


@mcp.tool()
def profile_search(query: str, top_k: int = 5) -> str:
    """Search the user's indexed profile documents using semantic vector search.

    Searches over ~750 indexed chunks from engineering, trading, career, and
    learning documents using OpenAI embeddings. Returns relevant text excerpts
    with source file and domain info.
    """
    if not query or not query.strip():
        return "Please provide a search query."

    if not OPENAI_API_KEY:
        return "OpenAI API key not set. Profile search requires OPENAI_API_KEY in .env."

    pm = _get_profile_manager()
    if pm is None:
        return "Profile manager not available. Ensure profile/profile.json exists and OPENAI_API_KEY is set."

    count = pm.collection.count()
    if count == 0:
        return "Vector store is empty (0 indexed chunks). Run index_all_documents() first."

    try:
        results = pm.search(query, n_results=top_k)
    except Exception as e:
        return f"Search error: {type(e).__name__}: {e}"

    if not results:
        return f'No results found for "{query}".'

    lines = [f'Profile search: "{query}" ({len(results)} results, {count} total chunks)\n']
    for r in results:
        meta = r.get("metadata", {})
        source = meta.get("source", "unknown")
        domain = meta.get("domain", "")
        dist = r.get("distance", 0)
        text = r.get("text", "")[:300]
        if len(r.get("text", "")) > 300:
            text += "..."

        lines.append(f"[dist={dist:.3f}] {source} (domain: {domain or 'general'})")
        lines.append(f"  {text}")
        lines.append("")
    return "\n".join(lines)


@mcp.tool()
def profile_summary() -> str:
    """Get the user's structured profile summary.

    Returns domains (engineering, trading, career, learning), active projects,
    strategies, target roles, and high-interest tags.
    """
    pm = _get_profile_manager()
    if pm is None:
        if not PROFILE_JSON.exists():
            return "No profile configured (profile/profile.json not found)."
        if not OPENAI_API_KEY:
            return "OpenAI API key not set. Profile requires OPENAI_API_KEY in .env."
        return "Profile manager could not be initialized."

    return pm.get_profile_summary()


# ---------------------------------------------------------------------------
# Resources (2)
# ---------------------------------------------------------------------------

@mcp.resource("digest://stats")
def resource_stats() -> str:
    """Current digest database statistics."""
    return digest_stats()


@mcp.resource("digest://profile")
def resource_profile() -> str:
    """User profile summary."""
    return profile_summary()


# ---------------------------------------------------------------------------
# Prompts (1)
# ---------------------------------------------------------------------------

@mcp.prompt()
def morning_briefing() -> str:
    """Generate a morning intelligence briefing from recent high-score digest items."""
    try:
        db = _get_db()
    except Exception as e:
        return f"Could not access database: {e}"

    must_reads = db.list_items(min_score=8, limit=10)
    notable = db.list_items(min_score=5, limit=15)
    # Filter notable to exclude must-reads
    must_read_ids = {item["id"] for item in must_reads}
    notable = [item for item in notable if item["id"] not in must_read_ids][:10]

    lines = [
        "Generate a morning intelligence briefing based on these recent digest items.",
        "Organize into sections: Top Stories, Trading Signals, Engineering Insights, Action Items.",
        "Be concise and actionable. Highlight connections between items.",
        "",
    ]

    if must_reads:
        lines.append("## Must-Read Items (8+/10)")
        for item in must_reads:
            lines.append(f"- **{item.get('title', 'Untitled')}** ({item.get('relevance_score', 0)}/10)")
            lines.append(f"  {(item.get('summary') or '')[:150]}")
            conns = item.get("project_connections", [])
            if conns:
                projects = ", ".join(c["project"] for c in conns if isinstance(c, dict))
                if projects:
                    lines.append(f"  Projects: {projects}")
            trend = item.get("trend_signal", "")
            if trend:
                lines.append(f"  Trend: {trend}")
            lines.append("")
    else:
        lines.append("No must-read items (8+/10) found.\n")

    if notable:
        lines.append("## Notable Items (5-7/10)")
        for item in notable:
            lines.append(f"- **{item.get('title', 'Untitled')}** ({item.get('relevance_score', 0)}/10)")
            lines.append(f"  {(item.get('summary') or '')[:100]}")
            lines.append("")
    else:
        lines.append("No notable items (5-7/10) found.\n")

    # Emerging topics
    try:
        suggestions = db.list_topic_suggestions(status="suggested", limit=10)
        emerging = db.list_topic_suggestions(status="emerging", limit=10)
    except Exception:
        suggestions = []
        emerging = []

    if suggestions or emerging:
        lines.append("## Emerging Topics")
        lines.append("New topics detected across recent items that may deserve attention.\n")
        for s in suggestions:
            lines.append(f"- **{s['topic']}** (suggested, {s['item_count']} items)")
        for s in emerging:
            lines.append(f"- {s['topic']} (emerging, {s['item_count']} item)")
        lines.append("")

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    mcp.run(transport="stdio")
