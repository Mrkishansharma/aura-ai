# Layer 2 — Voice, Vision & Code Quality

## What Was Done in This Layer

This layer adds four major features to AURA:
1. **Voice Input** — Record your voice and have it transcribed to text automatically
2. **Voice Output (TTS)** — AURA reads responses aloud in a sweet, natural female voice
3. **Image Understanding** — Upload an image and AURA describes/analyzes it using a local vision model
4. **Image Generation** — Type a prompt and AURA generates a photo-quality image locally with Stable Diffusion

It also fixes several bugs found in Layer 1 and adds **proper structured logging** throughout the entire codebase.

---

## 9. Vision — Image Understanding

### How It Works

The user can attach an image to any chat message. The image travels through the full pipeline using Ollama's `llava:7b` multimodal model (same Ollama server, no extra setup beyond the model pull).

**Flow:**
```
User uploads image + types question
         ↓
Frontend base64-encodes the image
         ↓
POST /api/chat  { message, image_b64, ... }
         ↓
graph.py detects image_b64 → overrides model to VISION_MODEL (llava:7b)
         ↓
generator.py includes "images": [b64] in the Ollama API call
         ↓
llava model analyzes image + answers question, streams tokens back
         ↓
Response displayed in chat (with image preview)
```

There is also a **standalone analyze endpoint** (`POST /api/vision/analyze`) that accepts an image file + optional question and returns a plain text description. The UI expander "📎 Attach image" uses this flow.

### Setup Required

Pull the vision model once:
```bash
ollama pull llava:7b   # ~4.7 GB
```

That's it — no API key, no separate service, runs entirely local.

### Configuration

```env
VISION_MODEL=llava:7b    # or llava:13b for better quality (8 GB)
```

### Files Added / Changed

| File | Change |
|------|--------|
| `server/tools/image_vision.py` | **NEW** — `analyze_image()`, base64 encoding |
| `server/config.py` | Added `VISION_MODEL` |
| `server/api/schemas.py` | Added `image_b64` to `ChatRequest`; `ImageAnalyzeRequest/Out` |
| `server/api/routes.py` | Added `POST /api/vision/analyze` |
| `server/agent/graph.py` | Accepts `image_b64`, overrides model to vision when image present |
| `server/agent/generator.py` | Adds `"images"` key to Ollama message when `image_b64` is set |
| `ui/app.py` | "📎 Attach image" expander, image preview in chat history |

---

## 10. Vision — Image Generation

### How It Works

The user opens the "🎨 Generate Image" expander, enters a prompt, and clicks Generate. The backend uses the local **Stable Diffusion** model (via HuggingFace `diffusers` library) to produce a PNG image completely offline.

**Flow:**
```
User types prompt → clicks Generate
         ↓
POST /api/vision/generate { prompt, negative_prompt, steps }
         ↓
Backend: lazy-loads StableDiffusionPipeline (cached after first load)
         ↓
Runs inference: 20 steps × 512×512 (configurable)
         ↓
Returns base64-encoded PNG
         ↓
UI displays image + Download button
```

### First-Run Behaviour

On the very first request, the model (~4 GB) is automatically downloaded from HuggingFace to your local cache (`~/.cache/huggingface/`). Subsequent runs reuse the cache — no re-download.

### Performance

| Hardware | Time per image (512×512, 20 steps) |
|----------|------------------------------------|
| GPU (CUDA) | ~10–30 seconds |
| CPU only | ~5–15 minutes |

The pipeline is lazy-loaded and **cached in memory** after the first generation — subsequent calls in the same session are fast.

### Memory Optimizations

- CPU mode: attention slicing enabled automatically (lower RAM usage)
- GPU mode: `float16` precision for faster inference
- OOM recovery: catches `out of memory` and returns a helpful error with instructions to reduce size

### Configuration

```env
IMAGE_GEN_MODEL=runwayml/stable-diffusion-v1-5   # ~4 GB, good quality
IMAGE_GEN_STEPS=20      # more steps = better quality + slower
IMAGE_GEN_WIDTH=512
IMAGE_GEN_HEIGHT=512
IMAGES_DIR=./data/images
```

**Alternative lighter model** (lower quality, ~1.7 GB):
```env
IMAGE_GEN_MODEL=nota-ai/bk-sdm-small
```

### Files Added / Changed

| File | Change |
|------|--------|
| `server/tools/image_gen.py` | **NEW** — lazy pipeline loading, `generate_image()` |
| `server/config.py` | Added `IMAGE_GEN_MODEL`, `IMAGE_GEN_STEPS`, `IMAGE_GEN_WIDTH/HEIGHT`, `IMAGES_DIR` |
| `server/api/schemas.py` | Added `ImageGenRequest`, `ImageGenOut` |
| `server/api/routes.py` | Added `POST /api/vision/generate` |
| `server/main.py` | Creates `IMAGES_DIR` on startup |
| `requirements.txt` | Added `diffusers`, `transformers`, `torch`, `accelerate`, `Pillow` |
| `ui/app.py` | "🎨 Generate Image" expander with prompt/negative/steps controls + download |

---

## 11. Bug Fixes (This Pass)

### 11a. Streaming State Machine Rewrite (`server/agent/generator.py`)

**Problem:** The original DeepSeek-R1 streaming logic used three overlapping `if` blocks that:
- Could double-yield tokens when both the `in_thinking` block and the bottom `elif` matched
- Dropped tokens at the `</think>` boundary (`raw_buffer.rstrip().endswith("</think>")` is only true for exactly one instant)
- Had no fallback when DeepSeek-R1 skips the thinking block entirely (response becomes invisible)

**Fix:** Replaced with a clean three-state machine: `"before"` → `"inside"` → `"after"`

```
"before":  accumulating — waiting for <think> tag
            if no <think> after 80 chars → switch to "after" (model skipped thinking)
"inside":  streaming as thinking tokens
            when </think> arrives in a token → split it cleanly, emit remainder as answer
"after":   streaming as answer tokens
```

Key improvements:
- No more duplicate yields
- Correct handling of the transition token (the one containing `</think>`)
- Fallback ensures response is always visible even without thinking block

### 11b. `asyncio.get_event_loop()` Deprecation (`server/tools/voice.py`)

Python 3.10+ deprecates `asyncio.get_event_loop()` inside running async code.

**Fix:** Changed to `asyncio.get_running_loop()`.

### 11c. Voice Re-submission Bug (`ui/app.py`)

**Problem:** Streamlit reruns the entire script on every interaction. The `st.audio_input` widget retained its audio value across reruns, causing the same recording to be re-transcribed and re-submitted on every rerun cycle.

**Fix:** MD5-hash the audio bytes and store the hash in `st.session_state.last_audio_hash`. Before transcribing, check if the hash matches — if yes, skip (already processed).

```python
audio_hash = hashlib.md5(audio_bytes).hexdigest()
if audio_hash != st.session_state.last_audio_hash:
    st.session_state.last_audio_hash = audio_hash
    voice_text = transcribe_audio_via_api(audio_bytes)
```

---

## 12. Complete File Change List (This Pass)

### New Files
| File | Purpose |
|------|---------|
| `server/tools/image_vision.py` | Image understanding via Ollama llava |
| `server/tools/image_gen.py` | Image generation via Stable Diffusion |

### Modified Files
| File | Changes |
|------|---------|
| `server/agent/generator.py` | Streaming state machine rewrite; `image_b64` support |
| `server/agent/graph.py` | `image_b64` parameter; vision model override |
| `server/api/routes.py` | New vision endpoints; `image_b64` wired through chat |
| `server/api/schemas.py` | `image_b64` in `ChatRequest`; 4 new vision schemas |
| `server/config.py` | `VISION_MODEL`, `IMAGE_GEN_*`, `IMAGES_DIR` |
| `server/main.py` | Creates `IMAGES_DIR` on startup |
| `server/tools/voice.py` | `asyncio.get_running_loop()` fix |
| `requirements.txt` | Added `diffusers`, `transformers`, `torch`, `accelerate`, `Pillow` |
| `.env.example` | Added all vision config variables |
| `ui/app.py` | Vision chat attach, image gen panel, voice re-submission fix |

---

## 1. Bug Fixes from Layer 1

### 1a. Path Traversal Security Fix (`server/tools/document_loader.py`)

**Problem:**
The original code saved uploaded files using the raw filename provided by the user:
```python
save_path = UPLOADS_DIR / f"{doc_id}_{filename}"
```
If someone uploaded a file named `../../etc/passwd`, Python's `pathlib` would resolve this outside the uploads directory — a classic **path traversal attack**.

**Fix Applied:**
```python
safe_filename = Path(filename).name.replace("..", "").strip()
save_path = UPLOADS_DIR / f"{doc_id}_{safe_filename}"
```
`Path(filename).name` strips all directory components, leaving only the base filename.

---

### 1b. Removed Unused LangChain Dependencies (`requirements.txt`)

**Problem:**
The original `requirements.txt` included four LangChain packages that were never imported anywhere in the code. The project uses direct `httpx` calls to Ollama. These added ~500MB of unnecessary downloads.

**Removed:**
- `langchain>=0.3.0`
- `langgraph>=0.3.0`
- `langchain-community>=0.3.0`
- `langchain-ollama>=0.2.0`

---

## 2. Voice Input — Speech-to-Text

### How It Works

When the user enables voice input in the sidebar, a microphone recording widget appears (powered by Streamlit's built-in `st.audio_input()`). After recording, the audio is:
1. Captured as WAV bytes in the browser
2. Sent to the FastAPI backend via `POST /api/voice/transcribe`
3. Transcribed using **Google's free Speech Recognition API** (via the `SpeechRecognition` library)
4. The transcribed text is displayed to the user and automatically submitted as a chat message

### Technology Used

- **Library:** `SpeechRecognition>=3.10.0` (open-source, free, no payment)
- **Backend API:** Google Web Speech API (free, no API key, no registration needed)
- **Audio Format:** WAV (what Streamlit's `st.audio_input()` produces natively)

The call is made using `recognizer.recognize_google(audio_data)` — completely free, no account required.

### Why This Approach (Not Fully Offline)?

Fully offline options like `vosk` require downloading large model files (50MB–1GB). Since AURA already needs 14GB+ of Ollama models, we prioritized simplicity. The Google free API is instant and reliable. If you want fully offline STT later, swap `recognize_google` for `recognize_vosk`.

### Files Changed / Created

| File | What Changed |
|------|-------------|
| `server/tools/voice.py` | **NEW** — `transcribe_audio(audio_bytes)` function |
| `server/api/routes.py` | **NEW** endpoint: `POST /api/voice/transcribe` |
| `server/api/schemas.py` | **NEW** schema: `TranscriptionOut` |
| `ui/app.py` | Added `st.audio_input()` widget + transcription call |
| `requirements.txt` | Added `SpeechRecognition>=3.10.0` |

### API Endpoint

```
POST /api/voice/transcribe
Content-Type: multipart/form-data
Body: file=<wav audio bytes>

Response: { "text": "Hello, how are you today?" }
```

**Error responses:**
- `400` — Empty audio file received
- `422` — Audio received but speech could not be understood
- `503` — Google Speech API is unreachable (no internet)

---

## 3. Voice Output — Text-to-Speech with Sweet Girl Voice

### How It Works

AURA can read its responses aloud using a high-quality neural female voice. Two ways to trigger it:

1. **Auto-speak mode** (sidebar toggle) — Every assistant response is automatically read aloud after streaming completes
2. **Manual Listen button** — A "🔊 Listen" button appears under each assistant message in chat history

When triggered:
1. The response text is sent to `POST /api/voice/synthesize`
2. The backend calls **edge-tts** to generate MP3 audio using the AriaNeural voice
3. Audio is returned and played directly in the browser via `st.audio()`

### Technology Used

- **Library:** `edge-tts>=6.1.0` (open-source, completely free, no API key needed)
- **Service:** Microsoft Edge's neural TTS (accessed via edge-tts — no account required)
- **Output Format:** MP3 audio
- **Default Voice:** `en-US-AriaNeural` — warm, young, sweet-sounding female voice

### Why `edge-tts` for the Sweet Girl Voice?

| Option | Quality | Free | Internet | Notes |
|--------|---------|------|----------|-------|
| `edge-tts` AriaNeural | Excellent | Yes | Yes | Microsoft neural voice, very natural and sweet |
| `pyttsx3` | Poor | Yes | No | Robotic, old-school sound — not sweet at all |
| `gTTS` (Google) | Good | Yes | Yes | Acceptable but less natural than Aria |
| ElevenLabs | Excellent | No | Yes | Best quality but requires payment |

`en-US-AriaNeural` is the best freely available sweet female voice. It sounds genuinely natural and warm.

### Available Sweet Female Voices (all free via edge-tts)

| Voice Name | Description |
|-----------|-------------|
| `en-US-AriaNeural` | **Default** — young, warm, sweet |
| `en-US-JennyNeural` | friendly, clear, professional |
| `en-US-SaraNeural` | gentle, calm |
| `en-IN-NeerjaNeural` | Indian English, warm |

Change the voice anytime by editing `TTS_VOICE` in your `.env` file.

### Voice Configuration (`.env`)

```env
TTS_VOICE=en-US-AriaNeural    # The voice to use (default: Aria — sweet girl voice)
TTS_RATE=+0%                  # Speed: -50% (slow) to +100% (fast), 0% is normal
TTS_PITCH=+2Hz                # Pitch: slightly higher pitch = sweeter sound
```

### Files Changed / Created

| File | What Changed |
|------|-------------|
| `server/tools/voice.py` | **NEW** — `synthesize_speech(text, voice)` and `list_voices(language)` |
| `server/api/routes.py` | **NEW** endpoints: `POST /api/voice/synthesize`, `GET /api/voice/voices` |
| `server/api/schemas.py` | **NEW** schemas: `SynthesizeRequest`, `VoiceInfo` |
| `server/config.py` | Added `TTS_VOICE`, `TTS_RATE`, `TTS_PITCH`, `AUDIO_DIR` |
| `server/main.py` | Creates `AUDIO_DIR` on startup |
| `ui/app.py` | Auto-speak toggle, manual Listen button on every message |
| `requirements.txt` | Added `edge-tts>=6.1.0` |
| `.env.example` | Added voice config variables |

### API Endpoints

```
POST /api/voice/synthesize
Content-Type: application/json
Body: { "text": "Hello! How can I help you?", "voice": "en-US-AriaNeural" }

Response: MP3 audio bytes (Content-Type: audio/mpeg)
```

```
GET /api/voice/voices?language=en

Response:
[
  { "name": "en-US-AriaNeural", "gender": "Female", "locale": "en-US" },
  { "name": "en-US-JennyNeural", "gender": "Female", "locale": "en-US" },
  ...
]
```

---

## 4. Proper Logging System

### The Problem Before

The original codebase had only `print()` statements in a few places. When something broke:
- You couldn't tell which module failed
- No timestamps on any events
- No way to filter by severity (debug vs error)
- Could not trace the execution path through the pipeline

### What Was Added

A centralized logging system in `server/config.py`:

```python
import logging

LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()

logging.basicConfig(
    level=getattr(logging, LOG_LEVEL, logging.INFO),
    format="%(asctime)s | %(levelname)-8s | %(name)-25s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)

def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
```

Every module now does this at the top:
```python
from server.config import get_logger
logger = get_logger(__name__)
```

Sample output when running normally (INFO level):
```
2024-01-15 10:23:44 | INFO     | server.main               | AURA server ready on 0.0.0.0:8000
2024-01-15 10:23:45 | INFO     | server.api.routes         | New conversation created: id=abc123 role_id=1
2024-01-15 10:23:45 | INFO     | server.agent.graph        | Query classified as: factual
2024-01-15 10:23:46 | INFO     | server.agent.graph        | Routing: model=deepseek-r1:14b, use_search=True
2024-01-15 10:23:47 | INFO     | server.tools.web_search   | Web search: 'latest AI news 2024' (max_results=5)
2024-01-15 10:23:48 | INFO     | server.tools.web_search   | Web search returned 5 results
2024-01-15 10:23:52 | INFO     | server.agent.verifier     | Verification: 4/5 claims supported → confidence=high
2024-01-15 10:23:52 | INFO     | server.memory.manager     | Extracted 3 new facts from conversation
```

### Log Level Control

Set `LOG_LEVEL` in your `.env` file:

| Level | Use Case |
|-------|----------|
| `DEBUG` | Development — shows every HTTP call, DB query, token count, embedding size |
| `INFO` | Normal use — requests in, key decisions, results out (**recommended default**) |
| `WARNING` | Something went wrong but was handled |
| `ERROR` | A request failed |

```env
LOG_LEVEL=INFO    # normal use
LOG_LEVEL=DEBUG   # debugging a problem
```

### Logging Coverage

| Module | What It Logs |
|--------|-------------|
| `server/main.py` | Server startup, directory creation, DB init, shutdown |
| `server/api/routes.py` | Every API request, document uploads, voice requests |
| `server/agent/graph.py` | Full pipeline trace — every step of classify → route → retrieve → search → generate → verify |
| `server/agent/classifier.py` | Raw model output, final classified type |
| `server/agent/generator.py` | Model, message count, token count, Ollama connection errors |
| `server/agent/verifier.py` | Claims extracted, verification ratio, confidence level |
| `server/memory/manager.py` | Context retrieval counts, fact extraction results |
| `server/memory/conversation_store.py` | Every DB read/write for conversations and messages |
| `server/memory/semantic_memory.py` | ChromaDB collection sizes, retrieval counts |
| `server/memory/profile_builder.py` | Fact extraction, profile rebuild events |
| `server/memory/embeddings.py` | Embedding calls, vector dimensions, connection errors |
| `server/tools/document_loader.py` | File save, text extraction sizes, chunk counts |
| `server/tools/web_search.py` | Search queries, result counts, failures |
| `server/tools/voice.py` | Audio size, transcription result, TTS chunk count |
| `server/roles/manager.py` | Role seeding events |
| `server/db/database.py` | Engine creation, table initialization |

---

## 5. UI Changes (`ui/app.py`)

### Voice Input

- Sidebar toggle: **"Enable voice input"**
- When enabled, a **microphone recorder** (`st.audio_input`) appears below the chat input box
- After recording stops, audio is automatically transcribed
- Result shown: `🎤 You said: "your words here"`
- The transcribed text goes through the same pipeline as typed text

### Voice Output

- Sidebar toggle: **"Auto-speak responses"** — AURA reads every response aloud automatically
- **🔊 Listen button** under every assistant message — click to hear any response at any time
- Audio plays inline in the browser (no downloads, no extra software)

### Full Voice Workflow

```
User clicks record → speaks → stops recording
        ↓
Streamlit captures WAV audio
        ↓
POST /api/voice/transcribe → Google free STT
        ↓
Text displayed: "🎤 You said: ..."
        ↓
Text submitted to /api/chat (normal agent pipeline)
        ↓
Assistant response streams in token by token
        ↓
If auto-speak ON: POST /api/voice/synthesize → edge-tts AriaNeural
        ↓
MP3 audio plays automatically in browser
```

---

## 6. How to Run

### 1. Install dependencies
```bash
cd ai-assistant
pip install -r requirements.txt
```

### 2. Set up environment
```bash
cp .env.example .env
# Defaults work for local Ollama setup
```

### 3. Pull required Ollama models
```bash
ollama pull qwen2.5:7b
ollama pull deepseek-r1:14b
ollama pull nomic-embed-text
```

### 4. Start Ollama (in a separate terminal)
```bash
ollama serve
```

### 5. Start AURA backend
```bash
python -m server.main
# Runs at http://localhost:8000
# Full API docs at http://localhost:8000/docs
```

### 6. Start AURA frontend
```bash
streamlit run ui/app.py
# Opens at http://localhost:8501
```

---

## 7. Troubleshooting with Logs

**Voice transcription says "could not understand audio"**
```
WARNING | server.tools.voice | Speech recognition could not understand the audio
```
→ Speak clearly and loudly, reduce background noise, try again.

**TTS (voice output) fails**
```
ERROR | server.tools.voice | TTS synthesis failed: ...
```
→ Check your internet connection. edge-tts needs internet to reach Microsoft servers.

**Backend shows as offline in UI**
```
WARNING | server.api.routes | Health check failed — Ollama unreachable
```
→ Run `ollama serve` in a terminal. Ollama must be running before AURA starts.

**No response from AI / very slow**
```
ERROR | server.agent.generator | Cannot connect to Ollama at http://localhost:11434
```
→ Ollama is not running. Start it with `ollama serve`.

**Model not found**
→ Run `ollama pull <model-name>` for whichever model is missing.

**Enable maximum debug output:**
```env
LOG_LEVEL=DEBUG
```

---

## 8. Complete List of Files Changed in This Layer

### New Files
| File | Purpose |
|------|---------|
| `server/tools/voice.py` | Voice processing — STT transcription and TTS synthesis |
| `implmentation/layer2.md` | This documentation file |

### Modified Files
| File | Changes |
|------|---------|
| `requirements.txt` | Added `edge-tts`, `SpeechRecognition`; removed 4 unused LangChain packages |
| `.env.example` | Added `TTS_VOICE`, `TTS_RATE`, `TTS_PITCH`, `AUDIO_DIR`, `LOG_LEVEL` |
| `server/config.py` | Added logging setup (`get_logger` function), voice config, `AUDIO_DIR` |
| `server/main.py` | Uses logging, creates `AUDIO_DIR` on startup |
| `server/api/routes.py` | Logging on all endpoints, 3 new voice endpoints |
| `server/api/schemas.py` | 3 new voice schemas (`TranscriptionOut`, `SynthesizeRequest`, `VoiceInfo`) |
| `server/agent/graph.py` | Full structured logging of the entire agent pipeline |
| `server/agent/classifier.py` | Logging, better fallback messaging |
| `server/agent/generator.py` | Logging, specific error types for Ollama connection failures |
| `server/agent/verifier.py` | Logging of claim counts and confidence decisions |
| `server/memory/manager.py` | Logging, error handling in background task |
| `server/memory/conversation_store.py` | Logging of all DB operations |
| `server/memory/semantic_memory.py` | Logging of ChromaDB reads/writes |
| `server/memory/profile_builder.py` | Logging + error handling around LLM calls |
| `server/memory/embeddings.py` | Logging + specific error types for connection failures |
| `server/tools/document_loader.py` | Logging + path traversal security fix |
| `server/tools/web_search.py` | Logging of queries and results |
| `server/roles/manager.py` | Logging for role seeding |
| `server/db/database.py` | Logging for engine and table creation |
| `ui/app.py` | Voice input widget, auto-speak toggle, Listen button on all messages |
