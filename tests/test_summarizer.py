"""Tests for summarize/summarizer.py - response parsing and cost guardrails."""
from summarize.summarizer import _parse_response, summarize_content


class TestParseResponse:
    """Test Claude response parsing logic."""

    def test_full_response(self, mock_claude_response):
        result = _parse_response(mock_claude_response)

        assert result["title"] == "Claude-Mem: Persistent Memory for Claude"
        assert "persistent memory" in result["summary"].lower()
        assert len(result["takeaways"]) == 4
        assert "persistent memory" in result["takeaways"][0].lower()
        assert "#ai" in result["tags"]
        assert "#claude" in result["tags"]
        assert result["raw_response"] == mock_claude_response

    def test_empty_response(self):
        result = _parse_response("")
        assert result["title"] == ""
        assert result["summary"] == ""
        assert result["takeaways"] == []
        assert result["tags"] == []

    def test_partial_response_title_only(self):
        raw = "## Title\nSome Title\n\n## Summary\n"
        result = _parse_response(raw)
        assert result["title"] == "Some Title"

    def test_tags_parsed_correctly(self):
        raw = "## Tags\n#AI #LLM #Research #DeepLearning"
        result = _parse_response(raw)
        assert result["tags"] == ["#ai", "#llm", "#research", "#dl"]

    def test_tag_alias_normalization(self):
        raw = "## Tags\n#ArtificialIntelligence #MachineLearning #LargeLanguageModels #Python"
        result = _parse_response(raw)
        assert "#ai" in result["tags"]
        assert "#ml" in result["tags"]
        assert "#llm" in result["tags"]
        assert "#python" in result["tags"]

    def test_tag_deduplication(self):
        raw = "## Tags\n#AI #ai #Ai"
        result = _parse_response(raw)
        assert result["tags"] == ["#ai"]


class TestSummarizeContentGuardrails:
    """Test that cost guardrails prevent API calls when appropriate."""

    def test_empty_text_returns_extraction_failed(self):
        result = summarize_content(text="", source_url="test")
        assert result["title"] == "Extraction Failed"
        assert result["skipped"] is False

    def test_failed_extraction_text_returns_early(self):
        result = summarize_content(text="[Could not extract content]", source_url="test")
        assert result["title"] == "Extraction Failed"
        assert result["skipped"] is False
