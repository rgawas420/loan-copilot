"""Knowledge gaps Stage 1: one lender status model (app/intelligence/lender_status.py; KNOWLEDGE_GAPS_AUDIT.md
decisions 2-6). Acceptance 1, 2, 4, 5 and 6 at the status level: missing policy is never DOES_NOT_MATCH, a verified
failure is, a read failure is told apart from missing policy, an outdated policy is never a match, a conflict needs
verification. Today's fields (status, outcome, band) do not change."""
import json
from datetime import date, timedelta

import pytest

from app.core.config import get_settings
from app.intelligence import lender_status as ls
from app.rag import policies
from app.rag.rules import evaluate

TODAY = date(2026, 12, 10)
CASE = {"loan_type": "Home Loan", "loan_amount": 4000000, "age": "32", "profile": "Salaried", "cibil": "760",
        "overdue": "No", "settled": "No", "existing_emi": "0", "pin": "411001", "hl_purpose": "Resale",
        "agreement_value": 6000000, "prop_pin": "411038", "possession": "Ready Possession", "legal_cat": "NA",
        "net_salary": "85000", "current_job_years": "3"}


@pytest.fixture(autouse=True)
def _fresh_policies():
    """A test that points POLICY_DIR elsewhere must not leave its (empty) rules cached for the next test file."""
    yield
    policies.reload()


def _program(verified=TODAY - timedelta(days=10), sample=False, lender="Testco Bank", **over):
    data = {"id": f"T-{lender[:4]}", "name": "Home Loan - Salaried", "loan_type": "Home Loan", "profiles": ["Salaried"],
            "lender": lender, "age_min": 23, "age_max": 60, "min_cibil": 725, "min_monthly_income": 40000,
            "amount_min": 1000000, "amount_max": 50000000, "ltv_slabs": [[None, 0.8]], "foir": 0.6, "roi": 8.75,
            "tenure_years": 20, "legal_allowed": ["NA"], "policy_last_verified": verified, **over}
    return policies.Program.model_validate({**data, "sample": sample})


def test_a_current_policy_that_passes_is_a_strong_match():
    r = evaluate(_program(), CASE, TODAY, checkpoint_rules=False)
    assert r["status"] == "Strong Match"                                        # unchanged
    assert (r["coverage"], r["evaluation"], r["status_code"]) == (ls.VERIFIED, ls.MATCH, ls.STRONG_MATCH)


def test_a_verified_failure_does_not_match():                                   # acceptance 2
    r = evaluate(_program(), {**CASE, "cibil": "640"}, TODAY, checkpoint_rules=False)
    assert r["status"] == "Not Suitable" and r["status_code"] == ls.DOES_NOT_MATCH


def test_a_missing_customer_detail_is_not_a_deviation():
    r = evaluate(_program(), {k: v for k, v in CASE.items() if k != "cibil"}, TODAY, checkpoint_rules=False)
    assert r["status"] == "Possible - Credit Check Required"                    # today: the same as a deviation
    assert r["status_code"] == ls.MORE_INFORMATION_REQUIRED


def test_a_deviation_is_a_possible_match():
    r = evaluate(_program(cibil_deviation_floor=700), {**CASE, "cibil": "710"}, TODAY, checkpoint_rules=False)
    assert r["status_code"] == ls.POSSIBLE_MATCH


def test_an_outdated_policy_is_never_a_match_and_its_failure_is_only_to_confirm():   # acceptance 5
    old = TODAY - timedelta(days=get_settings().policy_stale_days + 1)
    r = evaluate(_program(verified=old), CASE, TODAY, checkpoint_rules=False)
    assert r["status"] == "Strong Match" and r["status_code"] == ls.POLICY_OUTDATED
    r = evaluate(_program(verified=old), {**CASE, "cibil": "640"}, TODAY, checkpoint_rules=False)
    assert r["status_code"] == ls.POLICY_OUTDATED                               # not DOES_NOT_MATCH


def test_a_hand_written_policy_without_a_date_is_outdated_but_approved_facts_are_current():
    r = evaluate(_program(verified=None), CASE, TODAY, checkpoint_rules=False)
    assert r["status_code"] == ls.POLICY_OUTDATED
    r = evaluate(_program(verified=None, source="Approved policy facts (6)"), CASE, TODAY, checkpoint_rules=False)
    assert r["status_code"] == ls.STRONG_MATCH


def test_a_sample_lender_is_never_a_real_policy():
    r = evaluate(_program(sample=True), CASE, TODAY, checkpoint_rules=False)
    assert r["status_code"] == ls.POLICY_NOT_AVAILABLE
    r = evaluate(_program(sample=True), {**CASE, "cibil": "640"}, TODAY, checkpoint_rules=False)
    assert r["status_code"] == ls.POLICY_NOT_AVAILABLE                          # no rejection from fictitious data


def test_rules_silent_on_the_property_are_not_a_match():
    r = evaluate(_program(), {**CASE, "property_type": "Commercial"}, TODAY, checkpoint_rules=False)
    assert r["status_code"] == ls.MORE_INFORMATION_REQUIRED and r["policy_silent"]


def test_missing_policy_is_never_does_not_match(monkeypatch):                   # acceptance 1
    monkeypatch.setattr(ls, "read_failed", lambda lender, lt: False)
    monkeypatch.setattr(ls, "conflict_fields", lambda lender, lt: [])
    s = ls.without_program("Nobody Bank", "Home Loan")
    assert s["status_code"] == ls.POLICY_NOT_AVAILABLE and s["evaluation"] == ls.NOT_EVALUATED
    for cov in (ls.NOT_AVAILABLE, ls.SAMPLE, ls.READ_FAILED, ls.OUTDATED):
        assert ls.code_of(cov, ls.NO_MATCH) != ls.DOES_NOT_MATCH


def test_a_read_failure_is_not_missing_policy(tmp_path, monkeypatch):          # acceptance 4
    (tmp_path / "broken.yaml").write_text("lender: Brokenco Bank\nprograms:\n  - id: X\n    loan_type: Home Loan\n"
                                          "    min_cibil: [unclosed\n", encoding="utf-8")
    monkeypatch.setattr(get_settings(), "policy_dir", tmp_path)
    policies.reload()
    try:
        assert policies.load_errors() and policies.load_errors()[0]["lenders"] == ["Brokenco Bank"]
        assert ls.without_program("Brokenco Bank", "Home Loan")["status_code"] == ls.RETRIEVAL_FAILURE
        assert ls.without_program("Brokenco Bank", "LAP")["status_code"] == ls.POLICY_NOT_AVAILABLE
        assert ls.without_program("Other Bank", "Home Loan")["status_code"] == ls.POLICY_NOT_AVAILABLE
    finally:
        monkeypatch.undo()
        policies.reload()


def test_conflicting_facts_need_verification(tmp_path, monkeypatch):            # acceptance 6
    (tmp_path / "approved_facts_conflicts.json").write_text(json.dumps(
        [{"lender": "Testco Bank", "loan_type": "Home Loan", "fields": ["foir"]}]), encoding="utf-8")
    monkeypatch.setattr(get_settings(), "policy_dir", tmp_path)
    s = ls.without_program("Testco Bank", "Home Loan")                          # no program could be built
    assert s["status_code"] == ls.POLICY_CONFLICT and s["conflict_fields"] == ["foir"]
    r = evaluate(_program(), CASE, TODAY, checkpoint_rules=False)               # a program, with a rule left out
    assert r["status_code"] == ls.POLICY_CONFLICT and r["conflict_fields"] == ["foir"]
    r = evaluate(_program(), {**CASE, "cibil": "640"}, TODAY, checkpoint_rules=False)
    assert r["status_code"] == ls.DOES_NOT_MATCH                                # a verified rule still fails


def test_the_fact_builder_records_conflicts():
    from app.services import fact_programs
    facts = [{"lender": "Testco Bank", "product": "Home Loan", "fact": "foir", "value": v, "customer_category": "",
              "effective_from": "2026-11-01", "source_type": "official"} for v in ("50%", "60%")]
    found = {}
    fact_programs.build(facts, set(), found)
    assert any(t == "Home Loan" and "foir" in f for (l, t), f in found.items())


def test_a_lender_takes_its_best_program():
    good = {"status_code": ls.MORE_INFORMATION_REQUIRED}
    assert ls.best([{"status_code": ls.DOES_NOT_MATCH}, good]) is good             # fails only if every program fails
    assert ls.best([]) is None


def test_the_code_never_says_more_than_the_band():
    assert ls.no_better_than(ls.STRONG_MATCH, "Conditional") == ls.MORE_INFORMATION_REQUIRED
    assert ls.no_better_than(ls.STRONG_MATCH, "Eligible") == ls.STRONG_MATCH
    assert ls.no_better_than(ls.POLICY_OUTDATED, "Conditional") == ls.POLICY_OUTDATED


@pytest.mark.parametrize("m,role,shown", [("off", "admin", False), ("admin", "admin", True), ("admin", "user", False),
                                          ("on", "user", True)])
def test_the_switch(monkeypatch, m, role, shown):
    monkeypatch.setattr(get_settings(), "knowledge_gaps", m)
    assert ls.allowed({"role": role}) is shown


def test_every_code_has_a_label_and_a_meaning():
    assert set(ls.LABELS) == set(ls.CODES) == set(ls.MEANING)
