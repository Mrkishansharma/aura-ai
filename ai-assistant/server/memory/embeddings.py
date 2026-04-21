"""
Embedding Client — Converts Text to Vectors via Ollama

Sends text to the local Ollama embedding model (nomic-embed-text by default)
and receives back a float vector (list of numbers). These vectors are stored
in ChromaDB and used for semantic similarity search.

The embedding model is small (~270 MB) and runs on CPU — no GPU needed.
Must be pulled first: ollama pull nomic-embed-text
"""

import httpx
from server.config import OLLAMA_BASE_URL, EMBED_MODEL, get_logger

logger = get_logger(__name__)


async def embed(text: str) -> list[float]:
    """Convert text to a vector using the local Ollama embedding model."""
    logger.debug("Embedding text (%d chars) with model=%s", len(text), EMBED_MODEL)
    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(
                f"{OLLAMA_BASE_URL}/api/embeddings",
                json={"model": EMBED_MODEL, "prompt": text},
            )
            response.raise_for_status()
            vector = response.json()["embedding"]
            logger.debug("Embedding complete: %d dimensions", len(vector))
            return vector
    except httpx.ConnectError as e:
        logger.error("Cannot connect to Ollama for embedding at %s: %s", OLLAMA_BASE_URL, e)
        raise
    except Exception as e:
        logger.error("Embedding failed: %s", e)
        raise
