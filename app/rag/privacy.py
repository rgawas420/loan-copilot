"""The privacy gate in front of every external call (Tavily web search and anything else that leaves the server).

A query for the outside world is built from public criteria only (an institution's name, the product, the kind of
information asked for, words from a fixed list) and then checked here, server side, before it is sent. It is
refused, and the call not made, when it still holds anything private:

    personal identifiers   phone numbers, PAN, Aadhaar, account / card numbers, email addresses
    Urban Money's own data words for codes, payouts, commissions, slabs and private RM / DSA contacts
    secrets and links      API keys, tokens, URLs (a private document link or signed download link)
    long free text         more than a short query: a case narrative or a pasted document

check() raises Blocked; the caller reports a blocked search (and asks the partner to rephrase without personal
details) instead of searching. The same redaction applies to the query when it is logged or traced.
"""
import re
from typing import List

from app.core.logging import redact

MAX_WORDS = 14                       # a public query is short; a longer one is a narrative, not a search

PHONE = re.compile(r"(?<!\d)(?:\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\d)")
PAN = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b", re.I)
AADHAAR = re.compile(r"(?<!\d)\d{4}[\s-]?\d{4}[\s-]?\d{4}(?!\d)")
ACCOUNT = re.compile(r"(?<!\d)\d{9,18}(?!\d)")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
URL = re.compile(r"https?://|www\.", re.I)
PRIVATE_WORDS = re.compile(
    r"\b(dsa|connector code|our code|um code|urban ?money code|9 ?paisa code|code book|payouts?|commissions?|brokerage|slabs?|"
    r"grid|capping|clawback|rm list|sm list|rm contact|banker contact|customer name|applicant name)\b", re.I)

CHECKS = [("phone number", PHONE), ("PAN", PAN), ("Aadhaar number", AADHAAR), ("account number", ACCOUNT),
          ("email address", EMAIL), ("link", URL), ("9paisa internal data", PRIVATE_WORDS)]


class Blocked(ValueError):
    """The query could not be shown to be safe for a public search; reasons lists what was found."""

    def __init__(self, reasons: List[str]):
        super().__init__("not sent to the web search: it contains " + ", ".join(reasons))
        self.reasons = reasons


def findings(text: str) -> List[str]:
    """What private content the text holds (empty: none found)."""
    out = [name for name, rx in CHECKS if rx.search(text or "")]
    if redact(text or "") != (text or ""):
        out.append("a key or token")
    return out


def check(query: str) -> str:
    """The query, when it is safe to send to a public search provider; raises Blocked otherwise."""
    q = " ".join((query or "").split())
    reasons = findings(q)
    if len(q.split()) > MAX_WORDS:
        reasons.append("too much free text")
    if not q:
        reasons.append("nothing to search")
    if reasons:
        raise Blocked(reasons)
    return q


def scrub(text: str) -> str:
    """Text for logs and traces: personal identifiers and keys masked (never used to make a query safe)."""
    t = redact(text or "")
    for name, rx in CHECKS[:6]:
        t = rx.sub(f"[{name}]", t)
    return t
