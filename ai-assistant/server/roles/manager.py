"""
Role (Persona) Manager — CRUD Operations

Roles are system prompt templates that shape AURA's personality.
8 built-in defaults are defined in defaults.py and seeded on first startup.
Users can also create custom roles via the API.

Each role has:
  name          — display name (e.g. "Best Friend", "Motivational Coach")
  system_prompt — the full system prompt injected into every LLM call
  voice_style   — short description of the persona's tone (shown in UI)
  icon          — emoji for the sidebar
  is_default    — only one role is the default (Personal Assistant)
"""

from sqlmodel import select
from server.config import get_logger
from server.db.database import get_session
from server.db.models import Role
from server.roles.defaults import DEFAULT_ROLES

logger = get_logger(__name__)


def seed_default_roles() -> None:
    """Insert the 8 default roles if the roles table is empty (first startup)."""
    with get_session() as session:
        existing_count = len(session.exec(select(Role)).all())
        if existing_count > 0:
            logger.debug("Roles already seeded (%d roles found)", existing_count)
            return
        for role_data in DEFAULT_ROLES:
            session.add(Role(**role_data))
        session.commit()
        logger.info("Seeded %d default roles", len(DEFAULT_ROLES))


def list_roles() -> list[Role]:
    """Return all roles, ordered by ID (built-in roles first)."""
    with get_session() as session:
        return list(session.exec(select(Role).order_by(Role.id)).all())


def get_role(role_id: int) -> Role | None:
    """Get a single role by ID, or None if not found."""
    with get_session() as session:
        return session.get(Role, role_id)


def get_default_role() -> Role | None:
    """Get the role marked as is_default=True (Personal Assistant)."""
    with get_session() as session:
        return session.exec(select(Role).where(Role.is_default == True)).first()


def create_role(name: str, system_prompt: str, voice_style: str = "", icon: str = "🤖") -> Role:
    """Create a new custom role. Custom roles have is_default=False."""
    with get_session() as session:
        role = Role(name=name, system_prompt=system_prompt, voice_style=voice_style, icon=icon)
        session.add(role)
        session.commit()
        session.refresh(role)
        return role


def update_role(role_id: int, **kwargs) -> Role | None:
    """Update any fields on an existing role. Pass fields as keyword args."""
    with get_session() as session:
        role = session.get(Role, role_id)
        if not role:
            return None
        for key, value in kwargs.items():
            if hasattr(role, key):
                setattr(role, key, value)
        session.add(role)
        session.commit()
        session.refresh(role)
        return role


def delete_role(role_id: int) -> bool:
    """Delete a custom role. Built-in default roles cannot be deleted."""
    with get_session() as session:
        role = session.get(Role, role_id)
        if not role or role.is_default:
            return False
        session.delete(role)
        session.commit()
        return True
