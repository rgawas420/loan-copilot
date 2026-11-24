"""Stage 3 of the four business loan types (NEW_LOAN_TYPES_PROMPT.md): the figures and red flags worked out by code
from the intake answers (app/rag/business_figures.py). Every expected figure is worked by hand in the comments; a
missing input gives no figure; lender numbers are labelled illustrative."""
from datetime import date

import pytest

from app.core.config import get_settings
from app.rag.rules import rupees
from app.rag import business_figures as bf
from app.rag import case_flags
from app.rag.eligibility import emi
from tests.test_business_intake import walk


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setattr(get_settings(), "new_loan_types", "on")


def rows(f):
    return {r.label: r.value for r in f.rows}


def test_off_there_are_no_figures_or_flags():
    case = {"loan_type": "MSME Loan", "udyam_class": "Not registered"}
    assert bf.figures(case) is None and bf.red_flags(case) == []


# ------------------------------------------------------------------ Project Finance
def test_project_finance_figures(on):
    case, _, _ = walk("Project Finance")
    r = rows(bf.figures(case))
    # cost 1 cr + 2 cr + 3 cr + 20 lakh + 30 lakh = 6.5 cr
    assert r["Total project cost"] == "₹6,50,00,000"
    # promoters: land 1 cr + cash 50 lakh + to come 20 lakh = 1.7 cr = 26.2% of 6.5 cr
    assert r["Promoter contribution"] == "₹1,70,00,000" and r["Promoter share of cost"] == "26.2%"
    # means: term loan 50 lakh + promoters 1.7 cr + subsidy 0 + other 0 = 2.2 cr; gap 6.5 − 2.2 = 4.3 cr
    assert r["Means of finance"] == "₹2,20,00,000" and r["Funding gap"] == "₹4,30,00,000"
    assert r["Debt : equity"] == "0.29 : 1" and r["Loan to cost"] == "7.7%"
    # instalment: 50 lakh at 11% (illustrative) over 7 years ≈ ₹85,613; DSCR = 1.2 cr ÷ ((85,613 + 40,000) × 12)
    new = emi(50e5, 11.0, 7)
    assert abs(new - 85613) < 2
    assert r["DSCR"] == f"{1.2e7 / ((new + 40000) * 12):.2f}" == "7.96"
    f = bf.figures(case)
    assert any("illustrative" in a for a in f.assumptions) and "Months to first revenue" in r


def test_a_missing_input_gives_no_figure(on):
    f = bf.figures({"loan_type": "Project Finance", "cost_heads": "1 cr / 0 / 0 / 0 / 0", "project_cost": "10000000",
                    "loan_amount": "50 lakh"})
    r = rows(f)
    assert "DSCR" not in r and "Promoter contribution" not in r and "Funding gap" not in r
    assert any("yearly cash" in m for m in f.missing)


# ------------------------------------------------------------------ Machinery
def test_machinery_new_machine_figures(on):
    case, _, _ = walk("Machinery Loan")
    r = rows(bf.figures(case))
    assert r["Eligible asset value"] == "₹50,00,000"              # cost before GST, GST not financed
    assert r["Loan to value"] == "100%"                            # 50 lakh ÷ 50 lakh
    assert r["Customer's own share"] == "16.7%"                    # (5 + 5 lakh) ÷ 60 lakh
    assert "Funding gap" not in r                                  # 60 − 10 − 50 = 0
    new = emi(50e5, 12.0, 5)                                       # tenure 60 months asked; rate illustrative
    assert r["New instalment (indicative)"] == rupees(new) == "₹1,11,222"    # 50 lakh at 12% over 5 years
    assert r["DSCR"] == f"{25e5 / ((new + 40000) * 12):.2f}" == "1.38"   # latest profit 25 lakh
    assert r["Payback from the extra cash"] == "25 months"         # 50 lakh ÷ 2 lakh a month
    assert r["Turnover growth"] == "16.7%"                         # 3 cr to 3.5 cr


def test_machinery_used_takes_the_lower_valuation_and_takeover_adds_up(on):
    used, _, _ = walk("Machinery Loan", {"mach_request": "Used machine", "mach_purpose": "Other", "valuation": "40 lakh",
                                         "mfg_year": "2016", "residual_life": "10"})
    r = rows(bf.figures(used))
    assert r["Eligible asset value"] == "₹40,00,000"               # lower of 50 lakh cost and 40 lakh valuation
    assert r["Machine age at loan end"].startswith(f"{date.today().year - 2016 + 5} years")   # age now + 5 years
    take, _, _ = walk("Machinery Loan", {"mach_request": "Takeover of machinery loan", "mach_purpose": "Other"})
    assert rows(bf.figures(take))["Takeover amount"] == "₹25,00,000"   # 20 lakh foreclosure + 5 lakh


# ------------------------------------------------------------------ Medical
def test_medical_figures(on):
    case, _, _ = walk("Medical Equipment Loan")
    r = rows(bf.figures(case))
    # items 4 cr / 72 lakh tax / 10 lakh / 8 lakh / 20 lakh: without taxes 4.38 cr; total 5.1 cr
    assert r["Eligible equipment value"] == "₹4,38,00,000"
    assert r["Funding gap"] == "₹4,55,00,000"                      # 5.1 cr − 5 lakh own − 50 lakh loan
    # 300 × (6,000 − 800) − 4 lakh = 15.6 lakh − 4 lakh = 11.6 lakh
    assert r["Monthly surplus from the equipment"] == "₹11,60,000"
    new = emi(50e5, 12.0, 5)
    assert r["Instalment cover from the equipment"] == f"{11.6e5 / new:.2f} times"


# ------------------------------------------------------------------ MSME
def test_msme_figures_and_cgtmse_screen(on):
    case, _, _ = walk("MSME Loan")
    r = rows(bf.figures(case))
    assert r["Term loan need"] == "₹20,00,000"                     # quotations 25 lakh − 5 lakh
    assert r["Working capital by turnover method"] == "₹70,00,000"   # 20% of 3.5 cr
    assert r["Working capital cycle"] == "75 days"                 # 45 + 60 − 30
    assert r["Working capital need by holding period"] == "₹71,91,781"   # 3.5 cr × 75 ÷ 365
    # DP: stock 40 lakh × 75% + receivables (60 − 5 overdue) lakh × 75% − creditors 25 lakh = 30 + 41.25 − 25
    assert r["Drawing power"] == "₹46,25,000"
    assert r["Existing limits used"] == "60%"                       # 30 ÷ 50 lakh
    assert r["CGTMSE screen"] == "Looks eligible to be screened"
    assert "DSCR" not in r                                         # TL + CC: no single instalment to test


@pytest.mark.parametrize("over,result", [
    ({"udyam_class": "Medium"}, "Not likely"),
    ({"udyam_class": "Not registered"}, "Check Udyam first"),
    ({"collateral_free": "No, collateral is available"}, "Not needed"),
    ({"loan_amount": "12 cr"}, "Above the ceiling"),
    ({}, "Looks eligible to be screened"),
])
def test_cgtmse_screen_never_promises_cover(on, over, result):
    case = {"loan_type": "MSME Loan", "udyam_class": "Micro", "collateral_free": "Yes, without collateral",
            "loan_amount": "50 lakh", **over}
    got, why = bf.cgtmse_screen(case)
    assert got == result and "eligible for CGTMSE" not in why
    if result == "Looks eligible to be screened":
        assert "lender applies" in why and "assumption" in why


# ------------------------------------------------------------------ red flags
def _flags(case):
    return " | ".join(case_flags.red_flags(case, {}))


def test_project_red_flags(on):
    case, _, _ = walk("Project Finance", {"promoter_land": "0", "promoter_cash": "20 lakh", "promoter_balance": "10 lakh",
                                          "site_tenure": "Leased", "lease_years_left": "8", "lease_renewal": "No renewal right",
                                          "approvals_pending": "Fire NOC", "approvals_delay": "Yes",
                                          "offtake_evidence": "None yet", "breakeven_util": "80",
                                          "late_start_cover": "Not covered", "subsidy_expected": "50 lakh",
                                          "subsidy_received": "Do Not Know"})
    t = _flags(case)
    for words in ("Promoter contribution is 4.6%", "Funding gap", "Pending approvals", "still have to bring in",
                  "subsidy not yet received", "No orders", "Break-even at 80%", "repayments if sales start late",
                  "no renewal right"):
        assert words in t, words


def test_machinery_red_flags(on):
    case, _, _ = walk("Machinery Loan", {"mach_request": "Refinance of owned machine", "mach_purpose": "Other",
                                         "ownership_docs": "Purchase invoice", "machine_charged": "An existing machinery loan",
                                         "valuation": "Do Not Know", "residual_life": "3", "machine_condition": "Poor",
                                         "bounces_6m": "Yes", "overdue_6m": "2"})
    t = _flags(case)
    for words in ("Refinance without both", "already charged", "No independent valuation", "remaining life of 3",
                  "condition is poor", "EMI bounces", "2 overdue"):
        assert words in t, words


def test_medical_red_flags(on):
    case, _, _ = walk("Medical Equipment Loan", {"registration": "No", "med_cond": "Refurbished",
                                                 "service_history": "No records", "approvals_pending": "AERB licence",
                                                 "operator_available": "Do Not Know", "volume_basis": "Estimate only",
                                                 "collection_days": "120", "itr_bank_available": "ITRs only"})
    t = _flags(case)
    for words in ("registration is not confirmed", "no service records", "approvals pending (AERB licence)",
                  "operators", "estimate only", "Collections take 120 days", "not both available", "Funding gap"):
        assert words in t, words


def test_msme_red_flags(on):
    case, _, _ = walk("MSME Loan", {"udyam_class": "Not registered", "ccod_util_pct": "95", "excess_drawings": "Yes",
                                    "debtors_overdue": "20 lakh", "cgtmse_existing": "Yes",
                                    "cgtmse_detail": "Test Bank TL", "cgtmse_amount": "20 lakh"})
    t = _flags(case)
    for words in ("No Udyam registration", "CC/OD used 95%", "Excess drawings", "33.3% of receivables",
                  "existing CGTMSE cover"):
        assert words in t, words


def test_a_clean_case_raises_no_business_flags(on):
    case, _, _ = walk("MSME Loan")
    assert bf.red_flags(case) == []


def test_do_not_know_is_never_a_number(on):
    f = bf.figures({"loan_type": "Machinery Loan", "mach_request": "Used machine", "valuation": "Do Not Know",
                    "loan_amount": "30 lakh", "tenure_months": "60"})
    assert "Eligible asset value" not in rows(f) and any("valuation" in m for m in f.missing)
