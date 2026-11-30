"""Customer input templates, stage 2: New Chat's questionnaire on the stored templates (QUESTION_TEMPLATES=on).
Version pinning, the PDF wording kept with the engine value, optional questions skipped, the engine minimum as the
gate (decision 1), free text, answer history, the rules engine on a templated case, and the switch off unchanged."""
import json
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app
from app.rag import questionnaire as qn
from app.rag import rules
from app.rag.qtemplates import flow as tflow
from app.rag.qtemplates import seed
from app.services import question_templates as qt

DUMMY = {"money": "12 lakh", "count": "3", "percent": "9", "date": "15-03-2026", "pin": "411001",
         "mobile": "9876543210", "years": "6", "cibil": "760", "age": "38", "year": "2022", "months_long": "240",
         "money_list": "40 lakh / 45 lakh", "text": "Sample", "multi": None}


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setattr(get_settings(), "question_templates", "on")
    qt.init_db()
    tflow.clear_cache()
    yield TestClient(app)
    tflow.clear_cache()


def _answer(c, case, key, value, confirm=True):
    r = c.post("/api/questionnaire/answer", json={"case": case, "key": key, "value": value, "confirm": confirm})
    return r


def _walk(c, loan_type, picks=None, skip_optional=True, stop_when_ready=False, limit=200):
    """Answer the chat questionnaire as a partner would: the PDF's option labels, a typical figure otherwise."""
    picks = picks or {}
    r = c.post("/api/questionnaire/next", json={"case": {}}).json()
    case = r["case"]
    case = _answer(c, case, "loan_type", loan_type).json()["case"]
    for _ in range(limit):
        p = c.post("/api/questionnaire/next", json={"case": case}).json()
        q = p["question"]
        if q is None or (stop_when_ready and p["ready"]):
            return case, p
        if q["key"] in picks:
            v = picks[q["key"]]
        elif not q["required"] and skip_optional:
            v = tflow.SKIP
        elif q.get("options"):
            v = next(o for o in q["options"] if o != tflow.SKIP)
            if q["kind"] == "multi":
                v = v
        else:
            v = DUMMY.get(q["kind"]) or "Sample"
        r = _answer(c, case, q["key"], v)
        assert r.status_code == 200, (q["key"], v, r.text)
        case = r.json()["case"]
    raise AssertionError("the questionnaire did not finish")


def test_switch_off_keeps_new_chat_as_before():
    assert not qt.is_on()
    c = TestClient(app)
    p = c.post("/api/questionnaire/next", json={"case": {}}).json()
    assert p["question"]["key"] == "loan_type" and "Home Loan" in p["question"]["options"]
    case = _answer(c, {}, "loan_type", "Home Loan").json()["case"]
    assert "_template" not in case


def test_home_loan_builder_purchase_end_to_end(on):
    c = on
    p = c.post("/api/questionnaire/next", json={"case": {}}).json()
    opts = p["question"]["options"]
    assert {"Home Loan", "Car Loan", "Project Finance", "Medical Equipment Loan", "MSME Loan", "Other"} <= set(opts)
    assert "New Car" not in opts
    case = _answer(c, {}, "loan_type", "Home Loan").json()["case"]
    assert case["_template"]["category"] == "home_loan" and case["_template"]["version"] == 1
    p = c.post("/api/questionnaire/next", json={"case": case}).json()
    assert p["question"]["key"] == "name"
    assert p["question"]["checkpoint"]["heading"].startswith("Customer basic details · 1 of ")
    case, p = _walk(c, "Home Loan", {"profile": "Salaried", "hl_purpose_pick": "Builder Purchase",
                                     "salary_mode": "NEFT", "employer_category": "Public Sector",
                                     "dpd_6m_any": "No", "possession": "Ready Possession"})
    # the engine values stored, the PDF wording kept and shown
    assert case["salary_mode"] == "Bank Transfer" and case["_original"]["salary_mode"] == "NEFT"
    assert case["employer_category"] == "Government / PSU" and case["hl_purpose"] == "New Purchase"
    assert case["max_dpd_6m"] == "0" and case["overdue_6m"] == "0"
    rows = {r["key"]: r for r in p["summary"]}
    assert rows["salary_mode"]["value"] == "NEFT" and rows["hl_purpose_pick"]["section"] == "Loan requirement"
    assert rows["builder"]["section"] == "A. Builder purchase"
    assert p["ready"] and p["question"] is None
    assert "plot_owner" not in case and "bt_roi" not in case            # other branches never asked
    # the rules engine reads the case; the PDF's dropped checks are "not verified", never assumed
    for res in rules.match(case):
        for crit, status, _ in res.get("checks", []):
            if crit in ("Current overdue / DPD", "Settled / written-off"):
                assert status == rules.UNKNOWN


def test_ready_once_the_engine_minimum_is_answered(on):
    c = on
    case, p = _walk(c, "Personal Loan", stop_when_ready=True)
    assert p["ready"] and p["question"] is not None                     # more questions remain, lenders can be matched
    assert not qn.missing_critical(case)


def test_optional_questions_can_be_skipped_required_cannot(on):
    c = on
    case = _answer(c, {}, "loan_type", "Personal Loan").json()["case"]
    r = _answer(c, case, "name", tflow.SKIP)
    assert r.status_code == 422 and "cannot be skipped" in r.text       # required
    case = _answer(c, case, "res_address", tflow.SKIP).json()["case"]  # optional (decision 2: folded)
    assert "res_address" in case["_skipped"]
    p = c.post("/api/questionnaire/next", json={"case": {**case, "name": "A", "mobile": "9876543210", "age": "35",
                                                         "pin": "411001", "cibil": "750"}}).json()
    assert p["question"]["key"] != "res_address"
    nxt = c.post("/api/questionnaire/next", json={"case": case}).json()["question"]
    assert nxt["required"] and nxt["required_note"] in ("Needed to match lenders", "Required for the case")
    # an optional choice question offers Skip as an option
    case2 = {**case, "location": "Pune"}
    q = qn.question_payload(qn.find_question(case2, "employment_status"),
                            {**case2, "profile": "Salaried"}) if qn.find_question(case2, "employment_status") else None
    assert q is None or tflow.SKIP in q["options"]


def test_a_case_keeps_its_template_version(on):
    c = on
    case = _answer(c, {}, "loan_type", "LAP").json()["case"]
    assert case["_template"]["version"] == 1
    snap = qt.version("lap")
    for s in snap["sections"]:
        for it in s["items"]:
            if it["key"] == "lap_bt":
                it["label"] = "Fresh LAP or transfer (v2 wording)"
    with closing(qt._conn()) as db:
        db.execute("INSERT INTO qt_template_versions(category, version, snapshot, status, created, published) "
                   "VALUES ('lap', 2, ?, 'published', 'now', 'now')",
                   (json.dumps({k: v for k, v in snap.items() if k != "version"}),))
        db.execute("UPDATE qt_templates SET current_version=2 WHERE category='lap'")
        db.commit()
    try:
        tflow.clear_cache()
        old = qn.find_question(case, "lap_bt")
        assert old.text == "Fresh LAP / BT + Top-up"                      # pinned to version 1
        new = _answer(c, {}, "loan_type", "LAP").json()["case"]
        assert new["_template"]["version"] == 2
        assert qn.find_question(new, "lap_bt").text == "Fresh LAP or transfer (v2 wording)"
    finally:
        with closing(qt._conn()) as db:
            db.execute("DELETE FROM qt_template_versions WHERE category='lap' AND version=2")
            db.execute("UPDATE qt_templates SET current_version=1 WHERE category='lap'")
            db.commit()
        tflow.clear_cache()


def test_changing_the_loan_type_moves_to_its_template(on):
    c = on
    case = _answer(c, {}, "loan_type", "Home Loan").json()["case"]
    case = _answer(c, case, "name", "Amit Sharma").json()["case"]
    moved = _answer(c, case, "loan_type", "Car Loan").json()["case"]
    assert moved["_template"]["category"] == "car_loan" and moved["name"] == "Amit Sharma"
    assert moved["_template"]["ref"] == case["_template"]["ref"]       # one history for the case
    moved = _answer(c, moved, "car_txn", "Used Car Purchase").json()["case"]
    assert moved["car_txn"] == seed.CAR_USED and moved["loan_type"] == "Used Car"
    assert qn.find_question(moved, "car_price") is not None             # still the Car Loan template


def test_free_text_list_and_answers_use_the_template(on):
    cat = qn.field_catalogue("Home Loan")
    assert "hl_purpose_pick:" in cat and "Builder Purchase" in cat and "salary_mode:" in cat
    assert "name:" not in cat and "mobile:" not in cat and "res_address:" not in cat   # personal: never to a model
    assert qn.PERSONAL_KEYS >= {"res_address", "biz_name", "tenant", "co_owners"}
    case = qn.prune_case({"loan_type": "Home Loan"})
    case, err = qn.apply_answer(case, "salary_mode", "neft")                # what the reader extracts, as typed
    assert err is None or "apply" in str(err)


def test_what_reaches_a_model_has_no_names_or_bookkeeping(on):
    case, _ = _walk(on, "LRD", {})
    safe = qn.llm_safe_case(case)
    assert not {k for k in safe if k.startswith("_")}
    assert not set(safe) & {"name", "mobile", "res_address", "tenant", "co_owners", "prop_owner"}
    assert safe.get("monthly_rent") and safe.get("lrd_kind")


def test_answer_history_is_recorded(on):
    c = on
    case = _answer(c, {}, "loan_type", "Personal Loan").json()["case"]
    ref = case["_template"]["ref"]
    case = _answer(c, case, "name", "Amit Sharma").json()["case"]
    case = _answer(c, case, "cibil", "760").json()["case"]
    case = _answer(c, case, "cibil", "780").json()["case"]
    case = _answer(c, case, "res_address", tflow.SKIP).json()["case"]
    h = qt.answer_history(ref)
    assert [x["key"] for x in h] == ["name", "cibil", "cibil", "res_address"]
    assert h[0]["new_value"] == "•••"                                   # personal masked
    assert (h[2]["old_value"], h[2]["new_value"]) == ("760", "780") and h[3]["source"] == "skip"


@pytest.mark.parametrize("loan_type,picks", [
    ("Car Loan", {"car_txn": "Existing Car Loan BT", "profile": "Self-employed Business Owner"}),
    ("Commercial Vehicle", {"veh_type": "Tipper / Dumper / Transit Mixer", "cv_request": "New"}),
    ("Education Loan", {"edu_path": "Study Abroad", "cost_currency": "INR"}),
    ("LAP", {"facility": "OD", "lap_bt": "BT + Top-up", "profile": "Self-employed Professional"}),
    ("MSME Loan", {"msme_facility": "Both"}),
    ("Construction Finance", {}),
])
def test_categories_walk_to_ready_over_the_api(on, loan_type, picks):
    case, p = _walk(on, loan_type, picks)
    assert p["ready"], (loan_type, p["missing"], p["message"])
    assert "_template" in case and case["_template"]["version"] == 1
