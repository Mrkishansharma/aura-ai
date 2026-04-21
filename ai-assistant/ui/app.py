"""
AURA — Streamlit Chat UI (Frontend)

Design goals:
  - SMOOTH: All API calls are cached with TTL, streaming is throttled to ~20fps.
  - BEAUTIFUL: Custom CSS for modern look (gradient accents, rounded bubbles,
    smooth transitions, proper typography).
  - RELIABLE: Non-blocking toasts instead of blocking errors, proper state
    management, no re-submission bugs.
  - FAST: Health/roles/conversations cached; expensive work only happens once
    per change, not on every Streamlit rerun.

Architecture:
  Streamlit reruns the entire script on every interaction. Expensive operations
  (API calls, hashing, etc.) are cached via @st.cache_data with short TTLs.
  Session state holds all UI state across reruns.
"""

import hashlib
import json
import base64
import time
import requests
import streamlit as st

API = "http://localhost:8000/api"
REQUEST_TIMEOUT = 10          # seconds for normal GET/POST
STREAM_TIMEOUT = 600          # seconds for /chat streaming (allow long vision calls)
IMAGE_GEN_TIMEOUT = 1800      # seconds for image generation (CPU can be slow)
TOKEN_STREAM_FPS = 20         # how often to redraw the streaming response (lower = smoother/faster)


# ═══════════════════════════════════════════════════════════════════════════
# Page Config & Custom CSS
# ═══════════════════════════════════════════════════════════════════════════

st.set_page_config(
    page_title="AURA",
    page_icon="🧠",
    layout="wide",
    initial_sidebar_state="expanded",
    menu_items={
        "About": "AURA — Accurate, Understanding, Reasoning Assistant. 100% local AI.",
    },
)

# Custom CSS for a modern, smooth look. Works with both light and dark themes.
CUSTOM_CSS = """
<style>
    /* ── Global tweaks ─────────────────────────────────────────────── */
    .main .block-container {
        padding-top: 1.5rem;
        padding-bottom: 6rem;
        max-width: 900px;
    }

    /* Smooth system font */
    html, body, [class*="css"] {
        font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto,
                     "Helvetica Neue", Arial, sans-serif;
    }

    /* ── Header gradient ────────────────────────────────────────────── */
    .aura-header {
        background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
        padding: 1rem 1.5rem;
        border-radius: 14px;
        margin-bottom: 1rem;
        color: white;
        box-shadow: 0 4px 14px rgba(102, 126, 234, 0.25);
    }
    .aura-header h2 { color: white; margin: 0; font-weight: 600; }
    .aura-header p  { color: rgba(255,255,255,0.9); margin: 0.25rem 0 0 0; font-size: 0.9rem; }

    /* ── Chat message bubbles ───────────────────────────────────────── */
    [data-testid="stChatMessage"] {
        padding: 1rem 1.25rem !important;
        border-radius: 16px !important;
        margin-bottom: 0.75rem !important;
        box-shadow: 0 1px 3px rgba(0,0,0,0.06);
        border: 1px solid rgba(0,0,0,0.04);
        animation: fadeIn 0.25s ease-out;
    }

    @keyframes fadeIn {
        from { opacity: 0; transform: translateY(4px); }
        to   { opacity: 1; transform: translateY(0); }
    }

    /* ── Buttons ───────────────────────────────────────────────────── */
    .stButton > button {
        border-radius: 10px !important;
        font-weight: 500 !important;
        transition: all 0.15s ease !important;
        border: 1px solid rgba(0,0,0,0.08) !important;
    }
    .stButton > button:hover {
        transform: translateY(-1px);
        box-shadow: 0 4px 12px rgba(0,0,0,0.08);
    }
    .stButton > button[kind="primary"] {
        background: linear-gradient(135deg, #667eea 0%, #764ba2 100%) !important;
        border: none !important;
        color: white !important;
    }

    /* ── Sidebar ───────────────────────────────────────────────────── */
    [data-testid="stSidebar"] {
        background: linear-gradient(180deg, #fafbff 0%, #f3f4fa 100%);
    }
    [data-testid="stSidebar"] h1 {
        background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
        font-weight: 700;
    }
    [data-testid="stSidebar"] .stButton > button {
        text-align: left;
        justify-content: flex-start;
    }

    /* ── Chat input ────────────────────────────────────────────────── */
    [data-testid="stChatInput"] {
        border-radius: 12px !important;
        box-shadow: 0 2px 10px rgba(0,0,0,0.05);
    }

    /* ── Expanders ─────────────────────────────────────────────────── */
    [data-testid="stExpander"] {
        border-radius: 10px !important;
        border: 1px solid rgba(0,0,0,0.06) !important;
        background: rgba(255,255,255,0.6);
    }

    /* ── Status badge pills ────────────────────────────────────────── */
    .aura-pill {
        display: inline-block;
        padding: 0.2rem 0.65rem;
        border-radius: 999px;
        font-size: 0.75rem;
        font-weight: 500;
        margin-right: 0.35rem;
    }
    .aura-pill-ok   { background: #d1fae5; color: #065f46; }
    .aura-pill-warn { background: #fef3c7; color: #92400e; }
    .aura-pill-err  { background: #fee2e2; color: #991b1b; }

    /* ── Thinking / reasoning info boxes ───────────────────────────── */
    [data-testid="stAlert"] {
        border-radius: 10px !important;
    }

    /* ── Scrollbar (webkit) ────────────────────────────────────────── */
    ::-webkit-scrollbar { width: 10px; height: 10px; }
    ::-webkit-scrollbar-track { background: transparent; }
    ::-webkit-scrollbar-thumb {
        background: rgba(0,0,0,0.15);
        border-radius: 5px;
    }
    ::-webkit-scrollbar-thumb:hover { background: rgba(0,0,0,0.25); }

    /* ── Hide the Streamlit "Deploy" button ─────────────────────────── */
    [data-testid="stDeployButton"] { display: none; }
</style>
"""
st.markdown(CUSTOM_CSS, unsafe_allow_html=True)


# ═══════════════════════════════════════════════════════════════════════════
# HTTP helpers (thin wrappers around `requests`)
# ═══════════════════════════════════════════════════════════════════════════

def api_get(path: str, default=None, timeout: int = REQUEST_TIMEOUT):
    try:
        r = requests.get(f"{API}{path}", timeout=timeout)
        r.raise_for_status()
        return r.json()
    except Exception:
        return default


def api_post(path: str, payload: dict | None = None, timeout: int = REQUEST_TIMEOUT):
    try:
        r = requests.post(f"{API}{path}", json=payload or {}, timeout=timeout)
        r.raise_for_status()
        return r.json()
    except Exception as e:
        return {"error": str(e)}


def api_delete(path: str, timeout: int = REQUEST_TIMEOUT):
    try:
        r = requests.delete(f"{API}{path}", timeout=timeout)
        r.raise_for_status()
        return r.json()
    except Exception as e:
        return {"error": str(e)}


# ═══════════════════════════════════════════════════════════════════════════
# Cached API calls — prevents re-fetching on every Streamlit rerun.
# TTL values tuned to balance freshness vs. performance.
# Call `.clear()` after a mutating action to invalidate.
# ═══════════════════════════════════════════════════════════════════════════

@st.cache_data(ttl=5, show_spinner=False)
def cached_health() -> dict:
    """Backend/Ollama status — cached 5s so it doesn't block every interaction."""
    return api_get("/health") or {"ollama_reachable": False, "models_available": []}


@st.cache_data(ttl=60, show_spinner=False)
def cached_roles() -> list[dict]:
    """Roles rarely change — cache longer."""
    return api_get("/roles", default=[])


@st.cache_data(ttl=10, show_spinner=False)
def cached_conversations() -> list[dict]:
    """Conversations update when user creates/deletes — short TTL."""
    return api_get("/conversations", default=[])


@st.cache_data(ttl=30, show_spinner=False)
def cached_profile() -> dict:
    return api_get("/profile", default={"profile_text": ""})


# ═══════════════════════════════════════════════════════════════════════════
# Voice & Vision helpers
# ═══════════════════════════════════════════════════════════════════════════

def transcribe_audio_via_api(audio_bytes: bytes) -> str | None:
    """Upload WAV bytes → get transcribed text. Returns None on failure."""
    try:
        resp = requests.post(
            f"{API}/voice/transcribe",
            files={"file": ("recording.wav", audio_bytes, "audio/wav")},
            timeout=30,
        )
        resp.raise_for_status()
        return resp.json().get("text")
    except Exception as e:
        st.toast(f"Transcription failed: {e}", icon="🔴")
        return None


def synthesize_speech_via_api(text: str) -> bytes | None:
    """Send text → get MP3 bytes. Returns None on failure."""
    try:
        resp = requests.post(
            f"{API}/voice/synthesize",
            json={"text": text},
            timeout=60,
        )
        resp.raise_for_status()
        return resp.content
    except Exception as e:
        st.toast(f"Speech synthesis failed: {e}", icon="🔴")
        return None


def generate_image_via_api(prompt: str, negative_prompt: str = "", steps: int = 20) -> str | None:
    """Request image generation → base64 PNG. None on failure."""
    try:
        resp = requests.post(
            f"{API}/vision/generate",
            json={"prompt": prompt, "negative_prompt": negative_prompt, "steps": steps},
            timeout=IMAGE_GEN_TIMEOUT,
        )
        resp.raise_for_status()
        return resp.json().get("image_b64")
    except Exception as e:
        st.toast(f"Image generation failed: {e}", icon="🔴")
        return None


def confidence_badge(c: str | None) -> str:
    return {
        "high":      "🟢 High confidence",
        "medium":    "🟡 Medium confidence",
        "low":       "🔴 Low confidence",
        "uncertain": "⚪ Uncertain — verify independently",
    }.get(c or "", "")


# ═══════════════════════════════════════════════════════════════════════════
# Session State Init
# ═══════════════════════════════════════════════════════════════════════════

_defaults = {
    "conversation_id":    None,
    "messages":           [],
    "role_id":            None,
    "voice_enabled":      False,
    "auto_speak":         False,
    "last_audio_hash":    None,     # Prevents re-transcribing the same recording
    "pending_image_b64":  None,     # Image waiting to be sent with next message
    "pending_image_name": None,
    "pending_image_bytes": None,    # For preview without re-decoding base64
}
for k, v in _defaults.items():
    st.session_state.setdefault(k, v)


# ═══════════════════════════════════════════════════════════════════════════
# Sidebar
# ═══════════════════════════════════════════════════════════════════════════

with st.sidebar:
    st.title("🧠 AURA")
    st.caption("Local AI · 100% free · Private")

    # ── Backend status (cached, won't block) ─────────────────────────────
    health = cached_health()
    models = health.get("models_available", [])
    if health.get("ollama_reachable"):
        st.markdown(
            f'<span class="aura-pill aura-pill-ok">● Online</span>'
            f'<span class="aura-pill aura-pill-ok">{len(models)} models</span>',
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            '<span class="aura-pill aura-pill-err">● Backend offline</span>',
            unsafe_allow_html=True,
        )
        with st.expander("How to fix"):
            st.code("python -m server.main", language="bash")
            st.caption("Start the backend in a separate terminal, then refresh.")
        st.stop()

    st.divider()

    # ── Role selector ────────────────────────────────────────────────────
    st.markdown("**🎭 Persona**")
    roles_data = cached_roles()
    role_options = {r["name"]: r["id"] for r in roles_data}

    if role_options:
        names = list(role_options.keys())
        current_name = next(
            (n for n, rid in role_options.items() if rid == st.session_state.role_id),
            names[0],
        )
        selected_name = st.selectbox(
            "Active persona",
            options=names,
            index=names.index(current_name),
            label_visibility="collapsed",
        )
        selected_role = next((r for r in roles_data if r["name"] == selected_name), None)
        if selected_role:
            st.session_state.role_id = selected_role["id"]
            icon = selected_role.get("icon", "🤖")
            style = selected_role.get("voice_style", "")
            st.caption(f"{icon} *{style}*" if style else icon)

    st.divider()

    # ── Voice toggles ────────────────────────────────────────────────────
    st.markdown("**🎙️ Voice**")
    st.session_state.voice_enabled = st.toggle(
        "Enable voice input",
        value=st.session_state.voice_enabled,
        help="Record voice instead of typing",
    )
    st.session_state.auto_speak = st.toggle(
        "Auto-speak responses",
        value=st.session_state.auto_speak,
        help="AURA reads every response aloud (sweet female voice)",
    )

    st.divider()

    # ── Conversations ────────────────────────────────────────────────────
    st.markdown("**💬 Conversations**")
    if st.button("➕ New conversation", use_container_width=True, type="primary"):
        st.session_state.conversation_id = None
        st.session_state.messages = []
        cached_conversations.clear()
        st.rerun()

    convos = cached_conversations()
    if convos:
        # Scrollable list container
        with st.container(height=260, border=False):
            for convo in convos[:30]:
                cols = st.columns([5, 1])
                with cols[0]:
                    label = convo["title"][:34] + ("…" if len(convo["title"]) > 34 else "")
                    is_active = convo["id"] == st.session_state.conversation_id
                    if st.button(
                        ("▸ " if is_active else "  ") + label,
                        key=f"convo_{convo['id']}",
                        use_container_width=True,
                    ):
                        st.session_state.conversation_id = convo["id"]
                        st.session_state.messages = api_get(
                            f"/conversations/{convo['id']}/messages", default=[]
                        )
                        st.rerun()
                with cols[1]:
                    if st.button("🗑", key=f"del_{convo['id']}", help="Delete"):
                        api_delete(f"/conversations/{convo['id']}")
                        if st.session_state.conversation_id == convo["id"]:
                            st.session_state.conversation_id = None
                            st.session_state.messages = []
                        cached_conversations.clear()
                        st.rerun()
    else:
        st.caption("_No conversations yet._")

    st.divider()

    # ── Document upload ──────────────────────────────────────────────────
    with st.expander("📄 Upload Document"):
        uploaded = st.file_uploader(
            "PDF, DOCX, or TXT",
            type=["pdf", "docx", "doc", "txt"],
            label_visibility="collapsed",
        )
        if uploaded:
            with st.spinner("Ingesting…"):
                try:
                    resp = requests.post(
                        f"{API}/documents/upload",
                        files={"file": (uploaded.name, uploaded.getvalue(), uploaded.type)},
                        timeout=120,
                    )
                    resp.raise_for_status()
                    meta = resp.json()
                    st.toast(
                        f"Ingested {meta['filename']} ({meta['chunks']} chunks)",
                        icon="✅",
                    )
                except Exception as e:
                    st.toast(f"Upload failed: {e}", icon="🔴")

    # ── User profile ─────────────────────────────────────────────────────
    with st.expander("🧬 What AURA knows about you"):
        profile = cached_profile()
        text = profile.get("profile_text", "")
        if text:
            st.markdown(text)
        else:
            st.caption("_No profile yet — keep chatting!_")
        if st.button("🔄 Rebuild profile", use_container_width=True):
            with st.spinner("Rebuilding…"):
                api_post("/profile/rebuild", timeout=120)
            cached_profile.clear()
            st.toast("Profile rebuilt", icon="✅")
            st.rerun()

    # ── Available models ─────────────────────────────────────────────────
    if models:
        with st.expander("📦 Models loaded"):
            for m in models:
                st.code(m, language="")


# ═══════════════════════════════════════════════════════════════════════════
# Main area — Header
# ═══════════════════════════════════════════════════════════════════════════

# Active role info for the header
active_role = next((r for r in roles_data if r["id"] == st.session_state.role_id), None)
role_icon = active_role.get("icon", "🤖") if active_role else "🤖"
role_name = active_role.get("name", "Assistant") if active_role else "Assistant"
role_style = active_role.get("voice_style", "") if active_role else ""

st.markdown(
    f'<div class="aura-header">'
    f'<h2>{role_icon}  {role_name}</h2>'
    f'<p>{role_style or "Your local AI assistant — private, accurate, helpful."}</p>'
    f'</div>',
    unsafe_allow_html=True,
)


# ═══════════════════════════════════════════════════════════════════════════
# Image Generation Panel
# ═══════════════════════════════════════════════════════════════════════════

with st.expander("🎨 Generate Image (Stable Diffusion)", expanded=False):
    st.caption(
        "Creates images locally. First run downloads ~4 GB. "
        "GPU: ~30s · CPU: several minutes."
    )
    col_prompt, col_ctrl = st.columns([3, 1])
    with col_prompt:
        gen_prompt = st.text_input(
            "Prompt",
            placeholder="a serene mountain lake at golden hour, photorealistic",
            key="gen_prompt",
            label_visibility="collapsed",
        )
        gen_negative = st.text_input(
            "Negative prompt (optional)",
            placeholder="blurry, low quality, deformed",
            key="gen_negative",
            label_visibility="collapsed",
        )
    with col_ctrl:
        gen_steps = st.slider("Steps", 10, 50, 20, 5)
        do_generate = st.button("🎨 Generate", use_container_width=True, type="primary")

    if do_generate:
        if not gen_prompt.strip():
            st.toast("Please enter a prompt first.", icon="⚠️")
        else:
            with st.status("Generating image…", expanded=True) as status:
                status.write(f"📝 Prompt: {gen_prompt}")
                status.write(f"⚙️  {gen_steps} steps · 512×512")
                image_b64 = generate_image_via_api(gen_prompt, gen_negative, gen_steps)
                if image_b64:
                    status.update(label="✅ Image generated!", state="complete")
                else:
                    status.update(label="❌ Generation failed", state="error")

            if image_b64:
                img_bytes = base64.b64decode(image_b64)
                st.image(img_bytes, caption=gen_prompt[:80], use_container_width=True)
                st.download_button(
                    "⬇ Download PNG",
                    data=img_bytes,
                    file_name="aura_generated.png",
                    mime="image/png",
                )


# ═══════════════════════════════════════════════════════════════════════════
# Message History Render
# ═══════════════════════════════════════════════════════════════════════════

for i, msg in enumerate(st.session_state.messages):
    role = msg.get("role", "user")
    content = msg.get("content", "")
    confidence = msg.get("confidence")
    sources = msg.get("sources") or []
    thinking = msg.get("thinking")
    image_b64 = msg.get("image_b64")

    with st.chat_message(role, avatar=("👤" if role == "user" else role_icon)):
        if image_b64 and role == "user":
            try:
                st.image(base64.b64decode(image_b64), width=280)
            except Exception:
                pass

        if content:
            st.markdown(content)

        if confidence:
            st.caption(confidence_badge(confidence))

        if sources:
            with st.expander("📚 Sources"):
                for s in sources:
                    if s:
                        st.markdown(f"- [{s}]({s})")

        if thinking:
            with st.expander("🧠 Reasoning"):
                st.markdown(thinking)

        # Speak-back button for assistant messages
        if role == "assistant" and content:
            msg_key = msg.get("id", f"msg_{i}")
            if st.button("🔊 Listen", key=f"speak_{msg_key}", help="Read this response aloud"):
                with st.spinner("Generating speech…"):
                    audio_data = synthesize_speech_via_api(content)
                if audio_data:
                    st.audio(audio_data, format="audio/mpeg")


# ═══════════════════════════════════════════════════════════════════════════
# Voice Input & Image Attachment (above the chat input)
# ═══════════════════════════════════════════════════════════════════════════

voice_text = None

# Voice input (conditional)
if st.session_state.voice_enabled:
    with st.container(border=True):
        st.caption("🎙️ **Voice Input** — record a message, then submit")
        audio_input = st.audio_input(
            label="Record voice",
            label_visibility="collapsed",
            key="voice_recorder",
        )
        if audio_input is not None:
            audio_bytes = audio_input.read()
            if audio_bytes:
                audio_hash = hashlib.md5(audio_bytes).hexdigest()
                if audio_hash != st.session_state.last_audio_hash:
                    st.session_state.last_audio_hash = audio_hash
                    with st.spinner("Transcribing…"):
                        voice_text = transcribe_audio_via_api(audio_bytes)
                if voice_text:
                    st.info(f"🎤 **Heard:** *\"{voice_text}\"*")

# Image attachment (always visible but collapsed)
with st.expander("📎 Attach image (vision chat)"):
    st.caption("Upload an image and AURA will see it with your next message.")
    attached_file = st.file_uploader(
        "Choose image",
        type=["jpg", "jpeg", "png", "webp"],
        key="vision_attach",
        label_visibility="collapsed",
    )
    if attached_file is not None:
        img_bytes = attached_file.read()
        st.session_state.pending_image_b64 = base64.b64encode(img_bytes).decode("utf-8")
        st.session_state.pending_image_name = attached_file.name
        st.session_state.pending_image_bytes = img_bytes

    # Show current pending attachment
    if st.session_state.pending_image_bytes:
        col_preview, col_remove = st.columns([3, 1])
        with col_preview:
            st.image(
                st.session_state.pending_image_bytes,
                caption=f"📎 {st.session_state.pending_image_name}",
                width=220,
            )
        with col_remove:
            if st.button("❌ Remove", use_container_width=True):
                st.session_state.pending_image_b64 = None
                st.session_state.pending_image_name = None
                st.session_state.pending_image_bytes = None
                st.rerun()


# ═══════════════════════════════════════════════════════════════════════════
# Chat Input + Streaming Response
# ═══════════════════════════════════════════════════════════════════════════

user_input = st.chat_input("Talk to AURA…")

# Text input takes priority; otherwise use voice transcription
active_input = user_input or voice_text

if active_input:
    has_image = bool(st.session_state.pending_image_b64)
    image_b64 = st.session_state.pending_image_b64

    # ── Show user turn immediately ────────────────────────────────────────
    with st.chat_message("user", avatar="👤"):
        if has_image and st.session_state.pending_image_bytes:
            st.image(st.session_state.pending_image_bytes, width=280)
        st.markdown(active_input)

    # Clear pending image BEFORE streaming so it doesn't re-send on rerun
    st.session_state.pending_image_b64 = None
    st.session_state.pending_image_name = None
    st.session_state.pending_image_bytes = None

    # ── Stream assistant response ─────────────────────────────────────────
    with st.chat_message("assistant", avatar=role_icon):
        status_ph   = st.empty()
        thinking_ph = st.empty()
        response_ph = st.empty()

        full_response = ""
        full_thinking = ""
        confidence    = None
        sources       = []
        conversation_id = st.session_state.conversation_id

        # Throttling — only redraw ~N times per second for smooth streaming
        redraw_interval = 1.0 / TOKEN_STREAM_FPS
        last_redraw = 0.0

        try:
            with requests.post(
                f"{API}/chat",
                json={
                    "message":         active_input,
                    "conversation_id": conversation_id,
                    "role_id":         st.session_state.role_id,
                    "image_b64":       image_b64,
                },
                stream=True,
                timeout=STREAM_TIMEOUT,
            ) as resp:
                resp.raise_for_status()

                for raw_line in resp.iter_lines():
                    if not raw_line:
                        continue
                    try:
                        event = json.loads(raw_line)
                    except json.JSONDecodeError:
                        continue

                    etype = event.get("type")

                    if etype == "conversation_id":
                        st.session_state.conversation_id = event["content"]

                    elif etype == "status":
                        status_ph.caption(f"⚙️ {event['content']}")

                    elif etype == "thinking":
                        full_thinking += event["content"]
                        now = time.time()
                        if now - last_redraw >= redraw_interval:
                            preview = full_thinking[-400:] if len(full_thinking) > 400 else full_thinking
                            thinking_ph.info(f"🧠 **Reasoning…**\n\n{preview}")
                            last_redraw = now

                    elif etype == "token":
                        full_response += event["content"]
                        now = time.time()
                        if now - last_redraw >= redraw_interval:
                            response_ph.markdown(full_response + " ▌")
                            last_redraw = now

                    elif etype == "done":
                        full_response = event.get("content", full_response)
                        full_thinking = event.get("thinking", full_thinking)
                        confidence    = event.get("confidence")
                        sources       = event.get("sources", [])

                    elif etype == "error":
                        st.error(f"Error: {event['content']}")

        except requests.exceptions.ReadTimeout:
            st.error("⏱ The response took too long. Try a simpler question or check Ollama.")
        except requests.exceptions.ConnectionError:
            st.error("🔌 Lost connection to the backend. Is `python -m server.main` still running?")
        except Exception as e:
            st.error(f"Connection error: {e}")

        # Clear live placeholders, render final response
        status_ph.empty()
        thinking_ph.empty()
        if full_response:
            response_ph.markdown(full_response)
        else:
            response_ph.empty()

        if confidence:
            st.caption(confidence_badge(confidence))

        if sources:
            with st.expander("📚 Sources"):
                for s in sources:
                    if s:
                        st.markdown(f"- [{s}]({s})")

        if full_thinking:
            with st.expander("🧠 Reasoning"):
                st.markdown(full_thinking)

        # Auto-speak (non-blocking if possible)
        if st.session_state.auto_speak and full_response:
            with st.spinner("🔊 Generating voice…"):
                audio_data = synthesize_speech_via_api(full_response)
            if audio_data:
                st.audio(audio_data, format="audio/mpeg", autoplay=True)

    # ── Persist turn + refresh conversation list ─────────────────────────
    st.session_state.messages.append({
        "role":      "user",
        "content":   active_input,
        "image_b64": image_b64,
    })
    st.session_state.messages.append({
        "role":       "assistant",
        "content":    full_response,
        "confidence": confidence,
        "sources":    sources,
        "thinking":   full_thinking,
    })
    # New message → conversations list changed → invalidate cache
    cached_conversations.clear()
