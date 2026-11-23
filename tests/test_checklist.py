"""The 21-point loan checklist (app/rag/checklist.py, Stage 1 of LOAN_CHECKLIST_PROMPT.md): the registry, the
result of each kind for each checkpoint the rules engine checks, applicability, and that the checklist always agrees
with the rules engine's status. Fictitious sample lenders only (tests/fixtures/policies)."""
import logging
import re
from pathlib import Path

import pytest

import app.rag.workflow as wf
from app.core.config import get_settings
from app.rag import checklist as cl
from app.rag import rules
from app.rag.policies import Program, programs_for
from tests.test_workflow_routing import HL

SECTION_8 = ["Customer profile", "Age", "Loan type", "Location and PIN code", "Ownership proof", "CIBIL criteria",
             "EMIs and obligations (FOIR)", "Financial eligibility (assessment method)", "Facility type",
             "Interest rate", "Tenure", "Insurance", "Employment history", "Salary payment mode", "Business history",
             "Business constitution", "Professional qualifications and receipts", "Property type",
             "Loan-to-value (LTV)", "Employer category and salary", "Balance transfer (BT)"]


def _prog(**kw) -> Program:
    return Program(**{"id": "T-1", "lender": "Test Lender", "name": "Test program", "loan_type": "Home Loan", **kw})


def _cp(results, n) -> cl.CheckResult:
    return next(r for r in results if r.id == n)


# ------------------------------------------------------------------ the registry
def test_the_registry_has_the_21_checkpoints_in_order():
    assert [c.id for c in cl.CHECKPOINTS] == list(range(1, 22))
    assert [c.name for c in cl.CHECKPOINTS] == SECTION_8
    groups = [c.group for c in cl.CHECKPOINTS]
    assert groups[:12] == [cl.COMMON] * 12 and groups[12:14] == [cl.SALARIED] * 2
    assert groups[14:17] == [cl.SELF_EMPLOYED] * 3 and groups[17:19] == [cl.SECURED] * 2
    assert groups[19:] == [cl.PERSONAL] * 2
    # every lender field named exists on Program, so a renamed field cannot silently drop a rule
    fields = set(Program.model_fields)
    assert {f for c in cl.CHECKPOINTS for f in c.lender_fields} - fields == set()


def test_every_check_the_rules_engine_can_make_is_filed_under_a_checkpoint():
    """Read from rules.py itself, so a new check fails here until it is given a checkpoint."""
    src = Path(rules.__file__).read_text(encoding="utf-8")
    names = set(re.findall(r'checks\.append\(\(\s*"([^"]+)"', src))
    names |= set(re.findall(r'_(?:min|yes_no)_check\(checks,\s*"([^"]+)"', src))
    names |= {rules.PROPERTY_CHECK, rules.LOCATION_CHECK}
    assert len(names) >= 20
    assert names - set(cl.CRITERION_CHECKPOINT) - set(cl.NOTES) == set()


# ------------------------------------------------------------------ applicability
@pytest.mark.parametrize("case,applies,not_applies", [
    ({"loan_type": "Home Loan", "profile": "Salaried"}, {13, 14, 18, 19}, {9, 15, 16, 17, 20, 21}),
    ({"loan_type": "Home Loan", "profile": "Self-Employed Professional"}, {15, 16, 17, 18, 19}, {13, 14, 20, 21}),
    ({"loan_type": "Personal Loan", "profile": "Salaried"}, {13, 14, 20, 21}, {15, 16, 17, 18, 19}),
    ({"loan_type": "Business Loan", "profile": "Self-Employed Business"}, {9, 15, 16}, {13, 14, 17, 18, 19, 20, 21}),
    ({"loan_type": "Construction Equipment", "profile": "Self-Employed Business"}, {19}, {18}),
    ({"loan_type": "Education Loan", "profile": "Salaried", "edu_secured": "Secured"}, {18, 19}, {20, 21}),
    ({"loan_type": "Education Loan", "profile": "Salaried", "edu_secured": "Unsecured"}, set(), {18, 19}),
])
def test_which_checkpoints_apply(case, applies, not_applies):
    res = cl.evaluate_checklist(case, _prog(loan_type=case["loan_type"]))
    shown = {r.id for r in res if r.result != cl.NOT_APPLICABLE}
    assert applies <= shown and not (not_applies & shown)
    assert set(range(1, 13)) - {9} <= shown                             # common checkpoints always apply


# ------------------------------------------------------------------ one result per kind
@pytest.mark.parametrize("cibil,expected", [("780", cl.MET), ("690", cl.DEVIATION), ("640", cl.NOT_MET),
                                            ("Not Checked", cl.NEEDS_DETAIL)])
def test_cibil_results(cibil, expected):
    p = _prog(min_cibil=700, cibil_deviation_floor=650)
    r = _cp(cl.evaluate_checklist({**HL, "cibil": cibil}, p), 6)
    assert r.result == expected and r.lender["min_cibil"] == 700 and r.customer["cibil"] == cibil
    assert bool(r.ask) == (expected == cl.NEEDS_DETAIL)


def test_a_check_without_a_lender_rule_never_shows_as_met():
    """The rules engine checks a current overdue even when the lender has no rule on it: a "No" is not the lender's
    rule being met, but a "Yes" or "Do Not Know" changes the status, so it is shown."""
    p = _prog()                                                           # no CIBIL, overdue or settled rule
    assert _cp(cl.evaluate_checklist({**HL, "overdue": "No", "settled": "No"}, p), 6).result == cl.RULE_NOT_LOADED
    yes = _cp(cl.evaluate_checklist({**HL, "overdue": "Yes"}, p), 6)
    assert yes.result == cl.DEVIATION and "lender discretion" in yes.reason
    dnk = _cp(cl.evaluate_checklist({**HL, "overdue": "Do Not Know"}, p), 6)
    assert dnk.result == cl.NEEDS_DETAIL and "credit report" in dnk.ask
    strict = _prog(no_overdue=True)
    assert _cp(cl.evaluate_checklist({**HL, "overdue": "No"}, strict), 6).result == cl.MET
    assert _cp(cl.evaluate_checklist({**HL, "overdue": "Yes"}, strict), 6).result == cl.NOT_MET


def test_foir_on_the_apps_assumption_is_not_the_lenders_rule():
    rich = {**HL, "loan_amount": "10 lakh"}
    assert _cp(cl.evaluate_checklist(rich, _prog()), 7).result == cl.RULE_NOT_LOADED
    assert _cp(cl.evaluate_checklist(rich, _prog(foir=0.6)), 7).result == cl.MET
    stretched = {**HL, "loan_amount": "5 cr"}                             # fails even on the app's assumption
    assert _cp(cl.evaluate_checklist(stretched, _prog()), 7).result == cl.NOT_MET


def test_lender_terms_and_checkpoints_with_no_rules_yet():
    res = cl.evaluate_checklist(HL, _prog(roi=8.75, tenure_years=25))
    assert _cp(res, 10).result == cl.INFO and "8.75%" in _cp(res, 10).reason
    assert _cp(res, 11).result == cl.INFO and "25 years" in _cp(res, 11).reason
    bare = cl.evaluate_checklist(HL, _prog())
    for n in (5, 10, 11, 12):                                             # nothing loaded: never a pass or a fail
        assert _cp(bare, n).result == cl.RULE_NOT_LOADED
    assert _cp(bare, 3).result == cl.MET and "Lender offers Home Loan" in _cp(bare, 3).reason


def test_ltv_property_and_salary_mode_results():
    p = _prog(max_ltv=0.8, property_types_allowed=["Residential"], legal_allowed=["NA"], salary_modes=["Bank Transfer"])
    ok = cl.evaluate_checklist({**HL, "prop_type": "Flat", "salary_mode": "Bank Transfer"}, p)
    assert {n: _cp(ok, n).result for n in (14, 18, 19)} == {14: cl.MET, 18: cl.MET, 19: cl.MET}
    bad = cl.evaluate_checklist({**HL, "agreement_value": "45 lakh", "prop_type": "Shop", "salary_mode": "Cash"}, p)
    assert {n: _cp(bad, n).result for n in (14, 18, 19)} == {14: cl.NOT_MET, 18: cl.NOT_MET, 19: cl.NOT_MET}
    assert "Commercial property not accepted" in _cp(bad, 18).reason


def test_a_check_that_changes_the_status_is_shown_even_where_it_would_not_apply():
    """A personal-loan program that needs bank-transfer salary, for a self-employed customer: checkpoint 14 is for
    salaried applicants, but the open check makes the lender Conditional, so the checklist must show why."""
    p = _prog(loan_type="Personal Loan", salary_modes=["Bank Transfer"])
    case = {"loan_type": "Personal Loan", "profile": "Self-Employed Business", "age": "35"}
    r = _cp(cl.evaluate_checklist(case, p), 14)
    assert r.result == cl.NEEDS_DETAIL


def test_minimum_income_is_checkpoint_20_for_a_personal_loan():
    p = _prog(loan_type="Personal Loan", min_monthly_income=30000)
    pl = cl.evaluate_checklist({"loan_type": "Personal Loan", "profile": "Salaried", "net_salary": "25000"}, p)
    assert _cp(pl, 20).result == cl.NOT_MET and not any(c["criterion"] == "Monthly income" for c in _cp(pl, 7).checks)
    hl = cl.evaluate_checklist({**HL, "net_salary": "25000"}, _prog(min_monthly_income=30000))
    assert _cp(hl, 7).result == cl.NOT_MET


# ------------------------------------------------------------------ agreement with the rules engine
CASES = [
    HL, {**HL, "cibil": "560"}, {**HL, "cibil": "Not Checked"}, {**HL, "overdue": "Yes"}, {**HL, "overdue": "Do Not Know"},
    {**HL, "loan_amount": "3 cr"}, {**HL, "profile": "Self-Employed Business", "business_years": "5", "itr_income": "1800000"},
    {**HL, "legal_cat": "Gaothan"}, {**HL, "possession": "Under Construction", "rera": "No"},
    {"loan_type": "LAP", "profile": "Salaried", "age": "45", "cibil": "710", "overdue": "No", "settled": "No",
     "existing_emi": "10000", "loan_amount": "30 lakh", "market_value": "80 lakh", "net_salary": "120000", "prop_use": "Residential"},
    {"loan_type": "Business Loan", "profile": "Self-Employed Business", "age": "40", "cibil": "760", "overdue": "No",
     "settled": "No", "existing_emi": "0", "loan_amount": "15 lakh", "business_years": "4", "turnover": "1.5 cr",
     "enquiries_3m": "6"},
    {"loan_type": "Personal Loan", "profile": "Salaried", "age": "30", "cibil": "770", "overdue": "No", "settled": "No",
     "existing_emi": "5000", "loan_amount": "5 lakh", "net_salary": "60000", "salary_mode": "Cash", "current_job_years": "2"},
]


@pytest.mark.parametrize("case", CASES, ids=lambda c: f"{c['loan_type']}-{c.get('cibil')}-{c.get('loan_amount')}")
def test_the_checklist_agrees_with_the_rules_engine_for_every_sample_lender(case):
    programs = programs_for(case["loan_type"])
    assert programs, case["loan_type"]
    rows = cl.for_matches(case, rules.match(case), programs)
    assert len(rows) == len(programs)                                    # every program was checked
    for row in rows:
        assert row["agrees"], (row["lender"], row["status"],
                               [(r.id, r.result, r.reason) for r in row["checkpoints"] if r.result != cl.NOT_APPLICABLE])
        assert row["summary"]["applicable"] + row["summary"][cl.NOT_APPLICABLE] == 21


# ------------------------------------------------------------------ shadow mode
def test_shadow_mode_logs_counts_only_and_changes_nothing(monkeypatch, caplog):
    wf.build_graph.cache_clear()
    monkeypatch.setattr(wf, "_llm", lambda kind="fast": None)
    monkeypatch.setattr(wf, "search", lambda *a, **k: [])
    off = wf.run_recommendation(HL)
    monkeypatch.setattr(get_settings(), "loan_checklist", "shadow")
    with caplog.at_level(logging.INFO, logger="app.rag.workflow"):
        shadow = wf.run_recommendation(HL)
    strip = lambda r: {k: v for k, v in r.items() if k != "trace"}
    assert strip(shadow) == strip(off)
    lines = [r.getMessage() for r in caplog.records if "Loan checklist (shadow)" in r.getMessage()]
    assert len(lines) == 1 and "0 disagree" in lines[0] and "Home Loan" in lines[0]
    assert "Ravi" not in lines[0] and "9876543210" not in lines[0] and "Acme" not in lines[0]


def test_shadow_mode_never_breaks_a_recommendation(monkeypatch, caplog):
    wf.build_graph.cache_clear()
    monkeypatch.setattr(wf, "_llm", lambda kind="fast": None)
    monkeypatch.setattr(wf, "search", lambda *a, **k: [])
    monkeypatch.setattr(get_settings(), "loan_checklist", "shadow")

    def broken(*a, **k):
        raise RuntimeError("checklist bug")
    monkeypatch.setattr(cl, "for_matches", broken)
    with caplog.at_level(logging.ERROR, logger="app.rag.workflow"):
        r = wf.run_recommendation(HL)
    assert r["status"] == "Strong Match" and "unaffected" in caplog.text


def test_off_by_default():
    assert get_settings().loan_checklist == "off"
