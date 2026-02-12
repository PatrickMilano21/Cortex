import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

PROJECT_DIR = Path(__file__).parent
INPUT_DOCX = PROJECT_DIR / "TwitterLinks.docx"
OUTPUT_DIR = PROJECT_DIR / "output"
OUTPUT_DIR.mkdir(exist_ok=True)

ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
CLAUDE_MODEL = "claude-sonnet-4-5-20250929"
HAIKU_MODEL = "claude-haiku-4-5-20251001"
OPENAI_EMBED_MODEL = "text-embedding-3-small"

# --- Cost Guardrails ---
# Pricing per million tokens (Claude Sonnet 4.5)
COST_PER_M_INPUT_TOKENS = 3.00
COST_PER_M_OUTPUT_TOKENS = 15.00

# Pricing per million tokens (Claude Haiku 4.5) - used for relevance scoring
HAIKU_COST_PER_M_INPUT = 1.00
HAIKU_COST_PER_M_OUTPUT = 5.00

# Session budget: stop processing if total cost exceeds this (in USD)
SESSION_BUDGET_USD = float(os.getenv("SESSION_BUDGET_USD", "1.00"))

# Per-item cap: skip an item if its estimated input alone would exceed this (in USD)
PER_ITEM_MAX_USD = float(os.getenv("PER_ITEM_MAX_USD", "0.25"))

# Max characters of extracted content to send to Claude (controls input size)
MAX_CONTENT_CHARS = int(os.getenv("MAX_CONTENT_CHARS", "30000"))

# Max output tokens per summarization call
MAX_OUTPUT_TOKENS = 2000

VIDEO_DOMAINS = [
    "youtube.com", "youtu.be", "vimeo.com",
    "dailymotion.com", "twitch.tv",
]

TWEET_DOMAINS = ["x.com", "twitter.com"]

# Tool paths (pip installs to user scripts dir on Windows)
YTDLP_PATH = os.getenv(
    "YTDLP_PATH",
    str(Path.home() / "AppData" / "Roaming" / "Python" / "Python312" / "Scripts" / "yt-dlp.exe"),
)
FFMPEG_PATH = os.getenv("FFMPEG_PATH", r"C:\ffmpeg")

# --- Profile System ---
PROFILE_DIR = PROJECT_DIR / "profile"
PROFILE_JSON = PROFILE_DIR / "profile.json"
ALL_FILES_DIR = Path(os.getenv("ALL_FILES_DIR", "C:/Users/Patrick Milano/Desktop/ALL_FILES"))
PROFILE_DOCUMENTS_DIR = ALL_FILES_DIR  # indexer reads from ALL_FILES
CHROMA_DB_DIR = PROFILE_DIR / "chroma_db"

# Minimum relevance score to include in output (0 = include everything)
MIN_RELEVANCE_SCORE = int(os.getenv("MIN_RELEVANCE_SCORE", "0"))

# --- Digest Log ---
DIGEST_LOG = OUTPUT_DIR / "digest_log.md"
ERROR_LOG = OUTPUT_DIR / "error_log.md"

# --- Data Layer ---
DB_PATH = PROJECT_DIR / "data" / "digest.db"

# --- Input System ---
INPUT_DIR = PROJECT_DIR / "input"
INPUT_PROCESSED_DIR = INPUT_DIR / "processed"

# --- Chat System ---
CHAT_SUMMARY_THRESHOLD = 4
CHAT_DEFAULT_MODEL = "haiku"
CHAT_PROCEDURAL_PATH = PROJECT_DIR / "chat" / "procedural.json"
