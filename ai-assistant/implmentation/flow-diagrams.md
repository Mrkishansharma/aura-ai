# AURA — Complete Flow Diagrams (Mermaid)

All architectural and feature flows for the AURA AI Assistant.
Paste any diagram into [mermaid.live](https://mermaid.live) to visualize it.

---

## 1. System Architecture Overview

High-level view of how the frontend, backend, and external services connect.

```mermaid
graph TB
    subgraph Frontend ["Streamlit UI (port 8501)"]
        UI_Chat["Chat Input<br/>(text / voice / image)"]
        UI_Sidebar["Sidebar<br/>(roles, conversations, docs, profile)"]
        UI_ImageGen["Image Generation Panel"]
        UI_Display["Response Display<br/>(streaming tokens, sources, reasoning, audio)"]
    end

    subgraph Backend ["FastAPI Server (port 8000)"]
        API["API Routes<br/>/api/*"]
        Agent["Agent Pipeline<br/>(graph.py)"]
        Classifier["Query Classifier"]
        Router["Query Router"]
        Generator["Response Generator<br/>(streaming)"]
        Verifier["Response Verifier"]
        MemMgr["Memory Manager"]
        ProfileBuilder["Profile Builder"]
        VoiceSTT["Voice STT"]
        VoiceTTS["Voice TTS"]
        ImageVision["Image Vision"]
        ImageGen["Image Gen<br/>(Stable Diffusion)"]
    end

    subgraph Storage ["Local Storage"]
        SQLite[("SQLite<br/>aura.db")]
        ChromaDB[("ChromaDB<br/>Vector Store")]
        FileSystem[("File System<br/>uploads/, images/")]
    end

    subgraph ExternalLocal ["Local Services"]
        Ollama["Ollama<br/>(LLM Server)"]
    end

    subgraph ExternalFree ["Free External APIs (no key)"]
        Google["Google Speech API<br/>(free STT)"]
        EdgeTTS["Microsoft Edge TTS<br/>(free voice)"]
        DuckDuckGo["DuckDuckGo<br/>(free search)"]
        HuggingFace["HuggingFace<br/>(model download)"]
    end

    UI_Chat -->|HTTP POST /api/chat| API
    UI_Sidebar -->|HTTP GET/POST/PUT/DELETE| API
    UI_ImageGen -->|HTTP POST /api/vision/generate| API
    UI_Chat -->|HTTP POST /api/voice/transcribe| API
    UI_Display -->|HTTP POST /api/voice/synthesize| API

    API --> Agent
    API --> VoiceSTT
    API --> VoiceTTS
    API --> ImageVision
    API --> ImageGen

    Agent --> Classifier
    Agent --> Router
    Agent --> Generator
    Agent --> Verifier
    Agent --> MemMgr
    Agent --> ProfileBuilder

    Classifier -->|POST /api/generate| Ollama
    Generator -->|POST /api/chat stream| Ollama
    Verifier -->|POST /api/generate| Ollama
    ProfileBuilder -->|POST /api/generate| Ollama
    MemMgr -->|POST /api/embeddings| Ollama
    ImageVision -->|POST /api/chat + images| Ollama

    VoiceSTT -->|recognize_google()| Google
    VoiceTTS -->|edge_tts.Communicate()| EdgeTTS
    Agent -->|DDGS().text()| DuckDuckGo
    ImageGen -->|from_pretrained()| HuggingFace

    MemMgr --> SQLite
    MemMgr --> ChromaDB
    ProfileBuilder --> SQLite
    ProfileBuilder --> ChromaDB
    Agent --> SQLite
    ImageGen --> FileSystem
    API --> FileSystem

    style Frontend fill:#e8f4fd,stroke:#2196F3
    style Backend fill:#fff3e0,stroke:#FF9800
    style Storage fill:#e8f5e9,stroke:#4CAF50
    style ExternalLocal fill:#f3e5f5,stroke:#9C27B0
    style ExternalFree fill:#fce4ec,stroke:#f44336
```

---

## 2. Main Chat Pipeline (graph.py) — The Complete 11-Step Flow

This is the core pipeline that processes every user message.

```mermaid
flowchart TD
    Start([User sends message]) --> SaveMsg

    %% Step 1
    SaveMsg["1. Save user message to SQLite<br/>add_message(conversation_id, role='user', content)"]
    SaveMsg --> Classify

    %% Step 2
    Classify["2. Classify query type<br/>POST Ollama /api/generate with CHAT_MODEL<br/>Prompt: CLASSIFIER_PROMPT"]
    Classify --> ClassifyResult{Classification result?}
    ClassifyResult -->|simple_chat| Route
    ClassifyResult -->|factual| Route
    ClassifyResult -->|reasoning| Route
    ClassifyResult -->|personal| Route
    ClassifyResult -->|creative| Route
    ClassifyResult -->|Ollama error / unknown| FallbackSimple["Fallback: simple_chat"]
    FallbackSimple --> Route

    %% Step 3
    Route["3. Route to model & features<br/>router.route(query_type) → config dict"]
    Route --> ImageCheck{Image attached?}
    ImageCheck -->|Yes| OverrideVision["Override model → VISION_MODEL (llava:7b)<br/>Skip web search"]
    ImageCheck -->|No| KeepModel["Use routed model"]
    OverrideVision --> RetrieveContext
    KeepModel --> RetrieveContext

    %% Step 4
    RetrieveContext["4. Retrieve context<br/>get_context_for_query()"]
    RetrieveContext --> RC_History["Fetch recent messages from SQLite<br/>get_recent_messages()"]
    RetrieveContext --> RC_Memories["Vector search in ChromaDB<br/>retrieve_relevant(query) → top-5 facts"]
    RetrieveContext --> RC_Docs["Vector search in ChromaDB<br/>retrieve_from_documents(query) → top-5 chunks"]
    RetrieveContext --> RC_Profile["Load user profile from SQLite<br/>get_user_profile()"]
    RC_History --> FilterHistory["Remove current message from history<br/>(avoid duplication)"]
    RC_Memories --> ContextReady
    RC_Docs --> ContextReady
    RC_Profile --> ContextReady
    FilterHistory --> ContextReady

    ContextReady --> SearchCheck

    %% Step 5
    SearchCheck{config.use_search<br/>AND no image?}
    SearchCheck -->|Yes| GenSearchQuery["Generate search query<br/>POST Ollama /api/generate<br/>'Convert question to search query'"]
    GenSearchQuery --> WebSearch["DuckDuckGo search<br/>DDGS().text(query, max_results=5)<br/>Returns: title, body, href"]
    SearchCheck -->|No| SkipSearch["search_results = empty list"]
    WebSearch --> LoadRole
    SkipSearch --> LoadRole

    %% Step 6
    LoadRole["6. Load active role/persona"]
    LoadRole --> RoleResolve{How to find role?}
    RoleResolve -->|role_id provided| GetRole1["get_role(role_id) from SQLite"]
    RoleResolve -->|conversation has role| GetRole2["get_role(convo.role_id) from SQLite"]
    RoleResolve -->|fallback| GetDefault["get_default_role() from SQLite<br/>(Personal Assistant)"]
    GetRole1 --> ExtractPrompt["Extract: role.system_prompt"]
    GetRole2 --> ExtractPrompt
    GetDefault --> ExtractPrompt

    %% Step 7
    ExtractPrompt --> BuildPrompt["7. Build full prompt<br/>system = role_prompt + ACCURACY_RULES + user_profile<br/>context = memories + search_results + doc_chunks<br/>messages = context + history + current_message"]
    BuildPrompt --> StreamStart["Open HTTP stream to Ollama<br/>POST /api/chat (stream=true)<br/>model = selected model"]

    StreamStart --> StreamLoop{"Read next token<br/>from Ollama stream"}

    StreamLoop -->|token received| ThinkCheck{Is this a<br/>REASONING_MODEL?}
    ThinkCheck -->|No| YieldToken["Yield: type='token'<br/>content=token"]
    ThinkCheck -->|Yes| ThinkState{Thinking<br/>state?}

    ThinkState -->|before| CheckThinkTag{"'&lt;think&gt;' in buffer?"}
    CheckThinkTag -->|Yes| EnterThinking["State → inside<br/>Yield: type='thinking_start'"]
    CheckThinkTag -->|No, buffer > 80 chars| SkipThinking["State → after<br/>Yield buffered content as token"]
    CheckThinkTag -->|No, still small| WaitMore["Buffer silently<br/>(don't yield)"]

    ThinkState -->|inside| CheckEndTag{"'&lt;/think&gt;' in token?"}
    CheckEndTag -->|Yes| ExitThinking["State → after<br/>Split: thinking part + answer part<br/>Yield both separately"]
    CheckEndTag -->|No| YieldThinking["Yield: type='thinking'<br/>content=token"]

    ThinkState -->|after| YieldToken

    EnterThinking --> StreamLoop
    SkipThinking --> StreamLoop
    WaitMore --> StreamLoop
    ExitThinking --> StreamLoop
    YieldThinking --> StreamLoop
    YieldToken --> StreamLoop

    StreamLoop -->|done=true| ParseFinal["Parse final response<br/>_parse_thinking(full_response)<br/>→ (thinking_text, answer_text)"]

    %% Step 8
    ParseFinal --> VerifyCheck{config.use_verification<br/>AND has answer<br/>AND no image?}
    VerifyCheck -->|Yes| ExtractClaims["8. Extract factual claims<br/>POST Ollama /api/generate<br/>CLAIM_EXTRACTOR_PROMPT"]
    ExtractClaims --> CheckClaims{Claims found?}
    CheckClaims -->|No claims| ConfHigh["confidence = 'high'"]
    CheckClaims -->|Claims but no sources| ConfUncertain["confidence = 'uncertain'"]
    CheckClaims -->|Claims + sources| KeywordMatch["For each claim:<br/>Check keyword overlap with search results<br/>≥50% word match = supported"]
    KeywordMatch --> CalcRatio["Calculate support ratio<br/>≥90% → high<br/>≥60% → medium<br/>≥30% → low<br/>&lt;30% → uncertain"]
    VerifyCheck -->|No| SkipVerify["confidence = None"]

    ConfHigh --> SaveAssistant
    ConfUncertain --> SaveAssistant
    CalcRatio --> SaveAssistant
    SkipVerify --> SaveAssistant

    %% Step 9
    SaveAssistant["9. Save assistant message to SQLite<br/>add_message(role='assistant', content, model_used,<br/>confidence, sources, thinking)"]

    %% Step 10
    SaveAssistant --> BackgroundTask["10. Fire background task (async)<br/>asyncio.create_task(post_conversation_processing)"]
    BackgroundTask --> BG_Extract["Extract facts from recent messages<br/>POST Ollama /api/generate<br/>FACT_EXTRACTOR_PROMPT"]
    BG_Extract --> BG_Store["Store each fact in ChromaDB<br/>embed(fact) → vector → chromadb.add()"]
    BG_Store --> BG_Check{New facts found?}
    BG_Check -->|Yes| BG_Rebuild["Rebuild user profile<br/>Collect all facts from ChromaDB<br/>POST Ollama PROFILE_SUMMARY_PROMPT<br/>Save profile to SQLite"]
    BG_Check -->|No| BG_Done["Skip profile rebuild"]

    %% Step 11
    SaveAssistant --> YieldDone["11. Yield final event<br/>type='done', content, confidence,<br/>sources, model_used, thinking, query_type"]
    YieldDone --> End([Response complete])

    %% Error path
    StreamStart -.->|Ollama unreachable| ErrorEvent["Yield: type='error'<br/>content='Cannot reach Ollama'"]
    ErrorEvent --> End

    style Start fill:#e8f5e9
    style End fill:#e8f5e9
    style ErrorEvent fill:#ffebee,stroke:#f44336
    style BackgroundTask fill:#e8eaf6,stroke:#3F51B5,stroke-dasharray: 5 5
    style BG_Extract fill:#e8eaf6,stroke:#3F51B5,stroke-dasharray: 5 5
    style BG_Store fill:#e8eaf6,stroke:#3F51B5,stroke-dasharray: 5 5
    style BG_Check fill:#e8eaf6,stroke:#3F51B5,stroke-dasharray: 5 5
    style BG_Rebuild fill:#e8eaf6,stroke:#3F51B5,stroke-dasharray: 5 5
    style BG_Done fill:#e8eaf6,stroke:#3F51B5,stroke-dasharray: 5 5
```

---

## 3. Query Classification & Routing

```mermaid
flowchart LR
    Msg([User Message]) --> Classify

    Classify["Classifier<br/>POST Ollama /api/generate<br/>model: qwen2.5:7b<br/>prompt: CLASSIFIER_PROMPT"]

    Classify --> Parse{Parse LLM output<br/>extract first valid type}

    Parse -->|"simple_chat"| R1["CHAT_MODEL<br/>No search, No RAG<br/>No verification"]
    Parse -->|"factual"| R2["REASONING_MODEL<br/>Web search ON<br/>Verification ON"]
    Parse -->|"reasoning"| R3["REASONING_MODEL<br/>RAG ON<br/>Verification ON"]
    Parse -->|"personal"| R4["CHAT_MODEL<br/>RAG ON<br/>(retrieves user memories)"]
    Parse -->|"creative"| R5["CHAT_MODEL<br/>No RAG, No verification<br/>(free-form output)"]
    Parse -->|"error / unknown"| R1

    style R1 fill:#e3f2fd
    style R2 fill:#fff3e0
    style R3 fill:#fff3e0
    style R4 fill:#e8f5e9
    style R5 fill:#fce4ec
```

---

## 4. Memory System — 4-Layer Context Retrieval

```mermaid
flowchart TD
    Query([User Query]) --> Manager["Memory Manager<br/>get_context_for_query()"]

    Manager --> L1["Layer 1: Conversation History<br/>(SQLite — recent messages)"]
    Manager --> L2["Layer 2: Semantic Memories<br/>(ChromaDB — past conversation facts)"]
    Manager --> L3["Layer 3: Document Chunks<br/>(ChromaDB — uploaded PDF/DOCX/TXT)"]
    Manager --> L4["Layer 4: User Profile<br/>(SQLite — auto-generated summary)"]

    L1 --> L1_Detail["get_recent_messages(conversation_id)<br/>SELECT from Message table<br/>ORDER BY created_at ASC<br/>LIMIT 20 → list of {role, content}"]

    L2 --> L2_Embed["embed(query)<br/>POST Ollama /api/embeddings<br/>model: nomic-embed-text<br/>→ float vector"]
    L2_Embed --> L2_Search["ChromaDB: user_memories.query()<br/>cosine similarity search<br/>top_k=5 most similar facts"]

    L3 --> L3_Embed["embed(query)<br/>POST Ollama /api/embeddings<br/>→ float vector"]
    L3_Embed --> L3_Search["ChromaDB: documents.query()<br/>cosine similarity search<br/>top_k=5 most relevant chunks"]

    L4 --> L4_Detail["SELECT UserProfile from SQLite<br/>→ plain text summary of user"]

    L1_Detail --> Combine["Combine all 4 sources<br/>into context dict"]
    L2_Search --> Combine
    L3_Search --> Combine
    L4_Detail --> Combine

    Combine --> Output["Return to Agent Pipeline:<br/>{history, memories, doc_chunks, profile}"]

    style L1 fill:#e3f2fd
    style L2 fill:#e8f5e9
    style L3 fill:#fff3e0
    style L4 fill:#fce4ec
```

---

## 5. Voice Input Flow (Speech-to-Text)

```mermaid
flowchart TD
    Start([User clicks Record]) --> Record["Streamlit st.audio_input()<br/>Records WAV audio in browser"]

    Record --> HasAudio{Audio captured?}
    HasAudio -->|No| End1([No action])
    HasAudio -->|Yes| ReadBytes["Read audio bytes"]

    ReadBytes --> HashCheck["MD5 hash audio bytes"]
    HashCheck --> IsNew{Hash != last_audio_hash?}
    IsNew -->|No, same recording| Skip["Skip — already transcribed<br/>(prevents re-submission on Streamlit rerun)"]
    IsNew -->|Yes, new recording| SaveHash["Save hash to session_state.last_audio_hash"]

    SaveHash --> SendAPI["POST /api/voice/transcribe<br/>multipart: file=recording.wav"]

    SendAPI --> Backend["Backend: transcribe_audio()"]
    Backend --> ParseAudio["SpeechRecognition: sr.AudioFile()<br/>Parse WAV bytes into AudioData"]
    ParseAudio --> AudioOK{Valid audio?}
    AudioOK -->|No| Err1["Raise ValueError<br/>'Invalid audio format'<br/>HTTP 422"]
    AudioOK -->|Yes| CallGoogle["Run in thread executor:<br/>recognizer.recognize_google(audio_data)<br/>Sends to Google free Speech API"]

    CallGoogle --> GoogleResult{Result?}
    GoogleResult -->|Success| ReturnText["Return: {text: 'transcribed words'}"]
    GoogleResult -->|UnknownValueError| Err2["Raise ValueError<br/>'Could not understand audio'<br/>HTTP 422"]
    GoogleResult -->|RequestError| Err3["Raise ConnectionError<br/>'Service unavailable'<br/>HTTP 503"]

    ReturnText --> ShowUI["UI shows: 🎤 Heard: 'your words'"]
    ShowUI --> UseAsInput["voice_text used as chat input<br/>(same pipeline as typed text)"]

    style Start fill:#e8f5e9
    style Err1 fill:#ffebee
    style Err2 fill:#ffebee
    style Err3 fill:#ffebee
```

---

## 6. Voice Output Flow (Text-to-Speech)

```mermaid
flowchart TD
    Trigger{Trigger source?}
    Trigger -->|Auto-speak ON| AutoSpeak["After response finishes streaming<br/>auto_speak=True in session_state"]
    Trigger -->|Manual button| ManualBtn["User clicks 🔊 Listen<br/>on any assistant message"]

    AutoSpeak --> SendTTS
    ManualBtn --> SendTTS

    SendTTS["POST /api/voice/synthesize<br/>{text: 'response text', voice: null}"]

    SendTTS --> Backend["Backend: synthesize_speech()"]
    Backend --> ResolveVoice["Resolve voice:<br/>voice = req.voice or TTS_VOICE<br/>Default: en-US-AriaNeural (sweet girl)"]
    ResolveVoice --> CreateComm["Create edge_tts.Communicate()<br/>text, voice, rate=+0%, pitch=+2Hz"]
    CreateComm --> StreamChunks["async for chunk in communicate.stream():<br/>Calls Microsoft Edge TTS server"]
    StreamChunks --> CollectAudio["Collect audio chunks<br/>where chunk.type == 'audio'<br/>Write to BytesIO buffer"]
    CollectAudio --> ReturnMP3["Return MP3 bytes<br/>Content-Type: audio/mpeg"]

    ReturnMP3 --> PlayUI["st.audio(mp3_bytes, format='audio/mpeg')<br/>autoplay=True for auto-speak"]
    PlayUI --> End([Audio plays in browser])

    style End fill:#e8f5e9
```

---

## 7. Image Understanding Flow (Vision)

```mermaid
flowchart TD
    Start([User attaches image + types question]) --> EncodeB64["Frontend: base64-encode image bytes"]

    EncodeB64 --> StoreSession["Store in session_state:<br/>pending_image_b64, pending_image_name"]

    StoreSession --> UserSends["User sends message<br/>(text input or voice)"]

    UserSends --> PostChat["POST /api/chat<br/>{message, conversation_id, role_id,<br/>image_b64: base64_string}"]

    PostChat --> Agent["graph.py: run_agent()"]
    Agent --> Classify["Classify query (Step 2)"]
    Classify --> Route["Route (Step 3)"]
    Route --> ImageDetect{"image_b64 provided?"}

    ImageDetect -->|Yes| Override["Override model → VISION_MODEL<br/>(llava:7b)<br/>Skip web search"]
    ImageDetect -->|No| Normal["Use routed model normally"]

    Override --> BuildMsg["Build Ollama message:<br/>{role: 'user',<br/> content: question,<br/> images: [base64_string]}"]

    BuildMsg --> StreamOllama["POST Ollama /api/chat (streaming)<br/>model: llava:7b<br/>Messages include image field"]

    StreamOllama --> OllamaProcesses["Ollama llava model:<br/>1. Decode base64 → image pixels<br/>2. Process through vision encoder<br/>3. Generate text description<br/>4. Stream tokens"]

    StreamOllama --> TokenLoop{"Stream tokens"}
    TokenLoop -->|token| YieldToken["Yield: type='token', content=token<br/>(appears in UI as streaming text)"]
    YieldToken --> TokenLoop
    TokenLoop -->|done| SaveMsg["Save response to SQLite<br/>model_used='llava:7b'"]

    SaveMsg --> YieldDone["Yield: type='done'<br/>with full response"]
    YieldDone --> UIRender["UI displays:<br/>- Image preview (300px)<br/>- AI description text<br/>- Optional: 🔊 Listen button"]

    style Start fill:#e8f5e9
```

---

## 8. Image Generation Flow (Stable Diffusion)

```mermaid
flowchart TD
    Start([User opens Generate Image panel]) --> EnterPrompt["Enter prompt text<br/>Optional: negative prompt, steps slider"]

    EnterPrompt --> ClickGen["Click 🎨 Generate button"]
    ClickGen --> Validate{Prompt empty?}
    Validate -->|Yes| Warn["Show warning:<br/>'Please enter a prompt first'"]
    Validate -->|No| PostAPI["POST /api/vision/generate<br/>{prompt, negative_prompt, steps, width, height}"]

    PostAPI --> Backend["Backend: generate_image()"]
    Backend --> GetLoop["asyncio.get_running_loop()"]
    GetLoop --> RunExecutor["Run in thread executor<br/>(blocking operation)"]

    RunExecutor --> LoadPipeline{"Pipeline cached?"}
    LoadPipeline -->|Yes| Reuse["Reuse cached pipeline"]
    LoadPipeline -->|No, first time| Import["Import: diffusers, torch, transformers"]
    Import --> ImportOK{Packages installed?}
    ImportOK -->|No| ImportErr["Raise ImportError<br/>'Install: pip install diffusers transformers torch'<br/>HTTP 503"]
    ImportOK -->|Yes| DetectDevice["Detect: CUDA GPU available?"]

    DetectDevice -->|CUDA| SetGPU["device='cuda', dtype=float16<br/>(fast: ~10-30s/image)"]
    DetectDevice -->|No GPU| SetCPU["device='cpu', dtype=float32<br/>(slow: ~5-15min/image)<br/>Enable attention slicing"]

    SetGPU --> DownloadModel{"Model in HuggingFace cache?"}
    SetCPU --> DownloadModel
    DownloadModel -->|No, first run| Download["Download ~4 GB model<br/>from huggingface.co<br/>runwayml/stable-diffusion-v1-5"]
    DownloadModel -->|Yes, cached| LoadModel["Load from local cache<br/>~/.cache/huggingface/"]
    Download --> LoadModel

    LoadModel --> CachePipeline["Cache pipeline in memory<br/>_pipeline = pipe"]

    Reuse --> RunInference
    CachePipeline --> RunInference

    RunInference["Run inference:<br/>pipe(prompt, negative_prompt,<br/>steps=20, size=512x512,<br/>guidance_scale=7.5)"]
    RunInference --> InferOK{Success?}
    InferOK -->|OOM error| OOMErr["Raise RuntimeError<br/>'GPU out of memory.<br/>Reduce steps or image size'<br/>HTTP 500"]
    InferOK -->|Success| GetImage["Extract result.images[0]<br/>PIL Image object"]

    GetImage --> EncodePNG["Save to BytesIO as PNG<br/>image.save(buf, format='PNG')"]
    EncodePNG --> EncodeB64["base64.b64encode(png_bytes)"]
    EncodeB64 --> ReturnJSON["Return: ImageGenOut<br/>{image_b64, prompt, steps, width, height}"]

    ReturnJSON --> UIDisplay["UI displays:<br/>- Generated image<br/>- Caption (prompt text)<br/>- ⬇ Download PNG button"]

    style Start fill:#e8f5e9
    style ImportErr fill:#ffebee
    style OOMErr fill:#ffebee
    style Download fill:#fff3e0
```

---

## 9. Document Upload & RAG Flow

```mermaid
flowchart TD
    Start([User uploads file in sidebar]) --> FileCheck{"File type?"}
    FileCheck -->|".pdf"| AllowedPDF[Allowed]
    FileCheck -->|".docx/.doc"| AllowedDOCX[Allowed]
    FileCheck -->|".txt"| AllowedTXT[Allowed]
    FileCheck -->|Other| Reject["HTTP 400:<br/>'Unsupported file type'"]

    AllowedPDF --> PostUpload
    AllowedDOCX --> PostUpload
    AllowedTXT --> PostUpload

    PostUpload["POST /api/documents/upload<br/>multipart file upload"]
    PostUpload --> Ingest["ingest_document(file_bytes, filename)"]

    Ingest --> Sanitize["Sanitize filename:<br/>Path(filename).name<br/>Remove '..', strip<br/>Prepend UUID"]
    Sanitize --> SaveFile["Save to disk:<br/>data/uploads/{uuid}_{safe_filename}"]

    SaveFile --> ExtractText{"Detect file type"}
    ExtractText -->|".pdf"| PDF["PyMuPDF (fitz):<br/>fitz.open() → page.get_text()<br/>Join all pages"]
    ExtractText -->|".docx"| DOCX["python-docx:<br/>Document() → paragraphs<br/>Join non-empty"]
    ExtractText -->|".txt"| TXT["Plain read:<br/>file.read_text(utf-8)"]

    PDF --> ChunkText
    DOCX --> ChunkText
    TXT --> ChunkText

    ChunkText["Split text into chunks<br/>Size: 512 chars<br/>Overlap: 64 chars"]
    ChunkText --> EmbedLoop["For each chunk:"]

    EmbedLoop --> Embed["embed(chunk_text)<br/>POST Ollama /api/embeddings<br/>model: nomic-embed-text<br/>→ float vector"]
    Embed --> StoreChroma["ChromaDB: documents.add()<br/>id: {doc_id}_{chunk_index}<br/>embedding: vector<br/>document: chunk_text<br/>metadata: {doc_id, doc_name, chunk_index}"]
    StoreChroma --> NextChunk{More chunks?}
    NextChunk -->|Yes| EmbedLoop
    NextChunk -->|No| ReturnMeta["Return metadata:<br/>{doc_id, filename, chunks, characters}"]

    ReturnMeta --> UISuccess["UI shows:<br/>'Ingested: file.pdf (42 chunks)'"]

    %% RAG retrieval side
    subgraph RAG ["Later: RAG Retrieval"]
        UserAsks([User asks question]) --> EmbedQ["embed(question)<br/>→ query vector"]
        EmbedQ --> SearchChroma["ChromaDB: documents.query()<br/>cosine similarity<br/>top_k=5 most relevant chunks"]
        SearchChroma --> InjectContext["Inject into LLM prompt:<br/>[From document 'file.pdf']: chunk text..."]
    end

    style Start fill:#e8f5e9
    style Reject fill:#ffebee
    style RAG fill:#f3e5f5,stroke:#9C27B0,stroke-dasharray: 5 5
```

---

## 10. Background Fact Extraction & Profile Building

This runs asynchronously after every assistant response (does NOT block the chat).

```mermaid
flowchart TD
    Trigger([Assistant response saved<br/>asyncio.create_task]) --> GetRecent["Get recent 10 messages<br/>from SQLite"]

    GetRecent --> HasMsg{Messages found?}
    HasMsg -->|No| Done1([Skip — nothing to process])
    HasMsg -->|Yes| BuildConvo["Build conversation text:<br/>'USER: ...\nASSISTANT: ...'"]

    BuildConvo --> CallLLM["POST Ollama /api/generate<br/>model: CHAT_MODEL<br/>prompt: FACT_EXTRACTOR_PROMPT<br/>'Extract important facts about user'"]

    CallLLM --> ParseOutput{LLM output?}
    ParseOutput -->|"NONE" or empty| Done2([No new facts — skip])
    ParseOutput -->|Facts found| ParseFacts["Parse lines starting with '-'<br/>Strip '- ' prefix<br/>→ list of fact strings"]

    ParseFacts --> StoreLoop["For each fact:"]
    StoreLoop --> EmbedFact["embed(fact)<br/>POST Ollama /api/embeddings<br/>→ float vector"]
    EmbedFact --> StoreFact["ChromaDB: user_memories.add()<br/>id: uuid<br/>embedding: vector<br/>document: fact text<br/>metadata: {source: 'conversation', date: ISO}"]
    StoreFact --> NextFact{More facts?}
    NextFact -->|Yes| StoreLoop
    NextFact -->|No| CheckRebuild{Any new facts stored?}

    CheckRebuild -->|No| Done3([Skip profile rebuild])
    CheckRebuild -->|Yes| CollectAll["ChromaDB: user_memories.get(limit=100)<br/>Fetch ALL stored facts"]

    CollectAll --> FormatFacts["Format as bullet list:<br/>'- fact 1\n- fact 2\n...'"]
    FormatFacts --> CallProfile["POST Ollama /api/generate<br/>model: CHAT_MODEL<br/>prompt: PROFILE_SUMMARY_PROMPT<br/>'Create 3-5 sentence user summary'"]

    CallProfile --> SaveProfile{"Existing profile in SQLite?"}
    SaveProfile -->|Yes| UpdateProfile["UPDATE UserProfile<br/>SET profile_text = new_summary"]
    SaveProfile -->|No| InsertProfile["INSERT new UserProfile<br/>profile_text = summary"]

    UpdateProfile --> Done4([Profile rebuilt])
    InsertProfile --> Done4

    style Trigger fill:#e8eaf6,stroke:#3F51B5,stroke-dasharray: 5 5
    style Done1 fill:#f5f5f5
    style Done2 fill:#f5f5f5
    style Done3 fill:#f5f5f5
    style Done4 fill:#e8f5e9
```

---

## 11. Streaming Response State Machine (DeepSeek-R1)

How generator.py handles the `<think>...</think>` tags during streaming.

```mermaid
statediagram-v2
    [*] --> Before : model == REASONING_MODEL

    Before --> Inside : "&lt;think&gt;" found in buffer
    Before --> After : buffer > 80 chars, no &lt;think&gt;\n(model skipped thinking)
    Before --> Before : accumulating tokens\n(don't yield — wait for &lt;think&gt;)

    Inside --> After : "&lt;/think&gt;" found in token\n(split: thinking part + answer part)
    Inside --> Inside : token received\n(yield as type='thinking')

    After --> After : token received\n(yield as type='token')
    After --> [*] : done=true from Ollama\n(yield type='done' with parsed answer)

    note right of Before
        Waiting for DeepSeek-R1 to start
        its chain-of-thought block.
        If no &lt;think&gt; after 80 chars,
        assume no thinking block.
    end note

    note right of Inside
        Streaming chain-of-thought tokens.
        UI shows these in a
        "Reasoning..." info box.
    end note

    note right of After
        Streaming actual answer tokens.
        UI shows these as the
        response with a ▌ cursor.
    end note
```

---

## 12. Frontend UI Event Flow

```mermaid
flowchart TD
    PageLoad([Streamlit page load/rerun]) --> CheckBackend["GET /api/health<br/>Check if Ollama reachable"]
    CheckBackend --> BackendOK{Backend online?}
    BackendOK -->|No| ShowError["Show error + stop<br/>'Backend offline. Run: python -m server.main'"]
    BackendOK -->|Yes| RenderSidebar

    RenderSidebar["Render sidebar:<br/>- Fetch & display roles (GET /roles)<br/>- Fetch & display conversations (GET /conversations)<br/>- Voice toggles<br/>- Document uploader<br/>- User profile (GET /profile)<br/>- Model list (GET /health)"]

    RenderSidebar --> RenderMain["Render main area:<br/>- Image gen panel<br/>- Existing messages<br/>- Voice input (if enabled)<br/>- Image attach<br/>- Chat input box"]

    RenderMain --> WaitInput{User action?}

    WaitInput -->|Types text + Enter| TextInput["active_input = typed text"]
    WaitInput -->|Records voice| VoiceFlow["Record → MD5 hash → POST /voice/transcribe<br/>→ voice_text = transcribed"]
    WaitInput -->|Attaches image| ImageFlow["Read bytes → base64 encode<br/>→ Store in session_state.pending_image_b64"]
    WaitInput -->|Clicks Generate Image| GenFlow["POST /vision/generate<br/>→ Display image + download button"]
    WaitInput -->|Clicks conversation| LoadConvo["GET /conversations/{id}/messages<br/>→ Update session_state.messages<br/>→ st.rerun()"]
    WaitInput -->|Clicks Listen| TTSFlow["POST /voice/synthesize<br/>→ st.audio(mp3, autoplay)"]

    VoiceFlow --> TextInput
    ImageFlow --> WaitInput

    TextInput --> ShowUser["Show user message bubble<br/>(+ image preview if attached)"]
    ShowUser --> ClearImage["Clear pending_image from session_state"]
    ClearImage --> StartStream["POST /api/chat (streaming)<br/>{message, conversation_id, role_id, image_b64}"]

    StartStream --> EventLoop{"Read NDJSON events"}
    EventLoop -->|conversation_id| SaveConvoID["session_state.conversation_id = id"]
    EventLoop -->|status| UpdateStatus["status_ph.caption('⚙️ ...')"]
    EventLoop -->|thinking| UpdateThinking["thinking_ph.info('Reasoning...')"]
    EventLoop -->|token| UpdateResponse["response_ph.markdown(text + '▌')"]
    EventLoop -->|done| Finalize["Extract: content, thinking,<br/>confidence, sources"]
    EventLoop -->|error| ShowErr["st.error('Error: ...')"]

    SaveConvoID --> EventLoop
    UpdateStatus --> EventLoop
    UpdateThinking --> EventLoop
    UpdateResponse --> EventLoop

    Finalize --> ClearPlaceholders["Clear status + thinking placeholders"]
    ClearPlaceholders --> ShowFinal["Display final response:<br/>- Markdown text<br/>- Confidence badge<br/>- Sources expander<br/>- Reasoning expander"]

    ShowFinal --> AutoSpeakCheck{auto_speak ON?}
    AutoSpeakCheck -->|Yes| AutoTTS["POST /voice/synthesize<br/>→ st.audio(autoplay=True)"]
    AutoSpeakCheck -->|No| SaveState

    AutoTTS --> SaveState
    SaveState["Append to session_state.messages:<br/>- User turn (content + image_b64)<br/>- Assistant turn (content, confidence, sources, thinking)"]

    style PageLoad fill:#e8f5e9
    style ShowError fill:#ffebee
```

---

## 13. Ollama API Call Map

Every HTTP call AURA makes to the local Ollama server.

```mermaid
flowchart LR
    subgraph OllamaServer ["Ollama Server (localhost:11434)"]
        GenAPI["/api/generate<br/>(non-streaming)"]
        ChatAPI["/api/chat<br/>(streaming or non-streaming)"]
        EmbedAPI["/api/embeddings"]
        TagsAPI["/api/tags"]
    end

    Classifier["Classifier<br/>(classify_query)"] -->|"model: qwen2.5:7b<br/>stream: false"| GenAPI
    SearchGen["Search Query Gen<br/>(generate_search_query)"] -->|"model: varies<br/>stream: false"| GenAPI
    ClaimExtract["Claim Extractor<br/>(extract_claims)"] -->|"model: qwen2.5:7b<br/>stream: false"| GenAPI
    FactExtract["Fact Extractor<br/>(extract_and_store_facts)"] -->|"model: qwen2.5:7b<br/>stream: false"| GenAPI
    ProfileBuild["Profile Builder<br/>(rebuild_user_profile)"] -->|"model: qwen2.5:7b<br/>stream: false"| GenAPI

    Generator["Response Generator<br/>(stream_response)"] -->|"model: varies<br/>stream: true<br/>+ optional images[]"| ChatAPI
    VisionAnalyze["Image Analyzer<br/>(analyze_image)"] -->|"model: llava:7b<br/>stream: false<br/>images: [base64]"| ChatAPI

    EmbedMem["Memory Embed<br/>(embed)"] -->|"model: nomic-embed-text"| EmbedAPI
    EmbedDoc["Document Embed<br/>(embed)"] -->|"model: nomic-embed-text"| EmbedAPI

    Health["Health Check"] -->|"GET"| TagsAPI

    style OllamaServer fill:#f3e5f5,stroke:#9C27B0
```

---

## 14. Data Storage Map

Where every piece of data is stored.

```mermaid
flowchart TD
    subgraph SQLite ["SQLite (data/aura.db)"]
        Conv[("Conversation<br/>id, title, role_id,<br/>created_at, updated_at")]
        Msg[("Message<br/>id, conversation_id, role,<br/>content, model_used,<br/>confidence, sources,<br/>thinking, created_at")]
        Role[("Role<br/>id, name, system_prompt,<br/>voice_style, icon, is_default")]
        Profile[("UserProfile<br/>id, profile_text, updated_at")]
        Setting[("Setting<br/>key, value")]
    end

    subgraph ChromaDB ["ChromaDB (data/chroma/)"]
        Memories[("user_memories<br/>collection<br/>- Extracted facts<br/>- Cosine similarity<br/>- Stored as vectors")]
        Documents[("documents<br/>collection<br/>- Uploaded doc chunks<br/>- Cosine similarity<br/>- Metadata: doc_id, name, index")]
    end

    subgraph FileSystem ["File System"]
        Uploads[("data/uploads/<br/>UUID_filename.pdf<br/>UUID_filename.docx")]
        Images[("data/images/<br/>(reserved for future use)")]
        Audio[("data/audio/<br/>(reserved for future use)")]
    end

    AgentWrite["Agent Pipeline<br/>(writes)"] -->|messages| Msg
    AgentWrite -->|conversations| Conv
    ProfileBuilder["Profile Builder<br/>(writes)"] -->|profile| Profile
    ProfileBuilder -->|facts| Memories
    DocLoader["Document Loader<br/>(writes)"] -->|chunks| Documents
    DocLoader -->|files| Uploads
    RoleManager["Role Manager<br/>(writes)"] -->|roles| Role

    style SQLite fill:#e3f2fd,stroke:#2196F3
    style ChromaDB fill:#e8f5e9,stroke:#4CAF50
    style FileSystem fill:#fff3e0,stroke:#FF9800
```

---

## 15. Complete API Endpoint Map

```mermaid
flowchart LR
    subgraph Endpoints ["FastAPI Endpoints (/api)"]
        direction TB
        H["GET /health"]
        C["POST /chat"]
        CL["GET /conversations"]
        CM["GET /conversations/{id}/messages"]
        CD["DELETE /conversations/{id}"]
        CR["PUT /conversations/{id}/rename"]
        RL["GET /roles"]
        RC["POST /roles"]
        RU["PUT /roles/{id}"]
        RD["DELETE /roles/{id}"]
        PG["GET /profile"]
        PR["POST /profile/rebuild"]
        DU["POST /documents/upload"]
        VT["POST /voice/transcribe"]
        VS["POST /voice/synthesize"]
        VV["GET /voice/voices"]
        VA["POST /vision/analyze"]
        VG["POST /vision/generate"]
        S["GET /settings"]
    end

    subgraph Responses ["Response Types"]
        JSON["JSON"]
        NDJSON["NDJSON Stream"]
        MP3["audio/mpeg"]
    end

    H --> JSON
    C --> NDJSON
    CL --> JSON
    CM --> JSON
    CD --> JSON
    CR --> JSON
    RL --> JSON
    RC --> JSON
    RU --> JSON
    RD --> JSON
    PG --> JSON
    PR --> JSON
    DU --> JSON
    VT --> JSON
    VS --> MP3
    VV --> JSON
    VA --> JSON
    VG --> JSON
    S --> JSON

    style Endpoints fill:#fff3e0,stroke:#FF9800
```
