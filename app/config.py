"""
Provider auto-detection, LLM factory, and 3-layer fallback chain builder.

Supported providers (checked in this priority order):
  OPENROUTER_API_KEY  -> openrouter  (OpenAI-compatible)
  OPENAI_API_KEY      -> openai
  ANTHROPIC_API_KEY   -> anthropic
  GOOGLE_API_KEY      -> gemini
  GROQ_API_KEY        -> groq        (OpenAI-compatible)
  NVIDIA_API_KEY      -> nvidia      (OpenAI-compatible)
  AWS credentials     -> bedrock

Optional:
  LLM_MODEL           -> override the default model for the detected provider

Fallback chain (3 layers):
  - With only GROQ_API_KEY:  3 Groq models with separate rate-limit pools
  - With multiple keys:      one model per provider, up to 3 providers
"""

import os
from langchain_core.language_models import BaseChatModel
from langchain_core.embeddings import Embeddings


PROVIDER_DEFAULTS: dict[str, str] = {
    "openai":      "gpt-4o-mini",
    "anthropic":   "claude-3-5-haiku-20241022",
    "gemini":      "gemini-1.5-flash",
    "groq":        "llama-3.3-70b-versatile",
    "nvidia":      "meta/llama-3.1-8b-instruct",
    "openrouter":  "openai/gpt-4o-mini",
    "bedrock":     "amazon.nova-lite-v1:0",
}

# Groq models used as intra-provider fallback layers (each has its own TPM pool)
GROQ_FALLBACK_MODELS = [
    "llama-3.3-70b-versatile",  # primary — most capable
    "llama-3.1-8b-instant",     # faster, higher TPM limit
    "gemma2-9b-it",             # different family, separate limits
]

_OPENAI_COMPATIBLE = {
    "groq":       ("GROQ_API_KEY",       "https://api.groq.com/openai/v1"),
    "nvidia":     ("NVIDIA_API_KEY",     "https://integrate.api.nvidia.com/v1"),
    "openrouter": ("OPENROUTER_API_KEY", "https://openrouter.ai/api/v1"),
}

_ENV_VAR_PRIORITY = [
    ("OPENROUTER_API_KEY", "openrouter"),
    ("OPENAI_API_KEY",     "openai"),
    ("ANTHROPIC_API_KEY",  "anthropic"),
    ("GOOGLE_API_KEY",     "gemini"),
    ("GROQ_API_KEY",       "groq"),
    ("NVIDIA_API_KEY",     "nvidia"),
]


def detect_provider() -> str:
    for env_var, provider in _ENV_VAR_PRIORITY:
        if os.environ.get(env_var):
            return provider
    try:
        import boto3
        boto3.client("sts", region_name="us-east-1").get_caller_identity()
        return "bedrock"
    except Exception:
        pass
    raise EnvironmentError(
        "No API key found. Set one of: OPENAI_API_KEY, ANTHROPIC_API_KEY, "
        "GOOGLE_API_KEY, GROQ_API_KEY, NVIDIA_API_KEY, OPENROUTER_API_KEY, "
        "or configure AWS credentials for Bedrock."
    )


def build_llm(provider: str | None = None, model: str | None = None) -> BaseChatModel:
    provider = provider or detect_provider()
    model = model or os.environ.get("LLM_MODEL") or PROVIDER_DEFAULTS[provider]

    if provider == "openai":
        from langchain_openai import ChatOpenAI
        return ChatOpenAI(model=model)

    if provider == "anthropic":
        from langchain_anthropic import ChatAnthropic
        return ChatAnthropic(model=model)

    if provider == "gemini":
        from langchain_google_genai import ChatGoogleGenerativeAI
        return ChatGoogleGenerativeAI(model=model)

    if provider in _OPENAI_COMPATIBLE:
        from langchain_openai import ChatOpenAI
        env_var, base_url = _OPENAI_COMPATIBLE[provider]
        return ChatOpenAI(
            model=model,
            api_key=os.environ[env_var],
            base_url=base_url,
        )

    if provider == "bedrock":
        from langchain_aws import ChatBedrock
        return ChatBedrock(model_id=model)

    raise ValueError(f"Unknown provider: {provider!r}")


def build_fallback_chain() -> list[tuple[str, BaseChatModel]]:
    """
    Build a prioritized list of (label, llm) pairs for the 3-layer fallback system.

    Strategy:
    - Iterate all configured providers in priority order.
    - For Groq, expand into 3 models (separate TPM pools = separate rate limits).
    - For other providers, one entry each.
    - Cap at 3 total layers.

    With only GROQ_API_KEY set:
      [('Groq · llama-3.3-70b-versatile', ...), ('Groq · llama-3.1-8b-instant', ...),
       ('Groq · gemma2-9b-it', ...)]

    With GROQ_API_KEY + OPENAI_API_KEY:
      [('Groq · llama-3.3-70b-versatile', ...), ('OpenAI · gpt-4o-mini', ...),
       ('Groq · llama-3.1-8b-instant', ...)]
    """
    chain: list[tuple[str, BaseChatModel]] = []
    groq_models_iter = iter(GROQ_FALLBACK_MODELS)

    def _add_groq_layer():
        model = next(groq_models_iter, None)
        if model:
            chain.append((f"Groq · {model}", build_llm("groq", model)))

    # First pass: primary model for each configured provider
    for env_var, provider in _ENV_VAR_PRIORITY:
        if not os.environ.get(env_var):
            continue
        if provider == "groq":
            _add_groq_layer()
        else:
            model = PROVIDER_DEFAULTS[provider]
            label = f"{provider.title()} · {model}"
            chain.append((label, build_llm(provider, model)))
        if len(chain) >= 3:
            break

    # Fill remaining slots with extra Groq models (if Groq key is set)
    if os.environ.get("GROQ_API_KEY"):
        while len(chain) < 3:
            model = next(groq_models_iter, None)
            if not model:
                break
            chain.append((f"Groq · {model}", build_llm("groq", model)))

    # Last resort: Bedrock via ambient AWS credentials
    if len(chain) < 3:
        try:
            import boto3
            boto3.client("sts", region_name="us-east-1").get_caller_identity()
            chain.append((f"Bedrock · {PROVIDER_DEFAULTS['bedrock']}", build_llm("bedrock")))
        except Exception:
            pass

    if not chain:
        raise EnvironmentError("No API keys found. Cannot build fallback chain.")

    return chain[:3]


def build_embeddings() -> Embeddings:
    """
    sentence-transformers/all-MiniLM-L6-v2 — free, local, provider-agnostic.
    (~90 MB one-time download on first run.)
    """
    try:
        from langchain_huggingface import HuggingFaceEmbeddings
    except ImportError:
        from langchain_community.embeddings import HuggingFaceEmbeddings  # type: ignore[no-redef]
    return HuggingFaceEmbeddings(model_name="all-MiniLM-L6-v2")
