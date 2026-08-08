"""
PrintFlow Onboarding Assistant — CLI entry point

Usage:
  python starter/solution.py

Set ONE env var for your LLM provider (see .env.example).
"""

import asyncio
import sys
from pathlib import Path

# Make the project root importable so `app.*` resolves correctly
sys.path.insert(0, str(Path(__file__).parent.parent))

from dotenv import load_dotenv
load_dotenv()

# ---------------------------------------------------------------------------
# STEP 1: Ingest documents
# ---------------------------------------------------------------------------

def load_and_index_documents():
    """Load .md files from data/, chunk, embed, and store in ChromaDB."""
    from app.config import build_embeddings
    from app.ingestion import load_and_index_documents as _ingest
    return _ingest(build_embeddings())


# ---------------------------------------------------------------------------
# STEP 2: Tool  (kept here per task spec — also defined in app/tools.py)
# ---------------------------------------------------------------------------

FEATURE_PLAN_MAP = {
    "api_access":         ["pro", "enterprise"],
    "webhooks":           ["pro", "enterprise"],
    "vdp":                ["pro", "enterprise"],
    "physical_proofs":    ["pro", "enterprise"],
    "rush_turnaround":    ["pro", "enterprise"],
    "sso":                ["enterprise"],
    "custom_die_cutting": ["enterprise"],
    "foil_stamping":      ["enterprise"],
    "net_30_invoicing":   ["enterprise"],
    "unlimited_jobs":     ["enterprise"],
}


def check_tier_feature(feature: str, tier: str) -> bool:
    """
    Return True if the feature is available on the given tier.

    check_tier_feature("api_access", "pro")      -> True
    check_tier_feature("api_access", "starter")  -> False
    check_tier_feature("sso", "enterprise")      -> True
    """
    return tier.lower() in FEATURE_PLAN_MAP.get(feature.lower(), [])


# ---------------------------------------------------------------------------
# STEP 3: Assistant
# ---------------------------------------------------------------------------

def build_assistant(retriever):
    """Build the RAG agent with tool use, streaming, and 3-layer provider fallback."""
    from app.config import build_fallback_chain
    from app.assistant import build_assistant as _build

    llm_chain = build_fallback_chain()
    labels = " → ".join(label for label, _ in llm_chain)
    print(f"  Providers: {labels}")
    return _build(retriever, llm_chain, streaming=True)


# ---------------------------------------------------------------------------
# STEP 4: Chat loop
# ---------------------------------------------------------------------------

async def _chat_loop(ask):
    print("\nPrintFlow Onboarding Assistant")
    print("Type your question or 'exit' to quit.\n")

    while True:
        try:
            user_input = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nGoodbye!")
            break

        if user_input.lower() in ("exit", "quit", "q"):
            print("Goodbye!")
            break

        if not user_input:
            continue

        await ask(user_input)


def main():
    print("Indexing documents...")
    retriever = load_and_index_documents()

    print("Building assistant...")
    ask = build_assistant(retriever)

    asyncio.run(_chat_loop(ask))


if __name__ == "__main__":
    main()
