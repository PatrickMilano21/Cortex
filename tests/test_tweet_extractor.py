"""Tests for extract/tweet_extractor.py - tweet content extraction."""
from unittest.mock import patch, MagicMock, call
from extract.tweet_extractor import (
    _extract_tweet_id,
    _extract_entity_urls,
    _syndication_api,
    _syndication_api_raw,
)


class TestExtractTweetId:
    """Test tweet ID extraction from various URL formats."""

    def test_standard_x_url(self):
        assert _extract_tweet_id("https://x.com/user/status/2017989926428778985") == "2017989926428778985"

    def test_twitter_url(self):
        assert _extract_tweet_id("https://twitter.com/user/status/123456789") == "123456789"

    def test_with_query_params(self):
        assert _extract_tweet_id("https://x.com/user/status/123456789?s=20") == "123456789"

    def test_mobile_url(self):
        assert _extract_tweet_id("https://mobile.x.com/user/status/999999999") == "999999999"

    def test_no_status(self):
        assert _extract_tweet_id("https://x.com/user") is None

    def test_not_a_tweet(self):
        assert _extract_tweet_id("https://example.com/article") is None

    def test_id_ending_in_zero(self):
        """Regression test: IDs ending in 0 must be preserved."""
        assert _extract_tweet_id("https://x.com/user/status/2019106821244612810") == "2019106821244612810"


class TestSyndicationApiParsing:
    """Test parsing of syndication API responses using mocked HTTP calls."""

    @patch("extract.tweet_extractor._syndication_api_raw")
    def test_text_only_tweet(self, mock_raw, syndication_text_only):
        mock_raw.return_value = syndication_text_only

        result = _syndication_api("2017742741636321619")
        assert result is not None
        assert "@bcherny" in result["text"]
        assert "Claude Code" in result["text"]
        assert result["has_video"] is False
        assert result["embedded_urls"] == []

    @patch("extract.tweet_extractor._syndication_api_raw")
    def test_image_tweet(self, mock_raw, syndication_image_tweet):
        mock_raw.return_value = syndication_image_tweet

        result = _syndication_api("2017989926428778985")
        assert result is not None
        assert "@hasantoxr" in result["text"]
        assert result["has_video"] is False  # photo, not video

    @patch("extract.tweet_extractor._syndication_api_raw")
    def test_video_tweet_detected(self, mock_raw, syndication_video_tweet):
        mock_raw.return_value = syndication_video_tweet

        result = _syndication_api("2019669383191359612")
        assert result is not None
        assert result["has_video"] is True
        assert "@ai_for_success" in result["text"]

    @patch("extract.tweet_extractor._syndication_api_raw")
    def test_link_tweet_extracts_urls(self, mock_raw, syndication_link_tweet):
        mock_raw.return_value = syndication_link_tweet

        result = _syndication_api("9999999999")
        assert result is not None
        assert len(result["embedded_urls"]) == 1
        assert "arxiv.org" in result["embedded_urls"][0]

    @patch("extract.tweet_extractor._syndication_api_raw")
    def test_quoted_tweet_included(self, mock_raw, syndication_quoted_tweet):
        # First call: outer tweet; second call: QT fetch
        mock_raw.side_effect = [syndication_quoted_tweet, None]

        result = _syndication_api("8888888888")
        assert result is not None
        assert "AnthropicAI" in result["text"]
        assert "alignment paper" in result["text"]

    @patch("extract.tweet_extractor._syndication_api_raw")
    def test_filters_out_twitter_urls(self, mock_raw):
        """Embedded URLs from x.com/twitter.com should be excluded."""
        data = {
            "text": "Check this thread",
            "user": {"name": "User", "screen_name": "testuser"},
            "entities": {
                "urls": [
                    {"expanded_url": "https://x.com/user/status/111"},
                    {"expanded_url": "https://arxiv.org/paper"},
                ],
            },
            "mediaDetails": [],
        }
        mock_raw.return_value = data

        result = _syndication_api("7777777777")
        assert len(result["embedded_urls"]) == 1
        assert "arxiv.org" in result["embedded_urls"][0]

    @patch("extract.tweet_extractor._syndication_api_raw")
    def test_api_404_returns_none(self, mock_raw):
        mock_raw.return_value = None

        result = _syndication_api("0000000000")
        assert result is None

    @patch("extract.tweet_extractor._syndication_api_raw")
    def test_api_network_error_returns_none(self, mock_raw):
        mock_raw.side_effect = Exception("Connection refused")
        result = _syndication_api("0000000000")
        assert result is None


class TestExtractEntityUrls:
    """Test the _extract_entity_urls helper."""

    def test_extracts_urls_from_urls_array(self):
        entities = {"urls": [{"expanded_url": "https://arxiv.org/abs/123"}]}
        assert _extract_entity_urls(entities) == ["https://arxiv.org/abs/123"]

    def test_extracts_urls_from_media_array(self):
        entities = {"media": [{"expanded_url": "https://example.com/video"}]}
        assert _extract_entity_urls(entities) == ["https://example.com/video"]

    def test_filters_x_and_twitter_urls(self):
        entities = {
            "urls": [
                {"expanded_url": "https://x.com/user/status/123"},
                {"expanded_url": "https://twitter.com/user/status/456"},
                {"expanded_url": "https://example.com/article"},
            ],
        }
        result = _extract_entity_urls(entities)
        assert result == ["https://example.com/article"]

    def test_allows_x_article_urls_through(self):
        entities = {
            "urls": [
                {"expanded_url": "https://x.com/i/article/1234567890"},
            ],
        }
        result = _extract_entity_urls(entities)
        assert result == ["https://x.com/i/article/1234567890"]

    def test_empty_entities(self):
        assert _extract_entity_urls({}) == []

    def test_skips_empty_expanded_url(self):
        entities = {"urls": [{"expanded_url": ""}, {"expanded_url": None}]}
        assert _extract_entity_urls(entities) == []


class TestQuotedTweetExtraction:
    """Test expanded quoted tweet handling in _syndication_api."""

    @patch("extract.tweet_extractor._syndication_api_raw")
    def test_qt_urls_extracted(self, mock_raw, syndication_qt_with_urls,
                               syndication_qt_with_urls_full):
        """URLs from quoted tweet entities appear in embedded_urls."""
        # First call: outer tweet; second call: QT fetch
        mock_raw.side_effect = [syndication_qt_with_urls, syndication_qt_with_urls_full]

        result = _syndication_api("1111111111")
        assert result is not None
        assert "https://arxiv.org/abs/2501.99999" in result["embedded_urls"]

    @patch("extract.tweet_extractor._syndication_api_raw")
    def test_qt_full_text_replaces_truncated(self, mock_raw, syndication_qt_with_urls,
                                             syndication_qt_with_urls_full):
        """Full QT text replaces truncated text."""
        mock_raw.side_effect = [syndication_qt_with_urls, syndication_qt_with_urls_full]

        result = _syndication_api("1111111111")
        # Full text includes "is now available on arxiv" which isn't in the truncated version
        assert "is now available on arxiv" in result["text"]

    @patch("extract.tweet_extractor._syndication_api_raw")
    def test_qt_video_detected(self, mock_raw, syndication_qt_with_video,
                               syndication_qt_with_video_full):
        """Video in quoted tweet sets has_video and qt_video_url."""
        mock_raw.side_effect = [syndication_qt_with_video, syndication_qt_with_video_full]

        result = _syndication_api("1111111111")
        assert result is not None
        assert result["has_video"] is True
        assert result["qt_video_url"] == "https://x.com/builder_dev/status/6666666666"

    @patch("extract.tweet_extractor._syndication_api_raw")
    def test_qt_fetch_failure_falls_back(self, mock_raw, syndication_quoted_tweet):
        """If QT fetch fails, use original truncated text."""
        mock_raw.side_effect = [syndication_quoted_tweet, None]

        result = _syndication_api("8888888888")
        assert result is not None
        assert "AnthropicAI" in result["text"]
        assert "alignment paper" in result["text"]

    @patch("extract.tweet_extractor._syndication_api_raw")
    def test_qt_without_id_str(self, mock_raw, syndication_qt_no_id):
        """QT without id_str skips the fetch, no crash."""
        mock_raw.return_value = syndication_qt_no_id

        result = _syndication_api("9999999999")
        assert result is not None
        assert "trader_x" in result["text"]
        assert "Some opinion about markets" in result["text"]
        # Should have only one call (outer tweet), no QT fetch
        mock_raw.assert_called_once()

    @patch("extract.tweet_extractor._syndication_api_raw")
    def test_qt_no_entities(self, mock_raw):
        """QT with empty entities doesn't crash."""
        outer = {
            "text": "Check this",
            "user": {"name": "A", "screen_name": "a"},
            "entities": {"urls": []},
            "mediaDetails": [],
            "quoted_tweet": {
                "id_str": "3333333333",
                "text": "Original text",
                "user": {"name": "B", "screen_name": "b"},
            },
        }
        qt_full = {
            "text": "Original text expanded",
            "user": {"name": "B", "screen_name": "b"},
            "entities": {},
            "mediaDetails": [],
        }
        mock_raw.side_effect = [outer, qt_full]

        result = _syndication_api("2222222222")
        assert result is not None
        assert result["embedded_urls"] == []
        assert "Original text expanded" in result["text"]


class TestXArticleExtraction:
    """Test X Article (long-form post) handling."""

    @patch("extract.tweet_extractor._syndication_api_raw")
    def test_x_article_preview_in_text(self, mock_raw, syndication_x_article):
        """X Article preview_text is included in the output."""
        mock_raw.return_value = syndication_x_article

        result = _syndication_api("4444444444")
        assert result is not None
        assert "The Future of AI Agents" in result["text"]
        assert "three key trends" in result["text"]

    @patch("extract.tweet_extractor._syndication_api_raw")
    def test_x_article_url_in_embedded(self, mock_raw, syndication_x_article):
        """X Article URL is passed through in embedded_urls."""
        mock_raw.return_value = syndication_x_article

        result = _syndication_api("4444444444")
        assert "https://x.com/i/article/1234567890" in result["embedded_urls"]

    @patch("extract.tweet_extractor._syndication_api_raw")
    def test_x_article_title_used(self, mock_raw, syndication_x_article):
        """X Article title replaces the default tweet title."""
        mock_raw.return_value = syndication_x_article

        result = _syndication_api("4444444444")
        assert result["title"] == "The Future of AI Agents"
