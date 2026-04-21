"""
Pydantic Request/Response Schemas

These define the exact shape of JSON data flowing in and out of every API endpoint.
FastAPI uses these for automatic validation, docs generation, and serialization.

Organized by feature area:
  Chat      — the main streaming chat endpoint
  Conversations — listing, renaming, deleting conversations
  Roles     — persona CRUD
  Profile   — user profile built from conversation facts
  Settings  — read-only config info
  Voice     — speech-to-text and text-to-speech
  Vision    — image understanding and image generation
  Health    — backend status check
"""

from typing import Optional
from pydantic import BaseModel


# ── Chat ─────────────────────────────────────────────────────────────────────
# POST /api/chat — the main streaming chat endpoint

class ChatRequest(BaseModel):
    message: str                                # The user's text message
    conversation_id: Optional[str] = None       # If None, a new conversation is created
    role_id: Optional[int] = None               # Which persona to use (defaults to default role)
    image_b64: Optional[str] = None             # Base64-encoded image for vision chat (triggers llava model)


class MessageOut(BaseModel):
    """A single message returned when loading conversation history."""
    id: str
    role: str                                   # "user" or "assistant"
    content: str
    model_used: Optional[str]                   # Which model generated this (assistant only)
    confidence: Optional[str]                   # Verification confidence level (assistant only)
    sources: Optional[list[str]]                # URLs from web search (assistant only)
    thinking: Optional[str]                     # DeepSeek-R1 chain-of-thought (assistant only)
    created_at: str


# ── Conversations ─────────────────────────────────────────────────────────────

class ConversationOut(BaseModel):
    """Summary of a conversation for the sidebar list."""
    id: str
    title: str
    role_id: Optional[int]
    created_at: str
    updated_at: str


class RenameRequest(BaseModel):
    title: str


# ── Roles ─────────────────────────────────────────────────────────────────────
# Personas that shape AURA's personality via system prompts

class RoleOut(BaseModel):
    id: int
    name: str                                   # e.g. "Personal Assistant", "Best Friend"
    system_prompt: str                          # Injected into every LLM call
    voice_style: Optional[str]                  # Description like "warm, casual, honest"
    icon: Optional[str]                         # Emoji icon for the UI sidebar
    is_default: bool                            # Only one role is the default


class CreateRoleRequest(BaseModel):
    name: str
    system_prompt: str
    voice_style: Optional[str] = ""
    icon: Optional[str] = "🤖"


class UpdateRoleRequest(BaseModel):
    name: Optional[str] = None
    system_prompt: Optional[str] = None
    voice_style: Optional[str] = None
    icon: Optional[str] = None


# ── Profile ───────────────────────────────────────────────────────────────────
# Auto-generated summary of user — rebuilt from facts extracted from conversations

class ProfileOut(BaseModel):
    profile_text: str                           # Plain-text summary of what AURA knows about you


# ── Settings ──────────────────────────────────────────────────────────────────

class SettingsOut(BaseModel):
    """Read-only snapshot of current config. Change via .env file."""
    accuracy_mode: bool
    web_search_enabled: bool
    reasoning_model: str
    chat_model: str
    embed_model: str


class UpdateSettingsRequest(BaseModel):
    accuracy_mode: Optional[bool] = None
    web_search_enabled: Optional[bool] = None


# ── Voice ─────────────────────────────────────────────────────────────────────
# Speech-to-text (transcribe) and text-to-speech (synthesize)

class TranscriptionOut(BaseModel):
    """Returned by POST /api/voice/transcribe — the transcribed text."""
    text: str


class SynthesizeRequest(BaseModel):
    """Sent to POST /api/voice/synthesize — text to convert to speech."""
    text: str
    voice: Optional[str] = None                 # Override default TTS voice (e.g. "en-US-JennyNeural")


class VoiceInfo(BaseModel):
    """One available TTS voice from edge-tts."""
    name: str                                   # e.g. "en-US-AriaNeural"
    gender: str                                 # "Female" or "Male"
    locale: str                                 # e.g. "en-US"


# ── Vision ────────────────────────────────────────────────────────────────────
# Image understanding (llava model) and image generation (Stable Diffusion)

class ImageAnalyzeRequest(BaseModel):
    """Optional fields for POST /api/vision/analyze (image is sent as file upload)."""
    question: Optional[str] = ""                # Optional question about the image


class ImageAnalyzeOut(BaseModel):
    """Returned by POST /api/vision/analyze — the model's description of the image."""
    description: str


class ImageGenRequest(BaseModel):
    """Sent to POST /api/vision/generate — create an image from a text prompt."""
    prompt: str                                 # What to generate (e.g. "a cat on a mountain")
    negative_prompt: Optional[str] = ""         # What to avoid (e.g. "blurry, low quality")
    steps: Optional[int] = None                 # Inference steps (default: IMAGE_GEN_STEPS from config)
    width: Optional[int] = None                 # Image width in pixels (default: 512, must be multiple of 8)
    height: Optional[int] = None                # Image height in pixels (default: 512, must be multiple of 8)


class ImageGenOut(BaseModel):
    """Returned by POST /api/vision/generate — the generated image."""
    image_b64: str                              # Base64-encoded PNG image data
    prompt: str                                 # Echo of the input prompt
    steps: int                                  # Actual steps used
    width: int                                  # Actual width
    height: int                                 # Actual height


# ── Health ────────────────────────────────────────────────────────────────────

class HealthOut(BaseModel):
    """GET /api/health — quick check if Ollama is reachable and which models are available."""
    status: str                                 # "ok" or "degraded"
    ollama_reachable: bool
    models_available: list[str]                 # e.g. ["qwen2.5:7b", "deepseek-r1:14b", "llava:7b"]
