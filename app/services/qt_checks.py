"""Checks a template version must pass before it is published (CUSTOMER_TEMPLATES_PROMPT.md section 4.4).

The walker answers every path through the template's branch questions (every option of each single-choice question
a condition reads) with typical values, twice: answering everything, and answering only the required questions
(optional ones can be skipped: decision 1). A draft is blocked when, on any path:
- an engine-minimum key (min_keys) cannot be answered, or depends on an optional question;
- a key would be asked twice (cannot happen by construction; checked anyway);
- a condition names a key no question or derive step provides.
The same walker powers the preview's scenarios. No model, no I/O beyond reading the library.
"""
from typing import Dict, List, Optional

from app.rag.qtemplates import conditions as C
from app.rag.qtemplates import engine_keys, walk

MAX_PATHS = 5000
_DUMMY = {"number": "5", "currency": "100000", "percent": "10", "date": "2026-12-01", "pin": "411001",
          "mobile": "9876543210", "duration": "5", "score": "750", "email": "a@example.com"}


def dummy(q: dict, key: str):
    if key.endswith("_2y"):
        return "1000000, 1200000"
    if key == "rent_per_tenant":
        return "50000, 30000"
    if q.get("options"):
        return [q["options"][0]["value"]] if q["type"] == "multi" else q["options"][0]["value"]
    return _DUMMY.get(q["type"], "x")


def branch_keys(t: dict) -> set:
    keys = set()
    for s in t["sections"]:
        keys |= C.keys_in(s.get("when"))
        for it in s["items"]:
            keys |= C.keys_in(it.get("when"))
    for m in t.get("min_keys") or []:
        keys |= C.keys_in(m.get("when"))
    return keys


def paths(t: dict, library: Dict[str, dict], required_only: bool = False, start: Optional[dict] = None,
          limit: int = MAX_PATHS) -> List[dict]:
    """Every way through the branch questions; start fixes answers (a preview scenario)."""
    branch = branch_keys(t)
    done, todo = [], [dict(start or {})]
    while todo and len(done) < limit:
        fixed = todo.pop()
        answers = dict(fixed)
        for _ in range(2000):
            q = walk.next_question(t, library, answers, required_only=required_only)
            if q is None:
                done.append(answers)
                break
            key = q["key"]
            if key in branch and key not in fixed and q.get("options") and q["type"] != "multi":
                vals = list(dict.fromkeys(o["value"] for o in q["options"]))
                for v in vals[1:]:
                    todo.append({**answers, key: v})
                answers[key] = fixed[key] = vals[0]
                continue
            answers[key] = dummy(q, key)
    return done


def report(t: dict, library: Dict[str, dict]) -> dict:
    """{"paths", "problems": [...], "lengths": [min, max], "required": [min, max]}."""
    problems: List[str] = []
    provided = set(library) | engine_keys.derived_keys() | {"profile", "loan_type"}
    for k in sorted(branch_keys(t) - provided):
        problems.append(f"A condition reads '{k}', which no question asks")
    full = paths(t, library)
    if len(full) >= MAX_PATHS:
        problems.append(f"More than {MAX_PATHS} paths: simplify the branches")
    lens, reqs, seen_missing = [], [], set()
    for answers in full:
        asked = walk.applicable(t, library, walk.prepare(t, answers))
        keys = [q["key"] for q in asked]
        if len(keys) != len(set(keys)):
            problems.append("A question would be asked twice")
        lens.append(len(asked))
        reqs.append(sum(1 for q in asked if q["required"]))
        for k in walk.min_status(t, answers)["missing"]:
            seen_missing.add(k)
    for k in sorted(seen_missing):
        problems.append(f"'{k}' (needed to match lenders) cannot be answered on some path")
    opt_missing = set()
    for answers in paths(t, library, required_only=True):
        opt_missing |= set(walk.min_status(t, answers)["missing"])
    for k in sorted(opt_missing - seen_missing):
        problems.append(f"'{k}' (needed to match lenders) depends on an optional question: make it required")
    return {"paths": len(full), "problems": list(dict.fromkeys(problems)),
            "lengths": [min(lens), max(lens)] if lens else [0, 0], "required": [min(reqs), max(reqs)] if reqs else [0, 0]}


def blocking(t: dict, library: Optional[Dict[str, dict]] = None) -> List[str]:
    from app.services import question_templates as qt
    return report(t, library if library is not None else qt.library())["problems"]
