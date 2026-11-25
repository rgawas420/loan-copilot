"""Stage 2 of the new questionnaire (NEW_QUESTIONNAIRE_PROMPT.md): Personal Loan, Business Loan, Professional Loan
(term loan / OD / equipment), Home Loan A-D and LAP (TL / OD / BT) built from NEW_QUESTIONNAIRE_AUDIT.md section 3.
Every path is walked through the real questionnaire code with the switch on: PDF order, branches, headings, the
checking points, derived figures, and the details lenders are matched on. With the switch off nothing changes."""
import re

import pytest

from app.core.config import get_settings
from app.rag import category_flow as cflow
from app.rag import categories as cats
from app.rag import questionnaire as qn
from app.rag.eligibility import monthly_income

BY_KIND = {"money": "5 lakh", "money_dk": "20000", "count": "1", "count_dk": "1", "money_list": "40 lakh / 50 lakh",
           "date": "15-03-2027", "months_long": "60", "years": "6", "years_dk": "5", "age": "38", "pin": "411001",
           "mobile": "9876543210", "cibil": "760", "percent": "30", "year": "2020", "text": "Something here"}
ANSWERS = {"name": "Test Customer", "overdue": "No", "settled": "No", "net_salary": "85000", "existing_emi": "10000",
           "loan_amount": "20 lakh", "agreement_value": "80 lakh", "market_value": "1.2 cr", "plot_value": "40 lakh",
           "collateral_value": "60 lakh", "max_dpd_6m": "15", "current_job_years": "4", "practice_years": "8",
           "business_years": "9", "prof_exp_years": "12", "invoice_amt": "25 lakh", "margin": "5 lakh",
           "itr_income": "18 lakh", "monthly_rent": "40000", "app_loans_count": "1", "cards_count": "1",
           "bt_app_loan": "Yes", "bt_credit_card": "No"}


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setattr(get_settings(), "new_questionnaire", "on")


def walk(loan, overrides=None, limit=120):
    """(case, asked keys, headings) for a whole flow."""
    answers = {"loan_type": loan, **ANSWERS, **(overrides or {})}
    case, asked, heads = {}, [], []
    for _ in range(limit):
        q = qn.next_question(case)
        if q is None:
            return case, asked, heads
        p = qn.question_payload(q, case)
        heads.append((p.get("checkpoint") or {}).get("heading", ""))
        v = answers.get(q.key) or (q.options[0] if q.options else BY_KIND.get(qn.kind_of(q), "1"))
        new, err = qn.apply_answer(case, q.key, v)
        if isinstance(err, qn.NeedsConfirm):
            new, err = qn.apply_answer(case, q.key, v, confirm=True)
        assert err is None, (loan, q.key, v, err)
        case = new
        asked.append(q.key)
    raise AssertionError(f"{loan}: still asking after {limit} answers")


PATHS = [
    ("Personal Loan", {}),
    ("Business Loan", {}),
    ("Business Loan", {"existing_ccod": "Yes", "bt_needed": "Yes"}),
    ("Professional Loan", {"prof_facility": "Term loan"}),
    ("Professional Loan", {"prof_facility": "Overdraft", "od_request": "Takeover", "collateral": "Yes"}),
    ("Professional Loan", {"prof_facility": "Equipment", "equip_cond": "Used"}),
    ("Home Loan", {"profile": "Salaried", "hl_purpose": "New Purchase"}),
    ("Home Loan", {"profile": "Self-Employed Business", "hl_purpose": "Resale", "applicants": "With a co-applicant"}),
    ("Home Loan", {"profile": "Self-Employed Professional", "hl_purpose": "Balance Transfer"}),
    ("Home Loan", {"profile": "Salaried", "hl_purpose": "Self Construction"}),
    ("LAP", {"profile": "Salaried", "facility": "Term loan (TL)"}),
    ("LAP", {"profile": "Self-Employed Business", "facility": "Overdraft (OD)", "existing_ccod": "Yes",
             "prop_occupancy": "Partly rented"}),
    ("LAP", {"profile": "Self-Employed Professional", "facility": "Term loan (TL)",
             "lap_bt": "Balance transfer / top-up"}),
]
HEADING = re.compile(r"^(.+) · (\d{1,2}) of (\d{1,2}) · \S")


@pytest.mark.parametrize("loan,overrides", PATHS, ids=[f"{lt}-{i}" for i, (lt, _) in enumerate(PATHS)])
def test_every_path_runs_in_pdf_order_to_a_complete_case(on, loan, overrides):
    case, asked, heads = walk(loan, overrides)
    assert qn.intake_complete(case) == (True, "We have enough information to find suitable lenders.")
    assert set(qn.MIN_COMMON) <= {k for k, v in case.items() if v not in (None, "")}
    # every question has a "Section · n of N · Heading"; sections follow the category's order; steps never go back
    order = [s.title for s in cflow.REGISTRY[loan].sections]
    seen = []
    for h in heads[1:]:
        m = HEADING.match(h)
        assert m, h
        seen.append((order.index(m.group(1)), int(m.group(2))))
    assert seen == sorted(seen)
    # only the category's own questions (no old question set is asked), each once
    own = cflow.all_keys(cflow.REGISTRY[loan]) | {"loan_type"}
    assert set(asked) <= own and len(asked) == len(set(asked))
    assert monthly_income(case)[0], "no income figure the eligibility code can read"


def test_the_customer_details_come_first_and_the_checking_points_last(on):
    _, asked, heads = walk("Personal Loan")
    assert asked[:6] == ["loan_type", "name", "mobile", "overdue", "settled", "urgency"]
    assert asked[-5:] == ["employer_category", "salary_credits", "ownership_proof", "tenure_months", "enquiries_6m"]
    assert heads[-1].startswith("Checking points · 5 of 5 · ")


def test_personal_loan_asks_the_pdf_questions_and_transfer_details_only_when_there_is_something_to_transfer(on):
    case, asked, _ = walk("Personal Loan")
    pdf = ["loan_amount", "net_salary", "pin", "perm_pin", "age", "current_job_years", "cibil", "overdue_6m",
           "max_dpd_6m", "enquiries_1m", "existing_emi", "salary_mode", "app_loans_count", "cards_count", "bt_app_loan",
           "bt_app_amount", "bt_credit_card"]
    assert [k for k in asked if k in pdf] == pdf
    assert "bt_card_amount" not in asked and case["profile"] == "Salaried"
    _, asked, _ = walk("Personal Loan", {"app_loans_count": "0", "cards_count": "0", "overdue_6m": "0"})
    assert not {"bt_app_loan", "bt_credit_card", "max_dpd_6m"} & set(asked)


def test_business_loan_derives_the_readers_figures_from_the_two_years(on):
    case, asked, _ = walk("Business Loan", {"turnover_2y": "1.5 cr / 1.8 cr", "profit_2y": "12 lakh / 15 lakh",
                                            "premises_owned": "Owned", "existing_ccod": "No", "bt_needed": "No"})
    assert case["turnover"] == "18000000" and case["net_profit"] == "1500000" and case["owns_premises"] == "Yes"
    assert case["profile"] == "Self-Employed Business"
    assert "ccod_limit" not in asked and "bt_lender" not in asked                 # their branches were "No"
    assert {"income_method", "facility", "ownership_proof", "enquiries_6m"} <= set(asked)


@pytest.mark.parametrize("facility,only,never", [
    ("Term loan", {"prof_exp_years", "practice_mode", "income_docs", "enquiries_1m"}, {"od_type", "equipment_name"}),
    ("Overdraft", {"od_use_peak", "od_type", "constitution", "itr_available"}, {"income_docs", "equipment_name"}),
    ("Equipment", {"equipment_name", "purchaser", "monthly_gain", "emi_capacity"}, {"od_type", "income_docs"}),
])
def test_professional_loan_asks_one_path(on, facility, only, never):
    case, asked, _ = walk("Professional Loan", {"prof_facility": facility})
    assert only <= set(asked) and not never & set(asked)
    assert case["facility"] == ("Overdraft (OD)" if facility == "Overdraft" else "Term loan (TL)")
    assert case["itr_income"] == "5000000"                                          # latest of 40 lakh / 50 lakh
    assert "constitution" in asked                                                  # asked, or a checking point


@pytest.mark.parametrize("purpose,section_keys", [
    ("New Purchase", {"builder", "possession", "agreement_value", "builder_docs", "demand_now"}),
    ("Resale", {"legal_cat", "owners_count", "resale_docs", "token_paid", "occupancy"}),
    ("Balance Transfer", {"bt_outstanding", "bt_reason", "bt_docs", "fully_disbursed"}),
    ("Self Construction", {"plot_owner", "plan_authority", "constr_cost", "next_stage_funding"}),
])
def test_home_loan_asks_the_section_for_its_purpose(on, purpose, section_keys):
    case, asked, _ = walk("Home Loan", {"profile": "Salaried", "hl_purpose": purpose})
    assert section_keys <= set(asked)
    others = {"New Purchase": "builder", "Resale": "owners_count", "Balance Transfer": "bt_reason",
              "Self Construction": "plot_owner"}
    assert not {k for p, k in others.items() if p != purpose} & set(asked)
    assert "legal_cat" in asked and "prop_type" in case                             # every purpose gets both
    assert {"employer", "salary_mode", "salary_credits"} <= set(asked)              # salaried
    assert "income_method" not in asked


def test_home_loan_self_employed_and_co_applicant(on):
    case, asked, _ = walk("Home Loan", {"profile": "Self-Employed Business", "hl_purpose": "Resale",
                                        "applicants": "With a co-applicant", "income_2y": "10 lakh / 12 lakh"})
    assert {"coapp_count", "coapp_age", "income_considered", "coapp_cibil", "turnover_2y", "income_method"} <= set(asked)
    assert not {"employer", "salary_mode", "salary_credits", "receipts_2y"} & set(asked)
    assert case["itr_income"] == "1200000"


def test_a_saved_home_loan_with_an_old_purpose_continues_on_the_new_sections(on):
    case = qn.prune_case({"loan_type": "Home Loan", "hl_purpose": "BT + Top-up", "bt_outstanding": "30 lakh"})
    assert case["hl_purpose"] == "Balance Transfer" and case["bt_outstanding"] == "30 lakh"
    assert "bt_outstanding" not in qn.unanswered(case) and "bt_reason" in qn.unanswered(case)


def test_lap_facility_branches_and_property_reading(on):
    case, asked, _ = walk("LAP", {"profile": "Self-Employed Business", "facility": "Overdraft (OD)",
                                  "existing_ccod": "Yes", "prop_occupancy": "Partly rented", "prop_type": "Warehouse"})
    assert {"od_use_peak", "od_type", "ccod_avg_util", "monthly_rent", "tenant"} <= set(asked)
    assert not {"disbursal", "bt_facility"} & set(asked)
    assert case["occupancy"] == "Rented" and case["prop_use"] == "Industrial"
    case, asked, _ = walk("LAP", {"profile": "Salaried", "facility": "Term loan (TL)", "lap_bt": "Balance transfer / top-up",
                                  "bt_facility": "OD"})
    assert {"disbursal", "bt_closure", "bt_limit", "bt_renewal", "bt_priority"} <= set(asked)
    assert not {"bt_emi", "od_type", "monthly_rent"} & set(asked)


def test_a_new_answer_is_checked_like_any_other(on):
    case = {"loan_type": "Business Loan"}
    assert qn.apply_answer(case, "turnover_2y", "1.5 cr")[1].startswith("Enter 2 amounts")
    case = {"loan_type": "Personal Loan"}
    assert "PIN code must be 6 digits" in qn.apply_answer(case, "perm_pin", "4110")[1]
    assert qn.apply_answer(case, "enquiries_1m", "dont know")[0]["enquiries_1m"] == "Do Not Know"


def test_names_never_reach_a_model(on):
    case, _, _ = walk("Home Loan", {"profile": "Salaried", "hl_purpose": "New Purchase", "employer": "Acme Pvt Ltd",
                                    "builder": "Sunrise Developers"})
    safe = qn.llm_safe_case(case)
    assert "name" not in safe and "employer" not in safe and "builder" not in safe and "mobile" not in safe
    assert safe["loan_amount"] == "20 lakh" and "perm_pin" in safe


def test_with_the_switch_off_the_old_flows_are_unchanged():
    assert not cflow.is_on()
    for loan in ("Personal Loan", "Business Loan", "Professional Loan", "Home Loan", "LAP"):
        keys = [q.key for q in qn.applicable({"loan_type": loan})]
        assert "perm_pin" not in keys and "name" in keys
    assert qn.next_question({"loan_type": "Personal Loan"}).key == "loan_amount"
