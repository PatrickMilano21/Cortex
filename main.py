"""
ImportantDigest - AI Content Summarization Pipeline

Reads content from the input/ folder (or legacy TwitterLinks.docx),
classifies each item, extracts content, summarizes via Claude API,
and outputs markdown files.

Usage:
    python main.py                             # Process input/ folder
    python main.py --url "https://example.com" # Process single URL
    python main.py --text "Some content..."    # Process raw text
    python main.py --file path/to/file.txt     # Process specific file
    python main.py --dry-run                   # Preview items and estimated costs
    python main.py --search "AI capex"         # Full-text search
    python main.py --list                      # List all items
    python main.py --list --min-score 8        # Filter by score
    python main.py --list --domain trading     # Filter by domain
    python main.py --list --since 2026-02-01   # Filter by date
    python main.py --list --priority must-read # Filter by priority
    python main.py --stats                     # Database summary
    python main.py --rescore-novelty           # Score novelty for existing items
"""
import sys
import re
from datetime import datetime
from pathlib import Path

from config import (
    INPUT_DOCX, INPUT_DIR, OUTPUT_DIR, SESSION_BUDGET_USD, PER_ITEM_MAX_USD,
    MAX_CONTENT_CHARS, MIN_RELEVANCE_SCORE, PROFILE_JSON, DB_PATH,
    DIGEST_LOG, ERROR_LOG,
)
from ingest.input_scanner import (
    collect_all_items, collect_from_file, collect_from_url,
    collect_from_text, is_already_processed,
)
from classify.classifier import classify_item, ContentType
from extract.tweet_extractor import extract_tweet
from extract.article_extractor import extract_article
from extract.video_extractor import extract_video_transcript
from summarize.summarizer import summarize_content
from summarize.cost_tracker import CostTracker, estimate_cost, estimate_tokens


# ---------------------------------------------------------------------------
# Content quality validation constants
# ---------------------------------------------------------------------------

FAILURE_PREFIXES = [
    "[Could not extract",
    "[Could not parse",
    "[Video detected but",
]

GARBAGE_PATTERNS = [
    # JS walls
    "javascript is not available",
    "javascript is disabled",
    "please enable javascript",
    "this site requires javascript",
    "you need to enable javascript",
    # Paywalls
    "subscribe to continue reading",
    "you've reached your limit",
    "this content is for subscribers",
    "sign up to read",
    "create a free account to continue",
    "this article is for premium subscribers",
    # Bot detection
    "please verify you are a human",
    "complete the captcha",
    "checking your browser",
    # Access denied
    "403 forbidden",
    "access denied",
    "you don't have permission",
]

# Cookie-only pair — both must appear in first 500 chars
COOKIE_PATTERNS = ("we use cookies", "accept all cookies")

MIN_CONTENT_LENGTH = {
    "text": 10,
    "tweet": 20,
    "video": 50,
    "link": 200,
}


def validate_extraction(item: dict) -> tuple[bool, str]:
    """Check extracted content quality before spending on API calls.

    Returns (is_valid, reason) where reason explains the rejection.
    """
    text = item.get("extracted_text") or ""
    content_type = str(item.get("type", "link"))

    # 1. Empty / whitespace-only
    if not text.strip():
        return False, "Empty or whitespace-only content"

    stripped = text.strip()

    # 2. Starts with known failure prefix
    for prefix in FAILURE_PREFIXES:
        if stripped.startswith(prefix):
            return False, f"Extraction failure: {prefix}..."

    # 3. Short text containing failure prefix anywhere
    if len(stripped) < 300:
        for prefix in FAILURE_PREFIXES:
            if prefix in stripped:
                return False, f"Short content with extraction failure"

    # 4. Below minimum content length for type
    min_len = MIN_CONTENT_LENGTH.get(content_type, MIN_CONTENT_LENGTH["link"])
    if len(stripped) < min_len:
        return False, f"Content too short ({len(stripped)} chars, need {min_len} for {content_type})"

    # 5. Garbage patterns in first 500 chars (case-insensitive)
    head = stripped[:500].lower()
    for pattern in GARBAGE_PATTERNS:
        if pattern in head:
            return False, f"Garbage content detected: {pattern}"

    # Cookie-only check — both patterns must appear in first 500 chars
    if COOKIE_PATTERNS[0] in head and COOKIE_PATTERNS[1] in head:
        return False, "Cookie consent page only"

    return True, ""


def process_item(item: dict) -> dict:
    """Process a single content item through the full pipeline."""
    content_type = classify_item(item)
    item["type"] = content_type

    print(f"\n  Type: {content_type}")

    # Extract content based on type
    if content_type == ContentType.TEXT:
        item["extracted_text"] = item["raw"]
        item["extracted_title"] = ""

    elif content_type == ContentType.TWEET:
        print(f"  Fetching tweet...")
        tweet_data = extract_tweet(item["url"])
        item["extracted_text"] = tweet_data["text"]
        item["extracted_title"] = tweet_data["title"]
        item["has_video"] = tweet_data.get("has_video", False)
        item["video_transcript"] = tweet_data.get("video_transcript")
        item["embedded_urls"] = tweet_data.get("embedded_urls", [])

        # If the tweet has embedded article links, extract those too
        if tweet_data["embedded_urls"]:
            print(f"  Found {len(tweet_data['embedded_urls'])} embedded link(s), extracting...")
            for eurl in tweet_data["embedded_urls"][:2]:  # Limit to first 2
                article = extract_article(eurl)
                if article["text"] and not article["text"].startswith("[Could not"):
                    # Skip JS wall text from X article URLs
                    if "JavaScript is not available" in article["text"] or "JavaScript is disabled" in article["text"]:
                        print(f"    Skipped JS-only page: {eurl[:60]}")
                        continue
                    item["extracted_text"] += f"\n\n--- Linked Article: {article['title']} ---\n{article['text']}"

    elif content_type == ContentType.LINK:
        print(f"  Fetching article...")
        article = extract_article(item["url"])
        item["extracted_text"] = article["text"]
        item["extracted_title"] = article["title"]

    elif content_type == ContentType.VIDEO:
        print(f"  Extracting video transcript...")
        video = extract_video_transcript(item["url"])
        item["extracted_text"] = video["transcript"]
        item["extracted_title"] = video["title"]

    return item


def generate_markdown(item: dict, summary: dict, relevance: dict | None = None,
                      connections: dict | None = None,
                      novelty: dict | None = None) -> str:
    """Generate a markdown file from a processed item, summary, relevance score, and connections."""
    source = item.get("url") or item.get("source", "Unknown")
    date = datetime.now().strftime("%Y-%m-%d")

    has_video = item.get("has_video", False)
    video_transcript = item.get("video_transcript")
    type_label = item.get('type', 'unknown')
    if has_video:
        type_label += " (contains video)"

    md = f"""# {summary['title'] or 'Untitled'}

**Source:** {source}
**Type:** {type_label}
**Date Processed:** {date}
"""

    # Add relevance info if available
    if relevance and relevance.get("score", 0) > 0:
        score = relevance["score"]
        priority = relevance.get("priority", "")
        reason = relevance.get("reason", "")
        domains = ", ".join(relevance.get("domains", []))
        md += f"**Relevance:** {score}/10 | **Priority:** {priority}\n"
        if reason:
            md += f"**Why:** {reason}\n"
        if domains:
            md += f"**Domains:** {domains}\n"

    if has_video and not video_transcript:
        md += "**Video Status:** Visual demo / no speech detected (summary based on tweet text)\n"
    elif has_video and video_transcript:
        md += "**Video Status:** Transcribed\n"

    md += f"""
## Summary

{summary['summary']}

## Key Takeaways

"""
    for takeaway in summary["takeaways"]:
        md += f"- {takeaway}\n"

    # Add connections section if data is available
    conns = (connections or {}).get("project_connections", [])
    trend = (connections or {}).get("trend_signal", "")
    if conns or trend:
        md += "\n## How This Could Help\n\n"
        for c in conns:
            md += f"- **{c['project']}**: {c['suggestion']}\n"
        if trend:
            md += f"\n**Trend Signal:** {trend}\n"

    # Add novelty section if scored
    nov_score = (novelty or {}).get("score", 0)
    if nov_score > 0:
        md += "\n## Novelty\n\n"
        md += f"**Novelty Score:** {nov_score}/10\n"
        new_topics = (novelty or {}).get("new_topics", [])
        if new_topics:
            md += f"**New Topics:** {', '.join(new_topics)}\n"
        reason = (novelty or {}).get("reason", "")
        if reason:
            md += f"**Why It's New:** {reason}\n"

    md += f"\n## Tags\n\n{' '.join(summary['tags'])}\n"

    return md


def slugify(text: str) -> str:
    """Convert text to a filename-safe slug."""
    text = text.lower().strip()
    text = re.sub(r'[^\w\s-]', '', text)
    text = re.sub(r'[\s_]+', '-', text)
    text = re.sub(r'-+', '-', text)
    return text[:60].rstrip('-')


def append_to_digest_log(
    item: dict, summary: dict, relevance: dict | None,
    connections: dict | None, item_cost: float, log_path: Path,
    novelty: dict | None = None,
) -> None:
    """Append a high-level entry to the running digest log.

    Creates the file with a header on first run.
    """
    log_path = Path(log_path)
    log_path.parent.mkdir(parents=True, exist_ok=True)

    title = summary.get("title") or "Untitled"
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    source = item.get("url") or item.get("source", "Unknown")
    content_type = item.get("type", "unknown")
    score = relevance.get("score", 0) if relevance else 0
    priority = relevance.get("priority", "") if relevance else ""

    # First sentence of summary as one-liner
    summary_text = summary.get("summary", "")
    first_sentence = summary_text.split(". ")[0].rstrip(".") + "." if summary_text else ""

    entry = f"\n### {title}\n"
    entry += f"**{now}** | {content_type} | {score}/10 {priority} | ${item_cost:.4f}\n"
    entry += f"Source: {source}\n"
    entry += f"> {first_sentence}\n"

    conns = (connections or {}).get("project_connections", [])
    if conns:
        projects = ", ".join(c["project"] for c in conns)
        entry += f"Projects: {projects}\n"

    trend = (connections or {}).get("trend_signal", "")
    if trend:
        entry += f"Trend: {trend}\n"

    nov_score = (novelty or {}).get("score", 0)
    if nov_score > 0:
        new_topics = (novelty or {}).get("new_topics", [])
        entry += f"Novelty: {nov_score}/10"
        if new_topics:
            entry += f" — {', '.join(new_topics)}"
        entry += "\n"

    entry += "---\n"

    if not log_path.exists():
        header = "# ImportantDigest — Digest Log\n\n"
        header += "Running log of all processed content.\n\n---\n"
        log_path.write_text(header + entry, encoding="utf-8")
    else:
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(entry)


def append_to_error_log(
    item: dict, error: Exception, log_path: Path,
) -> None:
    """Append a failure entry to the running error log.

    Creates the file with a header on first use.
    """
    log_path = Path(log_path)
    log_path.parent.mkdir(parents=True, exist_ok=True)

    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    url = item.get("url") or item.get("raw", "")[:80]
    content_type = item.get("type", "unknown")
    source_file = item.get("source", "")
    error_class = type(error).__name__
    error_msg = str(error)

    entry = f"\n### [Failed] {url}\n"
    entry += f"**{now}** | {content_type} | {error_class}\n"
    if source_file:
        entry += f"Source file: {source_file}\n"
    entry += f"> {error_class}: {error_msg}\n"
    entry += "---\n"

    if not log_path.exists():
        header = "# ImportantDigest — Error Log\n\n"
        header += "Failed items from pipeline processing.\n\n---\n"
        log_path.write_text(header + entry, encoding="utf-8")
    else:
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(entry)


def dry_run(all_items: list[dict]):
    """Preview what would be processed and estimated costs."""
    print(f"\n{'=' * 60}")
    print(f"  DRY RUN - No API calls will be made")
    print(f"{'=' * 60}")
    print(f"  Session budget:    ${SESSION_BUDGET_USD:.2f}")
    print(f"  Per-item cap:      ${PER_ITEM_MAX_USD:.2f}")
    print(f"  Max content chars: {MAX_CONTENT_CHARS:,}")
    print(f"{'-' * 60}")

    total_est = 0.0
    for i, item in enumerate(all_items, 1):
        url = item.get("url", "(text)")
        content_type = classify_item(item)
        # For dry run, estimate based on a typical tweet/article size
        # Real content isn't fetched in dry run
        est_chars = 2000 if content_type == ContentType.TEXT else 8000
        est = estimate_cost("x" * est_chars)
        total_est += est
        print(f"  [{i}] {content_type:<6} | ~${est:.4f} | {url[:55]}")

    print(f"{'-' * 60}")
    print(f"  Estimated total: ${total_est:.4f}")
    over = total_est > SESSION_BUDGET_USD
    print(f"  Budget:          ${SESSION_BUDGET_USD:.2f} {'(WOULD EXCEED)' if over else '(OK)'}")
    print(f"{'=' * 60}")
    print(f"\nRun without --dry-run to process.")


def _init_profile():
    """Initialize profile manager if profile.json exists."""
    if not PROFILE_JSON.exists():
        print("  Profile: not configured (no profile/profile.json)")
        return None

    try:
        from profile.profile_manager import ProfileManager
        pm = ProfileManager()
        doc_count = pm.collection.count()
        print(f"  Profile: loaded ({len(pm.profile.get('domains', {}))} domains, {doc_count} indexed chunks)")
        return pm
    except Exception as e:
        print(f"  Profile: error loading ({e})")
        return None


def _init_db():
    """Initialize the digest database."""
    try:
        from data.database import DigestDatabase
        db = DigestDatabase(DB_PATH)
        print(f"  Database: {db.count()} items ({DB_PATH.name})")
        return db
    except Exception as e:
        print(f"  Database: error ({e})")
        return None


def _get_arg(flag: str, default: str | None = None) -> str | None:
    """Get the value following a CLI flag, or default if flag absent/no value."""
    if flag not in sys.argv:
        return default
    idx = sys.argv.index(flag)
    if idx + 1 < len(sys.argv) and not sys.argv[idx + 1].startswith("--"):
        return sys.argv[idx + 1]
    return default


def _format_result_line(item: dict) -> str:
    """Format a single DB item as two compact display lines."""
    score = item.get("relevance_score", 0)
    priority = item.get("relevance_priority", "")
    title = item.get("title", "Untitled") or "Untitled"
    ctype = item.get("content_type", "")
    created = (item.get("created_at") or "")[:10]
    md_file = item.get("markdown_file", "")
    md_path = f"output/{md_file}" if md_file else ""

    # Line 1: [score] priority | title
    priority_part = f" {priority:<10}" if priority else " " * 11
    line1 = f"  [{score:>2}/10]{priority_part}| {title}"
    # Line 2: type | date | file path
    line2 = f"         {ctype:<6}| {created} | {md_path}"
    return f"{line1}\n{line2}"


def _cmd_search(query: str, limit: int) -> None:
    """Search the database and print results."""
    db = _init_db()
    if not db:
        print("\n  Error: Could not open database.")
        return

    results = db.search(query, limit=limit)
    print(f"\n  Search: \"{query}\" ({len(results)} result{'s' if len(results) != 1 else ''})")
    print(f"  {'-' * 55}")

    if not results:
        print("  No results found.")
        return

    for item in results:
        print(_format_result_line(item))
    print()


def _cmd_list(min_score: int | None, domain: str | None,
              priority: str | None, since: str | None,
              until: str | None, limit: int) -> None:
    """List items from the database with optional filters."""
    db = _init_db()
    if not db:
        print("\n  Error: Could not open database.")
        return

    results = db.list_items(
        min_score=min_score, domain=domain, priority=priority,
        since=since, until=until, limit=limit,
    )

    # Build filter description
    filters = []
    if min_score is not None:
        filters.append(f"score>={min_score}")
    if domain:
        filters.append(f"domain={domain}")
    if priority:
        filters.append(f"priority={priority}")
    if since:
        filters.append(f"since={since}")
    if until:
        filters.append(f"until={until}")
    filter_label = f" ({', '.join(filters)})" if filters else ""

    print(f"\n  Items{filter_label}: {len(results)} result{'s' if len(results) != 1 else ''}")
    print(f"  {'-' * 55}")

    if not results:
        print("  No items found.")
        return

    for item in results:
        print(_format_result_line(item))
    print()


def _cmd_stats() -> None:
    """Print a quick database summary."""
    db = _init_db()
    if not db:
        print("\n  Error: Could not open database.")
        return

    total = db.count()
    if total == 0:
        print("\n  Database is empty.")
        return

    # Query aggregates directly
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

    print(f"\n  Database Stats")
    print(f"  {'-' * 35}")
    print(f"  Total items:    {row['total']}")
    print(f"  Must-read (8+): {row['must_reads']}")
    print(f"  Mid (5-7):      {row['mid_score']}")
    print(f"  Low (1-4):      {row['low_score']}")
    print(f"  Unscored:       {row['unscored']}")
    print(f"  {'-' * 35}")
    cost = row['total_cost'] or 0
    inp = row['total_input'] or 0
    out = row['total_output'] or 0
    print(f"  Total cost:     ${cost:.4f}")
    print(f"  Tokens:         {inp:,} in / {out:,} out")
    print()


def _cmd_rescore_novelty() -> None:
    """Score novelty for all existing DB items that have novelty_score=0."""
    db = _init_db()
    if not db:
        print("\n  Error: Could not open database.")
        return

    profile_manager = _init_profile()

    from novelty.novelty_scorer import (
        compute_algorithmic_novelty, score_novelty,
        update_topic_suggestions,
    )
    from profile.vector_store import feature_hash_embed
    from summarize.cost_tracker import CostTracker

    cost_tracker = CostTracker(budget=SESSION_BUDGET_USD)

    items = db.list_items(limit=500)
    unscored = [item for item in items if item.get("novelty_score", 0) == 0]

    if not unscored:
        print("\n  All items already have novelty scores.")
        return

    print(f"\n  Rescoring {len(unscored)} items for novelty...")
    scored = 0
    for item in unscored:
        title = item.get("title", "Untitled")
        summary = {
            "title": title,
            "summary": item.get("summary", ""),
            "tags": item.get("tags", []),
        }
        if not summary["summary"]:
            continue

        try:
            alg_novelty = compute_algorithmic_novelty(
                summary["tags"], summary["summary"], db,
                embed_fn=feature_hash_embed,
            )
            result = score_novelty(
                summary, alg_novelty,
                profile_manager=profile_manager,
                db=db,
                cost_tracker=cost_tracker,
            )
            nov_score = result.get("score", 0)
            new_topics = result.get("new_topics", [])
            reason = result.get("reason", "")

            # Update DB
            db._conn.execute(
                "UPDATE items SET novelty_score = ?, new_topics = ?, novelty_reason = ? WHERE id = ?",
                (nov_score, __import__("json").dumps(new_topics), reason, item["id"]),
            )
            db._conn.commit()

            # Update topic suggestions
            if new_topics:
                update_topic_suggestions(new_topics, item["id"], db)

            scored += 1
            print(f"  [{scored}/{len(unscored)}] {title[:50]} → novelty {nov_score}/10")

        except Exception as e:
            print(f"  Error scoring {title[:50]}: {e}")

    cost_tracker.print_summary()
    print(f"\n  Scored {scored}/{len(unscored)} items.")


def main():
    is_dry_run = "--dry-run" in sys.argv

    print("=" * 60)
    print("  ImportantDigest - AI Content Summarization Pipeline")
    print("=" * 60)

    # Read-only DB commands — early exit, no pipeline
    if "--search" in sys.argv:
        query = _get_arg("--search")
        if not query:
            print("\n  Usage: python main.py --search \"query\"")
            sys.exit(1)
        limit = int(_get_arg("--limit", "20"))
        _cmd_search(query, limit)
        return

    if "--list" in sys.argv:
        min_score_arg = _get_arg("--min-score")
        min_score = int(min_score_arg) if min_score_arg is not None else None
        domain = _get_arg("--domain")
        priority = _get_arg("--priority")
        since = _get_arg("--since")
        until = _get_arg("--until")
        limit = int(_get_arg("--limit", "50"))
        _cmd_list(min_score, domain, priority, since, until, limit)
        return

    if "--stats" in sys.argv:
        _cmd_stats()
        return

    if "--rescore-novelty" in sys.argv:
        _cmd_rescore_novelty()
        return

    if not is_dry_run:
        print(f"\n  Cost guardrails active:")
        print(f"    Session budget:    ${SESSION_BUDGET_USD:.2f}")
        print(f"    Per-item cap:      ${PER_ITEM_MAX_USD:.2f}")
        print(f"    Max content chars: {MAX_CONTENT_CHARS:,}")

    # Collect all input items
    all_items = []

    # Check CLI flags
    if "--url" in sys.argv:
        idx = sys.argv.index("--url")
        if idx + 1 < len(sys.argv):
            url = sys.argv[idx + 1]
            print(f"\nProcessing URL: {url}")
            all_items = collect_from_url(url)
    elif "--text" in sys.argv:
        idx = sys.argv.index("--text")
        if idx + 1 < len(sys.argv):
            text = sys.argv[idx + 1]
            print(f"\nProcessing text: {text[:80]}...")
            all_items = collect_from_text(text)
    elif "--file" in sys.argv:
        idx = sys.argv.index("--file")
        if idx + 1 < len(sys.argv):
            filepath = Path(sys.argv[idx + 1])
            if not filepath.exists():
                print(f"\nError: File not found: {filepath}")
                sys.exit(1)
            print(f"\nProcessing file: {filepath}")
            all_items = collect_from_file(filepath)
    else:
        # Default: scan input/ directory
        if INPUT_DIR.exists():
            print(f"\nScanning {INPUT_DIR}/...")
            all_items = collect_all_items(INPUT_DIR)

        # Legacy fallback: if input/ scan found nothing, try TwitterLinks.docx
        if not all_items and INPUT_DOCX.exists():
            print(f"\nNote: Consider moving {INPUT_DOCX.name} to input/ folder.")
            from ingest.word_reader import read_word_doc
            items = read_word_doc(INPUT_DOCX)
            print(f"  Found {len(items)} item(s) in {INPUT_DOCX.name}")
            all_items.extend(items)
            # Also check for legacy favorites*.txt
            for txt_file in Path(INPUT_DOCX.parent).glob("favorites*.txt"):
                from ingest.favorites_reader import read_favorites_file
                items = read_favorites_file(txt_file)
                print(f"  Found {len(items)} item(s) in {txt_file.name}")
                all_items.extend(items)

    if not all_items:
        print("\nNo items found.")
        print("  Options:")
        print("    1. Drop files in input/ folder (.txt, .docx, .md, .html)")
        print('    2. python main.py --url "https://example.com"')
        print('    3. python main.py --text "Some content to summarize"')
        print("    4. python main.py --file path/to/file.txt")
        sys.exit(1)

    print(f"\nTotal items to process: {len(all_items)}")

    # Dry run mode
    if is_dry_run:
        dry_run(all_items)
        return

    print("-" * 60)

    # Initialize cost tracker, profile, and database
    cost_tracker = CostTracker(budget=SESSION_BUDGET_USD)
    profile_manager = _init_profile()
    db = _init_db()

    # Import relevance scorer if profile is available
    score_fn = None
    if profile_manager:
        from profile.relevance_scorer import score_relevance
        score_fn = score_relevance

    # Process each item
    saved_count = 0
    skipped_count = 0
    error_count = 0
    for i, item in enumerate(all_items, 1):
        url_display = item.get("url", item["raw"][:80])
        print(f"\n[{i}/{len(all_items)}] Processing: {url_display}")

        # Dedup check: DB primary, processed.txt fallback
        if item.get("url"):
            already = (db and db.is_processed(item["url"])) or is_already_processed(item["url"])
            if already:
                print(f"  >> Already processed, skipping")
                continue

        try:
            # Extract content
            item = process_item(item)

            # Gate 1: Pre-summarization quality check
            is_valid, fail_reason = validate_extraction(item)
            if not is_valid:
                print(f"  >> Extraction quality check failed: {fail_reason}")
                append_to_error_log(item, ValueError(f"Quality gate: {fail_reason}"), ERROR_LOG)
                error_count += 1
                continue

            # Track cost entries added for this item
            pre_cost_count = len(cost_tracker.items)

            # Summarize with Claude (Call 1 - NO profile data)
            print(f"  Summarizing with Claude...")
            summary = summarize_content(
                text=item.get("extracted_text", ""),
                source_url=item.get("url", ""),
                content_type=item.get("type", ""),
                cost_tracker=cost_tracker,
            )

            if summary.get("skipped"):
                skipped_count += 1
                print(f"  >> Item skipped due to cost guardrails")
                continue

            # Gate 2: Post-summarization — skip Calls 2+3 if summary is unusable
            summary_usable = (
                summary.get("title") not in ("Extraction Failed", "Summarization Failed", "")
                and bool(summary.get("summary"))
            )
            if not summary_usable:
                print(f"  >> Summary not usable, skipping relevance/connections")

            # Score relevance (Call 2 - profile + summary, no raw content)
            relevance = None
            if score_fn and summary_usable:
                print(f"  Scoring relevance...")
                relevance = score_fn(summary, profile_manager, cost_tracker)
                score = relevance.get("score", 0)
                priority = relevance.get("priority", "")
                print(f"  >> Score: {score}/10 | Priority: {priority}")

                if MIN_RELEVANCE_SCORE > 0 and score < MIN_RELEVANCE_SCORE:
                    print(f"  >> Below threshold ({MIN_RELEVANCE_SCORE}), skipping output")
                    skipped_count += 1
                    continue

            # Analyze connections (Call 3 — only with profile)
            from dossier.dossier_generator import analyze_connections
            connections = None
            if profile_manager and summary_usable:
                print(f"  Analyzing connections...")
                connections = analyze_connections(summary, relevance, profile_manager, cost_tracker)
                conns = connections.get("project_connections", [])
                if conns:
                    print(f"  >> Projects: {', '.join(c['project'] for c in conns)}")

            # Score novelty (Call 4 — algorithmic + conditional Haiku)
            from novelty.novelty_scorer import (
                compute_algorithmic_novelty, score_novelty,
                update_topic_suggestions,
            )
            from profile.vector_store import feature_hash_embed
            novelty_result = None
            if summary_usable and db:
                try:
                    alg_novelty = compute_algorithmic_novelty(
                        summary.get("tags", []),
                        summary.get("summary", ""),
                        db,
                        embed_fn=feature_hash_embed,
                    )
                    novelty_result = score_novelty(
                        summary, alg_novelty,
                        profile_manager=profile_manager,
                        db=db,
                        cost_tracker=cost_tracker,
                    )
                    nov_score = novelty_result.get("score", 0)
                    new_topics = novelty_result.get("new_topics", [])
                    if nov_score > 0:
                        print(f"  >> Novelty: {nov_score}/10")
                    if new_topics:
                        print(f"  >> New topics: {', '.join(new_topics)}")
                except Exception as e:
                    print(f"  >> Novelty scoring error: {e}")
                    novelty_result = None

            # Generate markdown
            title = summary["title"] or f"item-{i}"
            slug = slugify(title)
            date = datetime.now().strftime("%Y-%m-%d")
            filename = f"{date}_{slug}.md"

            md_content = generate_markdown(item, summary, relevance=relevance,
                                           connections=connections, novelty=novelty_result)
            output_path = OUTPUT_DIR / filename
            output_path.write_text(md_content, encoding="utf-8")

            # Save to database
            if db:
                # Compute per-item cost from cost_tracker entries added during this item
                item_cost = sum(
                    entry["cost"]
                    for entry in cost_tracker.items[pre_cost_count:]
                )
                item_input_tokens = sum(
                    entry["input_tokens"]
                    for entry in cost_tracker.items[pre_cost_count:]
                )
                item_output_tokens = sum(
                    entry["output_tokens"]
                    for entry in cost_tracker.items[pre_cost_count:]
                )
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

            print(f"  Saved: output/{filename}")
            saved_count += 1

        except Exception as e:
            error_count += 1
            print(f"  >> ERROR: {e}")
            print(f"  >> Skipping this item, continuing with next")
            append_to_error_log(item, e, ERROR_LOG)

    # Print cost summary
    cost_tracker.print_summary()

    print(f"\n  {saved_count} summaries saved to output/")
    if skipped_count:
        print(f"  {skipped_count} items skipped (cost guardrails)")
    if error_count:
        print(f"  {error_count} items failed (see output/error_log.md)")
    print(f"  Digest log: output/digest_log.md")
    print(f"{'=' * 60}")


if __name__ == "__main__":
    main()
