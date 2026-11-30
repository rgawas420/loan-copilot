"""Customer input templates, stage 4: preview with hidden-question reasons, saved scenarios re-run before publish,
version comparison and rollback."""
import copy

import pytest

from app.core.config import get_settings
from app.rag import questionnaire as qn
from app.rag.qtemplates import flow as tflow
from app.services import accounts
from app.services import question_templates as qt
from tests.test_chat_stream import _user
from tests.test_qtemplates_stage3 import _restore

API = "/api/admin/templates"


@pytest.fixture
def admin():
    qt.init_db()
    tflow.clear_cache()
    c, u = _user()
    accounts.update_user(u["id"], -1, role="admin")
    return c


def test_preview_shows_what_is_asked_and_why_others_are_hidden(admin):
    ch = admin.get(f"{API}/home_loan/scenario-choices").json()["choices"]
    keys = [c["key"] for c in ch]
    assert keys[0] == "profile" and "hl_purpose_pick" in keys
    r = admin.post(f"{API}/home_loan/preview", json={"answers": {"profile": "Salaried",
                                                                  "hl_purpose_pick": "Self-construction"}}).json()
    asked = {q["key"] for s in r["sections"] for q in s["questions"]}
    assert {"plot_owner", "constr_cost", "net_salary"} <= asked and r["lenders_can_be_matched"]
    hid = {h["key"]: h for h in r["hidden"]}
    assert "A. Builder purchase" in hid["builder"]["why"] and "not shown" in hid["builder"]["why"]
    assert hid["itr_turnover"]["why"].startswith("section")                 # the business block is not shown
    assert r["required"] <= r["asked"] and r["version"] == 1
    lone = admin.post(f"{API}/car_loan/preview", json={"answers": {"car_txn": "Used car purchase",
                                                                    "existing_hypo": "Free"}}).json()
    hid = {h["key"]: h["why"] for h in lone["hidden"]}
    assert hid["hypo_outstanding"] == "its condition is not met"


def test_saved_scenarios_block_a_publish_that_breaks_them(admin):
    cat = "personal_loan"
    sc = admin.post(f"{API}/{cat}/scenarios", json={"name": "Government employee",
                                                    "answers": {"employer_type": "Government"},
                                                    "must_ask": ["department", "work_pin"], "must_hide": ["itr_turnover"]})
    assert sc.status_code == 200
    assert admin.post(f"{API}/{cat}/scenarios", json={"name": "bad", "answers": {"nope": 1}}).status_code == 400
    assert admin.post(f"{API}/{cat}/scenarios", json={"name": "both", "must_ask": ["department"],
                                                      "must_hide": ["department"]}).status_code == 400
    chk = admin.get(f"{API}/{cat}/check").json()
    assert chk["scenarios"] and all(s["ok"] for s in chk["scenarios"])
    sections = copy.deepcopy(admin.get(f"{API}/{cat}").json()["current"]["sections"])
    gov = next(s for s in sections if s["key"] == "government")
    gov["items"] = [it for it in gov["items"] if it["key"] != "department"]
    try:
        admin.put(f"{API}/{cat}/draft", json={"sections": sections})
        chk = admin.get(f"{API}/{cat}/check").json()
        bad = next(s for s in chk["scenarios"] if s["name"] == "Government employee")
        assert not bad["ok"] and "'department' is no longer asked" in bad["problems"]
        r = admin.post(f"{API}/{cat}/publish", json={})
        assert r.status_code == 409 and "Government employee" in r.json()["detail"]
    finally:
        admin.delete(f"{API}/{cat}/draft")
        admin.delete(f"{API}/{cat}/scenarios/{sc.json()['id']}")
        _restore(cat, 1)
    assert admin.delete(f"{API}/{cat}/scenarios/999999").status_code == 404


def test_compare_versions_and_roll_back(admin, monkeypatch):
    monkeypatch.setattr(get_settings(), "question_templates", "on")
    cat = "working_capital"
    sections = copy.deepcopy(admin.get(f"{API}/{cat}").json()["current"]["sections"])
    cyc = next(s for s in sections if s["key"] == "cycle")
    cyc["title"] = "Working capital cycle (days and amounts)"
    cyc["items"].reverse()
    for it in cyc["items"]:
        if it["key"] == "peak_need":
            it["required"] = True
    bank = next(s for s in sections if s["key"] == "banking")
    bank["items"].append({"key": "biz_location", "when": None, "required": False})
    try:
        admin.put(f"{API}/{cat}/draft", json={"sections": sections, "note": "Cycle reworded"})
        d = admin.get(f"{API}/{cat}/diff?a=1").json()                           # 1 -> the draft
        kinds = {(x["change"], x.get("key") or x.get("section")) for x in d["sections"] + d["items"]}
        assert ("renamed", "Working capital cycle (days and amounts)") in kinds
        assert ("required", "peak_need") in kinds and ("reordered", "stock_days") in kinds
        assert d["from"] == 1 and d["to"] == 2
        assert admin.post(f"{API}/{cat}/rollback", json={"version": 1}).status_code == 409   # a draft is open
        assert admin.post(f"{API}/{cat}/publish", json={"note": "v2"}).status_code == 200
        case_v2 = qn.prune_case({"loan_type": "Working Capital"})
        assert case_v2["_template"]["version"] == 2
        assert admin.post(f"{API}/{cat}/rollback", json={"version": 2}).status_code == 409   # already live
        r = admin.post(f"{API}/{cat}/rollback", json={"version": 1})
        assert r.status_code == 200 and r.json()["version"] == 3
        t = admin.get(f"{API}/{cat}").json()
        assert t["current_version"] == 3 and t["versions"][0]["change_note"] == "Rollback to version 1"
        assert admin.get(f"{API}/{cat}/diff?a=1&b=3").json()["items"] == []            # identical to version 1
        assert qn.prune_case({"loan_type": "Working Capital"})["_template"]["version"] == 3
        assert qn.prune_case(case_v2)["_template"]["version"] == 2                       # a case keeps its own
        assert admin.post(f"{API}/{cat}/rollback", json={"version": 99}).status_code == 404
    finally:
        _restore(cat, 1)
