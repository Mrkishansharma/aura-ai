"""
User Profile Builder — Automatic Personalization

Runs in the background after each conversation exchange to:
  1. extract_and_store_facts() — uses the LLM to pull out memorable facts about
     the user (name, job, goals, preferences) from recent messages, then stores
     each fact as a vector in ChromaDB for later retrieval.
  2. rebuild_user_profile()   — collects ALL stored facts (up to 100), sends them
     to the LLM to synthesize a 3-5 sentence profile, and saves it in SQLite.
     This profile is injected into every system prompt for personalization.
  3. get_user_profile()       — loads the current profile text from SQLite.

The entire process is async and non-blocking — it never slows down the chat response.
"""

import httpx
from datetime import datetime
from sqlmodel import select
from server.config import OLLAMA_BASE_URL, CHAT_MODEL, get_logger
from server.db.database import get_session
from server.db.models import UserProfile
from server.agent.prompts import FACT_EXTRACTOR_PROMPT, PROFILE_SUMMARY_PROMPT
from server.memory.semantic_memory import store_fact

logger = get_logger(__name__)


async def _call_model(prompt: str) -> str:
    """Send a simple non-streaming prompt to Ollama and return the text."""
    async with httpx.AsyncClient(timeout=120.0) as client:
        response = await client.post(
            f"{OLLAMA_BASE_URL}/api/generate",
            json={"model": CHAT_MODEL, "prompt": prompt, "stream": False},
        )
        response.raise_for_status()
        return response.json().get("response", "").strip()


async def extract_and_store_facts(messages: list[dict]) -> list[str]:
    """
    Given a list of {role, content} dicts, extract memorable facts about
    the user and store each one in ChromaDB.
    Returns the list of extracted facts.
    """
    if not messages:
        return []

    logger.debug("Extracting facts from %d messages", len(messages))
    conversation_text = "\n".join(
        f"{m['role'].upper()}: {m['content']}" for m in messages
    )
    prompt = FACT_EXTRACTOR_PROMPT.format(conversation=conversation_text)

    try:
        output = await _call_model(prompt)
    except Exception as e:
        logger.error("Fact extraction LLM call failed: %s", e)
        return []

    if output.strip().upper() == "NONE" or not output.strip():
        logger.debug("No new facts extracted from conversation")
        return []

    facts = [
        line.lstrip("- ").strip()
        for line in output.splitlines()
        if line.strip().startswith("-")
    ]

    for fact in facts:
        await store_fact(fact, metadata={"source": "conversation", "date": datetime.utcnow().isoformat()})

    logger.info("Extracted and stored %d facts from conversation", len(facts))
    return facts


async def rebuild_user_profile() -> str:
    """
    Collect all stored memory facts and generate a concise user profile
    summary. Stores it in SQLite and returns it.
    """
    from server.memory.semantic_memory import _collection

    if _collection.count() == 0:
        logger.debug("No facts in memory — skipping profile rebuild")
        return ""

    # Get all stored facts (up to 100)
    all_docs = _collection.get(limit=100)
    all_facts = all_docs.get("documents", [])
    if not all_facts:
        logger.debug("No documents found in memory collection")
        return ""

    logger.info("Rebuilding user profile from %d facts", len(all_facts))
    facts_text = "\n".join(f"- {f}" for f in all_facts)
    prompt = PROFILE_SUMMARY_PROMPT.format(facts=facts_text)

    try:
        summary = await _call_model(prompt)
    except Exception as e:
        logger.error("Profile rebuild LLM call failed: %s", e)
        return ""

    with get_session() as session:
        existing = session.exec(select(UserProfile)).first()
        if existing:
            existing.profile_text = summary
            existing.updated_at = datetime.utcnow()
            session.add(existing)
        else:
            session.add(UserProfile(profile_text=summary))
        session.commit()

    logger.info("User profile rebuilt successfully (%d chars)", len(summary))
    return summary


def get_user_profile() -> str:
    """Load the current user profile text from SQLite."""
    with get_session() as session:
        profile = session.exec(select(UserProfile)).first()
        text = profile.profile_text if profile else ""
        logger.debug("Loaded user profile: %d chars", len(text))
        return text
