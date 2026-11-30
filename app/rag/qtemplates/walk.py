"""Which template questions apply to a case, in order, and what is still missing (pure functions, no model, no I/O).

A template version (seed.build() shape, or a stored snapshot) is a list of sections; a section applies when its
condition holds, an item when its own condition holds too. A key is asked once: the first applicable occurrence wins
(Part 5 rule 7, "no duplicate questions"), so a Part 1 answer is never asked again by a category section.
"""
from typing import Dict, List, Optional

from app.rag.qtemplates import conditions, derive


def _blank(v) -> bool:
    return v is None or (isinstance(v, str) and not v.strip()) or (isinstance(v, (list, tuple)) and not v)


def applicable(template: dict, library: Dict[str, dict], answers: dict) -> List[dict]:
    """[{section, section_title, key, required, label, type, options, ...}] in order, one per key."""
    out, seen = [], set()
    fixed = template.get("profile")
    view = dict(answers)
    if fixed and fixed in ("Salaried", "Self-Employed Business", "Self-Employed Professional"):
        view.setdefault("profile", fixed)
    for s in template["sections"]:
        if not conditions.evaluate(s.get("when"), view):
            continue
        for it in s["items"]:
            key = it["key"]
            q = library.get(key, {})
            if key in seen or q.get("active") is False or not conditions.evaluate(it.get("when"), view):
                continue                         # an admin deactivated the question: no longer asked
            seen.add(key)
            out.append({"section": s["key"], "section_title": s["title"], "key": key,
                        "required": bool(it.get("required")), "label": it.get("label") or q.get("label") or key,
                        "type": q.get("type", "text"), "options": it.get("options") or q.get("options"),
                        "personal": bool(q.get("personal")), "help": q.get("help"), "period": q.get("period"),
                        "validation": q.get("validation")})
    return out


def prepare(template: dict, answers: dict) -> dict:
    """The answers with the fixed profile and the worked-out values (a copy)."""
    c = dict(answers)
    fixed = template.get("profile")
    if fixed in ("Salaried", "Self-Employed Business", "Self-Employed Professional"):
        c.setdefault("profile", fixed)
    return derive.run(template, c)


def next_question(template: dict, library: Dict[str, dict], answers: dict, required_only: bool = False) -> Optional[dict]:
    """The first applicable question not answered yet (required ones first when required_only)."""
    c = prepare(template, answers)
    for q in applicable(template, library, c):
        if _blank(answers.get(q["key"])) and (q["required"] or not required_only):
            return q
    return None


def min_status(template: dict, answers: dict) -> Dict[str, list]:
    """The engine minimum (decision 1: assess once it is answered): {"have": [...], "missing": [...]} over the
    min_keys whose condition applies to this case; worked-out values count."""
    c = prepare(template, answers)
    have, missing = [], []
    for m in template.get("min_keys") or []:
        if not conditions.evaluate(m.get("when"), c):
            continue
        (missing if _blank(c.get(m["key"])) else have).append(m["key"])
    return {"have": have, "missing": missing}


def missing(template: dict, library: Dict[str, dict], answers: dict) -> Dict[str, list]:
    """Unanswered applicable questions, split into required and optional (the "Missing" panel)."""
    c = prepare(template, answers)
    req, opt = [], []
    for q in applicable(template, library, c):
        if _blank(answers.get(q["key"])):
            (req if q["required"] else opt).append(q["key"])
    return {"required": req, "optional": opt}
