"""Stage 1 of the four business loan types (NEW_LOAN_TYPES_PROMPT.md): Project Finance, Machinery Loan, Medical
Equipment Loan and MSME Loan asked from the partner's 15 questions (app/rag/business_intake.py) behind
NEW_LOAN_TYPES=on. Every branch is walked through the real questionnaire code; with the switch off nothing changes."""
import pytest

from app.core.config import get_settings
from app.rag import business_intake as bi
from app.rag import checklist_flow as cf
from app.rag import questionnaire as qn


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setattr(get_settings(), "new_loan_types", "on")


# Realistic answers by key; anything else by its answer type.
ANSWERS = {
    "name": "Shree Test Industries", "mobile": "9876500000", "pin": "411001", "age": "45", "overdue": "No",
    "settled": "No", "urgency": "Normal", "cibil": "760", "existing_emi": "40000", "loan_amount": "50 lakh",
    # project
    "pf_output": "Corrugated boxes", "pf_stage": "Expansion", "constitution": "Private Limited",
    "promoters": "Two directors", "similar_projects": "1", "project_location": "Chakan", "project_pin": "410501",
    "site_tenure": "Owned", "cost_heads": "1 cr / 2 cr / 3 cr / 20 lakh / 30 lakh", "wc_needed": "40 lakh",
    "first_disbursement": "01-03-2027", "promoter_land": "1 cr", "promoter_cash": "50 lakh", "promoter_balance": "20 lakh",
    "promoter_balance_by": "06-2027", "subsidy_expected": "0", "other_funding": "0", "approvals_in_place": "Factory licence",
    "approvals_pending": "None", "pct_complete": "30", "cost_to_complete": "4 cr", "cod_date": "12-2027",
    "offtake_evidence": "Purchase orders or agreements", "order_value": "2 cr", "buyers": "FMCG packers",
    "breakeven_util": "55", "breakeven_by": "12-2028", "cfads": "1.2 cr", "late_start_cover": "Promoter funds or a reserve",
    "guarantees": "0", "security_pledged": "None", "pf_docs": "Detailed project report, Cost estimates",
    # machinery
    "mach_request": "New machine", "mach_purpose": "Expansion", "tenure_months": "60", "biz_does": "Auto parts",
    "business_years": "8", "install_pin": "411019", "premises": "Owned", "machine": "Haas VF-2", "capacity": "5-axis",
    "mfg_year": "2026", "origin": "Imported", "supplier": "Acme Machines Pvt Ltd", "basic_cost": "50 lakh",
    "invoice_amt": "60 lakh", "advance_paid": "5 lakh", "margin": "5 lakh", "supplier_due": "03-2027",
    "extra_output": "30% more parts", "monthly_gain": "2 lakh", "gain_basis": "Orders in hand",
    "machine_condition": "Good", "operating_hours": "12000", "residual_life": "10", "valuation": "40 lakh",
    "ownership_docs": "Purchase invoice, Payment proof", "machine_charged": "No", "bt_lender": "Test Bank",
    "bt_outstanding": "20 lakh", "bt_topup": "5 lakh", "turnover_2y": "3 cr / 3.5 cr", "profit_2y": "20 lakh / 25 lakh",
    "credits_monthly": "28 lakh", "ccod_util_pct": "60", "emi_capacity": "1.5 lakh", "overdue_6m": "0",
    "bounces_6m": "No", "enquiries_6m": "2",
    # medical
    "med_borrower": "Diagnostic centre", "qualification": "MD Radiology", "registration": "Yes",
    "specialization": "Radiology", "practice_years": "12", "equipment_name": "1.5T MRI", "med_cond": "New",
    "med_use": "Additional service", "operational_by": "04-2027",
    "cost_items": "4 cr / 72 lakh / 10 lakh / 8 lakh / 20 lakh", "equip_age": "4",
    "service_history": "Partial records", "warranty_months": "12", "site_prep": "RF shielding",
    "operator_available": "Yes", "procedures_month": "300", "volume_basis": "Referral tie-ups",
    "fee_per_procedure": "6000", "cost_per_procedure": "800", "fixed_costs_month": "4 lakh", "payers": "A mix of these",
    "collection_days": "30", "receipts_2y": "2 cr / 2.4 cr", "income_2y": "40 lakh / 50 lakh",
    "itr_bank_available": "Both", "lease_rentals": "0",
    # msme
    "udyam_class": "Small", "regd_pin": "411001", "biz_pin": "411026", "msme_purpose": "Raw material and a press",
    "needed_by": "02-2027", "msme_facility": "Both", "request_kind": "Fresh", "assets_to_buy": "Hydraulic press",
    "quotation_total": "25 lakh", "stock_days": "45", "debtor_days": "60", "creditor_days": "30", "stock": "40 lakh",
    "debtors": "60 lakh", "creditors": "25 lakh", "debtors_overdue": "5 lakh", "gst_registered": "Yes",
    "gst_sales_cy": "2.8 cr", "abb": "4 lakh", "existing_lenders": "Test Bank", "existing_limits": "50 lakh",
    "existing_outstanding": "30 lakh", "cgtmse_existing": "No", "assets_charged": "None",
    "collateral_free": "Yes, without collateral", "excess_drawings": "No",
    "msme_docs": "Udyam certificate, Financials, ITRs, GST returns, Bank statements",
}
BY_KIND = {"money": "10 lakh", "money_dk": "10 lakh", "count": "1", "count_dk": "0", "years": "5", "years_dk": "5",
           "percent": "10", "date": "01-2027", "text": "Test", "months": "60", "pin": "411001"}


def walk(loan, overrides=None):
    """Answer every question the intake asks: (case, keys in order, payloads)."""
    case, asked, payloads = {}, [], []
    answers = {"loan_type": loan, **ANSWERS, **(overrides or {})}
    for _ in range(120):
        q = qn.next_question(case)
        if q is None:
            break
        payloads.append(qn.question_payload(q, case))
        v = answers.get(q.key) or (q.options[0] if q.options else BY_KIND.get(qn.kind_of(q), "1"))
        new, err = qn.apply_answer(case, q.key, v)
        if isinstance(err, qn.NeedsConfirm):
            new, err = qn.apply_answer(case, q.key, v, confirm=True)
        assert err is None, (loan, q.key, v, err)
        case = new
        asked.append(q.key)
    return case, asked, payloads


# ------------------------------------------------------------------ switch off: nothing changes
def test_off_the_chips_and_machinery_questions_are_as_before():
    assert qn.case_loan_types() == qn.CASE_LOAN_TYPES
    assert not any(t in qn.CASE_LOAN_TYPES for t in bi.NEW_TYPES)
    _, asked, payloads = walk("Machinery Loan", {"profile": "Self-Employed Business", "machine_cond": "New"})
    assert {"machine", "machine_cond", "brand", "cmr"} <= set(asked) and "mach_request" not in asked
    assert all("checkpoint" not in p for p in payloads)


def test_off_a_new_type_typed_is_not_accepted_as_a_loan_type():
    _, err = qn.apply_answer({}, "loan_type", "MSME Loan")
    assert err and err.startswith("Choose one of")


# ------------------------------------------------------------------ switch on
def test_on_the_chips_gain_the_three_types_next_to_their_relatives(on):
    types = qn.case_loan_types()
    assert types.index("MSME Loan") == types.index("Business Loan") + 1
    assert types.index("Medical Equipment Loan") == types.index("Machinery Loan") + 1
    assert types.index("Project Finance") == types.index("Construction Finance") + 1
    assert qn.next_payload({})["question"]["options"] == types


@pytest.mark.parametrize("loan,overrides,must,never", [
    ("Project Finance", {}, {"cost_heads", "cfads", "pf_docs", "order_value"},
     {"lease_years_left", "subsidy_source", "approvals_delay", "promoter_balance_by_x"}),
    ("Project Finance", {"site_tenure": "Leased", "subsidy_expected": "50 lakh", "subsidy_received": "Do Not Know",
                         "approvals_pending": "Pollution consent"},
     {"lease_years_left", "lease_renewal", "subsidy_source", "subsidy_received", "approvals_delay"}, set()),
    ("Machinery Loan", {}, {"supplier", "invoice_amt", "advance_paid", "extra_output"},
     {"valuation", "ownership_docs", "bt_lender", "machine_charged"}),
    ("Machinery Loan", {"mach_request": "Used machine", "mach_purpose": "Other"},
     {"supplier", "valuation", "machine_charged"}, {"ownership_docs", "bt_lender", "extra_output"}),
    ("Machinery Loan", {"mach_request": "Refinance of owned machine", "mach_purpose": "Other"},
     {"ownership_docs", "valuation", "machine_charged"}, {"supplier", "invoice_amt", "bt_lender"}),
    ("Machinery Loan", {"mach_request": "Takeover of machinery loan", "mach_purpose": "Other"},
     {"bt_lender", "bt_outstanding", "bt_topup", "valuation"}, {"supplier", "ownership_docs"}),
    ("Medical Equipment Loan", {}, {"cost_items", "procedures_month", "receipts_2y"}, {"equip_age", "valuation"}),
    ("Medical Equipment Loan", {"med_cond": "Refurbished", "valuation": "Do Not Know"},
     {"equip_age", "service_history", "warranty_months", "residual_life", "valuation"}, set()),
    ("MSME Loan", {}, {"assets_to_buy", "stock_days", "existing_limits", "msme_docs"}, {"cgtmse_detail", "collateral_value"}),
    ("MSME Loan", {"msme_facility": "Term loan", "existing_lenders": "None", "cgtmse_existing": "Yes",
                   "cgtmse_detail": "Test Bank term loan", "cgtmse_amount": "20 lakh",
                   "collateral_free": "No, collateral is available", "collateral_value": "80 lakh"},
     {"assets_to_buy", "cgtmse_detail", "cgtmse_amount", "collateral_value"},
     {"stock_days", "existing_limits", "ccod_util_pct"}),
    ("MSME Loan", {"msme_facility": "CC or OD"}, {"stock_days", "debtor_days"}, {"assets_to_buy", "quotation_total"}),
])
def test_every_branch_reaches_the_end_and_is_ready(on, loan, overrides, must, never):
    case, asked, payloads = walk(loan, overrides)
    assert must <= set(asked) and not (never & set(asked)), (set(asked) & never, must - set(asked))
    assert qn.intake_complete(case)[0], qn.intake_complete(case)
    # the common questions first, then the intake in the partner's order: steps never go backwards
    assert asked[:8] == ["loan_type", "name", "mobile", "pin", "age", "overdue", "settled", "urgency"]
    steps = [bi.step_of(case, k) for k in asked[8:]]
    assert steps == sorted(steps) and steps[0] == 1 and steps[-1] == 15
    # profile is set from the loan type, never asked
    assert "profile" not in asked and case["profile"] in (bi.BUSINESS, bi.PROFESSIONAL)
    heads = [p["checkpoint"]["heading"] for p in payloads if p.get("checkpoint")]
    assert heads[0].startswith("1 of 15 · ") and all(" of 15 · " in h for h in heads)
    assert len(asked) == len(set(asked))                              # nothing asked twice


def test_question_counts_match_the_audit(on):
    counts = {}
    for loan, over in [("Project Finance", {}), ("Machinery Loan", {}), ("Medical Equipment Loan", {}),
                       ("MSME Loan", {})]:
        counts[loan] = len(walk(loan, over)[1])
    assert 40 <= counts["Project Finance"] <= 48 and 30 <= counts["Machinery Loan"] <= 43
    assert 38 <= counts["Medical Equipment Loan"] <= 47 and 40 <= counts["MSME Loan"] <= 50, counts


def test_profile_follows_the_medical_borrower(on):
    assert walk("Medical Equipment Loan", {"med_borrower": "Clinic"})[0]["profile"] == bi.PROFESSIONAL
    assert walk("Medical Equipment Loan")[0]["profile"] == bi.BUSINESS


def test_worked_out_totals(on):
    pf = walk("Project Finance")[0]
    assert pf["project_cost"] == "65000000"                          # 1 cr + 2 cr + 3 cr + 20 lakh + 30 lakh
    med = walk("Medical Equipment Loan")[0]
    assert med["invoice_amt"] == str(int(4e7 + 72e5 + 1e6 + 8e5 + 2e6)) and med["basic_cost"] == str(int(4e7 + 1e6 + 8e5 + 2e6))


def test_needed_to_match_lenders_follows_the_branch(on):
    refi = walk("Machinery Loan", {"mach_request": "Refinance of owned machine", "mach_purpose": "Other"})[0]
    assert "invoice_amt" not in qn.critical_keys(refi) and qn.enough_info(refi)[0]
    assert "invoice_amt" in qn.critical_keys({"loan_type": "Machinery Loan", "mach_request": "New machine"})
    assert "cost_heads" in qn.critical_keys({"loan_type": "Project Finance"})


# ------------------------------------------------------------------ answers
def _q(case, key):
    return qn.find_question(case, key)


def test_tick_several(on):
    c = {"loan_type": "Project Finance"}
    q = _q(c, "pf_docs")
    assert qn.kind_of(q) == "multi" and qn.question_payload(q, c)["kind"] == "multi"
    assert qn.validate(q, "cost estimates, detailed project report")[0] == "Detailed project report, Cost estimates"
    assert qn.validate(q, "all")[0].count(", ") == 4
    assert qn.validate(q, "none")[0] == "None of these"
    assert qn.validate(q, "None of these, Cost estimates")[1]
    assert "is not one of" in qn.validate(q, "DPR, horoscope")[1]


def test_amount_lists_need_every_part(on):
    q = _q({"loan_type": "Project Finance"}, "cost_heads")
    assert "5 amounts" in qn.validate(q, "1 cr / 2 cr")[1]
    assert qn.validate(q, "1 cr / 2 cr / 3 cr / 0 / 0")[1] is None
    q2 = _q({"loan_type": "MSME Loan"}, "turnover_2y")
    assert "2 amounts" in qn.validate(q2, "3 cr")[1]


def test_do_not_know_where_offered(on):
    c = {"loan_type": "Machinery Loan", "mach_request": "Used machine"}
    for key in ("valuation", "residual_life", "operating_hours"):
        q = _q(c, key)
        assert qn.validate(q, "pata nahi")[0] == "Do Not Know"
        assert qn.question_payload(q, c)["quick"] == ["Do Not Know"]
    assert qn.validate(_q(c, "loan_amount"), "Do Not Know")[1]           # never for the amount


def _err(case, key, value):
    return qn.apply_answer(case, key, value)[1]


def test_unusual_answers_are_asked_back_and_impossible_ones_refused(on):
    pf = {"loan_type": "Project Finance", "cost_heads": "1 cr / 2 cr / 3 cr / 0 / 0", "promoter_land": "0",
          "promoter_cash": "20 lakh", "subsidy_expected": "10 lakh", "loan_amount": "1 cr"}
    assert isinstance(_err(pf, "promoter_balance", "10 lakh"), qn.NeedsConfirm)       # 30 lakh of 6 cr = 5%
    assert _err(pf, "promoter_balance", "1.2 cr") is None
    assert not isinstance(_err(pf, "subsidy_received", "20 lakh"), qn.NeedsConfirm)   # more than expected: refused
    assert _err(pf, "subsidy_received", "20 lakh") and _err(pf, "subsidy_received", "5 lakh") is None
    assert _err(pf, "cost_to_complete", "7 cr") and not isinstance(_err(pf, "cost_to_complete", "7 cr"), qn.NeedsConfirm)
    assert isinstance(_err({**pf, "site_tenure": "Leased"}, "lease_years_left", "3"), qn.NeedsConfirm)
    m = {"loan_type": "Machinery Loan", "mach_request": "Used machine", "tenure_months": "84", "basic_cost": "50 lakh",
         "loan_amount": "70 lakh"}
    assert isinstance(_err(m, "residual_life", "4"), qn.NeedsConfirm)
    assert _err(m, "mfg_year", "2099") and not isinstance(_err(m, "mfg_year", "2099"), qn.NeedsConfirm)
    assert _err(m, "invoice_amt", "40 lakh") and not isinstance(_err(m, "invoice_amt", "40 lakh"), qn.NeedsConfirm)
    assert isinstance(_err(m, "invoice_amt", "60 lakh"), qn.NeedsConfirm)              # loan above the cost
    s = {"loan_type": "MSME Loan", "debtors": "10 lakh"}
    assert _err(s, "debtors_overdue", "12 lakh") and _err(s, "debtors_overdue", "2 lakh") is None
    assert isinstance(_err(s, "credits_monthly", "2 cr"), qn.NeedsConfirm)
    med = {"loan_type": "Medical Equipment Loan", "fee_per_procedure": "1000"}
    assert isinstance(_err(med, "cost_per_procedure", "1200"), qn.NeedsConfirm)


def test_names_never_reach_a_model(on):
    case, _, _ = walk("MSME Loan", {"cgtmse_existing": "Yes", "cgtmse_detail": "Test Bank TL", "cgtmse_amount": "20 lakh"})
    safe = qn.llm_safe_case(case)
    assert not {"promoters", "existing_lenders", "cgtmse_detail", "name", "mobile"} & safe.keys()
    assert safe["udyam_class"] == "Small" and safe["turnover_2y"]


def test_a_machinery_case_begun_on_the_old_questions_keeps_its_answers(on):
    old = {"loan_type": "Machinery Loan", "profile": "Self-Employed Business", "machine_cond": "Used",
           "brand": "Haas", "cmr": "Do Not Know", "invoice_amt": "60 lakh"}
    new, err = qn.apply_answer(old, "name", "Shree Test Industries")
    assert err is None and new["mach_request"] == "Used machine" and new["brand"] == "Haas" and new["cmr"]
    assert new["profile"] == "Self-Employed Business"


def test_with_the_checklist_on_the_intake_keeps_its_own_order(on, monkeypatch):
    monkeypatch.setattr(get_settings(), "loan_checklist", "on")
    _, asked, _ = walk("MSME Loan")
    assert asked[:2] == ["loan_type", "name"] and "facility" not in asked and "ownership_proof" not in asked
    assert cf.sync({"loan_type": "MSME Loan", "overdue_6m": "2", "bounces_6m": "No"})["bounces_6m"] == "No"


def test_case_sheet_labels(on):
    case, _, _ = walk("Project Finance")
    labels = {s["key"]: s["label"] for s in qn.answered_summary(case)}
    assert labels["cost_heads"].startswith("Cost: land") and labels["cfads"] == "Cash for repayment (yearly)"
