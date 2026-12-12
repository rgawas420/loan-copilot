"""The four states of a customer detail (NATURAL_ANSWERS_PROMPT.md section 3e; audit F2, decision 2).

    not provided   nothing said about it yet                      ask for it when it matters
    confirmed none the partner said there is none ("no EMIs")      stored as "None"; counted as zero only where none
                                                                   means zero (an EMI, a due); never asked again
    unknown        the partner said it is not known                stored as "Unknown"; never counted as zero, never
                   ("CIBIL not known", "pata nahi")                asked again in the same way
    stated         a value the partner gave                        as stated, not verified with documents

Before this, case memory dropped "none", "no" and "nil" the same way as "not provided" (case_memory.absorb / add), so
a later turn could lose a confirmed "none" and ask again. With NATURAL_ANSWERS=off nothing here is used and every
caller behaves exactly as before. Plain code, no model call.
"""
import re
from contextvars import ContextVar
from typing import Dict, List, Optional, Tuple

from app.core.config import get_settings

NONE, UNKNOWN = "None", "Unknown"
NOT_PROVIDED_STATE, NONE_STATE, UNKNOWN_STATE, STATED_STATE = "not provided", "confirmed none", "unknown", "stated"

# details for which "none" is a real answer (and, for the amounts, means zero)
NONE_FIELDS = ("existing_emi", "existing_loans", "outstanding_dues", "card_dues", "co_applicant_income")
ZERO_WHEN_NONE = ("existing_emi", "outstanding_dues", "card_dues", "co_applicant_income")

_NONE_WORDS = re.compile(r"^\s*(none|nil|no|zero|0|not any|no emis?|no loans?|no obligations?|nahi|nahin|nahi aahe|"
                         r"नाही|नहीं|कोई नहीं)\s*\.?\s*$", re.I)
_UNKNOWN_WORDS = (r"unknown|not known|don'?t know|doesn'?t know|do not know|does not know|not sure|no idea|"
                  r"not checked|pata nahi|pata nahin|maahit nahi|mahit nahi|mahiti nahi|माहित नाही|माहिती नाही|"
                  r"पता नहीं|मालूम नहीं")
_UNKNOWN_VALUE = re.compile(rf"^\s*(?:{_UNKNOWN_WORDS})\b", re.I)

# a message saying there is no EMI / loan running ("no existing EMI", "EMI nil", "koi EMI nahi", "emi nahi aahe")
_NO_EMI = re.compile(
    r"\b(?:no|nil|zero|without any|without)\s+(?:other\s+|existing\s+|current\s+|running\s+|ongoing\s+)?"
    r"(?:emis?|loans?|obligations?)\b(?!\s*(?:is|are|of|=|:)?\s*(?:₹|rs\.?|inr)?\s*[1-9])"
    r"|\b(?:existing\s+|current\s+|running\s+)?(?:emis?|obligations?)\s*(?:is|are|=|:|-)?\s*(?:nil|none|zero|0)\b"
    r"|\b(?:koi|kuch)\s+(?:bhi\s+)?(?:emi|loan)\s+nahi\b|\b(?:emi|loan)\s+(?:nahi|nahin|nahi aahe|naahi)\b"
    r"|\bkontahi\s+(?:emi|loan)\s+nahi\b", re.I)

# a message saying a detail is not known: (field, pattern), the field's words before or after the "not known"
_UNKNOWN_FIELDS: List[Tuple[str, str]] = [
    ("cibil", r"cibil|credit score|bureau score|score"),
    ("property_value", r"property value|market value|value of (?:the )?property|valuation"),
    ("existing_emi", r"existing emis?|current emis?|emi amount|emis?"),
    ("monthly_income", r"monthly income|income|salary"),
]
_UNKNOWN_PATTERNS = [(k, re.compile(rf"\b(?:{w})\b[^.?!\n]{{0,25}}?\b(?:{_UNKNOWN_WORDS})"
                                    rf"|\b(?:{_UNKNOWN_WORDS})\b[^.?!\n]{{0,20}}?\b(?:{w})\b", re.I))
                     for k, w in _UNKNOWN_FIELDS]
_ABOUT_POLICY = re.compile(r"\b(?:cut[- ]?off|minimum|min\.?|required|requirement|policy|criteria|which (?:bank|lender)s?)\b",
                           re.I)


# the account an answer is prepared for (set by the chat routes before metering.bind copies the context), for
# NATURAL_ANSWERS=admins: the week-long admin-only step of the rollout (audit decision 8)
_viewer: ContextVar[Optional[dict]] = ContextVar("natural_answers_viewer", default=None)


def set_viewer(user: Optional[dict]) -> None:
    _viewer.set(user)


def is_on() -> bool:
    """NATURAL_ANSWERS: "on" for everyone; "admins" only for an answer an admin asked for; anything else off."""
    mode = (get_settings().natural_answers or "off").strip().lower()
    if mode == "admins":
        user = _viewer.get()
        return bool(user) and user.get("role") == "admin"
    return mode == "on"


def state(key: str, value: Optional[str]) -> str:
    """The state of one detail's value as stored (None, "", "Not provided", "None", "Unknown", or a value)."""
    v = str(value or "").strip()
    if not v or v.lower() == "not provided":
        return NOT_PROVIDED_STATE
    if v == UNKNOWN or _UNKNOWN_VALUE.match(v):
        return UNKNOWN_STATE
    if key in NONE_FIELDS and (v == NONE or _NONE_WORDS.match(v)):
        return NONE_STATE
    return STATED_STATE


def normalise(key: str, value: Optional[str]) -> Optional[str]:
    """The value to store for a detail, or None to store nothing: "None" for a confirmed none of a field where none is
    an answer, "Unknown" for a detail said to be unknown, the value itself when stated. "Not provided", and "none" /
    "no" for a field where they mean nothing (a city of "no"), are not stored, as before."""
    s = state(key, value)
    if s == NOT_PROVIDED_STATE:
        return None
    if s == NONE_STATE:
        return NONE
    if s == UNKNOWN_STATE:
        return UNKNOWN
    v = str(value).strip()
    return None if v.lower() in ("none", "nil", "no") else v


def amount(key: str, value: str) -> Optional[float]:
    """The amount a stored state stands for: 0 for a confirmed none where none means zero; else None (no amount)."""
    return 0.0 if key in ZERO_WHEN_NONE and state(key, value) == NONE_STATE else None


def read(text: str, facts: Dict[str, str]) -> Dict[str, str]:
    """Details a message gives as none or unknown that the figure patterns cannot see ("no existing EMI", "CIBIL not
    known"). A detail the message already gives a value for (facts) is left alone."""
    out: Dict[str, str] = {}
    t = text or ""
    if not _ABOUT_POLICY.search(t):             # "don't know the CIBIL cut-off" is about a policy, not the customer
        for key, rx in _UNKNOWN_PATTERNS:
            if key not in facts and rx.search(t):
                out[key] = UNKNOWN
    if "existing_emi" not in facts and "existing_emi" not in out and _NO_EMI.search(t):
        out["existing_emi"] = NONE
    return out


_WORDS = {
    NONE_STATE: "confirmed none (the partner said so; counted as zero; do not ask again)",
    UNKNOWN_STATE: "unknown to the customer / partner (not assumed and not counted as zero; do not ask again; say "
                   "what it would change)",
    NOT_PROVIDED_STATE: "not provided yet",
}


def prompt_lines(fields: Dict[str, str], keys: List[Tuple[str, str]]) -> List[str]:
    """One line per detail that is confirmed none, unknown or not provided ("Existing EMI: confirmed none ..."), for
    the answer. keys: (field, label) in the order to list them. Stated details are not listed one by one."""
    return [f"- {label}: {_WORDS[s]}" for k, label in keys
            if (s := state(k, fields.get(k))) != STATED_STATE]
