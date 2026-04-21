"""
Query Classifier — Categorizes Every User Message

Sends the user's message to the CHAT_MODEL with a classification prompt.
The model returns one of 5 categories:
  simple_chat — greetings, casual talk, jokes
  factual     — specific facts, dates, statistics, current events
  reasoning   — complex decisions, comparisons, multi-step analysis
  personal    — user's feelings, relationships, personal life
  creative    — writing, stories, poems, brainstorming

If classification fails (Ollama unreachable or model returns garbage),
defaults to simple_chat (fastest, safest fallback).
"""

import httpx
from server.config import (
    OLLAMA_BASE_URL, CHAT_MODEL,
    QUERY_SIMPLE, QUERY_FACTUAL, QUERY_REASONING, QUERY_PERSONAL, QUERY_CREATIVE,
    get_logger,
)
from server.agent.prompts import CLASSIFIER_PROMPT

logger = get_logger(__name__)

VALID_TYPES = {QUERY_SIMPLE, QUERY_FACTUAL, QUERY_REASONING, QUERY_PERSONAL, QUERY_CREATIVE}


async def classify_query(message: str) -> str:
    """
    Classify the user's message into one of the defined query types.
    Falls back to QUERY_SIMPLE if classification fails or returns unexpected value.
    """
    logger.debug("Classifying query: '%s'", message[:80])
    prompt = CLASSIFIER_PROMPT.format(message=message)

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                f"{OLLAMA_BASE_URL}/api/generate",
                json={"model": CHAT_MODEL, "prompt": prompt, "stream": False},
            )
            response.raise_for_status()
            result = response.json().get("response", "").strip().lower()
            logger.debug("Classifier raw output: '%s'", result[:100])
    except Exception as e:
        logger.warning("Classification request failed, defaulting to simple_chat: %s", e)
        return QUERY_SIMPLE

    # Extract the first token that matches a valid type
    for token in result.split():
        cleaned = token.strip(".,!?\"'")
        if cleaned in VALID_TYPES:
            logger.debug("Classified as: %s", cleaned)
            return cleaned

    logger.warning("Classifier returned unrecognised type '%s', defaulting to simple_chat", result[:50])
    return QUERY_SIMPLE
