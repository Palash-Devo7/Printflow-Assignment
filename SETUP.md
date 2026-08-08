# Reviewer Setup Guide

Quick-start instructions for evaluating the PrintFlow Onboarding Assistant.

---

## Prerequisites

| Requirement | Minimum version |
|---|---|
| Python | 3.9+ |
| pip | ships with Python |
| A free API key | Groq is easiest — free tier at console.groq.com |

---

## 1. Install dependencies

```bash
pip install -r requirements.txt
```

The first run also downloads the `all-MiniLM-L6-v2` sentence-transformers model (~90 MB). This is cached automatically after the first download.

---

## 2. Set your API key

```bash
cp .env.example .env
```

Open `.env` and uncomment **one** line for your provider:

```env
GROQ_API_KEY=gsk_your_key_here
```

Supported providers (set exactly one key):

| Provider | Environment variable |
|---|---|
| **Groq** (recommended, free tier) | `GROQ_API_KEY` |
| OpenAI | `OPENAI_API_KEY` |
| Anthropic Claude | `ANTHROPIC_API_KEY` |
| Google Gemini | `GOOGLE_API_KEY` |
| Nvidia NIM | `NVIDIA_API_KEY` |
| OpenRouter | `OPENROUTER_API_KEY` |

The assistant auto-detects which provider to use from whichever key is present. No other config is needed.

---

## 3. Run the CLI assistant

```bash
python starter/solution.py
```

Type your question at the `You:` prompt. Type `exit` or `quit` to stop.

---

## 4. Run the web UI

```bash
python starter/server.py
```

Open **http://localhost:8000** in your browser. Wait for the status bar to disappear (signals the embedding model and vector store are ready — usually under 10 seconds).

---

## 5. Run the eval harness

```bash
python starter/eval.py
```

Runs 5 rubric questions automatically, prints each answer, and reports a score out of 30 points. Expect ~5–15 seconds total depending on your provider's latency.

---

## Project layout

```
rag-onboarding-assistant-task/
├── app/                    # Core package (RAG pipeline)
│   ├── config.py           # Provider detection, LLM factory, fallback chain
│   ├── ingestion.py        # Document loading + ChromaDB indexing
│   ├── assistant.py        # Agent with 3-layer fallback, streaming, memory
│   ├── tools.py            # LangChain @tool: check_tier_feature
│   └── guardrails.py       # Input validation (injection, off-topic, sanity)
├── data/                   # Source documents (Markdown)
│   ├── products.md
│   ├── onboarding_faq.md
│   └── policies.md
├── starter/
│   ├── solution.py         # CLI entry point  → python starter/solution.py
│   ├── server.py           # FastAPI web UI   → python starter/server.py
│   └── eval.py             # Eval harness     → python starter/eval.py
├── .env.example            # Key template (safe to commit)
├── .env                    # Your real keys   (gitignored — never committed)
├── requirements.txt
├── README.md               # Design rationale
└── TASK.md                 # Original assignment spec
```

---

## Troubleshooting

**Port 8000 already in use**
```bash
# Find and kill the occupying process:
# Windows:
netstat -ano | findstr :8000
taskkill /PID <pid> /F

# macOS/Linux:
lsof -ti:8000 | xargs kill -9
```

**`ModuleNotFoundError` on startup**
Make sure you run the scripts from the project root, not from inside `starter/`:
```bash
# Correct:
python starter/server.py

# Wrong:
cd starter && python server.py
```

**Groq rate limit errors**
The system includes a 3-layer fallback across three Groq models (`llama-3.3-70b-versatile` → `llama-3.1-8b-instant` → `gemma2-9b-it`), each on a separate TPM pool. If all three are throttled simultaneously, wait ~60 seconds and try again, or switch to a different provider.

**Embedding model download is slow**
The `all-MiniLM-L6-v2` model (~90 MB) downloads once to `~/.cache/huggingface/`. Subsequent starts use the cached version.
