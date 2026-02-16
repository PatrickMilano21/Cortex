from urllib.parse import urlparse
from config import VIDEO_DOMAINS, TWEET_DOMAINS


class ContentType:
    TEXT = "text"
    LINK = "link"
    VIDEO = "video"
    TWEET = "tweet"


def classify_item(item: dict) -> str:
    """Classify a content item as text, tweet, link, or video."""
    url = item.get("url")
    if not url:
        return ContentType.TEXT

    parsed = urlparse(url)
    domain = parsed.netloc.lower().replace("www.", "")

    # Check for video platforms (exact or subdomain match, not substring)
    for vd in VIDEO_DOMAINS:
        if domain == vd or domain.endswith("." + vd):
            return ContentType.VIDEO

    # Check for tweets (x.com or twitter.com)
    for td in TWEET_DOMAINS:
        if domain == td or domain.endswith("." + td):
            # Could be a tweet with video, link, or just text
            # We'll treat all tweets as TWEET type and resolve during extraction
            return ContentType.TWEET

    # Any other URL is a link/article
    return ContentType.LINK
