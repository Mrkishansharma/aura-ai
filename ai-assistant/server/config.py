"""
AURA Configuration — Central Settings Hub

All configuration is loaded from environment variables (defined in .env file).
Every module imports what it needs from here. Nothing reads .env directly.

Key design decisions:
  - All models (chat, reasoning, embedding, vision) are configurable via env vars
  - Storage paths are all under DATA_DIR for easy backup/migration
  - get_logger() provides a named logger for every module — use LOG_LEVEL to control verbosity
"""

import os
import logging
from pathlib import Path
from dotenv import load_dotenv

# Load .env file from project root (if it exists)
load_dotenv()

# Project root directory (one level above /server)
BASE_DIR = Path(__file__).parent.parent


# ── Logging ──────────────────────────────────────────────────────────────────
# Centralized logging config. Every module calls get_logger(__name__) to get
# its own named logger. Log level is controlled via LOG_LEVEL env var.
# Format: "2024-01-15 10:23:45 | INFO     | server.agent.graph        | message"
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()

logging.basicConfig(
    level=getattr(logging, LOG_LEVEL, logging.INFO),
    format="%(asctime)s | %(levelname)-8s | %(name)-25s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)


def get_logger(name: str) -> logging.Logger:
    """Get a named logger for any module. Usage: logger = get_logger(__name__)"""
    return logging.getLogger(name)


# ── Ollama Connection ────────────────────────────────────────────────────────
# Ollama runs locally and serves LLM inference via HTTP API.
# Default port is 11434. Start with: ollama serve
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")


# ── LLM Models ──────────────────────────────────────────────────────────────
# DEVELOPMENT: one model powers everything (simplest setup).
# PRODUCTION:  override each per-feature model separately for better quality.
#
# DEFAULT_MODEL — the single model used when a specific override isn't set.
#                 Recommended default: qwen2.5:7b (small, fast, handles all roles).
#
# Per-feature overrides (all fall back to DEFAULT_MODEL if blank / unset):
#   REASONING_MODEL — heavy model for factual & complex queries
#                     (e.g. deepseek-r1:14b with chain-of-thought)
#   CHAT_MODEL      — fast model for simple chat, classification, fact extraction,
#                     verification, and profile building
#   EMBED_MODEL     — embedding model that converts text → vectors for semantic search
#                     (dedicated models like nomic-embed-text give much better quality
#                      than using a chat model for embeddings)
#   VISION_MODEL    — multimodal model that understands images (e.g. llava:7b).
#                     Chat-only models like qwen2.5:7b cannot process images.
DEFAULT_MODEL = os.getenv("DEFAULT_MODEL", "qwen2.5:7b")

REASONING_MODEL = os.getenv("REASONING_MODEL") or DEFAULT_MODEL
CHAT_MODEL = os.getenv("CHAT_MODEL") or DEFAULT_MODEL
EMBED_MODEL = os.getenv("EMBED_MODEL") or DEFAULT_MODEL


# ── Server ───────────────────────────────────────────────────────────────────
# FastAPI/Uvicorn server settings. The Streamlit UI connects to this.
SERVER_HOST = os.getenv("SERVER_HOST", "0.0.0.0")
SERVER_PORT = int(os.getenv("SERVER_PORT", "8000"))


# ── Storage Paths ────────────────────────────────────────────────────────────
# All persistent data lives under DATA_DIR. Structure:
#   data/
#   ├── aura.db        — SQLite database (conversations, messages, roles, profile)
#   ├── chroma/        — ChromaDB vector database (semantic memories + document chunks)
#   ├── uploads/       — Uploaded documents (PDF, DOCX, TXT)
#   ├── audio/         — Temporary audio files
#   └── images/        — Generated images
DATA_DIR = Path(os.getenv("DATA_DIR", str(BASE_DIR / "data")))
CHROMA_DIR = Path(os.getenv("CHROMA_DIR", str(DATA_DIR / "chroma")))
UPLOADS_DIR = Path(os.getenv("UPLOADS_DIR", str(DATA_DIR / "uploads")))
DB_PATH = Path(os.getenv("DB_PATH", str(DATA_DIR / "aura.db")))


# ── Agent Pipeline Settings ──────────────────────────────────────────────────
# ACCURACY_MODE     — when True, the verifier checks factual claims against search results
# WEB_SEARCH_ENABLED — when True, factual queries trigger a DuckDuckGo web search
# MEMORY_TOP_K      — how many past memories/document chunks to retrieve per query
ACCURACY_MODE = os.getenv("ACCURACY_MODE", "true").lower() == "true"
WEB_SEARCH_ENABLED = os.getenv("WEB_SEARCH_ENABLED", "true").lower() == "true"
MAX_SEARCH_RESULTS = int(os.getenv("MAX_SEARCH_RESULTS", "5"))
MEMORY_TOP_K = int(os.getenv("MEMORY_TOP_K", "5"))
MAX_CONVERSATION_HISTORY = int(os.getenv("MAX_CONVERSATION_HISTORY", "20"))


# ── Voice / TTS ──────────────────────────────────────────────────────────────
# Text-to-speech uses edge-tts (free Microsoft neural TTS, no API key).
# TTS_VOICE — the voice to use. en-US-AriaNeural is a sweet, warm female voice.
# TTS_RATE  — speech speed: -50% (slow) to +100% (fast), +0% is normal
# TTS_PITCH — pitch shift: higher = sweeter sounding. +2Hz is a subtle lift.
TTS_VOICE = os.getenv("TTS_VOICE", "en-US-AriaNeural")
TTS_RATE = os.getenv("TTS_RATE", "+0%")
TTS_PITCH = os.getenv("TTS_PITCH", "+2Hz")

# Audio storage directory
AUDIO_DIR = Path(os.getenv("AUDIO_DIR", str(DATA_DIR / "audio")))


# ── Vision — Image Understanding ─────────────────────────────────────────────
# Uses Ollama's multimodal capability. The llava model can see and describe images.
# Must be pulled first: ollama pull llava:7b
# NOTE: If you fall back to DEFAULT_MODEL (e.g. qwen2.5:7b), vision will NOT work —
# qwen2.5 is text-only. Pull llava:7b and set VISION_MODEL=llava:7b when you need vision.
VISION_MODEL = os.getenv("VISION_MODEL") or DEFAULT_MODEL


# ── Vision — Image Generation ────────────────────────────────────────────────
# Uses HuggingFace diffusers library to run Stable Diffusion locally.
# The model (~4 GB) is downloaded automatically on first use.
# GPU (CUDA) recommended: ~10-30s/image. CPU works but slow: ~5-15 min/image.
IMAGE_GEN_MODEL = os.getenv("IMAGE_GEN_MODEL", "runwayml/stable-diffusion-v1-5")
IMAGE_GEN_STEPS = int(os.getenv("IMAGE_GEN_STEPS", "20"))      # More steps = better quality, slower
IMAGE_GEN_WIDTH = int(os.getenv("IMAGE_GEN_WIDTH", "512"))      # Must be multiple of 8
IMAGE_GEN_HEIGHT = int(os.getenv("IMAGE_GEN_HEIGHT", "512"))    # Must be multiple of 8
IMAGES_DIR = Path(os.getenv("IMAGES_DIR", str(DATA_DIR / "images")))


# ── Query Type Constants ─────────────────────────────────────────────────────
# The classifier categorizes every user message into one of these types.
# The router then decides which model and features to use for each type.
#   simple_chat — casual talk, greetings → fast model, no search, no verification
#   factual     — dates, stats, facts   → reasoning model + web search + verification
#   reasoning   — complex decisions      → reasoning model + RAG + verification
#   personal    — user's life/feelings   → fast model + RAG (retrieves user memories)
#   creative    — writing, stories       → fast model, no verification
QUERY_SIMPLE = "simple_chat"
QUERY_FACTUAL = "factual"
QUERY_REASONING = "reasoning"
QUERY_PERSONAL = "personal"
QUERY_CREATIVE = "creative"


# ── Confidence Level Constants ───────────────────────────────────────────────
# Assigned by the verifier after checking factual claims against web search results.
#   high      — 90%+ claims supported by sources
#   medium    — 60-90% claims supported
#   low       — 30-60% claims supported
#   uncertain — <30% supported or no sources to check against
CONFIDENCE_HIGH = "high"
CONFIDENCE_MEDIUM = "medium"
CONFIDENCE_LOW = "low"
CONFIDENCE_UNCERTAIN = "uncertain"
