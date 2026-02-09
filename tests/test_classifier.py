"""Tests for classify/classifier.py - rule-based content classification."""
from classify.classifier import classify_item, ContentType


class TestClassifyItem:
    """Test content type classification based on URL patterns."""

    def test_text_no_url(self, item_text):
        assert classify_item(item_text) == ContentType.TEXT

    def test_text_none_url(self):
        item = {"raw": "Just some text", "url": None}
        assert classify_item(item) == ContentType.TEXT

    def test_text_empty_url(self):
        item = {"raw": "Text", "url": ""}
        assert classify_item(item) == ContentType.TEXT

    def test_tweet_x_com(self, item_tweet):
        assert classify_item(item_tweet) == ContentType.TWEET

    def test_tweet_twitter_com(self):
        item = {"url": "https://twitter.com/user/status/123456"}
        assert classify_item(item) == ContentType.TWEET

    def test_tweet_mobile(self):
        item = {"url": "https://mobile.x.com/user/status/123456"}
        assert classify_item(item) == ContentType.TWEET

    def test_youtube_full(self, item_youtube):
        assert classify_item(item_youtube) == ContentType.VIDEO

    def test_youtube_short(self):
        item = {"url": "https://youtu.be/dQw4w9WgXcQ"}
        assert classify_item(item) == ContentType.VIDEO

    def test_vimeo(self):
        item = {"url": "https://vimeo.com/123456789"}
        assert classify_item(item) == ContentType.VIDEO

    def test_generic_link(self, item_article):
        assert classify_item(item_article) == ContentType.LINK

    def test_blog_link(self):
        item = {"url": "https://blog.example.com/my-article"}
        assert classify_item(item) == ContentType.LINK

    def test_no_url_key(self):
        """Item with no 'url' key at all should be TEXT."""
        item = {"raw": "Hello world"}
        assert classify_item(item) == ContentType.TEXT
