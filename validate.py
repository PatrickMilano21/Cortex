"""
Validate summaries by showing raw tweet input vs Claude's output side-by-side.
Also shows content type detection (video, link, text).
"""
import sys
import io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

import requests
import re
from ingest.word_reader import read_word_doc
from config import INPUT_DOCX


def get_raw_tweet(url: str) -> dict:
    """Fetch raw tweet data from syndication API."""
    match = re.search(r'/status/(\d+)', url)
    if not match:
        return {}
    tweet_id = match.group(1)
    resp = requests.get(
        f"https://cdn.syndication.twimg.com/tweet-result?id={tweet_id}&token=0",
        timeout=15,
    )
    if resp.status_code != 200:
        return {}
    return resp.json()


def main():
    items = read_word_doc(INPUT_DOCX)
    print(f"Found {len(items)} items\n")

    for i, item in enumerate(items, 1):
        url = item.get("url", "")
        print(f"{'=' * 70}")
        print(f"  ITEM {i}: {url}")
        print(f"{'=' * 70}")

        data = get_raw_tweet(url)
        if not data:
            print("  [Failed to fetch]\n")
            continue

        user = data.get("user", {})
        text = data.get("text", "")
        media = data.get("mediaDetails", [])
        entities = data.get("entities", {})
        urls = entities.get("urls", [])
        quoted = data.get("quoted_tweet")

        # Content type detection
        has_video = any(m.get("type") == "video" for m in media)
        has_image = any(m.get("type") == "photo" for m in media)
        has_links = bool([u for u in urls if "x.com" not in u.get("expanded_url", "") and "twitter.com" not in u.get("expanded_url", "")])

        print(f"\n  Author:     @{user.get('screen_name', '?')} ({user.get('name', '?')})")
        print(f"  Tweet text: {text}")
        if quoted:
            q_user = quoted.get("user", {})
            print(f"  Quoted:     @{q_user.get('screen_name', '')}: {quoted.get('text', '')}")

        print(f"\n  --- Content Detection ---")
        print(f"  Has video:  {has_video}")
        print(f"  Has image:  {has_image}")
        print(f"  Has links:  {has_links}")
        if has_links:
            for u in urls:
                expanded = u.get("expanded_url", "")
                if "x.com" not in expanded and "twitter.com" not in expanded:
                    print(f"    -> {expanded}")
        if media:
            for m in media:
                print(f"  Media:      type={m.get('type')} ", end="")
                if m.get("type") == "video":
                    duration = m.get("video_info", {}).get("duration_millis", 0)
                    print(f"duration={duration}ms")
                else:
                    print()

        print()


if __name__ == "__main__":
    main()
