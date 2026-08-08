"""
Eval harness — automatically runs the 5 rubric test questions and scores answers.

Usage:
  python starter/eval.py

Uses the same provider detection as solution.py (set an API key env var first).
"""

import asyncio
import sys
import time
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

# Allow imports from this directory
sys.path.insert(0, str(Path(__file__).parent.parent))

TEST_CASES = [
    {
        "id": "Q1",
        "description": "Offset printing file formats",
        "question": "What file formats do you accept for offset printing?",
        "must_contain": ["pdf", "ai", "eps", "tiff", "300", "cmyk"],
    },
    {
        "id": "Q2",
        "description": "Starter plan API access",
        "question": "Does the Starter plan include API access?",
        "must_contain": ["no"],
        "must_not_contain": ["yes"],
    },
    {
        "id": "Q3",
        "description": "Starter plan job limit overage",
        "question": "What happens if I exceed my job limit on the Starter plan?",
        "must_contain": ["block", "10", "billing"],
    },
    {
        "id": "Q4",
        "description": "File retention period",
        "question": "How long are my uploaded files retained?",
        "must_contain": ["12 month"],
    },
    {
        "id": "Q5",
        "description": "VDP on Pro plan",
        "question": "Can I use variable data printing on a Pro plan?",
        "must_contain": ["yes", "pro"],
    },
]


def _score_answer(answer: str, case: dict) -> tuple[bool, list[str]]:
    lower = answer.lower()
    missing = [kw for kw in case.get("must_contain", []) if kw not in lower]
    forbidden = [kw for kw in case.get("must_not_contain", []) if kw in lower]
    passed = not missing and not forbidden
    issues = [f"missing: {m}" for m in missing] + [f"should not contain: {f}" for f in forbidden]
    return passed, issues


async def run_eval():
    from app.config import build_llm, build_embeddings, build_fallback_chain
    from app.ingestion import load_and_index_documents
    from app.assistant import build_assistant

    print("=" * 60)
    print("PrintFlow RAG Eval Harness")
    print("=" * 60)

    print("\n[1/2] Indexing documents...")
    embeddings = build_embeddings()
    retriever = load_and_index_documents(embeddings)

    print("[2/2] Building assistant (silent mode)...\n")
    llm_chain = build_fallback_chain()
    ask = build_assistant(retriever, llm_chain, streaming=False)

    results = []
    for case in TEST_CASES:
        print(f"  {case['id']}: {case['description']}")
        print(f"       Q: {case['question']}")

        t0 = time.perf_counter()
        answer = await ask(case["question"])
        elapsed = time.perf_counter() - t0

        passed, issues = _score_answer(answer, case)
        status = "PASS" if passed else "FAIL"
        print(f"       A: {answer[:200]}{'...' if len(answer) > 200 else ''}")
        print(f"       [{status}] ({elapsed:.1f}s)" + (f" — {', '.join(issues)}" if issues else ""))
        print()
        results.append(passed)

    total = sum(results)
    print("=" * 60)
    print(f"Score: {total}/{len(TEST_CASES)} questions passed")

    points = {5: 30, 4: 22, 3: 15, 2: 8, 1: 0, 0: 0}
    print(f"Correctness points (rubric): {points.get(total, 0)}/30")
    print("=" * 60)


if __name__ == "__main__":
    asyncio.run(run_eval())
