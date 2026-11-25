"""Stage 4 of the new questionnaire (NEW_QUESTIONNAIRE_PROMPT.md): Education Loan A-C, LRD and Construction Finance
(NEW_QUESTIONNAIRE_AUDIT.md sections 3.11-3.13), and the four business loans served from the registry unchanged
(section 3.14; they need NEW_LOAN_TYPES=on as before)."""
import pytest

from app.core.config import get_settings
from app.rag import business_intake as bi
from app.rag import categories as cats
from app.rag import category_flow as cflow
from app.rag import questionnaire as qn
from app.rag.eligibility import monthly_income
from tests.test_categories_stage2 import HEADING, walk


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setattr(get_settings(), "new_questionnaire", "on")


@pytest.fixture
def both(on, monkeypatch):
    monkeypatch.setattr(get_settings(), "new_loan_types", "on")


PATHS = [
    ("Education Loan", {"edu_path": cats.EDU_INDIA, "edu_security": "Can offer security"}),
    ("Education Loan", {"edu_path": cats.EDU_ABROAD, "cost_currency": "USD", "offer_type": "Conditional"}),
    ("Education Loan", {"edu_path": cats.EDU_BT, "edu_bt_goal": "Additional funding", "student_employed": "Yes"}),
    ("LRD", {"constitution": "Individual", "existing_loan": "Yes"}),
    ("LRD", {"constitution": "Private Limited", "existing_loan": "No", "early_exit": "No"}),
    ("Construction Finance", {"existing_proj_loan": "Yes"}),
]


def _check_path(case, asked, heads):
    assert qn.intake_complete(case) == (True, "We have enough information to find suitable lenders.")
    assert set(qn.MIN_COMMON) <= {k for k, v in case.items() if v not in (None, "")}
    cat = cflow.REGISTRY[case["loan_type"]]
    order = [s.title for s in cat.sections]
    seen = []
    for h in heads[1:]:
        m = HEADING.match(h)
        assert m, h
        seen.append((order.index(m.group(1)), int(m.group(2))))
    assert seen == sorted(seen)
    assert set(asked) <= cflow.all_keys(cat) | {"loan_type"} and len(asked) == len(set(asked))


@pytest.mark.parametrize("loan,overrides", PATHS, ids=[f"{lt}-{i}" for i, (lt, _) in enumerate(PATHS)])
def test_every_path_runs_in_pdf_order_to_a_complete_case(on, loan, overrides):
    case, asked, heads = walk(loan, overrides)
    _check_path(case, asked, heads)
    if loan != "Construction Finance":                     # project appraisal: no income formula (eligibility)
        assert monthly_income(case)[0]


def test_education_in_india_costs_and_security(on):
    case, asked, _ = walk("Education Loan", {"edu_path": cats.EDU_INDIA, "tuition": "8 lakh", "hostel_fees": "2 lakh",
                                             "equipment_fees": "50000", "other_fees": "0",
                                             "edu_security": "Collateral-free"})
    assert case["course_cost"] == "1050000" and case["country"] == "India" and case["edu_secured"] == "Unsecured"
    assert not {"collateral_owner", "edu_collateral_value", "citizenship"} & set(asked)
    assert case["student_age"] and case["age"] and asked.index("student_age") < asked.index("age")


def test_education_abroad_costs_are_never_converted(on):
    case, asked, heads = walk("Education Loan", {"edu_path": cats.EDU_ABROAD, "cost_currency": "USD",
                                                 "tuition": "60000"})
    assert "course_cost" not in case and case["tuition"] == "60000" and case["cost_currency"] == "USD"
    assert {"citizenship", "visa_status", "visa_needs", "coapp_pin"} <= set(asked)
    assert "B. Study abroad · 11 of 15 · Co-applicant's work and income" in heads
    case, _, _ = walk("Education Loan", {"edu_path": cats.EDU_ABROAD, "cost_currency": "INR", "tuition": "30 lakh",
                                         "living_exp": "10 lakh", "other_fees": "2 lakh"})
    assert case["course_cost"] == "4200000"                 # in rupees: tuition + living + travel and insurance


def test_education_balance_transfer(on):
    case, asked, _ = walk("Education Loan", {"edu_path": cats.EDU_BT, "edu_bt_goal": "Lower borrowing cost",
                                             "student_employed": "No"})
    assert {"bt_closure", "edu_stage", "unpaid_interest", "bt_docs"} <= set(asked)
    assert not {"topup_purpose", "student_employer"} & set(asked)


def test_lrd_reads_the_rent_that_reaches_the_owner_and_asks_what_the_pdf_leaves_out(on):
    case, asked, _ = walk("LRD", {"constitution": "Individual", "base_rent": "5 lakh",
                                  "net_rent_credited": "4.5 lakh", "existing_loan": "No"})
    assert case["monthly_rent"] == "450000"
    assert {"age", "pin", "cibil", "profile"} <= set(asked)                  # checking points (F2)
    assert asked.index("cibil") > asked.index("lrd_docs")
    case, asked, _ = walk("LRD", {"constitution": "LLP", "existing_loan": "No"})
    assert "profile" not in asked and case["profile"] == "Self-Employed Business"


def test_construction_finance_derived_figures(on):
    case, asked, _ = walk("Construction Finance", {"promoter_land": "3 cr", "promoter_cash": "2 cr",
                                                   "sold_value": "10 cr", "collection": "6 cr",
                                                   "approvals": "RERA registration, Sanctioned plans",
                                                   "existing_proj_loan": "No"})
    assert case["promoter_contribution"] == "50000000" and case["receivables"] == "40000000" and case["rera"] == "Yes"
    assert {"age", "pin", "cibil", "existing_emi"} <= set(asked) and "proj_loan_detail" not in asked


@pytest.mark.parametrize("loan", bi.TYPES)
def test_the_business_loans_are_served_from_the_registry_unchanged(both, loan, monkeypatch):
    from tests.test_business_intake import ANSWERS, BY_KIND
    case, asked, heads = walk(loan, ANSWERS)
    _check_path(case, asked, heads)
    intake = [q.key for q in bi.questions(case)]
    assert [k for k in asked if k in intake] == intake                       # the intake's own order
    assert any(h.startswith(f"{loan} · 1 of 15 · ") for h in heads) and any(" · 15 of 15 · " in h for h in heads)
    # the same flow as the business intake gives without the new questionnaire
    monkeypatch.setattr(get_settings(), "new_questionnaire", "off")
    old = [q.key for q in qn.applicable(case)]
    monkeypatch.setattr(get_settings(), "new_questionnaire", "on")
    assert [q.key for q in qn.applicable(case)] == old


def test_without_new_loan_types_the_business_loans_keep_their_old_flow(on):
    assert not bi.is_on()
    assert not cflow.applies({"loan_type": "MSME Loan"})
    assert not cflow.applies({"loan_type": "Machinery Loan"})                 # the old machinery questions
    assert qn.next_question({"loan_type": "Machinery Loan"}).key == "loan_amount"


def test_every_loan_type_on_the_chips_has_a_category_but_other(both):
    chips = qn.case_loan_types()
    built = {lt for lt in chips if cflow.applies({"loan_type": lt})}
    assert set(chips) - built == {"Other"}                                   # decision 4: "Other" stays as today
