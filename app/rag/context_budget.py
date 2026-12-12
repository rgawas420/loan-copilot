"""How much document text one Document Chat question may send, in the model's terms.

The admin's "document text per question" (DOC_CHAT_CONTEXT_CHARS) is a ceiling in characters; a model's limit is
in tokens and covers everything sent plus the answer. So the text actually sent is the smaller of the setting and
what fits the model: its context window, less the answer's tokens, the instructions, the app's sections, the
conversation and a margin, at a conservative CHARS_PER_TOKEN (figures and tables tokenise worse than prose).

Windows below are the providers' published context sizes (tokens, input + output) as of 2026-10; an unknown
model gets DEFAULT_WINDOW. DOC_CHAT_MODEL_WINDOWS in .env ("model=tokens,model=tokens") overrides or adds.
A provider can still refuse a request that fits (Groq's tokens-per-minute limit): the answer then retries with
what fits the smaller of the primary and fallback models, and only then with the best passages of
doc_chat_search.BUDGET_CHARS. A larger setting never bypasses the plan's allowance, which the API applies first."""
import os
from dataclasses import dataclass
from typing import Optional

CHARS_PER_TOKEN = 3.0            # conservative for statements and tables (prose is ~4)
MARGIN_TOKENS = 2000
DEFAULT_WINDOW = 32_000
INPUT_CAPS = {"gpt-5": 272_000, "gpt-6": 272_000}  # input capped below window − answer (gpt-5: 400k = 272k in + 128k out;
#   gpt-6 assumed no smaller than gpt-5 until OpenAI says otherwise; DOC_CHAT_MODEL_WINDOWS overrides the window)
WINDOWS = [                      # (model name prefix, context window in tokens); the longest matching prefix wins
    ("gpt-5", 400_000), ("gpt-6", 400_000), ("gpt-4.1", 1_047_576), ("gpt-4o", 128_000), ("o3", 200_000), ("o4-mini", 200_000),
    ("openai/gpt-oss", 131_072), ("llama-3.3-70b", 131_072), ("llama-3.1-8b", 131_072),
    ("meta-llama/llama-4", 131_072), ("qwen/qwen3", 131_072), ("moonshotai/kimi-k2", 131_072),
]


def _windows():
    extra = []
    for part in (os.environ.get("DOC_CHAT_MODEL_WINDOWS") or "").split(","):
        name, _, n = part.partition("=")
        if name.strip() and n.strip().isdigit():
            extra.append((name.strip(), int(n)))
    return extra + WINDOWS


def window(model: Optional[str]) -> int:
    m = (model or "").lower()
    best = max(((len(p), n) for p, n in _windows() if m.startswith(p.lower())), default=None)
    return best[1] if best else DEFAULT_WINDOW


def tokens(chars: int) -> int:
    return int(chars / CHARS_PER_TOKEN) + 1


def input_cap(model: Optional[str]) -> Optional[int]:
    m = (model or "").lower()
    best = max(((len(p), n) for p, n in INPUT_CAPS.items() if m.startswith(p)), default=None)
    return best[1] if best else None


def fits(model: Optional[str], answer_tokens: int, other_chars: int) -> int:
    """Characters of document text that fit the model beside the answer, the other text and the margin."""
    room = window(model) - answer_tokens
    cap = input_cap(model)
    room = min(room, cap) if cap else room
    room -= tokens(other_chars) + MARGIN_TOKENS
    return max(0, int(room * CHARS_PER_TOKEN))


@dataclass
class Budget:
    setting: int                     # the admin's ceiling (or the plan's smaller one), characters
    chars: int                       # what this question may send
    model: str
    window: int
    limited_by: str                  # "setting" or "model"
    fallback_model: str = ""
    fallback_chars: int = 0          # what fits both models: the retry when a provider refuses the request

    def meta(self) -> dict:
        return {"setting": self.setting, "chars": self.chars, "est_tokens": tokens(self.chars), "model": self.model,
                "window": self.window, "limited_by": self.limited_by, "fallback_model": self.fallback_model,
                "fallback_chars": self.fallback_chars}


def plan(setting: int, answer_tokens: int, other_chars: int) -> Budget:
    """The budget for one answer on the configured models (the "rag" kind)."""
    from app.rag import llm
    model = llm.model_for("rag", llm.provider())
    fb = llm.fallback_provider()
    fb_model = llm.model_for("rag", fb) if fb else ""
    fit = fits(model, answer_tokens, other_chars)
    chars = min(setting, fit)
    both = min(fit, fits(fb_model, answer_tokens, other_chars)) if fb_model else fit
    return Budget(setting, chars, model, window(model), "setting" if setting <= fit else "model", fb_model,
                  min(setting, both))
