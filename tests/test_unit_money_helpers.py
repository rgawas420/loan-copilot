"""Unit tests for the money helpers every eligibility path uses (app/rag/eligibility.py, rupees in app/rag/rules.py):
amount parsing in Indian formats, monthly income, EMI and its inverse, and the one FOIR calculation. Each expected
figure is worked out by hand or from a standard EMI table."""
import pytest

from app.rag import eligibility as el
from app.rag.rules import rupees

L, CR = 1e5, 1e7


# ---- num: amounts as partners type them ----

@pytest.mark.parametrize("text,value", [
    ("₹ 12,50,000", 12.5 * L), ("Rs.5,000", 5000), ("rs 10L", 10 * L), ("INR 2 cr", 2 * CR),
    ("12.5 lakh", 12.5 * L), ("12.5 lakhs", 12.5 * L), ("3 lacs", 3 * L), ("3 lac", 3 * L), ("12.5L", 12.5 * L),
    ("1.2 cr", 1.2 * CR), ("1.5 Crore", 1.5 * CR), ("2 crores", 2 * CR),
    ("45k", 45000), ("45 K", 45000), ("12 LPA", 12 * L),
    ("1,00,000.50", 100000.5), ("85000", 85000), (85000, 85000), (0, 0), ("-5", -5),
    ("5 kg", 5), ("5 credit", 5),    # a word merely starting like a unit is not a unit
])
def test_num_reads_indian_amounts(text, value):
    assert el.num(text) == pytest.approx(value)


@pytest.mark.parametrize("text,value", [
    ("85 thousand", 85000), ("85 Thousand", 85000), ("2 thousands", 2000), ("salary 85 thousand per month", 85000),
    ("85 hazar", 85000), ("85 hazaar", 85000), ("85 hajar", 85000), ("85hazar", 85000),
    ("1.5 thousand", 1500),
])
def test_num_reads_thousand(text, value):
    """'thousand' / 'hazar' used to be ignored, so 'salary 85 thousand' became 85 rupees."""
    assert el.num(text) == pytest.approx(value)


@pytest.mark.parametrize("text,value", [
    ("5 lakh 50 thousand", 5.5 * L), ("1 cr 20 lakh", 1.2 * CR), ("1 crore and 20 lakh", 1.2 * CR),
    ("1 cr 20 lakh 50 thousand", 1.2 * CR + 50000), ("10 lakh 45k", 10.45 * L), ("2 lakh & 50 hazar", 2.5 * L),
    ("-5 lakh 50 thousand", -5.5 * L),
])
def test_num_adds_up_mixed_units(text, value):
    assert el.num(text) == pytest.approx(value)


@pytest.mark.parametrize("text,value", [
    ("12 lakh 5 years", 12 * L),          # a figure without a unit is not added
    ("45k 3 lakh", 45000),                # a larger unit after a smaller one is not added
    ("12 lakh 5 lakh", 12 * L),           # nor the same unit
    ("85000 50 thousand", 85000),         # no unit on the first figure: nothing is added
    ("12 LPA 5 lakh", 12 * L),
])
def test_num_does_not_add_unrelated_figures(text, value):
    assert el.num(text) == pytest.approx(value)


def test_num_list_keeps_separate_figures_separate():
    assert el.num_list("40L / 45L / 50L") == pytest.approx([40 * L, 45 * L, 50 * L])
    assert el.num_list("5 lakh 50 thousand / 6 lakh") == pytest.approx([5.5 * L, 6 * L])


@pytest.mark.parametrize("text", [None, "", "nothing", "NA", "₹", "lakh"])
def test_num_without_a_figure_gives_the_default(text):
    assert el.num(text) is None and el.num(text, 0) == 0


@pytest.mark.parametrize("text,values", [
    ("40L / 45L / 50L", [40 * L, 45 * L, 50 * L]), ("1,30,000", [130000]), ("10L; 12L | 15L", [10 * L, 12 * L, 15 * L]),
    ("1,30,000, 1,50,000", [130000, 150000]), (None, []), ("n/a", []),
])
def test_num_list(text, values):
    assert el.num_list(text) == pytest.approx(values)


# ---- monthly income ----

@pytest.mark.parametrize("text,period,monthly", [
    ("12 LPA", "monthly", 1 * L),               # LPA is yearly whatever the field's default
    ("6 lakh per annum", "monthly", 50000), ("6L p.a.", "monthly", 50000), ("600000 yearly", "monthly", 50000),
    ("600000", "annual", 50000), ("50000 per month", "annual", 50000), ("50000 pm", "annual", 50000),
    ("50000", "monthly", 50000), ("none", "monthly", None),
])
def test_to_monthly(text, period, monthly):
    got = el._to_monthly(text, period)
    assert got == (pytest.approx(monthly) if monthly is not None else None)


@pytest.mark.parametrize("case,monthly,field", [
    ({"loan_type": "Personal Loan", "net_salary": "85k"}, 85000, "net_salary"),
    ({"loan_type": "New Car", "income_amt": "", "net_salary": "60000"}, 60000, "net_salary"),   # blank skipped
    ({"loan_type": "Education Loan", "coapp_income": "9 lakh"}, 75000, "coapp_income"),         # yearly field
    ({"loan_type": "Working Capital", "profit_3y": "40L / 45L / 60L"}, 5 * L, "profit_3y"),     # latest year
    ({"loan_type": "Home Loan", "profile": "Salaried", "net_salary": "1.2 lakh"}, 1.2 * L, "net_salary"),
    ({"loan_type": "Home Loan", "profile": "Self-employed", "itr_income": "12 lakh"}, 1 * L, "itr_income"),
    ({"loan_type": "Home Loan", "profile": "Self-employed", "net_profit": "24L"}, 2 * L, "net_profit"),
    ({"loan_type": "Personal Loan"}, None, None),
    ({"loan_type": "Personal Loan", "net_salary": "not sure"}, None, None),
])
def test_monthly_income(case, monthly, field):
    m, f = el.monthly_income(case)
    assert f == field and (m == pytest.approx(monthly) if monthly is not None else m is None)


# ---- EMI and its inverse ----

@pytest.mark.parametrize("p,roi,years,expected", [
    (50 * L, 9, 20, 44986), (10 * L, 8.5, 20, 8678), (5 * L, 13, 5, 11377), (1 * L, 12, 1, 8885),
])
def test_emi_matches_the_standard_table(p, roi, years, expected):
    assert round(el.emi(p, roi, years)) == expected


def test_emi_at_zero_interest_is_a_straight_split():
    assert el.emi(1.2 * L, 0, 1) == pytest.approx(10000)
    assert el.emi_to_principal(10000, 0, 1) == pytest.approx(1.2 * L)


@pytest.mark.parametrize("p,roi,years", [(50 * L, 9, 20), (3 * L, 15.5, 3), (75 * L, 7.25, 30), (1 * L, 0.5, 2)])
def test_emi_to_principal_inverts_emi(p, roi, years):
    assert el.emi_to_principal(el.emi(p, roi, years), roi, years) == pytest.approx(p)


def test_emi_rounds_the_tenure_to_whole_months():
    assert el.emi(10 * L, 9, 2.5) == pytest.approx(el.emi(10 * L, 9, 30 / 12))
    assert el.emi(10 * L, 9, 1.04) == pytest.approx(el.emi(10 * L, 9, 1))        # 12.48 months -> 12


def test_more_rate_or_less_tenure_means_a_higher_emi():
    assert el.emi(10 * L, 10, 10) > el.emi(10 * L, 9, 10) > el.emi(10 * L, 9, 15)


# ---- the one FOIR calculation ----

def test_calculate_worked_example():
    r = el.calculate(income=1 * L, existing_emi=20000, requested=30 * L, foir=0.5, roi=9, years=20,
                     property_value=40 * L)
    assert r["emi_capacity"] == 30000 and r["existing_emi_known"]
    assert r["max_loan"] == round(el.emi_to_principal(30000, 9, 20)) and 33 * L < r["max_loan"] < 34 * L
    assert r["emi_requested"] == round(el.emi(30 * L, 9, 20)) and r["covers"] is True
    assert r["foir_needed"] == round((el.emi(30 * L, 9, 20) + 20000) / L, 4)
    assert r["ltv"] == 0.75 and r["warnings"] == []


def test_unknown_existing_emi_is_reported_not_assumed():
    r = el.calculate(1 * L, None, None, 0.5, 9, 20)
    assert r["existing_emi_known"] is False and r["existing_emi"] == 0 and r["emi_capacity"] == 50000
    assert "requested" not in r and "ltv" not in r


def test_existing_emis_above_the_foir_leave_no_capacity():
    r = el.calculate(1 * L, 70000, 10 * L, 0.5, 9, 20)
    assert r["emi_capacity"] == 0 and r["max_loan"] == 0 and r["covers"] is False


def test_capacity_exactly_used_up():
    r = el.calculate(1 * L, 50000, None, 0.5, 9, 20)
    assert r["emi_capacity"] == 0 and r["max_loan"] == 0


def test_zero_income_never_divides_by_zero():
    r = el.calculate(0, None, 5 * L, 0.5, 9, 5)
    assert r["foir_needed"] is None and r["covers"] is False


@pytest.mark.parametrize("income,warned", [(el.MAX_PLAUSIBLE_MONTHLY_INCOME, False),
                                           (el.MAX_PLAUSIBLE_MONTHLY_INCOME + 1, True)])
def test_implausible_income_warning_boundary(income, warned):
    w = el.calculate(income, 0, None, 0.5, 9, 20)["warnings"]
    assert bool(w) is warned and (not warned or "confirm it is monthly" in w[0])


@pytest.mark.parametrize("requested,warned", [(36 * L, False), (36.4 * L, True)])
def test_ltv_warning_boundary(requested, warned):
    r = el.calculate(5 * L, 0, requested, 0.5, 9, 20, property_value=40 * L)
    assert any("LTV" in w for w in r["warnings"]) is warned


def test_ltv_needs_a_requested_amount():
    assert "ltv" not in el.calculate(1 * L, 0, None, 0.5, 9, 20, property_value=40 * L)


# ---- rupees: Indian digit grouping ----

@pytest.mark.parametrize("v,text", [
    (0, "₹0"), (999, "₹999"), (1000, "₹1,000"), (99999, "₹99,999"), (1 * L, "₹1,00,000"),
    (12345678, "₹1,23,45,678"), (1 * CR, "₹1,00,00,000"), (123456789012, "₹1,23,45,67,89,012"),
    (-1234567, "-₹12,34,567"), (1234.4, "₹1,234"), (1234.6, "₹1,235"), (None, "not computed"),
])
def test_rupees(v, text):
    assert rupees(v) == text
