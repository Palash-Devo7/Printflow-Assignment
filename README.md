# PrintFlow Onboarding Assistant — Design Notes

## Running the assistant

```bash
pip install -r requirements.txt

# Set exactly one API key for the LLM provider you want:
export OPENAI_API_KEY=sk-...          # OpenAI
export ANTHROPIC_API_KEY=sk-ant-...   # Anthropic Claude
export GOOGLE_API_KEY=...             # Google Gemini
export GROQ_API_KEY=...               # Groq
export NVIDIA_API_KEY=...             # Nvidia NIM
export OPENROUTER_API_KEY=...         # OpenRouter

# Optional: override the default model
export LLM_MODEL=gpt-4o

python starter/solution.py
```

To run the automated eval harness:

```bash
python starter/eval.py
```

## Design choices

**Chunking strategy — 500 tokens, 75-token overlap (15%)**
The three source documents are structured as Q&A lists and feature tables. A 500-token window captures one or two complete Q&A pairs, which is the natural unit of information. Smaller chunks (< 200 tokens) risk splitting a question from its answer; larger chunks (> 800 tokens) dilute retrieval precision. I used tiktoken (`cl100k_base`) for token counting so the chunk boundaries are model-aware, not character-count approximations. The 15% overlap prevents answers that straddle a chunk boundary from being lost.

**Embeddings — sentence-transformers/all-MiniLM-L6-v2 (local)**
I chose a local sentence-transformers model over provider-hosted embeddings deliberately: it requires no additional API key, costs nothing per query, and works identically regardless of which LLM provider is chosen. The trade-off is a ~90 MB one-time download and slightly lower embedding quality compared to `text-embedding-3-large`. For this domain (short FAQ answers, exact-ish terminology), MiniLM-L6 is accurate enough.

**Vector store — ChromaDB (local, persisted)**
ChromaDB is zero-infrastructure: no server, no Docker, no hosted account. It persists to `.chroma_db/` and is rebuilt on every startup to guarantee freshness. The index is small (< 50 chunks total), so rebuilding takes under 2 seconds.

**Tool use — LangChain `create_tool_calling_agent`**
`check_tier_feature` is wired as a proper LangChain `@tool`, passed to `create_tool_calling_agent`. The LLM itself decides when to call it (e.g., on plan/feature questions), not Python code. This is visible in the event stream: the agent emits a `tool_calls` response before executing Python, then synthesises a final answer from the tool result.

**Multi-provider support**
The system auto-detects the active provider from whichever API key env var is set. OpenAI-compatible providers (Groq, Nvidia NIM, OpenRouter) reuse `ChatOpenAI` with a custom `base_url`, so no extra SDK is needed.

## Limitations and what I'd improve

- **Embedding quality**: MiniLM-L6 can miss semantic nuance on very technical questions. In production I'd benchmark against `text-embedding-3-small` and switch if recall drops.
- **No cross-session persistence**: conversation history lives in memory and resets on restart. A Redis or SQLite backing store would fix this.
- **Eval is keyword-based**: the harness checks for expected terms, not semantic equivalence. An LLM-as-judge step would catch correct paraphrases that miss the keyword.
- **No re-ranking**: retrieval uses cosine similarity only. A cross-encoder re-ranker (e.g., `ms-marco-MiniLM`) would improve precision on ambiguous queries.
