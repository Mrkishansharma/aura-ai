"""
AURA Server — Application Entry Point

This is the FastAPI application that serves as AURA's backend AND frontend.
Start it with:  python -m server.main
Then open:      http://localhost:8000

What happens on startup (lifespan):
  1. Creates all required data directories (data/, uploads/, chroma/, audio/, images/)
  2. Initializes SQLite database tables (conversations, messages, roles, profile, settings)
  3. Seeds 8 default persona roles (Personal Assistant, Best Friend, Life Mentor, etc.)

Route layout:
  /api/*     → JSON/streaming REST endpoints (chat, voice, vision, roles, etc.)
  /*         → Modern HTML/CSS/JS frontend served from ui_web/
  /streamlit → (Not mounted — start Streamlit separately if you still want that UI)

CORS is open to localhost:8501 (legacy Streamlit frontend) and localhost:8000
(the same origin that now serves the new web UI — technically not needed since
same-origin requests don't trigger CORS, but it's harmless).
"""

from pathlib import Path
import uvicorn
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from server.config import SERVER_HOST, SERVER_PORT, DATA_DIR, UPLOADS_DIR, CHROMA_DIR, AUDIO_DIR, IMAGES_DIR, get_logger
from server.db.database import init_db
from server.roles.manager import seed_default_roles
from server.api.routes import router

logger = get_logger(__name__)


class NoCacheStaticFiles(StaticFiles):
    """
    StaticFiles subclass that disables browser caching so HTML/CSS/JS edits
    show up on a normal refresh (no Ctrl+Shift+R needed during development).
    """
    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        # Strong no-cache directives — defeats every layer of browser caching.
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
        return response

# Resolve the ui_web directory relative to this file's parent's parent.
# Works whether you run `python -m server.main` or via uvicorn directly.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
UI_WEB_DIR = PROJECT_ROOT / "ui_web"


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    FastAPI lifespan handler — runs once on startup and once on shutdown.
    """
    logger.info("Starting AURA server...")

    # Create all data directories if they don't exist
    for d in (DATA_DIR, UPLOADS_DIR, CHROMA_DIR, AUDIO_DIR, IMAGES_DIR):
        d.mkdir(parents=True, exist_ok=True)
        logger.debug("Ensured directory: %s", d)

    # Create SQLite tables (Conversation, Message, Role, UserProfile, Setting)
    init_db()
    logger.info("Database initialized")

    # Insert the 8 built-in persona roles if the roles table is empty
    seed_default_roles()
    logger.info("Default roles seeded")

    if UI_WEB_DIR.is_dir():
        logger.info("Web UI directory found at: %s", UI_WEB_DIR)
    else:
        logger.warning("Web UI directory NOT found at: %s (frontend will 404)", UI_WEB_DIR)

    logger.info("AURA server ready on http://%s:%s", SERVER_HOST, SERVER_PORT)
    logger.info("→ Open http://localhost:%s in your browser for the web UI", SERVER_PORT)
    yield
    logger.info("AURA server shutting down.")


# ── FastAPI Application ──────────────────────────────────────────────────────

app = FastAPI(
    title="AURA API",
    description="Accurate, Understanding, Reasoning Assistant — local AI backend",
    version="0.1.0",
    lifespan=lifespan,
)

# CORS: same-origin requests (web UI served from same FastAPI process) don't
# need CORS. We allow common dev origins so you can also load ui_web/index.html
# via VS Code Live Server (5500), Vite (5173), CRA (3000), etc.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        # FastAPI itself (web UI mounted at /)
        "http://localhost:8000", "http://127.0.0.1:8000",
        # Legacy Streamlit UI
        "http://localhost:8501", "http://127.0.0.1:8501",
        # VS Code Live Server (default port)
        "http://localhost:5500", "http://127.0.0.1:5500",
        # Vite dev server
        "http://localhost:5173", "http://127.0.0.1:5173",
        # Create-React-App / generic dev server
        "http://localhost:3000", "http://127.0.0.1:3000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── API routes (mounted FIRST so /api/* takes priority over static files) ────
app.include_router(router, prefix="/api")

# ── Web UI (static files served at /) ────────────────────────────────────────
# html=True lets StaticFiles serve index.html for directory requests (the "/").
# Any request that doesn't match an /api/* route falls through here.
# If the ui_web directory is missing, we skip the mount so the API still works.
if UI_WEB_DIR.is_dir():
    app.mount("/", NoCacheStaticFiles(directory=str(UI_WEB_DIR), html=True), name="ui_web")


if __name__ == "__main__":
    uvicorn.run(
        "server.main:app",
        host=SERVER_HOST,
        port=SERVER_PORT,
        reload=False,
    )
