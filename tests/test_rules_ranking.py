"""How the rules engine ranks lenders (app/rag/rules.match), with programs built here: the sample policies have one
program per loan type and profile, so the golden cases cannot test ranking or ties. Order: status (Strong Match,
Possible, Not Suitable), then fewer failed checks, then fewer open items (deviation / unknown), then the larger
indicative loan; equal programs keep the policy files' order."""
from datetime import date

from app.rag import rules
from app.rag.policies import Program

CASE = {"loan_type": "Personal Loan", "loan_amount": "5 lakh", "age": "30", "profile": "Salaried", "cibil": "780",
        "overdue": "No", "settled": "No", "existing_emi": "0", "net_salary": "60000", "current_job_years": "2",
        "total_exp_years": "5", "salary_mode": "Bank Transfer"}
TODAY = date(2026, 10, 20)


def _program(pid, lender, **rules_):
    base = dict(id=pid, lender=lender, name=f"{lender} PL", loan_type="Personal Loan", foir=0.55, roi=12.5,
                tenure_years=5, policy_last_verified=TODAY)
    return Program(**{**base, **rules_})


def _ranked(monkeypatch, programs):
    monkeypatch.setattr(rules, "programs_for", lambda lt: [p for p in programs if p.loan_type == lt])
    return [(r["lender"], r["status"]) for r in rules.match(CASE, TODAY)]


def test_a_strong_match_ranks_above_a_possible_and_a_not_suitable(monkeypatch):
    got = _ranked(monkeypatch, [_program("1", "Fails", min_cibil=800),                # 780 < 800
                                _program("2", "Possible", max_unsecured_loans=1),    # the count is not given: unknown
                                _program("3", "Strong", min_cibil=750)])
    assert got == [("Strong", "Strong Match"), ("Possible", "Possible - Credit Check Required"), ("Fails", "Not Suitable")]


def test_fewer_failed_checks_rank_first_among_not_suitable(monkeypatch):
    one = _program("1", "OneFail", min_cibil=800)
    two = _program("2", "TwoFails", min_cibil=800, salary_modes=["Cash"])
    assert [g[0] for g in _ranked(monkeypatch, [two, one])] == ["OneFail", "TwoFails"]


def test_among_equal_statuses_the_larger_loan_ranks_first(monkeypatch):
    got = _ranked(monkeypatch, [_program("1", "Smaller", roi=14.0), _program("2", "Larger", roi=11.0)])
    assert [g[0] for g in got] == ["Larger", "Smaller"]                              # a lower rate lends more


def test_fewer_open_items_rank_first_and_ties_keep_the_file_order(monkeypatch):
    open_two = _program("1", "TwoOpen", max_unsecured_loans=1, max_enquiries_3m=1)  # counts not given: 2 unknowns
    open_one = _program("2", "OneOpen", max_unsecured_loans=1)
    assert [g[0] for g in _ranked(monkeypatch, [open_two, open_one])] == ["OneOpen", "TwoOpen"]
    same_a, same_b = _program("3", "First"), _program("4", "Second")
    assert [g[0] for g in _ranked(monkeypatch, [same_a, same_b])] == ["First", "Second"]
    assert [g[0] for g in _ranked(monkeypatch, [same_b, same_a])] == ["Second", "First"]
