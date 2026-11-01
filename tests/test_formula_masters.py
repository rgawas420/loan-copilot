"""The 9paisa formula masters (2026-11-01) in the formula library: the workbooks' own QA sheets and default calculators
recomputed through the registry, the decisions taken on 2026-11-01, and the edge cases where a workbook was wrong
(FORMULA_MASTERS_AUDIT.md). Expected figures were worked out independently of the code (plain arithmetic)."""
import pytest

from app.rag import calc_masters as m
from app.rag import doc_calc, formulas

L, CR = 1e5, 1e7


def run(fid, **values):
    return formulas.get(fid).compute(values)


def val(fid, **values):
    return run(fid, **values).value


def cap(fid, **values):
    v = val(fid, **values)
    assert v is not None, f"{fid} not computed"
    return v


def indicative(**caps):
    return run("loan.indicative", caps=caps)


# ------------------------------------------------------------------ registry
def test_the_masters_are_in_the_library_without_clashing_ids():
    ids = list(formulas.FORMULAS)
    assert len(ids) == len(set(ids)) >= 140
    for fid in ("loan.available_emi", "loan.max_by_dscr", "loan.lrd", "business.drawing_power", "education.max_loan",
                "loan.indicative", "ratio.iscr", "construction.funding_need"):
        assert formulas.get(fid) is not None


def test_nothing_from_the_masters_is_verified_and_lender_numbers_are_configurable():
    approvals = {}
    for fid in ("loan.available_emi", "loan.ltv_cap", "loan.max_by_dscr", "business.drawing_power", "loan.lrd"):
        assert formulas.status(formulas.get(fid), approvals) == formulas.CONFIGURABLE
    assert formulas.status(formulas.get("loan.emi_factor"), approvals) == formulas.PENDING


# ------------------------------------------------------------------ PL master: QA Golden Tests and Scenario Library
@pytest.mark.parametrize("income,emi,foir,roi,months,assertion,expected", [
    (100000, 20000, 0.6, 12, 60, "capacity", 40000),      # standard
    (100000, 0, 0.5, 12, 60, "capacity", 50000),          # no obligations
    (30000, 25000, 0.5, 12, 36, "capacity", 0),           # negative headroom
    (50000, 0, 0.5, 0, 12, "principal", 300000),          # zero rate
    (50000, 50000, 0.8, 12, 60, "capacity", 0),           # 100 percent obligation
])
def test_pl_qa_golden_tests(income, emi, foir, roi, months, assertion, expected):
    room = val("loan.available_emi", monthly_income=income, foir=foir, existing_emi=emi)
    got = room if assertion == "capacity" else val("loan.principal_from_emi", emi=room, roi=roi, years=months / 12)
    assert got == pytest.approx(expected, abs=0.5)


def test_pl_qa_zero_income_is_unavailable_not_zero():
    r = run("loan.available_emi", monthly_income=0, foir=0.5, existing_emi=0)
    assert r.value is None and r.status == "Unverified"     # the QA sheet expects 0; a 0 would read as an answer


@pytest.mark.parametrize("income,emi,card,bt,foir,roi,months,expected", [
    (100000, 0, 0, 0, .6, 12, 60, 2697302.30), (100000, 20000, 0, 0, .6, 12, 60, 1798201.54),
    (100000, 40000, 0, 0, .6, 12, 60, 899100.77), (100000, 20000, 100000, 0, .6, 12, 60, 1573426.34),
    (100000, 30000, 0, 15000, .6, 12, 60, 2022976.73), (50000, 10000, 0, 0, .4, 14, 36, 292589.04),
    (150000, 35000, 0, 0, .8, 11, 72, 4465674.44), (80000, 10000, 0, 0, .55, 13, 24, 715159.79),
    (80000, 10000, 0, 0, .55, 13, 84, 1868957.15), (50000, 0, 0, 0, .5, 0, 12, 300000.00),
    (30000, 5000, 0, 0, .5, 16, 36, 284438.11), (200000, 60000, 0, 0, .7, 10.5, 60, 3721986.17),
])
def test_pl_scenario_library(income, emi, card, bt, foir, roi, months, expected):
    obl = val("loan.counted_obligations", existing_emi=emi, card_outstanding=card, card_factor=0.05, bt_emi_removed=bt)
    room = val("loan.available_emi", monthly_income=income, foir=foir, existing_emi=obl)
    assert val("loan.principal_from_emi", emi=room, roi=roi, years=months / 12) == pytest.approx(expected, abs=1)


def test_card_outstanding_needs_the_lenders_card_factor():
    r = run("loan.counted_obligations", existing_emi=20000, card_outstanding=100000)
    assert r.value is None and "card_factor" in r.warnings[0]


# ------------------------------------------------------------------ CV master: QA Test Cases
def test_cv_qa_test_cases():
    assert val("loan.emi", principal=120000, roi=0, years=1) == pytest.approx(10000, abs=0.01)
    assert val("loan.emi", principal=120000, roi=12, years=1) == pytest.approx(10661.854641, abs=0.01)
    assert val("loan.ltv_cap", value=1000000, ltv=0.8) == pytest.approx(800000)
    assert val("loan.available_emi", monthly_income=100000, foir=0.6, existing_emi=20000) == pytest.approx(40000)
    assert val("loan.available_emi", monthly_income=100000, foir=0.4, existing_emi=45000) == 0
    room = val("loan.dscr_headroom", min_dscr=1.5, cfads=1200000, existing_debt_service=240000)
    assert room / 12 == pytest.approx(46666.6666667, abs=0.5)
    assert val("loan.balloon_emi", principal=1000000, balloon=200000, roi=0, years=40 / 12) == pytest.approx(20000)


# ------------------------------------------------------------------ each master's default calculator
def test_machinery_default_ltv_binds():
    cost = cap("asset.eligible_value", invoice_ex_gst=50 * L, other_costs=2 * L)
    r = indicative(
        LTV=cap("loan.ltv_cap", value=cost, ltv=0.8),
        FOIR=cap("loan.max_by_foir", monthly_income=3.5 * L, foir=0.65, existing_emi=85000, roi=12, years=5),
        DSCR=cap("loan.max_by_dscr", min_dscr=1.25, roi=12, years=5, cfads=28 * L, existing_debt_service=10.2 * L),
        **{"lender cap": 1 * CR, "requested": 45 * L})
    assert r.value == pytest.approx(41.6 * L, abs=1)       # Machinery Eligibility Engine B10, LTV binding (B24)
    assert dict(r.rows)["Binding"] == "LTV"


def test_rechecked_default_ltv_binds():
    r = indicative(
        income=cap("loan.max_by_foir", monthly_income=1 * L, foir=0.65, existing_emi=20000, roi=10.5, years=15),
        LTV=cap("loan.ltv_cap", value=50 * L, ltv=0.75), requested=50 * L, product=1 * CR)
    assert r.value == pytest.approx(37.5 * L, abs=1)


def test_home_loan_default():
    income = cap("income.joint", incomes={"Applicant": 1 * L, "Co-applicant": 0})
    r = indicative(FOIR=cap("loan.max_by_foir", monthly_income=income, foir=0.6, existing_emi=20000, roi=8.5, years=20),
                   LTV=cap("loan.ltv_cap", value=48 * L, ltv=0.8), **{"lender cap": 1 * CR})
    assert r.value == pytest.approx(38.4 * L, abs=1)       # HL Live Calculator B9
    own = run("loan.own_contribution", cost=50 * L, loan=r.value, upfront_costs=4 * L)
    assert own.value == pytest.approx(15.6 * L, abs=1)     # HL B14: 11.6 lakh + stamp duty and costs 4 lakh


def test_lap_default_income_binds_with_other_obligations():
    r = indicative(FOIR=cap("loan.max_by_foir", monthly_income=2 * L, foir=0.6, existing_emi=35000 + 5000, roi=11.5,
                            years=15),
                   LTV=cap("loan.ltv_cap", value=1 * CR, ltv=0.7), product=10 * CR)
    assert r.value == pytest.approx(6848202.18, abs=1)
    assert dict(r.rows)["Binding"] == "FOIR"


def test_medical_equipment_default():
    value = cap("asset.eligible_value", invoice_ex_gst=50 * L, gst_rate=0.18, gst_financed=0, other_costs=2 * L)
    r = indicative(LTV=cap("loan.ltv_cap", value=value, ltv=0.75),
                   FOIR=cap("loan.max_by_foir", monthly_income=3.5 * L, foir=0.65, existing_emi=70000, roi=12, years=5),
                   DSCR=cap("loan.max_by_dscr", min_dscr=1.25, roi=12, years=5, cfads=42 * L,
                            existing_debt_service=8.4 * L), ticket=1 * CR)
    assert r.value == pytest.approx(39 * L, abs=1)


def test_construction_equipment_default():
    r = indicative(LTV=cap("loan.ltv_cap", value=50 * L, ltv=0.8),
                   FOIR=cap("loan.max_by_foir", monthly_income=3 * L, foir=0.65, existing_emi=65000, roi=13, years=5),
                   ticket=1 * CR)
    assert r.value == pytest.approx(40 * L, abs=1)


def test_car_default():
    r = indicative(LTV=cap("loan.ltv_cap", value=12 * L, ltv=0.85),
                   FOIR=cap("loan.max_by_foir", monthly_income=80000, foir=0.5, existing_emi=15000, roi=10, years=5),
                   **{"lender cap": 50 * L})
    assert r.value == pytest.approx(10.2 * L, abs=1)


def test_cv_default_requested_binds():
    r = indicative(LTV=cap("loan.ltv_cap", value=20 * L, ltv=0.8),
                   FOIR=cap("loan.max_by_foir", monthly_income=1.2 * L, foir=0.6, existing_emi=25000, roi=12, years=5),
                   DSCR=cap("loan.max_by_dscr", min_dscr=1.25, roi=12, years=5, cfads=14.4 * L, existing_debt_service=3 * L),
                   requested=15 * L, **{"lender cap": 50 * L})
    assert r.value == pytest.approx(15 * L, abs=1)
    # the workbook's LTV x FOIR matrix capped every cell at the monthly receipts (2.5 lakh, audit §4.1); not here
    assert r.value > 2.5 * L


def test_industrial_machinery_default_with_cfads_from_ebitda_less_tax():
    value = cap("asset.eligible_value", invoice_ex_gst=100 * L, gst_rate=0.18, gst_financed=0, other_costs=3 * L,
                valuation=95 * L, valuation_haircut=0.1)
    r = indicative(LTV=cap("loan.ltv_cap", value=value, ltv=0.75),
                   FOIR=cap("loan.max_by_foir", monthly_income=8 * L, foir=0.65, existing_emi=1.5 * L + 25000, roi=12, years=5),
                   DSCR=cap("loan.max_by_dscr", min_dscr=1.25, roi=12, years=5, cfads=60 * L - 6.5 * L,
                            existing_debt_service=9 * L + 16 * L), ticket=2 * CR)
    assert r.value == pytest.approx(64.125 * L, abs=1)


def test_msme_default_and_working_capital():
    r = indicative(FOIR=cap("loan.max_by_foir", monthly_income=2 * L, foir=0.65, existing_emi=35000, roi=12, years=5),
                   LTV=cap("loan.ltv_cap", value=50 * L, ltv=0.7), product=50 * L, requested=40 * L)
    assert r.value == pytest.approx(35 * L, abs=1)         # MSME Loan Calculator B14
    assert val("business.mpbf.gap_less_margin", current_assets=80 * L, other_current_liabilities=22 * L,
               borrower_margin=15 * L) == pytest.approx(43 * L)
    assert val("business.cgtmse", facility=40 * L, coverage=0.75, already_covered=10 * L, scheme_ceiling=5 * CR) == \
        pytest.approx(30 * L)


def test_self_construction_default_ltv_binds_and_cost_share_counts():
    r = indicative(FOIR=cap("loan.max_by_foir", monthly_income=1 * L, foir=0.6, existing_emi=20000, roi=9, years=20),
                   LTV=cap("loan.ltv_cap", value=50 * L, ltv=0.8),
                   cost=cap("loan.ltc_cap", cost=47 * L, ltc_limit=0.9), **{"lender cap": 1 * CR})
    assert r.value == pytest.approx(40 * L, abs=1)         # Construction Finance Retail B11


def test_builder_default_foir_binds_and_funding_need_caps():
    need = cap("construction.funding_need", cost=7 * CR, equity=1.8 * CR, collections=0.8 * CR)
    k = m.factor(12, 5)                                     # unrounded (the library shows it to 8 places)
    r = indicative(**{"funding need": need, "FOIR": (1.8 * CR * 0.65 - 35 * L) / 12 / k,
                      "DSCR": cap("loan.max_by_dscr", min_dscr=1.25, roi=12, years=5, cfads=1.8 * CR,
                                  existing_debt_service=35 * L),
                      "LTV": cap("loan.ltv_cap", value=6 * CR, ltv=0.65, prior_lien=50 * L),
                      "LTC": cap("loan.ltc_cap", cost=7 * CR, ltc_limit=0.7, existing_debt=50 * L), "lender cap": 10 * CR})
    assert need == pytest.approx(4.4 * CR)
    assert r.value == pytest.approx(30719276.24, abs=1)    # Builder Eligibility B12, FOIR binding


def test_lrd_default():
    assert val("loan.lrd", monthly_rent=5 * L, roi=10, years=10, rent_haircut=0, property_value=1 * CR, ltv=0.65,
               lender_cap=10 * CR, mortgage_acceptable=True) == pytest.approx(65 * L)


# ------------------------------------------------------------------ decisions of 2026-11-01
def test_dscr_uses_cfads_when_given_else_pat_depreciation_interest():
    with_cfads = run("loan.dscr_headroom", min_dscr=1.25, cfads=20 * L, pat=1 * L, depreciation=1 * L, interest=1 * L)
    assert with_cfads.value == pytest.approx(16 * L) and "CFADS as given" in dict(with_cfads.rows)["Cash for debt service"]
    without = run("loan.dscr_headroom", min_dscr=1.25, pat=12 * L, depreciation=3 * L, interest=5 * L)
    assert without.value == pytest.approx(16 * L) and "PAT + depreciation + interest" in dict(without.rows)["Cash for debt service"]
    neither = run("loan.dscr_headroom", min_dscr=1.25, pat=12 * L)
    assert neither.value is None


def test_drawing_power_shows_both_creditor_methods_after_margin_first():
    r = run("business.drawing_power", stock=170 * L, debtors=120 * L, creditors=40 * L, sanctioned_limit=200 * L)
    rows = dict(r.rows)
    assert r.value == pytest.approx(177.5 * L)                                   # after margins (WC040)
    assert rows["DP (creditors deducted from stock before margin)"] == "₹1,87,50,000"   # (170 − 40) × 0.75 + 90
    assert rows["Usable CC (lower of limit and DP)"] == "₹1,77,50,000"
    assert any("25%" in a for a in r.assumptions)


def test_funding_need_caps_the_builder_loan_but_a_promoter_shortfall_never_raises_it():
    r = indicative(**{"funding need": 4.4 * CR, "LTV": 5 * CR})
    assert r.value == pytest.approx(4.4 * CR) and dict(r.rows)["Binding"] == "funding need"
    own = run("loan.own_contribution", cost=52 * L, loan=41.6 * L, funds_available=5 * L)
    assert own.value == pytest.approx(10.4 * L) and "does not rise" in own.warnings[0]


def test_lrd_takes_90_percent_of_rent_alone():
    r = run("loan.lrd", monthly_rent=1 * L, roi=0, years=10)
    assert r.value == pytest.approx(90000 * 120) and any("90%" in a for a in r.assumptions)
    assert run("loan.lrd", monthly_rent=1 * L, roi=10, years=10, mortgage_acceptable=False).value is None


# ------------------------------------------------------------------ the workbooks' mistakes are not copied
def test_zero_rate_works_where_the_bl_and_lap_calculators_break():
    assert val("loan.max_by_foir", monthly_income=1.5 * L, foir=0.65, existing_emi=35000, roi=0, years=4) == \
        pytest.approx((1.5 * L * 0.65 - 35000) * 48)


def test_ties_name_every_binding_cap_and_min_ticket_is_a_gate():
    r = indicative(LTV=40 * L, FOIR=40 * L, product=1 * CR)
    assert dict(r.rows)["Binding"] == "LTV, FOIR"
    below = run("loan.indicative", caps={"FOIR": 40000}, min_ticket=50000)
    assert below.value is None and "minimum ticket" in below.warnings[0]


def test_education_solver_fits_foir_after_capitalised_interest():
    r = run("education.max_loan", monthly_income=120000, foir=0.6, roi=11, years=10, moratorium_months=36, existing_emi=25000)
    assert r.value == pytest.approx(2456642, abs=2)
    after = val("education.repayment", principal=r.value, roi=11, years=10, moratorium_months=36)
    assert after == pytest.approx(47000, abs=1)            # the post-moratorium EMI uses exactly the FOIR room
    assert r.value < 3411978                               # the workbook's base (C11) ignored the capitalisation


def test_refinance_counts_the_closed_loan_once():
    r = run("loan.refinance", eligible_loan=60 * L, outstanding=42 * L, foreclosure_rate=0.02, cash_out=10 * L)
    assert r.value == pytest.approx(7.16 * L) and "excludes the EMI" in r.assumptions[0]


def test_tenure_from_an_emi_that_never_repays():
    r = run("loan.tenure_from_emi", principal=10 * L, roi=12, emi=10000)
    assert r.value is None and "never repays" in r.warnings[0]


def test_ratios_never_return_zero_for_an_impossible_denominator():
    assert val("ratio.tol_tnw", tol=700 * L, tnw=0) is None
    assert val("ratio.dscr_series", cfads_by_year={"Y1": 10}, debt_service_by_year={"Y1": 0}) is None
    assert val("business.break_even_units", fixed_costs=1000, price_per_unit=50, variable_cost_per_unit=60) is None


# ------------------------------------------------------------------ new input units
@pytest.mark.parametrize("raw,unit,expected", [
    ("36 months", "months", 36), ("3 years", "months", 36), ("not acceptable", "yes/no", False),
    ("yes, legal clear", "yes/no", True), ("Compound", "text", "compound"), ("1.25x", "times", 1.25),
])
def test_new_input_units_parse(raw, unit, expected):
    assert doc_calc._parse(raw, unit) == expected


def test_by_period_inputs_take_figures_by_period():
    f = formulas.get("business.npv")
    units = {i.name: i.unit for i in f.inputs}
    fact = doc_calc.Fact("F1", "fin.cash_flows", "cash flows", {"0": -100, "1": 60, "2": 60}, "₹", "FY", "file", "read")
    picks = [doc_calc.Pick(input="cash_flows", source="fact", fact="F1")]
    inputs, rejected, _ = doc_calc.resolve(picks, units, {"F1": fact}, [], "", {}, False, [], f.id)
    assert not rejected and inputs["cash_flows"].value == {"0": -100, "1": 60, "2": 60}


def test_helpers_match_the_annuity_tables():
    assert m.factor(12, 5) == pytest.approx(0.0222444477)
    assert m.pv(22244.4477, 12, 5) == pytest.approx(10 * L, abs=1)
