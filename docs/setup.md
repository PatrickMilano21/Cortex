# ImportantDigest — New Machine Setup Guide

Complete instructions for getting this project running on a fresh Windows machine.
Follow every step in order. Do not skip steps even if they seem optional.

---

## 1. Install Python 3.12

Download and install Python 3.12.x from https://www.python.org/downloads/

During installation:
- **Check "Add Python to PATH"** (critical)
- Use default install location (`C:\Program Files\Python312\` or user install)

Verify after install:
```
python --version
# Expected: Python 3.12.x
```

---

## 2. Install FFmpeg

FFmpeg is required for audio extraction from video tweets and YouTube videos.

1. Download a Windows build from https://www.gyan.dev/ffmpeg/builds/ (get the "essentials" zip)
2. Extract the zip
3. Move or rename the extracted folder to `C:\ffmpeg` (so `C:\ffmpeg\bin\ffmpeg.exe` exists)
4. Add `C:\ffmpeg\bin` to your system PATH environment variable

Verify:
```
ffmpeg -version
```

The project expects `FFMPEG_PATH` to point to `C:\ffmpeg`. If you install elsewhere, set the `FFMPEG_PATH` environment variable in `.env` (see Step 6).

---

## 3. Copy the Project Folder

Copy the entire `ImportantDigest/` folder to the new machine's Desktop:
```
C:\Users\<USERNAME>\Desktop\ImportantDigest\
```

### Critical files to include (do NOT lose these):

| File/Folder | Why |
|---|---|
| `profile/chroma_db/vectors.json` | ~28 MB. Contains 757 OpenAI embedding chunks. Costs ~$0.02 to rebuild, but takes time. |
| `data/digest.db` | SQLite database with all processed items, scores, and full-text search index. |
| `profile/profile.json` | Your personal 4-domain profile. Hand-curated. |
| `cost_log.json` | Lifetime cost tracking history. |
| `output/` | All generated markdown summaries + digest_log.md + error_log.md. |
| `.env` | API keys. **Never commit this.** Copy manually or recreate (Step 6). |
| `profile/chroma_db/file_hashes.json` | File change hashes for incremental indexing. Optional — will rebuild on next index run. |

### Files that are safe to lose (auto-regenerated):
- `__pycache__/` directories
- `.pytest_cache/`
- `input/processed/` (already-processed input files)

---

## 4. Copy the ALL_FILES Folder

The profile system indexes documents from a separate folder for deep context:

```
C:\Users\<USERNAME>\Desktop\ALL_FILES\
```

This folder structure must exist:
```
ALL_FILES/
├── career/          (interview prep, resume, targets, etc.)
├── engineering/     (projects, architecture, ai_and_llm, workflows, etc.)
├── learning/        (ai, ml_and_quant, software_engineering, etc.)
└── trading/         (research, strategy, notes, etc.)
```

Each subfolder contains `.txt`, `.docx`, and `_README.txt` files that get indexed into the vector store for semantic profile search.

**If the path differs from the default**, set `ALL_FILES_DIR` in `.env`:
```
ALL_FILES_DIR=C:/Users/NewUsername/Desktop/ALL_FILES
```
Use **forward slashes** in this path. Backslashes break subprocess calls.

---

## 5. Install Python Dependencies

Open a terminal in the project directory and run:

```
cd C:\Users\<USERNAME>\Desktop\ImportantDigest
pip install -r requirements.txt
```

This installs:
| Package | Purpose |
|---|---|
| `anthropic` | Claude API (Sonnet for summarization, Haiku for relevance + connections + novelty) |
| `openai` | OpenAI text-embedding-3-small for vector store embeddings |
| `python-docx` | Read .docx files |
| `trafilatura` | Primary article extractor |
| `newspaper4k` | Fallback article extractor |
| `youtube-transcript-api` | YouTube transcript extraction (no download needed) |
| `yt-dlp` | Video/audio downloader for tweets and YouTube fallback |
| `openai-whisper` | Speech-to-text for downloaded audio (uses Google Speech API via speech_recognition) |
| `python-dotenv` | Load .env file for API keys |
| `numpy` | Vector math for cosine similarity in semantic search |
| `fastapi` | REST API framework |
| `uvicorn[standard]` | ASGI server for FastAPI |
| `httpx` | HTTP client (used in tests) |

### Additional system package (may be needed):
```
pip install speechrecognition
```
This is a dependency of the whisper/audio transcription path. If `openai-whisper` doesn't pull it in, install manually.

### Verify yt-dlp installed to PATH:
```
yt-dlp --version
```
If this fails, find where pip installed it. On Windows it's typically:
```
C:\Users\<USERNAME>\AppData\Roaming\Python\Python312\Scripts\yt-dlp.exe
```
The project defaults to this path. If different, set `YTDLP_PATH` in `.env`.

---

## 6. Create the `.env` File

Create `C:\Users\<USERNAME>\Desktop\ImportantDigest\.env` with:

```
ANTHROPIC_API_KEY=sk-ant-api03-YOUR_KEY_HERE
OPENAI_API_KEY=sk-proj-YOUR_KEY_HERE

# --- Cost Guardrails ---
SESSION_BUDGET_USD=1.00
PER_ITEM_MAX_USD=0.25
MAX_CONTENT_CHARS=30000
```

### Required API keys:
1. **Anthropic API key** — Get from https://console.anthropic.com/settings/keys
   - Used for: Sonnet 4.5 (summarization), Haiku 4.5 (relevance scoring + connection analysis)
   - Cost: ~$0.003/item typical
2. **OpenAI API key** — Get from https://platform.openai.com/api-keys
   - Used for: text-embedding-3-small (vector store embeddings only)
   - Cost: ~$0.00002/query, negligible

### Optional overrides (only add if paths differ from defaults):
```
ALL_FILES_DIR=C:/Users/NewUsername/Desktop/ALL_FILES
FFMPEG_PATH=C:\ffmpeg
YTDLP_PATH=C:\Users\NewUsername\AppData\Roaming\Python\Python312\Scripts\yt-dlp.exe
MIN_RELEVANCE_SCORE=0
```

---

## 7. Update Hardcoded Username Path (if username changed)

If the new machine has a different Windows username, the default `ALL_FILES_DIR` in `config.py` line 56 won't match:

```python
ALL_FILES_DIR = Path(os.getenv("ALL_FILES_DIR", "C:/Users/Patrick Milano/Desktop/ALL_FILES"))
```

**Fix**: Either:
- (A) Set `ALL_FILES_DIR` in `.env` (recommended — no code change needed), OR
- (B) Edit `config.py` line 56 to use the new username

---

## 8. Verify the Setup

Run these commands in order from the project directory:

### 8a. Run the test suite
```
python -m pytest tests/ -v
```
Expected: **409 tests passed**, 0 failed. All tests use mocks — no API keys or network needed.

### 8b. Check database
```
python main.py --stats
```
Should show your existing items if you copied `data/digest.db`.

### 8c. Test search
```
python main.py --search "AI"
```
Should return results from the database.

### 8d. Test the full pipeline with a single URL
```
python main.py --url "https://en.wikipedia.org/wiki/Artificial_intelligence"
```
This will:
1. Extract the article content (trafilatura)
2. Validate extraction quality (Gate 1)
3. Summarize with Claude Sonnet (Call 1, ~$0.002)
4. Score relevance with Haiku (Call 2, ~$0.0003)
5. Analyze connections with Haiku (Call 3, ~$0.0003)
6. Score novelty with Haiku (Call 4, ~$0.0003, conditional)
7. Save markdown to `output/`, entry to `digest.db`, append to `digest_log.md`

If this succeeds, everything is working.

### 8e. Test the API server
```
python -m api.app
```
Then open http://127.0.0.1:8000/docs in a browser. Swagger UI should load with all 10 endpoints.

### 8f. Test the web dashboard
Requires Node.js (install via `winget install OpenJS.NodeJS.LTS` if not installed):
```
cd web
npm install
npm run dev
```
Then open http://localhost:3000 in a browser. The dark-themed dashboard should load.

---

## 9. Rebuild the Vector Store (only if vectors.json was lost)

If you lost `profile/chroma_db/vectors.json`, rebuild it:

```python
python -c "
import sys; sys.stdout.reconfigure(encoding='utf-8')
from profile.profile_manager import ProfileManager
pm = ProfileManager()
pm.index_all_documents()
print(f'Indexed {pm.collection.count()} chunks')
"
```

This scans `ALL_FILES/` and embeds all `.txt`, `.docx`, and `_README.txt` files using OpenAI text-embedding-3-small. Takes ~2 minutes and costs ~$0.02. Creates `vectors.json` (~28 MB) and `file_hashes.json`.

---

## 10. Project Usage Quick Reference

### Process content
```
python main.py                                # Scan input/ folder
python main.py --url "https://example.com"    # Single URL
python main.py --text "Some content..."       # Raw text
python main.py --file path/to/file.txt        # Specific file
python main.py --dry-run                      # Preview costs, no API calls
```

### Query the database
```
python main.py --search "AI capex"            # Full-text search
python main.py --list                         # All items
python main.py --list --min-score 8           # Must-reads only
python main.py --list --domain trading        # By domain
python main.py --list --since 2026-02-01      # By date
python main.py --stats                        # Summary stats
python main.py --rescore-novelty              # Score existing items for novelty
```

### Run the API server
```
python -m api.app                             # Starts on http://127.0.0.1:8000
```

---

## Architecture Summary (for model context)

The pipeline processes content in 4 AI calls with a two-call security separation:

```
Input → Classify → Extract → [Gate 1: Quality Check] → Summarize (Sonnet, no profile)
  → [Gate 2: Usability Check] → Score Relevance (Haiku, profile + summary only)
  → Analyze Connections (Haiku, profile + summary)
  → Score Novelty (Haiku, conditional) → Save (markdown + DB + log + topic suggestions)
```

- **Gate 1** catches garbage content (JS walls, paywalls, captchas, empty extractions) before any API spend
- **Gate 2** catches unusable summaries ("Extraction Failed") and skips Calls 2-4 but still saves
- **Two-call separation**: Raw untrusted content from the internet NEVER shares context with profile data. Call 1 sees only raw content. Calls 2-4 see only the sanitized summary + profile.
- **Call 4 (Novelty)**: Algorithmic pre-screen (free) + conditional Haiku call only when novelty >= 0.3
- **Cost**: ~$0.003-0.004/item typical (Sonnet + 2-3x Haiku)
- **Budget**: $1.00/session, $0.25/item caps enforced by CostTracker

### Key state files
| File | Portable | Purpose |
|---|---|---|
| `.env` | Must recreate with new keys | API keys + config overrides |
| `profile/profile.json` | Yes, copy | Personal profile (4 domains) |
| `profile/chroma_db/vectors.json` | Yes, copy (or rebuild) | 757 embedded document chunks |
| `data/digest.db` | Yes, copy | All processed items + FTS index |
| `cost_log.json` | Yes, copy | Lifetime cost history |
| `output/*.md` | Yes, copy | Generated summaries |
| `output/digest_log.md` | Yes, copy | Running digest log |
