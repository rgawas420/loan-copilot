"""The partner case test set (evals/partner_cases.yaml, PARTNER_ANSWERS_PLAN.md Stage 6) against the decision card:
the amount, what to clear first and the missing details. No AI model and no RM lists (scripts/partner_cases_check.py
--bankers adds those)."""
import pytest

from app.core.config import get_settings
from app.rag import bankers, decision_card
from scripts import partner_cases_check as pc

CASES = pc.load()


def test_the_set_is_big_enough_and_covers_the_main_loan_types():
    assert len(CASES) >= 30
    types = {c["fields"].get("loan_type") for c in CASES}
    assert {"Home Loan", "LAP", "Business Loan", "Personal Loan", "New Car", "Education Loan"} <= types


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_case(case, monkeypatch):
    monkeypatch.setattr(get_settings(), "partner_card", "on")
    card, bad = pc.check(case)
    assert not bad, bad


def test_nil_eligibility_is_calculated_not_missing_income(monkeypatch):
    monkeypatch.setattr(get_settings(), "partner_card", "on")
    case = next(c for c in CASES if c["id"] == "pl-heavy-emis")
    card = decision_card.build(pc.profile_of(case), bankers.Match(loan_type="Personal Loan", city="Mumbai"))
    assert card["amount"]["status"] == "above" and "income" not in card["amount"]["text"]
