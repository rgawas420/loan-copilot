"""How each AI rule's answers did (RESPONSE_INSTRUCTIONS_PROMPT.md stage 5): from the New Chat traces still kept
(rag_traces, trimmed to RAG_TRACE_KEEP) and partner feedback (answer_feedback, joined on the trace id). Code only.

For a rule: answers it shaped, thumbs up / down, how often the answer followed its sections (RESPONSE_RULES_V2's
check), rewrites the layout needed, average length, "Insufficient Evidence" and "Not verified" shares, and the turns
its draft would have shaped in shadow. Each is compared with a baseline: answers to the same kind of question (the
rule's conditions) that no response rule shaped, over the same period."""
import json
from collections import defaultdict
from contextlib import closing
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

from app.intelligence import instructions
from app.services import db

INSUFFICIENT, NOT_VERIFIED = "Insufficient Evidence", "Not Verified"


def _blank() -> dict:
    return {"answers": 0, "up": 0, "down": 0, "words": 0, "insufficient": 0, "not_verified": 0,
            "layout_checked": 0, "layout_followed": 0, "rewrites": 0, "missing": defaultdict(int)}


def _add(m: dict, data: dict, rating: Optional[str], layout: Optional[dict] = None):
    m["answers"] += 1
    if rating in ("up", "down"):
        m[rating] += 1
    m["words"] += len(str(data.get("answer") or "").split())
    v = (data.get("intelligence") or {}).get("verification")
    m["insufficient"] += v == INSUFFICIENT
    m["not_verified"] += v == NOT_VERIFIED
    if layout:
        m["layout_checked"] += 1
        m["layout_followed"] += not layout.get("rewrite")
        for s in layout.get("missing") or []:
            m["missing"][s] += 1


def _rewrote_layout(data: dict) -> bool:
    c = (data.get("generation") or {}).get("correction") or {}
    return bool((c.get("before") or {}).get("layout_issues"))


def _share(n: int, d: int) -> Optional[float]:
    return round(n / d, 3) if d else None


def _view(m: dict) -> dict:
    rated = m["up"] + m["down"]
    return {"answers": m["answers"], "up": m["up"], "down": m["down"], "thumbs_up_share": _share(m["up"], rated),
            "avg_words": round(m["words"] / m["answers"]) if m["answers"] else None,
            "insufficient_share": _share(m["insufficient"], m["answers"]),
            "not_verified_share": _share(m["not_verified"], m["answers"]),
            "layout_checked": m["layout_checked"], "layout_followed_share": _share(m["layout_followed"],
                                                                                   m["layout_checked"]),
            "layout_rewrites": m["rewrites"],
            "often_missing": [s for s, _ in sorted(m["missing"].items(), key=lambda x: -x[1])[:3]]}


def _turn(data: dict) -> Optional[instructions.Turn]:
    t = data.get("intelligence") or {}
    if not t.get("intent"):
        return None
    return instructions.Turn(t.get("chat_type") or "", t["intent"], t.get("product") or "")


def per_rule(rules: List[dict], days: int = 30, limit: int = 5000) -> Dict[str, dict]:
    """{rule id: {"rule", "baseline", "shadow", "since", "of"}} for the given rules (each {id, kind, name, spec}).
    The baseline is for response rules only (a lender rule changes order, not answers)."""
    since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    with closing(db.connect()) as c:
        rows = c.execute("SELECT id, data FROM rag_traces WHERE origin=? AND ts>=? ORDER BY ts DESC LIMIT ?",
                         ("chat", since, limit)).fetchall()
        ratings = {r["trace_id"]: r["rating"] for r in c.execute(
            "SELECT trace_id, rating FROM answer_feedback WHERE trace_id IS NOT NULL AND created>=?", (since,))}
    out = {r["id"]: {"rule": _blank(), "baseline": _blank(), "shadow": _blank(), "since": since[:10],
                     "of": len(rows)} for r in rules}
    by_name = {r["name"]: r["id"] for r in rules if r["kind"] == "response"}
    response = [r for r in rules if r["kind"] == "response"]
    for row in rows:
        try:
            data = json.loads(row["data"] or "{}")
        except ValueError:
            continue
        rating = ratings.get(row["id"])
        used = (data.get("intelligence") or {}).get("rule_versions") or {}
        resp = data.get("response_rule") or {}
        for rid in used:
            if rid in out:
                _add(out[rid]["rule"], data, rating, resp.get("layout") if rid in (resp.get("rule_versions") or {}) else None)
                out[rid]["rule"]["rewrites"] += _rewrote_layout(data)
        shadow = data.get("response_rule_shadow") or {}
        if shadow.get("rule") in by_name:
            _add(out[by_name[shadow["rule"]]]["shadow"], data, rating, shadow.get("layout"))
        if not resp:                                    # answered with no response rule: the baseline
            turn = _turn(data)
            for r in response:
                if turn and instructions._matches(r["spec"], turn):
                    _add(out[r["id"]]["baseline"], data, rating)
    return {rid: {**{k: _view(v) for k, v in m.items() if k in ("rule", "baseline", "shadow")},
                  "since": m["since"], "of": m["of"]} for rid, m in out.items()}
