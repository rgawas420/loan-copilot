"""Drafting requests: "draft a WhatsApp message for my customer about HDFC home loan documents", "write a training
note on LAP eligibility for new partners". The draft is written from the knowledge-base passages and the
conversation only, like any answer: a fact or figure the passages do not give becomes a [placeholder] for the
partner to fill in, never an invented value. A draft for a customer never carries internal data (payouts,
commissions, Urban Money codes, RM phone numbers).

A request with no supporting passage still gets a draft, but a generic one: no lender facts or figures."""
import re
from typing import Optional

_VERB = re.compile(r"\b(draft|write|create|prepare|compose|make|frame|give me|send me)\b", re.I)
_KIND = [
    ("whatsapp", re.compile(r"\b(whats ?app|wa msg|wa message|broadcast)\b", re.I)),
    ("sms", re.compile(r"\bsms\b", re.I)),
    ("email", re.compile(r"\be-?mail\b|\bmail\b", re.I)),
    ("social", re.compile(r"\b(social media|instagram|insta|facebook|linkedin|caption)\b", re.I)),
    ("training", re.compile(r"\b(training|trainings|session|module|lesson|cheat ?sheet|one[- ]pager|quiz|"
                            r"pitch|sales script|call script|talking points)\b", re.I)),
    ("message", re.compile(r"\b(message|msg|reply)\b", re.I)),
]
_FOR_CUSTOMER = re.compile(r"\b(customers?|clients?|borrowers?|applicants?|leads?|prospects?)\b", re.I)
_FOR_INTERNAL = re.compile(r"\b(partners?|dsas?|team|telecallers?|sales team|new joiners?|staff|rms?|connectors?)\b", re.I)


def detect(question: str) -> Optional[str]:
    """The kind of draft asked for (whatsapp, sms, email, social, training, message), or None."""
    q = question or ""
    if not _VERB.search(q):
        return None
    for kind, pat in _KIND:
        if pat.search(q):
            return kind
    return None


def audience(question: str) -> str:
    """customer, internal, or unknown (treated like customer: the safe side)."""
    if _FOR_CUSTOMER.search(question or ""):
        return "customer"
    return "internal" if _FOR_INTERNAL.search(question or "") else "unknown"


_FORMAT = {
    "whatsapp": "a WhatsApp message: short (under 120 words), friendly and professional, short lines, a few • bullets, "
                "at most 2 emojis, ending with a clear next step",
    "sms": "an SMS: under 300 characters, plain text, no emojis",
    "email": "an email: a subject line, a short greeting, 2-4 short paragraphs or bullets, and a sign-off with "
             "[Your name] and [Your phone]",
    "social": "a social media post: a hook line, 3-5 short lines or bullets, a call to action, 3-5 hashtags",
    "training": "a training note: a title, short sections with headings (what it is, who qualifies, key criteria, "
                "documents, common mistakes, how to pitch), bullets, and 3 quick-check questions at the end",
    "message": "a short message, ready to copy",
}


def rules(kind: str, question: str) -> str:
    who = audience(question)
    privacy = ("The draft is for a CUSTOMER: never include payouts, commissions, slabs, Urban Money / DSA codes, "
               "internal RM or banker phone numbers, or anything about Urban Money's earnings.") if who != "internal" else \
              ("The draft is for partners or the team: internal figures may be included when the passages give them "
               "and the request asks for them.")
    return f"""Additional rules: the user asked you to DRAFT {_FORMAT.get(kind, _FORMAT['message'])}.
These rules take precedence over rules 5 and 9.
- Write the draft itself, ready to copy, in a single block; no preamble like "Here is your message".
- Use only facts from the passages, the app's sections and the conversation. Never add a rate, fee, payout,
  limit, eligibility criterion, offer, deadline or promise they do not give. Where the draft needs a fact the
  passages do not give, write a placeholder in square brackets instead, e.g. [ROI], [processing fee],
  [customer name], [your phone].
- Never promise approval, a sanction or a rate ("guaranteed", "100% approval", "lowest rate").
- {privacy}
- Do not put [S#] citations inside the draft. After it, on a separate last line, write "Based on:" and the [S#]
  numbers of the passages used, or "Based on: general wording only (no knowledge-base facts used)" if none.
- If no passage is relevant, still write the draft, but generic: no lender names, figures or criteria, only
  placeholders where they would go."""
