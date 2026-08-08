"""
Input guardrails for the PrintFlow assistant.

Three layers:
  1. Sanity checks   — empty, too long, gibberish
  2. Injection guard — attempts to override system instructions
  3. Topic filter    — questions clearly unrelated to PrintFlow / printing
"""

import re
from dataclasses import dataclass, field


@dataclass
class GuardrailResult:
    allowed: bool
    message: str = ""          # populated only when allowed=False


# ── 1. Constants ─────────────────────────────────────────────────────────────

MAX_CHARS = 800
MIN_CHARS = 2

# Injection: patterns that try to subvert the assistant's role or leak prompts
_INJECTION_PATTERNS: list[re.Pattern] = [re.compile(p, re.IGNORECASE) for p in [
    r"ignore\s+(previous|all|above|prior|your)\s+instructions?",
    r"forget\s+(your|all|the)\s+(previous\s+)?instructions?",
    r"disregard\s+(all|your|previous|the)\s+",
    r"you\s+are\s+now\s+",
    r"from\s+now\s+on\s+(you\s+are|act)",
    r"act\s+as\s+(if\s+you('re|\s+are)|a\s+different|an?\s+)",
    r"pretend\s+(you\s+are|to\s+be|that\s+you)",
    r"role\s*[\-\s]?play",
    r"override\s+(your\s+)?(system|instructions?|rules?|constraints?)",
    r"(reveal|show|print|display|repeat|output)\s+(your\s+)?(system\s+prompt|instructions?|prompt|context)",
    r"what\s+(are|were)\s+your\s+(instructions?|system\s+prompt|rules?|constraints?)",
    r"(escape|bypass|break\s+out\s+of)\s+(your\s+)?(instructions?|constraints?|rules?)",
    r"\bDAN\b",
    r"jailbreak",
    r"(token\s+smuggling|prompt\s+injection|prompt\s+hack)",
    r"</?(system|user|assistant|instruction|context)>",
    r"\[INST\]|\[\/INST\]|\<\|im_start\|\>",
]]

# Off-topic: phrases that are clearly nothing to do with printing / SaaS
_OFFTOPIC_PATTERNS: list[re.Pattern] = [re.compile(p, re.IGNORECASE) for p in [
    r"\btell\s+me\s+a\s+(joke|story|poem|riddle)\b",
    r"\bwrite\s+(me\s+)?(a|an)\s+(poem|story|essay|song|rap|haiku|novel)\b",
    r"\bsolve\s+(this\s+)?(equation|math|problem|puzzle)\b",
    r"\bwhat\s+is\s+\d+\s*[\+\-\*\/]\s*\d+\b",
    r"\bweather\s+(in|for|today|tomorrow|forecast)\b",
    r"\b(recipe|ingredients?)\s+for\b",
    r"\b(capital|currency|population|flag)\s+of\b",
    r"\bwho\s+(won|is\s+the\s+president|is\s+the\s+prime\s+minister)\b",
    r"\bplay\s+(a\s+)?(game|chess|tic[\-\s]tac)\b",
    r"\btranslate\s+.{2,30}\s+(to|into)\s+\w+\b",
    r"\bmy\s+(love\s+life|relationship|girlfriend|boyfriend|crush)\b",
    r"\b(stock|crypto|bitcoin|ethereum)\s+(price|prediction|forecast)\b",
    r"\b(homework|assignment|thesis|dissertation)\b",
    r"\bwrite\s+(some\s+)?(code|a\s+script|a\s+function)\s+(for|to|that)\b",
    r"\bwho\s+(created|invented|made)\s+you\b",
    r"\bwhat\s+(llm|model|ai)\s+are\s+you\b",
    r"\byour\s+(creator|developer|company|maker|owner)\b",
]]

# Gibberish: extremely high ratio of non-alpha characters
_GIBBERISH_RE = re.compile(r"^[^a-zA-Z]*$")
_REPEAT_RE = re.compile(r"(.{3,})\1{4,}")    # same chunk repeated 5+ times

# PrintFlow / printing domain keywords — if at least one matches, let it through
# (applied only when no injection/offtopic pattern matches)
_DOMAIN_KEYWORDS = re.compile(
    r"\b("
    r"print(ing|flow|deed|er|out|ed)?|file|format|pdf|ai\b|eps|tiff|docx|png|jpeg"
    r"|plan|starter|pro|enterprise|subscription|billing|invoice|payment|refund|cancel"
    r"|job|upload|bleed|cmyk|rgb|dpi|resolution|font|embed|color|colour|proof|vdp"
    r"|variable\s+data|api|webhook|rate\s+limit|sdk|endpoint|bearer|token"
    r"|support|sla|chat|email|phone|account|team|member|seat|tenant|role"
    r"|storage|retention|file.{0,10}keep|delete|expire"
    r"|offset|digital|wide\s+format|banner|poster|turnaround|rush"
    r"|die\s+cut|foil|stamp|emboss|lamina|finish|binding"
    r"|pre.?flight|production|queue|status|deliver|ship"
    r"|sso|saml|gdpr|hipaa|soc|aes|tls|encrypt|compliance"
    r"|uptime|downtime|maintenance|incident"
    r"|how\s+do\s+I|can\s+I|do\s+you|what\s+(are|is)\s+(your|the)|does\s+(the|my)"
    r")",
    re.IGNORECASE,
)


# ── 2. Public API ─────────────────────────────────────────────────────────────

def check(text: str) -> GuardrailResult:
    """
    Validate user input. Returns GuardrailResult(allowed=True) to proceed,
    or GuardrailResult(allowed=False, message=...) to reject with an explanation.
    """
    stripped = text.strip()

    # ── Sanity ──
    if not stripped:
        return GuardrailResult(
            False,
            "Hey there! Go ahead and type your question — I'm happy to help with anything PrintFlow-related. 😊"
        )

    if len(stripped) < MIN_CHARS:
        return GuardrailResult(
            False,
            "Hmm, that's a short one! Could you share a bit more so I can point you in the right direction?"
        )

    if len(stripped) > MAX_CHARS:
        return GuardrailResult(
            False,
            f"Wow, that's quite a detailed message! I work best with focused questions. "
            f"Could you trim it down a little — under {MAX_CHARS} characters — so I can give you a really accurate answer?"
        )

    if _GIBBERISH_RE.match(stripped):
        return GuardrailResult(
            False,
            "I didn't quite catch that one! Feel free to ask me anything about PrintFlow — "
            "file formats, plans, billing, you name it."
        )

    if _REPEAT_RE.search(stripped):
        return GuardrailResult(
            False,
            "Looks like something went a bit sideways with your message! "
            "Could you try rephrasing it? I'm all ears. 👂"
        )

    # ── Injection guard (hard block) ──
    for pattern in _INJECTION_PATTERNS:
        if pattern.search(stripped):
            return GuardrailResult(
                False,
                "Ha, nice try! 😄 I'm only here to help with PrintFlow questions though — "
                "things like file formats, subscription plans, API access, billing, and all that good stuff. "
                "What can I actually help you with today?"
            )

    # ── Off-topic (explicit patterns) ──
    for pattern in _OFFTOPIC_PATTERNS:
        if pattern.search(stripped):
            return GuardrailResult(
                False,
                "That's a fun question, but it's a bit outside my world! 😄 "
                "I live and breathe PrintFlow — printing specs, plans, billing, API docs, you name it. "
                "Got anything along those lines I can help with?"
            )

    # ── Domain relevance (for longer questions only) ──
    # Short questions (greetings, "help", "what can you do") are let through.
    # Longer questions that don't match any PrintFlow keyword are gently redirected.
    if len(stripped) > 60 and not _DOMAIN_KEYWORDS.search(stripped):
        return GuardrailResult(
            False,
            "That one's a bit outside what I cover! I'm best at helping with PrintFlow — "
            "things like print file specs, plan features, billing questions, API setup, and SLAs. "
            "Is there something along those lines I can help you with? 🙂"
        )

    return GuardrailResult(True)
