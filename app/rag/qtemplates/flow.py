"""New Chat's questionnaire on the stored templates (QUESTION_TEMPLATES=on; CUSTOMER_TEMPLATES_PROMPT.md stage 2).

The same functions app/rag/questionnaire.py calls on category_flow (applies, questions, sync, critical, labels,
headings), so the chat, the case sheet, free-text intake and the rules engine work unchanged on top of it:

- a case is pinned to the template version it started on (case["_template"]); an admin publishing a new version
  never changes a case in progress;
- an option answer is stored as the engine's value and the partner's wording is kept in case["_original"] (Part 5
  rules 10-11);
- decision 1: the case is ready for lenders once the template's engine minimum is answered; required questions are
  asked first, optional ones after and can be skipped ("Skip": case["_skipped"]);
- the template's derive steps (derive.py) run on every change; old answers carry over (keymap.py).
"""
import time
from typing import Dict, List, Optional

from app.rag.qtemplates import derive, keymap, seed, walk

SKIP = "Skip"
META_KEYS = {"_template", "_derived", "_original", "_skipped"}
_KIND = {"currency": "money", "percent": "percent", "date": "date", "duration": "years", "pin": "pin",
         "mobile": "mobile", "score": "cibil", "text": "text", "long_text": "text", "email": "text", "multi": "multi"}
_AGE_KEYS = {"age", "student_age", "coapp_age"}
_CACHE_S = 30
_cache: Dict[tuple, tuple] = {}


def is_on() -> bool:
    from app.services import question_templates
    return question_templates.is_on()


def _cached(key, load):
    hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < _CACHE_S:
        return hit[1]
    val = load()
    _cache[key] = (time.monotonic(), val)
    return val


def clear_cache():
    _cache.clear()


def translations() -> Dict[str, Dict[str, str]]:
    """The admins' Hindi / Marathi wording for the templates (cached like the library; cleared on every save)."""
    from app.services import question_templates
    try:
        return _cached(("translations",), question_templates.translations_index)
    except Exception:
        return {}


def library() -> Dict[str, dict]:
    from app.services import question_templates
    return _cached(("library",), question_templates.library)


def _version(category: str, ver: Optional[int]):
    from app.services import question_templates
    if ver is not None:                     # a published version never changes: cache it for as long as we like
        key = ("v", category, ver)
        if key not in _cache:
            _cache[key] = (float("inf"), question_templates.version(category, ver))
        return _cache[key][1]
    return _cached(("current", category), lambda: question_templates.version(category))


def _by_loan_type(loan_type: str):
    from app.services import question_templates
    return _cached(("lt", loan_type), lambda: question_templates.for_loan_type(loan_type))


_SAME = {"New Car": "Car Loan", "Used Car": "Car Loan"}


def template_for(case: dict) -> Optional[dict]:
    """The version the case is pinned to, while its loan type still matches; else the loan type's published one."""
    lt = case.get("loan_type")
    pin = case.get("_template")
    if isinstance(pin, dict) and pin.get("category"):
        t = _version(pin["category"], pin.get("version"))
        if t and (not lt or _SAME.get(lt, lt) == t.get("loan_type")):
            return t
    return _by_loan_type(lt) if lt else None


def loan_types() -> List[str]:
    """The published templates' loan types, for the first question (Car Loan once: New / Used is its own question)."""
    from app.services import question_templates
    return [t["loan_type"] for t in _cached(("templates",), question_templates.templates)
            if t["status"] == "published"]


def applies(case: dict) -> bool:
    return bool(is_on() and case.get("loan_type") and template_for(case))


# ------------------------------------------------------------------ the case
def sync(case: dict) -> dict:
    """Pin the version, carry old answers over, set the fixed profile and the worked-out values (a new dict)."""
    t = template_for(case)
    if not t:
        return case
    c = keymap.migrate(case)
    pin = c.get("_template")
    if not (isinstance(pin, dict) and pin.get("category") == t["category"]):
        import uuid
        ref = pin.get("ref") if isinstance(pin, dict) and pin.get("ref") else uuid.uuid4().hex   # the answer history's id
        c["_template"] = {"category": t["category"], "version": t.get("version"), "ref": ref}
        c.pop("_skipped", None)              # another template: its own optional questions
        c.pop("_derived", None)
    fixed = t.get("profile")
    if fixed in (seed.SALARIED, seed.BUSINESS, seed.PROFESSIONAL) and not c.get("profile"):
        c["profile"] = fixed
    return derive.run(t, c)


def _applicable(case: dict) -> List[dict]:
    t = template_for(case)
    return walk.applicable(t, library(), walk.prepare(t, case)) if t else []


def _labels(options) -> Optional[List[str]]:
    if not options:
        return None
    return list(dict.fromkeys(o["label"] for o in options))


def _kind(q: dict) -> Optional[str]:
    t, key = q["type"], q["key"]
    if t == "number":
        return "age" if key in _AGE_KEYS else "year" if key == "mfg_year" else "count"
    if key == "tenure_months":
        return "months_long"
    if key.endswith("_2y") or key == "rent_per_tenant":
        return "money_list"
    return _KIND.get(t)


def questions(case: dict):
    """The case's questions as questionnaire Q objects, in template order."""
    from app.rag.question_spec import Q
    return [Q(q["key"], q["label"], _labels(q["options"]), None, q["section_title"], q["label"], _kind(q))
            for q in _applicable(case)]


def find(case: dict, key: str) -> Optional[dict]:
    return next((q for q in _applicable(case) if q["key"] == key), None)


def is_required(case: dict, key: str) -> bool:
    q = find(case, key)
    return bool(q and q["required"])


def skipped(case: dict) -> set:
    return set(case.get("_skipped") or [])


def _blank(v) -> bool:
    return v is None or (isinstance(v, str) and not v.strip()) or (isinstance(v, (list, tuple)) and not v)


def next_key(case: dict) -> Optional[str]:
    """Required questions first, then the optional ones not skipped (decision 2)."""
    qs = [q for q in _applicable(case) if _blank(case.get(q["key"]))]
    req = [q for q in qs if q["required"]]
    if req:
        return req[0]["key"]
    sk = skipped(case)
    opt = [q for q in qs if q["key"] not in sk]
    return opt[0]["key"] if opt else None


def unanswered_required(case: dict) -> List[str]:
    return [q["key"] for q in _applicable(case) if q["required"] and _blank(case.get(q["key"]))]


def critical(case: dict) -> List[str]:
    """The engine minimum that applies to this case (decision 1: lenders are matched once these are answered)."""
    t = template_for(case)
    if not t:
        return []
    s = walk.min_status(t, case)
    return s["have"] + s["missing"]


def stored_value(case: dict, key: str, label):
    """(value to store, the partner's wording or None): an option's label becomes its engine value."""
    q = find(case, key)
    if not q or not q.get("options") or label is None:
        return label, None
    if isinstance(label, list):
        vals = [next((o["value"] for o in q["options"] if o["label"] == x), x) for x in label]
        return vals, (label if vals != label else None)
    v = next((o["value"] for o in q["options"] if o["label"] == label), label)
    return v, (label if v != label else None)


def shown_value(case: dict, key: str) -> str:
    """The case sheet shows what the partner chose (the original wording), never the engine's code."""
    orig = (case.get("_original") or {}).get(key)
    v = orig if orig not in (None, "") else case.get(key)
    return ", ".join(map(str, v)) if isinstance(v, list) else str(v)


def gaps(case: dict) -> Optional[dict]:
    """9PAISA.pdf Part 4 sections 6 and 12 for a template case (code only): the required questions still unanswered
    (decision 1 lets a partial case be assessed) and the document rows: not available, not answered yet, available.
    None when the case is not on a template."""
    if not applies(case):
        return None
    qs = _applicable(case)
    sk = skipped(case)
    unanswered = [q["label"] for q in qs if q["required"] and _blank(case.get(q["key"]))]
    docs = [q for q in qs if q["type"] == "doc"]
    return {"unanswered": unanswered,
            "documents_not_available": [q["label"] for q in docs if case.get(q["key"]) == "Not available"],
            "documents_not_answered": [q["label"] for q in docs if _blank(case.get(q["key"])) and q["key"] not in sk],
            "documents_available": [q["label"] for q in docs if case.get(q["key"]) == "Available"],
            "optional_skipped": len([k for k in sk if find(case, k)])}


def next_steps(g: dict) -> List[str]:
    """Plain next steps from gaps() (Part 4 section 12), added after the engine's own."""
    out = []
    if g["unanswered"]:
        out.append("Answer before approaching lenders: " + ", ".join(g["unanswered"][:8]) +
                   (f" and {len(g['unanswered']) - 8} more" if len(g["unanswered"]) > 8 else "") + ".")
    if g["documents_not_available"]:
        out.append("Arrange these documents (marked not available): " + ", ".join(g["documents_not_available"]) + ".")
    if g["documents_not_answered"]:
        out.append("Confirm whether these documents are available: " + ", ".join(g["documents_not_answered"][:8]) +
                   (f" and {len(g['documents_not_answered']) - 8} more" if len(g["documents_not_answered"]) > 8 else "")
                   + ".")
    return out


def record(case: dict, key: str, old, new, original=None, source: str = "answer"):
    """One line of the case's answer history (Part 5 rule 17). Never fails the answer."""
    ref = (case.get("_template") or {}).get("ref")
    if not ref or old == new:
        return
    try:
        from app.services import question_templates
        question_templates.record_answer(ref, None, key, old, new, original, source)
    except Exception:
        import logging
        logging.getLogger(__name__).exception("Answer history not recorded")


def kept_keys(case: dict) -> set:
    """Kept with the case besides the applicable questions: the pin, the worked-out values, the originals."""
    t = template_for(case)
    out = set(META_KEYS) | set(case.get("_derived") or [])
    for name in (t or {}).get("derive") or []:
        out |= derive.PROVIDES.get(name, set())
    return out | {"loan_type", "profile"}


# ------------------------------------------------------------------ labels and headings
def label(key: str) -> Optional[str]:
    return (library().get(key) or seed.LIBRARY.get(key) or {}).get("label")


def section_title(case: dict, key: str) -> Optional[str]:
    q = find(case, key)
    return q["section_title"] if q else None


def step_id(case: dict, key: str) -> Optional[str]:
    q = find(case, key)
    return q["section"] if q else None


def heading(case: dict, key: str) -> Optional[str]:
    """"A. Builder purchase · 2 of 5 · Possession" (the section, the place in it, the question)."""
    qs = _applicable(case)
    q = next((x for x in qs if x["key"] == key), None)
    if not q:
        return None
    same = [x["key"] for x in qs if x["section"] == q["section"]]
    return f"{q['section_title']} · {same.index(key) + 1} of {len(same)} · {q['label']}"


def personal_keys() -> set:
    return {k for k, q in seed.LIBRARY.items() if q.get("personal")}


def known_keys() -> set:
    """Answer keys (never the _template / _original / _skipped bookkeeping: that never reaches a model)."""
    return set(seed.LIBRARY) | {k for v in derive.PROVIDES.values() for k in v}


def catalogue(loan_type: str) -> str:
    """The template's questions for the free-text reader: every branch (the note may state a branch's details first),
    no personal field (they never reach a model)."""
    t = _by_loan_type(loan_type)
    if not t:
        return ""
    lib, seen, out = library(), set(), []
    for s in t["sections"]:
        for it in s["items"]:
            q = lib.get(it["key"]) or {}
            if it["key"] in seen or q.get("personal"):
                continue
            seen.add(it["key"])
            opts = _labels(it.get("options") or q.get("options"))
            out.append(f"{it['key']}: {it.get('label') or q.get('label')}" + (f" Options: {', '.join(opts)}" if opts else ""))
    return "\n".join(out)
