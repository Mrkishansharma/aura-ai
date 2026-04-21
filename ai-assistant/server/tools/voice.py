"""
Voice processing — Speech-to-Text (STT) and Text-to-Speech (TTS).

STT:  SpeechRecognition library with Google free API (no API key, no payment).
TTS:  edge-tts — Microsoft Edge's free neural TTS (no API key, no payment).
      Uses a sweet female voice (configurable via TTS_VOICE env var).
"""

import io
import asyncio
import speech_recognition as sr
import edge_tts

from server.config import TTS_VOICE, TTS_RATE, TTS_PITCH, get_logger

logger = get_logger(__name__)


# ── Speech-to-Text ───────────────────────────────────────────────────────────

async def transcribe_audio(audio_bytes: bytes) -> str:
    """
    Transcribe audio bytes (WAV format) to text.
    Uses Google's free speech recognition — no API key required.
    """
    logger.info("Transcribing audio (%d bytes)", len(audio_bytes))
    recognizer = sr.Recognizer()
    audio_file = io.BytesIO(audio_bytes)

    try:
        with sr.AudioFile(audio_file) as source:
            audio_data = recognizer.record(source)
    except Exception as e:
        logger.error("Failed to read audio file: %s", e)
        raise ValueError(f"Invalid audio file format. Please send WAV audio. Error: {e}")

    # Run the blocking recognition call in a thread pool
    loop = asyncio.get_running_loop()
    try:
        text = await loop.run_in_executor(
            None, recognizer.recognize_google, audio_data
        )
        logger.info("Transcription successful: '%s'", text[:100])
        return text
    except sr.UnknownValueError:
        logger.warning("Speech recognition could not understand the audio")
        raise ValueError("Could not understand the audio. Please speak clearly and try again.")
    except sr.RequestError as e:
        logger.error("Speech recognition service error: %s", e)
        raise ConnectionError(f"Speech recognition service unavailable: {e}")


# ── Text-to-Speech ───────────────────────────────────────────────────────────

async def synthesize_speech(text: str, voice: str = None) -> bytes:
    """
    Convert text to speech using edge-tts (free Microsoft neural TTS).
    Returns MP3 audio bytes.

    Default voice is a sweet, warm female voice (en-US-AriaNeural).
    """
    voice = voice or TTS_VOICE
    logger.info("Synthesizing speech: voice=%s, text_length=%d, rate=%s, pitch=%s",
                voice, len(text), TTS_RATE, TTS_PITCH)

    communicate = edge_tts.Communicate(
        text=text,
        voice=voice,
        rate=TTS_RATE,
        pitch=TTS_PITCH,
    )

    audio_buffer = io.BytesIO()
    chunk_count = 0
    async for chunk in communicate.stream():
        if chunk["type"] == "audio":
            audio_buffer.write(chunk["data"])
            chunk_count += 1

    audio_buffer.seek(0)
    audio_bytes = audio_buffer.read()
    logger.info("TTS complete: %d audio chunks, %d bytes output", chunk_count, len(audio_bytes))
    return audio_bytes


async def list_voices(language: str = "en") -> list[dict]:
    """List available edge-tts voices filtered by language prefix."""
    logger.debug("Fetching available voices for language=%s", language)
    all_voices = await edge_tts.list_voices()
    filtered = [
        {"name": v["ShortName"], "gender": v["Gender"], "locale": v["Locale"]}
        for v in all_voices
        if v["Locale"].startswith(language)
    ]
    logger.debug("Found %d voices for language=%s", len(filtered), language)
    return filtered
