"""After the answer: did it follow the admin's layout? (RESPONSE_INSTRUCTIONS_PROMPT.md stage 4, decision 2 in
RESPONSE_INSTRUCTIONS_AUDIT.md). Code only, no model.

A rule's required sections are compared with the answer's headings. The model is also told to "show only sections
that have content", so a missing section can be right ("Missing information" when nothing is missing). Hence:
  - a rewrite is asked for (the existing single rewrite, RESPONSE_RULES_V2=on) only when the layout was plainly not
    followed: required sections that are present come in the wrong order, or most of them are absent;
  - every other difference (one section missing, a "short" section that runs long) is recorded, never rewritten.
"""
import re
from typing import Dict, List, Optional

from app.core.config import get_settings

SHORT_WORDS = 80                  # a section asked to be "short" (two or three lines) that runs past this is noted
_HEADING = re.compile(r"^\s{0,3}(?:#{1,4}\s+(.+?)|\*\*([^*\n]{2,90})\*\*:?)\s*$", re.M)


def is_on() -> bool:
    return (get_settings().response_rules_v2 or "off").strip().lower() == "on"


def _norm(s: str) -> str:
    s = re.sub(r"^\s*\d+[.)]\s*", "", s or "")                   # "2. Financial summary"
    s = re.sub(r"[*_`#:]+", " ", s)
    return " ".join(s.lower().split())


def _pattern(required: str) -> re.Pattern:
    """A required heading as written in a layout; "<location>" stands for a place ("Pune bankers and UM codes")."""
    parts = [re.escape(p) for p in _norm(required).split("<location>")]
    return re.compile(r"(?:^|\b)" + r".{0,40}?".join(parts) + r"(?:\b|$)")


def headings(answer: str) -> List[Dict]:
    """[{"text", "start", "end"}] for each heading line, with where its body ends."""
    found = [(m.start(), m.end(), (m.group(1) or m.group(2) or "").strip()) for m in _HEADING.finditer(answer or "")]
    out = []
    for i, (s, e, t) in enumerate(found):
        out.append({"text": t, "start": s, "end": e, "body_end": found[i + 1][0] if i + 1 < len(found) else len(answer)})
    return out


def check(answer: str, sections: List[str], lengths: Optional[Dict[str, str]] = None) -> Optional[dict]:
    """None without required sections. Else {"present", "missing", "out_of_order", "long", "rewrite", "issue"}:
    issue is the one line the rewrite is given, empty unless rewrite."""
    if not sections or not answer:
        return None
    hs = headings(answer)
    where: Dict[str, int] = {}
    for name in sections:
        pat = _pattern(name)
        hit = next((i for i, h in enumerate(hs) if pat.search(_norm(h["text"]))), None)
        if hit is not None:
            where[name] = hit
    present = [n for n in sections if n in where]
    missing = [n for n in sections if n not in where]
    positions = [where[n] for n in present]
    out_of_order = positions != sorted(positions)
    long = []
    for name, length in (lengths or {}).items():
        if length == "short" and name in where:
            h = hs[where[name]]
            if len(answer[h["end"]:h["body_end"]].split()) > SHORT_WORDS:
                long.append(name)
    mostly_absent = len(sections) >= 2 and len(present) * 2 < len(sections)
    rewrite = out_of_order or mostly_absent
    issue = ""
    if rewrite:
        issue = ("The answer does not follow the section order asked for. Use these headings, in this order, and "
                 "leave out only a section that has nothing to say: " + "; ".join(sections))
    return {"present": present, "missing": missing, "out_of_order": out_of_order, "long": long,
            "rewrite": rewrite, "issue": issue}
