"""The AI Playground: a made-up question and customer, answered under the published rules and under a draft, side by side.

Each side runs inside context.previewing(): the engine is on for that side only and sees exactly the rules given, so a
draft is tested without being published and with AI_ENGINE off. Nothing is written: no chat, case memory, recommendation,
trace, answer log or usage allowance. The free preview calls no model; with AI, the spend counts against the monthly
cap like any other call, so the estimate is shown first and has to be accepted."""
import re
from contextlib import closing
from typing import Dict, List, Optional

from app.intelligence import context, rule_store
from app.services import db

_REAL_DATA = [(re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b"), "a PAN"), (re.compile(r"\b\d{4}\s?\d{4}\s?\d{4}\b"), "an Aadhaar number"),
              (re.compile(r"(?<!\d)[6-9]\d{9}(?!\d)"), "a mobile number"), (re.compile(r"[\w.]+@[\w-]+\.\w+"), "an email address")]
DEFAULT_ANSWER_INR = 3.0                  # before there is any usage to average
SIDES = 2


class PlaygroundError(ValueError):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def refuse_real_data(*texts: str):
    """The Playground is for made-up customers."""
    for text in texts:
        for pattern, what in _REAL_DATA:
            if pattern.search(text or ""):
                raise PlaygroundError(f"This looks like {what}. Use made-up customer details here.")


def estimate() -> dict:
    """What a run with AI should cost: both sides, from the recent average answer and its checks."""
    per, basis = DEFAULT_ANSWER_INR, "a default, until there is usage to average"
    try:
        with db.read() as c:
            row = c.execute("SELECT AVG(t) FROM (SELECT SUM(cost_inr) AS t FROM usage_ledger WHERE cost_inr > 0 "
                            "AND request_id IS NOT NULL GROUP BY request_id ORDER BY MAX(id) DESC LIMIT 200) AS recent").fetchone()
        if row and row[0]:
            per, basis = float(row[0]), "the average of recent answers"
    except Exception:
        pass
    return {"inr": round(per * SIDES, 2), "per_answer_inr": round(per, 2), "basis": basis}


def _rules(target: Optional[dict]) -> tuple:
    """(the published rules, the same with the target version in place of its rule)."""
    published = {k: rule_store.published(k) for k in rule_store.KINDS}
    if not target:
        return published, None
    rule = rule_store.get(target["rule_id"])
    version = next((v for v in rule["versions"] if v["version"] == target["version"]), None)
    if version is None:
        raise PlaygroundError("That version does not exist.", 404)
    kind = rule["kind"]
    draft = {"id": rule["id"], "name": rule["name"], "kind": kind, "version": version["version"], "spec": version["spec"]}
    return published, {**published, kind: [r for r in published[kind] if r["id"] != rule["id"]] + [draft]}


def _lenders(prep) -> List[dict]:
    rows = prep.profile.eligibility if prep.profile else []
    return [{"lender": r["lender"], "band": r.get("band"), "label": r.get("label"),
             "reasons": r.get("failed") or r.get("missing") or r.get("deviations") or []} for r in rows]


def _calculations(prep) -> str:
    if prep.profile and prep.profile.calc:
        return str(prep.profile.calc.get("scenario_table") or prep.profile.calc.get("table") or prep.profile.calc.get("reason") or "")
    return prep.calculation.section()[1] if prep.calculation else ""


def _side(question: str, fields: Dict[str, str], rules: dict, use_ai: bool) -> dict:
    from app.rag import chat
    with context.previewing(rules):
        prep = chat.preview_prep(question, fields)
        out = {"response_rule": prep.instructions.trace() if prep.instructions else None,
               "rule_text": prep.instructions.text if prep.instructions else "",
               "lender_rule": prep.lender_plan.trace() if prep.lender_plan else None,
               "order_note": prep.lender_plan.note if prep.lender_plan else "", "lenders": _lenders(prep),
               "bankers": [{"lender": b.lender, "name": b.name} for b in (prep.bankers.top if prep.bankers else [])],
               "evidence": [{"ref": r.get("ref"), "title": r.get("title"), "page": r.get("page")} for r in prep.refs],
               "calculations": _calculations(prep), "app_reply": prep.direct or "", "not_found": prep.not_found,
               "answer": None, "verification": None, "lender_issues": []}
        if use_ai and not prep.direct and not prep.not_found:
            out.update(chat.preview_answer(prep))
    return out


def run(question: str, fields: Optional[Dict[str, str]] = None, target: Optional[dict] = None, use_ai: bool = False,
        accepted_cost: bool = False) -> dict:
    """{before, after}: the question under the published rules, and under the target version (after is None without one)."""
    fields = {k: v for k, v in (fields or {}).items() if v not in (None, "")}
    refuse_real_data(question, *map(str, fields.values()))
    if use_ai and not accepted_cost:
        raise PlaygroundError("Accept the estimated cost first.")
    try:
        published, changed = _rules(target)
    except rule_store.RuleError as e:
        raise PlaygroundError(str(e), e.status)
    return {"before": _side(question, fields, published, use_ai),
            "after": _side(question, fields, changed, use_ai) if changed else None, "used_ai": use_ai}


def stats(limit: int = 300) -> dict:
    """Counts from recent New Chat traces the admin screens have nowhere else: conflicts between rules, validation
    failures and unverified answers. Only turns made with the engine recording are counted."""
    import json
    counts = {"turns": 0, "rule_conflicts": 0, "validation_failures": 0, "not_verified": 0, "rules_applied": 0}
    with closing(db.connect()) as c:
        rows = c.execute("SELECT data FROM rag_traces WHERE origin=? ORDER BY ts DESC LIMIT ?", ("chat", limit)).fetchall()
    for r in rows:
        turn = json.loads(r["data"] or "{}").get("intelligence")
        if not turn:
            continue
        counts["turns"] += 1
        counts["rule_conflicts"] += bool(turn.get("resolutions"))
        counts["rules_applied"] += bool(turn.get("rule_versions"))
        counts["validation_failures"] += turn.get("verification") == "Insufficient Evidence"
        counts["not_verified"] += turn.get("verification") == "Not Verified"
    return {**counts, "engine": context.mode(), "of_latest": limit}
