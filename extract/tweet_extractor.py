import logging
import re
import json
import subprocess
import tempfile
from pathlib import Path
import requests
from config import YTDLP_PATH, FFMPEG_PATH

logger = logging.getLogger(__name__)


def extract_tweet(url: str) -> dict:
    """
    Extract content from a tweet URL.

    Primary: X/Twitter syndication API (free, no auth).
    If video detected: downloads with yt-dlp + transcribes with whisper.
    Fallback: yt-dlp metadata extraction.

    Returns dict with keys: text, embedded_urls, has_video, title, video_transcript
    """
    result = {
        "text": "",
        "embedded_urls": [],
        "has_video": False,
        "title": "",
        "video_transcript": None,
        "extraction_method": None,
    }

    tweet_id = _extract_tweet_id(url)
    if not tweet_id:
        result["text"] = f"[Could not parse tweet ID from {url}]"
        result["extraction_method"] = "failed"
        return result

    # Try syndication API first (free, no auth, most reliable)
    syndication = _syndication_api(tweet_id)
    if syndication:
        result["text"] = syndication["text"]
        result["title"] = syndication["title"]
        result["embedded_urls"] = syndication["embedded_urls"]
        result["has_video"] = syndication["has_video"]
        result["extraction_method"] = "syndication_api"

        # If video detected, try to transcribe it
        if syndication["has_video"]:
            # Prefer QT video URL if the video is on a quoted tweet
            video_url = syndication.get("qt_video_url") or url
            logger.info("Video detected! Downloading and transcribing...")
            transcript = _transcribe_twitter_video(video_url)
            if transcript:
                result["video_transcript"] = transcript
                result["text"] += f"\n\n--- Video Transcript ---\n{transcript}"
                result["extraction_method"] = "syndication_api+whisper"
            else:
                result["text"] += "\n\n[Video detected but transcription failed]"

        return result

    # Fallback: yt-dlp metadata
    ytdlp = _ytdlp_metadata(url)
    if ytdlp:
        result["text"] = ytdlp["text"]
        result["title"] = ytdlp["title"]
        result["has_video"] = ytdlp["has_video"]
        result["extraction_method"] = YTDLP_PATH

        if ytdlp["has_video"]:
            logger.info("Video detected! Downloading and transcribing...")
            transcript = _transcribe_twitter_video(url)
            if transcript:
                result["video_transcript"] = transcript
                result["text"] += f"\n\n--- Video Transcript ---\n{transcript}"
            else:
                result["text"] += "\n\n[Video detected but transcription failed]"

        return result

    result["text"] = f"[Could not extract tweet content from {url}]"
    result["extraction_method"] = "failed"
    return result


def _extract_tweet_id(url: str) -> str | None:
    """Pull the numeric tweet ID from a URL."""
    match = re.search(r'/status/(\d+)', url)
    return match.group(1) if match else None


def _extract_entity_urls(entities: dict) -> list[str]:
    """Extract non-Twitter URLs from entities (urls + media arrays).

    Filters out x.com/twitter.com links except /i/article/ URLs.
    """
    urls = []
    for u in entities.get("urls", []):
        expanded = u.get("expanded_url", "")
        if not expanded:
            continue
        is_x_article = "/i/article/" in expanded
        is_x_or_twitter = "x.com" in expanded or "twitter.com" in expanded
        if is_x_article or not is_x_or_twitter:
            urls.append(expanded)
    for m in entities.get("media", []):
        expanded = m.get("expanded_url", "")
        if not expanded:
            continue
        is_x_article = "/i/article/" in expanded
        is_x_or_twitter = "x.com" in expanded or "twitter.com" in expanded
        if is_x_article or not is_x_or_twitter:
            urls.append(expanded)
    return urls


def _syndication_api_raw(tweet_id: str) -> dict | None:
    """Fetch raw tweet data from the syndication API. Returns parsed JSON or None."""
    try:
        api_url = f"https://cdn.syndication.twimg.com/tweet-result?id={tweet_id}&token=0"
        resp = requests.get(api_url, timeout=15)
        if resp.status_code != 200:
            return None
        return resp.json()
    except Exception as e:
        logger.warning("Syndication API raw fetch error: %s", e)
        return None


def _syndication_api(tweet_id: str) -> dict | None:
    """Fetch tweet data from the public syndication API."""
    try:
        data = _syndication_api_raw(tweet_id)
        if data is None:
            return None

        text = data.get("text", "")

        # Get author info
        user = data.get("user", {})
        author = user.get("name", "")
        handle = user.get("screen_name", "")
        title = f"@{handle}: {text[:80]}..." if len(text) > 80 else f"@{handle}: {text}"

        # Check for embedded URLs (allow x.com/i/article/ links through)
        entities = data.get("entities", {})
        urls = _extract_entity_urls(entities)

        # Check for video
        has_video = False
        media_details = data.get("mediaDetails", [])
        for media in media_details:
            if media.get("type") == "video":
                has_video = True
                break

        # Build full text with context
        full_text = f"Tweet by @{handle} ({author}):\n\n{text}"

        # Add X Article content if present (long-form posts)
        article = data.get("article")
        if article:
            article_title = article.get("title", "")
            article_preview = article.get("preview_text", "")
            if article_title:
                title = article_title
            if article_preview:
                full_text += f"\n\n--- X Article: {article_title} ---\n{article_preview}"

        # Quoted tweet: fetch full text + extract URLs + detect video
        quoted = data.get("quoted_tweet")
        qt_video_url = None
        if quoted:
            qt_id = quoted.get("id_str")
            q_user = quoted.get("user", {})
            q_screen_name = q_user.get("screen_name", "")
            q_text = quoted.get("text", "")

            # Try to fetch full quoted tweet for untruncated text + richer entities
            if qt_id:
                qt_full = _syndication_api_raw(qt_id)
                if qt_full:
                    q_text = qt_full.get("text", q_text)
                    q_user = qt_full.get("user", q_user)
                    q_screen_name = q_user.get("screen_name", q_screen_name)

                    # Extract URLs from QT entities
                    qt_entities = qt_full.get("entities", {})
                    qt_urls = _extract_entity_urls(qt_entities)
                    urls.extend(qt_urls)

                    # Check QT for video
                    qt_media = qt_full.get("mediaDetails", [])
                    for media in qt_media:
                        if media.get("type") == "video":
                            has_video = True
                            qt_video_url = f"https://x.com/{q_screen_name}/status/{qt_id}"
                            break

                    # Check QT for X article
                    qt_article = qt_full.get("article")
                    if qt_article:
                        qt_article_title = qt_article.get("title", "")
                        qt_article_preview = qt_article.get("preview_text", "")
                        if qt_article_preview:
                            full_text += f"\n\n--- QT X Article: {qt_article_title} ---\n{qt_article_preview}"

            full_text += f"\n\n[Quoted tweet by @{q_screen_name}]: {q_text}"

        return {
            "text": full_text,
            "title": title,
            "embedded_urls": urls,
            "has_video": has_video,
            "qt_video_url": qt_video_url,
        }
    except Exception as e:
        logger.warning("Syndication API error: %s", e)
        return None


def _transcribe_twitter_video(url: str) -> str | None:
    """Download a Twitter/X video with yt-dlp and transcribe with whisper."""
    try:
        with tempfile.TemporaryDirectory() as tmpdir:
            output_template = str(Path(tmpdir) / "video.%(ext)s")

            # Download audio only with yt-dlp
            logger.info("Downloading audio...")
            dl_result = subprocess.run(
                [
                    YTDLP_PATH,
                    "-x", "--audio-format", "mp3",
                    "--ffmpeg-location", FFMPEG_PATH,
                    "-o", output_template,
                    "--no-playlist",
                    url,
                ],
                capture_output=True, text=True, timeout=120,
            )

            if dl_result.returncode != 0:
                logger.warning("yt-dlp error: %s", dl_result.stderr[:200])
                return None

            # Find the downloaded audio file
            audio_files = list(Path(tmpdir).glob("*.mp3"))
            if not audio_files:
                # yt-dlp might have saved as different format
                audio_files = list(Path(tmpdir).glob("video.*"))
            if not audio_files:
                logger.warning("No audio file found after download")
                return None

            audio_path = audio_files[0]
            logger.info("Transcribing audio...")

            # Convert to wav if needed for speech_recognition
            wav_path = Path(tmpdir) / "audio.wav"
            if audio_path.suffix != ".wav":
                subprocess.run(
                    [FFMPEG_PATH + "\\ffmpeg.exe", "-i", str(audio_path),
                     "-ar", "16000", "-ac", "1", str(wav_path), "-y"],
                    capture_output=True, timeout=30,
                )
                if not wav_path.exists():
                    wav_path = audio_path
            else:
                wav_path = audio_path

            import speech_recognition as sr
            recognizer = sr.Recognizer()
            with sr.AudioFile(str(wav_path)) as source:
                audio_data = recognizer.record(source)

            try:
                transcript_text = recognizer.recognize_google(audio_data)
            except sr.UnknownValueError:
                logger.info("No speech detected (likely a visual demo)")
                return None
            except sr.RequestError as e:
                logger.error("Speech API error: %s", e)
                return None

            if transcript_text:
                logger.info("Transcript: %d chars", len(transcript_text))
                return transcript_text
            else:
                logger.warning("Whisper returned empty transcript")
                return None

    except subprocess.TimeoutExpired:
        logger.warning("Download timed out")
        return None
    except Exception as e:
        logger.error("Transcription error: %s", e)
        return None


def _ytdlp_metadata(url: str) -> dict | None:
    """Extract tweet metadata using yt-dlp."""
    try:
        result = subprocess.run(
            [YTDLP_PATH, "-j", "--no-download", url],
            capture_output=True, text=True, timeout=30,
        )
        if result.returncode != 0:
            return None

        data = json.loads(result.stdout)
        text = data.get("description", "")
        title = data.get("title", "")
        uploader = data.get("uploader", "")
        has_video = bool(data.get("url") or data.get("formats"))

        full_text = f"Tweet by {uploader}:\n\n{text}"

        return {
            "text": full_text,
            "title": f"{uploader}: {text[:80]}" if text else title,
            "has_video": has_video,
        }
    except Exception:
        return None
