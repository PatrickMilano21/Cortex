"""Test: speech_recognition + Google free API for transcription."""
import sys
import io
import subprocess
import tempfile
from pathlib import Path
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

from config import YTDLP_PATH, FFMPEG_PATH

url = "https://x.com/ai_for_success/status/2019669383191359612"

with tempfile.TemporaryDirectory() as tmpdir:
    # Download audio as wav (speech_recognition prefers wav)
    print("Downloading audio...")
    subprocess.run(
        [YTDLP_PATH, "-x", "--audio-format", "wav", "--ffmpeg-location", FFMPEG_PATH,
         "-o", str(Path(tmpdir) / "video.%(ext)s"), "--no-playlist", url],
        capture_output=True, text=True, timeout=120,
    )
    audio = list(Path(tmpdir).glob("*.wav"))
    if not audio:
        # Fallback: check for any audio file and convert with pydub
        audio = list(Path(tmpdir).glob("video.*"))
    if not audio:
        print("No audio file downloaded")
        sys.exit(1)

    audio_path = audio[0]
    print(f"Audio: {audio_path.name} ({audio_path.stat().st_size} bytes)")

    import speech_recognition as sr
    recognizer = sr.Recognizer()

    print("Transcribing with Google Speech Recognition...")
    with sr.AudioFile(str(audio_path)) as source:
        audio_data = recognizer.record(source)

    try:
        text = recognizer.recognize_google(audio_data)
        print(f"\nTranscript ({len(text)} chars):")
        print("-" * 60)
        print(text)
    except sr.UnknownValueError:
        print("Could not understand audio")
    except sr.RequestError as e:
        print(f"API error: {e}")
