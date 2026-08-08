# Take-Home Assignment: AI Onboarding Assistant

**Role:** AI Engineer  
**Expected time:** 4–5 hours  
**Submission:** GitHub repo link (preferred) or zip of your project folder

---

## Background

PrintFlow is a print-tech SaaS platform. New customers flood support with repetitive onboarding questions — file format requirements, plan features, SLAs — before they can get started. Your task is to build an AI assistant that answers these questions automatically, using only PrintFlow's documentation as its knowledge source.

---

## What to Build

A command-line chatbot that:

1. **Ingests documents** — loads the three markdown files in `data/`, chunks them, embeds them, and stores them in a local vector store.
2. **Answers questions via RAG** — retrieves the most relevant chunks and uses an LLM to generate a grounded answer.
3. **Uses a tool** — the assistant must call at least one tool/function. A `check_tier_feature` stub is in `starter/solution.py`; implement it or replace it with your own.
4. **Runs as a chat loop** — user types questions; typing `exit` ends the session.

---

## Requirements

| # | Requirement | Notes |
|---|---|---|
| R1 | RAG pipeline works end-to-end | Must use embeddings + vector similarity, not keyword search |
| R2 | Answers are grounded in the provided docs | No hallucinated facts |
| R3 | At least one tool/function is called by the LLM | Not just a procedural call in code |
| R4 | Runs from the command line with no setup beyond `pip install` | |
| R5 | `README_SUBMISSION.md` explains your design choices | 200–400 words; note any ambiguous assumptions you made |

---

## Tech Constraints

- **Language:** Python 3.10+
- **LLM API:** OpenAI, Anthropic, or Google Gemini. The grader supplies the key via env var — document which one (`OPENAI_API_KEY` / `ANTHROPIC_API_KEY` / `GOOGLE_API_KEY`).
- **Vector store:** Any local option — ChromaDB, FAISS, LanceDB. No hosted service.
- **Frameworks:** LangChain, LlamaIndex, or direct API calls — your choice.
- Do not commit API keys; use `os.environ`.

---

## Evaluation Criteria

| Area | What we look at |
|---|---|
| Correctness | Does it run? Are answers accurate and grounded? |
| RAG quality | Chunking strategy, embedding choice, retrieval quality |
| Tool use | Is the tool wired as an LLM tool definition, not decoration? |
| Code quality | Readable, structured, no hardcoded secrets |
| Design thinking | Does `README_SUBMISSION.md` show you understand the tradeoffs? |

Bonus (not required): multi-turn memory, streaming output, a simple eval harness.
