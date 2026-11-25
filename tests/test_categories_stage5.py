"""Stage 5 of the new questionnaire (NEW_QUESTIONNAIRE_PROMPT.md): the rest of the app reads the category cases.
The free-text reader shows the model only the category's questions (finding F3, no new model call); the case sheet
groups answers by section; documents can be kept to a branch; project appraisals are not asked for FOIR income; a
self-construction Home Loan gets its LTV on plot value + construction estimate. Off: each is as before."""
from types import SimpleNamespace

import pytest

from app.core.config import get_settings
from app.rag import categories as cats
from app.rag import checklist as cl
from app.rag import intake
from app.rag import questionnaire as qn
from app.rag import rules
from app.rag.policies import Program
from app.services import doc_checklist
from tests.test_categories_stage2 import walk


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setattr(get_settings(), "new_questionnaire", "on")


# ------------------------------------------------------------------ the free-text reader (F3)
def _keys(catalogue):
    return {line.split(":")[0] for line in catalogue.splitlines()}


def test_the_model_sees_only_the_categorys_questions(on):
    home = qn.field_catalogue("Home Loan")
    keys = _keys(home)
    assert {"loan_type", "hl_purpose", "perm_pin", "legal_cat", "bt_reason", "plan_authority"} <= keys
    assert not {"lrd_kind", "veh_type", "edu_path", "name", "mobile", "employer", "builder"} & keys   # others; names
    full = qn.field_catalogue()
    assert len(home) < len(full)                                               # shorter than today's list
    assert "perm_pin" not in _keys(full)                                       # no category key without a type


def test_an_unknown_loan_type_gets_todays_list(on, monkeypatch):
    with_on = qn.field_catalogue()
    monkeypatch.setattr(get_settings(), "new_questionnaire", "off")
    assert qn.field_catalogue() == with_on                                     # no category keys added
    assert qn.field_catalogue("Home Loan") == with_on                          # off: the loan type changes nothing


def test_a_note_fills_the_categorys_answers(on, monkeypatch):
    seen = {}

    def fake(llm, clean, loan_type=""):
        seen["catalogue"] = qn.field_catalogue(loan_type)
        return SimpleNamespace(fields={"loan_type": "Home Loan", "hl_purpose": "Resale", "legal_cat": "Gram Panchayat",
                                       "perm_pin": "411001", "lrd_kind": "Fresh", "loan_amount": "60 lakh"})
    monkeypatch.setattr(intake, "_extract", fake)
    monkeypatch.setattr(intake, "get_llm", lambda kind: object())
    case, filled, rejected = intake.extract("Resale HL in Pune, 60 lakh, gram panchayat property", {})
    assert "hl_purpose:" in seen["catalogue"] and "lrd_kind:" not in seen["catalogue"]   # read from the words
    assert case["hl_purpose"] == "Resale" and case["legal_cat"] == "Gram Panchayat" and case["perm_pin"] == "411001"
    assert [r["key"] for r in rejected] == ["lrd_kind"]                        # not a Home Loan question


# ------------------------------------------------------------------ case sheet sections
def test_the_case_sheet_groups_answers_by_section(on):
    case, _, _ = walk("Home Loan", {"profile": "Salaried", "hl_purpose": "Resale"})
    rows = {r["key"]: r["section"] for r in qn.answered_summary(case)}
    assert rows["name"] == "Customer" and rows["net_salary"] == "Common questions"
    assert rows["legal_cat"] == "B. Resale purchase" and rows["ownership_proof"] == "Checking points"


# ------------------------------------------------------------------ documents
def test_a_document_line_can_be_kept_to_a_branch(on, monkeypatch):
    line = {"loan_types": ["Used Car"], "profiles": [], "purposes": [cats.CAR_REFI], "constitutions": []}
    refi = {"loan_type": "Used Car", "car_txn": cats.CAR_REFI}
    used = {"loan_type": "Used Car", "car_txn": cats.CAR_USED}
    assert doc_checklist._applies(line, refi) and not doc_checklist._applies(line, used)
    monkeypatch.setattr(get_settings(), "new_questionnaire", "off")
    assert not doc_checklist._applies(line, refi)                              # off: the purposes as before


# ------------------------------------------------------------------ project appraisal (checkpoint 7)
def _cp7(case, loan_type):
    res = cl.evaluate_checklist(case, Program(id="x", name="x", loan_type=loan_type), checkpoint_rules=True)
    return next(r for r in res if r.id == 7)


def test_a_project_appraisal_is_not_asked_for_foir_income(on, monkeypatch):
    monkeypatch.setattr(get_settings(), "loan_checklist", "on")
    case, _, _ = walk("Construction Finance", {"existing_proj_loan": "No"})
    cp = _cp7(case, "Construction Finance")
    assert cp.result == cl.INFO and "DSCR" in cp.reason and not cp.ask
    status = rules.evaluate(Program(id="x", name="x", loan_type="Construction Finance"), case)["status"]
    assert status != "Strong Match"                                            # still not a match without appraisal
    monkeypatch.setattr(get_settings(), "new_questionnaire", "off")
    assert _cp7(case, "Construction Finance").result == cl.NEEDS_DETAIL        # off: as before


# ------------------------------------------------------------------ self-construction LTV
def test_self_construction_ltv_is_on_plot_value_plus_the_construction_estimate(on, monkeypatch):
    case, _, _ = walk("Home Loan", {"profile": "Salaried", "hl_purpose": "Self Construction", "plot_value": "40 lakh",
                                    "constr_cost": "35 lakh", "loan_amount": "50 lakh"})
    p = Program(id="x", name="x", loan_type="Home Loan", max_ltv=0.8)
    ltv = next(c for c in rules.evaluate(p, case)["checks"] if c["criterion"] == "LTV")
    assert ltv["result"] == rules.PASS and "plot value ₹40,00,000 + construction estimate ₹35,00,000" in ltv["detail"]
    monkeypatch.setattr(get_settings(), "new_questionnaire", "off")
    ltv = next(c for c in rules.evaluate(p, case)["checks"] if c["criterion"] == "LTV")
    assert ltv["result"] == rules.UNKNOWN                                      # off: as before (no base read)


# ------------------------------------------------------------------ copy a loan case to the case sheet
def test_a_loan_case_copied_to_the_sheet_goes_through_the_categorys_checks(on):
    case, filled, rejected = intake.merge_fields({}, {"loan_type": "Personal Loan", "net_salary": "90000",
                                                      "perm_pin": "41100", "turnover": "2 cr"})
    assert "net_salary" in filled and case["profile"] == "Salaried"
    assert {r["key"] for r in rejected} == {"perm_pin", "turnover"}            # bad PIN; not a PL question


def test_an_ordinary_loans_foir_checkpoint_is_untouched(on, monkeypatch):
    """Only a project appraisal's FOIR note becomes information: a Home Loan whose FOIR was worked out keeps its
    result (the condition must not hold just because nothing failed)."""
    monkeypatch.setattr(get_settings(), "loan_checklist", "on")
    case, _, _ = walk("Home Loan", {"profile": "Salaried", "hl_purpose": "Resale", "loan_amount": "10 lakh"})
    res = cl.evaluate_checklist(case, Program(id="x", name="x", loan_type="Home Loan"), checkpoint_rules=True)
    assert next(r for r in res if r.id == 7).result == cl.RULE_NOT_LOADED


def test_checking_points_count_only_what_the_case_is_asked(on):
    """The PDF's sections keep the PDF's numbers; the checking points are the app's own list, so "n of N" counts
    the points this case is asked (a builder purchase is not asked the property type: 3 of 3, not 4 of 5)."""
    _, asked, heads = walk("Home Loan", {"profile": "Salaried", "hl_purpose": "New Purchase"})
    checks = [h for h in heads if h.startswith("Checking points")]
    assert checks == ["Checking points · 1 of 3 · Salary credits", "Checking points · 2 of 3 · Ownership proof",
                      "Checking points · 3 of 3 · Legal category"]
    assert not any(h.startswith("Checking points:") for h in heads)          # one checking-points section
    _, _, heads = walk("Car Loan", {"car_txn": "New car purchase", "profile": "Salaried", "missing_owner": "Customer"})
    assert heads[-2:] == ["Checking points · 4 of 4 · Missing items"] * 2    # its two questions, one heading
