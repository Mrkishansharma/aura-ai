# AURA — Layer 1 Implementation Guide
## What We Built, How It Works, How to Run It, What's Next

---

## PART 1 — What We Implemented and Why

### Overview

We built the complete backend + frontend MVP of AURA — a locally running AI assistant. The entire system runs on your machine with no cloud dependency. Here is what was implemented and the technical reasoning behind every decision.

---

### 1.1 Configuration Layer (`server/config.py`, `.env.example`)

**What it does:**
A centralized configuration file that reads all settings from environment variables (`.env` file). Every hardcoded value that might change — model names, ports, file paths, feature flags — lives here.

**Why this approach:**
In software engineering, you never hardcode configuration directly into business logic. If you write `model = "qwen2.5:7b"` inside your chat function, and you later want to change the model, you have to hunt through code. Instead, we put everything in one place:

```python
REASONING_MODEL = os.getenv("REASONING_MODEL", "deepseek-r1:14b")
```

This means:
- If `.env` has `REASONING_MODEL=llama3.2`, that value is used
- If `.env` doesn't have it, it falls back to `"deepseek-r1:14b"` (the default)
- You can change behavior by editing ONE file, not hunting through code

**Key settings explained:**

| Setting | Value | Why |
|---|---|---|
| `REASONING_MODEL` | `deepseek-r1:14b` | Best open-source reasoning model at this size. Has built-in chain-of-thought (`<think>` tags) |
| `CHAT_MODEL` | `qwen2.5:7b` | Faster, lighter model for simple conversations |
| `EMBED_MODEL` | `nomic-embed-text` | Converts text to vectors. Tiny (270MB), runs on CPU |
| `ACCURACY_MODE` | `true` | Enables the self-verification pipeline |
| `WEB_SEARCH_ENABLED` | `true` | Allows DuckDuckGo search for factual grounding |
| `MEMORY_TOP_K` | `5` | How many past memories to retrieve per query |

---

### 1.2 Database Layer (`server/db/`)

**Technology: SQLite via SQLModel (Python ORM)**

SQLite is a file-based SQL database. The entire database is a single file: `data/aura.db`. No separate database server is needed — Python reads and writes it directly like a file.

**Why SQLite instead of PostgreSQL or MySQL:**
- This is a single-user local app — no need for a server database
- Zero setup: it works on any machine without installing anything
- Portable: `data/aura.db` can be copied, backed up, or deleted trivially
- SQLModel (which wraps SQLAlchemy) gives us type-safe Python classes

**Why SQLModel instead of raw SQL:**
```python
# Without ORM — error-prone, verbose
cursor.execute("INSERT INTO messages VALUES (?, ?, ?, ?)", (id, convo_id, role, content))

# With SQLModel — clean, type-checked, readable
session.add(Message(id=id, conversation_id=convo_id, role=role, content=content))
```

**Tables we created:**

| Table | Purpose |
|---|---|
| `conversation` | One row per chat session. Has an ID, title, which role is active, timestamps |
| `message` | Every single message (user + assistant). Stores the text, which model was used, confidence level, sources found, chain-of-thought reasoning |
| `role` | Pre-built and custom personas. Stores the system prompt text for each persona |
| `userprofile` | A text summary of what AURA has learned about the user over time |
| `setting` | Key-value store for app settings |

**`database.py` explained:**
```python
engine = create_engine(f"sqlite:///{DB_PATH}")

def init_db():
    SQLModel.metadata.create_all(engine)  # Creates tables if they don't exist
```
`init_db()` is called at server startup. It's idempotent — calling it multiple times is safe. If tables already exist, it does nothing.

---

### 1.3 Memory System (`server/memory/`)

This is one of the most important parts. It's what makes AURA feel like it "knows" you rather than being a stateless chatbot.

#### Four-layer memory architecture:

**Layer 1 — Short-term (Python RAM)**
The current conversation messages are held in Python list during the active chat session. This is the "working memory" — what the model can see right now.

**Layer 2 — Conversation Archive (SQLite)**
`conversation_store.py` saves every message to SQLite. This is permanent storage. You can close AURA, reopen it, and see your full history.

**Layer 3 — Semantic Memory (ChromaDB)**
`semantic_memory.py` stores important facts as **vector embeddings** in ChromaDB.

*What is a vector embedding?*
When you say "I'm a software developer", that text gets converted to a list of ~768 numbers like `[0.023, -0.041, 0.087, ...]`. This is called an embedding. The key property: **semantically similar sentences produce similar vectors**. So "I work as a programmer" and "I'm a software developer" will produce vectors that are very close to each other mathematically.

ChromaDB stores these vectors. When a new query comes in, it embeds the query and finds the stored vectors that are closest to it. This is how AURA "remembers" relevant things about you even when you don't explicitly mention them.

```
User says: "I'm nervous about my presentation"
→ AURA embeds this query
→ Searches ChromaDB for nearest stored facts
→ Finds: "User has public speaking anxiety" (stored from 2 weeks ago)
→ Injects this into the prompt → personalized response
```

**Layer 4 — User Profile (SQLite)**
`profile_builder.py` periodically collects all stored facts and asks the AI to summarize them into a paragraph. This summary is loaded into every prompt, giving the model a structured overview of who you are without needing to search through hundreds of individual memories.

#### `embeddings.py` — How vectors are created locally

```python
async def embed(text: str) -> list[float]:
    async with httpx.AsyncClient(timeout=60.0) as client:
        response = await client.post(
            f"{OLLAMA_BASE_URL}/api/embeddings",
            json={"model": "nomic-embed-text", "prompt": text},
        )
        return response.json()["embedding"]
```

We call the local Ollama embedding endpoint. `nomic-embed-text` is a 270MB model that converts any text into a 768-dimensional vector. It runs on CPU so it doesn't compete with the main model for GPU memory.

#### `manager.py` — The orchestrator

```python
async def get_context_for_query(conversation_id, query):
    history = get_recent_messages(conversation_id)       # from SQLite
    memories = await retrieve_relevant(query)             # from ChromaDB
    doc_chunks = await retrieve_from_documents(query)     # from ChromaDB (uploaded docs)
    profile = get_user_profile()                          # from SQLite
    return { "history", "memories", "doc_chunks", "profile" }
```

Before every response, the agent calls this function to gather all relevant context.

---

### 1.4 Roles System (`server/roles/`)

**What a role is technically:**
A role is just a system prompt — a block of text sent to the AI before the conversation begins, telling it how to behave. We store these in the `role` table in SQLite.

**`defaults.py`:** Contains 8 pre-written role templates:
- Personal Assistant (default)
- Best Friend — casual, honest, uses humor
- Life Mentor — Socratic questioning, structured thinking
- Motivational Coach — high-energy, action-oriented
- Strict Critic — finds flaws and weaknesses in your thinking
- Domain Expert — broad knowledge, cites reasoning, adds disclaimers
- Therapist — empathetic, non-judgmental, reflective listening
- Debate Partner — takes opposite position to sharpen your thinking

**How the role gets injected into the prompt (from `prompts.py`):**
```python
def build_system_prompt(role_prompt: str, user_profile: str) -> str:
    parts = []
    parts.append(role_prompt)           # e.g., "You are the user's best friend..."
    parts.append(ACCURACY_RULES)        # anti-hallucination rules always included
    if user_profile:
        parts.append(f"WHAT YOU KNOW ABOUT THIS USER:\n{user_profile}")
    return "\n\n".join(parts)
```

The role persona + accuracy rules + user profile are combined into one system prompt. No matter what role is active, the accuracy rules are always included — so even the "Best Friend" role won't make up fake facts.

---

### 1.5 Tools (`server/tools/`)

#### Web Search (`web_search.py`)

```python
from duckduckgo_search import DDGS

def search_web(query: str) -> list[dict]:
    results = DDGS().text(query, max_results=5)
    return list(results)
```

We use the `duckduckgo-search` Python library. It scrapes DuckDuckGo results and returns them as a list of dicts with `title`, `body`, and `href`. No API key needed. This is the ONLY thing in the entire system that touches the internet.

**Why DuckDuckGo specifically:**
- No API key requirement (unlike Google Search API)
- Privacy-respecting — DDG doesn't track users
- Free and reliable

#### RAG Tool (`rag.py`)

A thin wrapper around the semantic memory retrieval functions. Retrieves both personal memories and document chunks relevant to the current query.

#### Document Loader (`document_loader.py`)

When a user uploads a PDF or DOCX file, this is what processes it:

1. **Save** the file to `data/uploads/`
2. **Extract text** — PyMuPDF for PDFs, python-docx for DOCX files
3. **Chunk** — split into 512-character pieces with 64-character overlap

*Why overlapping chunks?*
If you split text exactly at 512 characters, important information might get cut in half. Overlap ensures context from the end of one chunk appears at the start of the next.

4. **Embed** each chunk via `nomic-embed-text`
5. **Store** in ChromaDB with metadata (filename, chunk index)

After this, when the user asks a question, the agent can search their uploaded documents for relevant passages.

---

### 1.6 Agent Core (`server/agent/`)

The agent is the brain. It orchestrates all other components.

#### `classifier.py` — What kind of question is this? (Intent Identification Layer)

Before doing anything else, we classify the query:

```python
prompt = f'Classify this message: "{message}"'
# Returns: simple_chat | factual | reasoning | personal | creative
```

**Why classify?**
Different query types need different handling:
- `simple_chat` ("hey, how are you") → use the small fast model, no search, no verification
- `factual` ("when was the Eiffel Tower built") → use reasoning model + web search + verification
- `reasoning` ("should I take this job offer") → use reasoning model with chain-of-thought
- `personal` ("I'm feeling sad") → heavy memory retrieval, use the role persona
- `creative` ("write me a poem") → no verification (creative has no "right" answer)

#### `router.py` — Which model and pipeline to use?

Based on classification, returns a config dict:

```python
if query_type == "factual":
    return {
        "model": REASONING_MODEL,      # deepseek-r1:14b
        "use_search": True,             # run DuckDuckGo
        "use_rag": True,                # search ChromaDB
        "use_verification": True,       # check claims after generation
        "use_memory": True,
    }
```

#### `generator.py` — Talking to Ollama

This sends the assembled prompt to Ollama and streams tokens back:

```python
async with client.stream("POST", f"{OLLAMA_BASE_URL}/api/chat", json={
    "model": model,
    "messages": [system_prompt] + context_messages + history + [user_message],
    "stream": True,
}) as resp:
    async for line in resp.aiter_lines():
        chunk = json.loads(line)
        token = chunk["message"]["content"]
        yield {"type": "token", "content": token}
```

**Streaming explained:**
Instead of waiting 30 seconds for the full response, we get one word at a time, immediately display it to the user (like watching someone type), and feel much more responsive.

**DeepSeek-R1 thinking parsing:**
DeepSeek-R1 wraps its reasoning in `<think>...</think>` tags before giving the final answer:
```
<think>
The user is asking about X. Let me think through this...
Factor 1: ...
Factor 2: ...
Therefore...
</think>

Based on my analysis, the answer is...
```

We parse this, stream the thinking separately (shown in a collapsible "Reasoning" expander in the UI), and only the final answer is the main response.

#### `verifier.py` — Is this actually true?

After the model generates a response, we:

1. **Extract claims** — ask the model to list all factual statements in its response
2. **Check each claim** against the web search results using keyword overlap heuristic
3. **Score confidence:**
   - ≥90% claims supported → HIGH
   - 60-89% → MEDIUM
   - 30-59% → LOW
   - <30% → UNCERTAIN

**Why a heuristic instead of semantic similarity for verification?**
For claim checking, exact keyword matching against source texts is actually more reliable for factual verification than semantic similarity. "1887" either appears in the source or it doesn't.

#### `graph.py` — The master pipeline

This is the main agent function. It orchestrates everything in sequence:

```
1. Save user message to SQLite
2. Classify the query type
3. Route to get model + pipeline config
4. Retrieve context (memories, profile, history)
5. Web search (if factual query)
6. Load the active role's system prompt
7. Generate response (streaming tokens to client)
8. Verify response (if accuracy mode + factual query)
9. Save assistant response to SQLite (with confidence score)
10. Background: extract facts from conversation, update user profile
11. Send final "done" event with confidence, sources, model used
```

---

### 1.7 API Layer (`server/api/`)

**Technology: FastAPI**

FastAPI is a modern Python web framework. We chose it because:
- It's async — handles streaming and concurrent requests without blocking
- Pydantic validation — request/response data is type-checked automatically
- Auto-docs — `localhost:8000/docs` shows a full interactive API explorer

#### Streaming via NDJSON

For the chat endpoint, instead of returning a single JSON response after everything is done, we return a stream of newline-delimited JSON objects:

```
{"type": "conversation_id", "content": "abc-123"}
{"type": "status", "content": "Classifying query..."}
{"type": "status", "content": "Searching the web..."}
{"type": "token", "content": "The "}
{"type": "token", "content": "Eiffel "}
{"type": "token", "content": "Tower "}
...
{"type": "done", "content": "...", "confidence": "high", "sources": [...]}
```

The client reads these line by line and updates the UI in real-time.

#### `schemas.py` — Data contracts

Every API endpoint has a defined input/output shape using Pydantic models:

```python
class ChatRequest(BaseModel):
    message: str
    conversation_id: Optional[str] = None
    role_id: Optional[int] = None
```

This prevents bad data from reaching business logic and auto-generates documentation.

---

### 1.8 FastAPI Entry Point (`server/main.py`)

```python
@asynccontextmanager
async def lifespan(app):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    init_db()           # Create SQLite tables
    seed_default_roles() # Insert default roles if not present
    yield               # App runs here
    # Cleanup on shutdown

app.add_middleware(CORSMiddleware,
    allow_origins=["http://localhost:8501"],  # Only allow Streamlit to call us
)
```

**CORS (Cross-Origin Resource Sharing):**
Browsers block JavaScript from calling APIs on different domains/ports by default for security. We explicitly allow `localhost:8501` (Streamlit) to call `localhost:8000` (FastAPI). Any other origin is rejected.

---

### 1.9 Streamlit UI (`ui/app.py`)

**Technology: Streamlit**

Streamlit turns Python scripts into web apps. A few hundred lines of Python creates a full chat interface — no HTML, no JavaScript, no CSS required.

**How streaming is handled in the UI:**

```python
with requests.post(f"{API}/chat", json={...}, stream=True) as resp:
    for raw_line in resp.iter_lines():
        event = json.loads(raw_line)
        if event["type"] == "token":
            full_response += event["content"]
            response_placeholder.markdown(full_response + "▌")  # Cursor effect
```

The `▌` character at the end gives a typing cursor effect while streaming.

**Session state:**
Streamlit reruns the entire script on every interaction. To preserve data between reruns (like the current conversation ID or messages), we use `st.session_state` — a dictionary that persists across reruns.

---

## PART 2 — File and Folder Structure

```
ai-assistant/
│
├── .env.example              Configuration template
├── .gitignore                Prevents committing sensitive files and data
├── requirements.txt          All Python library dependencies with versions
├── Dockerfile                How to build the server as a Docker container
├── docker-compose.yml        Defines and starts all services together
├── setup.sh                  First-time setup script (models, env, dirs)
├── product.md                Full product and architecture documentation
│
├── server/                   ← All backend Python code
│   ├── __init__.py           Makes server/ a Python package
│   ├── main.py               FastAPI application entry point and startup
│   ├── config.py             All configuration from environment variables
│   │
│   ├── db/                   ← Database layer
│   │   ├── __init__.py
│   │   ├── models.py         SQLModel table definitions (Conversation, Message, Role, etc.)
│   │   └── database.py       SQLite engine creation and init_db() function
│   │
│   ├── memory/               ← Everything about remembering the user
│   │   ├── __init__.py
│   │   ├── embeddings.py     Calls Ollama nomic-embed-text to create vectors
│   │   ├── semantic_memory.py ChromaDB: store and retrieve vector memories
│   │   ├── conversation_store.py SQLite CRUD for conversations and messages
│   │   ├── profile_builder.py Extracts facts from conversations, builds user profile
│   │   └── manager.py        Orchestrates all memory operations for the agent
│   │
│   ├── roles/                ← Persona / character system
│   │   ├── __init__.py
│   │   ├── defaults.py       8 pre-written role system prompts
│   │   └── manager.py        CRUD operations for roles in SQLite
│   │
│   ├── tools/                ← External capabilities the agent can use
│   │   ├── __init__.py
│   │   ├── web_search.py     DuckDuckGo search — returns result list
│   │   ├── rag.py            RAG: retrieve relevant memories + document chunks
│   │   └── document_loader.py Parse PDF/DOCX/TXT → chunk → embed → store
│   │
│   ├── agent/                ← The AI reasoning pipeline
│   │   ├── __init__.py
│   │   ├── prompts.py        All prompt templates (anti-hallucination rules, classifiers)
│   │   ├── classifier.py     Ask model to classify query type
│   │   ├── router.py         Pick model + pipeline config based on query type
│   │   ├── generator.py      Build prompt + stream tokens from Ollama
│   │   ├── verifier.py       Extract claims + check against sources + score confidence
│   │   └── graph.py          Master pipeline: orchestrates all agent steps
│   │
│   └── api/                  ← HTTP interface
│       ├── __init__.py
│       ├── schemas.py        Pydantic models for request/response validation
│       └── routes.py         14 REST endpoints (chat, conversations, roles, etc.)
│
├── ui/
│   └── app.py                Streamlit chat interface (connects to localhost:8000)
│
├── data/                     ← All runtime data (gitignored, never committed)
│   ├── aura.db               SQLite database file
│   ├── chroma/               ChromaDB vector storage (directory)
│   └── uploads/              User-uploaded documents
│
├── tests/                    ← Test files (to be written)
│   └── __init__.py
│
└── implmentation/            ← This documentation folder
    └── layer1.md             This file
```

---

## PART 3 — How to Run: Step by Step

### Prerequisites — What You Need Installed

**1. Python 3.11 or newer**

Why 3.11+: Several libraries we use (SQLModel, LangGraph, modern FastAPI) require Python 3.10+ features like `X | Y` union type syntax. Python 3.11 also has significantly better performance than 3.10.

Check your version:
```bash
python --version
# Should show Python 3.11.x or 3.12.x
```

Download from: https://python.org/downloads

**2. Git** (to clone or manage the project)
```bash
git --version
```

**3. Ollama** — This is the most important prerequisite

Ollama is the software that runs AI models locally. Think of it like a Docker for AI models. You install it once, and it handles downloading, managing, and serving any compatible model.

Download from: https://ollama.com/download

- **Windows**: Download and run the `.exe` installer
- **macOS**: Download the `.dmg` or run `brew install ollama`
- **Linux**: `curl -fsSL https://ollama.com/install.sh | sh`

After installing, verify:
```bash
ollama --version
# Should print a version number like: ollama version 0.5.x
```

**4. GPU drivers (strongly recommended)**

Without a GPU, AI models run on CPU which is 5-10x slower. AURA works on CPU but responses will take 1-3 minutes instead of 5-15 seconds.

- **NVIDIA**: Install CUDA drivers from https://developer.nvidia.com/cuda-downloads
- **AMD**: ROCm support is built into Ollama on Linux
- **Apple M1/M2/M3**: Ollama uses Metal automatically — no extra setup

---

### Step 1 — Set Up the Project Directory

```bash
cd /path/to/ai-assistant
```

Navigate to the folder where the code lives.

---

### Step 2 — Create the `.env` File

```bash
cp .env.example .env
```

**Why this step:**
`.env` is your local configuration file. It's listed in `.gitignore` so it's never committed to git. This is where you'd customize model names, enable/disable web search, etc.

The defaults in `.env.example` work for most setups — you don't need to edit anything unless you want to change models.

---

### Step 3 — Create a Python Virtual Environment

```bash
python -m venv venv
```

**Why a virtual environment:**
A virtual environment is an isolated Python installation for this project. Without it, pip installs packages globally on your machine, which causes version conflicts when different projects need different versions of the same library. With a virtual environment:
- All packages are installed in `./venv/` folder
- They don't affect your global Python installation
- They don't conflict with other projects

**Activate the virtual environment:**

Windows (Command Prompt):
```cmd
venv\Scripts\activate
```

Windows (PowerShell):
```powershell
venv\Scripts\Activate.ps1
```

macOS / Linux:
```bash
source venv/bin/activate
```

After activation, your terminal prompt should show `(venv)` at the beginning.

**Verify activation:**
```bash
which python
# Should show: /path/to/ai-assistant/venv/bin/python (not your system Python)
```

---

### Step 4 — Install Python Dependencies

```bash
pip install -r requirements.txt
```

**What this installs and why each matters:**

| Package | Why needed |
|---|---|
| `fastapi` | The HTTP web framework for our backend server |
| `uvicorn[standard]` | ASGI server that runs FastAPI. `[standard]` adds WebSocket and performance extras |
| `langchain`, `langgraph` | Agent orchestration and LLM utilities |
| `langchain-ollama` | LangChain integration for calling Ollama models |
| `ollama` | Python client for Ollama's REST API |
| `chromadb` | Local vector database for semantic memory |
| `sqlmodel` | ORM for SQLite — type-safe database access |
| `duckduckgo-search` | Web search without an API key |
| `pymupdf` | PDF text extraction (fitz) |
| `python-docx` | Microsoft Word DOCX text extraction |
| `streamlit` | The chat UI framework |
| `pydantic` | Data validation (also used by FastAPI internally) |
| `python-multipart` | Needed for file upload handling in FastAPI |
| `websockets` | WebSocket protocol support |
| `httpx` | Async HTTP client for calling Ollama from Python |
| `python-dotenv` | Loads `.env` file into environment variables |

**Verify installation:**
```bash
pip list | grep fastapi
# Should show: fastapi  0.115.x
```

This step may take 3-5 minutes the first time.

---

### Step 5 — Create Data Directories

```bash
mkdir -p data/chroma data/uploads
```

**Why manually:**
The server creates these on startup too (via `DATA_DIR.mkdir(parents=True, exist_ok=True)`), but creating them manually ensures they exist before anything runs.

---

### Step 6 — Start Ollama

Open a **new terminal window** and run:

```bash
ollama serve
```

**What this does:**
This starts the Ollama HTTP server on `http://localhost:11434`. It stays running in the background, ready to receive inference requests. Keep this terminal open — closing it stops the LLM runtime.

**Verify it's running:**
```bash
curl http://localhost:11434/api/tags
# Should return: {"models": [...]}
```

Or open `http://localhost:11434` in a browser — you should see "Ollama is running".

---

### Step 7 — Download AI Models

These are one-time downloads. Models are stored in `~/.ollama/models/`.

**Download the chat model (~4.5 GB):**
```bash
ollama pull qwen2.5:7b
```

This downloads Qwen2.5 7B quantized to Q4_K_M precision. The Q4 quantization reduces the model from its original ~14GB float32 to ~4.5GB while retaining ~95% of quality.

**Download the reasoning model (~9 GB):**
```bash
ollama pull deepseek-r1:14b
```

DeepSeek-R1 14B — the model that "thinks before answering" using chain-of-thought.

**Download the embedding model (~270 MB):**
```bash
ollama pull nomic-embed-text
```

This small model converts text to vectors for semantic memory. Runs on CPU.

**Verify all models are downloaded:**
```bash
ollama list
# Should show:
# NAME                    ID              SIZE    MODIFIED
# deepseek-r1:14b         abc123...       8.9 GB  X minutes ago
# qwen2.5:7b              def456...       4.5 GB  X minutes ago
# nomic-embed-text        ghi789...       274 MB  X minutes ago
```

**Total download size: ~14 GB**
This is a one-time download. After this, AURA runs 100% offline.

---

### Step 8 — Start the FastAPI Backend Server

Open a **second terminal window** (keep Ollama running in the first):

```bash
# Make sure you're in the ai-assistant directory with venv activated
python -m server.main
```

**What happens on startup:**
1. Creates `data/`, `data/chroma/`, `data/uploads/` directories if missing
2. Calls `init_db()` — creates all SQLite tables in `data/aura.db`
3. Calls `seed_default_roles()` — inserts the 8 pre-built roles if not already there
4. Starts Uvicorn ASGI server on `http://0.0.0.0:8000`

**Expected output:**
```
AURA server ready.
INFO:     Started server process [12345]
INFO:     Waiting for application startup.
INFO:     Application startup complete.
INFO:     Uvicorn running on http://0.0.0.0:8000 (Press CTRL+C to quit)
```

**Verify the server is running:**
```bash
curl http://localhost:8000/api/health
# Should return:
# {"status":"ok","ollama_reachable":true,"models_available":["deepseek-r1:14b","qwen2.5:7b","nomic-embed-text"]}
```

If `ollama_reachable` is `false`, Ollama is not running — go back to Step 6.

**Interactive API docs:**
Open `http://localhost:8000/docs` in your browser. FastAPI auto-generates a Swagger UI where you can test every endpoint manually.

---

### Step 9 — Start the Streamlit UI

Open a **third terminal window**:

```bash
streamlit run ui/app.py
```

**Expected output:**
```
  You can now view your Streamlit app in your browser.

  Local URL: http://localhost:8501
  Network URL: http://192.168.x.x:8501
```

Streamlit automatically opens `http://localhost:8501` in your default browser.

**What you should see:**
- Left sidebar showing "✅ Backend: Online"
- Role selector dropdown (Personal Assistant selected by default)
- Empty conversation area
- Chat input at the bottom

---

### Step 10 — Verify Everything Works End to End

**Test 1: Simple chat**
Type: `Hello! How are you?`
Expected: A casual response. Should use `qwen2.5:7b` (fast). No web search. No confidence badge.

**Test 2: Factual query (with web search + verification)**
Type: `What is the current population of Tokyo?`
Expected:
- You see status: "Classifying query..." → "Searching the web..." → "Thinking with deepseek-r1:14b..." → "Verifying accuracy..."
- Response with a 🟢 "High confidence" badge
- "Sources" expander showing DuckDuckGo result URLs
- "🧠 Reasoning" expander showing DeepSeek-R1's chain-of-thought

**Test 3: Personal question (memory test)**
Type: `My name is [your name] and I'm a [your job]`
Then in a new chat, type: `What do you know about me?`
Expected: AURA recalls your name and job from the previous conversation via ChromaDB memory.

**Test 4: Role switching**
Select "Strict Critic" from the role dropdown in the sidebar.
Type: `I'm thinking of quitting my job to start a startup tomorrow`
Expected: A critical, challenging response that questions your assumptions — very different from the default assistant tone.

**Test 5: Document upload**
Upload a PDF from the sidebar.
Then ask: `What are the main points in the document I uploaded?`
Expected: AURA retrieves relevant chunks from your document via RAG and answers based on them.

---

### Quick Reference — Running Commands

```bash
# Terminal 1: Ollama runtime (always keep running)
ollama serve

# Terminal 2: FastAPI backend
cd ai-assistant
source venv/bin/activate   # (Linux/Mac) or venv\Scripts\activate (Windows)
python -m server.main

# Terminal 3: Streamlit UI
cd ai-assistant
source venv/bin/activate
streamlit run ui/app.py

# Open browser:
# http://localhost:8501
```

---

### Troubleshooting

**"Backend offline" in Streamlit sidebar:**
→ FastAPI server is not running. Check Terminal 2 for errors.

**`ollama_reachable: false` in health check:**
→ Ollama is not running. Run `ollama serve` in Terminal 1.

**Model not found error:**
→ You haven't pulled the model yet. Run `ollama pull qwen2.5:7b` etc.

**Slow responses (>60 seconds):**
→ Model is running on CPU. Normal for non-GPU machines. Can switch to a smaller model like `qwen2.5:7b` for all queries by setting `REASONING_MODEL=qwen2.5:7b` in `.env`.

**ChromaDB error on startup:**
→ Delete `data/chroma/` and restart. ChromaDB occasionally has persistence issues on schema changes.

**Port already in use:**
→ Another process is on port 8000 or 8501. Change ports in `.env` (`SERVER_PORT=8001`) and in `ui/app.py` (`API = "http://localhost:8001/api"`).

---

## PART 4 — What's Remaining and What We Build Next

### What We Have (Layer 1 — MVP Complete)

- [x] Full project structure and configuration
- [x] SQLite database with all tables
- [x] 4-layer memory system (RAM + SQLite + ChromaDB + profile)
- [x] 8 pre-built roles with system prompts
- [x] DuckDuckGo web search tool
- [x] RAG retrieval from ChromaDB
- [x] PDF, DOCX, TXT document ingestion
- [x] Anti-hallucination system prompts
- [x] Query classifier (5 types)
- [x] Model router (picks right model for right query)
- [x] Streaming token generation from Ollama
- [x] DeepSeek-R1 chain-of-thought parsing
- [x] Self-verification chain with confidence scoring
- [x] 14 REST API endpoints
- [x] Streamlit chat UI with live streaming
- [x] Confidence badges (high/medium/low/uncertain)
- [x] Sources display from web search
- [x] Reasoning display (chain-of-thought)
- [x] Conversation history (sidebar + SQLite)
- [x] Document upload via UI
- [x] User profile display and rebuild
- [x] Docker support

---

### Layer 2 — What to Build Next

#### 2.1 Vision / Image Understanding (LLaVA model)

**What:** Let users send images to AURA for analysis.

**How:**
- Add image upload to Streamlit UI
- Download `llava:13b` via Ollama
- In `classifier.py`: detect if message contains an image → route to `llava:13b`
- In `generator.py`: send image bytes + prompt to Ollama's multimodal endpoint

**Use cases:** Analyze screenshots, explain diagrams, read documents via photo, understand charts.

#### 2.2 Voice Input — Whisper.cpp (Local Speech-to-Text)

**What:** User speaks instead of types. Voice is converted to text locally.

**How:**
- Integrate `whisper.cpp` (C++ port of OpenAI Whisper) — runs on CPU
- Add a microphone button to Streamlit UI
- Record audio → send to Whisper → get transcript → send as message

**Why Whisper.cpp specifically:** It's the best local speech-to-text model available. Runs on CPU at ~real-time speed. 100% local, no cloud.

#### 2.3 Voice Output — Piper TTS (Local Text-to-Speech)

**What:** AURA reads responses aloud.

**How:**
- Install Piper TTS (`pip install piper-tts`)
- After generating a response, pass text to Piper
- Play audio in Streamlit with `st.audio()`

**Why Piper:** It's the fastest, most natural-sounding local TTS. Runs on CPU in real-time.

#### 2.4 Dual-Model Cross-Checking

**What:** For critical factual queries, get answers from BOTH models and compare.

**How:**
```
Query → deepseek-r1:14b → Answer A
Query → qwen2.5:7b      → Answer B

If A and B agree → HIGH confidence
If A and B disagree → Search for ground truth, flag disagreement to user
```

**When to use:** Only for queries classified as `factual` + high stakes (medical, financial info).

#### 2.5 Conversation Export

**What:** Export any conversation as a Markdown or PDF file.

**How:**
- Add "Export" button in Streamlit sidebar
- Fetch messages from SQLite
- Format as Markdown: `**User:** ... \n\n **AURA:** ...`
- For PDF: use `reportlab` or `weasyprint` library

#### 2.6 Custom Role Creation from UI

**What:** Let users create their own roles directly in the UI without editing code.

**How:**
- Add "Create Role" form in Streamlit sidebar
- Fields: name, icon, system prompt text (multiline textarea), voice style
- POST to `/api/roles` endpoint (already implemented)
- Immediately available in role selector

#### 2.7 Settings Panel in UI

**What:** Toggle web search on/off, switch active models, from the UI.

**How:**
- Streamlit sidebar expander for settings
- Calls `PUT /api/settings` endpoint
- Changes take effect on next query

#### 2.8 Tauri Desktop App Packaging

**What:** Bundle AURA into a native `.exe` (Windows) / `.dmg` (Mac) / `.AppImage` (Linux) installer.

**How:**
- Use Tauri (Rust-based desktop framework)
- Bundle Python runtime + FastAPI server as a background process
- Tauri webview renders the Streamlit UI
- Add a system tray icon (right-click: start/stop/status)
- Auto-install Ollama and download models on first launch

**Result:** Users download one file, double-click, done — no terminal needed.

#### 2.9 Production: Next.js Frontend

**What:** Replace Streamlit with a proper web app built in Next.js + TypeScript + Tailwind CSS.

**Why replace Streamlit:**
- Streamlit reruns the entire Python script on every user interaction
- Not suitable for production — no proper state management, limited custom styling
- Next.js allows proper component architecture, WebSocket connections, PWA support

**Key improvements in Next.js UI:**
- Real WebSocket connection (not HTTP streaming) for truly real-time updates
- Better mobile responsiveness
- Dark/light theme
- Richer message formatting
- Settings page, profile page as proper routes

#### 2.10 Multi-User Support (Future)

**What:** Multiple people can use the same AURA installation.

**What needs to change:**
- Add authentication (user accounts, login with password)
- Isolate conversations and memories per user (add `user_id` foreign keys to all tables)
- Separate ChromaDB collections per user
- JWT token auth on all API endpoints

This is significant architectural work — suitable for the production phase.

---

### Priority Order for Next Steps

| Priority | Feature | Effort | Value |
|---|---|---|---|
| 1 | Custom role creation from UI | Low | High |
| 2 | Settings panel in UI | Low | High |
| 3 | Conversation export | Low | Medium |
| 4 | Voice input (Whisper.cpp) | Medium | High |
| 5 | Image analysis (LLaVA) | Medium | High |
| 6 | Voice output (Piper) | Medium | Medium |
| 7 | Dual-model cross-checking | Medium | High |
| 8 | Desktop app (Tauri) | High | Very High |
| 9 | Next.js frontend | High | Very High |
| 10 | Multi-user support | Very High | High |

---

### Known Issues and Improvements Needed

1. **Streaming in Streamlit is HTTP polling, not WebSocket** — Streamlit doesn't support true WebSockets from Python. The current implementation uses `requests` with `stream=True`. This works but is less efficient than WebSocket. Fixed properly in Next.js phase.

2. **Verification is heuristic-based** — The claim verification uses keyword overlap, not semantic similarity. This means it can miss verified claims that use different words than the source. A proper implementation would embed both the claim and source text and compare vectors.

3. **Profile rebuild is manual** — Currently the user must click "Rebuild profile" to update the profile. Should be automatic after every N conversations.

4. **No error recovery in conversation** — If the Ollama request fails mid-stream, the conversation state can get out of sync. Need proper retry logic and error recovery.

5. **ChromaDB has no per-conversation scope** — All memories are stored in one collection. Adding a `conversation_id` filter to retrieval would give more targeted context for different topics.

6. **No conversation title auto-update** — The conversation title is set to the first 60 characters of the first message. After a few messages, the title could be regenerated to something more descriptive by asking the model.
