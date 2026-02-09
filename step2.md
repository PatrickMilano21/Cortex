# Step 2: Input System Redesign — Implementation Record

## What Was Built

Replaced the hardcoded input system (`TwitterLinks.docx` + `favorites*.txt` in the project root) with a
flexible `input/` folder that accepts multiple file formats, plus CLI flags for one-off items.

**Test results:** 145 passed (99 original + 46 new), 0 failed.

---

## Files Created

### `ingest/markdown_reader.py`

**What it does:** Extracts URLs from `.md` files using a two-pass approach.

**Pass 1 — Markdown links:** Regex finds `[text](url)` patterns. The regex allows one level of balanced
parentheses inside URLs so Wikipedia-style links like
`[Python](https://en.wikipedia.org/wiki/Python_(programming_language))` work correctly.

**Pass 2 — Bare URLs:** After removing all matched markdown links from the text (to prevent double-extraction),
scans remaining lines for raw `https://` URLs. Strips trailing punctuation (`.,:;!?)">`) that isn't part of
the URL.

**Dedup:** Both passes share a `seen_urls` set. Same URL from a markdown link and a bare mention = 1 item.

**Why the two-pass design:** A single regex that handles both markdown links and bare URLs would be fragile.
Separating them lets each pattern be simple. The key insight is removing matched markdown links before the
bare URL scan — without this, URLs containing parentheses get re-extracted with truncated/different text by
the bare URL regex, bypassing the dedup set.

### `ingest/html_reader.py`

**What it does:** Extracts URLs from HTML bookmark exports (Chrome, Firefox, Safari — they all use the
Netscape Bookmark File Format).

**Approach:** Subclasses Python's stdlib `html.parser.HTMLParser`. Three hooks:
- `handle_starttag` — captures `href` from `<a>` tags, only if it starts with `http://` or `https://`
  (filters out `javascript:`, `mailto:`, `file://`, `#`)
- `handle_data` — captures the link text to use as the `raw` field
- `handle_endtag` — if we hit `</a>` without any text data, uses the URL itself as `raw`

**Why HTMLParser and not regex:** The step2.md spec originally suggested both approaches. HTMLParser is more
correct for nested/malformed HTML, handles attribute quoting variations, and is zero-dependency (stdlib).
Regex works for simple cases but breaks on attributes with `>` characters or other HTML quirks.

**Why not BeautifulSoup:** No new dependencies rule. HTMLParser ships with Python.

### `ingest/input_scanner.py`

**What it does:** Central dispatcher that scans `input/` and routes files to the correct reader.

**Key design decisions:**

1. **Extension-based dispatch via `READERS` dict.** Maps `.txt` → `favorites_reader`, `.docx` → `word_reader`,
   `.md` → `markdown_reader`, `.html`/`.htm` → `html_reader`. Adding a new format = add one line to this dict.

2. **Non-recursive scan.** `input_dir.iterdir()` only, no `rglob`. Files in `processed/` or any subdirectory
   are skipped. This is intentional — subdirectories are for organization, not scanning.

3. **Error isolation.** Each file is wrapped in try/except. A corrupt `.docx` doesn't crash the scan — it
   prints an error and continues to the next file. Tested with a fake `.docx` that's actually plain text.

4. **Sorted iteration.** `sorted(input_dir.iterdir())` gives deterministic processing order (alphabetical).
   Matters for reproducibility and for the user seeing consistent output.

**Helper functions:**

- `collect_from_file(path)` — used by `--file` flag. Raises `ValueError` on unsupported extensions.
- `collect_from_url(url)` / `collect_from_text(text)` — wrap CLI inputs as standard items.
- `move_to_processed(filepath)` — moves file to `input/processed/`, handles name collisions by appending
  `_1`, `_2`, etc.
- `is_already_processed(url)` / `mark_as_processed(url)` — dedup via SHA-256 hash (first 16 hex chars)
  written to `output/processed.txt`. Human-readable: each line is `hash  # url`.
- `_url_hash(url)` — deterministic, 16 hex chars = 64 bits of entropy. Collision-proof at our scale.

### Test files

| File | Tests | What's covered |
|------|-------|---------------|
| `tests/test_markdown_reader.py` | 11 | Links, bare URLs, dedup, empty files, punctuation stripping, parenthesized URLs, query params |
| `tests/test_html_reader.py` | 9 | Basic links, Chrome format, Firefox format, non-http filtering, dedup, empty files, case insensitivity |
| `tests/test_input_scanner.py` | 26 | All items collection (empty/missing/txt/md/html/docx/mixed), file dispatch, URL/text wrapping, move-to-processed, dedup (mark/check/hash), error handling |

---

## Files Modified

### `config.py` — 3 lines added

```python
# --- Input System ---
INPUT_DIR = PROJECT_DIR / "input"
INPUT_PROCESSED_DIR = INPUT_DIR / "processed"
```

Note: `config.py` does NOT `mkdir` these directories. That's different from `OUTPUT_DIR` which does
`OUTPUT_DIR.mkdir(exist_ok=True)`. Reason: the `input/` directory is user-managed — if it doesn't exist, the
system falls back to legacy mode rather than creating an empty folder that confuses the user.

### `main.py` — Three changes

**1. Imports:** Replaced direct `word_reader`/`favorites_reader` imports with `input_scanner` functions.
Added `INPUT_DIR` to the config import.

**2. Input collection block (lines 222-274):** Replaced the hardcoded two-source reader with:
- `--url` flag → `collect_from_url()`
- `--text` flag → `collect_from_text()`
- `--file` flag → `collect_from_file()`
- Default → `collect_all_items(INPUT_DIR)` with legacy fallback to `TwitterLinks.docx`

**3. Dedup in the processing loop:**
- Before processing: `is_already_processed(url)` check skips already-seen URLs
- After writing output: `mark_as_processed(url)` appends hash to tracking file

---

## Why This Works — Decision-by-Decision

### Why `elif` for CLI flags, not independent checks?

```python
if "--url" in sys.argv:
    ...
elif "--text" in sys.argv:
    ...
elif "--file" in sys.argv:
    ...
else:
    # scan input/
```

The flags are **mutually exclusive**. `--url` + `--text` in the same invocation makes no sense. Using `elif`
enforces this without needing argparse validation. Priority order: `--url` > `--text` > `--file` > scan.

### Why not argparse?

The existing codebase uses `sys.argv` for `--dry-run`. Adding argparse would mean refactoring the dry-run
handling too, touching code that doesn't need to change. Consistency with existing patterns > elegance.

### Why the legacy fallback?

```python
if not all_items and INPUT_DOCX.exists():
    # read TwitterLinks.docx
```

The user has been using `TwitterLinks.docx` in the project root. If they haven't moved to the `input/` folder
yet, the system should still work. The fallback prints a hint: "Consider moving to input/ folder." This
avoids a breaking change — the user's existing workflow doesn't break on day one.

### Why does the legacy fallback check `not all_items` instead of `not INPUT_DIR.exists()`?

Because `config.py` creates `INPUT_DIR` on import (via `mkdir` in the scanner's module-level constants...
actually, it doesn't — the scanner defines `INPUT_DIR` from `PROJECT_DIR / "input"` but doesn't mkdir it).
The `input/` directory may or may not exist. If it exists but is empty (or only contains `processed/`),
`collect_all_items` returns `[]`, and we fall through to legacy. If `input/` has actual files, we use them
and skip legacy entirely. This is the correct behavior.

### Why `sorted(input_dir.iterdir())` and not `glob("*")`?

`iterdir()` lists all entries. `glob("*")` would also work but adds an extra pattern match step for no
benefit. `sorted()` gives alphabetical order — processing `a.txt` before `z.html` is predictable.

### Why is dedup per-URL and not per-item?

Plain text items (no URL) are **not** deduped. This is intentional. Text items don't have a stable identifier
— the same thought phrased differently is a different item. URL items have a canonical form (the URL itself),
so dedup makes sense. When Step 3 (database) is built, text dedup can use content hashing.

### Why store the processed log in `output/processed.txt` and not `input/processed.txt`?

The `output/` directory is the system's state directory (also contains `cost_log.json`). Putting the processed
log there keeps all system state together. The `input/` directory is user-facing — users drop files there
and expect it to be "their space," not full of system files.

---

## Edge Cases Tested

### Found and Fixed During Implementation

| Edge case | What happened | Fix |
|-----------|-------------|-----|
| **Wikipedia URLs with parentheses in markdown links** | `[Python](https://en.wikipedia.org/wiki/Python_(programming_language))` — the original regex `[^)]+` stopped at the inner `)`, truncating the URL. Additionally, the bare URL second pass re-extracted a different truncated version, bypassing dedup. | Changed regex to allow one level of balanced parens: `(?:[^()\s]|\([^()\s]*\))+`. Also strip matched markdown links from text before the bare URL pass. |

### Tested and Passing

| Edge case | Result | Why it works |
|-----------|--------|------------|
| **Empty input/ directory** | Returns `[]`, falls back to legacy | `collect_all_items` returns empty list for empty dirs |
| **Missing input/ directory** | Returns `[]`, falls back to legacy | Existence check before `iterdir()` |
| **Dot files (.gitkeep, .DS_Store)** | Skipped (unsupported extension) | Extension not in `READERS` dict, prints "Skipping" |
| **Uppercase extensions (.HTML)** | Handled correctly | `filepath.suffix.lower()` normalizes before lookup |
| **Corrupt .docx file** | Error caught, other files still processed | Try/except around each reader call |
| **Malformed HTML (missing closing tags)** | Links still extracted | HTMLParser handles malformed HTML gracefully |
| **`<a>` with no text content** | URL used as `raw` field | `handle_endtag` fallback |
| **URL with query params and fragments** | Preserved in full | No stripping of `?` or `#` — only trailing punctuation like `.` and `,` |
| **Dedup: same URL in markdown link + bare text** | 1 item, not 2 | Shared `seen_urls` set across both passes |
| **Dedup: very similar URLs (page1 vs page2)** | Both kept (different hashes) | SHA-256 is collision-resistant |
| **Name collision in move_to_processed** | Appends `_1`, `_2`, etc. | While-loop tries incremented names until one doesn't exist |
| **Empty URL passed to mark_as_processed** | No-op, doesn't create file | Early return on empty string |
| **processed.txt doesn't exist yet** | `is_already_processed` returns False; `mark_as_processed` creates it | Existence check + parent mkdir |

### Known Limitations (Accepted)

| Limitation | Why it's OK |
|-----------|------------|
| **Markdown reader handles only 1 level of nested parens** | URLs with 2+ levels of nested parens (extremely rare) would still truncate. No real-world URLs do this. |
| **No plain-text extraction from markdown** | Markdown files with no URLs return `[]`. We only extract URLs, not paragraphs. The pipeline already has `favorites_reader` for plain text files. |
| **No recursive scanning of input/ subdirectories** | Intentional. Subdirs are for organization (`processed/`). If users want to nest input files, they can use `--file path/to/specific.txt`. |
| **Dedup is URL-based only, not content-based** | Text items without URLs are not deduped. Content-based dedup comes in Step 3 (database). |
| **`--dry-run` + `--url` doesn't work as expected** | `--dry-run` is checked AFTER input collection. `--url https://example.com --dry-run` will collect the URL, preview it in dry-run mode, and exit without processing. This is actually correct behavior. |
| **No `--move` flag to auto-move input files after processing** | `move_to_processed()` exists but isn't wired into main.py. Can be added as a `--move` flag later. The function is tested and ready. |

---

## What This Unblocks

- **Daily usage**: Drop files in `input/`, run `python main.py`, get results
- **Quick one-offs**: `python main.py --url "https://..."` without touching any files
- **Step 3 (database)**: The dedup system (`is_already_processed` / `mark_as_processed`) is the pre-database
  mechanism. When SQLite is built, `is_already_processed` upgrades to check the DB first, falling back to the
  text file.
- **Future formats**: Adding a new reader (e.g., JSON, CSV) = write one function that returns `list[dict]`,
  add one entry to `READERS` dict.
