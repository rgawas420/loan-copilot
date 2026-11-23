"""Stage 3 of the 21-point loan checklist: the New Chat question flow built on the checkpoints
(app/rag/checklist_flow.py) behind LOAN_CHECKLIST=on, "Do Not Know" on number questions, the details typed in chat
(case memory) and the case sheet. Every loan type x profile is walked through the real questionnaire code."""
import pytest

from app.core.config import get_settings
from app.rag import car_intake, case_flags, case_memory, case_sheet
from app.rag import checklist_flow as cf
from app.rag import questionnaire as qn
from app.rag import rules
from app.rag.policies import Program, programs_for
from app.services.loan_cases import LoanCase
from tests.test_checklist_rules import NEW_FIELDS

PROFILES = ["Salaried", "Self-Employed Professional", "Self-Employed Business"]
COMBOS = [(lt, p) for lt in qn.CASE_LOAN_TYPES for p in PROFILES]
PREFER = ["New Purchase", "Resale", "Ready Possession", "Flat", "Residential", "Self-occupied", "Residence",
          "Term loan (TL)", "ITR", "Listed company", "Proprietorship", "Bank Transfer", "Yes", "No", "Purchase",
          "Normal", "NA", "Available", "Individual", "New Car", "Commercial/Industrial Purchase"]
VALUES = {"money": ["4500000", "150000", "50000"], "money_dk": ["0", "6000000"], "count_dk": ["0"], "months_long": ["240"],
          "money_list": ["1000000/1200000/1500000"], "pin": ["411001"], "mobile": ["9876500000"], "cibil": ["760"],
          "age": ["35"], "year": ["2018"], "years": ["5", "3"], "count": ["1", "0"], "percent": ["10"],
          "text": ["MBBS", "Pune"], "date": ["01-01-2020"], "months": ["60"]}


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setattr(get_settings(), "loan_checklist", "on")


def _pick(q, tried):
    if q.options:
        opts = [o for o in q.options if o not in tried]
        for p in PREFER:
            hit = next((o for o in opts if o.lower() == p.lower()), None)
            if hit:
                return hit
        return opts[0] if opts else None
    return next((v for v in VALUES.get(qn.kind_of(q), ["1", "Test"]) if v not in tried), None)


def walk(loan, profile, overrides=None):
    """Answer every question the flow asks; (case, keys asked in order, payloads)."""
    case, asked, payloads = {}, [], []
    for _ in range(160):
        q = qn.next_question(case)
        if q is None:
            break
        payloads.append(qn.question_payload(q, case))
        value = {"loan_type": loan, "profile": profile, **(overrides or {})}.get(q.key)
        tried, err = set(), "start"
        while err:
            v = value if value is not None and not tried else _pick(q, tried)
            assert v is not None, (loan, profile, q.key, err)
            tried.add(v)
            new, err = qn.apply_answer(case, q.key, v)
            if isinstance(err, qn.NeedsConfirm):
                new, err = qn.apply_answer(case, q.key, v, confirm=True)
        case = new
        asked.append(q.key)
    return case, asked, payloads


# ------------------------------------------------------------------ switch off: today's flow
@pytest.mark.parametrize("loan,profile", [("Home Loan", "Salaried"), ("Personal Loan", "Salaried"),
                                          ("Business Loan", "Self-Employed Business"), ("Car Loan", "Salaried")])
def test_with_the_switch_off_the_questions_are_todays(loan, profile):
    case, asked, payloads = walk(loan, profile)
    assert not set(asked) & (cf.NEW_KEYS - {q.key for q in qn.ALL_QUESTIONS} - car_intake.KEYS)
    assert "name" in asked and "mobile" in asked                       # today's flow still asks them
    assert all("checkpoint" not in p and "quick" not in p for p in payloads)
    assert qn.applicable(case) == qn._applicable_today(case)


# ------------------------------------------------------------------ switch on: the checkpoint flow
@pytest.mark.parametrize("loan,profile", COMBOS, ids=[f"{lt}-{p}" for lt, p in COMBOS])
def test_every_loan_type_and_profile_reaches_a_recommendation(on, loan, profile):
    case, asked, payloads = walk(loan, profile)
    is_car = car_intake.is_car(case)
    assert qn.unanswered(case) == [] and len(asked) == len(set(asked))
    if not is_car:     # the car intake's own readiness check judges these test answers (see the car test below)
        assert qn.intake_complete(case)[0], (loan, profile, qn.unanswered(case))
        assert not set(asked) & cf.DROPPED                              # nothing dropped is ever asked
    if not is_car:                                                      # in checkpoint order after the loan type
        nums = [cf.KEY_CHECKPOINT.get(k, 3) for k in asked[1:]]
        assert nums == sorted(nums), list(zip(asked, nums))
        assert all(p["checkpoint"] and p["checkpoint"]["heading"].startswith(f"{p['checkpoint']['id']} of 21 · ")
                   for p in payloads)
    else:                                                               # the car intake keeps its order
        tail = [k for k in asked if k in cf.CAR_ADDS]
        assert asked[-len(tail):] == tail and {"overdue_6m", "enquiries_6m", "card_dues"} <= set(tail)
    # the checkpoint questions that apply are asked
    must = {"overdue_6m", "enquiries_6m", "card_dues"}
    if not is_car:
        must |= {"tenure_months", "ownership_proof"}
        if profile == "Salaried":
            must |= {"salary_credits", "salary_mode"}
        if profile == "Self-Employed Business":
            must |= {"constitution", "income_method", "biz_pin"}
        if profile == "Self-Employed Professional":
            must |= {"qualification", "registration", "gross_receipts", "income_method"}
    if loan == "Personal Loan":
        must |= {"employer_category", "bt_app_loan", "bt_credit_card"}
    if loan in ("Home Loan", "LAP", "LRD", "Other"):
        must |= {"occupancy"}
    assert must <= set(asked), must - set(asked)
    assert "max_dpd_6m" not in asked                                     # 0 overdues: DPD is not asked
    if not is_car:
        assert case.get("bounces_6m") == "No"                            # worked out for the rules engine
    status = [m["status"] for m in rules.match(case)]
    assert all(s in ("Strong Match", "Possible - Credit Check Required", "Not Suitable") for s in status)


def test_the_salaried_home_loan_count_matches_the_audit(on):
    """Audit section 4: about 31. 28 today, 6 dropped (name, mobile, urgency, builder, designation, salary bank), 9
    added (the market value since 2026-11-23); the DPD question is not asked when there were no overdues."""
    _, asked, _ = walk("Home Loan", "Salaried")
    assert len(asked) == 31, asked


def test_a_home_loan_valuation_feeds_a_lower_of_ltv_rule(on):
    p = Program(id="T", name="T", loan_type="Home Loan", max_ltv=0.75, valuation_basis="lower_of")
    case = {"loan_type": "Home Loan", "loan_amount": "45 lakh", "agreement_value": "70 lakh"}
    ltv = lambda c: next(x for x in rules.evaluate(p, c, checkpoint_rules=True)["checks"] if x["criterion"] == "LTV")
    assert ltv({**case, "market_value": "Do Not Know"})["result"] == "unknown"
    assert ltv({**case, "market_value": "65 lakh"})["result"] == "pass"     # 45 of 65 lakh = 69%
    assert ltv({**case, "market_value": "55 lakh"})["result"] == "fail"     # 45 of 55 lakh = 82%
    q = cf.NEW_BY_KEY["market_value"]
    assert qn.validate(q, "pata nahi") == ("Do Not Know", None)
    hard, _ = qn._check(q, "0", {"loan_type": "Home Loan"})
    assert hard and "cannot be zero" in hard


def test_a_zero_monthly_income_is_asked_back():
    _, err = qn.apply_answer({"loan_type": "Home Loan", "profile": "Salaried"}, "gross_salary", "0")
    assert isinstance(err, qn.NeedsConfirm) and "no income" in err


@pytest.mark.parametrize("profile", PROFILES)
def test_the_car_intake_is_kept_and_only_gains_the_missing_checkpoint_questions(profile, monkeypatch):
    _, today, _ = walk("Car Loan", profile)
    monkeypatch.setattr(get_settings(), "loan_checklist", "on")
    case, asked, _ = walk("Car Loan", profile)
    added = [k for k in asked if k not in today]
    assert asked == today + added and set(added) <= set(cf.CAR_ADDS)  # today's order, the additions at the end
    assert {"overdue_6m", "enquiries_6m", "card_dues"} <= set(added)
    assert ("salary_credits" in added) == (profile == "Salaried")
    assert "name" in asked and "mobile" in asked                       # the car intake keeps its own questions
    assert "bounces_6m" in asked and case["bounces_6m"] == "Yes"         # its own answer, not worked out


@pytest.mark.parametrize("loan,profile", COMBOS, ids=[f"{lt}-{p}" for lt, p in COMBOS])
def test_the_same_answers_give_the_same_lender_results_as_todays_flow(loan, profile, monkeypatch):
    """Lender rules as they are today (the checklist's new rules removed): the checkpoint flow's case and today's
    flow's case, answered the same way, get the same status from every lender."""
    old_case, _, _ = walk(loan, profile)
    monkeypatch.setattr(get_settings(), "loan_checklist", "on")
    new_case, _, _ = walk(loan, profile)
    for p in programs_for(new_case.get("loan_type")):
        bare = Program(**{k: v for k, v in p.model_dump().items() if k not in NEW_FIELDS})
        old = rules.evaluate(bare, old_case, checkpoint_rules=False)["status"]
        new = rules.evaluate(bare, new_case, checkpoint_rules=False)["status"]
        assert old == new, (p.id, old, new)


# ------------------------------------------------------------------ Do Not Know and the new answer types
def test_do_not_know_on_number_questions(on):
    q = cf.NEW_BY_KEY["enquiries_6m"]
    for typed in ("Do Not Know", "do not know", "pata nahi", "don't know", "DK"):
        assert qn.validate(q, typed) == ("Do Not Know", None), typed
    assert qn.validate(q, "3") == ("3", None)
    assert qn.validate(q, "lots")[1]
    assert qn.validate(cf.NEW_BY_KEY["card_dues"], "8,000") == ("8,000", None)
    assert qn.validate(cf.NEW_BY_KEY["card_dues"], "nahi pata") == ("Do Not Know", None)
    payload = qn.question_payload(q, {"loan_type": "Home Loan"})
    assert payload["quick"] == ["Do Not Know"] and payload["placeholder"].endswith("Do Not Know")
    assert qn.question_payload(cf.NEW_BY_KEY["ownership_proof"], {"loan_type": "Home Loan"})["quick"] == []


def test_tenure_in_months_or_years(on):
    q = cf.NEW_BY_KEY["tenure_months"]
    assert qn.validate(q, "240") == ("240", None) and qn.validate(q, "20 years") == ("240", None)
    assert qn.validate(q, "500")[1] and qn.validate(q, "45 years")[1]


def test_dpd_is_asked_only_after_overdues_or_do_not_know(on):
    base = {"loan_type": "Home Loan", "profile": "Salaried"}
    keys = lambda c: [q.key for q in qn.applicable(c)]
    assert "max_dpd_6m" not in keys({**base, "overdue_6m": "0"})
    assert "max_dpd_6m" in keys({**base, "overdue_6m": "2"})
    assert "max_dpd_6m" in keys({**base, "overdue_6m": "Do Not Know"})
    pruned = qn.prune_case({**base, "overdue_6m": "0", "max_dpd_6m": "40"})        # changed to 0: DPD dropped
    assert "max_dpd_6m" not in pruned and pruned["bounces_6m"] == "No"
    assert qn.prune_case({**base, "overdue_6m": "1"})["bounces_6m"] == "Do Not Know"


def test_unusual_answers_are_asked_back(on):
    base = {"loan_type": "Home Loan", "profile": "Salaried"}
    _, err = qn.apply_answer(base, "enquiries_6m", "40")
    assert isinstance(err, qn.NeedsConfirm) and "unusually high" in err
    case, err = qn.apply_answer(base, "enquiries_6m", "40", confirm=True)
    assert err is None and case["enquiries_6m"] == "40"
    _, err = qn.apply_answer(base, "card_dues", "9 lakh")
    assert isinstance(err, qn.NeedsConfirm) and "MONTHLY" in err


def test_new_red_flags():
    flags = case_flags._checklist_flags({"profile": "Salaried", "overdue_6m": "2", "max_dpd_6m": "45",
                                         "enquiries_6m": "8", "salary_credits": "2"})
    assert len(flags) == 4 and "Highest DPD 45 days" in flags[1]
    dnk = case_flags._checklist_flags({"overdue_6m": "Do Not Know"})
    assert dnk == ["Credit report details for the last 6 months are not known: pull the bureau report before "
                   "logging the file."]


def test_the_wording_and_aliases_reach_lender_rules(on):
    """Option labels written for partners still meet the lender's words ("Term loan (TL)" is TL)."""
    p = Program(id="T", name="T", loan_type="Business Loan", facility_types=["TL"],
                assessment_methods=["Banking surrogate"], constitutions_allowed=["Private Limited"])
    case = {"loan_type": "Business Loan", "profile": "Self-Employed Business", "facility": "Term loan (TL)",
            "income_method": "Bank statement (banking surrogate)", "constitution": "Private Limited"}
    got = {c["criterion"]: c["result"] for c in rules.evaluate(p, case, checkpoint_rules=True)["checks"]}
    assert got["Facility type"] == got["Assessment method"] == got["Constitution"] == "pass"


def test_the_enquiries_3m_rule_reads_a_6_month_count():
    p = Program(id="T", name="T", loan_type="Business Loan", max_enquiries_3m=4)
    check = lambda c: next(x for x in rules.evaluate(p, c)["checks"] if x["criterion"] == "Enquiries in 3 months")
    assert check({"enquiries_6m": "3"})["result"] == "pass"
    assert check({"enquiries_6m": "6"})["result"] == "unknown"           # can't tell how many were in 3 months
    assert check({"enquiries_6m": "Do Not Know"})["result"] == "unknown"
    assert check({"enquiries_3m": "6"})["result"] == "fail"              # today's answer is unchanged


# ------------------------------------------------------------------ details typed in chat
@pytest.mark.parametrize("text,expected", [
    ("Customer's salary comes in cash", {"salary_mode": "Cash"}),
    ("salary NEFT se aati hai", {"salary_mode": "Bank Transfer"}),
    ("It is a partnership firm", {"constitution": "Partnership"}),
    ("The company is a pvt ltd", {"constitution": "Private Limited"}),
    ("The property is rented", {"occupancy": "Rented"}),
    ("ghar kiraye pe diya hai", {"occupancy": "Rented"}),
    ("He needs an OD limit of 20 lakh", {"facility": "Overdraft (OD)"}),
    ("works in a listed company", {"employer_category": "Listed company"}),
    ("sarkari naukri hai", {"employer_category": "Government / PSU"}),
    ("wants to transfer his credit card balance", {"bt_credit_card": "Yes"}),
    ("has a loan app loan to transfer", {"bt_app_loan": "Yes"}),
    ("6 months of salary credits", {"salary_credits": "6"}),
    ("2 enquiries in the last 6 months", {"enquiries_6m": "2"}),
    ("no bounces in last six months", {"overdue_6m": "0"}),
    ("1 EMI bounce and DPD 15 in the last 6 months", {"overdue_6m": "1", "max_dpd_6m": "15"}),
    ("credit card payments of 8000 a month", {"card_dues": "₹8,000"}),
    ("no ownership proof for the shop", {"ownership_proof": "None"}),
])
def test_details_typed_in_chat_are_read(on, text, expected):
    facts, _ = case_memory.read(text)
    assert {k: facts.get(k) for k in expected} == expected, facts


def test_counts_need_the_6_month_period_and_nothing_is_read_with_the_switch_off(on, monkeypatch):
    assert "enquiries_6m" not in case_memory.read("3 enquiries in the last 3 months")[0]
    monkeypatch.setattr(get_settings(), "loan_checklist", "off")
    facts, _ = case_memory.read("salary comes in cash, property is rented, 2 enquiries in 6 months")
    assert not set(facts) & set(case_sheet.CHECKLIST_FIELDS)


def test_the_case_sheet_and_the_loan_case_share_the_details(on):
    facts, amounts = case_sheet.from_sheet({"loan_type": "Personal Loan", "profile": "Salaried", "salary_mode": "Cash",
                                            "enquiries_6m": "Do Not Know", "card_dues": "8000"})
    assert facts["salary_mode"] == "Cash" and facts["enquiries_6m"] == "Do Not Know" and amounts["card_dues"] == 8000
    case = LoanCase(id="c1", ordinal=1, facts={"loan_type": "Personal Loan", "employment": "Salaried",
                                               "salary_mode": "Cash", "tenure": "5 years", "occupancy": "Rented"},
                    amounts={})
    out, kept = case_sheet.to_sheet(case, {"salary_mode": "Bank Transfer"})
    assert kept == ["salary_mode"] and out["tenure_months"] == "60" and out["occupancy"] == "Rented"


# ------------------------------------------------------------------ impossible answers (seen on screen 2026-11-23)
def _ans(case, key, value, confirm=False):
    q = cf.NEW_BY_KEY.get(key) or next(q for q in qn.ALL_QUESTIONS if q.key == key)
    return qn.apply_answer(case, q.key, value, confirm=confirm)


@pytest.mark.parametrize("value", ["95000", "481"])
def test_impossible_months_of_salary_credits_are_refused_even_when_confirmed(on, value):
    case = {"loan_type": "Home Loan", "profile": "Salaried"}
    for confirm in (False, True):
        _, err = _ans(case, "salary_credits", value, confirm)
        assert err and not isinstance(err, qn.NeedsConfirm) and "not possible" in err


def test_salary_credits_cannot_exceed_the_years_worked(on):
    case = {"loan_type": "Home Loan", "profile": "Salaried", "total_exp_years": "3"}
    assert "with 3 years of work" in _ans(case, "salary_credits", "60", True)[1]
    assert _ans(case, "salary_credits", "36")[1] is None
    assert _ans(case, "salary_credits", "Do Not Know")[1] is None


@pytest.mark.parametrize("key", ["market_value", "agreement_value"])
def test_a_property_value_in_rupees_without_lakh_is_caught(on, key):
    case = {"loan_type": "Home Loan", "profile": "Salaried"}
    _, err = _ans(case, key, "8", True)                                  # ₹8: refused, confirmed or not
    assert err and not isinstance(err, qn.NeedsConfirm) and "70 lakh" in err
    _, err = _ans(case, key, "80000")                                    # ₹80,000: asked back once
    assert isinstance(err, qn.NeedsConfirm) and "80000 lakh" in err
    assert _ans(case, key, "80000", True)[1] is None
    assert _ans(case, key, "70 lakh")[1] is None


def test_the_market_value_hint_is_a_property_figure(on):
    q = cf.NEW_BY_KEY["market_value"]
    assert qn.question_payload(q, {"loan_type": "Home Loan"})["placeholder"] == "e.g. 70 lakh, or Do Not Know"


@pytest.mark.parametrize("value", ["0", "-", "12", "a1"])
def test_a_name_needs_letters(value):
    q = next(q for q in qn.ALL_QUESTIONS if q.key == "employer")
    norm, err = qn.validate(q, value)
    assert norm is None and "Acme Pvt Ltd" in err


@pytest.mark.parametrize("key,value", [("employer", "TCS"), ("employer", "3M India"), ("rto", "12"),
                                       ("course_duration", "2")])
def test_real_names_and_number_answers_still_pass(key, value):
    q = cf.NEW_BY_KEY.get(key) or next(q for q in qn.ALL_QUESTIONS if q.key == key)
    assert qn.validate(q, value) == (value, None)
