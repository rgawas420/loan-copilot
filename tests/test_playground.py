"""The AI Playground (app/intelligence/playground.py): a draft is tried without being published, nothing is stored, the free
preview calls no model, a run with AI needs the cost accepted, and only admins reach it."""
import uuid
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

import app.rag.bankers as bankers_mod
import app.rag.chat as chat
import app.rag.retrieval as retrieval
from app.core.config import get_settings
from app.intelligence import context, playground as pg, rule_store as store
from app.main import app
from app.rag import lender_eligibility as le, live_check
from app.rag.policies import Program
from app.services import accounts, db, rag_debug
from tests.test_chat_stream import DOCS, FakeLLM
from tests.test_profile import AUG, _match

BASE = "/api/admin/ai-rules"
WORDING = "Open with one line on repayment capacity."
DETAILS = {"loan_type": "Home Loan", "employment": "Salaried", "monthly_income": "150000", "loan_amount": "30 lakh",
           "cibil": "760", "existing_emi": "0", "property_location": "Pune"}
TABLES = ("rag_traces", "recommendations", "loan_cases", "answer_log", "usage_ledger", "conversations")


@pytest.fixture(autouse=True)
def world(monkeypatch):
    store.init_db()
    with db.read() as c:
        for t in ("ai_rules", "ai_rule_versions", "ai_rule_events"):
            c.execute(f"DELETE FROM {t}")
    monkeypatch.setattr(retrieval, "vector_hits", lambda q, k, lt, banks=None: [(DOCS[0], 0.8)])
    monkeypatch.setattr(retrieval, "keyword_hits", lambda q, k, exact: [])
    monkeypatch.setattr(retrieval, "bank_keyword_hits", lambda q, k, banks: [])
    monkeypatch.setattr(retrieval, "raw_hits", lambda q, k: [])
    monkeypatch.setattr(bankers_mod, "find", lambda *a, **k: _match([
        (AUG, f"Lender Name: {n} | Type of Loan: Home Loan | City*: Pune | Bank/ NBFC RM Name: RM {i} | "
              f"Bank/ NBFC RM Contact No: 98765{i:05d}") for i, n in enumerate(("Axis Bank", "HDFC Bank"))]))
    yield


def _no_model(monkeypatch):
    def fail(*a, **k):
        pytest.fail("a model was asked")
    monkeypatch.setattr(chat, "get_llm", fail)
    monkeypatch.setattr(chat, "_llm", fail)


def _rows():
    with closing(db.connect()) as c:
        return {t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in TABLES}


def _draft(name="Draft", kind="response", **spec):
    spec = spec or {"instructions": WORDING, "conditions": {"chat_types": ["new_chat"]}}
    return store.create(kind, name, spec, "a@b.c")


def _live(name="Live", kind="response", **spec):
    r = _draft(name, kind, **spec)
    return store.publish(r["id"], 1, 1, "a@b.c")


def test_a_draft_is_tried_without_publishing_and_with_the_engine_off(monkeypatch):
    _no_model(monkeypatch)
    monkeypatch.setattr(get_settings(), "ai_engine", "off")
    r = _draft()
    out = pg.run("Axis home loan code?", target={"rule_id": r["id"], "version": 1})
    assert out["before"]["response_rule"] is None and WORDING not in out["before"]["rule_text"]
    assert out["after"]["response_rule"]["rule_versions"] == {r["id"]: 1} and WORDING in out["after"]["rule_text"]
    assert store.in_force("response") == [] and store.get(r["id"])["status"] == "draft"
    assert context.mode() == "off"                                     # the preview ended with the call


def test_a_draft_replaces_its_own_live_version_on_the_after_side(monkeypatch):
    _no_model(monkeypatch)
    r = _live(instructions="Old wording.", conditions={"chat_types": ["new_chat"]})
    d = store.save_draft(r["id"], {"instructions": WORDING, "conditions": {"chat_types": ["new_chat"]}}, "a@b.c")
    out = pg.run("Axis home loan code?", target={"rule_id": d["id"], "version": 2})
    assert "Old wording." in out["before"]["rule_text"] and WORDING not in out["before"]["rule_text"]
    assert WORDING in out["after"]["rule_text"] and "Old wording." not in out["after"]["rule_text"]


def test_a_lender_preference_is_compared_side_by_side(monkeypatch):
    _no_model(monkeypatch)
    from app.intelligence import preference
    programs = [Program(id=n, lender=n, name=n, loan_type="Home Loan", foir=.5, roi=9, tenure_years=20, min_cibil=700)
                for n in ("Axis Bank", "HDFC Bank")]
    monkeypatch.setattr(le, "programs_for", lambda lt: programs)
    r = _draft("Order", "lender", lenders=["HDFC Bank"], conditions={"products": ["Home Loan"]})
    out = pg.run("Which lenders suit?", DETAILS, {"rule_id": r["id"], "version": 1})
    assert [x["lender"] for x in out["before"]["lenders"]] == ["Axis Bank", "HDFC Bank"]
    assert [x["lender"] for x in out["after"]["lenders"]] == ["HDFC Bank", "Axis Bank"]
    assert {x["band"] for x in out["after"]["lenders"]} == {x["band"] for x in out["before"]["lenders"]}
    assert "9paisa's own preference" in out["after"]["order_note"] and out["before"]["lender_rule"] == {}
    assert preference.plan_for({}) is None                              # nothing left switched on


def test_a_preview_stores_nothing_and_calls_no_model(monkeypatch):
    _no_model(monkeypatch)
    r = _draft()
    before = _rows()
    out = pg.run("Which lenders suit?", DETAILS, {"rule_id": r["id"], "version": 1})
    assert _rows() == before and out["used_ai"] is False and out["before"]["answer"] is None


def test_a_run_with_ai_needs_the_cost_accepted(monkeypatch):
    _no_model(monkeypatch)
    with pytest.raises(pg.PlaygroundError, match="cost"):
        pg.run("Axis home loan code?", use_ai=True)


def test_a_run_with_ai_stores_nothing_and_goes_through_the_checks(monkeypatch):
    llm = FakeLLM(("Axis code is 6159MUM [S1].",))
    llm.invoke = lambda msgs: type("R", (), {"content": "".join(llm.pieces)})()
    monkeypatch.setattr(chat, "_llm", lambda required=True: llm)
    monkeypatch.setattr(live_check, "enabled", lambda: False)
    before = _rows()
    out = pg.run("Axis home loan code?", use_ai=True, accepted_cost=True)
    assert "6159MUM" in out["before"]["answer"] and out["before"]["verification"]["status"]
    assert _rows() == before


@pytest.mark.parametrize("text,what", [("Customer PAN ABCDE1234F", "PAN"), ("Aadhaar 1234 5678 9012", "Aadhaar"),
                                       ("Call 9876543210", "mobile"), ("mail rahul@example.com", "email")])
def test_real_looking_details_are_refused(text, what):
    with pytest.raises(pg.PlaygroundError, match=what):
        pg.run(text)
    with pytest.raises(pg.PlaygroundError, match=what):
        pg.run("A question", {"employment": text})


def test_ordinary_figures_pass():
    pg.refuse_real_data("Income 1,50,000, loan 98,00,000, CIBIL 845, pin 411001")


def test_the_estimate_counts_both_sides():
    e = pg.estimate()
    # both figures are rounded from the same unrounded average (e.g. 1.966: 1.97 per answer, 3.93 for both sides),
    # so the total can differ from twice the rounded per-answer figure by a paisa; the average depends on what
    # earlier tests left in the shared ledger
    assert abs(e["inr"] - e["per_answer_inr"] * 2) <= 0.011 and e["basis"]


def _admin(admin=True):
    c = TestClient(app)
    u = c.post("/api/auth/register", json={"email": f"pg-{uuid.uuid4().hex[:8]}@example.com", "name": "A",
                                           "password": "correct-horse"}).json()["user"]
    accounts.update_user(u["id"], -1, role="admin" if admin else "user")
    return c, u


def test_only_admins_reach_the_playground_and_its_figures():
    _admin()                                    # the very first account stays an admin
    partner, _ = _admin(admin=False)
    for method, url, body in (("post", f"{BASE}/playground", {"question": "abc"}), ("get", f"{BASE}/playground/estimate", None),
                              ("get", f"{BASE}/stats", None)):
        r = getattr(partner, method)(url, **({"json": body} if body else {}))
        assert r.status_code == 403
    assert TestClient(app).post(f"{BASE}/playground", json={"question": "abc"}).status_code == 401


def test_the_api_runs_a_preview_and_reports_errors_plainly(monkeypatch):
    _no_model(monkeypatch)
    c, _ = _admin()
    r = _draft()
    ok = c.post(f"{BASE}/playground", json={"question": "Axis home loan code?", "target": {"rule_id": r["id"], "version": 1}})
    assert ok.status_code == 200 and ok.json()["after"]["response_rule"]
    assert c.post(f"{BASE}/playground", json={"question": "Call 9876543210"}).status_code == 400
    assert c.post(f"{BASE}/playground", json={"question": "abc", "target": {"rule_id": r["id"], "version": 9}}).status_code == 404
    assert c.post(f"{BASE}/playground", json={"question": "abc", "target": {"rule_id": "nope", "version": 1}}).status_code == 404
    assert c.post(f"{BASE}/playground", json={"question": "abc", "use_ai": True}).status_code == 400


def test_discarding_a_draft_keeps_the_live_version():
    c, _ = _admin()
    r = _live()
    store.save_draft(r["id"], {"instructions": "Newer.", "conditions": {}}, "a@b.c")
    out = c.delete(f"{BASE}/{r['id']}/draft").json()["rule"]
    assert [v["version"] for v in out["versions"]] == [1] and out["live_version"] == 1
    assert c.delete(f"{BASE}/{r['id']}/draft").status_code == 409
    assert store.history(r["id"])[0]["action"] == "draft_discarded"


def test_discarding_the_only_draft_removes_the_rule():
    c, _ = _admin()
    r = _draft()
    assert c.delete(f"{BASE}/{r['id']}/draft").json()["rule"] is None
    assert store.listing("response") == []


def test_the_stats_count_recorded_turns_only(monkeypatch):
    c, _ = _admin()
    monkeypatch.setattr(get_settings(), "ai_engine", "shadow")
    rag_debug.record({"mode": "kb", "question": "q", "route": "x", "state": {"verification": {"status": "Not Verified"}}}, None, "chat")
    s = c.get(f"{BASE}/stats").json()
    assert s["engine"] == "shadow" and s["turns"] >= 1 and s["not_verified"] >= 1


