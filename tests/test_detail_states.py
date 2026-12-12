"""The four states of a customer detail (app/rag/detail_states.py, NATURAL_ANSWERS_PROMPT.md stage 1): a confirmed
"none" survives follow-ups and is never asked again, an unknown is never counted as zero, and with NATURAL_ANSWERS=off
case memory behaves exactly as before."""
import uuid

import pytest

from app.core.config import get_settings
from app.main import app  # noqa: F401  (creates the tables, as tests/test_case_memory.py does)
from app.rag import case_memory, case_sheet, detail_states as ds, profile
from app.services import accounts, loan_cases
from app.services.loan_cases import LoanCase


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setattr(get_settings(), "natural_answers", "on")


@pytest.fixture
def off(monkeypatch):
    monkeypatch.setattr(get_settings(), "natural_answers", "off")


def _user_conv():
    u = accounts.register(f"ds-{uuid.uuid4().hex[:8]}@example.com", "Partner", "correct-horse")
    conv = accounts.create_conversation(u["id"], "Chat", {"messages": []})
    return u["id"], conv["id"]


def _say(uid, cid, text):
    return case_memory.resolve(text, uid, cid).commit()


LAP = "Which bank can provide a LAP loan to a self-employed customer in Pune?"


# ------------------------------------------------------------------ the states themselves
@pytest.mark.parametrize("key, value, want", [
    ("existing_emi", None, ds.NOT_PROVIDED_STATE), ("existing_emi", "Not provided", ds.NOT_PROVIDED_STATE),
    ("existing_emi", "None", ds.NONE_STATE), ("existing_emi", "nil", ds.NONE_STATE), ("existing_emi", "no", ds.NONE_STATE),
    ("existing_emi", "₹15,000", ds.STATED_STATE), ("cibil", "Unknown", ds.UNKNOWN_STATE),
    ("cibil", "not known", ds.UNKNOWN_STATE), ("cibil", "pata nahi", ds.UNKNOWN_STATE), ("cibil", "745", ds.STATED_STATE),
    ("property_location", "none", ds.STATED_STATE),       # "none" is no answer for a city: normalise drops it
])
def test_state_of_a_value(key, value, want):
    assert ds.state(key, value) == want


def test_normalise_keeps_none_and_unknown_and_drops_what_means_nothing():
    assert ds.normalise("existing_emi", "nil") == "None"
    assert ds.normalise("cibil", "doesn't know") == "Unknown"
    assert ds.normalise("existing_emi", "Not provided") is None
    assert ds.normalise("property_location", "no") is None
    assert ds.normalise("monthly_income", "₹80,000") == "₹80,000"


def test_only_a_none_of_an_emi_or_due_is_zero():
    assert ds.amount("existing_emi", "None") == 0.0
    assert ds.amount("existing_loans", "None") is None        # no loans is not an amount
    assert ds.amount("cibil", "Unknown") is None
    assert ds.amount("existing_emi", "Unknown") is None       # an unknown is never zero


@pytest.mark.parametrize("text, want", [
    ("Customer has no existing EMI.", {"existing_emi": "None"}),
    ("No other loans running.", {"existing_emi": "None"}),
    ("EMI is nil.", {"existing_emi": "None"}),
    ("koi EMI nahi hai", {"existing_emi": "None"}),
    ("CIBIL not known.", {"cibil": "Unknown"}),
    ("Customer doesn't know his CIBIL score.", {"cibil": "Unknown"}),
    ("cibil pata nahi", {"cibil": "Unknown"}),
    ("Property value is not known yet.", {"property_value": "Unknown"}),
    ("I don't know the minimum CIBIL cut-off for HDFC.", {}),     # about a policy, not the customer
    ("No EMI of 20,000 was missed.", {}),                       # an amount follows: not a "no EMI"
])
def test_reading_none_and_unknown_from_a_message(text, want):
    assert ds.read(text, {}) == want


def test_a_detail_already_given_a_value_is_not_overwritten():
    assert ds.read("CIBIL not known, no existing EMI", {"cibil": "720", "existing_emi": "₹5,000"}) == {}


# ------------------------------------------------------------------ case memory, switch on
def test_a_confirmed_none_survives_followups_and_is_never_asked_again(on):
    uid, cid = _user_conv()
    _say(uid, cid, LAP)
    r = _say(uid, cid, "Customer has no existing EMI.")
    assert [c.text() for c in r.changes] == ["Existing EMI None"]
    for q in ["What is the minimum CIBIL score required?", "What is the maximum LTV?", "What documents are required?"]:
        f = _say(uid, cid, q)
        assert f.case.facts["existing_emi"] == "None", q
        assert "Existing EMI" not in f.case.missing(), q
        assert "confirmed none by the partner" in f.text(), q
    case = loan_cases.cases(uid, cid)[0]
    assert case.amounts["existing_emi"] == 0.0


def test_an_unknown_is_kept_never_zero_and_not_asked_again(on):
    uid, cid = _user_conv()
    _say(uid, cid, LAP)
    _say(uid, cid, "CIBIL not known.")
    case = loan_cases.cases(uid, cid)[0]
    assert case.facts["cibil"] == "Unknown" and "cibil" not in case.amounts
    assert "CIBIL" not in case.missing()
    f = _say(uid, cid, "What is the maximum LTV?")
    assert "unknown to the partner; never assume it" in f.text()


def test_the_profile_readers_none_is_stored(on):
    uid, cid = _user_conv()
    res = case_memory.resolve(LAP, uid, cid)
    res.absorb({"loan_type": "LAP", "existing_emi": "None", "cibil": "Unknown", "monthly_income": "Not provided",
                "property_location": "no"})
    assert res.stated["existing_emi"] == "None" and res.amounts["existing_emi"] == 0.0
    assert res.stated["cibil"] == "Unknown" and "cibil" not in res.amounts
    assert res.stated.get("property_location") == "Pune"      # "no" is no city: the message's own city stays
    assert "monthly_income" not in res.stated


# ------------------------------------------------------------------ switch off: exactly as before
def test_off_none_and_unknown_are_not_stored(off):
    uid, cid = _user_conv()
    _say(uid, cid, LAP)
    _say(uid, cid, "Customer has no existing EMI.")
    _say(uid, cid, "CIBIL not known.")
    case = loan_cases.cases(uid, cid)[0]
    assert "existing_emi" not in case.facts and "cibil" not in case.facts
    res = case_memory.resolve(LAP, *_user_conv())
    res.absorb({"loan_type": "LAP", "existing_emi": "None", "cibil": "Unknown"})
    assert "existing_emi" not in res.stated
    assert res.stated.get("cibil") == "Unknown"         # off: only none / nil / no / not provided were ever dropped


# ------------------------------------------------------------------ eligibility and the answer
def test_a_none_emi_is_deducted_as_zero_and_an_unknown_one_is_shown_unknown(on):
    none = profile.compute({"loan_type": "Home Loan", "monthly_income": "₹1,00,000", "existing_emi": "None",
                            "loan_amount": "₹30,00,000"})
    assert none["existing_emi_known"] and none["existing_emi"] == 0
    unknown = profile.compute({"loan_type": "Home Loan", "monthly_income": "₹1,00,000", "existing_emi": "Unknown",
                               "loan_amount": "₹30,00,000"})
    assert not unknown["existing_emi_known"]
    assert "| Existing EMI | Unknown (not deducted) |" in unknown["table"]
    assert "existing EMIs are unknown, so none were deducted" in unknown["verdict"]


def test_off_an_unknown_emi_reads_as_before(off):
    c = profile.compute({"loan_type": "Home Loan", "monthly_income": "₹1,00,000", "existing_emi": "Unknown",
                         "loan_amount": "₹30,00,000"})
    assert "| Existing EMI | Not provided (not deducted) |" in c["table"]
    assert "existing EMIs were not provided" in c["verdict"]


def test_an_unknown_income_says_so(on):
    assert profile.compute({"loan_type": "Home Loan", "monthly_income": "Unknown"})["reason"] == "monthly income unknown"


def test_no_existing_loans_is_not_read_as_a_running_loan(on):
    p = profile.Profile(question="q", fields={"loan_type": "Home Loan", "existing_loans": "None"})
    assert "existing EMIs (or 'none')" in p.missing_for_eligibility()
    assert not any("existing loan(s)" in m for m in p.missing_for_eligibility())


def test_the_answer_is_told_each_details_state(on):
    f = {"loan_type": "Home Loan", "monthly_income": "₹90,000", "existing_emi": "None", "cibil": "Unknown",
         "property_location": "Pune"}
    p = profile.Profile(question="q", fields=f, calc=profile.compute(f))
    body = dict(p.sections()).get(next(t for t, _ in p.sections() if t.startswith("DETAIL STATES")))
    assert "- Existing EMI: confirmed none" in body and "- CIBIL: unknown" in body
    assert "- Required Loan: not provided yet" in body and "- Property Value: not provided yet" in body
    assert "Monthly Income" not in body                 # stated: not listed one by one
    assert not any("CIBIL" in m for m in p.missing_for_eligibility())      # unknown: not asked again


def test_a_personal_loan_is_not_told_about_a_property_value(on):
    f = {"loan_type": "Personal Loan", "monthly_income": "₹90,000"}
    p = profile.Profile(question="q", fields=f, calc=profile.compute(f))
    body = next(b for t, b in p.sections() if t.startswith("DETAIL STATES"))
    assert "Property Value" not in body


def test_off_the_answer_has_no_detail_states(off):
    f = {"loan_type": "Home Loan", "monthly_income": "₹90,000", "existing_emi": "None"}
    p = profile.Profile(question="q", fields=f, calc=profile.compute(f))
    assert not any(t.startswith("DETAIL STATES") for t, _ in p.sections())


def test_the_checklist_sheet_gets_zero_for_none_and_nothing_for_unknown(on):
    case = LoanCase(id="c1", ordinal=1, facts={"loan_type": "Personal Loan", "employment": "Salaried",
                                              "existing_emi": "None", "cibil": "Unknown"}, amounts={"existing_emi": 0.0})
    answers, _ = case_sheet.to_sheet(case, {})
    assert answers.get("existing_emi") == "0" and "cibil" not in answers
