"""
Database Table Definitions (SQLModel / SQLAlchemy ORM)

These classes map directly to SQLite tables. SQLModel is a thin wrapper
around SQLAlchemy + Pydantic — each class is both a DB row and a data model.

Tables:
  Conversation — a chat session (has many Messages)
  Message      — a single user or assistant message in a conversation
  Role         — a persona template (system prompt, voice style, icon)
  UserProfile  — auto-generated summary of what AURA knows about the user
  Setting      — key-value store for runtime settings
"""

from datetime import datetime
from typing import Optional
from sqlmodel import Field, SQLModel


class Conversation(SQLModel, table=True):
    """
    A chat session. Each conversation has a title, an optional role,
    and timestamps for sorting (most-recently-updated first).
    """
    id: str = Field(primary_key=True)                                     # UUID string
    title: str                                                            # First ~60 chars of user's first message
    role_id: Optional[int] = Field(default=None, foreign_key="role.id")   # Which persona is active
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)         # Updated on every new message


class Message(SQLModel, table=True):
    """
    A single message in a conversation. Can be from the user or the assistant.
    Assistant messages may include metadata from the agent pipeline:
      - model_used:  which Ollama model generated this (e.g. "deepseek-r1:14b")
      - confidence:  "high"/"medium"/"low"/"uncertain" from the verifier
      - sources:     JSON array of source URLs from web search
      - thinking:    chain-of-thought text extracted from DeepSeek-R1's <think> block
    """
    id: str = Field(primary_key=True)                                     # UUID string
    conversation_id: str = Field(foreign_key="conversation.id")
    role: str                                                             # "user" or "assistant"
    content: str                                                          # The message text
    model_used: Optional[str] = None                                      # Which model generated this
    confidence: Optional[str] = None                                      # Verification confidence level
    sources: Optional[str] = None                                         # JSON array of source URLs
    thinking: Optional[str] = None                                        # DeepSeek-R1 chain-of-thought
    created_at: datetime = Field(default_factory=datetime.utcnow)


class Role(SQLModel, table=True):
    """
    A persona/role that shapes AURA's behavior via a system prompt.
    8 built-in roles are seeded on first startup (see server/roles/defaults.py).
    Users can create custom roles via the API.
    """
    id: Optional[int] = Field(default=None, primary_key=True)             # Auto-increment
    name: str                                                             # e.g. "Personal Assistant"
    system_prompt: str                                                    # Injected at the start of every LLM call
    voice_style: Optional[str] = None                                     # Description like "warm, friendly"
    icon: Optional[str] = None                                            # Emoji icon for the UI
    is_default: bool = False                                              # The default role used when none is selected
    created_at: datetime = Field(default_factory=datetime.utcnow)


class UserProfile(SQLModel, table=True):
    """
    Auto-generated summary of what AURA knows about the user.
    Built by extracting facts from conversations and synthesizing them
    into a concise paragraph. Injected into every system prompt for
    personalization.
    """
    id: Optional[int] = Field(default=None, primary_key=True)
    profile_text: str = ""                                                # Plain text summary
    updated_at: datetime = Field(default_factory=datetime.utcnow)


class Setting(SQLModel, table=True):
    """
    Simple key-value store for runtime configuration.
    Values are JSON-encoded strings. Currently unused but available
    for future settings management via the API.
    """
    key: str = Field(primary_key=True)
    value: str                                                            # JSON-encoded value
