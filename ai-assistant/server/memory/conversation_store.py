"""
Conversation Store — SQLite CRUD for Conversations & Messages

This module handles all database operations for the chat system:
  - create_conversation()   — start a new chat session
  - add_message()           — save a user or assistant message with metadata
  - get_messages()          — load all messages in a conversation (for display)
  - get_recent_messages()   — load last N messages as plain dicts (for LLM history)
  - list_conversations()    — get all conversations sorted by most recent
  - delete_conversation()   — remove a conversation and all its messages
  - rename_conversation()   — change the title of a conversation

Every function opens its own session with `get_session()` and closes it automatically.
"""

import uuid
import json
from datetime import datetime
from sqlmodel import select
from server.config import get_logger
from server.db.database import get_session
from server.db.models import Conversation, Message

logger = get_logger(__name__)


def create_conversation(title: str = "New conversation", role_id: int | None = None) -> str:
    conversation_id = str(uuid.uuid4())
    with get_session() as session:
        convo = Conversation(
            id=conversation_id,
            title=title,
            role_id=role_id,
        )
        session.add(convo)
        session.commit()
    logger.info("Conversation created: id=%s, title='%s'", conversation_id, title[:40])
    return conversation_id


def get_conversation(conversation_id: str) -> Conversation | None:
    with get_session() as session:
        convo = session.get(Conversation, conversation_id)
        if not convo:
            logger.debug("Conversation not found: %s", conversation_id)
        return convo


def list_conversations() -> list[Conversation]:
    with get_session() as session:
        results = session.exec(
            select(Conversation).order_by(Conversation.updated_at.desc())
        ).all()
        logger.debug("Listed %d conversations", len(results))
        return list(results)


def delete_conversation(conversation_id: str) -> bool:
    with get_session() as session:
        convo = session.get(Conversation, conversation_id)
        if not convo:
            logger.warning("Delete failed: conversation not found: %s", conversation_id)
            return False
        messages = session.exec(
            select(Message).where(Message.conversation_id == conversation_id)
        ).all()
        for msg in messages:
            session.delete(msg)
        session.delete(convo)
        session.commit()
    logger.info("Deleted conversation %s (%d messages)", conversation_id, len(messages))
    return True


def rename_conversation(conversation_id: str, title: str) -> bool:
    with get_session() as session:
        convo = session.get(Conversation, conversation_id)
        if not convo:
            logger.warning("Rename failed: conversation not found: %s", conversation_id)
            return False
        convo.title = title
        convo.updated_at = datetime.utcnow()
        session.add(convo)
        session.commit()
    logger.info("Renamed conversation %s → '%s'", conversation_id, title[:40])
    return True


def add_message(
    conversation_id: str,
    role: str,
    content: str,
    model_used: str | None = None,
    confidence: str | None = None,
    sources: list | None = None,
    thinking: str | None = None,
) -> str:
    message_id = str(uuid.uuid4())
    with get_session() as session:
        msg = Message(
            id=message_id,
            conversation_id=conversation_id,
            role=role,
            content=content,
            model_used=model_used,
            confidence=confidence,
            sources=json.dumps(sources) if sources else None,
            thinking=thinking,
        )
        session.add(msg)
        convo = session.get(Conversation, conversation_id)
        if convo:
            convo.updated_at = datetime.utcnow()
            session.add(convo)
        session.commit()
    logger.debug("Message saved: id=%s, role=%s, conversation=%s", message_id, role, conversation_id)
    return message_id


def get_messages(conversation_id: str, limit: int = 50) -> list[Message]:
    with get_session() as session:
        results = session.exec(
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .order_by(Message.created_at.asc())
            .limit(limit)
        ).all()
        logger.debug("Fetched %d messages for conversation %s", len(results), conversation_id)
        return list(results)


def get_recent_messages(conversation_id: str, n: int = 20) -> list[dict]:
    """Return last n messages as plain dicts suitable for LLM history."""
    messages = get_messages(conversation_id, limit=n * 2)
    recent = messages[-n:] if len(messages) > n else messages
    logger.debug("get_recent_messages: %d of %d messages", len(recent), len(messages))
    return [{"role": m.role, "content": m.content} for m in recent]
