"""Customer input templates, stage 5: New Chat's "Fill the form" backend: the whole template as a form, several
answers saved at once in template order through the chat's own validation, partial drafts, the PDF wording shown,
refusals and confirmations per question, free text then the form."""
import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app
from app.rag.qtemplates import flow as tflow
from app.services import question_templates as qt

FORM = "/api/questionnaire/form"


@pytest.fixture
def c(monkeypatch):
    monkeypatch.setattr(get_settings(), "question_templates", "on")
    qt.init_db()
    tflow.clear_cache()
    yield TestClient(app)
    tflow.clear_cache()


def _keys(form):
    return [q["key"] for s in form["sections"] for q in s["questions"]]


def test_form_needs_the_switch_and_a_loan_type(c, monkeypatch):
    assert c.post(FORM, json={"case": {}}).status_code == 409
    r = c.post(FORM, json={"case": {"loan_type": "Home Loan"}}).json()
    f = r["form"]
    assert r["case"]["_template"]["category"] == "home_loan"
    assert f["sections"][0]["title"] == "Customer basic details" and _keys(f)[0] == "name"
    assert f["missing_required"] and not f["ready"] and f["answered"] == 0
    first = f["sections"][0]["questions"][0]
    assert first["required"] and first["kind"] == "text" and first["value"] is None
    assert c.post("/api/questionnaire/next", json={"case": {"loan_type": "Home Loan"}}).json()["form"] is True
    monkeypatch.setattr(get_settings(), "question_templates", "off")
    assert c.post(FORM, json={"case": {"loan_type": "Home Loan"}}).status_code == 409
    assert c.post("/api/questionnaire/next", json={"case": {"loan_type": "Home Loan"}}).json()["form"] is False


def test_saving_many_answers_follows_branches_and_keeps_the_wording(c):
    case = c.post(FORM, json={"case": {"loan_type": "Home Loan"}}).json()["case"]
    r = c.post(f"{FORM}/save", json={"case": case, "answers": {
        # out of order on purpose: the builder's name only applies once the purpose is known
        "builder": "Kolte Patil", "hl_purpose_pick": "Builder Purchase", "profile": "Salaried", "salary_mode": "NEFT",
        "name": "Rahul Test", "age": "34", "cibil": "abc", "plot_owner": "Someone"}}).json()
    case = r["case"]
    assert case["builder"] == "Kolte Patil" and case["hl_purpose"] == "New Purchase"
    assert case["salary_mode"] == "Bank Transfer" and case["_original"]["salary_mode"] == "NEFT"
    assert "cibil" in r["errors"] and "CIBIL" in r["errors"]["cibil"]               # refused, the rest saved
    assert "plot_owner" in r["errors"] and "does not apply" in r["errors"]["plot_owner"]
    assert set(r["saved"]) >= {"name", "age", "profile", "hl_purpose_pick", "builder", "salary_mode"}
    shown = {q["key"]: q for s in r["form"]["sections"] for q in s["questions"]}
    assert shown["salary_mode"]["value"] == "NEFT"                                    # the partner's wording
    assert "builder" in shown and "plot_owner" not in shown
    # clearing an answer, and skipping an optional one
    r = c.post(f"{FORM}/save", json={"case": case, "answers": {"builder": "", "res_address": "Skip"}}).json()
    assert "builder" not in r["case"] and "res_address" in r["case"]["_skipped"]
    assert {q["key"]: q for s in r["form"]["sections"] for q in s["questions"]}["res_address"]["skipped"]


def test_an_unusual_value_is_asked_back_then_confirmed(c):
    case = c.post(FORM, json={"case": {"loan_type": "Personal Loan"}}).json()["case"]
    r = c.post(f"{FORM}/save", json={"case": case, "answers": {"loan_amount": "8 crore"}}).json()
    assert "loan_amount" in r["confirm"] and "loan_amount" not in r["case"]
    r = c.post(f"{FORM}/save", json={"case": case, "answers": {"loan_amount": "8 crore"},
                                     "confirm": ["loan_amount"]}).json()
    assert r["case"]["loan_amount"] == "8 crore"


def test_a_partial_draft_resumes_and_becomes_ready_at_the_minimum(c):
    case = c.post(FORM, json={"case": {"loan_type": "Personal Loan"}}).json()["case"]
    first = {"name": "A Partner", "mobile": "9876543210", "age": "30"}
    r = c.post(f"{FORM}/save", json={"case": case, "answers": first}).json()
    draft = r["case"]                                       # what the conversation keeps
    again = c.post(FORM, json={"case": draft}).json()["form"]
    vals = {q["key"]: q["value"] for s in again["sections"] for q in s["questions"]}
    assert vals["name"] == "A Partner" and vals["age"] == "30" and not again["ready"]
    lenders = {m["key"] for m in again["missing_for_lenders"]}
    assert {"loan_amount", "net_salary"} <= lenders
    r = c.post(f"{FORM}/save", json={"case": draft, "answers": {
        "loan_amount": "5 lakh", "net_salary": "85000", "current_job_years": "4", "salary_mode": "NEFT",
        "existing_emi": "0"}}).json()
    assert r["ready"] and r["form"]["ready"] and not r["form"]["missing_for_lenders"]
    assert r["form"]["missing_required"]                    # still shown as missing, but lenders can be matched


def test_free_text_then_the_form_shows_what_was_read(c):
    """The free-text reader stores what it reads through apply_answer (app/rag/intake.py); the form then shows those
    values for confirmation and editing."""
    case = c.post(FORM, json={"case": {"loan_type": "Home Loan"}}).json()["case"]
    from app.rag.questionnaire import apply_answer
    for k, v in {"profile": "Salaried", "net_salary": "45000", "salary_mode": "neft", "loan_amount": "20 lakh",
                 "cibil": "760"}.items():
        case, err = apply_answer(case, k, v)
        assert err is None, (k, err)
    f = c.post(FORM, json={"case": case}).json()["form"]
    vals = {q["key"]: q["value"] for s in f["sections"] for q in s["questions"]}
    assert vals["net_salary"] == "45000" and vals["salary_mode"] in ("NEFT", "Bank Transfer")
    assert vals["loan_amount"] == "20 lakh"
