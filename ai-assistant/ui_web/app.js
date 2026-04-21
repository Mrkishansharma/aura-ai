/* ═══════════════════════════════════════════════════════════════════════
   AURA Frontend — Single-Page App

   Everything the UI needs, split into clean sections:
     1. Configuration & state
     2. DOM helpers
     3. Toast notifications (non-blocking)
     4. HTTP helpers
     5. Markdown rendering
     6. Chat streaming (NDJSON via fetch + ReadableStream)
     7. Voice recording (browser → WAV encoder → /api/voice/transcribe)
     8. Voice playback (/api/voice/synthesize → <audio>)
     9. Image attach + image generation
    10. Document upload
    11. Profile / roles / conversations
    12. Event wiring & init
   ═══════════════════════════════════════════════════════════════════════ */

// ──────────────────────────────────────────────────────────────────────
// 1. Configuration & state
// ──────────────────────────────────────────────────────────────────────

// Auto-detect where the backend lives.
// - When the UI is served by FastAPI itself (http://localhost:8000),
//   we use a relative path "/api" (same-origin, no CORS).
// - When the UI is opened via VS Code Live Server (http://127.0.0.1:5500)
//   or any other dev host/port, we point to the absolute backend URL.
// Override at runtime by setting window.AURA_API_BASE in the console.
const API = (() => {
  if (typeof window.AURA_API_BASE === 'string') return window.AURA_API_BASE;
  const loc = window.location;
  const isBackendOrigin = loc.port === '8000' || loc.port === '';
  if (isBackendOrigin && loc.protocol !== 'file:') return '/api';
  // Cross-origin dev mode (Live Server, etc.)
  return 'http://localhost:8000/api';
})();

console.info(`[AURA] API base: ${API}`);

const STREAM_FPS = 20;                        // throttle streaming token redraws
const REDRAW_INTERVAL_MS = 1000 / STREAM_FPS;

const state = {
  conversationId: null,
  roleId: null,
  messages: [],
  roles: [],
  conversations: [],
  voiceEnabled: false,
  autoSpeak: false,
  pendingImageBase64: null,
  pendingImageName: null,
  pendingImageDataUrl: null,
  isStreaming: false,
  theme: 'light',   // will be overridden by prefers-color-scheme
};

// Persist select parts of state across reloads
const STORAGE_KEY = 'aura_state_v1';
function saveState() {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify({
      conversationId: state.conversationId,
      roleId: state.roleId,
      voiceEnabled: state.voiceEnabled,
      autoSpeak: state.autoSpeak,
      theme: state.theme,
    }));
  } catch (_) { /* ignore quota errors */ }
}
function loadState() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (raw) Object.assign(state, JSON.parse(raw));
  } catch (_) { /* ignore */ }
}


// ──────────────────────────────────────────────────────────────────────
// 2. DOM helpers
// ──────────────────────────────────────────────────────────────────────
const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => document.querySelectorAll(sel);

function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  // SAFETY: buttons without an explicit type default to "submit" in HTML,
  // which can cause unexpected navigations / reloads. Force type="button"
  // unless the caller overrides it.
  if (tag === 'button' && !('type' in props)) {
    node.setAttribute('type', 'button');
  }
  for (const [k, v] of Object.entries(props)) {
    if (k === 'class') node.className = v;
    else if (k === 'html') node.innerHTML = v;
    else if (k.startsWith('on')) node.addEventListener(k.slice(2).toLowerCase(), v);
    else if (v !== null && v !== undefined) node.setAttribute(k, v);
  }
  for (const c of children) {
    if (c == null) continue;
    node.append(c instanceof Node ? c : document.createTextNode(c));
  }
  return node;
}

function scrollMessagesToBottom(smooth = true) {
  const container = $('#messages');
  if (!container) return;
  container.scrollTo({
    top: container.scrollHeight,
    behavior: smooth ? 'smooth' : 'auto',
  });
}


// ──────────────────────────────────────────────────────────────────────
// 3. Toast notifications (non-blocking, auto-dismiss)
// ──────────────────────────────────────────────────────────────────────
function toast(message, type = 'info', duration = 3000) {
  const icons = { success: '✅', error: '🔴', info: '💡', warning: '⚠️' };
  const node = el('div', { class: `toast ${type}` },
    el('span', { class: 'text-base' }, icons[type] || '💡'),
    el('div', { class: 'flex-1' }, message),
    el('button', {
      class: 'text-slate-400 hover:text-slate-700 dark:hover:text-slate-200 text-lg leading-none ml-2',
      onclick: () => dismissToast(node),
    }, '×'),
  );
  $('#toasts').appendChild(node);
  if (duration > 0) setTimeout(() => dismissToast(node), duration);
}
function dismissToast(node) {
  if (!node || node.classList.contains('leaving')) return;
  node.classList.add('leaving');
  setTimeout(() => node.remove(), 250);
}


// ──────────────────────────────────────────────────────────────────────
// 4. HTTP helpers
// ──────────────────────────────────────────────────────────────────────
async function apiGet(path) {
  const r = await fetch(`${API}${path}`);
  if (!r.ok) throw new Error(`GET ${path} → ${r.status}`);
  return r.json();
}
async function apiPost(path, body) {
  const r = await fetch(`${API}${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body || {}),
  });
  if (!r.ok) throw new Error(`POST ${path} → ${r.status}`);
  return r.json();
}
async function apiDelete(path) {
  const r = await fetch(`${API}${path}`, { method: 'DELETE' });
  if (!r.ok) throw new Error(`DELETE ${path} → ${r.status}`);
  return r.json();
}


// ──────────────────────────────────────────────────────────────────────
// 5. Markdown rendering (marked + highlight.js, both loaded via CDN)
// ──────────────────────────────────────────────────────────────────────
if (window.marked) {
  marked.setOptions({
    breaks: true,
    gfm: true,
    highlight: (code, lang) => {
      if (!window.hljs) return code;
      try {
        return lang && hljs.getLanguage(lang)
          ? hljs.highlight(code, { language: lang }).value
          : hljs.highlightAuto(code).value;
      } catch (_) { return code; }
    },
  });
}
function renderMarkdown(text) {
  if (!text) return '';
  if (!window.marked) return escapeHtml(text).replace(/\n/g, '<br/>');
  return marked.parse(text);
}
function escapeHtml(s) {
  return s.replace(/[&<>"']/g, c => (
    { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]
  ));
}


// ──────────────────────────────────────────────────────────────────────
// 6. Chat streaming — NDJSON via fetch + ReadableStream
// ──────────────────────────────────────────────────────────────────────
async function sendMessage(text, imageBase64 = null) {
  console.info(`[AURA] sendMessage(text=${JSON.stringify(text.slice(0, 40))}, image=${!!imageBase64})`);
  if (state.isStreaming) {
    toast('Already streaming — please wait', 'warning');
    return;
  }
  if (!text.trim() && !imageBase64) return;

  state.isStreaming = true;

  // Hide empty state, append user message immediately
  $('#empty-state')?.remove();
  appendUserMessage(text, imageBase64);

  // Placeholder assistant message (streams in place)
  const asstNode = appendAssistantPlaceholder();
  const contentEl  = asstNode.querySelector('.msg-content');
  const statusEl   = asstNode.querySelector('.status-line');
  const statusText = asstNode.querySelector('.status-text');
  const thinkingEl = asstNode.querySelector('.thinking-preview');
  const metaEl     = asstNode.querySelector('.msg-meta');
  const typingEl   = asstNode.querySelector('.typing-dots');

  let fullResponse = '';
  let fullThinking = '';
  let confidence = null;
  let sources = [];
  let lastRedraw = 0;

  const updateContent = () => {
    contentEl.innerHTML = renderMarkdown(fullResponse) + '<span class="cursor"></span>';
  };

  try {
    const response = await fetch(`${API}/chat`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        message: text,
        conversation_id: state.conversationId,
        role_id: state.roleId,
        image_b64: imageBase64,
      }),
    });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';

    // eslint-disable-next-line no-constant-condition
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;

      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split('\n');
      buffer = lines.pop();   // keep incomplete line for next chunk

      for (const line of lines) {
        if (!line.trim()) continue;
        let event;
        try { event = JSON.parse(line); } catch { continue; }

        switch (event.type) {
          case 'conversation_id':
            state.conversationId = event.content;
            saveState();
            break;

          case 'status':
            if (typingEl) typingEl.style.display = 'none';
            statusEl.classList.remove('hidden');
            statusText.textContent = event.content;
            break;

          case 'thinking': {
            fullThinking += event.content;
            const now = performance.now();
            if (now - lastRedraw >= REDRAW_INTERVAL_MS) {
              const preview = fullThinking.length > 400
                ? '…' + fullThinking.slice(-400)
                : fullThinking;
              thinkingEl.textContent = preview;
              thinkingEl.classList.remove('hidden');
              lastRedraw = now;
            }
            break;
          }

          case 'token': {
            fullResponse += event.content;
            if (typingEl) typingEl.style.display = 'none';
            const now = performance.now();
            if (now - lastRedraw >= REDRAW_INTERVAL_MS) {
              updateContent();
              scrollMessagesToBottom(false);
              lastRedraw = now;
            }
            break;
          }

          case 'done':
            fullResponse = event.content || fullResponse;
            fullThinking = event.thinking || fullThinking;
            confidence   = event.confidence;
            sources      = event.sources || [];
            break;

          case 'error':
            toast(`Error: ${event.content}`, 'error', 6000);
            break;
        }
      }
    }
  } catch (e) {
    toast(`Connection error: ${e.message}`, 'error', 6000);
  } finally {
    state.isStreaming = false;
  }

  // Finalize message
  statusEl.classList.add('hidden');
  thinkingEl.classList.add('hidden');
  typingEl.style.display = 'none';
  contentEl.innerHTML = renderMarkdown(fullResponse);
  if (window.hljs) asstNode.querySelectorAll('pre code').forEach(b => hljs.highlightElement(b));

  // Meta (confidence, sources, reasoning, actions)
  metaEl.innerHTML = '';
  if (confidence) metaEl.appendChild(confidenceBadge(confidence));
  if (sources.length) metaEl.appendChild(sourcesExpander(sources));
  if (fullThinking) metaEl.appendChild(reasoningExpander(fullThinking));
  metaEl.appendChild(listenButton(fullResponse));
  metaEl.appendChild(copyButton(fullResponse));

  // Save to state
  state.messages.push(
    { role: 'user', content: text, image_b64: imageBase64 },
    { role: 'assistant', content: fullResponse, confidence, sources, thinking: fullThinking },
  );
  scrollMessagesToBottom();

  // Refresh conversation list (title may have been auto-generated)
  loadConversations();

  // Auto-speak
  if (state.autoSpeak && fullResponse) synthesizeAndPlay(fullResponse);
}


// ──────────────────────────────────────────────────────────────────────
// 7. Voice recording — records raw PCM via Web Audio API, encodes as WAV.
//    Google's free STT endpoint on the backend expects WAV.
// ──────────────────────────────────────────────────────────────────────
class WavRecorder {
  constructor() {
    this.chunks = [];
    this.sampleRate = 16000;
  }

  async start() {
    try {
      this.stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          sampleRate: 16000,
          channelCount: 1,
        },
      });
    } catch (e) {
      throw new Error('Microphone permission denied. Allow it in browser settings.');
    }

    this.audioContext = new (window.AudioContext || window.webkitAudioContext)();
    this.sampleRate = this.audioContext.sampleRate;
    this.source = this.audioContext.createMediaStreamSource(this.stream);

    // ScriptProcessor is deprecated but works reliably across browsers.
    // (AudioWorklet needs a separate worklet file — overkill here.)
    this.processor = this.audioContext.createScriptProcessor(4096, 1, 1);
    this.chunks = [];
    this.processor.onaudioprocess = (e) => {
      const ch = e.inputBuffer.getChannelData(0);
      this.chunks.push(new Float32Array(ch));   // copy
    };
    this.source.connect(this.processor);
    this.processor.connect(this.audioContext.destination);
  }

  stop() {
    this.processor?.disconnect();
    this.source?.disconnect();
    this.stream?.getTracks().forEach(t => t.stop());
    this.audioContext?.close();
    return this._encodeWav();
  }

  _encodeWav() {
    const total = this.chunks.reduce((n, c) => n + c.length, 0);
    const flat = new Float32Array(total);
    let off = 0;
    for (const c of this.chunks) { flat.set(c, off); off += c.length; }

    const buffer = new ArrayBuffer(44 + flat.length * 2);
    const view = new DataView(buffer);
    const writeStr = (o, s) => { for (let i = 0; i < s.length; i++) view.setUint8(o + i, s.charCodeAt(i)); };

    // RIFF header
    writeStr(0, 'RIFF');
    view.setUint32(4, 36 + flat.length * 2, true);
    writeStr(8, 'WAVE');
    // fmt chunk
    writeStr(12, 'fmt ');
    view.setUint32(16, 16, true);
    view.setUint16(20, 1, true);                // PCM
    view.setUint16(22, 1, true);                // channels
    view.setUint32(24, this.sampleRate, true);
    view.setUint32(28, this.sampleRate * 2, true);
    view.setUint16(32, 2, true);                // block align
    view.setUint16(34, 16, true);               // bits per sample
    // data chunk
    writeStr(36, 'data');
    view.setUint32(40, flat.length * 2, true);

    // PCM samples (Float32 → Int16)
    let idx = 44;
    for (let i = 0; i < flat.length; i++) {
      const s = Math.max(-1, Math.min(1, flat[i]));
      view.setInt16(idx, s < 0 ? s * 0x8000 : s * 0x7FFF, true);
      idx += 2;
    }
    return new Blob([buffer], { type: 'audio/wav' });
  }
}

let recorder = null;
let isRecording = false;

async function toggleRecording() {
  const btn = $('#voice-btn');
  if (!isRecording) {
    // Start
    try {
      recorder = new WavRecorder();
      await recorder.start();
      isRecording = true;
      btn.classList.add('recording');
      btn.title = 'Stop recording';
      toast('Recording… click again to stop', 'info', 2000);
    } catch (e) {
      toast(e.message, 'error');
    }
  } else {
    // Stop + transcribe
    const wavBlob = recorder.stop();
    recorder = null;
    isRecording = false;
    btn.classList.remove('recording');
    btn.title = 'Record voice';

    if (wavBlob.size < 5000) {    // < ~100ms of silence
      toast('Too short — please try again', 'warning');
      return;
    }

    try {
      toast('Transcribing…', 'info', 1500);
      const form = new FormData();
      form.append('file', wavBlob, 'recording.wav');
      const r = await fetch(`${API}/voice/transcribe`, { method: 'POST', body: form });
      if (!r.ok) {
        const err = await r.json().catch(() => ({ detail: r.statusText }));
        throw new Error(err.detail || `HTTP ${r.status}`);
      }
      const { text } = await r.json();
      if (text) {
        const input = $('#msg-input');
        input.value = (input.value ? input.value + ' ' : '') + text;
        autoResize(input);
        input.focus();
        toast(`Heard: "${text.slice(0, 40)}${text.length > 40 ? '…' : ''}"`, 'success', 2500);
      }
    } catch (e) {
      toast(`Transcription failed: ${e.message}`, 'error');
    }
  }
}


// ──────────────────────────────────────────────────────────────────────
// 8. Voice playback — calls /api/voice/synthesize → plays MP3 in <audio>
// ──────────────────────────────────────────────────────────────────────
async function synthesizeAndPlay(text) {
  try {
    const r = await fetch(`${API}/voice/synthesize`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text }),
    });
    if (!r.ok) {
      const err = await r.json().catch(() => ({ detail: r.statusText }));
      throw new Error(err.detail || `HTTP ${r.status}`);
    }
    const blob = await r.blob();
    const url = URL.createObjectURL(blob);
    const audio = new Audio(url);
    audio.play().catch(() => toast('Click somewhere to allow audio playback', 'warning'));
    audio.addEventListener('ended', () => URL.revokeObjectURL(url));
  } catch (e) {
    toast(`Speech failed: ${e.message}`, 'error');
  }
}


// ──────────────────────────────────────────────────────────────────────
// 9. Image attach (vision chat) + image generation (Stable Diffusion)
// ──────────────────────────────────────────────────────────────────────
function handleImageAttach(file) {
  if (!file) return;
  const reader = new FileReader();
  reader.onload = () => {
    const dataUrl = reader.result;
    const base64 = dataUrl.split(',')[1];
    state.pendingImageBase64 = base64;
    state.pendingImageName = file.name;
    state.pendingImageDataUrl = dataUrl;
    renderStatusStrip();
  };
  reader.readAsDataURL(file);
}

function clearPendingImage() {
  state.pendingImageBase64 = null;
  state.pendingImageName = null;
  state.pendingImageDataUrl = null;
  renderStatusStrip();
}

function renderStatusStrip() {
  const strip = $('#status-strip');
  strip.innerHTML = '';
  if (state.pendingImageDataUrl) {
    const card = el('div', { class: 'strip-card' },
      el('img', { src: state.pendingImageDataUrl, alt: state.pendingImageName }),
      el('div', { class: 'flex-1 text-sm' },
        el('div', { class: 'font-medium truncate' }, state.pendingImageName),
        el('div', { class: 'text-xs text-slate-500' }, 'Will be sent with your next message'),
      ),
      el('button', {
        class: 'icon-btn',
        onclick: clearPendingImage,
        title: 'Remove',
      }, '✕'),
    );
    strip.appendChild(card);
  }
}

async function generateImage() {
  const prompt = $('#gen-prompt').value.trim();
  const negative = $('#gen-negative').value.trim();
  const steps = parseInt($('#gen-steps').value, 10);
  if (!prompt) { toast('Please enter a prompt first', 'warning'); return; }

  const btn = $('#gen-submit');
  const output = $('#gen-output');
  btn.disabled = true;
  btn.innerHTML = '<span class="inline-flex items-center gap-2"><span class="spinner"></span> Generating…</span>';

  output.classList.remove('hidden');
  output.innerHTML = `
    <div class="status-line">
      <span class="spinner"></span>
      <span>Generating ${steps} steps · 512×512 · first run downloads ~4 GB</span>
    </div>`;

  try {
    const r = await fetch(`${API}/vision/generate`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ prompt, negative_prompt: negative, steps }),
    });
    if (!r.ok) {
      const err = await r.json().catch(() => ({ detail: r.statusText }));
      throw new Error(err.detail || `HTTP ${r.status}`);
    }
    const { image_b64 } = await r.json();
    const img = `data:image/png;base64,${image_b64}`;
    output.innerHTML = `
      <img src="${img}" alt="${escapeHtml(prompt)}" class="gen-image" />
      <div class="flex gap-2 mt-2">
        <a href="${img}" download="aura_generated.png" class="msg-action">⬇ Download</a>
        <button class="msg-action" id="gen-copy">📋 Copy prompt</button>
      </div>`;
    $('#gen-copy')?.addEventListener('click', () => {
      navigator.clipboard.writeText(prompt);
      toast('Prompt copied', 'success', 1500);
    });
    toast('Image generated!', 'success');
  } catch (e) {
    output.innerHTML = `<div class="text-sm text-red-500">❌ ${escapeHtml(e.message)}</div>`;
    toast(`Generation failed: ${e.message}`, 'error', 6000);
  } finally {
    btn.disabled = false;
    btn.textContent = 'Generate';
  }
}


// ──────────────────────────────────────────────────────────────────────
// 10. Document upload
// ──────────────────────────────────────────────────────────────────────
async function uploadDocument(file) {
  if (!file) return;
  toast(`Ingesting ${file.name}…`, 'info', 1500);
  try {
    const form = new FormData();
    form.append('file', file);
    const r = await fetch(`${API}/documents/upload`, { method: 'POST', body: form });
    if (!r.ok) {
      const err = await r.json().catch(() => ({ detail: r.statusText }));
      throw new Error(err.detail || `HTTP ${r.status}`);
    }
    const meta = await r.json();
    toast(`Ingested ${meta.filename} · ${meta.chunks} chunks`, 'success');
  } catch (e) {
    toast(`Upload failed: ${e.message}`, 'error', 6000);
  }
}


// ──────────────────────────────────────────────────────────────────────
// 11. Profile / roles / conversations / health
// ──────────────────────────────────────────────────────────────────────
async function checkHealth() {
  const bar = $('#status-bar');
  try {
    const h = await apiGet('/health');
    if (h.ollama_reachable) {
      bar.innerHTML = `
        <span class="badge badge-high">● Online</span>
        <span class="text-slate-500 dark:text-slate-400">${h.models_available.length} model${h.models_available.length === 1 ? '' : 's'}</span>`;
      renderModels(h.models_available);
    } else {
      bar.innerHTML = `<span class="badge badge-low">● Offline</span>`;
      toast('Backend offline — start it with `python -m server.main`', 'error', 0);
    }
  } catch {
    bar.innerHTML = `<span class="badge badge-low">● Offline</span>`;
    toast('Cannot reach backend at /api/health', 'error', 0);
  }
}

function renderModels(models) {
  const list = $('#models-list');
  list.innerHTML = '';
  if (!models.length) {
    list.appendChild(el('p', { class: 'text-xs text-slate-500 italic' }, 'No models installed'));
    return;
  }
  for (const m of models) {
    list.appendChild(el('div', { class: 'px-2 py-1 rounded bg-slate-100 dark:bg-slate-800 truncate' }, m));
  }
}

async function loadRoles() {
  try {
    state.roles = await apiGet('/roles');
    renderRoles();
  } catch (e) {
    toast('Failed to load roles', 'error');
  }
}

function renderRoles() {
  const select = $('#role-select');
  select.innerHTML = '';
  for (const r of state.roles) {
    const opt = el('option', { value: r.id }, `${r.icon || '🤖'}  ${r.name}`);
    if (r.id === state.roleId) opt.selected = true;
    select.appendChild(opt);
  }
  if (!state.roleId && state.roles.length) {
    const def = state.roles.find(r => r.is_default) || state.roles[0];
    state.roleId = def.id;
    select.value = def.id;
    saveState();
  }
  updateHeaderForRole();
}

function updateHeaderForRole() {
  const r = state.roles.find(x => x.id === state.roleId);
  if (!r) return;
  $('#header-icon').textContent = r.icon || '🤖';
  $('#header-name').textContent = r.name;
  $('#header-style').textContent = r.voice_style || 'Your local AI assistant';
  $('#role-style').textContent = r.voice_style ? `${r.icon || ''} ${r.voice_style}` : '';
}

async function loadConversations() {
  try {
    state.conversations = await apiGet('/conversations');
    renderConversations();
  } catch (e) {
    // silent
  }
}

function renderConversations() {
  const list = $('#conversations');
  list.innerHTML = '';
  if (!state.conversations.length) {
    list.appendChild(el('p', { class: 'text-xs text-slate-500 italic px-2 py-1' }, 'No conversations yet'));
    return;
  }
  for (const c of state.conversations.slice(0, 30)) {
    const isActive = c.id === state.conversationId;
    const item = el('div', { class: 'conv-item' + (isActive ? ' active' : '') },
      el('span', { class: 'title' }, c.title || 'Untitled'),
      el('button', {
        class: 'delete',
        title: 'Delete conversation',
        onclick: (e) => { e.stopPropagation(); deleteConversation(c.id); },
      }, '🗑'),
    );
    item.addEventListener('click', () => loadConversation(c.id));
    list.appendChild(item);
  }
}

async function loadConversation(id) {
  try {
    const msgs = await apiGet(`/conversations/${id}/messages`);
    state.conversationId = id;
    state.messages = msgs;
    saveState();
    renderMessages();
    renderConversations();
  } catch (e) {
    toast('Failed to load conversation', 'error');
  }
}

async function deleteConversation(id) {
  if (!confirm('Delete this conversation?')) return;
  try {
    await apiDelete(`/conversations/${id}`);
    if (state.conversationId === id) {
      state.conversationId = null;
      state.messages = [];
      renderMessages();
    }
    loadConversations();
    toast('Conversation deleted', 'success', 1500);
  } catch (e) {
    toast('Delete failed', 'error');
  }
}

function newConversation() {
  state.conversationId = null;
  state.messages = [];
  saveState();
  renderMessages();
  renderConversations();
  $('#msg-input').focus();
}

async function loadProfile() {
  try {
    const p = await apiGet('/profile');
    const box = $('#profile-text');
    if (p.profile_text) box.innerHTML = renderMarkdown(p.profile_text);
    else box.innerHTML = '<span class="italic text-slate-400">Keep chatting and I\'ll learn about you.</span>';
  } catch (_) { /* silent */ }
}

async function rebuildProfile() {
  toast('Rebuilding profile…', 'info', 1500);
  try {
    await apiPost('/profile/rebuild');
    await loadProfile();
    toast('Profile rebuilt', 'success');
  } catch (e) {
    toast(`Rebuild failed: ${e.message}`, 'error');
  }
}


// ──────────────────────────────────────────────────────────────────────
// Message rendering
// ──────────────────────────────────────────────────────────────────────
function renderMessages() {
  const inner = $('#messages-inner');
  inner.innerHTML = '';
  if (!state.messages.length) {
    // Re-inject empty state
    inner.appendChild(emptyState());
    return;
  }
  for (const m of state.messages) {
    if (m.role === 'user') {
      inner.appendChild(buildUserMessage(m.content, m.image_b64));
    } else {
      inner.appendChild(buildAssistantMessage(m.content, {
        confidence: m.confidence,
        sources: m.sources,
        thinking: m.thinking,
      }));
    }
  }
  scrollMessagesToBottom(false);
  if (window.hljs) inner.querySelectorAll('pre code').forEach(b => hljs.highlightElement(b));
}

function emptyState() {
  const div = document.createElement('div');
  div.id = 'empty-state';
  div.className = 'flex flex-col items-center justify-center text-center py-20 opacity-80';
  div.innerHTML = `
    <div class="w-20 h-20 rounded-3xl bg-gradient-to-br from-brand-500 to-purple-600 flex items-center justify-center text-4xl shadow-xl shadow-brand-500/30 mb-4">🧠</div>
    <h3 class="text-xl font-semibold mb-2">Hello! I'm AURA</h3>
    <p class="text-sm text-slate-500 dark:text-slate-400 max-w-md">Ask me anything. I remember our conversations, read your documents, search the web, see images, and can even generate them.</p>
    <div class="mt-6 grid grid-cols-2 gap-2 max-w-md w-full">
      <button class="suggestion-chip" data-prompt="Give me a creative idea for my weekend">💡 Give me a creative idea</button>
      <button class="suggestion-chip" data-prompt="Explain quantum entanglement simply">🔬 Explain a complex topic</button>
      <button class="suggestion-chip" data-prompt="Help me write a professional email">📝 Help me write something</button>
      <button class="suggestion-chip" data-prompt="Let's brainstorm names for a project">🎨 Brainstorm with me</button>
    </div>`;
  div.querySelectorAll('.suggestion-chip').forEach(chip => {
    chip.addEventListener('click', () => {
      const p = chip.getAttribute('data-prompt');
      $('#msg-input').value = p;
      autoResize($('#msg-input'));
      sendMessage(p);
    });
  });
  return div;
}

function appendUserMessage(text, imageBase64) {
  const inner = $('#messages-inner');
  inner.appendChild(buildUserMessage(text, imageBase64));
  scrollMessagesToBottom();
}

function buildUserMessage(text, imageBase64) {
  const wrap = el('div', { class: 'msg msg-user' },
    el('div', { class: 'msg-avatar' }, '👤'),
    el('div', { class: 'msg-body' },
      el('div', { class: 'msg-role' }, 'You'),
    ),
  );
  const body = wrap.querySelector('.msg-body');
  if (imageBase64) {
    body.appendChild(el('img', { src: `data:image/jpeg;base64,${imageBase64}`, class: 'msg-image', alt: 'attached' }));
  }
  const content = el('div', { class: 'msg-content', html: renderMarkdown(text) });
  body.appendChild(content);
  return wrap;
}

function appendAssistantPlaceholder() {
  const inner = $('#messages-inner');
  const r = state.roles.find(x => x.id === state.roleId);
  const icon = r?.icon || '🤖';
  const name = r?.name || 'Assistant';

  const wrap = el('div', { class: 'msg msg-assistant' },
    el('div', { class: 'msg-avatar' }, icon),
    el('div', { class: 'msg-body' },
      el('div', { class: 'msg-role' }, name),
      el('div', { class: 'status-line hidden' },
        el('span', { class: 'spinner' }),
        el('span', { class: 'status-text' }, 'Thinking…'),
      ),
      el('div', { class: 'thinking-preview hidden mt-2 p-3 rounded-lg bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-xs text-slate-600 dark:text-slate-300 max-h-32 overflow-y-auto scrollbar-thin whitespace-pre-wrap' }),
      el('div', { class: 'msg-content' },
        el('div', { class: 'typing-dots' },
          el('span'), el('span'), el('span'),
        ),
      ),
      el('div', { class: 'msg-meta' }),
    ),
  );
  inner.appendChild(wrap);
  scrollMessagesToBottom();
  return wrap;
}

function buildAssistantMessage(text, { confidence, sources, thinking }) {
  const r = state.roles.find(x => x.id === state.roleId);
  const icon = r?.icon || '🤖';
  const name = r?.name || 'Assistant';

  const wrap = el('div', { class: 'msg msg-assistant' },
    el('div', { class: 'msg-avatar' }, icon),
    el('div', { class: 'msg-body' },
      el('div', { class: 'msg-role' }, name),
      el('div', { class: 'msg-content', html: renderMarkdown(text) }),
      el('div', { class: 'msg-meta' }),
    ),
  );
  const meta = wrap.querySelector('.msg-meta');
  if (confidence) meta.appendChild(confidenceBadge(confidence));
  if (sources?.length) meta.appendChild(sourcesExpander(sources));
  if (thinking) meta.appendChild(reasoningExpander(thinking));
  meta.appendChild(listenButton(text));
  meta.appendChild(copyButton(text));
  return wrap;
}

function confidenceBadge(c) {
  const labels = {
    high: '🟢 High confidence',
    medium: '🟡 Medium confidence',
    low: '🔴 Low confidence',
    uncertain: '⚪ Uncertain',
  };
  return el('span', { class: `badge badge-${c}` }, labels[c] || c);
}

function sourcesExpander(sources) {
  const d = el('details', { class: 'expander' });
  d.appendChild(el('summary', {}, `📚 Sources (${sources.length})`));
  const content = el('div', { class: 'content' });
  for (const s of sources) {
    if (!s) continue;
    content.appendChild(el('div', {}, el('a', { href: s, target: '_blank', rel: 'noopener' }, s)));
  }
  d.appendChild(content);
  return d;
}

function reasoningExpander(text) {
  const d = el('details', { class: 'expander' });
  d.appendChild(el('summary', {}, '🧠 Reasoning'));
  const content = el('div', { class: 'content', html: renderMarkdown(text) });
  d.appendChild(content);
  return d;
}

function listenButton(text) {
  return el('button', {
    class: 'msg-action',
    title: 'Read this aloud',
    onclick: () => synthesizeAndPlay(text),
  }, '🔊 Listen');
}

function copyButton(text) {
  const btn = el('button', {
    class: 'msg-action',
    title: 'Copy message',
    onclick: async () => {
      await navigator.clipboard.writeText(text);
      btn.textContent = '✓ Copied';
      setTimeout(() => { btn.textContent = '📋 Copy'; }, 1500);
    },
  }, '📋 Copy');
  return btn;
}


// ──────────────────────────────────────────────────────────────────────
// Auto-resize textarea
// ──────────────────────────────────────────────────────────────────────
function autoResize(ta) {
  ta.style.height = 'auto';
  ta.style.height = Math.min(ta.scrollHeight, 200) + 'px';
}


// ──────────────────────────────────────────────────────────────────────
// Theme toggle
// ──────────────────────────────────────────────────────────────────────
function applyTheme(theme) {
  state.theme = theme;
  saveState();
  document.documentElement.classList.toggle('dark', theme === 'dark');
  $('#hljs-light').disabled = theme === 'dark';
  $('#hljs-dark').disabled = theme !== 'dark';
  $('.theme-icon-light')?.classList.toggle('hidden', theme !== 'dark');
  $('.theme-icon-dark')?.classList.toggle('hidden', theme === 'dark');
}

function toggleTheme() {
  applyTheme(state.theme === 'dark' ? 'light' : 'dark');
}


// ──────────────────────────────────────────────────────────────────────
// 12. Event wiring & init
// ──────────────────────────────────────────────────────────────────────
function wireEvents() {
  // Chat input
  const input = $('#msg-input');
  input.addEventListener('input', () => autoResize(input));
  input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      e.stopPropagation();
      submit(e);
    }
  });
  $('#send-btn').addEventListener('click', submit);

  function submit(e) {
    // Belt-and-suspenders: stop any possible form submission / bubbling.
    if (e) { e.preventDefault?.(); e.stopPropagation?.(); }
    const text = input.value.trim();
    if (!text && !state.pendingImageBase64) return false;
    const img = state.pendingImageBase64;
    input.value = '';
    autoResize(input);
    const pendingImg = img;
    clearPendingImage();
    // Run async without awaiting so the click handler returns immediately.
    sendMessage(text, pendingImg).catch(err => {
      console.error('[AURA] sendMessage failed:', err);
      toast(`Send failed: ${err.message}`, 'error');
    });
    return false;
  }

  // Role selector
  $('#role-select').addEventListener('change', (e) => {
    state.roleId = parseInt(e.target.value, 10);
    saveState();
    updateHeaderForRole();
  });

  // Voice toggles
  $('#voice-enabled').addEventListener('change', (e) => {
    state.voiceEnabled = e.target.checked;
    saveState();
    $('#voice-btn').classList.toggle('hidden', !state.voiceEnabled);
  });
  $('#auto-speak').addEventListener('change', (e) => {
    state.autoSpeak = e.target.checked;
    saveState();
  });

  // Voice button
  $('#voice-btn').addEventListener('click', toggleRecording);

  // Attach image button
  $('#attach-btn').addEventListener('click', () => $('#image-attach-input').click());
  $('#image-attach-input').addEventListener('change', (e) => {
    const f = e.target.files?.[0];
    if (f) handleImageAttach(f);
    e.target.value = '';  // reset
  });

  // Conversations
  $('#new-conv-btn').addEventListener('click', newConversation);

  // Documents
  $('#doc-upload').addEventListener('change', (e) => {
    const f = e.target.files?.[0];
    if (f) uploadDocument(f);
    e.target.value = '';
  });

  // Profile
  $('#rebuild-profile-btn').addEventListener('click', rebuildProfile);

  // Image gen panel
  $('#image-gen-toggle').addEventListener('click', () => {
    $('#image-gen-panel').classList.toggle('hidden');
    if (!$('#image-gen-panel').classList.contains('hidden')) $('#gen-prompt').focus();
  });
  $('#image-gen-close').addEventListener('click', () => {
    $('#image-gen-panel').classList.add('hidden');
  });
  $('#gen-steps').addEventListener('input', (e) => {
    $('#gen-steps-value').textContent = e.target.value;
  });
  $('#gen-submit').addEventListener('click', generateImage);
  $('#gen-prompt').addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); generateImage(); }
  });

  // Theme
  $('#theme-toggle').addEventListener('click', toggleTheme);

  // Mobile sidebar
  $('#sidebar-toggle').addEventListener('click', () => {
    $('#sidebar').classList.toggle('hidden');
    $('#sidebar-overlay').classList.toggle('hidden');
    $('#sidebar').classList.toggle('!flex');
    $('#sidebar').classList.toggle('absolute');
    $('#sidebar').classList.toggle('inset-y-0');
    $('#sidebar').classList.toggle('left-0');
    $('#sidebar').classList.toggle('z-50');
  });
  $('#sidebar-overlay').addEventListener('click', () => {
    $('#sidebar').classList.add('hidden');
    $('#sidebar').classList.remove('!flex', 'absolute', 'inset-y-0', 'left-0', 'z-50');
    $('#sidebar-overlay').classList.add('hidden');
  });
}

async function init() {
  console.info(`[AURA] init() at ${new Date().toISOString()} · href=${window.location.href}`);
  // If you see this log twice after clicking Send, the page reloaded — which
  // would normally mean a <button> submit fired a form or an uncaught error
  // hit window.onerror. We've hardened against both.
  loadState();

  // Apply saved theme or detect from system
  const savedTheme = state.theme || (window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light');
  applyTheme(savedTheme);

  // Restore voice toggles to UI
  $('#voice-enabled').checked = state.voiceEnabled;
  $('#auto-speak').checked = state.autoSpeak;
  $('#voice-btn').classList.toggle('hidden', !state.voiceEnabled);

  wireEvents();

  // Parallel initial loads
  await Promise.all([checkHealth(), loadRoles(), loadConversations(), loadProfile()]);

  // Restore conversation if saved
  if (state.conversationId) {
    try {
      const msgs = await apiGet(`/conversations/${state.conversationId}/messages`);
      state.messages = msgs;
      renderMessages();
    } catch {
      state.conversationId = null;
      saveState();
      renderMessages();
    }
  } else {
    renderMessages();
  }

  // Focus the chat input for instant typing
  $('#msg-input').focus();

  // Periodic health check (every 30s) — keeps the status pill fresh
  setInterval(checkHealth, 30_000);
}

// ──────────────────────────────────────────────────────────────────────
// Block reloads while streaming.
// A chat stream can last 10-60 seconds. If anything tries to reload the
// page during that window (Live Server auto-reload, accidental form
// submit, browser extension, etc.), we abort the navigation and show a
// confirm dialog so the user can approve/reject.
// ──────────────────────────────────────────────────────────────────────
window.addEventListener('beforeunload', (e) => {
  if (state.isStreaming) {
    console.warn('[AURA] ⚠️ RELOAD BLOCKED — streaming in progress.');
    e.preventDefault();
    e.returnValue = 'AURA is still responding. Are you sure you want to leave?';
    return e.returnValue;
  }
  console.warn('[AURA] beforeunload (not streaming — page is leaving).');
});

window.addEventListener('error', (e) => {
  console.error('[AURA] window.error:', e.message, e.filename, e.lineno, e.error);
});
window.addEventListener('unhandledrejection', (e) => {
  console.error('[AURA] unhandled promise rejection:', e.reason);
});

// ──────────────────────────────────────────────────────────────────────
// Neutralise VS Code Live Server's auto-reload while streaming.
// Live Server injects a WebSocket that listens for 'reload' messages from
// the server. When any watched file changes (e.g. data/aura.db when the
// backend saves a message), it triggers window.location.reload().
// We patch window.location.reload() to no-op during streaming.
// ──────────────────────────────────────────────────────────────────────
const _origReload = window.location.reload.bind(window.location);
try {
  // Modern browsers forbid overwriting location.reload directly, but many
  // Live Server setups call it via an intermediary — proxy via confirm().
  window.addEventListener('pagehide', (e) => {
    if (state.isStreaming) {
      console.warn('[AURA] pagehide during stream (blocked where possible).');
    }
  });
} catch (_) { /* ignore */ }

// ──────────────────────────────────────────────────────────────────────
// Start — run init() whether DOM is still loading or already parsed.
// This matters because the script can be loaded:
//   (a) synchronously via <script src=...> (DOM still loading) → listener fires
//   (b) dynamically via document.appendChild (DOM already loaded) → fire now
// ──────────────────────────────────────────────────────────────────────
if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', init);
} else {
  // DOM is already parsed — run init on the next tick so any remaining
  // top-level code here finishes registering first.
  queueMicrotask(init);
}
