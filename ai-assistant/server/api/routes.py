"""
API Routes — All HTTP Endpoints

Every route is under the /api prefix (configured in main.py).

Endpoint groups:
  /health                     — check if Ollama is running and which models are available
  /chat                       — POST: stream a chat response (NDJSON events)
  /conversations              — list, delete, rename conversations
  /conversations/{id}/messages — load message history for a conversation
  /roles                      — CRUD for persona roles (8 defaults + custom)
  /profile                    — get/rebuild auto-generated user profile
  /documents/upload           — upload PDF/DOCX/TXT for RAG (chunked + embedded)
  /voice/transcribe           — upload WAV audio → get text back (Google free STT)
  /voice/synthesize           — send text → get MP3 audio back (edge-tts sweet girl voice)
  /voice/voices               — list available TTS voices
  /vision/analyze             — upload image → get text description (Ollama llava)
  /vision/generate            — send prompt → get generated PNG image (Stable Diffusion)
  /settings                   — read-only current configuration
"""

import base64
import json
import httpx
from fastapi import APIRouter, UploadFile, File, Form, HTTPException
from fastapi.responses import StreamingResponse, Response

from server.config import (
    OLLAMA_BASE_URL, REASONING_MODEL, CHAT_MODEL, EMBED_MODEL,
    ACCURACY_MODE, WEB_SEARCH_ENABLED,
    IMAGE_GEN_STEPS, IMAGE_GEN_WIDTH, IMAGE_GEN_HEIGHT,
    get_logger,
)
from server.api.schemas import (
    ChatRequest, ConversationOut, MessageOut, RenameRequest,
    RoleOut, CreateRoleRequest, UpdateRoleRequest,
    ProfileOut, SettingsOut, UpdateSettingsRequest, HealthOut,
    TranscriptionOut, SynthesizeRequest, VoiceInfo,
    ImageAnalyzeRequest, ImageAnalyzeOut, ImageGenRequest, ImageGenOut,
)
from server.agent.graph import run_agent
from server.memory.conversation_store import (
    create_conversation, list_conversations, get_messages,
    delete_conversation, rename_conversation,
)
from server.memory.profile_builder import get_user_profile, rebuild_user_profile
from server.roles.manager import list_roles, get_role, create_role, update_role, delete_role
from server.tools.document_loader import ingest_document
from server.tools.voice import transcribe_audio, synthesize_speech, list_voices
from server.tools.image_vision import analyze_image
from server.tools.image_gen import generate_image

logger = get_logger(__name__)

router = APIRouter()


# ── Health ────────────────────────────────────────────────────────────────────

@router.get("/health", response_model=HealthOut)
async def health():
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(f"{OLLAMA_BASE_URL}/api/tags")
            resp.raise_for_status()
            models = [m["name"] for m in resp.json().get("models", [])]
            logger.debug("Health check OK — %d models available", len(models))
            return HealthOut(status="ok", ollama_reachable=True, models_available=models)
    except Exception as e:
        logger.warning("Health check failed — Ollama unreachable: %s", e)
        return HealthOut(status="degraded", ollama_reachable=False, models_available=[])


# ── Chat (streaming) ──────────────────────────────────────────────────────────

@router.post("/chat")
async def chat(req: ChatRequest):
    """
    Accepts a chat message (optionally with an attached image) and streams back
    NDJSON events. Each line is a JSON object.
    """
    conversation_id = req.conversation_id
    if not conversation_id:
        title = req.message[:60] + ("..." if len(req.message) > 60 else "")
        conversation_id = create_conversation(title=title, role_id=req.role_id)
        logger.info(
            "New conversation: id=%s, role_id=%s, has_image=%s",
            conversation_id, req.role_id, bool(req.image_b64),
        )
    else:
        logger.info(
            "Continuing conversation: id=%s, has_image=%s",
            conversation_id, bool(req.image_b64),
        )

    async def event_stream():
        yield json.dumps({"type": "conversation_id", "content": conversation_id}) + "\n"
        async for event in run_agent(
            message=req.message,
            conversation_id=conversation_id,
            role_id=req.role_id,
            image_b64=req.image_b64,
        ):
            yield json.dumps(event) + "\n"

    return StreamingResponse(event_stream(), media_type="application/x-ndjson")


# ── Conversations ─────────────────────────────────────────────────────────────

@router.get("/conversations", response_model=list[ConversationOut])
def get_conversations():
    convos = list_conversations()
    return [
        ConversationOut(
            id=c.id,
            title=c.title,
            role_id=c.role_id,
            created_at=c.created_at.isoformat(),
            updated_at=c.updated_at.isoformat(),
        )
        for c in convos
    ]


@router.get("/conversations/{conversation_id}/messages", response_model=list[MessageOut])
def get_conversation_messages(conversation_id: str):
    messages = get_messages(conversation_id)
    result = []
    for m in messages:
        sources = json.loads(m.sources) if m.sources else None
        result.append(MessageOut(
            id=m.id,
            role=m.role,
            content=m.content,
            model_used=m.model_used,
            confidence=m.confidence,
            sources=sources,
            thinking=m.thinking,
            created_at=m.created_at.isoformat(),
        ))
    return result


@router.delete("/conversations/{conversation_id}")
def remove_conversation(conversation_id: str):
    if not delete_conversation(conversation_id):
        raise HTTPException(status_code=404, detail="Conversation not found")
    return {"deleted": True}


@router.put("/conversations/{conversation_id}/rename")
def rename_convo(conversation_id: str, req: RenameRequest):
    if not rename_conversation(conversation_id, req.title):
        raise HTTPException(status_code=404, detail="Conversation not found")
    return {"renamed": True}


# ── Roles ─────────────────────────────────────────────────────────────────────

@router.get("/roles", response_model=list[RoleOut])
def get_roles():
    roles = list_roles()
    return [
        RoleOut(
            id=r.id,
            name=r.name,
            system_prompt=r.system_prompt,
            voice_style=r.voice_style,
            icon=r.icon,
            is_default=r.is_default,
        )
        for r in roles
    ]


@router.post("/roles", response_model=RoleOut)
def add_role(req: CreateRoleRequest):
    role = create_role(
        name=req.name,
        system_prompt=req.system_prompt,
        voice_style=req.voice_style or "",
        icon=req.icon or "🤖",
    )
    return RoleOut(
        id=role.id,
        name=role.name,
        system_prompt=role.system_prompt,
        voice_style=role.voice_style,
        icon=role.icon,
        is_default=role.is_default,
    )


@router.put("/roles/{role_id}", response_model=RoleOut)
def modify_role(role_id: int, req: UpdateRoleRequest):
    updates = {k: v for k, v in req.model_dump().items() if v is not None}
    role = update_role(role_id, **updates)
    if not role:
        raise HTTPException(status_code=404, detail="Role not found")
    return RoleOut(
        id=role.id,
        name=role.name,
        system_prompt=role.system_prompt,
        voice_style=role.voice_style,
        icon=role.icon,
        is_default=role.is_default,
    )


@router.delete("/roles/{role_id}")
def remove_role(role_id: int):
    if not delete_role(role_id):
        raise HTTPException(status_code=404, detail="Role not found or is a default role")
    return {"deleted": True}


# ── User Profile ──────────────────────────────────────────────────────────────

@router.get("/profile", response_model=ProfileOut)
def get_profile():
    return ProfileOut(profile_text=get_user_profile())


@router.post("/profile/rebuild", response_model=ProfileOut)
async def trigger_profile_rebuild():
    text = await rebuild_user_profile()
    return ProfileOut(profile_text=text)


# ── Documents ─────────────────────────────────────────────────────────────────

@router.post("/documents/upload")
async def upload_document(file: UploadFile = File(...)):
    allowed = {".pdf", ".docx", ".doc", ".txt"}
    suffix = "." + file.filename.rsplit(".", 1)[-1].lower() if "." in file.filename else ""
    if suffix not in allowed:
        logger.warning("Rejected upload: unsupported type '%s' for file '%s'", suffix, file.filename)
        raise HTTPException(status_code=400, detail=f"Unsupported file type. Allowed: {allowed}")

    logger.info("Ingesting document: '%s'", file.filename)
    content = await file.read()
    metadata = await ingest_document(content, file.filename)
    logger.info("Document ingested: %s — %d chunks, %d chars",
                metadata.get("filename"), metadata.get("chunks"), metadata.get("characters"))
    return {"success": True, **metadata}


# ── Voice ─────────────────────────────────────────────────────────────────────

@router.post("/voice/transcribe", response_model=TranscriptionOut)
async def transcribe(file: UploadFile = File(...)):
    """Accept WAV audio, return transcribed text (Google free STT)."""
    audio_bytes = await file.read()
    if not audio_bytes:
        logger.warning("Received empty audio file for transcription")
        raise HTTPException(status_code=400, detail="Empty audio file")
    logger.info("Received audio for transcription: %d bytes, content_type=%s",
                len(audio_bytes), file.content_type)
    try:
        text = await transcribe_audio(audio_bytes)
        return TranscriptionOut(text=text)
    except ValueError as e:
        logger.warning("Transcription failed (bad audio): %s", e)
        raise HTTPException(status_code=422, detail=str(e))
    except ConnectionError as e:
        logger.error("Transcription failed (service error): %s", e)
        raise HTTPException(status_code=503, detail=str(e))


@router.post("/voice/synthesize")
async def synthesize(req: SynthesizeRequest):
    """Convert text to speech, return MP3 bytes (edge-tts, sweet girl voice)."""
    if not req.text.strip():
        raise HTTPException(status_code=400, detail="Empty text")
    logger.info("TTS request: voice=%s, text_length=%d", req.voice or "default", len(req.text))
    try:
        audio_bytes = await synthesize_speech(req.text, voice=req.voice)
        return Response(
            content=audio_bytes,
            media_type="audio/mpeg",
            headers={"Content-Disposition": "inline; filename=aura_speech.mp3"},
        )
    except Exception as e:
        logger.error("TTS synthesis failed: %s", e)
        raise HTTPException(status_code=500, detail=f"TTS failed: {e}")


@router.get("/voice/voices", response_model=list[VoiceInfo])
async def get_voices(language: str = "en"):
    """List available TTS voices filtered by language."""
    logger.debug("Fetching voice list for language=%s", language)
    voices = await list_voices(language)
    return [VoiceInfo(**v) for v in voices]


# ── Vision — Image Understanding ──────────────────────────────────────────────

@router.post("/vision/analyze", response_model=ImageAnalyzeOut)
async def analyze_image_endpoint(
    file: UploadFile = File(...),
    question: str = Form(""),
):
    """
    Upload an image (JPEG/PNG/WEBP) and get a text description from the
    vision model (llava:7b). Optionally ask a specific question about it.
    """
    allowed_types = {"image/jpeg", "image/png", "image/webp", "image/gif"}
    if file.content_type and file.content_type not in allowed_types:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported image type '{file.content_type}'. Use JPEG, PNG, or WEBP.",
        )

    image_bytes = await file.read()
    if not image_bytes:
        raise HTTPException(status_code=400, detail="Empty image file")

    logger.info(
        "Vision analyze request: filename=%s, size=%d bytes, question='%s'",
        file.filename, len(image_bytes), question[:80],
    )
    try:
        description = await analyze_image(image_bytes, question=question)
        return ImageAnalyzeOut(description=description)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except ConnectionError as e:
        raise HTTPException(status_code=503, detail=str(e))


# ── Vision — Image Generation ─────────────────────────────────────────────────

@router.post("/vision/generate", response_model=ImageGenOut)
async def generate_image_endpoint(req: ImageGenRequest):
    """
    Generate an image from a text prompt using local Stable Diffusion.
    Returns base64-encoded PNG. First call downloads the model (~4 GB).
    GPU: ~10-30s per image. CPU: ~5-15 minutes.
    """
    if not req.prompt.strip():
        raise HTTPException(status_code=400, detail="Prompt cannot be empty")

    steps = req.steps or IMAGE_GEN_STEPS
    width = req.width or IMAGE_GEN_WIDTH
    height = req.height or IMAGE_GEN_HEIGHT

    logger.info(
        "Image generation request: prompt='%s', steps=%d, size=%dx%d",
        req.prompt[:80], steps, width, height,
    )
    try:
        png_bytes = await generate_image(
            prompt=req.prompt,
            negative_prompt=req.negative_prompt or "",
            steps=steps,
            width=width,
            height=height,
        )
        image_b64 = base64.b64encode(png_bytes).decode("utf-8")
        return ImageGenOut(
            image_b64=image_b64,
            prompt=req.prompt,
            steps=steps,
            width=width,
            height=height,
        )
    except ImportError as e:
        raise HTTPException(status_code=503, detail=str(e))
    except RuntimeError as e:
        raise HTTPException(status_code=500, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


# ── Settings ──────────────────────────────────────────────────────────────────

@router.get("/settings", response_model=SettingsOut)
def get_settings():
    return SettingsOut(
        accuracy_mode=ACCURACY_MODE,
        web_search_enabled=WEB_SEARCH_ENABLED,
        reasoning_model=REASONING_MODEL,
        chat_model=CHAT_MODEL,
        embed_model=EMBED_MODEL,
    )
