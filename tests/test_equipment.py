"""Construction equipment customer cases: the partner's JCB refinance question (2026-11-12) read, calculated and laid
out as a credit report (app/rag/equipment.py)."""
from datetime import date

import app.rag.equipment as equipment
import app.rag.profile as profile

JCB_Q = """Loan type: Construction equipment loan
purpose: refinance
make and model: JCB backhoe loader
-Calculate financial Eligibility: Maximum eligible amount, FOIR, LTV and DSCR?
- Suggest Lender Which banks/NBFCs accept the profile, and at what ROI?
-Provide required List of Documents, banker contact, Urban Money code, payout and expected TAT?
funding required: 90% of valuation
mfg date: 2019
existing fleet vehicles: 3 tippers and 1 excavator
Business vintage: 12 yrs
ITR Income: 34 lac
Turnover: 1.3cr
current obligations: 168000
business vintage proofs: Udyam, Shop Act, current account
business type: construction/mining site work
own property (home or office/worksite) in current location: yes
property ownership proof: electricity proof
any work order/agreement: own site
last Commercial vehicle loan date: 10-08-2026
CIBIL score: 735
CIBIL issue: no issues"""
TODAY = date(2026, 11, 12)


def _case():
    f = {}
    equipment.fill(JCB_Q, f)
    return f, equipment.Case(f, JCB_Q, today=TODAY)


def test_the_question_is_a_customer_case_and_a_ce_case():
    assert profile.detect(JCB_Q)
    assert equipment.applies("", JCB_Q) and equipment.applies("Construction Equipment", "")
    assert not equipment.applies("Commercial Vehicle", JCB_Q)          # a tipper fleet does not make a CV loan CE
    assert not equipment.applies("", "Home loan 50 lakh, existing fleet 2 excavators, which banks?")


def test_intake_lines_are_read():
    f, _ = _case()
    assert f["loan_type"] == "Construction Equipment"
    assert f["asset_make_model"] == "JCB backhoe loader" and f["manufacture_year"] == "2019"
    assert f["funding_required"] == "90% of valuation" and f["existing_emi"] == "168000"
    assert f["annual_income"] == "34 lac" and f["annual_turnover"] == "1.3cr" and f["cibil"] == "735"
    assert f["vintage_proofs"].startswith("Udyam") and f["business_vintage"] == "12 yrs"
    assert f["property_ownership_proof"] == "electricity proof" and f["own_property"] == "yes"
    assert f["last_loan_date"] == "10-08-2026" and f["credit_history"] == "no issues"
    assert "loan_purpose" in f and "?" not in "".join(f.values())    # the question lines are not fields


def test_figures_match_the_reference_answer():
    _, c = _case()
    assert c.foir_line().startswith("Current FOIR: **59.29%**")
    table, loans = c.headroom()
    assert "| 60% | ₹1,70,000 | ₹2,000 |" in table and "| 75% | ₹2,12,500 | ₹44,500 |" in table
    # at the app's CE assumption (12%, 4 years); the reference's 14% gives ₹16.29 lakh at 75%
    assert round(loans[-1] / 1e5, 2) == 16.9
    assert "1.69×" in c.dscr() and c.age == 7
    assert "| 4 years | 11 years |" in c.age_table()


def test_the_report_flags_what_the_reference_missed():
    _, c = _case()
    a = c.assessment()
    assert "address, not ownership" in a                       # an electricity bill is not ownership proof
    assert "Recent (3 months ago)" in a                        # the CV loan of 10-08-2026
    assert "High obligations" in a and "Generally acceptable" in a
    missing = c.missing("")
    assert missing[0].startswith("Machine's operating location") and any("valuation" in m for m in missing)
    assert any("recent CV loan" in m for m in missing)
    assert c.verdict("").startswith("Conditional eligibility:")
    assert "(example)" in c.ltv() and "90% LTV (requested)" in c.ltv()


def test_a_valuation_gives_the_loan_cash_out_and_its_foir():
    f, _ = _case()
    c = equipment.Case(dict(f, asset_valuation="20 lakh", existing_outstanding="6 lakh"), JCB_Q, today=TODAY)
    text = c.ltv()
    assert "₹18.00 lakh" in text and "Cash-out after closing the ₹6.00 lakh outstanding: ₹12.00 lakh" in text
    assert "with the requested loan's EMI" in c.dscr()


def test_profile_uses_the_ce_report_and_does_not_ask_for_the_city_first():
    f, _ = _case()
    p = profile.Profile(question=JCB_Q, fields=f)
    assert p.equipment and p.missing_for_bankers() == [] and p.case_topics() == ["Construction equipment"]
    names = [n for n, _ in p.sections(None)]
    assert names[0].startswith("CASE HEADER") and any(n.startswith("TAT TABLE") for n in names)
    assert any(n.startswith("CUSTOMER PROFILE TABLE") for n in names)
    assert profile.rules_for(p) is equipment.EQUIPMENT_RULES
    assert "| Make and Model | JCB backhoe loader |" in p.profile_table()
    plain = profile.Profile(question="Salaried 1L, HL 50L Pune, CIBIL 780, which banks?",
                            fields={"loan_type": "Home Loan"})
    assert profile.rules_for(plain) is profile.PROFILE_RULES
