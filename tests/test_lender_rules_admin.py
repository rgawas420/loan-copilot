"""Admin > Lender rules (LENDER_RULES_PROMPT.md Stage 5): who may open it, seeding, the listing with last matches,
editing a draft, approve / reject / archive / restore / copy with the activity log, lender-name checks on lists,
"Try a case" on the active rules or the drafts (never logged), and the runs view (no case answers)."""
import uuid
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app
from app.services import accounts, screening

BASE = "/api/admin/lender-rules"


def _client(role=None, kind="partner"):
    c = TestClient(app)
    r = c.post("/api/auth/register", json={"email": f"lr-{uuid.uuid4().hex[:8]}@example.com", "name": "L",
                                           "password": "correct-horse", "account_type": kind})
    assert r.status_code == 200, r.text
    c.user_id = r.json()["user"]["id"]
    if role:
        accounts.update_user(c.user_id, -1, role=role)
    return c


@pytest.fixture
def clean(monkeypatch):
    screening.init_db()
    with closing(screening._conn()) as c:
        c.execute("DELETE FROM sr_items")
        c.execute("DELETE FROM sr_runs")
        c.commit()
    monkeypatch.setattr(get_settings(), "lender_rules", "admin")
    monkeypatch.setattr(screening, "_facts_lenders", lambda lt: set())


@pytest.fixture
def admin(clean):
    return _client("admin")


def _actions(user_id):
    with closing(accounts._conn()) as c:
        return [r["action"] for r in c.execute("SELECT action FROM activity WHERE user_id=? ORDER BY id", (user_id,))]


def _approve_all(c):
    items = c.get(BASE).json()["items"]
    for t in ("set", "rule"):                                  # lists first: a rule names lists that must exist
        for i in items:
            if i["item_type"] == t and i["status"] == "draft":
                assert c.post(f"{BASE}/items/{i['id']}/approve").status_code == 200


# ---------------------------------------------------------------------------------------------- access
def test_off_hides_everything_but_the_status(clean, monkeypatch):
    monkeypatch.setattr(get_settings(), "lender_rules", "off")
    c = _client("admin")
    assert c.get(f"{BASE}/status").json() == {"mode": "off"}
    assert c.get(BASE).status_code == 404
    assert c.post(f"{BASE}/try", json={"case": {}}).status_code == 404


@pytest.mark.parametrize("mode", ["shadow", "admin", "on"])
def test_admins_only_in_every_mode(clean, monkeypatch, mode):
    monkeypatch.setattr(get_settings(), "lender_rules", mode)
    assert _client().get(BASE).status_code == 403
    assert _client(kind="customer").get(f"{BASE}/runs").status_code == 403
    assert _client("admin").get(BASE).status_code == 200


# ---------------------------------------------------------------------------------------------- seed + listing
def test_seed_once_then_listed_as_drafts(admin):
    first = admin.get(BASE).json()
    assert first["seed_missing"] > 0 and first["items"] == []
    added = admin.post(f"{BASE}/seed").json()["added"]
    assert "rule:CIBIL_750_CLEAN" in added and "set:HL_OD" in added
    assert admin.post(f"{BASE}/seed").json()["added"] == []
    data = admin.get(BASE).json()
    assert data["seed_missing"] == 0
    assert {i["status"] for i in data["items"]} == {"draft"}
    assert "cibil_score" in {f["key"] for f in data["fields"]} and "between" in data["ops"]
    assert "lender_rules_seeded" in _actions(admin.user_id)


def test_last_matched_comes_from_the_runs(admin):
    admin.post(f"{BASE}/seed")
    _approve_all(admin)
    screening.screen({"loan_type": "Personal Loan", "cibil": "780", "overdue": "No", "settled": "No",
                      "overdue_6m": "0"})
    items = {(i["key"], i["status"]): i for i in admin.get(BASE).json()["items"]}
    act = items[("CIBIL_750_CLEAN", "active")]["activity"]
    assert act["count"] == 1 and act["last"]
    assert items[("HL_OD", "active")]["activity"] is None


# ---------------------------------------------------------------------------------------------- editing
RULE = {"name": "Test rule", "loan_types": ["Home Loan"], "priority": 10,
        "conditions": {"all": [{"field": "cibil_score", "op": ">=", "value": 760}]},
        "actions": {"category": "PRIME", "sets": ["T_SET"]}}
SET = {"type": "lenders", "name": "Test list", "loan_types": ["Home Loan"], "when": None,
       "rows": [{"lender": "HDFC Bank"}, {"lender": "HDFC"}, {"lender": "Zyxw Finance"}], "note": ""}


def test_create_edit_approve_archive_restore_copy(admin):
    s = admin.post(f"{BASE}/items", json={"item_type": "set", "key": "t set", "body": SET, "source": "test.docx"}).json()
    assert s["key"] == "T_SET" and s["status"] == "draft"
    names = {n["written"]: n for n in s["names"]}
    assert names["HDFC Bank"]["known"] and names["HDFC"]["repeat_of"] == 1        # same lender twice
    assert not names["Zyxw Finance"]["known"]                                      # unmapped name: a warning
    r = admin.post(f"{BASE}/items", json={"item_type": "rule", "key": "T_RULE", "body": RULE}).json()
    edited = {**RULE, "conditions": {"any": [{"field": "cibil_score", "op": ">=", "value": 770},
                                             {"field": "hl_od", "op": "==", "value": True}]}}
    r2 = admin.put(f"{BASE}/items/{r['id']}", json={"body": edited, "verification": "POLICY_VERIFIED",
                                                    "verified_on": "2026-12-08"}).json()
    assert r2["body"]["conditions"]["any"][1]["field"] == "hl_od" and r2["verification"] == "POLICY_VERIFIED"
    # the rule names a list that exists (as a draft): it may be approved
    assert admin.post(f"{BASE}/items/{s['id']}/approve").json()["status"] == "active"
    v1 = admin.post(f"{BASE}/items/{r['id']}/approve").json()
    assert v1["status"] == "active" and v1["version"] == 1
    assert admin.put(f"{BASE}/items/{r['id']}", json={"body": RULE}).status_code == 422    # active: copy first
    copy = admin.post(f"{BASE}/items/{r['id']}/copy").json()
    assert copy["status"] == "draft" and copy["key"] == "T_RULE"
    v2 = admin.post(f"{BASE}/items/{copy['id']}/approve").json()
    assert v2["version"] == 2
    assert admin.get(f"{BASE}/items/{r['id']}").json()["status"] == "archived"
    assert admin.post(f"{BASE}/items/{r['id']}/restore").json()["status"] == "active"
    assert admin.get(f"{BASE}/items/{copy['id']}").json()["status"] == "archived"
    assert admin.post(f"{BASE}/items/{r['id']}/withdraw").json()["status"] == "archived"
    assert screening.active("rule") == {}
    assert admin.get(f"{BASE}/items/{s['id']}").json()["used_by"] == ["T_RULE"]
    acts = _actions(admin.user_id)
    for a in ("lender_rule_created", "lender_rule_edited", "lender_rule_approved", "lender_rule_copied",
              "lender_rule_restored", "lender_rule_archived"):
        assert a in acts


def test_bad_input_is_refused_with_reasons(admin):
    bad_cond = {**RULE, "conditions": {"all": [{"field": "pan", "op": "==", "value": "x"}]}}
    r = admin.post(f"{BASE}/items", json={"item_type": "rule", "key": "B1", "body": bad_cond})
    assert r.status_code == 422 and "unknown field" in r.json()["detail"]["message"]
    no_act = {**RULE, "actions": {"category": "PRIME"}}
    assert admin.post(f"{BASE}/items", json={"item_type": "rule", "key": "B2", "body": no_act}).status_code == 422
    bad_cat = {**RULE, "actions": {"category": "VIP", "sets": ["T_SET"]}}
    assert admin.post(f"{BASE}/items", json={"item_type": "rule", "key": "B3", "body": bad_cat}).status_code == 422
    bad_row = {**SET, "rows": [{"lender": "HDFC Bank", "min_cibil": 950}]}
    assert admin.post(f"{BASE}/items", json={"item_type": "set", "key": "B4", "body": bad_row}).status_code == 422
    bad_dev = {**SET, "rows": [{"lender": "HDFC Bank", "deviation": "sometimes"}]}
    assert admin.post(f"{BASE}/items", json={"item_type": "set", "key": "B5", "body": bad_dev}).status_code == 422
    # a rule whose list does not exist cannot be approved
    r = admin.post(f"{BASE}/items", json={"item_type": "rule", "key": "B6", "body": RULE}).json()
    res = admin.post(f"{BASE}/items/{r['id']}/approve")
    assert res.status_code == 422 and "T_SET" in res.json()["detail"]["message"]
    assert admin.post(f"{BASE}/items/999999/approve").status_code == 404


def test_reject_a_draft(admin):
    s = admin.post(f"{BASE}/items", json={"item_type": "set", "key": "R_SET", "body": SET}).json()
    assert admin.post(f"{BASE}/items/{s['id']}/reject").json()["status"] == "rejected"
    assert admin.post(f"{BASE}/items/{s['id']}/approve").status_code == 422


# ---------------------------------------------------------------------------------------------- try a case
def test_try_a_case_uses_drafts_or_active_and_is_never_logged(admin):
    admin.post(f"{BASE}/seed")
    case = {"loan_type": "Home Loan", "cibil": 620, "overdue": "No", "settled": "No", "overdue_6m": 0, "age": 40,
            "hl_od": "", "profile": "Salaried"}
    active = admin.post(f"{BASE}/try", json={"case": case}).json()
    assert active["used"] == "active" and active["rules"] == []                # nothing approved yet
    drafts = admin.post(f"{BASE}/try", json={"case": case, "use_drafts": True}).json()
    outcomes = {r["key"]: r["outcome"] for r in drafts["rules"]}
    assert outcomes["CIBIL_BELOW_700"] == "match" and outcomes["HL_OD"] == "needs answers"   # blank = not asked
    assert drafts["band"]["action"] == "Flexible-credit screening"            # 600-649
    names = {l["lender"] for l in drafts["lenders"]}
    assert "Muthoot Housing Finance" in names
    kifs = next(l for l in drafts["lenders"] if "KIFS" in l["lender"])        # in via the affordable list only:
    assert any("needs CIBIL 650+" in n for n in kifs["notes"])                 # the CIBIL Call floor is named
    assert drafts["disclaimer"].startswith("Indicative only")
    assert screening.recent_runs() == []


def test_try_refuses_unknown_answers(admin):
    r = admin.post(f"{BASE}/try", json={"case": {"pan": "ABCDE1234F"}})
    assert r.status_code == 422


def test_try_reads_ntc(admin):
    admin.post(f"{BASE}/seed")
    res = admin.post(f"{BASE}/try", json={"case": {"loan_type": "Personal Loan", "cibil": -1},
                                          "use_drafts": True}).json()
    assert res["band"]["label"].startswith("NTC")
    assert {r["key"]: r["outcome"] for r in res["rules"]}["CIBIL_BELOW_700"] == "needs answers"


# ---------------------------------------------------------------------------------------------- runs
def test_runs_hold_no_case_answers(admin):
    admin.post(f"{BASE}/seed")
    _approve_all(admin)
    screening.screen({"loan_type": "Personal Loan", "cibil": "640", "overdue": "Yes", "settled": "No",
                      "overdue_6m": "2", "age": "33"})
    data = admin.get(f"{BASE}/runs").json()
    run = data["runs"][0]
    assert "ADVERSE_CREDIT" in run["matched"] and run["loan_type"] == "Personal Loan"
    assert set(run["details"]) == {"rules", "classes", "not_shown"}
    assert set(run["details"]["rules"].values()) <= {"match", "needs answers", "no"}
    assert set(run["details"]["classes"].values()) <= {screening.SCREENING_OPTION, screening.VERIFY, screening.DEVIATION}
    assert set(run) == {"id", "created", "mode", "loan_type", "matched", "lenders", "details"}
    assert data["rule_names"]["ADVERSE_CREDIT"].startswith("DPD or adverse")
