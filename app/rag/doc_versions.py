"""Document Chat: a file that looks like a newer copy of one already in the chat (a replacement, not an addition).

Each ready file gets a fingerprint read by code from its text (no model, nothing sent anywhere):
  - a bank statement: the account number (its last 4 digits), the holder and the first and last transaction dates;
  - an income tax return: the PAN and the assessment year;
  - a GST return: the GSTIN, the form and the tax period.
Two files of the same kind for the same account / PAN / GSTIN whose periods overlap (a statement) or are the same
(a return) are a suggestion: the newer one may replace the older one. The app never decides this itself: the
partner chooses "replace" (the older file is marked superseded and no longer used, never deleted, and can be used
again) or "keep both" (asked no more). Until then, answers say the two files overlap, so the same months are not
silently counted twice. Same account, different periods (Jan-Jun and Jul-Dec) are two statements, not a replacement.

A Document Chat is for one customer. The same fingerprint names whose document it is: a statement's account holder,
an ITR's PAN, a GST return's business (the PAN inside its GSTIN). Two documents of the same kind for different people
(two holders with no name in common, two PANs) are a warning (people()): the partner says "same case" (a
co-applicant's document: both kept, answers keep each person's figures apart) or "not this customer" (the file is
taken out of the chat, for a chat of its own). Until then answers are told not to add the two people's figures
together. Only documents of the same kind are compared: a company's GST return and its director's ITR are not
"different people".
"""
import re
from dataclasses import dataclass
from datetime import date
from typing import Dict, List, Optional, Tuple

from app.rag import doc_memory, statement

_ACCOUNT = re.compile(r"(?i)\b(?:a/?c|account)\s*(?:no\.?|number|num|#)?\s*[:\-]?\s*([0-9Xx*]{2,}[0-9Xx* -]{2,22}\d{3,})")
_PAN = re.compile(r"\b([A-Z]{5}\d{4}[A-Z])\b")
_AY = re.compile(r"(?i)assessment\s*year\s*[:\-]?\s*(20\d\d)\s*[-–/]\s*(\d{2,4})")
_GSTIN = re.compile(r"\b(\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z])\b")
_GST_FORM = re.compile(r"(?i)\bgstr[- ]?(1|3b|9c|9|2a|2b)\b")
_GST_PERIOD = re.compile(r"(?i)\b(?:tax\s*period|return\s*period|period)\s*[:\-]?\s*([A-Za-z]{3,9}[\s,-]*\d{4}|\d{2}\s*[-/]?\s*\d{4})")
_ITR = re.compile(r"(?i)\b(itr[- ]?[1-7v]|income tax return|acknowledgement number)\b")

_CACHE: Dict[Tuple[str, str], "Fingerprint"] = {}


@dataclass
class Fingerprint:
    kind: str = ""                  # bank_statement | itr | gst_return | "" (not one the app compares)
    key: str = ""                   # the account / PAN / GSTIN (+ form) the file is about
    label: str = ""                 # "account ending 1234", "PAN ABCDE1234F", "GSTIN 27AAAAA0000A1Z5 (GSTR-3B)"
    period: str = ""                # a return's AY / tax period
    start: Optional[date] = None    # a statement's first and last transaction dates
    end: Optional[date] = None
    holder: str = ""
    person: str = ""                # whose document: "pan:ABCDE1234F" or "name:<the holder's name>"
    person_label: str = ""          # "PAN ABCDE1234F", "account holder RAJESH SHARMA"

    def span(self) -> str:
        if self.start and self.end:
            return f"{self.start:%d %b %Y} to {self.end:%d %b %Y}"
        return self.period


@dataclass
class Suggestion:
    """The newer file may replace the older one."""
    new: dict
    old: dict
    reason: str

    def view(self) -> dict:
        return {"file": self.new["id"], "file_name": self.new["name"], "replaces": self.old["id"],
                "replaces_name": self.old["name"], "reason": self.reason}

    def note(self) -> str:
        return (f"\"{self.new['name']}\" and \"{self.old['name']}\" are both {self.reason}. The partner has not said "
                f"whether \"{self.new['name']}\" replaces \"{self.old['name']}\" or adds to it, so figures for the "
                "overlapping period may be counted twice. Say so in one line, and give totals for that period only "
                "with that caveat.")


def fingerprint(row: dict) -> Fingerprint:
    """The file's fingerprint, read once per file and extractor version."""
    k = (row["id"], row.get("extractor_version") or "")
    if k not in _CACHE:
        from app.rag.doc_chat_search import full_text
        try:
            _CACHE[k] = read(full_text(row))
        except Exception:
            _CACHE[k] = Fingerprint()
        doc_memory.remember(_CACHE, k, row["id"])          # forgotten when the file is removed or deleted
    return _CACHE[k]


def read(text: str) -> Fingerprint:
    head = (text or "")[:6000]
    txns = statement.parse(text)[0] if text else []
    if len(txns) >= statement.MIN_TRANSACTIONS:
        dates = sorted(t.when for t in txns if t.when)
        m = _ACCOUNT.search(head)
        digits = re.sub(r"\D", "", m.group(1)) if m else ""
        holder = statement._header(text).get("holder", "")
        key = f"acct:{digits[-4:]}" if len(digits) >= 4 else (f"holder:{holder.lower()}" if holder else "")
        label = f"account ending {digits[-4:]}" if len(digits) >= 4 else (f"account of {holder}" if holder else "")
        names = _name_tokens(holder)
        return Fingerprint("bank_statement", key, label, "", dates[0] if dates else None,
                           dates[-1] if dates else None, holder,
                           person=("name:" + " ".join(sorted(names))) if names else "",
                           person_label=f"account holder {holder}" if names else "")
    if _GST_FORM.search(head) and (g := _GSTIN.search(head)):
        form = _GST_FORM.search(head).group(1).upper()
        p = _GST_PERIOD.search(head)
        period = re.sub(r"\s+", " ", p.group(1)).strip() if p else ""
        pan = g.group(1)[2:12]                       # the business's PAN inside its GSTIN
        return Fingerprint("gst_return", f"gstin:{g.group(1)}:{form}", f"GSTIN {g.group(1)} (GSTR-{form})", period,
                           person=f"pan:{pan}", person_label=f"GSTIN {g.group(1)}")
    if _ITR.search(head) and (pan := _PAN.search(head)):
        ay = _AY.search(head)
        period = f"AY {ay.group(1)}-{ay.group(2)[-2:]}" if ay else ""
        return Fingerprint("itr", f"pan:{pan.group(1)}", f"PAN {pan.group(1)}", period,
                           person=f"pan:{pan.group(1)}", person_label=f"PAN {pan.group(1)}")
    return Fingerprint()


_TITLES = {"mr", "mrs", "ms", "miss", "m/s", "ms.", "shri", "smt", "sri", "kumari", "dr", "the", "and", "of"}


def _name_tokens(name: str) -> set:
    """A holder's name as words (titles and initials left out): "MR. RAJESH K SHARMA" -> {rajesh, sharma}."""
    words = re.findall(r"[a-z]+", (name or "").lower().replace("m/s", " "))
    return {w for w in words if len(w) > 1 and w not in _TITLES}


def same_person(a: Fingerprint, b: Fingerprint) -> Optional[bool]:
    """True / False when the two documents' owners can be compared (same kind, both known), else None."""
    if a.kind != b.kind or not a.person or not b.person:
        return None
    if a.person.startswith("pan:") or b.person.startswith("pan:"):
        return a.person == b.person
    x, y = set(a.person[5:].split()), set(b.person[5:].split())
    # "RAJESH KUMAR SHARMA" and "R K SHARMA" are one person; "AMIT PATIL" and "SUNITA PATIL" are two
    return len(x & y) >= min(2, len(x), len(y))


@dataclass
class OtherPerson:
    """A document of the same kind as an earlier one, for someone else."""
    new: dict
    old: dict
    reason: str

    def view(self) -> dict:
        return {"file": self.new["id"], "file_name": self.new["name"], "other": self.old["id"],
                "other_name": self.old["name"], "reason": self.reason}

    def note(self, acknowledged: bool) -> str:
        if acknowledged:
            return (f"\"{self.new['name']}\" is a second person's document in the same case ({self.reason}), e.g. a "
                    "co-applicant: keep each person's figures apart and name whose they are; add them up only when "
                    "the question asks for joint figures.")
        return (f"\"{self.new['name']}\" and \"{self.old['name']}\" belong to different people ({self.reason}) and the "
                "partner has not said whether both are this customer's case. Do not add their figures together as "
                "one person's; say in one line which document belongs to whom.")


def people(files: List[dict]) -> List[OtherPerson]:
    """Each ready file whose owner differs from an earlier file of the same kind (the first such earlier file)."""
    out: List[OtherPerson] = []
    ready = [f for f in files if f.get("status") == "ready"]
    for i, new in enumerate(ready):
        b = fingerprint(new)
        for old in ready[:i]:
            a = fingerprint(old)
            if same_person(a, b) is False:
                out.append(OtherPerson(new, old, f"{a.person_label} and {b.person_label}"))
                break
    return out


def _overlap(a: Fingerprint, b: Fingerprint) -> bool:
    if a.kind == "bank_statement":
        return bool(a.start and a.end and b.start and b.end and a.start <= b.end and b.start <= a.end)
    return bool(a.period and a.period.lower() == b.period.lower())


def suggestions(files: List[dict], decided: Dict[str, dict]) -> List[Suggestion]:
    """For the chat's ready files in upload order: each newer file that looks like a copy of an older one, unless the
    partner already chose (decided: file id -> {"superseded_by", "kept_with"})."""
    out: List[Suggestion] = []
    ready = [f for f in files if f.get("status") == "ready"]
    for i, new in enumerate(ready):
        b = fingerprint(new)
        if not b.kind or not b.key:
            continue
        for old in ready[:i]:
            if (decided.get(new["id"]) or {}).get("kept_with") == old["id"]:
                continue
            a = fingerprint(old)
            if a.kind == b.kind and a.key == b.key and _overlap(a, b):
                what = {"bank_statement": "bank statements", "itr": "income tax returns",
                        "gst_return": "GST returns"}[a.kind]
                span = f"{a.span()} and {b.span()}" if a.kind == "bank_statement" else a.period
                out.append(Suggestion(new, old, f"{what} of {a.label} for overlapping periods ({span})"))
                break
    return out
