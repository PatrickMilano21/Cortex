"""Tests for main.py - slugify, markdown generation, digest log, error log, and content validation."""
from pathlib import Path
from main import slugify, generate_markdown, append_to_digest_log, append_to_error_log, validate_extraction


class TestSlugify:

    def test_basic(self):
        assert slugify("Hello World") == "hello-world"

    def test_special_chars(self):
        assert slugify("Claude-Mem: Persistent Memory!") == "claude-mem-persistent-memory"

    def test_multiple_spaces(self):
        assert slugify("too   many   spaces") == "too-many-spaces"

    def test_truncation(self):
        long_title = "a" * 100
        slug = slugify(long_title)
        assert len(slug) <= 60

    def test_trailing_dash_stripped(self):
        # If truncation lands on a dash, it should be stripped
        result = slugify("a" * 59 + "-extra")
        assert not result.endswith("-")

    def test_empty_string(self):
        assert slugify("") == ""


class TestGenerateMarkdown:

    def test_basic_output(self):
        item = {
            "url": "https://x.com/user/status/123",
            "type": "tweet",
            "has_video": False,
        }
        summary = {
            "title": "Test Tweet Summary",
            "summary": "This is a test summary.",
            "takeaways": ["Point 1", "Point 2"],
            "tags": ["#AI", "#Test"],
        }
        md = generate_markdown(item, summary)
        assert "# Test Tweet Summary" in md
        assert "https://x.com/user/status/123" in md
        assert "tweet" in md
        assert "- Point 1" in md
        assert "- Point 2" in md
        assert "#AI #Test" in md

    def test_video_no_transcript(self):
        item = {
            "url": "https://x.com/user/status/123",
            "type": "tweet",
            "has_video": True,
            "video_transcript": None,
        }
        summary = {
            "title": "Video Tweet",
            "summary": "A tweet with a video.",
            "takeaways": ["Visual demo"],
            "tags": ["#Video"],
        }
        md = generate_markdown(item, summary)
        assert "contains video" in md
        assert "Visual demo / no speech detected" in md

    def test_video_with_transcript(self):
        item = {
            "url": "https://x.com/user/status/123",
            "type": "tweet",
            "has_video": True,
            "video_transcript": "Hello this is the transcript",
        }
        summary = {
            "title": "Video Tweet",
            "summary": "A tweet with a video.",
            "takeaways": ["Info from video"],
            "tags": ["#Video"],
        }
        md = generate_markdown(item, summary)
        assert "contains video" in md
        assert "Transcribed" in md

    def test_text_source_fallback(self):
        item = {
            "source": "favorites.txt",
            "type": "text",
            "has_video": False,
        }
        summary = {
            "title": "Text Item",
            "summary": "Summary of text.",
            "takeaways": [],
            "tags": [],
        }
        md = generate_markdown(item, summary)
        assert "favorites.txt" in md

    def test_connections_section(self):
        item = {"url": "https://example.com/test", "type": "link", "has_video": False}
        summary = {
            "title": "Test Article",
            "summary": "A test summary.",
            "takeaways": ["Point 1"],
            "tags": ["#test"],
        }
        connections = {
            "project_connections": [
                {"project": "ImportantDigest", "suggestion": "Apply re-ranking to vector search"},
                {"project": "Morning Report", "suggestion": "Use hybrid search for sources"},
            ],
            "trend_signal": "RAG optimization shifting to generation-aware pipelines.",
        }
        md = generate_markdown(item, summary, connections=connections)
        assert "## How This Could Help" in md
        assert "**ImportantDigest**" in md
        assert "Apply re-ranking to vector search" in md
        assert "**Morning Report**" in md
        assert "**Trend Signal:**" in md
        assert "generation-aware" in md

    def test_connections_section_omitted_when_empty(self):
        item = {"url": "https://example.com/test", "type": "link", "has_video": False}
        summary = {
            "title": "Test Article",
            "summary": "A test summary.",
            "takeaways": ["Point 1"],
            "tags": ["#test"],
        }
        connections = {"project_connections": [], "trend_signal": ""}
        md = generate_markdown(item, summary, connections=connections)
        assert "## How This Could Help" not in md

    def test_connections_section_none(self):
        item = {"url": "https://example.com/test", "type": "link", "has_video": False}
        summary = {
            "title": "Test Article",
            "summary": "A test summary.",
            "takeaways": [],
            "tags": [],
        }
        md = generate_markdown(item, summary, connections=None)
        assert "## How This Could Help" not in md

    def test_connections_trend_only(self):
        item = {"url": "https://example.com/test", "type": "link", "has_video": False}
        summary = {
            "title": "Test Article",
            "summary": "A test summary.",
            "takeaways": [],
            "tags": [],
        }
        connections = {
            "project_connections": [],
            "trend_signal": "Emerging trend in AI safety.",
        }
        md = generate_markdown(item, summary, connections=connections)
        assert "## How This Could Help" in md
        assert "**Trend Signal:**" in md


class TestAppendToDigestLog:

    def test_creates_new_log(self, tmp_path):
        log_path = tmp_path / "digest_log.md"
        item = {"url": "https://example.com/test", "type": "link"}
        summary = {"title": "Test Article", "summary": "A test summary sentence. Second sentence."}
        append_to_digest_log(item, summary, None, None, 0.0105, log_path)
        assert log_path.exists()
        content = log_path.read_text(encoding="utf-8")
        assert "# ImportantDigest" in content
        assert "### Test Article" in content
        assert "$0.0105" in content

    def test_appends_to_existing(self, tmp_path):
        log_path = tmp_path / "digest_log.md"
        item = {"url": "https://example.com/1", "type": "link"}
        summary1 = {"title": "First", "summary": "First summary."}
        summary2 = {"title": "Second", "summary": "Second summary."}
        append_to_digest_log(item, summary1, None, None, 0.01, log_path)
        append_to_digest_log(item, summary2, None, None, 0.02, log_path)
        content = log_path.read_text(encoding="utf-8")
        assert "### First" in content
        assert "### Second" in content

    def test_includes_connections(self, tmp_path):
        log_path = tmp_path / "digest_log.md"
        item = {"url": "https://example.com/test", "type": "link"}
        summary = {"title": "Test", "summary": "Summary."}
        connections = {
            "project_connections": [
                {"project": "ImportantDigest", "suggestion": "Do thing"},
            ],
            "trend_signal": "Emerging trend.",
        }
        relevance = {"score": 8, "priority": "must-read"}
        append_to_digest_log(item, summary, relevance, connections, 0.01, log_path)
        content = log_path.read_text(encoding="utf-8")
        assert "Projects: ImportantDigest" in content
        assert "Trend: Emerging trend." in content
        assert "8/10 must-read" in content


class TestAppendToErrorLog:

    def test_creates_new_log(self, tmp_path):
        log_path = tmp_path / "error_log.md"
        item = {"url": "https://x.com/user/status/123", "type": "tweet", "source": "favorites.txt"}
        error = ConnectionError("Failed to establish connection to syndication API")
        append_to_error_log(item, error, log_path)
        assert log_path.exists()
        content = log_path.read_text(encoding="utf-8")
        assert "# ImportantDigest" in content
        assert "### [Failed] https://x.com/user/status/123" in content
        assert "tweet" in content

    def test_appends_to_existing(self, tmp_path):
        log_path = tmp_path / "error_log.md"
        item1 = {"url": "https://example.com/1", "type": "link"}
        item2 = {"url": "https://example.com/2", "type": "link"}
        append_to_error_log(item1, ValueError("bad value"), log_path)
        append_to_error_log(item2, TimeoutError("timed out"), log_path)
        content = log_path.read_text(encoding="utf-8")
        assert "### [Failed] https://example.com/1" in content
        assert "### [Failed] https://example.com/2" in content

    def test_includes_error_details(self, tmp_path):
        log_path = tmp_path / "error_log.md"
        item = {"url": "https://example.com/test", "type": "link", "source": "bookmarks.html"}
        error = ConnectionError("Failed to establish connection to syndication API")
        append_to_error_log(item, error, log_path)
        content = log_path.read_text(encoding="utf-8")
        assert "ConnectionError" in content
        assert "Failed to establish connection to syndication API" in content
        assert "Source file: bookmarks.html" in content


class TestValidateExtraction:
    """Tests for the pre-summarization quality gate."""

    # --- Valid content passes ---

    def test_valid_article(self):
        item = {"type": "link", "extracted_text": "A" * 300}
        valid, reason = validate_extraction(item)
        assert valid is True
        assert reason == ""

    def test_valid_tweet(self):
        item = {"type": "tweet", "extracted_text": "This is a real tweet with content"}
        valid, _ = validate_extraction(item)
        assert valid is True

    def test_valid_video(self):
        item = {"type": "video", "extracted_text": "Transcript of the video content here with enough chars"}
        valid, _ = validate_extraction(item)
        assert valid is True

    def test_valid_text(self):
        item = {"type": "text", "extracted_text": "User provided text"}
        valid, _ = validate_extraction(item)
        assert valid is True

    # --- Empty / None / whitespace ---

    def test_empty_text(self):
        item = {"type": "link", "extracted_text": ""}
        valid, reason = validate_extraction(item)
        assert valid is False
        assert "Empty" in reason

    def test_none_text(self):
        item = {"type": "link", "extracted_text": None}
        valid, reason = validate_extraction(item)
        assert valid is False
        assert "Empty" in reason

    def test_missing_text(self):
        item = {"type": "link"}
        valid, reason = validate_extraction(item)
        assert valid is False
        assert "Empty" in reason

    def test_whitespace_only(self):
        item = {"type": "link", "extracted_text": "   \n\t  "}
        valid, reason = validate_extraction(item)
        assert valid is False
        assert "Empty" in reason

    # --- Failure prefix at start ---

    def test_failure_prefix_could_not_extract(self):
        item = {"type": "link", "extracted_text": "[Could not extract article content from url]"}
        valid, reason = validate_extraction(item)
        assert valid is False
        assert "Extraction failure" in reason

    def test_failure_prefix_could_not_parse(self):
        item = {"type": "link", "extracted_text": "[Could not parse content from page]"}
        valid, reason = validate_extraction(item)
        assert valid is False
        assert "Extraction failure" in reason

    def test_failure_prefix_video_detected(self):
        item = {"type": "video", "extracted_text": "[Video detected but could not extract transcript]"}
        valid, reason = validate_extraction(item)
        assert valid is False
        assert "Extraction failure" in reason

    # --- Failure prefix in short text ---

    def test_failure_prefix_in_short_text(self):
        # Title + failure message, under 300 chars total
        text = "Some Title\n[Could not extract article content from url]"
        item = {"type": "link", "extracted_text": text}
        valid, reason = validate_extraction(item)
        assert valid is False
        assert "Short content" in reason

    # --- Failure prefix in long text passes (key edge case) ---

    def test_failure_prefix_in_long_text_passes(self):
        # Real tweet content + embedded URL failure appended — should still pass
        real_content = "A" * 400
        text = real_content + "\n[Could not extract article content from url]"
        item = {"type": "tweet", "extracted_text": text}
        valid, _ = validate_extraction(item)
        assert valid is True

    # --- Below minimum length by type ---

    def test_link_below_min(self):
        item = {"type": "link", "extracted_text": "A" * 199}
        valid, reason = validate_extraction(item)
        assert valid is False
        assert "too short" in reason
        assert "200" in reason

    def test_tweet_below_min(self):
        item = {"type": "tweet", "extracted_text": "A" * 19}
        valid, reason = validate_extraction(item)
        assert valid is False
        assert "too short" in reason

    def test_video_below_min(self):
        item = {"type": "video", "extracted_text": "A" * 49}
        valid, reason = validate_extraction(item)
        assert valid is False
        assert "too short" in reason

    def test_text_below_min(self):
        item = {"type": "text", "extracted_text": "A" * 9}
        valid, reason = validate_extraction(item)
        assert valid is False
        assert "too short" in reason

    def test_link_at_min_passes(self):
        item = {"type": "link", "extracted_text": "A" * 200}
        valid, _ = validate_extraction(item)
        assert valid is True

    # --- Garbage patterns ---

    def test_js_wall(self):
        item = {"type": "link", "extracted_text": "JavaScript is not available. " + "A" * 300}
        valid, reason = validate_extraction(item)
        assert valid is False
        assert "javascript is not available" in reason

    def test_js_disabled(self):
        item = {"type": "link", "extracted_text": "JavaScript is disabled in your browser. " + "A" * 300}
        valid, reason = validate_extraction(item)
        assert valid is False
        assert "javascript is disabled" in reason

    def test_paywall(self):
        item = {"type": "link", "extracted_text": "Subscribe to continue reading this article. " + "A" * 300}
        valid, reason = validate_extraction(item)
        assert valid is False
        assert "subscribe to continue reading" in reason

    def test_paywall_premium(self):
        item = {"type": "link", "extracted_text": "This article is for premium subscribers only. " + "A" * 300}
        valid, reason = validate_extraction(item)
        assert valid is False
        assert "premium subscribers" in reason

    def test_captcha(self):
        item = {"type": "link", "extracted_text": "Please verify you are a human before continuing. " + "A" * 300}
        valid, reason = validate_extraction(item)
        assert valid is False
        assert "verify you are a human" in reason

    def test_access_denied(self):
        item = {"type": "link", "extracted_text": "403 Forbidden\nYou don't have access. " + "A" * 300}
        valid, reason = validate_extraction(item)
        assert valid is False
        assert "403 forbidden" in reason

    def test_cookie_only(self):
        item = {"type": "link", "extracted_text": "We use cookies to improve your experience. Accept all cookies to proceed. " + "A" * 300}
        valid, reason = validate_extraction(item)
        assert valid is False
        assert "Cookie consent" in reason

    # --- Garbage pattern deep in article passes ---

    def test_garbage_pattern_after_500_chars(self):
        # Article that mentions "subscribe to continue reading" deep in the body
        long_prefix = "A" * 501
        item = {"type": "link", "extracted_text": long_prefix + " Subscribe to continue reading "}
        valid, _ = validate_extraction(item)
        assert valid is True

    # --- Case-insensitive matching ---

    def test_case_insensitive(self):
        item = {"type": "link", "extracted_text": "JAVASCRIPT IS NOT AVAILABLE " + "A" * 300}
        valid, reason = validate_extraction(item)
        assert valid is False
        assert "javascript is not available" in reason

    # --- Unknown type defaults to LINK threshold ---

    def test_unknown_type_uses_link_threshold(self):
        item = {"type": "unknown_type", "extracted_text": "A" * 199}
        valid, reason = validate_extraction(item)
        assert valid is False
        assert "200" in reason


class TestSummaryUsable:
    """Tests for the post-summarization Gate 2 logic."""

    def test_extraction_failed_not_usable(self):
        summary = {"title": "Extraction Failed", "summary": "Could not extract content."}
        usable = (
            summary.get("title") not in ("Extraction Failed", "Summarization Failed", "")
            and bool(summary.get("summary"))
        )
        assert usable is False

    def test_summarization_failed_not_usable(self):
        summary = {"title": "Summarization Failed", "summary": ""}
        usable = (
            summary.get("title") not in ("Extraction Failed", "Summarization Failed", "")
            and bool(summary.get("summary"))
        )
        assert usable is False

    def test_empty_title_and_summary_not_usable(self):
        summary = {"title": "", "summary": ""}
        usable = (
            summary.get("title") not in ("Extraction Failed", "Summarization Failed", "")
            and bool(summary.get("summary"))
        )
        assert usable is False

    def test_normal_summary_is_usable(self):
        summary = {"title": "AI Trading Systems", "summary": "An article about AI in trading."}
        usable = (
            summary.get("title") not in ("Extraction Failed", "Summarization Failed", "")
            and bool(summary.get("summary"))
        )
        assert usable is True


class TestGenerateMarkdownNovelty:

    def test_novelty_section_included(self):
        item = {"url": "https://example.com/test", "type": "link", "has_video": False}
        summary = {
            "title": "Quantum Computing Breakthrough",
            "summary": "New advances in quantum computing.",
            "takeaways": ["Point 1"],
            "tags": ["#quantum"],
        }
        novelty = {
            "score": 8,
            "new_topics": ["quantum computing", "post-quantum crypto"],
            "reason": "Entirely new domain for user.",
        }
        md = generate_markdown(item, summary, novelty=novelty)
        assert "## Novelty" in md
        assert "8/10" in md
        assert "quantum computing" in md
        assert "post-quantum crypto" in md
        assert "Entirely new domain" in md

    def test_novelty_section_omitted_when_zero(self):
        item = {"url": "https://example.com/test", "type": "link", "has_video": False}
        summary = {
            "title": "Test",
            "summary": "Test summary.",
            "takeaways": [],
            "tags": [],
        }
        novelty = {"score": 0, "new_topics": [], "reason": ""}
        md = generate_markdown(item, summary, novelty=novelty)
        assert "## Novelty" not in md

    def test_novelty_section_omitted_when_none(self):
        item = {"url": "https://example.com/test", "type": "link", "has_video": False}
        summary = {
            "title": "Test",
            "summary": "Test summary.",
            "takeaways": [],
            "tags": [],
        }
        md = generate_markdown(item, summary, novelty=None)
        assert "## Novelty" not in md


class TestDigestLogNovelty:

    def test_includes_novelty(self, tmp_path):
        log_path = tmp_path / "digest_log.md"
        item = {"url": "https://example.com/test", "type": "link"}
        summary = {"title": "Test", "summary": "Test summary."}
        novelty = {"score": 7, "new_topics": ["quantum"], "reason": "New domain."}
        append_to_digest_log(item, summary, None, None, 0.01, log_path, novelty=novelty)
        content = log_path.read_text(encoding="utf-8")
        assert "Novelty: 7/10" in content
        assert "quantum" in content

    def test_no_novelty_when_zero(self, tmp_path):
        log_path = tmp_path / "digest_log.md"
        item = {"url": "https://example.com/test", "type": "link"}
        summary = {"title": "Test", "summary": "Test summary."}
        novelty = {"score": 0, "new_topics": [], "reason": ""}
        append_to_digest_log(item, summary, None, None, 0.01, log_path, novelty=novelty)
        content = log_path.read_text(encoding="utf-8")
        assert "Novelty:" not in content
