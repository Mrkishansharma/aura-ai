"""
Image Understanding — analyze / describe images using Ollama's vision (llava) model.

Uses the llava:7b model (or whichever VISION_MODEL is configured).
The model must be pulled first:  ollama pull llava:7b

No API key, no payment — 100% local via Ollama.
"""

import base64
import httpx
from server.config import OLLAMA_BASE_URL, VISION_MODEL, get_logger

logger = get_logger(__name__)


def _encode_image(image_bytes: bytes) -> str:
    """Base64-encode image bytes for inclusion in Ollama API payload."""
    return base64.b64encode(image_bytes).decode("utf-8")


async def analyze_image(image_bytes: bytes, question: str = "") -> str:
    """
    Send an image to the Ollama vision model and get a text description.

    Args:
        image_bytes: Raw image bytes (JPEG, PNG, WEBP, GIF).
        question:    Optional question about the image. Defaults to a
                     general 'describe this image' prompt.

    Returns:
        The model's text response as a string.

    Raises:
        ConnectionError: If Ollama is not reachable.
        ValueError: If the model returns an empty response.
    """
    question = question.strip() or "Describe this image in detail. Note all objects, people, text, colors, and context visible."
    image_b64 = _encode_image(image_bytes)

    logger.info(
        "Analyzing image: model=%s, image_size=%d bytes, question='%s'",
        VISION_MODEL, len(image_bytes), question[:80],
    )

    payload = {
        "model": VISION_MODEL,
        "messages": [
            {
                "role": "user",
                "content": question,
                "images": [image_b64],
            }
        ],
        "stream": False,
    }

    try:
        async with httpx.AsyncClient(timeout=120.0) as client:
            resp = await client.post(f"{OLLAMA_BASE_URL}/api/chat", json=payload)
            resp.raise_for_status()
            result = resp.json()
            text = result.get("message", {}).get("content", "").strip()
            if not text:
                raise ValueError("Vision model returned empty response.")
            logger.info("Image analysis complete: %d chars", len(text))
            return text

    except httpx.ConnectError as e:
        logger.error("Cannot connect to Ollama for vision: %s", e)
        raise ConnectionError(
            f"Cannot reach Ollama at {OLLAMA_BASE_URL}. "
            f"Is 'ollama serve' running? Error: {e}"
        )
    except httpx.HTTPStatusError as e:
        if e.response.status_code == 404:
            logger.error("Vision model '%s' not found. Pull it: ollama pull %s", VISION_MODEL, VISION_MODEL)
            raise ValueError(
                f"Vision model '{VISION_MODEL}' is not installed. "
                f"Run: ollama pull {VISION_MODEL}"
            )
        logger.error("Ollama HTTP error during vision: %s", e)
        raise


def encode_image_b64(image_bytes: bytes) -> str:
    """Public helper: encode image bytes to base64 string for chat pipeline."""
    return _encode_image(image_bytes)
