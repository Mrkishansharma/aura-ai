"""
Memory Manager — Context Retrieval Orchestrator

This is the single entry point for retrieving all context the agent needs
to generate an informed response. It combines 4 context sources:

  1. Conversation history  — recent messages from the current conversation (SQLite)
  2. Semantic memories     — relevant facts from past conversations (ChromaDB vector search)
  3. Document chunks       — relevant passages from uploaded documents (ChromaDB RAG)
  4. User profile          — auto-generated summary of who the user is (SQLite)

Also handles post-conversation processing (runs in background after each response):
  - Extract new facts from the conversation
  - If new facts found, rebuild the user profile
"""

from server.config import get_logger
from server.memory.semantic_memory import retrieve_relevant, retrieve_from_documents
from server.memory.profile_builder import (
    extract_and_store_facts,
    rebuild_user_profile,
    get_user_profile,
)
from server.memory.conversation_store import get_recent_messages

logger = get_logger(__name__)


async def get_context_for_query(conversation_id: str, query: str) -> dict:
    """
    Retrieve all relevant context for a query:
    - Recent conversation history
    - Semantically similar past memories
    - Relevant document chunks
    - Current user profile
    """
    logger.debug("Fetching context for conversation_id=%s", conversation_id)

    history = get_recent_messages(conversation_id)
    logger.debug("History: %d messages", len(history))

    memories = await retrieve_relevant(query)
    logger.debug("Semantic memories retrieved: %d", len(memories))

    doc_chunks = await retrieve_from_documents(query)
    logger.debug("Document chunks retrieved: %d", len(doc_chunks))

    profile = get_user_profile()
    logger.debug("User profile length: %d chars", len(profile))

    return {
        "history": history,
        "memories": memories,
        "doc_chunks": doc_chunks,
        "profile": profile,
    }


async def post_conversation_processing(conversation_id: str) -> None:
    """
    After a conversation exchange, extract new facts and optionally
    refresh the user profile. Called asynchronously so it doesn't
    block the response stream.
    """
    logger.debug("Post-conversation processing for conversation_id=%s", conversation_id)
    messages = get_recent_messages(conversation_id, n=10)
    if not messages:
        logger.debug("No messages to process")
        return

    try:
        new_facts = await extract_and_store_facts(messages)
        logger.info("Extracted %d new facts from conversation", len(new_facts))

        if new_facts:
            await rebuild_user_profile()
            logger.info("User profile rebuilt with new facts")
    except Exception as e:
        logger.error("Post-conversation processing failed: %s", e)
