"""Lender screening release checks (LENDER_RULES_PROMPT.md Stage 6): the result follows the case when a question is
edited or the case memory is rewound; an admin's edit, archive or restore changes the next screening with no deploy;
every switch value end to end through New Chat's recommendation; the shadow review script reads saved cases without
writing anything or printing any answer."""
import json
from contextlib import closing

import pytest

from app.core.config import get_settings
from app.rag import screening_eval, workflow
from app.services import screening, source_policy

CLEAN = {"overdue": "No", "settled": "No", "overdue_6m": "0", "age": "35", "profile": "Salaried"}
PL = {"loan_type": "Personal Loan", "cibil": "780", "loan_amount": "5 lakh", "net_salary": "80000",
      "existing_emi": "0", **CLEAN}
ADMIN = {"id": 1, "role": "admin"}
PARTNER = {"id": 2, "role": "user", "account_type": "partner"}


def _reset():
    screening.init_db()
    with closing(screening._conn()) as c:
        c.execute("DELETE FROM sr_items")
        c.execute("DELETE FROM sr_runs")
        c.commit()


@pytest.fixture
def active(monkeypatch):
    _reset()
    screening.seed()
    for kind in ("set", "rule"):
        for i in screening.list_items(kind, "draft"):
            screening.approve(i["id"])
    monkeypatch.setattr(get_settings(), "lender_rules", "admin")
    monkeypatch.setattr(get_settings(), "bank_compare", "off")
    monkeypatch.setattr(screening, "_facts_lenders", lambda lt: set())
    return screening


def _finish(case):
    return workflow._finish({"status": "Strong Match", "evidence_source": "structured_policy", "comparison": []}, case)


def _matched(block):
    return {r["key"] for r in block["rules"] if r["outcome"] == "match"}


def _active_id(key):
    return screening.active("rule")[key]["id"]


# ---------------------------------------------------------------------------------------------- re-evaluation
def test_a_question_edit_screens_the_edited_case(active):
    before = _finish(PL)["screening"]
    assert {"CIBIL_750_CLEAN", "PRIME_BY_LOAN_TYPE"} <= _matched(before)
    after = _finish({**PL, "cibil": "640", "settled": "Yes"})["screening"]          # the partner edits two answers
    assert "CIBIL_750_CLEAN" not in _matched(after)
    assert {"CIBIL_BELOW_700", "ADVERSE_CREDIT", "PL_CIBIL_ISSUE"} <= _matched(after)
    assert after["band"]["action"] == "Flexible-credit screening"
    assert "HDFC Bank" not in {l["lender"] for l in after["lenders"]}                # prime list gone


def test_a_rewind_that_drops_an_answer_makes_it_unknown_again(active):
    with_od = _finish({**PL, "pl_od": "Yes"})["screening"]
    assert "PL_OD" in _matched(with_od)
    rewound = {k: v for k, v in PL.items()}                                          # pl_od no longer in the case
    out = _finish(rewound)["screening"]
    rule = next(r for r in out["rules"] if r["key"] == "PL_OD")
    assert rule["outcome"] == "needs answers" and rule["missing"] == ["Personal Loan in OD format wanted"]
    assert "Bajaj Finserv" not in {l["lender"] for l in out["lenders"] if "SPECIAL" in l["categories"]}


# ---------------------------------------------------------------------------------------------- no deploy needed
def test_an_admin_edit_changes_the_next_screening(active):
    case = {**PL, "cibil": "760"}
    assert "CIBIL_750_CLEAN" in _matched(screening.screen(case, comparison=[]))
    draft = screening.copy_as_draft(_active_id("CIBIL_750_CLEAN"), "admin")
    body = json.loads(json.dumps(draft["body"]))
    body["conditions"]["all"][0]["value"] = 770                                      # raise the floor
    screening.update_draft(draft["id"], body)
    assert "CIBIL_750_CLEAN" in _matched(screening.screen(case, comparison=[]))      # a draft changes nothing
    screening.approve(draft["id"], "admin")
    assert "CIBIL_750_CLEAN" not in _matched(screening.screen(case, comparison=[]))
    old = next(i for i in screening.list_items("rule", "archived") if i["key"] == "CIBIL_750_CLEAN")
    screening.restore(old["id"], "admin")                                            # roll back
    assert "CIBIL_750_CLEAN" in _matched(screening.screen(case, comparison=[]))


def test_archiving_a_rule_or_its_list_stops_it(active):
    case = {**PL, "bt_credit_card": "Yes"}
    assert "PL_CC_BT" in _matched(screening.screen(case, comparison=[]))
    sets = screening.active("set")
    screening.withdraw(sets["PL_CC_BT"]["id"], "admin")                              # the list: rule fires, no lenders
    res = screening.screen(case, comparison=[])
    assert "PL_CC_BT" in _matched(res)
    assert not any("PL_CC_BT" in (l.get("rule_lists") or {}) for l in res["lenders"])
    screening.withdraw(_active_id("PL_CC_BT"), "admin")                              # the rule: not run at all
    assert "PL_CC_BT" not in {r["key"] for r in screening.screen(case, comparison=[])["rules"]}


def test_nothing_approved_screens_nothing(monkeypatch):
    _reset()
    screening.seed()                                                                 # drafts only
    monkeypatch.setattr(get_settings(), "lender_rules", "on")
    block = screening.for_result(PL, comparison=[])
    assert block["rules"] == [] and block["lenders"] == []


# ---------------------------------------------------------------------------------------------- every switch value
@pytest.mark.parametrize("mode,admin_sees,partner_sees,logged", [
    ("off", False, False, 0), ("shadow", False, False, 1), ("admin", True, False, 1), ("on", True, True, 1)])
def test_switch_values_end_to_end(active, monkeypatch, mode, admin_sees, partner_sees, logged):
    monkeypatch.setattr(get_settings(), "lender_rules", mode)
    out = _finish(PL)
    assert ("screening" in source_policy.result_for(ADMIN, out)) is admin_sees
    assert ("screening" in source_policy.result_for(PARTNER, out)) is partner_sees
    assert len(screening.recent_runs()) == logged


# ---------------------------------------------------------------------------------------------- shadow review
def test_shadow_review_reads_saved_cases_and_writes_nothing(active, monkeypatch, tmp_path):
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location(
        "lender_rules_shadow", Path(__file__).resolve().parents[1] / "scripts" / "lender_rules_shadow.py")
    shadow = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(shadow)
    secret = {**PL, "name": "Ramesh Kulkarni", "mobile": "9876543210", "pan": "ABCPK1234Q", "cibil": "689"}
    cases = [secret, {**PL, "cibil": "780"}, {"loan_type": "Home Loan", "hl_od": "Yes", **CLEAN}]
    for use in (False, True, "seed"):
        text = shadow.report(shadow.review(cases, use), len(cases), "test")
        for leak in ("Ramesh", "9876543210", "ABCPK1234Q", "689"):
            assert leak not in text
        assert "| Personal Loan | 2 |" in text and "(`CIBIL_BELOW_700`) | 1 |" in text
    assert screening.recent_runs() == []                                             # no run logged


def test_the_seed_file_screens_like_the_approved_seed(active):
    """The shadow script's in-memory seed equals the database's approved seed for the same case."""
    from app.rag import screening_seed
    case = {**PL, "cibil": "690", "bt_app_loan": "Yes"}
    rules = [{"key": r["key"], "body": r["body"]} for r in screening_seed.RULES]
    sets = {s["key"]: {"body": s["body"], "verification": s["verification"]} for s in screening_seed.all_sets()}
    mem = screening.classify(screening_eval.screen(case, rules, sets, "Personal Loan"), case, [])
    db = screening.screen(case, comparison=[], log_run=False)
    assert mem["lenders"] and [l["lender"] for l in mem["lenders"]] == [l["lender"] for l in db["lenders"]]
