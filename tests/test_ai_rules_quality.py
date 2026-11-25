"""Response instructions stage 5 (RESPONSE_INSTRUCTIONS_PROMPT.md): how each rule's answers did, from the traces kept
and partner feedback, against answers to the same kind of question that no rule shaped. Seeded traces only."""
import json
import uuid
from contextlib import closing
from datetime import datetime, timedelta, timezone

import pytest

from app.intelligence import quality
from app.intelligence import rule_store as store
from app.services import db, feedback, rag_debug
from tests.test_ai_rules import BASE, _account, empty  # noqa: F401  (the fixture empties the rule tables)

SECTIONS = ["Code", "Notes"]


def _clear():
    with closing(db.connect()) as c:
        c.execute("DELETE FROM rag_traces")
        c.execute("DELETE FROM answer_feedback")


@pytest.fixture(autouse=True)
def clean_traces():
    """Seeded traces before and after: later tests read rag_traces too (evals/build_golden_review.py)."""
    rag_debug.init_db()
    feedback.init_db()
    _clear()
    yield
    _clear()


def _trace(intent="customer_case", product="Home Loan", rule=None, layout=None, verification="Conditional",
           words=100, rating=None, shadow=None, rewritten=False, days_ago=1):
    tid = uuid.uuid4().hex[:16]
    data = {"answer": "word " * words,
            "intelligence": {"chat_type": "new_chat", "intent": intent, "product": product, "verification": verification,
                             "rule_versions": {rule: 1} if rule else {}}}
    if rule:
        data["response_rule"] = {"rule_versions": {rule: 1}, "name": "R", **({"layout": layout} if layout else {})}
    if shadow:
        data["response_rule_shadow"] = shadow
    if rewritten:
        data["generation"] = {"correction": {"before": {"layout_issues": ["order"]}}}
    ts = (datetime.now(timezone.utc) - timedelta(days=days_ago)).isoformat()
    with closing(db.connect()) as c:
        c.execute("INSERT INTO rag_traces(id, ts, origin, mode, question, data) VALUES (?,?,?,?,?,?)",
                  (tid, ts, "chat", "kb", "Seeded quality question", json.dumps(data)))
        if rating:
            c.execute("INSERT INTO answer_feedback(user_id, conversation_id, message_id, rating, trace_id, created) "
                      "VALUES (?,?,?,?,?,?)", (1, uuid.uuid4().hex, uuid.uuid4().hex, rating, tid, ts))
    return tid


def _rule(rid="r1", name="HL layout", **conditions):
    cond = {"chat_types": [], "products": [], "intents": [], "customer_profiles": [], **conditions}
    return {"id": rid, "kind": "response", "name": name, "spec": {"conditions": cond}}


def test_a_rules_answers_against_the_baseline():
    rule = _rule(intents=["customer_case"], products=["Home Loan"])
    followed = {"rewrite": False, "missing": []}
    _trace(rule="r1", layout=followed, rating="up", words=120)
    _trace(rule="r1", layout={"rewrite": True, "missing": ["Notes"]}, rating="down", words=200, rewritten=True)
    _trace(rule="r1", layout=followed, verification="Insufficient Evidence", words=100)
    _trace(rating="down", words=300)                                      # same kind, no rule: baseline
    _trace(rating="up", words=300)
    _trace(product="LAP", rating="down")                                  # another product: not the baseline
    q = quality.per_rule([rule])["r1"]
    r, b = q["rule"], q["baseline"]
    assert (r["answers"], r["up"], r["down"], r["thumbs_up_share"]) == (3, 1, 1, 0.5)
    assert r["layout_checked"] == 3 and r["layout_followed_share"] == 0.667 and r["layout_rewrites"] == 1
    assert r["often_missing"] == ["Notes"] and r["avg_words"] == 140 and r["insufficient_share"] == 0.333
    assert (b["answers"], b["thumbs_up_share"], b["avg_words"]) == (2, 0.5, 300)


def test_old_answers_fall_outside_the_period():
    _trace(rule="r1", days_ago=40)
    assert quality.per_rule([_rule()], days=30)["r1"]["rule"]["answers"] == 0


def test_a_shadow_drafts_turns_are_counted_apart():
    _trace(shadow={"rule": "HL layout", "version": 2, "layout": {"rewrite": False, "missing": []}})
    q = quality.per_rule([_rule()])["r1"]
    assert q["shadow"]["answers"] == 1 and q["shadow"]["layout_followed_share"] == 1.0 and q["rule"]["answers"] == 0


def test_a_lender_rule_counts_its_answers_without_a_baseline():
    lender = {"id": "l1", "kind": "lender", "name": "Banks first", "spec": {"conditions": {}}}
    tid = _trace(rating="up")
    with closing(db.connect()) as c:                                      # applied as a lender rule
        row = c.execute("SELECT data FROM rag_traces WHERE id=?", (tid,)).fetchone()
        data = json.loads(row["data"])
        data["intelligence"]["rule_versions"] = {"l1": 1}
        c.execute("UPDATE rag_traces SET data=? WHERE id=?", (json.dumps(data), tid))
    q = quality.per_rule([lender])["l1"]
    assert q["rule"]["answers"] == 1 and q["rule"]["up"] == 1 and q["baseline"]["answers"] == 0


def test_the_quality_api_reads_the_live_version():
    c, _ = _account()
    r = c.post(BASE, json={"kind": "response", "name": "Quality rule", "spec": {
        "conditions": {"intents": ["customer_case"]}, "instructions": "Show the EMI first."}}).json()
    _trace(rule=r["id"], rating="up")
    body = c.get(f"{BASE}/quality?kind=response").json()
    assert body["days"] == 30 and body["rules"][r["id"]]["rule"]["answers"] == 1
    u, _ = _account(admin=False)
    assert u.get(f"{BASE}/quality").status_code in (401, 403)
