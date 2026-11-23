"""Stage 4 of the 21-point loan checklist: what the Checklist tab reads (checklist.view via POST /api/checklist),
the deterministic "what is still pending?" reply in New Chat, and the switch. Fictitious sample lenders only."""
import uuid

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app
from app.rag import chat
from app.rag import checklist as cl
from app.rag import checklist_flow as cf
from app.rag import rules
from tests.test_checklist_flow import walk
from tests.test_workflow_routing import HL

NOTE = "Indicative only. Not a sanction. The lender makes the final decision."


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setattr(get_settings(), "loan_checklist", "on")


@pytest.fixture(scope="module")
def user():
    c = TestClient(app)
    r = c.post("/api/auth/register", json={"email": f"cl-{uuid.uuid4().hex[:8]}@example.com",
                                           "name": "Checklist User", "password": "correct-horse"})
    assert r.status_code == 200, r.text
    return c


# ------------------------------------------------------------------ the tab's data
def test_before_any_detail_the_tab_lists_what_applies(on):
    v = cl.view({"loan_type": "Home Loan"})
    assert v["enabled"] and not v["ready"] and v["loan_type"] == "Home Loan" and v["note"] == NOTE
    assert {c["id"] for c in v["checkpoints"]} >= set(range(1, 13)) - {9}      # 9 (facility type): business loans
    assert all(c["customer"] == {} or "Loan type" in c["customer"] for c in v["checkpoints"])


def test_no_loan_type_gives_an_empty_tab(on):
    v = cl.view({})
    assert v["lenders"] == [] and v["asks"] == [] and not v["ready"]


def test_a_full_case_lists_every_lender_in_the_recommendation_order(on):
    case, _, _ = walk("Home Loan", "Salaried")
    v = cl.view(case)
    assert v["ready"] and v["lenders"]
    for lender in v["lenders"]:
        assert [r["id"] for r in lender["checkpoints"]] == list(range(1, 22))
        assert all("checks" not in r for r in lender["checkpoints"])           # engine internals stay on the server
        s = lender["summary"]
        assert s["met"] <= s["applicable"]
        assert lender["status_label"]
    # same order as the rules engine after the partner's preferences
    from app.intelligence import preference
    order = [m["program_id"] for m in preference.for_programs(rules.match(case), case)[0]]
    assert [l["program_id"] for l in v["lenders"]] == order


def test_a_rule_not_loaded_is_never_met_and_never_failed(on):
    case, _, _ = walk("Home Loan", "Salaried")
    for lender in cl.view(case)["lenders"]:
        rows = [r["result"] for r in lender["checkpoints"]]
        s = lender["summary"]
        assert s["rule_not_loaded"] == rows.count("rule_not_loaded")
        assert s["met"] == rows.count("met") and s["not_met"] == rows.count("not_met")


def test_do_not_know_is_never_met_and_appears_under_details_to_ask(on):
    case, _, _ = walk("Home Loan", "Salaried", {"enquiries_6m": cf.DO_NOT_KNOW})
    v = cl.view(case)
    open_ids = {(l["lender"], r["id"]) for l in v["lenders"] if l["status"] != "Not Suitable"
                for r in l["checkpoints"] if r["result"] == "needs_detail"}
    for l in v["lenders"]:
        cp6 = next(r for r in l["checkpoints"] if r["id"] == 6)
        if cp6["lender"]:                                   # this lender has an enquiries/CIBIL rule loaded
            assert cp6["result"] != "met" or "Enquiries" not in " ".join(cp6["lender"]), cp6
    asked = {(name, a["id"]) for a in v["asks"] for name in a["lenders"]}
    assert asked == open_ids                                # every open item is listed once per lender, nothing else
    counts = [len(a["lenders"]) for a in v["asks"]]
    assert counts == sorted(counts, reverse=True)           # the detail most lenders need comes first


def test_the_view_is_the_same_for_the_same_case(on):
    case, _, _ = walk("Personal Loan", "Salaried")
    assert cl.view(case) == cl.view(dict(case))


# ------------------------------------------------------------------ "what is still pending?"
@pytest.mark.parametrize("q", ["What is still pending?", "what's pending", "details to ask?", "kya baaki hai",
                               "pending details for this case"])
def test_pending_questions_are_answered_from_the_checklist(on, q):
    text = cl.pending_reply(q, dict(HL))
    assert text and text.startswith("**Still to confirm for this case**") and NOTE in text
    assert "Checklist" in text


@pytest.mark.parametrize("q", ["What is HDFC's maximum FOIR for LAP?", "explain the CIBIL rule", "hi"])
def test_other_questions_are_not_taken(on, q):
    assert cl.pending_reply(q, dict(HL)) is None


def test_no_case_or_switch_off_means_no_checklist_reply(monkeypatch):
    monkeypatch.setattr(get_settings(), "loan_checklist", "on")
    assert cl.pending_reply("what is still pending?", None) is None
    assert cl.pending_reply("what is still pending?", {}) is None
    for mode in ("off", "shadow"):
        monkeypatch.setattr(get_settings(), "loan_checklist", mode)
        assert cl.pending_reply("what is still pending?", dict(HL)) is None


def test_the_chat_stream_answers_pending_without_the_model(on, monkeypatch):
    def boom(*a, **k):
        raise AssertionError("no model call for a checklist question")
    monkeypatch.setattr(chat, "_llm", boom)
    events = list(chat.stream("kb", "what is still pending?", case=dict(HL)))
    assert events[0][0] == "token" and events[0][1].startswith("**Still to confirm")
    assert events[-1] == ("sources", [])


# ------------------------------------------------------------------ POST /api/checklist
def test_the_route_needs_a_signed_in_user(on):
    r = TestClient(app).post("/api/checklist", json={"case": dict(HL)})
    assert r.status_code == 401


def test_the_route_is_absent_with_the_switch_off(user, monkeypatch):
    for mode in ("off", "shadow"):
        monkeypatch.setattr(get_settings(), "loan_checklist", mode)
        assert user.post("/api/checklist", json={"case": dict(HL)}).status_code == 404


def test_the_route_returns_the_view(on, user):
    r = user.post("/api/checklist", json={"case": dict(HL)})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["loan_type"] == "Home Loan" and body["note"] == NOTE and body["lenders"]
    assert body == cl.view(dict(HL))


def _typed_case():
    """A signed-in partner's chat with a loan case typed in it (case memory), as test_case_memory does."""
    from app.rag import case_memory
    from app.services import loan_cases
    from tests.test_case_memory import LAP, _client
    c, u, cid = _client()
    for q in (LAP, "Customer monthly income is 2 lakh", "Property value is 1 crore. The property is commercial.",
              "CIBIL 750, age 45, needs 60 lakh"):
        case_memory.resolve(q, u["id"], cid).commit()
    return c, cid, loan_cases.cases(u["id"], cid)[0].id


def test_a_typed_loan_case_has_its_checklist_for_its_owner_only(on):
    c, cid, case_id = _typed_case()
    r = c.get(f"/api/conversations/{cid}/cases/{case_id}/checklist")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["loan_type"] == "LAP" and body["note"] == NOTE and body["lenders"]
    assert c.get(f"/api/conversations/{cid}/cases/no-such-case/checklist").status_code == 404
    other = TestClient(app)
    other.post("/api/auth/register", json={"email": f"cl-o-{uuid.uuid4().hex[:8]}@example.com",
                                           "name": "Other", "password": "correct-horse"})
    assert other.get(f"/api/conversations/{cid}/cases/{case_id}/checklist").status_code == 404
    assert TestClient(app).get(f"/api/conversations/{cid}/cases/{case_id}/checklist").status_code == 401


def test_a_typed_loan_case_checklist_is_absent_with_the_switch_off(monkeypatch):
    c, cid, case_id = _typed_case()
    monkeypatch.setattr(get_settings(), "loan_checklist", "off")
    assert c.get(f"/api/conversations/{cid}/cases/{case_id}/checklist").status_code == 404


# ------------------------------------------------------------------ the recommendation
def test_the_result_carries_the_top_lenders_counts_and_details_to_ask(on):
    from app.rag import workflow
    case = {**HL, "enquiries_6m": cf.DO_NOT_KNOW}
    out = workflow.run_recommendation(case)
    assert out["top_lender"], out.get("status")
    brief = out.get("checklist")
    assert brief and brief["lender"] == out["top_lender"]
    top = next(l for l in cl.view(case)["lenders"] if l["program_id"] == brief["program_id"])
    assert brief["summary"] == top["summary"]
    assert brief["asks"] == [r["ask"] for r in top["checkpoints"] if r["result"] == "needs_detail" and r.get("ask")]


def test_no_top_lender_means_no_checklist_summary(on):
    from app.rag import workflow
    out = workflow.run_recommendation({**HL, "cibil": "560", "overdue": "Yes"})
    assert out.get("top_lender") or "checklist" not in out


@pytest.mark.parametrize("mode", ["off", "shadow"])
def test_the_result_is_unchanged_with_the_switch_not_on(monkeypatch, mode):
    from app.rag import workflow
    monkeypatch.setattr(get_settings(), "loan_checklist", mode)
    assert "checklist" not in workflow.run_recommendation(dict(HL))


def test_health_says_whether_the_tab_is_on(monkeypatch):
    c = TestClient(app)
    monkeypatch.setattr(get_settings(), "loan_checklist", "off")
    assert c.get("/api/health").json()["loan_checklist"] is False
    monkeypatch.setattr(get_settings(), "loan_checklist", "on")
    assert c.get("/api/health").json()["loan_checklist"] is True
