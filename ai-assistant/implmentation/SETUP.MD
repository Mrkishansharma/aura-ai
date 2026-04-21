# AURA — Complete Setup Guide

Step-by-step instructions to get AURA running from scratch on Windows, macOS, or Linux.
Everything in this guide is **100% free** — no API keys, no paid services.

> 💡 **Quick-start philosophy:** For development, you only need to pull **one**
> Ollama model (`qwen2.5:7b`, 4.7 GB). It powers chat, classification,
> embeddings, verification, and fact extraction — everything. Later, in
> production, you can override individual models per feature for better
> quality (see section 4 & 7). This keeps the initial setup simple and the
> disk footprint small.

---

## Table of Contents

1. [System Requirements](#1-system-requirements)
2. [Install Prerequisites](#2-install-prerequisites)
3. [Install Ollama](#3-install-ollama)
4. [Pull Required AI Models](#4-pull-required-ai-models)
5. [Clone / Set Up the Project](#5-clone--set-up-the-project)
6. [Install Python Dependencies](#6-install-python-dependencies)
7. [Configure Environment (.env)](#7-configure-environment-env)
8. [First Run — Start the Backend](#8-first-run--start-the-backend)
9. [First Run — Start the Frontend](#9-first-run--start-the-frontend)
10. [Verify Everything Works](#10-verify-everything-works)
11. [First-Time Feature Setup](#11-first-time-feature-setup)
12. [Daily Usage — Start & Stop](#12-daily-usage--start--stop)
13. [Troubleshooting](#13-troubleshooting)

---

## 1. System Requirements

### Minimum Hardware
| Component | Minimum | Recommended |
|-----------|---------|-------------|
| **RAM** | 16 GB | 32 GB |
| **Disk** | 30 GB free | 50 GB free |
| **CPU** | 4-core modern CPU | 8-core with AVX2 |
| **GPU** | Not required (CPU works) | 8+ GB VRAM (NVIDIA) for fast image generation |

### Disk space breakdown

**Development setup (single model — RECOMMENDED to start):**
- `qwen2.5:7b` → 4.7 GB (powers chat, classification, embeddings, facts — everything)
- Python packages: ~5 GB (without torch/diffusers: ~500 MB)
- Data folder (grows with usage): ~1 GB
- **Total: ~10 GB**

**Production / full-feature setup (optional upgrades):**
- `deepseek-r1:14b` → 9 GB (better reasoning with chain-of-thought)
- `nomic-embed-text` → 274 MB (better embeddings)
- `llava:7b` → 4.7 GB (required for image understanding)
- Stable Diffusion model (first-run auto-download): ~4 GB (image generation)
- **Total with everything: ~30 GB**

### OS Support
- Windows 10 / 11 (tested)
- macOS 12+ (Apple Silicon works great with Ollama)
- Linux (Ubuntu 22.04+, Debian, Fedora)

---

## 2. Install Prerequisites

### 2a. Install Python 3.11 or later

**Windows:**
1. Download from https://www.python.org/downloads/
2. Run the installer
3. ✅ **Check "Add Python to PATH"** during install
4. Verify in a new terminal:
   ```bash
   python --version
   ```
   Should print `Python 3.11.x` or higher.

**macOS:**
```bash
brew install python@3.11
```

**Linux (Ubuntu/Debian):**
```bash
sudo apt update
sudo apt install python3.11 python3.11-venv python3-pip
```

### 2b. Install Git (optional — if cloning the repo)

**Windows:** Download from https://git-scm.com/downloads
**macOS:** `brew install git`
**Linux:** `sudo apt install git`

### 2c. (Optional) Install NVIDIA CUDA Toolkit (for fast image generation)

If you have an NVIDIA GPU and want fast image generation (10–30 seconds per image instead of 5–15 minutes):

1. Check your GPU driver supports CUDA 11.8+:
   ```bash
   nvidia-smi
   ```
2. Install CUDA Toolkit from: https://developer.nvidia.com/cuda-downloads
3. **You don't need this** — CPU generation works, just slower.

---

## 3. Install Ollama

Ollama runs the local LLMs that power AURA.

### Windows
1. Download the installer from https://ollama.com/download/windows
2. Run `OllamaSetup.exe`
3. Ollama auto-starts in the background after install

### macOS
```bash
brew install ollama
# or download from https://ollama.com/download/mac
```

### Linux
```bash
curl -fsSL https://ollama.com/install.sh | sh
```

### Verify Ollama is running
Open a new terminal and run:
```bash
ollama --version
```

Then check the server is responding:
```bash
curl http://localhost:11434
```

You should see: `Ollama is running`.

If not, start it manually:
```bash
ollama serve
```

Keep this terminal open (or install Ollama as a service).

---

## 4. Pull Required AI Model

### Development setup — only one model needed ✅

```bash
ollama pull qwen2.5:7b
```

That's it! This single 4.7 GB model powers:
- ✅ Chat responses
- ✅ Query classification
- ✅ Reasoning (streams directly — no `<think>` tags)
- ✅ Text embeddings (for semantic memory & document RAG)
- ✅ Verification & fact extraction
- ✅ User profile building

Verify it's installed:
```bash
ollama list
```
You should see `qwen2.5:7b` in the list.

### (Optional) Production upgrades

When you want better quality in specific areas, pull these additional models later:

```bash
# Better reasoning (chain-of-thought <think> blocks on factual/complex queries)
ollama pull deepseek-r1:14b

# Better embeddings (dedicated model, smaller vectors)
ollama pull nomic-embed-text

# Required for image understanding (qwen2.5 can't see images)
ollama pull llava:7b
```

Then in `.env`, uncomment the specific override(s) you want:
```env
REASONING_MODEL=deepseek-r1:14b
EMBED_MODEL=nomic-embed-text
VISION_MODEL=llava:7b
```

Everything else still falls back to `DEFAULT_MODEL=qwen2.5:7b`.

> ⚠️ **If you change `EMBED_MODEL` after storing facts or documents, you MUST clear ChromaDB** (delete the `data/chroma/` folder) — different embedding models produce different-sized vectors, which can't be mixed in one collection.

---

## 5. Clone / Set Up the Project

If you already have the project folder, skip to step 6.

```bash
# Option A: If using git
git clone <repo-url> ai-assistant
cd ai-assistant

# Option B: If you have the folder already
cd path/to/ai-assistant
```

Verify the folder structure:
```
ai-assistant/
├── server/
├── ui/
├── requirements.txt
├── .env.example
└── implmentation/
    └── SETUP.MD     ← you are reading this
```

---

## 6. Install Python Dependencies

### 6a. Create a virtual environment (highly recommended)

**Windows (PowerShell):**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

**Windows (cmd):**
```cmd
python -m venv .venv
.venv\Scripts\activate.bat
```

**macOS / Linux:**
```bash
python3.11 -m venv .venv
source .venv/bin/activate
```

Your terminal prompt should now show `(.venv)` at the start.

### 6b. Upgrade pip

```bash
python -m pip install --upgrade pip
```

### 6c. Install all dependencies

```bash
pip install -r requirements.txt
```

This installs:
- `fastapi`, `uvicorn` — backend framework
- `streamlit` — frontend UI
- `sqlmodel`, `chromadb` — databases
- `ollama`, `httpx` — LLM client
- `duckduckgo-search` — web search
- `pymupdf`, `python-docx` — document processing
- `edge-tts`, `SpeechRecognition` — voice features
- `diffusers`, `transformers`, `torch`, `accelerate`, `Pillow` — image generation

> ⚠️ **PyTorch is large (~2 GB).** The install may take 5–10 minutes. Be patient.

### 6d. Verify the installation

```bash
python -c "import fastapi, streamlit, ollama, chromadb, edge_tts, diffusers; print('All dependencies OK')"
```

You should see: `All dependencies OK`

---

## 7. Configure Environment (.env)

### 7a. Copy the example config

**Windows:**
```cmd
copy .env.example .env
```

**macOS / Linux:**
```bash
cp .env.example .env
```

### 7b. Default config — single-model setup

The default `.env` already uses `DEFAULT_MODEL=qwen2.5:7b` for everything.
**You don't need to change anything** to get started.

```env
# Single model for development
DEFAULT_MODEL=qwen2.5:7b

# All per-feature overrides are commented out → they fall back to DEFAULT_MODEL
# REASONING_MODEL=deepseek-r1:14b
# CHAT_MODEL=qwen2.5:7b
# EMBED_MODEL=nomic-embed-text
# VISION_MODEL=llava:7b
```

### 7c. Common customizations

**Change the voice:**
```env
TTS_VOICE=en-US-JennyNeural
# Other options: en-US-AriaNeural, en-US-SaraNeural, en-IN-NeerjaNeural
```

**Enable vision** (requires pulling llava first — see step 4):
```env
VISION_MODEL=llava:7b
```

**Upgrade to chain-of-thought reasoning** (requires pulling deepseek-r1 first):
```env
REASONING_MODEL=deepseek-r1:14b
```

**Disable features you don't need:**
```env
ACCURACY_MODE=false          # skip claim verification (faster)
WEB_SEARCH_ENABLED=false     # skip DuckDuckGo search
```

**For debugging issues:**
```env
LOG_LEVEL=DEBUG
```

---

## 8. First Run — Start the Backend

### 8a. Make sure Ollama is running

In a terminal, verify:
```bash
curl http://localhost:11434
```
Should return `Ollama is running`.

If not, open a **separate terminal** and start it:
```bash
ollama serve
```
Leave this terminal open.

### 8b. Start the AURA backend

In your project folder (with `.venv` activated):

**Windows / macOS / Linux:**
```bash
python -m server.main
```

You should see output like:
```
2026-04-18 10:15:22 | INFO     | server.main              | Starting AURA server...
2026-04-18 10:15:22 | INFO     | server.db.database       | Database tables verified/created
2026-04-18 10:15:22 | INFO     | server.roles.manager     | Seeded 8 default roles
2026-04-18 10:15:22 | INFO     | server.main              | AURA server ready on 0.0.0.0:8000
INFO:     Uvicorn running on http://0.0.0.0:8000
```

**Leave this terminal open.** The backend is now running.

### 8c. Test the backend

Open http://localhost:8000/docs in your browser. You should see the interactive FastAPI docs with every endpoint listed.

Try the `/api/health` endpoint — it should return:
```json
{
  "status": "ok",
  "ollama_reachable": true,
  "models_available": ["qwen2.5:7b", "deepseek-r1:14b", "nomic-embed-text", "llava:7b"]
}
```

---

## 9. First Run — Start the Frontend

Open a **new terminal** (keep the backend running in the first one).

Navigate to the project folder and activate the virtual environment again:

**Windows (PowerShell):**
```powershell
cd path\to\ai-assistant
.\.venv\Scripts\Activate.ps1
```

**macOS / Linux:**
```bash
cd path/to/ai-assistant
source .venv/bin/activate
```

Start the Streamlit UI:
```bash
streamlit run ui/app.py
```

A browser window should auto-open at http://localhost:8501.

If not, manually open: http://localhost:8501

### You should see
- Sidebar on the left with "AURA" title
- Green "Backend: Online" status
- Role selector, voice toggles, conversations list
- Main area with "Generate Image" panel and a chat input box at the bottom

---

## 10. Verify Everything Works

Test each feature in order:

### 10a. Text chat
- Type "Hello! What can you do?" in the chat input box
- Press Enter
- Watch the response stream in real-time
- ✅ If you see a response → text chat works

### 10b. Voice output (TTS)
- After an assistant response appears, click **🔊 Listen**
- You should hear a sweet female voice reading the response
- ✅ If audio plays → TTS works

### 10c. Voice input (STT)
- Toggle **"Enable voice input"** in the sidebar
- A microphone widget appears below the chat
- Click record, say "What is the weather today?", stop recording
- Wait a moment — you should see `🎤 Heard: "what is the weather today"`
- The transcribed text becomes your chat input automatically
- ✅ If transcription appears → STT works

### 10d. Document upload (RAG)
- In the sidebar, upload a PDF/DOCX/TXT file
- Wait for "Ingested: filename (N chunks)"
- Ask a question about the document in the chat
- ✅ If the answer references your document → RAG works

### 10e. Web search
- Ask a factual question like "What happened in the tech world this week?"
- Watch the status messages: "Searching: 'latest tech news'..."
- The response should cite sources (expandable)
- ✅ If sources appear → web search works

### 10f. Image understanding (vision) — requires llava model

> ⚠️ **Skip this test if you only pulled qwen2.5:7b.** Text-only models cannot see images.
> To enable vision: `ollama pull llava:7b` + set `VISION_MODEL=llava:7b` in `.env` + restart backend.

- Open the **"📎 Attach image to next message"** expander
- Upload a JPEG or PNG image
- Type a question like "What's in this image?"
- Send
- ✅ If AURA describes the image → vision works

### 10g. Image generation — separate from Ollama (optional)

> Note: Image generation uses Stable Diffusion locally via `diffusers` (not Ollama).
> It works independently of which Ollama model you're using.
> Skip this if you don't need image generation or you're on a low-spec machine.

- Open the **"🎨 Generate Image"** expander at the top of the chat area
- Enter a prompt like "a peaceful mountain lake at sunset, photorealistic"
- Click **🎨 Generate**
- **First run:** wait for model download (~4 GB from HuggingFace) — can take 5–10 minutes
- **Subsequent runs on CPU:** ~5–15 minutes per image
- **Subsequent runs on GPU:** ~10–30 seconds per image
- ✅ If an image appears → image generation works

---

## 11. First-Time Feature Setup

### 11a. Image generation — first-run download

The very first time you click "Generate", these things happen:
1. `diffusers` library downloads the Stable Diffusion model (~4 GB) from https://huggingface.co
2. Cache location: `~/.cache/huggingface/` (Windows: `C:\Users\<you>\.cache\huggingface\`)
3. Pipeline is loaded into memory — this takes 30–60 seconds
4. Inference begins

**Tips:**
- Don't close the backend terminal during download
- You'll see the progress in the backend logs
- After the first successful generation, subsequent generations are fast (the pipeline stays in memory)

### 11b. GPU detection (optional)

If you have an NVIDIA GPU, verify CUDA is being used by watching the backend logs when you generate an image:
```
INFO | server.tools.image_gen | Initializing Stable Diffusion pipeline: device=cuda, dtype=torch.float16
```

If you see `device=cpu`, torch couldn't find your GPU. Install the CUDA build of PyTorch:
```bash
pip uninstall torch
pip install torch --index-url https://download.pytorch.org/whl/cu118
```

### 11c. User profile building

AURA learns about you as you chat. After 3–5 messages, try clicking:
- Sidebar → **"🧬 What AURA knows about you"** expander → **Rebuild profile**

You should see a generated summary of who you are based on what you've shared.

---

## 12. Daily Usage — Start & Stop

### To start AURA every day

You need **3 terminals running** (unless Ollama runs as a service):

**Terminal 1 — Ollama** (skip if you installed it as a service)
```bash
ollama serve
```

**Terminal 2 — AURA Backend**
```bash
cd path/to/ai-assistant
# Activate venv
source .venv/bin/activate          # macOS/Linux
.\.venv\Scripts\Activate.ps1       # Windows PowerShell
# Start backend
python -m server.main
```

**Terminal 3 — AURA Frontend**
```bash
cd path/to/ai-assistant
# Activate venv
source .venv/bin/activate          # macOS/Linux
.\.venv\Scripts\Activate.ps1       # Windows PowerShell
# Start frontend
streamlit run ui/app.py
```

Open http://localhost:8501 in your browser.

### To stop AURA
- Press `Ctrl+C` in both terminals (backend and frontend)
- Ollama keeps running in the background (it's fine to leave it)

### One-command startup (optional)

Create a batch/shell script for convenience:

**Windows — `start_aura.bat`:**
```batch
@echo off
start cmd /k "cd /d %~dp0 && .venv\Scripts\activate.bat && python -m server.main"
timeout /t 5
start cmd /k "cd /d %~dp0 && .venv\Scripts\activate.bat && streamlit run ui/app.py"
```

**macOS / Linux — `start_aura.sh`:**
```bash
#!/bin/bash
cd "$(dirname "$0")"
source .venv/bin/activate
python -m server.main &
sleep 3
streamlit run ui/app.py
```
Make executable: `chmod +x start_aura.sh`

---

## 13. Troubleshooting

### "Backend offline" in the UI
- The FastAPI server isn't running
- Check Terminal 2 — if it crashed, restart with `python -m server.main`
- Check Ollama is running: `curl http://localhost:11434`

### "ModuleNotFoundError: No module named 'fastapi'"
- Virtual environment isn't activated
- Run `source .venv/bin/activate` (Unix) or `.\.venv\Scripts\Activate.ps1` (Windows)

### "Cannot reach Ollama at http://localhost:11434"
- Ollama isn't running
- Start it: `ollama serve` in a separate terminal
- On Windows, check Ollama is running in the system tray

### "Model 'deepseek-r1:14b' not found"
- You haven't pulled the model yet
- Run: `ollama pull deepseek-r1:14b`
- Or change `REASONING_MODEL` in `.env` to a model you have

### Voice transcription returns "Could not understand audio"
- Speak more clearly, closer to the microphone
- Reduce background noise
- The Google free API sometimes fails on very short audio (< 1 second)

### Voice synthesis (TTS) fails
- edge-tts requires internet connection
- Check your network
- Try a different voice: change `TTS_VOICE` in `.env`

### Image generation fails with "ImportError"
- Missing PyTorch or diffusers
- Reinstall: `pip install diffusers transformers torch accelerate Pillow`

### Image generation is very slow (5+ minutes per image)
- You're using CPU mode
- This is normal on CPU
- For speed: install CUDA-enabled PyTorch (see step 11b)
- Or reduce quality: set `IMAGE_GEN_STEPS=10` and `IMAGE_GEN_WIDTH=384` in `.env`

### "GPU out of memory" during image generation
- Reduce image size in `.env`:
  ```env
  IMAGE_GEN_WIDTH=384
  IMAGE_GEN_HEIGHT=384
  IMAGE_GEN_STEPS=15
  ```
- Close other GPU-using apps (Chrome with many tabs, games)

### Streamlit shows old UI after code changes
- Press `R` in the browser to reload
- Or restart Streamlit (Ctrl+C then `streamlit run ui/app.py`)

### Port already in use errors
- **Port 8000 in use:** another app is using the FastAPI port
  - Change `SERVER_PORT=8001` in `.env` (also update `API = "http://localhost:8001/api"` in `ui/app.py`)
- **Port 8501 in use:** another Streamlit instance is running
  - Run on a different port: `streamlit run ui/app.py --server.port 8502`

### Enable detailed logs for debugging

In `.env`:
```env
LOG_LEVEL=DEBUG
```

Restart the backend. You'll see every operation logged:
```
2026-04-18 10:23:45 | DEBUG | server.agent.graph | Context: 3 memories, 0 doc_chunks, 12 history msgs
2026-04-18 10:23:45 | DEBUG | server.memory.embeddings | Embedding text (42 chars) with model=nomic-embed-text
2026-04-18 10:23:46 | DEBUG | server.agent.generator | Streaming: model=qwen2.5:7b, vision=False
```

This tells you exactly where any failure happens.

---

## Quick Reference Card

| Action | Command |
|--------|---------|
| Start Ollama | `ollama serve` |
| Start backend | `python -m server.main` |
| Start frontend | `streamlit run ui/app.py` |
| List Ollama models | `ollama list` |
| Pull a model | `ollama pull <model>` |
| Test backend health | `curl http://localhost:8000/api/health` |
| View API docs | Open http://localhost:8000/docs |
| Use the UI | Open http://localhost:8501 |
| Change settings | Edit `.env` → restart backend |
| Enable debug logs | Set `LOG_LEVEL=DEBUG` in `.env` |

---

## What's Next?

Once everything works, explore the features:
- Read [layer2.md](layer2.md) — detailed explanation of voice and vision features
- Read [flow-diagrams.md](flow-diagrams.md) — visual flow diagrams of every system
- Try different roles (sidebar dropdown) — each has a unique personality
- Upload a book or document and ask questions about it
- Attach an image and have a vision conversation

**Everything runs locally. No data leaves your machine (except DuckDuckGo searches, Google STT, and Edge TTS — all free and anonymous).**
