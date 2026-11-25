"""Stage 2 of the four business loan types (NEW_LOAN_TYPES_PROMPT.md): the loan type and details a partner types,
in English and Hinglish, read without a model (app/rag/business_intake.py) into case memory, the case sheet and the
free-text intake. With NEW_LOAN_TYPES off, "msme loan" is a Business Loan as before."""
from types import SimpleNamespace

import pytest

from app.core.config import get_settings
from app.rag import business_intake as bi
from app.rag import case_memory as cm
from app.rag import case_sheet, intake
from app.rag import questionnaire as qn
from app.services.loan_cases import LoanCase


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setattr(get_settings(), "new_loan_types", "on")


# ------------------------------------------------------------------ the loan type
@pytest.mark.parametrize("text,off,on_", [
    ("MSME loan of 40 lakh", "Business Loan", "MSME Loan"),
    ("MSME loan of 40 lakh, CC limit", "", "MSME Loan"),                  # off: Business Loan and Working Capital
    ("sme customer needs funding, udyam small", None, "MSME Loan"),
    ("CGTMSE collateral free loan 50 lakh", None, "MSME Loan"),
    ("MSME LAP 1 cr against shop", "LAP", "LAP"),                         # a loan against property stays LAP
    ("unsecured business loan 25 lakh", "Business Loan", "Business Loan"),
    ("1.5T MRI for a diagnostic centre, 6 cr", None, "Medical Equipment Loan"),
    ("equipment loan for a CT scan machine", "Machinery Loan", "Medical Equipment Loan"),
    ("doctor loan for a cath lab", "Professional Loan", "Medical Equipment Loan"),
    ("used CNC machine 40 lakh", None, "Machinery Loan"),
    ("purani machine ka loan chahiye", None, "Machinery Loan"),
    ("machine loan refinance", "Machinery Loan", "Machinery Loan"),
    ("project finance for a greenfield plant, DPR ready", None, "Project Finance"),
    ("home loan 60 lakh in Pune", "Home Loan", "Home Loan"),
    ("home loan and an MSME loan", "", ""),                              # two products: no loan type taken
])
def test_the_loan_type_a_message_names(monkeypatch, text, off, on_):
    """off: what the switch-off reading must stay (None: not checked here)."""
    got_off = cm._loan_type(text)
    if off is not None:
        assert got_off == off
    monkeypatch.setattr(get_settings(), "new_loan_types", "on")
    assert cm._loan_type(text) == on_


def test_off_nothing_is_routed_or_read():
    assert bi.route_products("msme cc limit", ["Business Loan"]) == ["Business Loan"]
    assert bi.read_details("used machine, refinance", "Machinery Loan") == {}


# ------------------------------------------------------------------ details, English and Hinglish
@pytest.mark.parametrize("text,lt,expect", [
    ("refinance of my CNC machine", "Machinery Loan", {"mach_request": "Refinance of owned machine"}),
    ("takeover of machine loan from Test Bank", "Machinery Loan", {"mach_request": "Takeover of machinery loan"}),
    ("purani machine lena hai", "Machinery Loan", {"mach_request": "Used machine"}),
    ("brand new machine from Germany", "Machinery Loan", {"mach_request": "New machine"}),
    ("refurbished MRI for our hospital", "Medical Equipment Loan",
     {"med_cond": "Refurbished", "med_borrower": "Hospital"}),
    ("imported refurbished CT scanner, path lab", "Medical Equipment Loan",
     {"med_cond": "Imported refurbished", "med_borrower": "Diagnostic centre"}),
    ("clinic needs a dental chair", "Medical Equipment Loan", {"med_borrower": "Clinic"}),
    ("needs term loan and CC, udyam micro", "MSME Loan", {"msme_facility": "Both", "udyam_class": "Micro"}),
    ("TL aur CC dono chahiye", "MSME Loan", {"msme_facility": "Both"}),
    ("only OD limit, enhancement from 20 to 40 lakh", "MSME Loan", {"msme_facility": "CC or OD", "request_kind": "Enhancement"}),
    ("CC limit badhana hai", "MSME Loan", {"msme_facility": "CC or OD", "request_kind": "Enhancement"}),
    ("small enterprise, wants loan without collateral", "MSME Loan",
     {"udyam_class": "Small", "collateral_free": "Yes, without collateral"}),
    ("existing CGTMSE cover with Test Bank", "MSME Loan", {}),           # an existing cover is not the request
    ("greenfield unit on lease pe zameen in MIDC", "Project Finance", {"pf_stage": "New venture", "site_tenure": "Leased"}),
    ("expansion project on own land", "Project Finance", {"pf_stage": "Expansion", "site_tenure": "Owned"}),
    ("cc or term loan, not sure", "MSME Loan", {}),                      # named two ways: left out
    ("hospital wants an MSME CC limit", "MSME Loan", {"msme_facility": "CC or OD"}),   # no medical borrower here
])
def test_details_typed_in_chat(on, text, lt, expect):
    assert bi.read_details(text, lt) == expect


def test_case_memory_reads_details_with_the_active_cases_loan_type(on):
    facts, _ = cm.read("it's a refurbished unit, 4 years old", "Medical Equipment Loan")
    assert facts["med_cond"] == "Refurbished" and "loan_type" not in facts
    facts, _ = cm.read("MSME loan 40 lakh, TL + CC, proprietorship, CIBIL 760")
    assert facts["loan_type"] == "MSME Loan" and facts["msme_facility"] == "Both"
    assert facts["constitution"] == "Proprietorship" and facts["cibil"] == "760"
    mri = cm.read("refurbished MRI", "MSME Loan")[0]                          # the message's own type wins
    assert mri["loan_type"] == "Medical Equipment Loan" and mri["med_cond"] == "Refurbished"


def test_case_memory_off_is_unchanged():
    facts, _ = cm.read("MSME loan 40 lakh, TL + CC, proprietorship")
    assert facts.get("loan_type") == "Business Loan" and "msme_facility" not in facts and "constitution" not in facts


def test_the_router_accepts_the_new_types(on):
    assert cm._normalise("loan_type", "Medical Equipment Loan") == ("Medical Equipment Loan", None)
    assert cm._normalise("loan_type", "msme") == ("MSME Loan", None)


# ------------------------------------------------------------------ the case sheet
def test_case_sheet_and_loan_case_share_the_details(on):
    facts, _ = case_sheet.from_sheet({"loan_type": "MSME Loan", "msme_facility": "Both", "udyam_class": "Micro",
                                      "constitution": "LLP", "cibil": "760"})
    assert facts["msme_facility"] == "Both" and facts["udyam_class"] == "Micro" and facts["constitution"] == "LLP"
    case = LoanCase(id="c1", ordinal=1, facts={"loan_type": "Machinery Loan", "employment": "Self-employed",
                                               "mach_request": "Used machine", "tenure": "5 years",
                                               "annual_turnover": "₹3,00,00,000", "cibil": "740"}, amounts={})
    out, kept = case_sheet.to_sheet(case, {})
    assert out["loan_type"] == "Machinery Loan" and out["mach_request"] == "Used machine"
    assert out["tenure_months"] == "60" and out["cibil"] == "740"
    assert "profile" not in out and "turnover" not in out                 # set from the loan type / not asked there


def test_case_sheet_off_drops_a_new_type():
    case = LoanCase(id="c1", ordinal=1, facts={"loan_type": "MSME Loan", "msme_facility": "Both"}, amounts={})
    out, _ = case_sheet.to_sheet(case, {})
    assert "loan_type" not in out and "msme_facility" not in out


# ------------------------------------------------------------------ the free-text intake
def _fake(monkeypatch, fields):
    monkeypatch.setattr(intake, "get_llm", lambda *_: object())
    monkeypatch.setattr(intake, "_extract", lambda llm, clean, *loan_type: SimpleNamespace(fields=fields))


def test_free_text_intake_reads_the_type_and_details_without_the_model(on, monkeypatch):
    # the model read "MSME" as a Business Loan and gave a profile; the words decide
    _fake(monkeypatch, {"loan_type": "Business Loan", "profile": "Self-Employed Business", "loan_amount": "40 lakh",
                        "cibil": "760"})
    case, filled, rejected = intake.extract("MSME, udyam micro, wants 40 lakh TL + CC, CIBIL 760", {})
    assert case["loan_type"] == "MSME Loan" and case["udyam_class"] == "Micro" and case["msme_facility"] == "Both"
    assert case["loan_amount"] == "40 lakh" and case["profile"] == bi.BUSINESS and not rejected
    assert qn.next_question(case).key == "name"                         # only what is missing is asked


def test_free_text_intake_amount_lists_are_checked(on, monkeypatch):
    _fake(monkeypatch, {"loan_type": "Project Finance", "cost_heads": "1 cr / 2 cr"})
    case, filled, rejected = intake.extract("project finance, cost 1 cr land 2 cr civil", {})
    assert "cost_heads" not in case and rejected[0]["key"] == "cost_heads"


def test_the_extraction_list_names_the_new_questions_only_when_on(monkeypatch):
    off = qn.field_catalogue()
    assert "cost_heads" not in off and "MSME Loan" not in off
    monkeypatch.setattr(get_settings(), "new_loan_types", "on")
    on_ = qn.field_catalogue()
    assert "cost_heads" in on_ and "MSME Loan" in on_ and "Project Finance" in on_
    keys = {line.split(":")[0] for line in on_.splitlines()}
    assert not {"promoters", "buyers", "supplier", "existing_lenders", "cgtmse_detail"} & keys   # names: never sent
    assert intake._business_rule() and "MSME" in intake._business_rule()
