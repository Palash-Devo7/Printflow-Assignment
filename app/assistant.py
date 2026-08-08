"""
RAG agent with tool use, streaming, multi-turn memory, and 3-layer provider fallback.
Uses the LangChain 1.x create_agent API (LangGraph-backed).
"""

from typing import AsyncIterator, Callable
from langchain.agents import create_agent
from langchain_core.messages import HumanMessage, AIMessage, BaseMessage
from langchain_core.language_models import BaseChatModel
from langchain_core.vectorstores import VectorStoreRetriever

from .tools import check_tier_feature

SYSTEM_PROMPT = """\
You are PrintFlow's onboarding assistant. Answer customer questions using ONLY
the documentation context that will be included in each user message.

Rules:
- Base every answer strictly on the provided context. Do not invent facts.
- If the context does not contain enough information, say so honestly.
- When a question involves plan tiers or feature availability, call the
  check_tier_feature tool — do not guess from memory.
- Be concise and friendly.
"""


def format_docs(docs: list) -> str:
    return "\n\n---\n\n".join(
        f"[{doc.metadata.get('source', 'doc')}]\n{doc.page_content}"
        for doc in docs
    )


def extract_text(chunk) -> str:
    """Pull plain text out of an AIMessageChunk regardless of provider format."""
    content = chunk.content
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(
            block.get("text", "")
            for block in content
            if isinstance(block, dict) and block.get("type") == "text"
        )
    return ""


def _is_rate_limit(exc: Exception) -> bool:
    msg = str(exc).lower()
    return any(kw in msg for kw in [
        "rate_limit", "rate limit", "429", "too many requests",
        "quota", "capacity exceeded", "overloaded",
    ])


def _make_agent(llm: BaseChatModel):
    return create_agent(model=llm, tools=[check_tier_feature], system_prompt=SYSTEM_PROMPT)


def _augment(question: str, docs: list) -> str:
    return f"Documentation context:\n{format_docs(docs)}\n\nQuestion: {question}"


# ---------------------------------------------------------------------------
# CLI assistant  (streaming to stdout, 3-layer fallback)
# ---------------------------------------------------------------------------

def build_assistant(
    retriever: VectorStoreRetriever,
    llm_chain: list[tuple[str, BaseChatModel]],
    streaming: bool = True,
) -> Callable[[str], str]:
    """
    Returns an async `ask(question) -> answer` callable for the CLI.
    Tries each (label, llm) pair in llm_chain on failure.
    """
    agents = [(label, _make_agent(llm)) for label, llm in llm_chain]
    chat_history: list[BaseMessage] = []

    async def ask(question: str) -> str:
        docs = retriever.invoke(question)
        messages = chat_history + [HumanMessage(content=_augment(question, docs))]

        if streaming:
            answer = await _cli_stream(agents, messages)
        else:
            answer = await _cli_invoke(agents, messages)

        chat_history.append(HumanMessage(content=question))
        chat_history.append(AIMessage(content=answer))
        return answer

    return ask


async def _cli_stream(agents, messages: list) -> str:
    full = ""
    for i, (label, agent) in enumerate(agents):
        try:
            print("Assistant: ", end="", flush=True)
            layer = ""
            async for event in agent.astream_events({"messages": messages}, version="v2"):
                if event["event"] == "on_chat_model_stream":
                    text = extract_text(event["data"]["chunk"])
                    if text:
                        print(text, end="", flush=True)
                        layer += text
            print()
            return layer
        except Exception as exc:
            print(f"\n[{label} failed: {exc}]", flush=True)
            if i < len(agents) - 1:
                next_label = agents[i + 1][0]
                print(f"[Switching to {next_label}...]", flush=True)
            else:
                return f"⚠️ All providers failed. Last error: {exc}"
    return full


async def _cli_invoke(agents, messages: list) -> str:
    for i, (label, agent) in enumerate(agents):
        try:
            result = await agent.ainvoke({"messages": messages})
            return result["messages"][-1].content
        except Exception as exc:
            if i < len(agents) - 1:
                continue
            return f"⚠️ All providers failed. Last error: {exc}"
    return ""


# ---------------------------------------------------------------------------
# Server assistant  (SSE token generator, 3-layer fallback)
# ---------------------------------------------------------------------------

def build_server_assistant(
    retriever: VectorStoreRetriever,
    llm_chain: list[tuple[str, BaseChatModel]],
) -> tuple[Callable[[str], AsyncIterator[str]], Callable[[], None]]:
    """
    Returns (stream_answer, reset_history).

    stream_answer(question) yields text tokens via SSE.
    On failure it transparently retries with the next layer.
    reset_history() clears conversation memory without touching the index.
    """
    agents = [(label, _make_agent(llm)) for label, llm in llm_chain]
    chat_history: list[BaseMessage] = []

    async def stream_answer(question: str) -> AsyncIterator[str]:
        docs = retriever.invoke(question)
        messages = chat_history + [HumanMessage(content=_augment(question, docs))]

        full = ""
        for i, (label, agent) in enumerate(agents):
            layer = ""
            try:
                async for event in agent.astream_events({"messages": messages}, version="v2"):
                    if event["event"] == "on_chat_model_stream":
                        text = extract_text(event["data"]["chunk"])
                        if text:
                            layer += text
                            yield text
                full = layer
                break  # success — stop trying

            except Exception as exc:
                is_rl = _is_rate_limit(exc)
                reason = "rate limit hit" if is_rl else str(exc)[:80]

                if i < len(agents) - 1:
                    next_label = agents[i + 1][0]
                    notice = (
                        f"\n\n> ⚠️ **{label}** unavailable ({reason}). "
                        f"Switching to **{next_label}**...\n\n"
                    )
                    yield notice
                    full += layer + notice
                else:
                    error = f"\n\n⚠️ All providers failed. Last error: {exc}"
                    yield error
                    full += layer + error

        if full:
            chat_history.append(HumanMessage(content=question))
            chat_history.append(AIMessage(content=full))

    def reset_history() -> None:
        chat_history.clear()

    return stream_answer, reset_history
