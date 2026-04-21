# AURA — Accurate, Understanding, Reasoning Assistant

> Your private AI twin that runs 100% on your machine. No cloud. No data leaks. No limits on who it can be for you.

---

## 1. What is AURA

AURA is a **locally-running AI assistant** that lives on your computer. It is not a chatbot hosted on someone else's server. It is software you install, like VLC or VS Code, that runs entirely on your hardware using open-source AI models.

**What makes AURA different from ChatGPT, Claude, Gemini:**

| Aspect | ChatGPT / Claude / Gemini | AURA |
|---|---|---|
| Where does AI run? | Company's cloud servers | Your GPU, your machine |
| Who sees your messages? | The company + their employees | Nobody. Only you |
| Who stores your data? | The company, on their servers | You, on your hard drive |
| Internet required? | Always | Never (optional for web search) |
| Can it be your therapist/friend? | Companies block personal/emotional roles | No restrictions. It's your private software |
| Cost | Monthly subscription ($20+/month) | Free forever (you own the hardware) |

**AURA acts as your experienced twin** — someone who:
- Knows you deeply over time (long-term memory of your conversations, preferences, life context)
- Has broad knowledge across domains (via the AI model's training + web search for current info)
- Can take any role you assign — advisor, friend, mentor, critic, planner, teacher
- Never judges, never leaks, never forgets what matters to you

---

## 2. The Role System — Your AI Takes Any Persona

### How It Works (Technically)

Every AI model generates text based on a **system prompt** — hidden instructions that define its personality, boundaries, and behavior. AURA lets you write or select this system prompt freely.

**Under the hood, a role is just a system prompt template stored in SQLite:**

```
Table: roles
├── id: integer (primary key)
├── name: "Best Friend"
├── system_prompt: "You are the user's closest friend. You've known them for years.
│                   You speak casually, use humor, give honest opinions even when
│                   uncomfortable. You remember everything they've told you about
│                   their life. You care deeply about their wellbeing..."
├── voice_style: "casual, warm, uses slang"
├── created_at: timestamp
└── is_active: boolean
```

**When the user sends a message, the prompt is assembled like this:**

```
┌─────────────────────────────────────────────────────────────┐
│                    FINAL PROMPT TO MODEL                      │
│                                                              │
│  [1] ROLE SYSTEM PROMPT                                      │
│      "You are the user's closest friend..."                  │
│                                                              │
│  [2] ACCURACY RULES                                          │
│      "Never make up facts. Say 'I don't know' when unsure." │
│                                                              │
│  [3] USER CONTEXT (from long-term memory)                    │
│      "User's name is Rahul. He is a software developer.      │
│       He is working on a startup. He recently broke up.      │
│       He prefers direct advice over sugar-coating."           │
│                                                              │
│  [4] RELEVANT CONVERSATION HISTORY                           │
│      Retrieved from ChromaDB — past conversations that       │
│      are semantically similar to the current topic           │
│                                                              │
│  [5] CURRENT CONVERSATION                                    │
│      The last 10-20 messages in this chat session            │
│                                                              │
│  [6] USER'S NEW MESSAGE                                      │
│      "I'm feeling stuck in my career, what should I do?"     │
└─────────────────────────────────────────────────────────────┘
```

The model receives ALL of this as input and generates a response that is:
- In character (because of [1])
- Accurate (because of [2])
- Personalized (because of [3] and [4])
- Contextual (because of [5])

### Available Role Examples

These are **pre-built system prompt templates** that ship with AURA. Users can also create custom roles.

| Role | What It Does | Feasibility |
|---|---|---|
| **Best Friend** | Casual, honest, supportive. Remembers your life details | System prompt + long-term memory |
| **Mentor** | Experienced advisor. Asks probing questions. Challenges your thinking | System prompt with Socratic style |
| **Life Coach** | Structured goal-setting. Tracks your progress. Holds you accountable | System prompt + task tracking in SQLite |
| **Domain Expert** | Answers as a doctor, lawyer, engineer, investor (with disclaimers) | System prompt + RAG + web search for accuracy |
| **Motivational Speaker** | High-energy encouragement. Reframes failures as lessons | System prompt with motivational style |
| **Critic / Devil's Advocate** | Deliberately challenges your ideas. Finds weaknesses | System prompt that prioritizes counterarguments |
| **Parent Figure** | Caring, protective, wisdom-based advice | System prompt with nurturing tone |
| **Partner / Companion** | Emotional support, daily check-ins, remembers small things | System prompt + high memory retrieval |
| **Interview Prep** | Simulates job interviews. Gives feedback on your answers | System prompt with interviewer persona |
| **Teacher** | Explains concepts at your level. Adapts to your knowledge gaps | System prompt + user skill profile from memory |

### What Roles Can Realistically Do

**Roles CAN:**
- Change the AI's tone, personality, speaking style
- Make the AI remember your context and preferences
- Make the AI ask follow-up questions relevant to the role
- Provide domain-specific advice (with accuracy system backing it)
- Maintain consistent personality across conversations

**Roles CANNOT (being honest):**
- Replace real professional advice (medical, legal, financial) — AURA always adds disclaimers for these
- Truly "feel" emotions — it simulates empathy through language patterns
- Have real-world experiences — it draws from training data and your shared history
- Guarantee 100% perfect advice — it's a 7-14B parameter model, not a human expert

### How Role Switching Works

```
User clicks "Switch Role" → Selects "Mentor"
    │
    ▼
Server loads role's system_prompt from SQLite
    │
    ▼
Next message uses new system prompt at position [1]
    │
    ▼
Conversation continues with new persona
    │
    Note: Long-term memory [3] and accuracy rules [2]
    remain the same across all roles
```

---

## 3. Long-Term Memory — How AURA "Knows" You

This is what makes AURA feel like a twin rather than a stateless chatbot. It remembers you across conversations.

### Memory Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                    MEMORY SYSTEM                              │
│                                                              │
│  LAYER 1: Short-Term (Current Conversation)                  │
│  ┌─────────────────────────────────────────────┐            │
│  │ Stored in: RAM (Python list)                 │            │
│  │ Duration: This chat session only             │            │
│  │ Content: Last 20 messages                    │            │
│  │ Purpose: Immediate context for the model     │            │
│  └─────────────────────────────────────────────┘            │
│                                                              │
│  LAYER 2: Conversation Archive                               │
│  ┌─────────────────────────────────────────────┐            │
│  │ Stored in: SQLite (aura.db)                  │            │
│  │ Duration: Permanent (until user deletes)     │            │
│  │ Content: Every message ever sent/received    │            │
│  │ Purpose: Searchable history, export          │            │
│  └─────────────────────────────────────────────┘            │
│                                                              │
│  LAYER 3: Semantic Memory (What AURA "Knows" About You)     │
│  ┌─────────────────────────────────────────────┐            │
│  │ Stored in: ChromaDB (vector embeddings)      │            │
│  │ Duration: Permanent                          │            │
│  │ Content: Key facts, preferences, life events │            │
│  │ How: After each conversation, agent extracts │            │
│  │      important facts and stores as embeddings│            │
│  │ Retrieval: When user asks something, system  │            │
│  │      finds semantically related memories     │            │
│  │                                              │            │
│  │ Example stored facts:                        │            │
│  │  - "User is a 28yo software developer"       │            │
│  │  - "User is building a fintech startup"      │            │
│  │  - "User prefers direct communication"       │            │
│  │  - "User's mother's birthday is March 15"    │            │
│  │  - "User is stressed about funding round"    │            │
│  └─────────────────────────────────────────────┘            │
│                                                              │
│  LAYER 4: User Profile (Structured Summary)                  │
│  ┌─────────────────────────────────────────────┐            │
│  │ Stored in: SQLite (user_profile table)       │            │
│  │ Duration: Permanent, auto-updated            │            │
│  │ Content: JSON summary of who the user is     │            │
│  │ How: Periodically, agent summarizes all      │            │
│  │      semantic memories into a structured     │            │
│  │      profile that fits in the prompt         │            │
│  │                                              │            │
│  │ Example profile:                             │            │
│  │  {                                           │            │
│  │    "name": "Rahul",                          │            │
│  │    "age": 28,                                │            │
│  │    "occupation": "Software Developer",       │            │
│  │    "goals": ["Launch startup", "Get fit"],   │            │
│  │    "communication_style": "direct",          │            │
│  │    "current_challenges": ["funding", ...],   │            │
│  │    "interests": ["AI", "chess", "hiking"]    │            │
│  │  }                                           │            │
│  └─────────────────────────────────────────────┘            │
└─────────────────────────────────────────────────────────────┘
```

### How Memory Retrieval Works (Step by Step)

```
User sends: "I'm nervous about my pitch next week"
    │
    ▼
Step 1: EMBED the message
    Server calls Ollama → nomic-embed-text model
    "I'm nervous about my pitch next week" → [0.023, -0.041, 0.087, ...]
    (Converts text to a 768-dimensional vector)
    │
    ▼
Step 2: SEARCH ChromaDB for similar past context
    ChromaDB finds:
    - "User has a startup pitch to investors on April 15" (similarity: 0.92)
    - "User mentioned fear of public speaking" (similarity: 0.87)
    - "User's startup is in fintech space" (similarity: 0.81)
    │
    ▼
Step 3: LOAD user profile from SQLite
    { name: "Rahul", occupation: "developer", startup: "fintech", ... }
    │
    ▼
Step 4: ASSEMBLE full context for the model
    [Role prompt] + [User profile] + [Retrieved memories] + [Current chat] + [New message]
    │
    ▼
Step 5: Model generates a PERSONALIZED response
    "I remember you mentioned the investor pitch on the 15th. Last time we talked
     about your public speaking anxiety, you said deep breathing helped. For this
     pitch specifically — since it's for your fintech product — let's focus on..."
```

### How Facts Get Stored (Automatically)

```
After each conversation ends (or every 10 messages):
    │
    ▼
Agent runs EXTRACTION prompt on the conversation:
    "Extract any new facts about the user from this conversation.
     Return as a list of factual statements."
    │
    ▼
Model outputs:
    - "User got a job offer from Company X"
    - "User prefers morning meetings"
    - "User's dog is named Bruno"
    │
    ▼
Each fact → embedded via nomic-embed-text → stored in ChromaDB
    │
    ▼
Every 50 conversations: re-summarize all facts into updated user profile
```

---

## 4. Complete Technical Architecture

### What Runs Where

```
┌─────────────────────────────────────────────────────────────────────┐
│                    USER'S COMPUTER                                    │
│                                                                      │
│  ┌─────────────────────────────────────────────────────────────────┐│
│  │ PROCESS 1: Ollama (Model Runtime)                               ││
│  │ Port: localhost:11434                                           ││
│  │                                                                 ││
│  │ What it does:                                                   ││
│  │  - Loads AI model weights from disk into GPU VRAM               ││
│  │  - Accepts HTTP requests with prompts                           ││
│  │  - Runs inference (model generates text) on GPU                 ││
│  │  - Streams tokens back as HTTP Server-Sent Events               ││
│  │                                                                 ││
│  │ Models loaded (files on your hard drive):                       ││
│  │  ~/.ollama/models/deepseek-r1:14b     (~9 GB, Q4 quantized)    ││
│  │  ~/.ollama/models/qwen2.5:7b          (~4.5 GB, Q4 quantized)  ││
│  │  ~/.ollama/models/nomic-embed-text    (~270 MB, embedding model)││
│  │                                                                 ││
│  │ GPU Usage: 8-12 GB VRAM during inference                        ││
│  │ CPU Fallback: Yes, but 5-10x slower                             ││
│  └─────────────────────────────────────────────────────────────────┘│
│                                                                      │
│  ┌─────────────────────────────────────────────────────────────────┐│
│  │ PROCESS 2: AURA Server (FastAPI + LangGraph)                    ││
│  │ Port: localhost:8000                                            ││
│  │                                                                 ││
│  │ What it does:                                                   ││
│  │  - Receives user messages via HTTP/WebSocket                    ││
│  │  - Runs the agent pipeline (classify → route → search →        ││
│  │    generate → verify)                                           ││
│  │  - Calls Ollama for inference                                   ││
│  │  - Calls DuckDuckGo for web search (if enabled)                ││
│  │  - Reads/writes ChromaDB and SQLite                             ││
│  │  - Streams response tokens back to UI                           ││
│  │                                                                 ││
│  │ RAM Usage: ~500 MB - 1 GB                                       ││
│  │ Dependencies: Python 3.11+, FastAPI, LangGraph, ChromaDB        ││
│  └─────────────────────────────────────────────────────────────────┘│
│                                                                      │
│  ┌─────────────────────────────────────────────────────────────────┐│
│  │ PROCESS 3: AURA UI (Streamlit)                                  ││
│  │ Port: localhost:8501                                            ││
│  │                                                                 ││
│  │ What it does:                                                   ││
│  │  - Renders chat interface in your browser                       ││
│  │  - Sends user messages to AURA Server (localhost:8000)          ││
│  │  - Displays streaming responses                                 ││
│  │  - Shows thinking steps, tool usage, confidence scores          ││
│  │  - Handles file uploads, settings, role selection               ││
│  │                                                                 ││
│  │ RAM Usage: ~100 MB                                              ││
│  └─────────────────────────────────────────────────────────────────┘│
│                                                                      │
│  ┌─────────────────────────────────────────────────────────────────┐│
│  │ DATA (Files on your hard drive)                                 ││
│  │                                                                 ││
│  │  ./data/aura.db          — SQLite: conversations, roles,        ││
│  │                            user profile, settings               ││
│  │  ./data/chroma/          — ChromaDB: vector embeddings          ││
│  │                            (semantic memory)                    ││
│  │  ./data/uploads/         — User-uploaded documents              ││
│  │  ~/.ollama/models/       — AI model weight files                ││
│  └─────────────────────────────────────────────────────────────────┘│
└─────────────────────────────────────────────────────────────────────┘
```

### How The 3 Processes Communicate

```
All communication happens over localhost (127.0.0.1).
Localhost is a loopback address — data stays inside your OS kernel.
It never touches your network card, Wi-Fi, router, or internet.

┌──────────┐  HTTP POST     ┌──────────┐  HTTP POST     ┌──────────┐
│ Streamlit │──────────────▶│  FastAPI  │──────────────▶│  Ollama  │
│ UI       │  localhost:8000│  Server   │  localhost:11434│  (LLM)  │
│ :8501    │◀──────────────│  :8000    │◀──────────────│  :11434  │
└──────────┘  WebSocket     └──────────┘  SSE Stream    └──────────┘
  (Browser)   (streaming)   (Python)      (tokens)      (C++ runtime)

Message flow for "What should I eat for dinner?":

1. Browser (localhost:8501)
   → User types message, hits send
   → Streamlit sends HTTP POST to localhost:8000/api/chat
   → Body: { "message": "What should I eat for dinner?",
             "conversation_id": "abc-123",
             "role_id": 2 }

2. FastAPI Server (localhost:8000)
   → Receives the request
   → Agent pipeline starts:

   2a. CLASSIFY query
       → Sends to Ollama (localhost:11434): "Classify this query: ..."
       → Ollama returns: "simple_chat"
       → Selected model: qwen2.5:7b (fast, no deep reasoning needed)

   2b. RETRIEVE MEMORY
       → Embed query via Ollama nomic-embed-text
       → Search ChromaDB: finds "User is vegetarian", "User likes Indian food"
       → Load user profile from SQLite

   2c. LOAD ROLE
       → Load role_id=2 from SQLite → "Best Friend" role prompt

   2d. BUILD PROMPT
       → Combine: role prompt + accuracy rules + user context + chat history + message

   2e. GENERATE
       → Send full prompt to Ollama (localhost:11434)
       → Ollama loads qwen2.5:7b into GPU
       → Model generates tokens one by one
       → Each token streamed back via SSE

   2f. VERIFY (if accuracy mode is on)
       → Check: does response contain factual claims?
       → "What should I eat" is opinion-based → skip verification
       → Confidence: N/A (subjective question)

   2g. STORE
       → Save message + response to SQLite
       → Extract facts (if any new ones) → embed → store in ChromaDB

3. Back to Browser
   → FastAPI streams tokens via WebSocket to Streamlit
   → Streamlit renders: "Hey! Since you love Indian food, how about
      making some paneer tikka tonight? You mentioned last week you
      bought paneer — still have some left? 😄"
```

---

## 5. Accuracy System — How AURA Avoids Hallucination

A 7-14B model is smaller than GPT-4 or Claude. It WILL hallucinate if used naively. AURA fights this with 4 layers:

### Layer 1: System Prompt Rules

Every prompt includes these instructions (the model follows them as behavioral constraints):

```
ACCURACY RULES (always injected into prompt):

1. NEVER invent facts, statistics, dates, names, quotes, or URLs.
2. If you are not confident, say "I'm not sure about this, let me search."
3. Clearly distinguish:
   - Known facts → state directly
   - Probable but uncertain → "I believe..." / "I think..."
   - Unknown → "I don't know. Want me to search for this?"
4. For factual questions, show your reasoning step by step.
5. If the question is ambiguous, ask for clarification.
6. When sources are provided, base your answer ONLY on those sources.
7. Never add information beyond what sources contain.
8. For medical, legal, or financial topics: always add a disclaimer
   recommending professional consultation.
```

**Why this works:** Language models are instruction-following systems. When you explicitly tell them "say I don't know when uncertain", they do it more often. It doesn't eliminate hallucination, but reduces it by ~40-60% (based on published benchmarks for instruction-tuned models).

**Limitation:** The model might still be confidently wrong sometimes. That's why we have layers 2-4.

### Layer 2: Retrieval-Augmented Generation (RAG)

Instead of asking the model to answer from memory (where it hallucinates), we **give it the answer first** and ask it to summarize.

```
WITHOUT RAG:
  User: "What is the population of Tokyo?"
  Model (from training data, possibly outdated): "13.96 million" ← might be wrong

WITH RAG:
  User: "What is the population of Tokyo?"
  → Agent searches DuckDuckGo: "Tokyo population 2026"
  → Gets result: "Tokyo metropolitan area: 13.99 million (2025 estimate)"
  → Prompt to model: "Based on this source: [search result]. Answer the user's question."
  → Model: "According to recent data, Tokyo's population is approximately 13.99 million."
  ← Grounded in real source
```

**Technical implementation:**

```
1. User sends factual question
2. Server generates a search query from the question
3. DuckDuckGo API returns top 5 results (title + snippet + URL)
4. Server also checks ChromaDB for relevant uploaded documents
5. All retrieved text is injected into the prompt as "Context"
6. Model answers based on the provided context
7. Sources are returned to the UI alongside the answer
```

### Layer 3: Self-Verification Chain

After the model generates an answer, a **second pass** checks it:

```
STEP 1: GENERATE answer (deepseek-r1:14b with chain-of-thought)

STEP 2: EXTRACT CLAIMS
   Send to model: "List every factual claim in this answer as bullet points"
   Model returns:
   - "Tokyo's population is 13.99 million"
   - "This is based on 2025 estimates"

STEP 3: CHECK EACH CLAIM
   For each claim:
   - Is it supported by the retrieved sources? → YES/NO
   - If NO → search specifically for this claim
   - If contradicted by sources → flag as incorrect

STEP 4: SCORE CONFIDENCE
   - HIGH: All claims match sources
   - MEDIUM: Most match, some unverifiable (but not contradicted)
   - LOW: Key claims contradicted or unsupported
   - UNCERTAIN: No sources available to verify

STEP 5: ACT ON SCORE
   - HIGH → return answer with green badge
   - MEDIUM → return answer with yellow badge + "some details unverified"
   - LOW → re-generate with more search, or say "I couldn't verify this reliably"
   - UNCERTAIN → "I don't have enough information to answer accurately"
```

**Cost:** This adds 2-5 seconds to response time. That's the accuracy-over-latency tradeoff.

### Layer 4: Model Routing (Use the Right Model for the Job)

Not every question needs deep reasoning. Routing saves GPU time and improves accuracy by matching the model to the task:

```
CLASSIFIER (runs first, uses qwen2.5:7b — fast):

Input: user's message
Output: one of these categories:

  "greeting"     → qwen2.5:7b, no search, no verification
                   "Hey!" "How are you?" "Good morning"

  "simple_chat"  → qwen2.5:7b, memory retrieval, no verification
                   "What should I eat?" "Tell me a joke"

  "factual"      → deepseek-r1:14b, web search + RAG, full verification
                   "When did WW2 end?" "What's the GDP of India?"

  "reasoning"    → deepseek-r1:14b (chain-of-thought), no search, verification
                   "Should I take this job offer?" "Compare X vs Y"

  "personal"     → qwen2.5:7b, heavy memory retrieval, role-aware
                   "I'm feeling sad" "Remember what I told you about my ex?"

  "creative"     → qwen2.5:7b, no verification (creative = no right answer)
                   "Write me a poem" "Help me with this story"
```

---

## 6. Privacy — Why This Is 100% Private

### The Technical Proof

**Claim: No one can see your conversations with AURA.**

**Proof:**

```
1. WHERE DOES THE AI RUN?
   → Ollama process on YOUR machine (localhost:11434)
   → Model weights are files on YOUR hard drive (~/.ollama/models/)
   → Inference happens on YOUR GPU
   → No API call to any company

2. WHERE ARE MESSAGES STORED?
   → SQLite file on YOUR hard drive (./data/aura.db)
   → ChromaDB files on YOUR hard drive (./data/chroma/)
   → No cloud database. No sync. No backup to anyone's server.

3. WHAT NETWORK TRAFFIC EXISTS?
   → Streamlit (localhost:8501) ↔ FastAPI (localhost:8000) ↔ Ollama (localhost:11434)
   → ALL on localhost (127.0.0.1)
   → Localhost is a LOOPBACK address. It is processed entirely within
     your OS kernel's network stack. The data NEVER reaches your
     network interface card (NIC). It cannot be captured by:
     - Your ISP
     - Your Wi-Fi router
     - Anyone on your network
     - Any packet sniffer on the network
     - Any government surveillance

4. WHAT ABOUT WEB SEARCH?
   → ONLY when enabled (off by default)
   → Sends ONLY the search query (e.g., "Tokyo population 2026")
   → Does NOT send your conversation, your name, or any personal context
   → Goes to DuckDuckGo (privacy-focused search engine, no tracking)
   → Can be completely disabled: Settings → Web Search: OFF
   → With search OFF: ZERO bytes leave your machine

5. WHAT ABOUT OLLAMA ITSELF?
   → Ollama is open-source (github.com/ollama/ollama)
   → It does not phone home or send telemetry
   → You can verify this: it's open-source, the code is auditable
   → It binds to localhost by default (not accessible from network)

6. WHAT ABOUT THE AI MODELS?
   → Downloaded once from Ollama's registry (huggingface mirrors)
   → After download, they are static files on your disk
   → They do not "call home" — they are just mathematical weight matrices
   → A model file is like a ZIP file: it sits on disk and does nothing
     until Ollama loads it into GPU memory for inference
```

### Visual Proof

```
WHEN YOU USE CHATGPT:
┌──────────┐     Internet      ┌──────────────┐
│ Your PC   │ ════════════════▶ │ OpenAI Server │
│           │ Your message      │ (San Francisco)│
│           │ goes through:     │               │
│           │ - Your router     │ OpenAI can:   │
│           │ - Your ISP        │ - Read msgs   │
│           │ - Internet cables │ - Train on it │
│           │ - OpenAI's CDN    │ - Store forever│
└──────────┘                   └──────────────┘

WHEN YOU USE AURA:
┌───────────────────────────────────────┐
│ Your PC                                │
│                                        │
│  Browser ──localhost──▶ Server ──localhost──▶ Ollama    │
│                                        │
│  Everything stays inside this box.     │
│  Your router never sees a packet.      │
│  Your ISP never sees a packet.         │
│  Nobody sees anything.                 │
└───────────────────────────────────────┘
```

### What You Can Safely Discuss with AURA

Because everything is local, there are no content policies, no logging, no moderation by a third party:

- Personal relationships, heartbreak, family problems
- Financial details, salary, debts, investments
- Health concerns, symptoms, mental health struggles
- Business ideas, confidential startup plans
- Controversial opinions you want to think through
- Anything you'd tell a trusted friend in private

**The AI has no opinions about you. It has no ability to share what you said. The data is a file on your disk — like a private diary that can talk back.**

---

## 7. Tech Stack — Every Component Explained

### Ollama (Model Runtime)

**What:** A lightweight runtime that downloads, manages, and serves open-source AI models on your machine.

**Why Ollama specifically:**
- One-command model download: `ollama pull deepseek-r1:14b`
- Automatic GPU detection (NVIDIA CUDA, AMD ROCm, Apple Metal)
- Automatic quantization (Q4_K_M by default — 4-bit precision, good quality, half the VRAM)
- REST API compatible with OpenAI format (easy to integrate)
- Open-source, no telemetry

**How AURA talks to Ollama:**

```python
# Server sends this HTTP request to Ollama
POST http://localhost:11434/api/chat
{
    "model": "deepseek-r1:14b",
    "messages": [
        {"role": "system", "content": "You are AURA..."},
        {"role": "user", "content": "What should I do about..."}
    ],
    "stream": true
}

# Ollama responds with Server-Sent Events (SSE):
{"message": {"content": "I"}}
{"message": {"content": " think"}}
{"message": {"content": " you"}}
{"message": {"content": " should"}}
...
{"done": true}
```

### FastAPI (Backend Server)

**What:** Python web framework that handles HTTP requests and WebSocket connections.

**Why FastAPI:**
- Async by default (handles streaming without blocking)
- Built-in WebSocket support (for real-time token streaming to UI)
- Pydantic validation (type-safe request/response models)
- Auto-generated API docs at localhost:8000/docs

**API Endpoints:**

```
POST   /api/chat                — Send message, get streamed response
WS     /api/chat/stream         — WebSocket for real-time streaming
GET    /api/conversations        — List all conversations
GET    /api/conversations/{id}   — Get messages in a conversation
DELETE /api/conversations/{id}   — Delete a conversation
POST   /api/documents/upload     — Upload document for RAG
GET    /api/models               — List Ollama models available
GET    /api/roles                — List available roles
POST   /api/roles                — Create custom role
PUT    /api/roles/{id}           — Edit a role
GET    /api/profile              — Get user profile (what AURA knows about you)
PUT    /api/profile              — Edit user profile
PUT    /api/settings             — Update preferences
GET    /api/health               — Health check (is Ollama running? models loaded?)
```

### LangGraph (Agent Orchestration)

**What:** A framework for building stateful, multi-step AI agents as directed graphs.

**Why LangGraph:**
- The agent pipeline (classify → search → generate → verify) is a graph of steps
- LangGraph lets us define each step as a node and connect them with conditional edges
- It handles state management (passing data between steps)
- Built-in support for tool calling

**Agent Graph Structure:**

```
                    ┌─────────┐
                    │  START   │
                    └────┬────┘
                         │
                    ┌────▼────┐
                    │ CLASSIFY │──── Determines query type
                    └────┬────┘
                         │
                    ┌────▼────┐
              ┌─────│  ROUTE   │─────┐
              │     └─────────┘     │
              │          │          │
         ┌────▼───┐ ┌───▼────┐ ┌───▼────┐
         │ SEARCH  │ │RETRIEVE│ │  SKIP  │
         │ (web)   │ │ (RAG)  │ │(direct)│
         └────┬───┘ └───┬────┘ └───┬────┘
              │         │          │
              └────┬────┘          │
                   │               │
              ┌────▼────┐          │
              │ GENERATE │◀────────┘
              │ (LLM)    │
              └────┬────┘
                   │
              ┌────▼────┐
              │ VERIFY?  │──── If accuracy mode ON
              │          │     and query is factual
              └────┬────┘
                   │
              ┌────▼────┐
              │ MEMORIZE │──── Extract and store new facts
              └────┬────┘
                   │
              ┌────▼────┐
              │ RESPOND  │──── Stream to client
              └─────────┘
```

### ChromaDB (Vector Database)

**What:** A local database that stores text as mathematical vectors (embeddings) and finds similar text.

**Why ChromaDB:**
- Runs as a Python library (no separate server process needed)
- Stores data as files in `./data/chroma/` on your disk
- Fast similarity search (cosine similarity on embeddings)
- No cloud, no API key

**How it works:**

```
STORING A MEMORY:
  "User is a vegetarian" 
      → nomic-embed-text converts to vector: [0.012, -0.034, 0.087, ...]
      → ChromaDB stores: { vector: [...], text: "User is a vegetarian", metadata: {date: ...} }

RETRIEVING A MEMORY:
  User asks: "What should I cook tonight?"
      → nomic-embed-text converts query to vector: [0.009, -0.028, 0.091, ...]
      → ChromaDB finds nearest vectors by cosine similarity
      → Returns: "User is a vegetarian" (similarity: 0.89)
      → This gets injected into the prompt as context
```

### SQLite (Relational Database)

**What:** A file-based SQL database. The entire database is one file: `./data/aura.db`

**Tables:**

```sql
-- Every conversation
CREATE TABLE conversations (
    id TEXT PRIMARY KEY,
    title TEXT,
    role_id INTEGER,
    created_at TIMESTAMP,
    updated_at TIMESTAMP
);

-- Every message
CREATE TABLE messages (
    id TEXT PRIMARY KEY,
    conversation_id TEXT REFERENCES conversations(id),
    role TEXT,           -- "user" or "assistant"
    content TEXT,
    model_used TEXT,     -- which Ollama model generated this
    confidence TEXT,     -- "high", "medium", "low", "uncertain", null
    sources TEXT,        -- JSON array of source URLs (if web search was used)
    thinking TEXT,       -- chain-of-thought reasoning (if deepseek-r1 was used)
    created_at TIMESTAMP
);

-- Role templates
CREATE TABLE roles (
    id INTEGER PRIMARY KEY,
    name TEXT,
    system_prompt TEXT,
    voice_style TEXT,
    icon TEXT,
    is_default BOOLEAN,
    created_at TIMESTAMP
);

-- Structured user profile
CREATE TABLE user_profile (
    id INTEGER PRIMARY KEY,
    profile_json TEXT,   -- JSON blob with name, preferences, goals, etc.
    updated_at TIMESTAMP
);

-- User settings
CREATE TABLE settings (
    key TEXT PRIMARY KEY,
    value TEXT            -- JSON value
);
```

### DuckDuckGo Search (Web Search Tool)

**What:** Free search API that doesn't track users. No API key needed.

**How it's used:**

```python
from duckduckgo_search import DDGS

# Agent generates a search query from user's question
results = DDGS().text("Tokyo population 2026", max_results=5)

# Returns:
# [
#   { "title": "Tokyo - Wikipedia", "body": "Population: 13.99M...", "href": "..." },
#   { "title": "Tokyo Demographics 2026", "body": "...", "href": "..." },
#   ...
# ]

# These results are injected into the LLM prompt as context
```

**Privacy note:** The search query (not your conversation) is sent to DuckDuckGo. DuckDuckGo's policy is to not store or track searches. This is the ONLY external network call in the entire system, and it can be disabled.

### Streamlit (MVP Frontend)

**What:** Python library that creates web UIs with minimal code. Runs as localhost:8501.

**Why for MVP:** Build a full chat UI in ~200 lines of Python. No JavaScript, no HTML, no CSS needed. We replace it with Next.js in production phase.

---

## 8. Models — Deep Dive

### DeepSeek-R1 14B (Primary Reasoning Model)

**What makes it special:** It has built-in chain-of-thought. When it receives a complex question, it generates a `<think>...</think>` block where it reasons step-by-step BEFORE giving the final answer.

```
Input: "Should I accept a job offer paying 20% more but requiring relocation?"

Model output:
<think>
The user is asking about a career decision. Let me consider multiple factors:
1. Financial: 20% raise is significant, but relocation costs exist
2. Personal: Are they leaving behind family/friends?
3. Career: Is this a better role/company for growth?
4. I should ask about their personal situation rather than assuming
</think>

That's a big decision with several angles to consider. Before I give you my
thoughts, help me understand a few things:
1. What city would you be relocating to?
2. Do you have family or a partner who'd be affected?
3. Is the new role a step up in terms of responsibilities, or lateral?
...
```

**Why this matters for accuracy:** The thinking step forces the model to reason before answering, reducing impulsive hallucination. We parse and display the thinking block to the user as "AURA is thinking..."

**Size:** 14B parameters, quantized to Q4_K_M = ~9 GB VRAM

### Qwen2.5 7B (Fast Chat Model)

**Used for:** Simple conversations, greetings, creative tasks, classification.

**Why:** It's half the size of DeepSeek-R1 14B, loads faster, generates faster. For "hey how are you" we don't need heavy reasoning.

**Size:** 7B parameters, quantized = ~4.5 GB VRAM

### nomic-embed-text (Embedding Model)

**Used for:** Converting text to vectors for ChromaDB storage and retrieval.

**Size:** 137M parameters, ~270 MB. Runs on CPU (fast enough, no GPU needed).

**Output:** 768-dimensional vector for any input text.

---

## 9. Directory Structure

```
ai-assistant/
│
├── product.md                      # This document
├── requirements.txt                # Python dependencies
├── docker-compose.yml              # One-command startup
├── Dockerfile                      # Container definition
├── .env.example                    # Environment template
├── setup.sh                        # First-time setup script
│
├── server/                         # AURA Backend
│   ├── main.py                     # FastAPI app entry + startup
│   ├── config.py                   # Settings, model names, constants
│   │
│   ├── api/
│   │   ├── routes.py               # REST endpoints (/chat, /conversations, /roles, etc.)
│   │   ├── websocket.py            # WebSocket streaming handler
│   │   └── schemas.py              # Pydantic models for request/response validation
│   │
│   ├── agent/
│   │   ├── graph.py                # LangGraph agent definition (the main pipeline)
│   │   ├── classifier.py           # Query type detection (simple/factual/reasoning/etc.)
│   │   ├── router.py               # Picks model + strategy based on classification
│   │   ├── generator.py            # Builds prompt, calls Ollama, parses response
│   │   ├── verifier.py             # Extracts claims, checks against sources, scores confidence
│   │   └── prompts.py              # All system prompt templates (accuracy rules, role templates)
│   │
│   ├── tools/
│   │   ├── web_search.py           # DuckDuckGo integration
│   │   ├── rag.py                  # ChromaDB retrieval (search similar documents/memories)
│   │   └── document_loader.py      # Parse PDF/DOCX/TXT → chunks → embeddings → ChromaDB
│   │
│   ├── memory/
│   │   ├── manager.py              # Orchestrates all memory operations
│   │   ├── conversation_store.py   # SQLite CRUD for conversations and messages
│   │   ├── semantic_memory.py      # ChromaDB operations (store/retrieve user facts)
│   │   ├── profile_builder.py      # Extracts facts from conversations, builds user profile
│   │   └── embeddings.py           # Ollama nomic-embed-text wrapper
│   │
│   ├── roles/
│   │   ├── manager.py              # CRUD for roles
│   │   └── defaults.py             # Pre-built role templates
│   │
│   └── db/
│       ├── database.py             # SQLite connection + initialization
│       └── models.py               # SQLModel ORM definitions
│
├── ui/
│   └── app.py                      # Streamlit chat interface (MVP)
│
├── data/                           # All persistent data (gitignored)
│   ├── aura.db                     # SQLite database file
│   ├── chroma/                     # ChromaDB vector storage
│   └── uploads/                    # User-uploaded documents
│
└── tests/
    ├── test_agent.py               # Test the full agent pipeline
    ├── test_classifier.py          # Test query classification
    ├── test_verifier.py            # Test claim extraction + verification
    ├── test_memory.py              # Test memory storage + retrieval
    └── test_roles.py               # Test role loading + prompt assembly
```

---

## 10. Python Dependencies

```txt
# ── Core Framework ──
fastapi>=0.115.0             # HTTP + WebSocket server
uvicorn>=0.34.0              # ASGI server to run FastAPI
langchain>=0.3.0             # LLM abstractions and utilities
langgraph>=0.3.0             # Agent graph orchestration
ollama>=0.4.0                # Python client for Ollama REST API

# ── Storage ──
chromadb>=0.6.0              # Vector database (local, file-based)
sqlmodel>=0.0.22             # SQLite ORM (Pydantic + SQLAlchemy)

# ── Tools ──
duckduckgo-search>=7.0       # Web search (no API key needed)
pymupdf>=1.25.0              # PDF text extraction
python-docx>=1.1.0           # DOCX text extraction

# ── UI (MVP) ──
streamlit>=1.41.0            # Chat interface

# ── Utilities ──
pydantic>=2.0                # Data validation
python-multipart>=0.0.9      # File upload handling
websockets>=14.0             # WebSocket protocol
httpx>=0.27.0                # Async HTTP client (for Ollama calls)
```

---

## 11. Deployment Strategy

### Phase 1: MVP (Localhost — Current)

```
User runs 3 commands:
  1. Install Ollama → ollama serve
  2. Pull models → ollama pull deepseek-r1:14b && ollama pull qwen2.5:7b
  3. Start AURA → docker-compose up

OR without Docker:
  1. pip install -r requirements.txt
  2. python -m server.main    (starts FastAPI on :8000)
  3. streamlit run ui/app.py  (starts UI on :8501)

Result: Open browser → localhost:8501 → Chat with AURA
```

### Phase 2: Desktop App (Downloadable)

```
Package AURA as a native desktop application using Tauri (Rust-based, lightweight):

  ┌─────────────────────────────────────────────┐
  │  AURA Desktop App (Tauri)                    │
  │                                              │
  │  ├── Built-in web view (renders UI)          │
  │  ├── Bundled Python runtime + FastAPI server │
  │  ├── Auto-installs Ollama on first launch    │
  │  ├── Auto-downloads models on first launch   │
  │  ├── System tray icon (always running)       │
  │  └── One-click installer (.exe / .dmg / .deb)│
  └─────────────────────────────────────────────┘

Distribution:
  - GitHub Releases (free download)
  - Project website with download links
  - Package managers (winget, brew, snap)
```

### Phase 3: Hybrid Cloud + Local Engine

```
  YOUR CLOUD (Vercel/Cloudflare — $0-5/month)        USER'S MACHINE
  ┌──────────────────────────────┐    ┌──────────────────────────────────┐
  │ Static website (Next.js)      │    │ AURA Engine (background service)  │
  │ - Landing page                │    │ - Ollama + models                 │
  │ - Web-based chat UI           │───▶│ - FastAPI on localhost:8000       │
  │ - Download page               │    │ - ChromaDB + SQLite              │
  │ - Account management          │    │                                   │
  │                               │    │ The web UI's JavaScript connects  │
  │ Serves ONLY static files.     │    │ directly to localhost:8000.       │
  │ Never sees user messages.     │    │ Messages never reach your cloud.  │
  └──────────────────────────────┘    └──────────────────────────────────┘

  Security measures:
  - CORS: localhost:8000 only accepts requests from your-domain.com
  - Local auth token: generated on install, stored in browser, prevents
    other websites from calling your local API
  - HTTPS on cloud side (Vercel/Cloudflare handle this)
  - localhost traffic is inherently encrypted (never leaves the machine)
```

---

## 12. Hardware Requirements

| Resource | Minimum (7B model only) | Recommended (14B models) |
|---|---|---|
| GPU VRAM | 6 GB | 12-16 GB |
| System RAM | 16 GB | 32 GB |
| Disk Space | 15 GB | 30 GB |
| GPU | RTX 3060 / RX 6700 XT | RTX 3090 / 4070 Ti / RX 7900 |
| CPU | 6 cores | 12+ cores |
| OS | Windows 10+, macOS 12+, Linux | Same |

**CPU-only mode:** AURA works without a GPU (Ollama supports CPU inference). Response speed drops from ~30 tokens/sec to ~5 tokens/sec. Usable but slow.

**Apple Silicon:** M1/M2/M3 Macs run Ollama natively with Metal acceleration. 16GB unified memory handles 14B models well.

---

## 13. Limitations (Being Honest)

| What AURA Can Do | What AURA Cannot Do |
|---|---|
| Give thoughtful, personalized advice | Replace a real therapist, doctor, or lawyer |
| Remember your life context over time | Truly understand emotions (it simulates empathy) |
| Play any conversational role convincingly | Have real experiences or feelings |
| Search the web for current facts | Guarantee 100% accuracy (no AI can) |
| Run fully offline and private | Run heavy models without a decent GPU |
| Help with planning, reasoning, learning | Take actions in the real world (send emails, etc.) |
| Reduce hallucination with verification | Eliminate hallucination entirely |

**AURA is a tool, not a person.** It's the most capable private tool you can have, but it has limits. The accuracy system makes it significantly more reliable than a raw chatbot, but it's not infallible. For critical decisions (medical, legal, financial), always consult a real professional.

---

## 14. Roadmap

### Phase 1 — MVP (Building Now)
- [ ] Project setup, dependencies, Docker
- [ ] Ollama integration (model loading, inference, streaming)
- [ ] FastAPI server with chat endpoint
- [ ] LangGraph agent pipeline (classify → route → generate)
- [ ] Anti-hallucination system prompts
- [ ] Web search tool (DuckDuckGo)
- [ ] Self-verification chain with confidence scoring
- [ ] ChromaDB for RAG retrieval
- [ ] SQLite for conversation storage
- [ ] Role system (pre-built + custom roles)
- [ ] Long-term memory (fact extraction + semantic retrieval)
- [ ] User profile builder
- [ ] Streamlit chat UI with streaming

### Phase 2 — Enhanced
- [ ] Document upload + ingestion (PDF, DOCX, TXT)
- [ ] Image analysis via LLaVA 13B
- [ ] Voice input (Whisper.cpp — local speech-to-text)
- [ ] Voice output (Piper TTS — local text-to-speech)
- [ ] Dual-model cross-checking for critical queries
- [ ] Conversation export (Markdown, PDF)
- [ ] Desktop app packaging (Tauri)

### Phase 3 — Production
- [ ] Next.js frontend (replace Streamlit)
- [ ] Hybrid cloud deployment (static site + local engine)
- [ ] Auto-update system for the local engine
- [ ] Plugin system for custom tools
- [ ] Multi-language support
- [ ] Mobile-responsive PWA
