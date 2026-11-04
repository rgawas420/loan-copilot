from app.rag.case_flags import foir_with_loan, red_flags
from app.rag.questionnaire import (NeedsConfirm, applicable, apply_answer, enough_info, find_question, kind_of,
                                   llm_safe_case, next_payload, next_question, prune_case, validate)
from app.rag.eligibility import indicative_eligibility, num, num_list

READY_PL = {"loan_type": "Personal Loan", "loan_amount": "5 lakh", "age": "30", "profile": "Salaried", "cibil": "750",
            "overdue": "No", "settled": "No", "existing_emi": "0", "pin": "411001", "net_salary": "80000",
            "employer": "Acme", "current_job_years": "3", "salary_mode": "Bank Transfer"}


def keys(case):
    return [q.key for q in applicable(case)]


def test_first_question_is_loan_type():
    assert next_question({}).key == "loan_type"


def test_conditional_logic_home_loan_salaried():
    k = keys({"loan_type": "Home Loan", "profile": "Salaried"})
    assert "employer" in k and "itr_income" not in k and "hl_purpose" in k


def test_used_car_has_the_car_intake_not_home_loan_questions():
    k = keys({"loan_type": "Car Loan", "car_txn": "Used car purchase"})
    assert "car_make" in k and "mfg_year" in k and "hl_purpose" not in k


def test_salary_bank_is_a_name_not_an_amount():
    assert apply_answer({"loan_type": "Home Loan", "profile": "Salaried"}, "salary_bank", "HDFC Bank")[1] is None


def test_bt_module_loads_only_for_bt_purpose():
    assert "bt_lender" not in keys({"loan_type": "Home Loan", "hl_purpose": "New Purchase"})
    assert "bt_lender" in keys({"loan_type": "Home Loan", "hl_purpose": "BT + Top-up"})


def test_gst_turnover_only_when_gst_registered():
    base = {"loan_type": "Home Loan", "profile": "Self-Employed Business"}
    assert "gst_turnover_12m" not in keys({**base, "gst_registered": "No"})
    assert "gst_turnover_12m" in keys({**base, "gst_registered": "Yes"})


def test_prune_drops_stale_answers_and_unknown_keys():
    c = prune_case({"loan_type": "Personal Loan", "hl_purpose": "New Purchase", "employer": "X", "evil": "1"})
    assert "hl_purpose" not in c and "evil" not in c and c["employer"] == "X"


def test_enough_info_gate():
    assert not enough_info({"loan_type": "Personal Loan"})[0]
    assert enough_info(READY_PL)[0]
    assert not enough_info({**READY_PL, "overdue": ""})[0]


def test_lender_matching_questions_are_asked_first():
    q = next_question({"loan_type": "Personal Loan", "loan_amount": "5 lakh"})
    assert q.key == "pin"                     # name / mobile are asked after what lenders are matched on
    assert next_question(READY_PL).key not in ("pin", "age", "cibil")


def test_no_question_can_be_skipped():
    for key in ("name", "mobile", "cibil", "designation"):
        c, err = apply_answer({"loan_type": "Personal Loan"}, key, skip=True)
        assert err and "cannot be skipped" in err and "_skipped" not in c
    assert apply_answer({"loan_type": "Personal Loan"}, "name", "")[1].startswith("This question is required")


def test_every_applicable_question_is_required_before_matching():
    p = next_payload(prune_case(READY_PL))
    assert not p["ready"] and "name" in p["missing"] and "designation" in p["missing"]
    assert p["question"]["required"] and p["question"]["required_note"] == "Required for the case"
    assert next_payload({"loan_type": "Personal Loan"})["question"]["required_note"] == "Needed to match lenders"
    full = {**READY_PL, "name": "Ravi", "mobile": "9876543210", "urgency": "Normal", "office_pin": "411002",
            "designation": "Manager", "gross_salary": "95000", "salary_bank": "HDFC", "total_exp_years": "6",
            "existing_pl": "No"}
    assert next_payload(prune_case(full))["ready"] and next_question(full) is None
    assert not next_payload(prune_case({**full, "existing_pl": "Yes"}))["ready"]     # unlocks pl_outstanding
    assert enough_info(READY_PL)[0]           # the recommendation engine's own gate is unchanged


def test_skips_saved_by_older_versions_are_asked_again():
    c = prune_case({**READY_PL, "_skipped": ["name"]})
    assert "_skipped" not in c and "name" in next_payload(c)["missing"]


def test_unusual_answers_are_asked_back_and_stored_when_confirmed():
    pl = {"loan_type": "Personal Loan"}
    _, err = apply_answer(pl, "loan_amount", "55555500")
    assert isinstance(err, NeedsConfirm) and "5.56 crore" in err and "looks high for a Personal Loan" in err
    c, err = apply_answer(pl, "loan_amount", "55555500", confirm=True)
    assert err is None and c["loan_amount"] == "55555500"
    assert apply_answer(pl, "loan_amount", "5 lakh")[1] is None
    assert isinstance(apply_answer({"loan_type": "Home Loan"}, "loan_amount", "50000")[1], NeedsConfirm)
    sal = {"loan_type": "Personal Loan", "profile": "Salaried", "gross_salary": "80000"}
    assert isinstance(apply_answer(sal, "net_salary", "90000")[1], NeedsConfirm)          # net above gross
    assert isinstance(apply_answer(sal, "net_salary", "50 lakh")[1], NeedsConfirm)        # yearly, not monthly
    assert isinstance(apply_answer({**sal, "net_salary": "60000"}, "existing_emi", "60000")[1], NeedsConfirm)
    assert apply_answer({**sal, "net_salary": "60000"}, "existing_emi", "20000")[1] is None


def test_impossible_work_years_are_refused():
    c = {"loan_type": "Personal Loan", "profile": "Salaried", "age": "25"}
    err = apply_answer(c, "current_job_years", "20")[1]
    assert err and not isinstance(err, NeedsConfirm) and "aged 25" in err
    err = apply_answer({**c, "current_job_years": "5"}, "total_exp_years", "3")[1]
    assert err and "cannot be less than" in err
    assert apply_answer({**c, "current_job_years": "2"}, "total_exp_years", "4")[1] is None


def test_typed_answers_match_the_options():
    hl = {"loan_type": "Personal Loan"}
    assert apply_answer(hl, "salary_mode", "neft")[0]["salary_mode"] == "Bank Transfer"
    assert apply_answer(hl, "overdue", "nahi")[0]["overdue"] == "No"
    assert apply_answer(hl, "overdue", "y")[0]["overdue"] == "Yes"
    assert apply_answer(hl, "overdue", "not sure")[0]["overdue"] == "Do Not Know"
    assert apply_answer({}, "loan_type", "PL")[0]["loan_type"] == "Personal Loan"
    assert apply_answer(hl, "profile", "salaried")[0]["profile"] == "Salaried"
    err = apply_answer(hl, "profile", "self employed")[1]                     # professional or business?
    assert err.startswith("Choose one of: Salaried, Self-Employed Professional")
    assert apply_answer(hl, "urgency", "immediate")[0]["urgency"] == "Immediate"


def test_red_flags_and_foir_with_the_new_loan():
    case = {**READY_PL, "loan_amount": "20 lakh", "existing_emi": "30000", "salary_mode": "Cash", "cibil": "680",
            "age": "57", "current_job_years": "0.5"}
    e = indicative_eligibility(case)
    f = foir_with_loan(case, e)
    assert f["new_emi"] > 40000 and f["foir"] > 0.9
    flags = " | ".join(red_flags(case, e))
    for part in ("FOIR with this loan", "more than the indicative eligibility", "paid in cash", "CIBIL 680",
                 "end of an assumed 5-year tenure would be 62", "0.5 years in the current job"):
        assert part in flags, part
    assert red_flags(READY_PL, indicative_eligibility(READY_PL)) == []


def test_not_suitable_programs_carry_their_failed_rules():
    from app.rag.workflow import not_suitable
    res = {"comparison": [
        {"lender": "A", "program": "P1", "status": "Strong Match", "checks": []},
        {"lender": "B", "program": "P2", "status": "Not Suitable",
         "checks": [{"criterion": "CIBIL", "detail": "680 < 725", "result": "fail"},
                    {"criterion": "Age", "detail": "ok", "result": "pass"}]}]}
    assert not_suitable(res) == [{"lender": "B", "program": "P2", "reasons": ["CIBIL: 680 < 725"]}]


def test_answer_validation():
    case = {"loan_type": "Home Loan"}
    assert apply_answer(case, "cibil", "950")[1]
    assert apply_answer(case, "cibil", "not checked")[0]["cibil"] == "Not Checked"
    assert apply_answer(case, "pin", "12345")[1]
    assert apply_answer(case, "mobile", "+91 98765 43210")[0]["mobile"] == "9876543210"
    assert apply_answer(case, "age", "15")[1]
    assert apply_answer(case, "loan_amount", "abc")[1]
    assert apply_answer(case, "loan_type", "home loan")[0]["loan_type"] == "Home Loan"
    assert apply_answer(case, "profile", "Retired")[1]
    assert apply_answer(case, "hl_purpose", "Resale")[0]["hl_purpose"] == "Resale"


def test_kinds():
    c = {"loan_type": "Working Capital"}
    assert kind_of(find_question(c, "turnover_3y")) == "money_list"
    assert kind_of(find_question(c, "biz_pin")) == "pin"
    assert kind_of(find_question({}, "existing_emi")) == "money"
    assert validate(find_question(c, "turnover_3y"), "40 lakh / 45 lakh")[1] is None


def test_llm_safe_case_removes_personal_and_unknown_fields():
    c = {"name": "A", "mobile": "9", "prop_owner": "B", "employer": "C", "coapplicant": "D", "cibil": "750",
         "injected": "x", "_skipped": ["name"]}
    assert llm_safe_case(c) == {"cibil": "750"}


def test_num_parser():
    assert num("12.5 lakh") == 1_250_000 and num("1.2 cr") == 12_000_000 and num("₹ 1,30,000") == 130000
    assert num("45k") == 45_000 and num("12 LPA") == 1_200_000 and num("3 lacs") == 300_000
    assert num("Rs. 5,00,000") == 500_000 and num("5 credit") == 5 and num("nothing") is None
    assert num_list("40L / 45L / 50L") == [4e6, 4.5e6, 5e6] and num_list("1,30,000") == [130000]


def test_eligibility_reduces_with_existing_emi():
    base = {"loan_type": "Home Loan", "profile": "Salaried", "net_salary": "100000", "loan_amount": "50 lakh"}
    a = indicative_eligibility({**base, "existing_emi": "0"})["indicative_max_loan"]
    b = indicative_eligibility({**base, "existing_emi": "30000"})["indicative_max_loan"]
    assert a > b > 0


def test_eligibility_uses_the_right_income_field_per_loan_type():
    cases = [
        {"loan_type": "New Car", "profile": "Salaried", "income_amt": "1 lakh"},
        {"loan_type": "Working Capital", "profile": "Self-Employed Business", "turnover_3y": "2 cr / 2.5 cr"},
        {"loan_type": "LRD", "profile": "Self-Employed Business", "monthly_rent": "3 lakh"},
        {"loan_type": "Commercial Vehicle", "profile": "Self-Employed Business", "biz_income": "80k"},
        {"loan_type": "Education Loan", "profile": "Salaried", "coapp_income": "12 lakh"},
        {"loan_type": "Business Loan", "profile": "Self-Employed Business", "net_profit": "18 lakh"},
    ]
    for c in cases:
        e = indicative_eligibility({**c, "loan_amount": "10 lakh"})
        assert e["indicative_max_loan"] and e["indicative_max_loan"] > 0, c["loan_type"]
    assert indicative_eligibility({"loan_type": "Working Capital", "turnover_3y": "2 cr / 2.5 cr"})["indicative_max_loan"] == 5_000_000


def test_eligibility_is_none_not_zero_when_income_missing():
    e = indicative_eligibility({"loan_type": "Machinery Loan", "profile": "Self-Employed Business", "loan_amount": "10 lakh"})
    assert e["indicative_max_loan"] is None and e["covers_request"] is None and "not computed" in e["note"]
    assert indicative_eligibility({"loan_type": "Construction Finance"})["method"].startswith("not computed")


def test_annual_income_is_converted_to_monthly():
    a = indicative_eligibility({"loan_type": "New Car", "income_amt": "12 lakh per annum"})["monthly_income_used"]
    assert a == 100_000
