"""After the answer: the natural-answer checks (NATURAL_ANSWERS_PROMPT.md section 3h, stage 2; audit decision 5).
Plain code, no model call; NATURAL_ANSWERS=on only.

Two kinds of finding:
  accuracy  the answer claims something that is not on record: that a person, the team or an RM checked, reviewed or
            confirmed the case, that a lender approved or sanctioned it, or that approval is guaranteed. These go to the
            existing single rewrite (as a lender-claim issue does) and, if the rewrite still has them, the line is taken
            out (validator.repair) with the usual note.
  style     robotic writing: a stock opener ("Based on the available data"), the same sentence twice, more than two
            questions, a question about a detail the case already holds, a stack of "Status:" labels. Only recorded in
            the answer trace for the Answer quality tab; never rewritten.

A sentence that denies or defers the claim ("no lender has approved it yet", "until the RM confirms", "final approval
rests with the lender") is not a claim.
"""
import re
from typing import Dict, List, Optional

from app.intelligence.validator import Issue

MAX_QUESTIONS = 2

_OPENERS = re.compile(r"^\W*(?:based on (?:the )?(?:available|provided|given|retrieved)|according to the (?:knowledge base|"
                      r"documents?|retrieved)|as per the (?:retrieved|available|knowledge base|provided)|here is (?:your|the|an) "
                      r"(?:analysis|answer|summary|response)|sure[,!.]|certainly[,!.]|great question)", re.I)

# claims of review, confirmation or approval that the app can never have on record
_CLAIMS = [
    # a person reviewed it ("our team reviewed", "a senior advisor checked"); the assistant reading a document is fine
    ("review", r"\b(?:our (?:team|credit team|underwriters?|experts?|advisors?|analysts?)|a (?:human|loan|senior|credit) "
               r"(?:advisor|expert|underwriter|analyst|officer)|the team|our side)\s+(?:have\s+|has\s+|had\s+)?(?:personally\s+)?"
               r"(?:checked|reviewed|verified|confirmed|assessed|looked at)\b"),
    # someone spoke to the lender ("I checked with the RM", "we confirmed this with HDFC")
    ("review", r"\b(?:i|we)\s+(?:have\s+|had\s+)?(?:checked|confirmed|spoken|spoke|talked|discussed|verified)\s+(?:this\s+|it\s+)?"
               r"with\s+(?:the\s+|their\s+|its\s+)?(?:rm|relationship manager|banker|bank|lender|branch|credit team|\w+'s rm)\b"),
    ("rm_confirmed", r"\b(?:the |their |its |\w+'s )?(?:rm|relationship manager|sales manager|banker|credit manager)\s+"
                     r"(?:has\s+|have\s+)?(?:confirmed|approved|agreed|assured|said (?:yes|it is fine|ok))\b"),
    ("approved", r"\b(?:is|has been|have been|was|were|got|already)\s+(?:been\s+)?(?:approved|sanctioned|disbursed)\b|"
                 r"\b(?:approval|sanction) (?:is|has been) (?:granted|given|confirmed|received|done)\b"),
    ("guarantee", r"\b(?:guaranteed?|assured|100\s?%|definite(?:ly)?|surely|pakka)\s+(?:approval|sanction|disbursal|"
                  r"disbursement|approved|sanctioned)\b|\bwill (?:definitely|surely|certainly) (?:be|get) (?:approved|sanctioned)\b"),
]
_CLAIMS = [(k, re.compile(p, re.I)) for k, p in _CLAIMS]
_DENIED = re.compile(r"n't\b|\b(?:not|no|never|nobody|none|yet to|until|unless|before|once|after|if|pending|subject to|"
                     r"final (?:approval|sanction|decision)|rests? with|depends? on|only (?:the )?lender|to be (?:confirmed|checked)|"
                     r"needs? (?:to be )?confirm|cannot|ask|confirm (?:with|this)|check with|pre-?approved)\b", re.I)
# an approval of the property or project, not of the loan ("the project is approved by HDFC", "RERA-approved layout")
_PROPERTY_APPROVAL = re.compile(r"\b(?:project|building|layout|plan|property|society|scheme|apf|rera|plot|map|"
                                r"construction|builder)\b", re.I)

_LABELS = re.compile(r"(?:^|\s|\|)(?:status|not verified|as per policy|verification status|note)\s*:", re.I)

# what a question about an already-held detail looks like: (case field, words)
_ASKED_WORDS = {
    "cibil": r"cibil|credit score|bureau score",
    "existing_emi": r"existing emis?|current emis?|running (?:emis?|loans?)|other (?:emis?|loans?)|obligations?",
    "monthly_income": r"monthly income|net income|in-?hand salary|take-?home|net salary",
    "loan_amount": r"loan amount|how much (?:loan|amount)|amount (?:required|needed)",
    "property_value": r"property(?:'s)? (?:market )?value|value of the property|market value",
}
_ASKED_WORDS = {k: re.compile(rf"\b(?:{w})\b", re.I) for k, w in _ASKED_WORDS.items()}


def is_on() -> bool:
    from app.rag import detail_states
    return detail_states.is_on()


def _prose(answer: str) -> List[tuple]:
    """(source line, sentence) for every sentence outside tables, headings and quoted notes."""
    out = []
    for line in (answer or "").splitlines():
        s = line.strip()
        if not s or s.startswith(("|", "#", ">")):
            continue
        body = re.sub(r"^(?:[-*+]|\d+[.)])\s+", "", s)
        for sentence in re.split(r"(?<=[.!?])\s+", body):
            if sentence.strip():
                out.append((line, sentence.strip()))
    return out


def accuracy(answer: str) -> List[Issue]:
    """Claims of review, RM confirmation, approval or a guarantee that the app cannot have on record."""
    out: List[Issue] = []
    for line, sentence in _prose(answer):
        if _DENIED.search(sentence):
            continue
        for kind, rx in _CLAIMS:
            if kind == "approved" and _PROPERTY_APPROVAL.search(sentence):
                continue
            if rx.search(sentence):
                out.append(Issue("", "claim", line, f"The answer says something is {_WHAT[kind]}, which is not on record: "
                                                    f"\"{sentence[:120]}\""))
                break
    return out


_WHAT = {"review": "checked or reviewed by a person", "rm_confirmed": "confirmed by an RM or banker",
         "approved": "approved or sanctioned", "guarantee": "guaranteed"}


def _norm(s: str) -> str:
    return " ".join(re.sub(r"\[S\d+\]|[*_`#]+", " ", s, flags=re.I).lower().split())


def style(answer: str, held: Optional[Dict[str, str]] = None) -> List[str]:
    """Robotic-writing notes for the Answer quality tab (recorded only). held: the case's details, as stored."""
    from app.rag import detail_states
    notes: List[str] = []
    first = next((l for l in (answer or "").splitlines() if l.strip()), "")
    if _OPENERS.search(first):
        notes.append("stock_opener")
    sentences = _prose(answer)
    seen, repeated = set(), False
    for _, s in sentences:
        n = _norm(s)
        if len(n) >= 40:
            if n in seen:
                repeated = True
            seen.add(n)
    if repeated:
        notes.append("repeated_sentence")
    questions = [s for _, s in sentences if s.endswith("?")]
    if len(questions) > MAX_QUESTIONS:
        notes.append(f"too_many_questions:{len(questions)}")
    held = held or {}
    asked_again = sorted({k for q in questions for k, rx in _ASKED_WORDS.items()
                          if rx.search(q) and detail_states.state(k, held.get(k)) != detail_states.NOT_PROVIDED_STATE})
    if asked_again:
        notes.append("asks_held_detail:" + ",".join(asked_again))
    if len(_LABELS.findall(answer or "")) > 3:
        notes.append("label_stack")
    return notes


def check(answer: str, held: Optional[Dict[str, str]] = None) -> dict:
    """{"accuracy": [Issue], "style": [note]} for a finished answer."""
    return {"accuracy": accuracy(answer), "style": style(answer, held)}
