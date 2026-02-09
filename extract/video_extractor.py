import subprocess
import tempfile
from pathlib import Path
from config import YTDLP_PATH, FFMPEG_PATH


def extract_video_transcript(url: str) -> dict:
    """
    Extract transcript from a video URL.

    For YouTube: uses youtube-transcript-api (no download needed).
    For other sources: uses yt-dlp to download + whisper for transcription.

    Returns dict with keys: title, transcript, extraction_method
    """
    result = {
        "title": "",
        "transcript": "",
        "extraction_method": None,
    }

    # YouTube - try transcript API first
    if "youtube.com" in url or "youtu.be" in url:
        transcript = _youtube_transcript(url)
        if transcript:
            result["transcript"] = transcript["text"]
            result["title"] = transcript.get("title", "")
            result["extraction_method"] = "youtube_transcript_api"
            return result

    # Fallback: yt-dlp download + whisper
    transcript = _ytdlp_whisper(url)
    if transcript:
        result["transcript"] = transcript["text"]
        result["title"] = transcript.get("title", "")
        result["extraction_method"] = "yt-dlp+whisper"
        return result

    result["transcript"] = f"[Could not extract video transcript from {url}]"
    result["extraction_method"] = "failed"
    return result


def _youtube_transcript(url: str) -> dict | None:
    """Get transcript using youtube-transcript-api."""
    try:
        from youtube_transcript_api import YouTubeTranscriptApi
        import re

        # Extract video ID
        video_id = None
        if "youtu.be/" in url:
            video_id = url.split("youtu.be/")[1].split("?")[0]
        elif "v=" in url:
            video_id = url.split("v=")[1].split("&")[0]

        if not video_id:
            return None

        ytt_api = YouTubeTranscriptApi()
        transcript_list = ytt_api.fetch(video_id)
        text = " ".join(entry.text for entry in transcript_list)

        title = _get_video_title(url)

        return {"text": text, "title": title}
    except Exception:
        return None


def _get_video_title(url: str) -> str:
    """Get video title using yt-dlp without downloading."""
    try:
        result = subprocess.run(
            [YTDLP_PATH, "--get-title", "--no-download", url],
            capture_output=True, text=True, timeout=30,
        )
        if result.returncode == 0:
            return result.stdout.strip()
    except Exception:
        pass
    return ""


def _ytdlp_whisper(url: str) -> dict | None:
    """Download audio with yt-dlp and transcribe with whisper."""
    try:
        with tempfile.TemporaryDirectory() as tmpdir:
            output_template = str(Path(tmpdir) / "audio.%(ext)s")

            # Download audio only
            result = subprocess.run(
                [
                    YTDLP_PATH,
                    "-x", "--audio-format", "mp3",
                    "--ffmpeg-location", FFMPEG_PATH,
                    "-o", output_template,
                    url,
                ],
                capture_output=True, text=True, timeout=120,
            )
            if result.returncode != 0:
                return None

            # Find the actual output file
            mp3_files = list(Path(tmpdir).glob("*.mp3"))
            if not mp3_files:
                mp3_files = list(Path(tmpdir).glob("audio.*"))
            if not mp3_files:
                return None

            # Convert to wav for speech_recognition
            wav_path = Path(tmpdir) / "audio.wav"
            subprocess.run(
                [FFMPEG_PATH + "\\ffmpeg.exe", "-i", str(mp3_files[0]),
                 "-ar", "16000", "-ac", "1", str(wav_path), "-y"],
                capture_output=True, timeout=30,
            )

            import speech_recognition as sr
            recognizer = sr.Recognizer()
            with sr.AudioFile(str(wav_path)) as source:
                audio_data = recognizer.record(source)

            try:
                text = recognizer.recognize_google(audio_data)
                transcription = {"text": text}
            except sr.UnknownValueError:
                return None  # No speech detected
            except sr.RequestError:
                return None

            title = _get_video_title(url)

            return {"text": transcription["text"], "title": title}
    except Exception:
        return None
