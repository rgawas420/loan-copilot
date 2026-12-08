"""Unit tests for the red flags shown before the lender list (app/rag/case_flags.py): each flag on its own, its
threshold boundary, and that a figure the partner did not give never produces a flag."""
import pytest

from app.rag import case_flags as cf
from app.rag.eligibility import emi

L = 1e5
E = {"monthly_income_used": 1 * L, "requested": 20 * L, "assumed_ROI_%": 9, "assumed_tenure_yrs": 20,
     "existing_emi": 10000, "assumed_FOIR": 0.5, "method": "FOIR"}


def flags(case, e=None):
    return cf.red_flags(case, e or {})


def one(case, e=None):
    got = flags(case, e)
    assert len(got) == 1, got
    return got[0]


def test_nothing_given_nothing_flagged():
    assert flags({}) == [] and flags({"cibil": "", "age": "", "enquiries_3m": ""}) == []


# ---- foir_with_loan ----

def test_foir_with_loan_worked_example():
    f = cf.foir_with_loan({}, E)
    new = emi(20 * L, 9, 20)
    assert f == {"new_emi": round(new), "existing_emi": 10000, "income": 100000,
                 "foir": round((new + 10000) / L, 4), "usual": 0.5, "roi": 9, "years": 20}


@pytest.mark.parametrize("drop", ["monthly_income_used", "requested", "assumed_ROI_%", "assumed_tenure_yrs"])
def test_foir_with_loan_needs_every_input(drop):
    assert cf.foir_with_loan({}, {**E, drop: None}) is None


def test_foir_with_loan_only_for_the_foir_method():
    assert cf.foir_with_loan({}, {**E, "method": "not computed (project appraisal)"}) is None


def test_foir_with_loan_at_zero_rate_and_no_existing_emi():
    f = cf.foir_with_loan({}, {**E, "assumed_ROI_%": 0, "existing_emi": None})
    assert f["existing_emi"] == 0 and f["new_emi"] == round(20 * L / 240)


def test_foir_flag_only_above_the_usual_limit():
    assert not any("FOIR" in x for x in flags({}, {**E, "requested": 5 * L}))        # about 14%
    msg = next(x for x in flags({}, {**E, "requested": 60 * L}) if "FOIR" in x)
    assert "above the usual 50%" in msg and "assumed 9% for 20 years" in msg


# ---- credit history ----

@pytest.mark.parametrize("key,part", [("overdue", "overdue / DPD"), ("settled", "settled or written-off"),
                                      ("bounce_overdue", "bounces reported")])
def test_yes_answers(key, part):
    assert part in one({key: "Yes"})
    assert flags({key: "No"}) == []


@pytest.mark.parametrize("case", [{"overdue": "Do Not Know"}, {"settled": "Do Not Know"}])
def test_unknown_history_asks_for_the_bureau_report(case):
    assert "pull the bureau report" in one(case)


@pytest.mark.parametrize("cibil,flagged", [("699", True), ("700", False), ("750", False)])
def test_cibil_boundary(cibil, flagged):
    got = flags({"cibil": cibil})
    assert bool(got) is flagged and (not flagged or f"CIBIL {cibil} is below 700" in got[0])


@pytest.mark.parametrize("cibil", ["-1", "0", "NTC"])
def test_new_to_credit_is_never_a_low_score(cibil):        # LENDER_RULES_AUDIT.md decision 7
    got = one({"cibil": cibil})
    assert "New to credit" in got and "below 700" not in got


@pytest.mark.parametrize("cibil", ["Not checked", "not known", "NOT AVAILABLE"])
def test_cibil_not_checked(cibil):
    assert "CIBIL not checked" in one({"cibil": cibil})


def test_cibil_without_a_figure_is_not_flagged():
    assert flags({"cibil": "good"}) == []


@pytest.mark.parametrize("n,flagged", [("3", False), ("4", True), ("0", False)])
def test_enquiries_boundary(n, flagged):
    assert bool(flags({"enquiries_3m": n})) is flagged


# ---- eligibility ----

@pytest.mark.parametrize("mx,flagged", [(20 * L, False), (19.99 * L, True), (None, False)])
def test_requested_above_eligibility(mx, flagged):
    e = {"indicative_max_loan": mx, "requested": 20 * L}
    assert any("more than the indicative eligibility" in x for x in flags({}, e)) is flagged


def test_no_requested_amount_no_eligibility_flag():
    assert flags({}, {"indicative_max_loan": 5 * L, "requested": 0}) == []


# ---- income and job ----

@pytest.mark.parametrize("mode,part", [("Cash", "paid in cash"), ("Cheque", "paid by cheque")])
def test_salary_mode(mode, part):
    assert part in one({"salary_mode": mode})


def test_bank_salary_not_flagged():
    assert flags({"salary_mode": "Bank Transfer"}) == []


@pytest.mark.parametrize("years,flagged", [("0.5", True), ("0", True), ("1", False), ("3", False)])
def test_new_job_for_salaried(years, flagged):
    assert bool(flags({"profile": "Salaried", "current_job_years": years})) is flagged


def test_new_job_ignored_for_self_employed():
    assert flags({"profile": "Self-employed", "current_job_years": "0.5"}) == []


@pytest.mark.parametrize("net,gross,flagged", [("90k", "85k", True), ("85k", "85k", False), ("70k", "85k", False),
                                               ("90k", "", False)])
def test_net_over_gross(net, gross, flagged):
    case = {"net_salary": net, "gross_salary": gross}
    assert cf.net_over_gross(case) is flagged and bool(flags(case)) is flagged


# ---- age at the end of the tenure ----

@pytest.mark.parametrize("profile,age,flagged", [
    ("Salaried", "40", False), ("Salaried", "41", True),            # 40 + 20 = 60, the salaried limit
    ("Self-employed", "45", False), ("Self-employed", "46", True),  # 45 + 20 = 65, the self-employed limit
])
def test_age_at_maturity_boundary(profile, age, flagged):
    got = flags({"profile": profile, "age": age}, {"assumed_tenure_yrs": 20})
    assert bool(got) is flagged
    if flagged:
        assert f"would be {int(age) + 20}" in got[0]


def test_age_needs_a_profile_and_a_tenure():
    assert flags({"age": "58"}, {"assumed_tenure_yrs": 20}) == []
    assert flags({"age": "58", "profile": "Salaried"}, {}) == []


# ---- existing loans ----

def test_existing_personal_loan():
    assert "(outstanding 3 lakh)" in one({"existing_pl": "Yes", "pl_outstanding": "3 lakh"})
    assert "outstanding" not in one({"existing_pl": "Yes"})


def test_flags_keep_a_fixed_order():
    got = flags({"overdue": "Yes", "cibil": "650", "salary_mode": "Cash", "bounce_overdue": "Yes"})
    assert [g.split()[0] for g in got] == ["Current", "CIBIL", "Salary", "EMI"]
