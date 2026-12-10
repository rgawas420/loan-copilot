"""Knowledge gaps Stage 6: the dashboard and gap conversion (app/services/kg_dashboard.py, /api/admin/kg/summary,
/gaps; KNOWLEDGE_GAPS_PROMPT.md phase 7). Counts and filters (lender, loan type, location, gap type, status); a gap
turned into a KB or policy task, a policy facts CSV (values blank, waiting for approval once imported), an INACTIVE
retrieval test and a rules golden case draft (pending_review); admins only."""
import csv
import io
import uuid

import pytest
import yaml

from app.core.config import get_settings
from app.services import answer_log, kg_dashboard, rag_debug
from app.services import knowledge_gaps as kg
from app.services import verification_requests as vr
from tests.test_support import _admin, _user


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setattr(get_settings(), "knowledge_gaps", "on")
    kg.init_db()


def _gap(lender, gap_type=kg.LENDER_POLICY_MISSING, loan_type="Home Loan", fields=("ltv", "rate"), city="Pune",
         times=1):
    for _ in range(times):
        items = kg.begin()
        kg._note(gap_type, lender, loan_type, list(fields), "test", location=city, items=items)
        kg.flush({"id": 1}, items, "chat")
    return kg.gaps(lender=lender, gap_type=gap_type)[0]


def test_summary_counts_and_filters(on):
    a, _ = _admin()
    tag = uuid.uuid4().hex[:6]
    hot, cold = f"Hotbank {tag}", f"Coldbank {tag}"
    _gap(hot, times=3, city="Nashik")
    _gap(cold, loan_type="LAP", city="Pune")
    _gap(cold, kg.RETRIEVAL_FAILURE, loan_type="LAP", fields=())
    s = a.get("/api/admin/kg/summary", params={"lender": hot}).json()
    assert s["gaps"]["open"] == 1 and s["top_missing"][0]["lender"] == hot and s["top_missing"][0]["hits"] == 3
    s = a.get("/api/admin/kg/summary", params={"lender": cold}).json()
    assert s["retrieval_failures"] == 1 and s["gaps"]["total"] == 2
    assert {x["loan_type"] for x in s["loan_types"]} == {"LAP"}
    s = a.get("/api/admin/kg/summary", params={"location": "nashik", "lender": hot}).json()
    assert s["gaps"]["total"] == 1
    assert a.get("/api/admin/kg/summary", params={"location": "nashik", "lender": cold}).json()["gaps"]["total"] == 0
    rows = a.get("/api/admin/kg/gaps", params={"lender": hot}).json()["gaps"]
    assert rows[0]["locations"] == ["Nashik"] and rows[0]["type_label"] == "Lender policy missing"
    assert a.get("/api/admin/kg/gaps", params={"gap_type": "NOPE"}).status_code == 422


def test_requests_are_counted_by_stage(on):
    a, au = _admin()
    vr.create({"id": au["id"], "role": "admin"}, f"Stagebank {uuid.uuid4().hex[:6]}", "Home Loan")
    s = a.get("/api/admin/kg/summary").json()
    assert s["requests"]["pending"] >= 1 and set(s["requests"]) == {"pending", "under_review", "waiting_for_admin",
                                                                      "verified", "published"}


def test_dismiss_needs_a_reason_and_hides_the_gap(on):
    a, _ = _admin()
    lender = f"Dismissbank {uuid.uuid4().hex[:6]}"
    g = _gap(lender)
    assert a.post(f"/api/admin/kg/gaps/{g['id']}/status", json={"status": "dismissed"}).status_code == 422
    d = a.post(f"/api/admin/kg/gaps/{g['id']}/status", json={"status": "dismissed", "note": "Lender closed"}).json()
    assert d["status"] == "dismissed" and d["resolution_note"] == "Lender closed"
    assert a.get("/api/admin/kg/gaps", params={"lender": lender}).json()["gaps"] == []     # hidden by default
    assert len(a.get("/api/admin/kg/gaps", params={"lender": lender, "status": "dismissed"}).json()["gaps"]) == 1


def test_conversions(on):
    a, _ = _admin()
    lender = f"Convertbank {uuid.uuid4().hex[:6]}"
    g = _gap(lender, fields=("ltv", "rate", "not_a_field"))
    url = f"/api/admin/kg/gaps/{g['id']}/convert"

    task = a.post(url, json={"kind": "policy_task"}).json()
    assert task["ref"].startswith("task #")
    t = [x for x in answer_log.tasks(kind="policy") if x["lender"] == lender][0]
    assert t["loan_type"] == "Home Loan" and "ltv, not_a_field, rate" in t["detail"]

    out = a.post(url, json={"kind": "facts_csv"}).json()
    rows = list(csv.DictReader(io.StringIO(out["text"])))
    assert [r["fact"] for r in rows] == ["ltv", "roi"]                       # the columns' fact kinds; unknown dropped
    assert all(r["lender"] == lender and r["product"] == "Home Loan" and r["value"] == "" for r in rows)

    test = a.post(url, json={"kind": "retrieval_test"}).json()
    gid = int(test["ref"].split("#")[1].split()[0])
    saved = [x for x in rag_debug.golden_list() if x["id"] == gid][0]
    assert saved["active"] == 0 and lender in saved["question"]               # never runs until completed
    assert gid not in {x["id"] for x in rag_debug.golden_list(active_only=True)}
    rag_debug.golden_delete(gid)

    case = a.post(url, json={"kind": "golden_case"}).json()
    parsed = yaml.safe_load(case["text"])[0]
    assert parsed["pending_review"] is True and parsed["base"] == "hl_salaried"
    assert parsed["expect"]["lender_status"] == {lender: "Possible - Credit Check Required"}
    assert "POLICY_NOT_AVAILABLE" in parsed["notes"]
    assert parsed["expect"]["lender_status_code"] == {lender: "POLICY_NOT_AVAILABLE"}
    from evals.run_evals import OPTIONAL                     # a field the golden checker knows
    assert set(parsed["expect"]) <= {"status", "lender", *OPTIONAL}

    d = a.get(f"/api/admin/kg/gaps/{g['id']}").json()
    assert [c["kind"] for c in d["conversions"]] == ["policy_task", "facts_csv", "retrieval_test", "golden_case"]
    assert a.post(url, json={"kind": "nope"}).status_code == 422


def test_a_gap_without_policy_fields_has_no_facts_csv(on):
    a, _ = _admin()
    g = _gap(f"Nofields {uuid.uuid4().hex[:6]}", kg.RETRIEVAL_FAILURE, fields=())
    assert a.post(f"/api/admin/kg/gaps/{g['id']}/convert", json={"kind": "facts_csv"}).status_code == 422


def test_dashboard_is_for_admins_only(on):
    _admin()
    m, mu = _user("Desk")
    from app.services import accounts
    accounts.update_user(mu["id"], -1, role="support_manager")
    for path in ("/api/admin/kg/summary", "/api/admin/kg/gaps"):
        assert m.get(path).status_code == 403
