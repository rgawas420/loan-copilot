"""Customer input templates, stage 7: the admins' Hindi / Marathi wording reaches the chat, the form and typed answers
(MULTILINGUAL=on); the result carries 9PAISA Part 4's missing information and document next steps for a template case
(code only); the catalogue drafting script collects the templates' wording."""
import importlib.util
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app
from app.rag import localise
from app.rag import questionnaire as qn
from app.rag.qtemplates import flow as tflow
from app.services import accounts
from app.services import question_templates as qt
from tests.test_chat_stream import _user

API = "/api/admin/templates"


@pytest.fixture
def on(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "question_templates", "on")
    monkeypatch.setattr(s, "multilingual", "on")
    monkeypatch.setattr(s, "multilingual_only", "")
    qt.init_db()
    tflow.clear_cache()
    c, u = _user()
    accounts.update_user(u["id"], -1, role="admin")
    c.put(f"{API}/library/salary_mode/translation", json={
        "lang": "hi", "label": "वेतन कैसे जमा होता है", "option_labels": ["एनईएफटी", "आरटीजीएस", "आईएमपीएस", "चेक", "नकद"]})
    c.put(f"{API}/library/name/translation", json={"lang": "hi", "label": "ग्राहक का नाम"})
    c.put(f"{API}/library/name/translation", json={"lang": "mr", "label": "ग्राहकाचे नाव"})
    tflow.clear_cache()
    yield c
    tflow.clear_cache()


def test_admin_wording_is_shown_in_the_chat(on):
    c = on
    case = c.post("/api/questionnaire/answer", json={"case": {}, "key": "loan_type", "value": "Personal Loan"}).json()["case"]
    p = c.post("/api/questionnaire/next", json={"case": case, "language": "hi"}).json()
    assert p["question"]["key"] == "name" and p["question"]["text"] == "ग्राहक का नाम"
    assert c.post("/api/questionnaire/next", json={"case": case, "language": "mr"}).json()["question"]["text"] == "ग्राहकाचे नाव"
    assert c.post("/api/questionnaire/next", json={"case": case}).json()["question"]["text"] == "Customer Name"
    q = qn.find_question({**case, "profile": "Salaried"}, "salary_mode")
    assert localise.ui(q.text, "hi") == "वेतन कैसे जमा होता है" and localise.ui("RTGS", "hi") == "आरटीजीएस"


def test_a_typed_hindi_option_is_understood_and_stored_as_the_engine_value(on):
    case = qn.prune_case({"loan_type": "Personal Loan", "profile": "Salaried"})
    case, err = qn.apply_answer(case, "salary_mode", "एनईएफटी")
    assert err is None and case["salary_mode"] == "Bank Transfer" and case["_original"]["salary_mode"] == "NEFT"


def test_the_form_is_shown_in_the_partners_language(on):
    c = on
    f = c.post("/api/questionnaire/form", json={"case": {"loan_type": "Personal Loan", "profile": "Salaried"},
                                                "language": "hi"}).json()["form"]
    qs = {q["key"]: q for s in f["sections"] for q in s["questions"]}
    assert qs["name"]["label"] == "ग्राहक का नाम" and f["language"] == "hi"
    assert qs["salary_mode"]["options"][0] == "NEFT" and qs["salary_mode"]["option_labels"][0] == "एनईएफटी"
    en = c.post("/api/questionnaire/form", json={"case": {"loan_type": "Personal Loan"}}).json()["form"]
    assert {q["key"]: q for s in en["sections"] for q in s["questions"]}["name"]["label"] == "Customer Name"


def test_wording_is_english_when_multilingual_is_off(on, monkeypatch):
    monkeypatch.setattr(get_settings(), "multilingual", "off")
    c = on
    case = qn.prune_case({"loan_type": "Personal Loan"})
    assert c.post("/api/questionnaire/next", json={"case": case, "language": "hi"}).json()["question"]["text"] == "Customer Name"


def test_the_result_lists_missing_answers_and_documents(on):
    """9PAISA Part 4 sections 6 and 12 for a partial template case, worked out in code."""
    from app.rag import workflow
    case = qn.prune_case({"loan_type": "Personal Loan", "profile": "Salaried", "loan_amount": "5 lakh",
                          "net_salary": "85000", "current_job_years": "4", "salary_mode": "Bank Transfer",
                          "existing_emi": "0", "doc_pan": "Available", "doc_itr": "Not available"})
    g = tflow.gaps(case)
    assert "Customer Name" in g["unanswered"] and "ITR Available" in g["documents_not_available"]
    assert "PAN" in g["documents_available"] and "Aadhaar / KYC" in g["documents_not_answered"]
    out = workflow._finish({"status": "Suitable", "next_steps": ["Share the file with the lender"]}, case)
    assert out["case_gaps"]["unanswered"] == g["unanswered"]
    steps = out["next_steps"]
    assert steps[0] == "Share the file with the lender"                       # the engine's own come first
    assert any(s.startswith("Answer before approaching lenders: Customer Name") for s in steps)
    assert any("Arrange these documents (marked not available): ITR Available" in s for s in steps)
    assert tflow.gaps({"loan_type": "Personal Loan"}) is not None and tflow.gaps({}) is None


def test_the_drafting_script_collects_the_template_wording():
    path = Path(__file__).resolve().parents[1] / "scripts" / "draft_language_catalogue.py"
    spec = importlib.util.spec_from_file_location("draft_cat", path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    found = {x["en"] if isinstance(x, dict) else x for x in m.collect()}
    assert {"Monthly Net Salary", "Any DPD in any loan during the last 6 months?", "Fill the form"} - found <= {"Fill the form"}
    assert "Monthly Net Salary" in found and "Document availability" in found
