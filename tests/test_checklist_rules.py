"""Stage 2 of the 21-point loan checklist: the lender rules for the new checkpoints (app/rag/policies.py Program
fields), their checks (app/rag/rules.py checkpoint_checks), the formula changes (age at maturity, FOIR income basis
and card dues, LTV valuation basis), the new policy-fact kinds and how approved facts become rules. With
LOAN_CHECKLIST off nothing changes. Fictitious sample lenders only."""
import logging

import pytest

import app.rag.workflow as wf
from app.core.config import get_settings
from app.rag import checklist as cl
from app.rag import rules
from app.rag.policies import Program, programs_for
from app.rag.rules import DEV, FAIL, PASS, UNKNOWN
from app.services import fact_programs as fp
from app.services import policy_facts as pf
from tests.test_checklist import CASES
from tests.test_workflow_routing import HL

NEW_FIELDS = [f for f in Program.model_fields if Program.model_fields[f].description is None and f in {
    "age_max_at_maturity", "pins_allowed", "pins_excluded", "location_applies_to", "ownership_proof_required",
    "ownership_docs_accepted", "ownership_proof_waivable", "overdue_6m_max_count", "overdue_max_dpd",
    "enquiries_6m_max", "foir_income_basis", "foir_obligations_counted", "assessment_methods", "facility_types",
    "roi_min", "roi_max", "tenure_min_months", "tenure_max_months", "renewal_months", "insurance",
    "insurance_premium", "insurance_collection", "min_salary_credits", "salary_mode_proof", "constitutions_allowed",
    "qualifications_accepted", "registration_required", "min_gross_receipts", "occupancy_allowed", "valuation_basis",
    "employer_categories", "approved_companies", "min_salary_by_category", "bt_app_loans", "bt_credit_card",
    "bt_conditions"}]


def _prog(**kw) -> Program:
    return Program(**{"id": "T-1", "lender": "Test Lender", "name": "Test program", "loan_type": "Home Loan", **kw})


def _checks(p, case, name):
    return [(c["result"], c["detail"]) for c in rules.evaluate(p, case, checkpoint_rules=True)["checks"]
            if c["criterion"] == name]


def _one(p, case, name):
    got = _checks(p, case, name)
    assert len(got) == 1, (name, got)
    return got[0]


# ------------------------------------------------------------------ off means unchanged
def test_all_36_new_lender_fields_exist():
    assert len(NEW_FIELDS) == 36


@pytest.mark.parametrize("case", CASES, ids=lambda c: f"{c['loan_type']}-{c.get('cibil')}-{c.get('loan_amount')}")
def test_with_the_switch_off_the_new_rules_change_nothing(case):
    """Every sample program, with and without its new fields: the same checks, details and status."""
    for p in programs_for(case["loan_type"]):
        bare = Program(**{k: v for k, v in p.model_dump().items() if k not in NEW_FIELDS})
        assert rules.evaluate(p, case) == rules.evaluate(bare, case)
        assert rules.evaluate(p, case, checkpoint_rules=False) == rules.evaluate(p, case)


def test_the_switch_on_turns_them_on(monkeypatch):
    p = _prog(enquiries_6m_max=4)
    assert not any(c["criterion"] == "Enquiries in 6 months" for c in rules.evaluate(p, HL)["checks"])
    monkeypatch.setattr(get_settings(), "loan_checklist", "on")
    assert any(c["criterion"] == "Enquiries in 6 months" for c in rules.evaluate(p, HL)["checks"])


# ------------------------------------------------------------------ each new check
def test_age_at_maturity():
    p = _prog(age_max_at_maturity=65)
    assert _one(p, {**HL, "age": "34", "tenure_months": "300"}, "Age at maturity")[0] == PASS     # 59
    r, d = _one(p, {**HL, "age": "50", "tenure_months": "240"}, "Age at maturity")
    assert r == FAIL and "70 at the end of the loan" in d
    assert _one(p, HL, "Age at maturity")[0] == UNKNOWN                                          # no tenure given


def test_pin_codes_per_address():
    p = _prog(pins_allowed=["411", "400"], location_applies_to=["business"])
    assert _one(p, {**HL, "biz_pin": "411045"}, "PIN code")[0] == PASS
    assert _one(p, {**HL, "biz_pin": "560001"}, "PIN code")[0] == FAIL
    assert _one(p, HL, "PIN code")[0] == UNKNOWN                                                  # residence PIN only
    excl = _prog(pins_excluded=["4110"])
    assert _one(excl, {**HL, "pin": "411001", "prop_pin": None}, "PIN code")[0] == FAIL


@pytest.mark.parametrize("answer,waivable,expected", [
    ("Residence, Business premises", False, PASS), ("None", False, FAIL), ("None", True, DEV),
    ("Do Not Know", False, UNKNOWN), (None, False, UNKNOWN)])
def test_ownership_proof(answer, waivable, expected):
    p = _prog(ownership_proof_required=True, ownership_proof_waivable=waivable)
    assert _one(p, {**HL, "ownership_proof": answer}, "Ownership proof")[0] == expected
    assert _checks(_prog(ownership_proof_required=False), {**HL, "ownership_proof": "None"}, "Ownership proof") == []


def test_six_month_bureau_counts():
    p = _prog(overdue_6m_max_count=1, overdue_max_dpd=30, enquiries_6m_max=4)
    clean = {**HL, "overdue_6m": "0", "enquiries_6m": "2"}
    assert _one(p, clean, "Overdues in 6 months")[0] == PASS
    assert _one(p, clean, "Highest DPD in 6 months") == (PASS, "No overdue in the last 6 months")  # DPD not needed
    assert _one(p, clean, "Enquiries in 6 months")[0] == PASS
    late = {**HL, "overdue_6m": "1", "max_dpd_6m": "45", "enquiries_6m": "7"}
    assert [_one(p, late, n)[0] for n in ("Overdues in 6 months", "Highest DPD in 6 months", "Enquiries in 6 months")] \
        == [PASS, FAIL, FAIL]
    dnk = {**HL, "overdue_6m": "Do Not Know", "enquiries_6m": "pata nahi"}
    assert [_one(p, dnk, n)[0] for n in ("Overdues in 6 months", "Highest DPD in 6 months", "Enquiries in 6 months")] \
        == [UNKNOWN, UNKNOWN, UNKNOWN]                                    # "Do Not Know" is never a pass


def test_self_employed_and_professional_rules_apply_to_their_profiles_only():
    p = _prog(assessment_methods=["ITR", "Banking surrogate"], constitutions_allowed=["Proprietorship"],
              qualifications_accepted=["MBBS", "CA"], registration_required=True, min_gross_receipts=1200000)
    assert _checks(p, HL, "Assessment method") == [] and _checks(p, HL, "Constitution") == []    # salaried
    biz = {**HL, "profile": "Self-Employed Business", "income_method": "GST surrogate", "constitution": "LLP"}
    assert _one(p, biz, "Assessment method")[0] == FAIL and _one(p, biz, "Constitution")[0] == FAIL
    assert _checks(p, biz, "Qualification") == []                                                  # not a professional
    doc = {**HL, "profile": "Self-Employed Professional", "income_method": "ITR", "constitution": "Proprietorship",
           "qualification": "MBBS", "registration": "Yes", "gross_receipts": "18 lakh"}
    assert [_one(p, doc, n)[0] for n in ("Assessment method", "Constitution", "Qualification",
                                         "Professional registration", "Gross receipts")] == [PASS] * 5
    pvt = _prog(constitutions_allowed=["Private Limited"])                                         # an old "Pvt Ltd" answer
    assert _one(pvt, {**biz, "constitution": "Pvt Ltd"}, "Constitution")[0] == PASS
    assert _one(_prog(constitutions_allowed=["Private Limited"]), {**biz, "constitution": "Ltd"}, "Constitution")[0] == FAIL
    weak = {**doc, "qualification": "BAMS", "registration": "No", "gross_receipts": "6 lakh"}
    assert [_one(p, weak, n)[0] for n in ("Qualification", "Professional registration", "Gross receipts")] == [FAIL] * 3


def test_facility_tenure_salary_credits_and_occupancy():
    p = _prog(facility_types=["TL", "OD"], tenure_min_months=12, tenure_max_months=300, min_salary_credits=3,
              occupancy_allowed=["Self-occupied", "Vacant"])
    ok = {**HL, "facility": "OD", "tenure_months": "240", "salary_credits": "6", "occupancy": "Self-occupied"}
    assert [_one(p, ok, n)[0] for n in ("Facility type", "Tenure", "Salary credits", "Occupancy")] == [PASS] * 4
    bad = {**HL, "facility": "CC", "tenure_months": "360", "salary_credits": "2", "occupancy": "Rented"}
    assert [_one(p, bad, n)[0] for n in ("Facility type", "Tenure", "Salary credits", "Occupancy")] == [FAIL] * 4
    dnk = {**HL, "salary_credits": "Do Not Know"}
    assert _one(p, dnk, "Salary credits")[0] == UNKNOWN


def test_personal_loan_employer_and_balance_transfer():
    p = _prog(loan_type="Personal Loan", employer_categories=["Listed", "MNC"], approved_companies=["Infosys", "TCS"],
              min_salary_by_category={"Listed": 30000, "MNC": 40000}, bt_app_loans=False, bt_credit_card=True)
    base = {"loan_type": "Personal Loan", "profile": "Salaried", "age": "30", "net_salary": "35000"}
    ok = {**base, "employer_category": "Listed", "employer": "infosys", "bt_app_loan": "No", "bt_credit_card": "Yes"}
    assert [_one(p, ok, n)[0] for n in ("Employer category", "Approved company", "Salary for employer category",
                                        "Lending-app loan transfer", "Credit card transfer")] == [PASS] * 5
    no = {**base, "employer_category": "MNC", "employer": "Acme Ltd", "bt_app_loan": "Yes"}
    assert _one(p, no, "Approved company")[0] == FAIL
    assert _one(p, no, "Salary for employer category")[0] == FAIL                                   # 35k < 40k for MNC
    assert _one(p, no, "Lending-app loan transfer") == (FAIL, "The lender does not take over a lending-app loan")
    assert _one(p, {**base, "employer_category": "Do Not Know"}, "Employer category")[0] == UNKNOWN


# ------------------------------------------------------------------ formulas
def test_ltv_on_the_lenders_valuation_basis():
    case = {**HL, "loan_amount": "45 lakh", "agreement_value": "70 lakh", "market_value": "55 lakh"}
    lower = _one(_prog(max_ltv=0.8, valuation_basis="lower_of"), case, "LTV")
    assert lower[0] == FAIL and "₹55,00,000 (lower of purchase price and valuation (market_value))" in lower[1]
    purchase = _one(_prog(max_ltv=0.8, valuation_basis="purchase"), case, "LTV")
    assert purchase[0] == PASS and "purchase price (agreement_value)" in purchase[1]
    only_purchase = {**HL, "loan_amount": "45 lakh", "agreement_value": "70 lakh"}
    r, d = _one(_prog(max_ltv=0.8, valuation_basis="lower_of"), only_purchase, "LTV")
    assert r == UNKNOWN and "valuation not captured" in d                  # either could be the lower one
    assert _one(_prog(max_ltv=0.8), case, "LTV")[0] == PASS                # no basis: as today (agreement value)


def test_foir_on_gross_income_and_with_card_dues():
    # 50% of 85,000 net supports about 47 lakh at 9% for 20 years; 50% of 1,10,000 gross about 61 lakh
    case = {**HL, "loan_amount": "60 lakh", "net_salary": "85000", "gross_salary": "110000", "existing_emi": "0"}
    net = _one(_prog(foir=0.5, roi=9.0, tenure_years=20), case, "Repayment capacity (FOIR)")
    gross = _one(_prog(foir=0.5, roi=9.0, tenure_years=20, foir_income_basis="gross"), case, "Repayment capacity (FOIR)")
    assert net[0] in (DEV, FAIL) and gross[0] == PASS and "on gross salary" in gross[1]
    cards = _prog(foir=0.5, roi=9.0, tenure_years=20, foir_obligations_counted=["emi", "card_dues"])
    with_cards = _one(cards, {**case, "loan_amount": "30 lakh", "card_dues": "20000"}, "Repayment capacity (FOIR)")
    assert "including credit card payments of ₹20,000" in with_cards[1]
    assert _one(cards, {**case, "card_dues": "Do Not Know"}, "Credit card payments")[0] == UNKNOWN


def test_age_at_maturity_helper():
    from app.rag.eligibility import age_at_maturity, unknown_answer
    assert age_at_maturity({"age": "40", "tenure_months": "180"}) == 55
    assert age_at_maturity({"age": "40"}) is None
    assert all(unknown_answer(v) for v in (None, "", "Do Not Know", "don't know", "Pata nahi", "NOT CHECKED"))
    assert not any(unknown_answer(v) for v in ("0", "No", "None"))


# ------------------------------------------------------------------ the checklist with the new rules
def test_lender_terms_from_the_sample_lenders():
    a = next(p for p in programs_for("Home Loan") if p.id == "A-HL-SAL")
    res = {r.id: r for r in cl.evaluate_checklist(HL, a)}
    assert res[10].result == cl.INFO and res[10].reason.startswith("Rate of interest 8.5% to 9.5% a year")
    assert res[11].result == cl.INFO and "0-300 months" in res[11].reason
    assert res[12].result == cl.INFO and res[12].reason.startswith("Insurance is optional (premium about 0.5%")
    bl = next(p for p in programs_for("Business Loan") if p.id == "A-BL-UNSEC")
    r11 = cl.evaluate_checklist({"loan_type": "Business Loan", "profile": "Self-Employed Business"}, bl)[10]
    assert "CC / OD renewal every 12 months" in r11.reason
    c = next(p for p in programs_for("Personal Loan"))
    lender = cl.evaluate_checklist({"loan_type": "Personal Loan", "profile": "Salaried"}, c)[20].lender
    assert lender["bt_app_loans"] is False and lender["bt_credit_card"] is True          # a set "No" is shown


ON_CASES = CASES + [
    {**HL, "tenure_months": "300", "ownership_proof": "Residence", "overdue_6m": "0", "enquiries_6m": "2",
     "card_dues": "0", "salary_credits": "6", "occupancy": "Self-occupied", "market_value": "60 lakh"},
    {**HL, "tenure_months": "360", "ownership_proof": "None", "overdue_6m": "3", "max_dpd_6m": "60"},
    {**HL, "ownership_proof": "Do Not Know", "salary_credits": "Do Not Know", "card_dues": "Do Not Know"},
    {"loan_type": "Business Loan", "profile": "Self-Employed Business", "age": "40", "cibil": "760", "overdue": "No",
     "settled": "No", "existing_emi": "0", "loan_amount": "15 lakh", "business_years": "4", "turnover": "1.5 cr",
     "income_method": "ITR", "facility": "OD", "constitution": "LLP", "biz_pin": "411045"},
    {"loan_type": "Personal Loan", "profile": "Salaried", "age": "30", "cibil": "770", "overdue": "No", "settled": "No",
     "existing_emi": "5000", "loan_amount": "5 lakh", "net_salary": "60000", "salary_mode": "Bank Transfer",
     "current_job_years": "2", "total_exp_years": "4", "employer_category": "Listed", "bt_app_loan": "Yes"},
]


@pytest.mark.parametrize("case", ON_CASES, ids=lambda c: f"{c['loan_type']}-{c.get('cibil')}-{c.get('ownership_proof')}")
def test_with_the_switch_on_the_checklist_still_agrees_with_the_status(case, monkeypatch):
    monkeypatch.setattr(get_settings(), "loan_checklist", "on")
    rows = cl.for_matches(case, rules.match(case), programs_for(case["loan_type"]))
    assert rows
    for row in rows:
        assert row["agrees"], (row["lender"], row["status"],
                               [(r.id, r.result, r.reason) for r in row["checkpoints"] if r.result != cl.NOT_APPLICABLE])


def test_shadow_mode_reports_what_would_change(monkeypatch, caplog):
    """A home-loan customer with no ownership proof: Sample Lender A requires it, so with the switch on it would
    be Not Suitable; in shadow mode the recommendation is unchanged and the log says one status would change."""
    wf.build_graph.cache_clear()
    monkeypatch.setattr(wf, "_llm", lambda kind="fast": None)
    monkeypatch.setattr(wf, "search", lambda *a, **k: [])
    case = {**HL, "ownership_proof": "None"}
    off = wf.run_recommendation(case)
    monkeypatch.setattr(get_settings(), "loan_checklist", "shadow")
    with caplog.at_level(logging.INFO, logger="app.rag.workflow"):
        shadow = wf.run_recommendation(case)
    assert shadow["status"] == off["status"] == "Strong Match"
    line = next(r.getMessage() for r in caplog.records if "Loan checklist (shadow)" in r.getMessage())
    assert "1 would change status" in line and "0 disagree" in line
    rows = cl.for_matches(case, rules.match(case), programs_for("Home Loan"), checkpoint_rules=True)
    a = next(r for r in rows if r["program_id"] == "A-HL-SAL")
    assert a["status"] == "Strong Match" and a["status_if_on"] == "Not Suitable"
    assert next(r for r in a["checkpoints"] if r.id == 5).result == cl.NOT_MET


# ------------------------------------------------------------------ lender facts
def test_every_new_fact_kind_has_a_label_an_operator_and_a_format():
    assert set(pf.FACT_FORMATS) <= set(pf.FACTS)
    assert set(pf.FACT_FORMATS) <= set(pf.OPERATOR)          # (property and location lists never had one)
    # every one is read into a lender rule, except the CGTMSE ceiling: a scheme figure (business_figures), never a rule
    assert set(pf.FACT_FORMATS) - {"cgtmse_ceiling"} == set(fp._CHECKLIST)


@pytest.mark.parametrize("fact,value,expected", [
    ("age_at_maturity", "65 years", {"age_max_at_maturity": 65}),
    ("pins", "411001, 411002, 4110", {"pins_allowed": ("4110", "411001", "411002")}),
    ("ownership_proof", "Yes", {"ownership_proof_required": True}),
    ("ownership_proof", "Case to case", {"ownership_proof_required": True, "ownership_proof_waivable": True}),
    ("overdue_6m", "0", {"overdue_6m_max_count": 0}),
    ("max_dpd", "30 days", {"overdue_max_dpd": 30}),
    ("enquiries_6m", "4", {"enquiries_6m_max": 4}),
    ("foir_income_basis", "Gross", {"foir_income_basis": "gross"}),
    ("foir_income_basis", "Net take-home", {"foir_income_basis": "net"}),
    ("foir_obligations", "EMIs, credit card dues", {"foir_obligations_counted": ("card_dues", "emi")}),
    ("assessment_methods", "ITR, Banking surrogate, GST", {"assessment_methods": ("Banking surrogate", "GST surrogate", "ITR")}),
    ("facility_types", "Term loan / OD", {"facility_types": ("OD", "TL")}),
    ("renewal", "12 months", {"renewal_months": 12}),
    ("insurance", "Compulsory, premium 0.5%", {"insurance": "compulsory"}),
    ("insurance", "Not required", {"insurance": "none"}),
    ("salary_credits", "3 months", {"min_salary_credits": 3}),
    ("constitutions", "Proprietorship, LLP, Pvt Ltd", {"constitutions_allowed": ("LLP", "Private Limited", "Proprietorship")}),
    ("gross_receipts", "12 lakh a year", {"min_gross_receipts": 1200000}),
    ("occupancy", "Self-occupied, rented", {"occupancy_allowed": ("Rented", "Self-occupied")}),
    ("valuation_basis", "Lower of agreement value and valuation", {"valuation_basis": "lower_of"}),
    ("employer_categories", "Listed, MNC, Govt", {"employer_categories": ("Government", "Listed", "MNC")}),
    ("bt_app_loans", "No", {"bt_app_loans": False}),
    ("bt_credit_card", "Yes, up to 2 lakh", {"bt_credit_card": True}),
    ("roi", "9.5% - 14%", {"roi": 14.0, "roi_min": 9.5, "roi_max": 14.0}),
])
def test_new_fact_values_are_read_into_rules(fact, value, expected):
    assert fp.parse(fact, value) == expected


@pytest.mark.parametrize("fact,value", [
    ("age_at_maturity", "65 or 70"), ("pins", "Pune and Mumbai"), ("ownership_proof", "depends"),
    ("max_dpd", "30 or 60 days"), ("assessment_methods", "ITR, liquid income program"), ("facility_types", "loan"),
    ("constitutions", "Proprietorship, trust"), ("occupancy", "partly rented"), ("gross_receipts", "1 lakh a month"),
    ("valuation_basis", "as per policy"), ("bt_app_loans", "case by case"), ("foir_income_basis", "depends"),
])
def test_unreadable_fact_values_never_become_rules(fact, value):
    assert fp.parse(fact, value) == {}


def test_approved_checklist_facts_become_program_fields():
    def f(fact, value):
        return {"lender": "Fact Lender", "product": "Business Loan", "fact": fact, "value": value,
                "customer_category": "", "source_type": "", "amount_min": None, "amount_max": None,
                "effective_from": "2026-10-01"}
    facts = [f("min_cibil", "720"), f("foir", "60%"), f("max_amount", "75 lakh"), f("facility_types", "TL, OD"),
             f("constitutions", "Proprietorship, Partnership"), f("enquiries_6m", "4"), f("max_dpd", "30 or 60")]
    programs, report = fp.build(facts, set())
    assert len(programs) == 1
    p = Program(**programs[0])
    assert p.facility_types == ["OD", "TL"] and p.constitutions_allowed == ["Partnership", "Proprietorship"]
    assert p.enquiries_6m_max == 4 and isinstance(programs[0]["enquiries_6m_max"], int)
    assert p.overdue_max_dpd is None and any("could not read max_dpd" in line for line in report)
