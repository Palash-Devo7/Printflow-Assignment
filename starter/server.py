"""
PrintFlow Onboarding Assistant — Web Interface

Usage:
  python starter/server.py
  # then open http://localhost:8000

Same provider detection as solution.py — set one API key env var.
"""

import asyncio
import json
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.responses import HTMLResponse, StreamingResponse
from pydantic import BaseModel

load_dotenv()
sys.path.insert(0, str(Path(__file__).parent.parent))

_stream_answer = None
_reset_history = None
_ready = False
_status_msg = "Initializing..."
_provider_chain: list[str] = []


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _stream_answer, _reset_history, _ready, _status_msg, _provider_chain

    loop = asyncio.get_event_loop()

    def init():
        global _stream_answer, _reset_history, _ready, _status_msg, _provider_chain
        try:
            _status_msg = "Loading embedding model..."
            from app.config import build_embeddings, build_fallback_chain
            from app.ingestion import load_and_index_documents
            from app.assistant import build_server_assistant

            embeddings = build_embeddings()

            _status_msg = "Indexing documents..."
            retriever = load_and_index_documents(embeddings)

            _status_msg = "Building assistant (3-layer fallback)..."
            llm_chain = build_fallback_chain()
            _provider_chain = [label for label, _ in llm_chain]
            _stream_answer, _reset_history = build_server_assistant(retriever, llm_chain)
            _ready = True
            _status_msg = "Ready"
        except Exception as exc:
            _status_msg = f"Error: {exc}"

    await loop.run_in_executor(None, init)
    yield


app = FastAPI(lifespan=lifespan)


# ---------------------------------------------------------------------------
# API endpoints
# ---------------------------------------------------------------------------

@app.get("/status")
async def status():
    return {"ready": _ready, "message": _status_msg, "providers": _provider_chain}


class ChatRequest(BaseModel):
    message: str


@app.post("/chat/stream")
async def chat_stream(req: ChatRequest):
    if not _ready:
        async def not_ready():
            yield f"data: {json.dumps({'error': 'Assistant is still initializing. Please wait.'})}\n\n"
            yield "data: [DONE]\n\n"
        return StreamingResponse(not_ready(), media_type="text/event-stream")

    from app.guardrails import check as guardrail_check
    result = guardrail_check(req.message)
    if not result.allowed:
        async def rejected():
            yield f"data: {json.dumps({'token': result.message})}\n\n"
            yield "data: [DONE]\n\n"
        return StreamingResponse(rejected(), media_type="text/event-stream")

    async def generate():
        try:
            async for token in _stream_answer(req.message):
                yield f"data: {json.dumps({'token': token})}\n\n"
        except Exception as exc:
            yield f"data: {json.dumps({'error': str(exc)})}\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.post("/chat/clear")
async def clear_chat():
    """Reset only the in-memory conversation history — index stays loaded."""
    if _reset_history:
        _reset_history()
    return {"ok": True}


# ---------------------------------------------------------------------------
# Frontend
# ---------------------------------------------------------------------------

HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>PrintFlow Assistant</title>
  <style>
    *, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }

    :root {
      --teal:       #00B5A4;
      --teal-dark:  #009688;
      --teal-light: #E0F7F5;
      --navy:       #1C2536;
      --gray-100:   #F4F6F8;
      --gray-200:   #E8ECF0;
      --gray-400:   #9AA5B4;
      --gray-600:   #637081;
      --white:      #FFFFFF;
      --shadow:     0 2px 12px rgba(0,0,0,.08);
      --radius:     12px;
    }

    body {
      font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
      background: var(--gray-100);
      color: var(--navy);
      height: 100vh;
      display: flex;
      flex-direction: column;
      overflow: hidden;
    }

    /* ── Header ── */
    header {
      background: var(--white);
      border-bottom: 1px solid var(--gray-200);
      padding: 0 24px;
      height: 64px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      flex-shrink: 0;
      box-shadow: var(--shadow);
    }

    .logo { display: flex; align-items: center; gap: 10px; text-decoration: none; }
    .logo-mark {
      width: 36px; height: 36px;
      background: var(--teal);
      border-radius: 8px;
      display: flex; align-items: center; justify-content: center;
      color: white; font-weight: 800; font-size: 18px;
    }
    .logo-text { font-size: 17px; font-weight: 700; color: var(--navy); }
    .logo-text span { color: var(--teal); }

    nav { display: flex; align-items: center; gap: 28px; }
    nav a { font-size: 14px; font-weight: 500; color: var(--gray-600); text-decoration: none; transition: color .2s; }
    nav a:hover { color: var(--teal); }
    .badge {
      background: var(--teal-light); color: var(--teal-dark);
      font-size: 11px; font-weight: 600; padding: 3px 8px;
      border-radius: 99px; letter-spacing: .4px;
    }

    /* ── Status bar ── */
    #status-bar {
      background: var(--teal-light); color: var(--teal-dark);
      font-size: 13px; font-weight: 500;
      text-align: center; padding: 6px 16px; flex-shrink: 0;
      display: flex; align-items: center; justify-content: center; gap: 8px;
      transition: background .3s;
    }
    #status-bar.error { background: #FDECEA; color: #C62828; }
    #status-bar.hidden { display: none; }

    .spinner {
      width: 14px; height: 14px;
      border: 2px solid currentColor; border-top-color: transparent;
      border-radius: 50%; animation: spin .7s linear infinite; flex-shrink: 0;
    }
    @keyframes spin { to { transform: rotate(360deg); } }

    /* ── Layout ── */
    main {
      flex: 1; display: flex; overflow: hidden;
      max-width: 960px; width: 100%; margin: 0 auto;
      padding: 0 16px; gap: 16px;
    }

    /* ── Sidebar ── */
    .sidebar {
      width: 220px; flex-shrink: 0;
      padding: 20px 0; display: flex; flex-direction: column; gap: 6px;
    }
    .sidebar-label {
      font-size: 10px; font-weight: 700; letter-spacing: 1px;
      color: var(--gray-400); text-transform: uppercase;
      margin-bottom: 4px; padding: 0 4px;
    }
    .quick-btn {
      background: var(--white); border: 1px solid var(--gray-200);
      border-radius: 8px; padding: 9px 12px;
      font-size: 12.5px; color: var(--navy); cursor: pointer;
      text-align: left; transition: border-color .2s, box-shadow .2s, opacity .2s;
      line-height: 1.4;
    }
    .quick-btn:hover:not(:disabled) {
      border-color: var(--teal); box-shadow: 0 0 0 3px rgba(0,181,164,.12);
    }
    .quick-btn:disabled { opacity: .4; cursor: not-allowed; }

    .sidebar-divider { height: 1px; background: var(--gray-200); margin: 6px 0; }
    .clear-btn {
      background: none; border: 1px solid var(--gray-200);
      border-radius: 8px; padding: 9px 12px;
      font-size: 12.5px; color: var(--gray-600); cursor: pointer;
      text-align: center; transition: border-color .2s, color .2s, opacity .2s;
    }
    .clear-btn:hover:not(:disabled) { border-color: #C62828; color: #C62828; }
    .clear-btn:disabled { opacity: .4; cursor: not-allowed; }

    /* ── Chat panel ── */
    .chat-panel {
      flex: 1; display: flex; flex-direction: column; min-width: 0; padding: 20px 0;
    }

    #messages {
      flex: 1; overflow-y: auto;
      display: flex; flex-direction: column; gap: 4px;
      padding-right: 4px; scroll-behavior: smooth;
    }
    #messages::-webkit-scrollbar { width: 4px; }
    #messages::-webkit-scrollbar-track { background: transparent; }
    #messages::-webkit-scrollbar-thumb { background: var(--gray-200); border-radius: 4px; }

    /* ── Turn grouping ── */
    .turn-group { display: flex; flex-direction: column; gap: 6px; margin-bottom: 12px; }
    .turn-group + .turn-group { border-top: 1px solid var(--gray-200); padding-top: 12px; }

    /* ── Message rows ── */
    .msg-row { display: flex; gap: 10px; align-items: flex-end; }
    .msg-row.user { flex-direction: row-reverse; }

    .avatar {
      width: 32px; height: 32px; border-radius: 50%; flex-shrink: 0;
      display: flex; align-items: center; justify-content: center;
      font-size: 13px; font-weight: 700;
    }
    .avatar.bot { background: var(--teal); color: white; }
    .avatar.user-av { background: var(--navy); color: white; }

    .bubble {
      max-width: 78%; padding: 12px 16px; border-radius: var(--radius);
      font-size: 14px; line-height: 1.6; box-shadow: var(--shadow);
      white-space: pre-wrap; word-break: break-word;
    }
    .bubble.bot { background: var(--white); color: var(--navy); border-bottom-left-radius: 4px; }
    .bubble.user { background: var(--teal); color: white; border-bottom-right-radius: 4px; }
    .bubble .meta { font-size: 10px; opacity: .5; margin-top: 6px; }

    /* ── Typing dots ── */
    .typing-dots { display: flex; gap: 4px; padding: 4px 0; align-items: center; }
    .typing-dots span {
      width: 7px; height: 7px; background: var(--teal); border-radius: 50%;
      animation: bounce 1.2s infinite;
    }
    .typing-dots span:nth-child(2) { animation-delay: .2s; }
    .typing-dots span:nth-child(3) { animation-delay: .4s; }
    @keyframes bounce { 0%,60%,100% { transform: translateY(0); } 30% { transform: translateY(-6px); } }

    /* ── Cursor ── */
    .cursor {
      display: inline-block; width: 2px; height: 14px;
      background: var(--teal); margin-left: 1px; vertical-align: middle;
      animation: blink .8s infinite;
    }
    @keyframes blink { 0%,100% { opacity: 1; } 50% { opacity: 0; } }

    /* ── Input bar ── */
    .input-area { display: flex; flex-direction: column; flex: 1; gap: 4px; }
    .input-bar {
      display: flex; gap: 10px;
      padding-top: 16px; border-top: 1px solid var(--gray-200); margin-top: 12px;
    }
    #input {
      flex: 1; border: 1.5px solid var(--gray-200); border-radius: 10px;
      padding: 12px 16px; font-size: 14px; font-family: inherit;
      color: var(--navy); background: var(--white); outline: none;
      transition: border-color .2s, box-shadow .2s;
      resize: none; max-height: 120px; line-height: 1.5;
    }
    #input:focus { border-color: var(--teal); box-shadow: 0 0 0 3px rgba(0,181,164,.15); }
    #input::placeholder { color: var(--gray-400); }
    #input:disabled { background: var(--gray-100); }
    #char-count {
      font-size: 11px; color: var(--gray-400); text-align: right;
      padding-right: 4px; transition: color .2s;
    }
    #char-count.warn  { color: #E65100; }
    #char-count.limit { color: #C62828; font-weight: 600; }

    #send-btn {
      background: var(--teal); color: white; border: none; border-radius: 10px;
      width: 48px; height: 48px; font-size: 20px; cursor: pointer;
      display: flex; align-items: center; justify-content: center;
      flex-shrink: 0; align-self: flex-end;
      transition: background .2s, transform .1s;
    }
    #send-btn:hover:not(:disabled) { background: var(--teal-dark); }
    #send-btn:active:not(:disabled) { transform: scale(.95); }
    #send-btn:disabled { opacity: .4; cursor: not-allowed; }

    /* ── Welcome card ── */
    .welcome-card {
      background: var(--white); border: 1px solid var(--gray-200);
      border-radius: var(--radius); padding: 24px; text-align: center;
      box-shadow: var(--shadow); margin-bottom: 8px;
    }
    .welcome-card .icon { font-size: 36px; margin-bottom: 12px; }
    .welcome-card h2 { font-size: 17px; font-weight: 700; margin-bottom: 6px; }
    .welcome-card p { font-size: 13.5px; color: var(--gray-600); line-height: 1.5; }

    @media (max-width: 640px) { .sidebar { display: none; } main { padding: 0 12px; } }
  </style>
</head>
<body>

<header>
  <a class="logo" href="#">
    <div class="logo-mark">P</div>
    <span class="logo-text">Print<span>Flow</span></span>
  </a>
  <nav>
    <span class="badge">AI Assistant</span>
  </nav>
</header>

<div id="status-bar">
  <div class="spinner" id="spinner"></div>
  <span id="status-text">Initializing — loading embedding model...</span>
</div>

<main>
  <aside class="sidebar">
    <div class="sidebar-label">Quick questions</div>
    <button class="quick-btn" onclick="quickAsk(this)" disabled>📄 Offset printing file formats?</button>
    <button class="quick-btn" onclick="quickAsk(this)" disabled>🔑 Starter plan API access?</button>
    <button class="quick-btn" onclick="quickAsk(this)" disabled>⚠️ Starter job limit overage?</button>
    <button class="quick-btn" onclick="quickAsk(this)" disabled>🗂 File retention policy?</button>
    <button class="quick-btn" onclick="quickAsk(this)" disabled>🖨 VDP on Pro plan?</button>
    <button class="quick-btn" onclick="quickAsk(this)" disabled>🎧 Support SLAs by plan?</button>
    <div class="sidebar-divider"></div>
    <button class="clear-btn" id="clear-btn" onclick="clearChat()" disabled>🗑 Clear conversation</button>
  </aside>

  <div class="chat-panel">
    <div id="messages">
      <div class="welcome-card">
        <h2>PrintFlow Onboarding Assistant</h2>
        <p>Ask me anything about PrintFlow — file formats, plans, billing, API access, SLAs, and more. I answer only from our official documentation.</p>
      </div>
    </div>

    <div class="input-bar">
      <div class="input-area">
        <textarea id="input" rows="1" maxlength="300" placeholder="Ask about PrintFlow plans, file formats, billing…" disabled></textarea>
        <div id="char-count">0 / 300</div>
      </div>
      <button id="send-btn" onclick="sendMessage()" disabled>&#9654;</button>
    </div>
  </div>
</main>

<script>
  const statusBar  = document.getElementById('status-bar');
  const statusText = document.getElementById('status-text');
  const spinner    = document.getElementById('spinner');
  const inputEl    = document.getElementById('input');
  const sendBtn    = document.getElementById('send-btn');
  const messages   = document.getElementById('messages');
  const clearBtn   = document.getElementById('clear-btn');
  const quickBtns  = document.querySelectorAll('.quick-btn');

  let busy = false;

  // Quick-button label → full question mapping
  const QUICK_QUESTIONS = {
    '📄 Offset printing file formats?': 'What file formats do you accept for offset printing?',
    '🔑 Starter plan API access?':      'Does the Starter plan include API access?',
    '⚠️ Starter job limit overage?':   'What happens if I exceed my job limit on the Starter plan?',
    '🗂 File retention policy?':        'How long are my uploaded files retained?',
    '🖨 VDP on Pro plan?':             'Can I use variable data printing on a Pro plan?',
    '🎧 Support SLAs by plan?':        'What are the support SLAs for each plan?',
  };

  // ── Readiness polling ──
  async function pollReady() {
    try {
      const r = await fetch('/status');
      const d = await r.json();
      statusText.textContent = d.message;
      if (d.ready) {
        spinner.style.display = 'none';
        statusBar.classList.add('hidden');
        setUiBusy(false);
        inputEl.focus();
        return;
      }
      if (d.message.startsWith('Error')) {
        statusBar.classList.add('error');
        spinner.style.display = 'none';
        return;
      }
    } catch (_) {}
    setTimeout(pollReady, 1500);
  }
  pollReady();

  // ── Enable / disable all interactive controls ──
  function setUiBusy(isBusy) {
    busy = isBusy;
    inputEl.disabled = isBusy;
    sendBtn.disabled = isBusy;
    clearBtn.disabled = isBusy;
    quickBtns.forEach(b => b.disabled = isBusy);
  }

  // ── Auto-resize textarea + character counter ──
  const charCount  = document.getElementById('char-count');
  const MAX_INPUT  = 300;

  inputEl.addEventListener('input', () => {
    inputEl.style.height = 'auto';
    inputEl.style.height = Math.min(inputEl.scrollHeight, 120) + 'px';

    const len = inputEl.value.length;
    charCount.textContent = len + ' / ' + MAX_INPUT;
    charCount.className = len >= MAX_INPUT ? 'limit' : len >= 260 ? 'warn' : '';
    sendBtn.disabled = len === 0 || len > MAX_INPUT;
  });
  inputEl.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); sendMessage(); }
  });

  // ── Helpers ──
  function now() {
    return new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  }
  function scrollDown() { messages.scrollTop = messages.scrollHeight; }
  function escHtml(s) {
    return s.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/\n/g,'<br>');
  }

  // Creates a new turn group and appends user + placeholder bot row
  function appendTurnGroup(userText) {
    const group = document.createElement('div');
    group.className = 'turn-group';

    // User row
    const userRow = document.createElement('div');
    userRow.className = 'msg-row user';
    userRow.innerHTML = `
      <div class="avatar user-av">U</div>
      <div class="bubble user">${escHtml(userText)}<div class="meta">${now()}</div></div>`;
    group.appendChild(userRow);

    // Bot typing row — no shared id, we hold a direct reference
    const botRow = document.createElement('div');
    botRow.className = 'msg-row';
    botRow.innerHTML = `
      <div class="avatar bot">P</div>
      <div class="bubble bot">
        <div class="typing-dots"><span></span><span></span><span></span></div>
      </div>`;
    group.appendChild(botRow);

    messages.appendChild(group);
    scrollDown();
    return botRow;  // caller keeps the reference
  }

  // Replaces typing dots with streaming text; returns {textNode, cursor, bubble}
  function startStreaming(botRow) {
    const bubble = botRow.querySelector('.bubble');
    bubble.innerHTML = '';                     // remove typing dots

    const textNode = document.createTextNode('');
    const cursor   = document.createElement('span');
    cursor.className = 'cursor';
    const meta = document.createElement('div');
    meta.className = 'meta';
    meta.textContent = now();

    bubble.appendChild(textNode);
    bubble.appendChild(cursor);
    bubble.appendChild(meta);
    return { textNode, cursor, bubble };
  }

  // ── Quick buttons ──
  function quickAsk(btn) {
    const question = QUICK_QUESTIONS[btn.textContent.trim()];
    if (!question || busy) return;
    inputEl.value = question;
    sendMessage();
  }

  // ── Send ──
  async function sendMessage() {
    const text = inputEl.value.trim();
    if (!text || busy) return;

    setUiBusy(true);
    inputEl.value = '';
    inputEl.style.height = 'auto';

    // Each turn gets its own group; botRow is a direct DOM reference
    const botRow = appendTurnGroup(text);
    let streamCtx = null;

    try {
      const resp = await fetch('/chat/stream', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message: text }),
      });

      const reader  = resp.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;

        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split('\n');
        buffer = lines.pop();           // keep incomplete line in buffer

        for (const line of lines) {
          if (!line.startsWith('data: ')) continue;
          const raw = line.slice(6).trim();
          if (raw === '[DONE]') break;

          let parsed;
          try { parsed = JSON.parse(raw); } catch { continue; }

          if (parsed.error) {
            if (!streamCtx) streamCtx = startStreaming(botRow);
            streamCtx.textNode.textContent += `⚠️ ${parsed.error}`;
            break;
          }

          if (parsed.token) {
            if (!streamCtx) streamCtx = startStreaming(botRow);
            streamCtx.textNode.textContent += parsed.token;
            scrollDown();
          }
        }
      }
    } catch {
      const bubble = botRow.querySelector('.bubble');
      bubble.textContent = '⚠️ Connection error. Is the server running?';
    }

    // Remove blinking cursor when done
    if (streamCtx && streamCtx.cursor) streamCtx.cursor.remove();

    setUiBusy(false);
    inputEl.focus();
  }

  // ── Clear ──
  async function clearChat() {
    if (busy) return;
    setUiBusy(true);
    statusText.textContent = 'Clearing conversation…';
    statusBar.classList.remove('hidden', 'error');
    spinner.style.display = '';

    try { await fetch('/chat/clear', { method: 'POST' }); } catch (_) {}

    messages.innerHTML = `
      <div class="welcome-card">
        <h2>PrintFlow Onboarding Assistant</h2>
        <p>Ask me anything about PrintFlow — file formats, plans, billing, API access, SLAs, and more. I answer only from our official documentation.</p>
      </div>`;

    spinner.style.display = 'none';
    statusBar.classList.add('hidden');
    setUiBusy(false);
    inputEl.focus();
  }
</script>
</body>
</html>
"""


@app.get("/", response_class=HTMLResponse)
async def index():
    return HTML


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("server:app", host="0.0.0.0", port=8000, reload=False)
