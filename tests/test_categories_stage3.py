"""Stage 3 of the new questionnaire (NEW_QUESTIONNAIRE_PROMPT.md): Working Capital, Car Loan A-D (replacing the car
flowchart intake: decision 3), Commercial Vehicle and Construction Equipment (common questions, then 3 for the type
and 2 for the loan type), from NEW_QUESTIONNAIRE_AUDIT.md sections 3.6-3.10. Every path is walked through the real
questionnaire code with the switch on."""
import re

import pytest

from app.core.config import get_settings
from app.rag import car_intake
from app.rag import categories as cats
from app.rag import category_flow as cflow
from app.rag import questionnaire as qn
from app.rag.eligibility import monthly_income
from tests.test_categories_stage2 import HEADING, walk


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setattr(get_settings(), "new_questionnaire", "on")


PATHS = [
    ("Working Capital", {"wc_facility": "Cash credit (CC)", "collateral": "Yes"}),
    ("Working Capital", {"wc_facility": "Bank guarantee (BG)", "collateral": "No", "existing_limits": "0"}),
    ("Car Loan", {"car_txn": cats.CAR_NEW, "profile": "Salaried"}),
    ("Car Loan", {"car_txn": cats.CAR_USED, "profile": "Self-Employed Business", "existing_hypo": "Financed",
                  "state_move": "Yes"}),
    ("Car Loan", {"car_txn": cats.CAR_REFI, "profile": "Salaried", "existing_hypo": "Free", "prior_loan": "Yes"}),
    ("Car Loan", {"car_txn": cats.CAR_BT, "profile": "Self-Employed Professional", "topup_amount": "2 lakh",
                  "bt_closure": "4 lakh"}),
] + [("Commercial Vehicle", {"veh_type": t, "cv_request": cats.CV_REQ[i % 4]}) for i, t in enumerate(cats.CV_TYPES)] \
  + [("Construction Equipment", {"equipment": t, "ce_request": cats.CE_REQ[i % 4]}) for i, t in enumerate(cats.CE_TYPES)]


@pytest.mark.parametrize("loan,overrides", PATHS, ids=[f"{lt}-{i}" for i, (lt, _) in enumerate(PATHS)])
def test_every_path_runs_in_pdf_order_to_a_complete_case(on, loan, overrides):
    case, asked, heads = walk(loan, overrides)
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
    assert monthly_income(case)[0] or case["loan_type"] == "Construction Equipment" and case.get("net_profit")


def test_car_cases_are_filed_under_the_lender_products(on):
    for txn, product in ((cats.CAR_NEW, "New Car"), (cats.CAR_USED, "Used Car"), (cats.CAR_REFI, "Used Car"),
                         (cats.CAR_BT, "Used Car")):
        case, _, _ = walk("Car Loan", {"car_txn": txn, "profile": "Salaried"})
        assert case["loan_type"] == product
    assert qn.prune_case({"loan_type": "Car Loan"})["loan_type"] == "Car Loan"     # until the request is known


def test_car_new_follows_the_pdf_and_reads_self_employed_income(on):
    case, asked, heads = walk("Car Loan", {"car_txn": cats.CAR_NEW, "profile": "Self-Employed Business",
                                           "itr_income": "9 lakh"})
    assert {"exshowroom", "reg_cost", "insurance_premium", "accessories", "onroad", "booking_advance", "loan_covers",
            "delivery_date", "payment_due", "constitution"} <= set(asked)
    assert not {"employer", "net_salary", "salary_mode"} & set(asked)
    assert case["income_amt"] == "75000"                                          # 9 lakh a year ÷ 12
    assert "A. New car · 4 of 15 · Income" in heads and "A. New car · 15 of 15 · Delivery" in heads


def test_car_balance_transfer_amount_is_the_closure_plus_the_top_up(on):
    case, asked, _ = walk("Car Loan", {"car_txn": cats.CAR_BT, "profile": "Salaried", "bt_closure": "4 lakh",
                                       "topup_amount": "1.5 lakh"})
    assert "loan_amount" not in asked and case["loan_amount"] == "550000"
    case, err = qn.apply_answer(case, "car_txn", cats.CAR_REFI)                   # the request changes
    assert err is None and "loan_amount" not in case and "loan_amount" in qn.unanswered(case)


def test_a_saved_flowchart_car_case_continues_on_the_pdf_sections(on):
    case = qn.prune_case({"loan_type": "Used Car", "car_txn": "Refinance / top-up", "car_make": "Maruti",
                          "valuation": "4 lakh", "res_address": "old flowchart answer"})
    assert case["car_txn"] == cats.CAR_REFI and case["loan_type"] == "Used Car"
    assert case["car_make"] == "Maruti" and "res_address" not in case           # the flowchart's own steps are gone
    assert "car_make" not in qn.unanswered(case) and "rc_owner" in qn.unanswered(case)
    assert qn.next_payload(case)["check"] is None                                # no flowchart consistency check


def test_car_missing_items_are_asked_last(on):
    _, asked, _ = walk("Car Loan", {"car_txn": cats.CAR_NEW, "profile": "Salaried", "missing_owner": "Customer"})
    assert asked[-2:] == ["missing_owner", "missing_due"]
    _, asked, _ = walk("Car Loan", {"car_txn": cats.CAR_NEW, "profile": "Salaried", "missing_owner": "None"})
    assert asked[-1] == "missing_owner"


def test_working_capital_facility_and_limit(on):
    case, asked, _ = walk("Working Capital", {"wc_facility": "Overdraft (OD)", "loan_amount": "50 lakh",
                                              "collateral": "No", "existing_limits": "0"})
    assert case["facility"] == "Overdraft (OD)" and case["wc_limit"] == "50 lakh"
    assert {"age", "pin"} <= set(asked) and asked.index("age") > asked.index("collateral")   # checking points
    assert not {"collateral_pin", "collateral_value", "existing_outstanding"} & set(asked)
    case, _, _ = walk("Working Capital", {"wc_facility": "Letter of credit (LC)", "collateral": "No"})
    assert "facility" not in case                                                # no TL / CC / OD to match on


@pytest.mark.parametrize("request_,cost_key,value", [
    (cats.CV_REQ[0], "onroad", "18 lakh"), (cats.CV_REQ[1], "seller_price", "9 lakh"),
    (cats.CV_REQ[2], "valuation", "7 lakh")])
def test_commercial_vehicle_cost_follows_the_loan_type(on, request_, cost_key, value):
    case, asked, _ = walk("Commercial Vehicle", {"veh_type": cats.CV_TYPES[0], "cv_request": request_,
                                                 cost_key: value})
    assert case["veh_cost"] == {"18 lakh": "1800000", "9 lakh": "900000", "7 lakh": "700000"}[value]
    assert case["veh_cond"] == ("New" if request_ == cats.CV_REQ[0] else "Used")


def test_each_vehicle_and_equipment_type_asks_its_own_three_questions(on):
    _, tanker, heads = walk("Commercial Vehicle", {"veh_type": "Tanker", "cv_request": cats.CV_REQ[0]})
    assert {"tank_builder", "cargo_approvals"} <= set(tanker) and "bus_use" not in tanker
    assert any(h.startswith("Tanker · 3 of 3 · ") for h in heads)
    _, crane, _ = walk("Construction Equipment", {"equipment": "Crane", "ce_request": cats.CE_REQ[3]})
    assert {"hirer", "refi_lender", "bt_closure"} <= set(crane) and "raw_material" not in crane


def test_construction_equipment_cost_and_condition(on):
    case, _, _ = walk("Construction Equipment", {"equipment": cats.CE_TYPES[0], "ce_request": cats.CE_REQ[0],
                                                 "invoice_amt": "42 lakh"})
    assert case["equip_cost"] == "4200000" and case["equip_cond"] == "New"
    assert case["business_years"]                                                # PDF Q4: years as a contractor


def test_with_the_switch_off_the_car_flowchart_and_old_flows_are_unchanged():
    assert not cflow.is_on()
    keys = [q.key for q in qn.applicable({"loan_type": "Car Loan"})]
    assert keys == ["loan_type"] + [q.key for q in car_intake.applicable({"loan_type": "Car Loan"})]
    new_keys = {"wc_facility", "cv_request", "ce_request", "op_base_pin", "site_pin"}
    for loan in ("Working Capital", "Commercial Vehicle", "Construction Equipment"):
        case = {"loan_type": loan}
        assert not new_keys & {q.key for q in qn.applicable(case)}
        assert (qn.next_payload(case)["question"].get("checkpoint") or {}).get("id") != "customer-1"


def test_working_capital_eligibility_reads_the_two_year_turnover(on, monkeypatch):
    from app.rag import checklist as cl
    from app.rag.eligibility import indicative_eligibility
    from app.rag.policies import Program
    monkeypatch.setattr(get_settings(), "loan_checklist", "on")
    case, _, _ = walk("Working Capital", {"wc_facility": "Cash credit (CC)", "collateral": "No",
                                          "turnover_2y": "2 cr / 2.5 cr"})
    assert indicative_eligibility(case)["indicative_max_loan"] == 2.5e7 * 0.20       # 20% of the latest year
    res = cl.evaluate_checklist(case, Program(id="x", name="x", loan_type="Working Capital"))
    assert next(r for r in res if r.id == 7).result != cl.NEEDS_DETAIL
