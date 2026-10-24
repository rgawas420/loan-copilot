"""Car Loan customer intake (app/rag/car_intake.py), as the questionnaire runs it."""
from datetime import date, timedelta

from app.rag import car_intake as ci
from app.rag.eligibility import indicative_eligibility
from app.rag.questionnaire import (CASE_LOAN_TYPES, apply_answer, enough_info, llm_safe_case, next_payload,
                                   next_question, prune_case)

BASE = {"name": "Ravi", "mobile": "9876543210", "city": "Pune", "pin": "411001", "res_address": "Flat 2, Kothrud",
        "perm_address_diff": "No", "years_at_address": "4", "age": "32", "applicant_type": "Individual",
        "loan_amount": "8 lakh", "tenure_months": "5 years", "affordable_emi": "20000", "down_payment": "2 lakh",
        "down_payment_source": "Savings", "existing_emi": "0", "car_make": "Maruti", "car_model": "Brezza ZXi",
        "cibil": "770", "bureau_report": "CIBIL, Oct 2026", "active_loans": "none", "overdue": "No", "settled": "No",
        "restructured": "No", "bounces_6m": "No", "rejections_enquiries": "No", "bureau_consent": "Yes",
        "doc_kyc": "Available", "kyc_match": "Yes", "doc_income": "slips and statements", "answers_conflict": "No",
        "missing_owner": "Customer", "missing_due": "05-11-2030", "exceptions_reviewed": "Yes"}
SALARIED = {"profile": "Salaried", "employer": "Infosys", "designation": "Engineer", "joining_date": "03/2021",
            "employment_type": "Permanent", "gross_salary": "1.1 lakh", "net_salary": "90000",
            "salary_fixed_variable": "all fixed", "salary_bank": "HDFC", "salary_regular": "Yes",
            "salary_docs": "Available", "job_change": "No"}
NIP = {"profile": "Self-Employed Business", "business_nature": "Kirana shop", "business_city": "Pune",
       "constitution": "Proprietorship", "business_years": "6", "ownership_share": "100", "income_amt": "70000",
       "turnover_3y": "30 lakh / 34 lakh", "profit_3y": "7 lakh / 8 lakh", "turnover_ytd": "20 lakh",
       "has_current_account": "No", "registrations": "GST", "files_itr": "No", "nip_evidence": "bank statements",
       "receipts_mix": "half cash", "income_basis": "UPI credits", "activity_evidence": "GST returns"}
RENTED = {"residence_type": "Rented", "rent_agreement": "Yes", "rent_agreement_dates": "2025-2026",
          "rent_proof": "Available", "guarantor": "No"}
OWNED = {"residence_type": "Owned / family-owned", "property_owner": "Customer", "owner_name": "Ravi",
         "prop_in_city": "Yes", "address_docs": "electricity bill"}
NEW = {"car_txn": "New car purchase", "fuel_type": "Petrol", "exshowroom": "9 lakh", "onroad": "10 lakh",
       "dealer": "ABC Motors", "quotation": "Yes", "quotation_expiry": "30-11-2030",
       "vehicle_use": "Personal / private (white plate)", "private_only": "Yes", "attached_operation": "No",
       "doc_quote": "Available"}
USED_COMMERCIAL = {"car_txn": "Used car purchase", "mfg_year": "2021", "reg_date": "15-04-2021", "car_price": "6 lakh",
                   "valuation": "5.8 lakh", "seller_type": "Individual", "owner_no": "1", "km_run": "42000",
                   "car_condition": "Good", "existing_hypo": "Free", "car_issues": "No", "loan_amount": "4.5 lakh",
                   "vehicle_use": "Commercial (yellow plate)", "operation_model": "Self-driven", "fleet_total": "2",
                   "fleet_financed": "1", "attachment_agreement": "Yes", "permit_status": "valid",
                   "expected_revenue": "45000", "revenue_basis": "other car", "doc_used_car": "Available",
                   "doc_commercial": "Available"}
REFI = {"car_txn": "Refinance / top-up", "reg_date": "03-2022", "valuation": "5 lakh", "refi_lender": "HDFC Bank",
        "refi_outstanding": "3 lakh", "refi_outstanding_date": date.today().strftime("%d-%m-%Y"),
        "refi_orig_amount": "6 lakh", "refi_orig_tenure": "60", "refi_emi": "12500", "refi_disb_date": "20-03-2022",
        "refi_emis_paid": "54", "refi_delays": "No", "doc_refi": "Available", "topup_amount": "1 lakh",
        "topup_purpose": "renovation", "loan_amount": "4 lakh", "down_payment": "0",
        "down_payment_source": "Not applicable (refinance)", "vehicle_use": "Personal / private (white plate)",
        "private_only": "Yes", "attached_operation": "No"}


def run(answers, skip=()):
    """Answer the intake question by question, in the order it asks; return (case, keys asked)."""
    case, err = apply_answer({}, "loan_type", "Car Loan")
    assert err is None
    asked = []
    while (q := next_question(case)) is not None:
        asked.append(q.key)
        assert len(asked) < 200
        case, err = apply_answer(case, q.key, skip=True) if q.key in skip else apply_answer(case, q.key, answers[q.key])
        assert err is None, (q.key, err)
    return case, asked


def test_car_loan_is_one_choice_in_the_case_questionnaire():
    assert "Car Loan" in CASE_LOAN_TYPES and "New Car" not in CASE_LOAN_TYPES and "Used Car" not in CASE_LOAN_TYPES


def test_questions_follow_the_flowchart_order():
    case, asked = run({**BASE, **SALARIED, **RENTED, **NEW})
    first = lambda k: asked.index(k)
    assert asked[:4] == ["name", "mobile", "city", "pin"]
    assert first("existing_emi") < first("car_txn") < first("onroad") < first("profile") < first("net_salary") \
        < first("residence_type") < first("private_only") < first("cibil") < first("doc_kyc") < first("answers_conflict")
    assert "mfg_year" not in asked and "refi_lender" not in asked and "files_itr" not in asked


def test_requirement_sets_the_product_the_policies_use():
    assert run({**BASE, **SALARIED, **RENTED, **NEW})[0]["loan_type"] == "New Car"
    assert run({**BASE, **NIP, **OWNED, **USED_COMMERCIAL})[0]["loan_type"] == "Used Car"
    assert run({**BASE, **SALARIED, **OWNED, **REFI})[0]["loan_type"] == "Used Car"
    assert prune_case({"loan_type": "Car Loan"})["loan_type"] == "Car Loan"


def test_complete_case_is_ready_for_lender_matching():
    case, _ = run({**BASE, **SALARIED, **RENTED, **NEW})
    ok, msg = enough_info(case)
    assert ok and "ready for lender matching" in msg
    p = next_payload(case)
    assert p["ready"] and p["check"]["status"] == "ready" and p["question"] is None
    assert float(case["current_job_years"]) > 4          # from the joining date, for the rules engine


def test_self_employed_branches_on_itr():
    _, asked = run({**BASE, **NIP, **OWNED, **USED_COMMERCIAL})
    assert {"nip_evidence", "receipts_mix", "income_basis", "activity_evidence"} <= set(asked)
    assert "itr_years" not in asked and "employer" not in asked
    _, asked = run({**BASE, **NIP, "files_itr": "Yes", "itr_years": "FY24, FY25", "itr_income": "9 lakh",
                    "net_profit": "8 lakh", "itr_docs": "Available", **OWNED, **USED_COMMERCIAL})
    assert {"itr_years", "itr_income", "itr_docs"} <= set(asked) and "nip_evidence" not in asked


def test_branch_questions_per_residence_and_use():
    _, asked = run({**BASE, **SALARIED, **RENTED, **NEW})
    assert "rent_agreement" in asked and "property_owner" not in asked and "operation_model" not in asked
    _, asked = run({**BASE, **NIP, **OWNED, **USED_COMMERCIAL})
    assert "property_owner" in asked and "rent_agreement" not in asked and "fleet_total" in asked


def test_skipped_questions_are_open_items_that_still_allow_matching():
    case, asked = run({**BASE, **SALARIED, **RENTED, **NEW}, skip=("restructured",))
    assert {"missing_owner", "missing_due"} <= set(asked)
    p = next_payload(case)
    assert p["ready"] and p["check"]["status"] == "gaps" and "open item" in p["message"]
    assert p["check"]["skipped"] == ["Restructuring / guarantor default"] and p["check"]["owner"] == "Customer"
    assert "Ready to match, with open items" in p["check"]["note"]
    case, err = apply_answer(case, "restructured", "No")               # answered later: complete, no owner question
    assert err is None and next_payload(case)["check"]["status"] == "ready" and "missing_owner" not in case


def test_owner_and_date_must_be_recorded_before_matching_with_gaps():
    case, _ = run({**BASE, **SALARIED, **RENTED, **NEW}, skip=("restructured",))
    case = prune_case({k: v for k, v in case.items() if k != "missing_due"})
    assert not enough_info(case)[0] and next_question(case).key == "missing_due"
    assert next_payload(case)["question"]["required_note"] == "Needed to complete the case"


def test_required_questions_cannot_be_skipped():
    case = prune_case({"loan_type": "Car Loan", **{k: BASE[k] for k in ("name", "mobile")}})
    for key in ("pin", "loan_amount", "existing_emi", "bureau_consent"):
        assert "cannot be skipped" in apply_answer(case, key, skip=True)[1]
    assert apply_answer(case, "city", skip=True)[1] is None
    car = prune_case({**case, "car_txn": "New car purchase", "vehicle_use": ci.PERSONAL})
    for key in ("car_make", "car_model", "attached_operation"):
        assert "cannot be skipped" in apply_answer(car, key, skip=True)[1]
    assert next_payload(car)["question"]["required_note"] == "Needed to match lenders"


def test_documents_to_follow_need_an_owner_and_date_but_do_not_block():
    case, asked = run({**BASE, **SALARIED, **RENTED, **NEW, "rent_proof": "Will provide later"})
    assert {"missing_owner", "missing_due"} <= set(asked)
    c = next_payload(case)["check"]
    assert c["status"] == "ready" and c["pending_documents"] == ["Rent proof & utility bill"]


def test_conflict_with_documents_is_not_complete():
    case, _ = run({**BASE, **SALARIED, **RENTED, **NEW, "answers_conflict": "Yes", "conflict_detail": "salary differs"})
    c = next_payload(case)["check"]
    assert c["status"] == "not_complete" and c["conflict"] == "salary differs"


def test_exceptions_must_be_reviewed():
    answers = {**BASE, **SALARIED, **RENTED, **NEW, "loan_amount": "12 lakh", "down_payment": "0"}
    case, asked = run({**answers, "exceptions_reviewed": "No"})
    c = next_payload(case)["check"]
    assert "exceptions_reviewed" in asked and c["status"] == "not_complete"
    assert any("more than the on-road price" in e for e in c["exceptions"])
    case, err = apply_answer(case, "exceptions_reviewed", "Yes")
    assert err is None and enough_info(case)[0]


def test_consistency_checks():
    e = ci.exceptions({"loan_type": "Used Car", "car_txn": "Used car purchase", "loan_amount": "7 lakh",
                       "car_price": "6 lakh", "valuation": "5 lakh", "mfg_year": "2022", "reg_date": "01-01-2021"})
    assert any("purchase price" in x for x in e) and any("valuation" in x for x in e) and any("before the manufacturing" in x for x in e)
    old = (date.today() - timedelta(days=90)).strftime("%d-%m-%Y")
    e = ci.exceptions({"car_txn": "Refinance / top-up", "loan_amount": "2 lakh", "refi_outstanding": "3 lakh",
                       "valuation": "2.5 lakh", "refi_outstanding_date": old})
    assert any("does not cover" in x for x in e) and any("more than the car's valuation" in x for x in e) \
        and any("foreclosure letter" in x for x in e)
    e = ci.exceptions({"car_txn": "New car purchase", "loan_amount": "10 lakh", "tenure_months": "36",
                       "affordable_emi": "10000", "vehicle_use": ci.PERSONAL, "attached_operation": "Yes"})
    assert any("can afford" in x for x in e) and any("used commercially" in x for x in e)


def test_answers_feed_eligibility_and_stay_private():
    case, _ = run({**BASE, **SALARIED, **RENTED, **NEW})
    e = indicative_eligibility(case)
    assert e["income_field"] == "net_salary" and e["monthly_income_used"] == 90000 and e["covers_request"]
    safe = llm_safe_case(case)
    assert not {"name", "mobile", "res_address", "dealer", "employer", "missing_owner"} & safe.keys()
    assert safe["car_txn"] == "New car purchase" and safe["onroad"] == "10 lakh"


def test_changing_the_requirement_asks_it_again():
    case, _ = run({**BASE, **SALARIED, **RENTED, **NEW})
    case = prune_case({k: v for k, v in case.items() if k != "car_txn"})
    assert case["loan_type"] == "Car Loan" and next_question(case).key == "car_txn" and "onroad" not in case


def test_saved_cases_from_the_old_car_questions_keep_their_answers():
    case = prune_case({"loan_type": "Used Car", "valuation": "5 lakh", "cibil": "760"})
    assert case["car_txn"] == "Used car purchase" and case["valuation"] == "5 lakh"


def test_dates_and_tenure():
    assert ci.normalise_date("15/03/2026") == "15-03-2026" and ci.normalise_date("March 2022") == "03-2022"
    assert ci.normalise_date("31/02/2026") is None and ci.months("5 years") == 60 and ci.months("48") == 48
    case = prune_case({"loan_type": "Car Loan"})
    assert "1-120" in apply_answer(case, "tenure_months", "200")[1]
