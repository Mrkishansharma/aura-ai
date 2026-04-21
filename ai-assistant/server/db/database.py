"""
Database Engine & Session Factory

Uses SQLite via SQLModel (which wraps SQLAlchemy).
The database file lives at DATA_DIR/aura.db (configurable via DB_PATH env var).

Tables are defined in server/db/models.py. init_db() creates them if missing.
Every module that needs DB access calls get_session() to get a session,
and uses it inside a `with` block:

    with get_session() as session:
        session.add(obj)
        session.commit()
"""

from sqlmodel import SQLModel, create_engine, Session
from server.config import DB_PATH, get_logger

logger = get_logger(__name__)

# Ensure the parent directory for the SQLite file exists
DB_PATH.parent.mkdir(parents=True, exist_ok=True)

# Create the SQLite engine. echo=False disables SQL query logging (too noisy).
engine = create_engine(f"sqlite:///{DB_PATH}", echo=False)
logger.debug("SQLite engine created: %s", DB_PATH)


def init_db() -> None:
    """Create all SQLModel tables if they don't already exist."""
    SQLModel.metadata.create_all(engine)
    logger.info("Database tables verified/created at: %s", DB_PATH)


def get_session() -> Session:
    """
    Return a new SQLite session.
    Use as a context manager: `with get_session() as session: ...`
    """
    return Session(engine)
