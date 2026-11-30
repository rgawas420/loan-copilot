"""Customer input templates, stage 1 (CUSTOMER_TEMPLATES_PROMPT.md): conditions as data, the 9PAISA seed, derived
values, the walk, the engine minimum on every path (coverage + engine tests), the key map, storage and the switch."""
import uuid

import pytest

from app.core.config import get_settings
from app.rag.qtemplates import conditions as C
from app.rag.qtemplates import derive, keymap, seed, walk
from app.services import question_templates as qt

DATA = seed.build()
LIB = DATA["library"]
TPL = {t["category"]: t for t in DATA["templates"]}


# ------------------------------------------------------------------ conditions
def test_conditions_evaluate_and_validate():
    a = {"profile": "Salaried", "loan_amount": "500000", "docs": ["RC", "Insurance"], "x": ""}
    assert C.evaluate(None, a) and C.evaluate({}, a)
    assert C.evaluate(C.eq("profile", "Salaried"), a) and not C.evaluate(C.eq("profile", "X"), a)
    assert C.evaluate(C.isin("profile", "A", "Salaried"), a)
    assert C.evaluate({"key": "loan_amount", "gte": 500000}, a) and not C.evaluate({"key": "loan_amount", "gt": 5e5}, a)
    assert C.evaluate(C.has("docs", "RC"), a) and not C.evaluate(C.has("docs", "Permit"), a)
    assert C.evaluate({"key": "x", "not_answered": True}, a) and not C.evaluate(C.answered("x"), a)
    # an unanswered key fails comparisons, but passes ne / not_in (hidden until known)
    assert not C.evaluate(C.eq("missing", "Yes"), a) and C.evaluate({"key": "missing", "ne": "Yes"}, a)
    nested = C.all_(C.eq("profile", "Salaried"), C.any_(C.eq("x", "1"), C.not_(C.eq("profile", "B"))))
    assert C.evaluate(nested, a)
    C.validate(nested, {"profile", "x"})
    for bad in ({"key": "profile"}, {"all": []}, {"key": "p", "eq": 1, "ne": 2}, {"fn": "nope"}, {"in": [1]},
                {"key": "p", "in": "notalist"}, "text"):
        with pytest.raises(C.ConditionError):
            C.validate(bad)
    with pytest.raises(C.ConditionError):
        C.validate(C.eq("unknown_key", 1), {"profile"})
    deep = C.eq("a", 1)
    for _ in range(10):
        deep = {"not": deep}
    with pytest.raises(C.ConditionError):
        C.evaluate(deep, {})
    assert C.keys_in(nested) == {"profile", "x"}


# ------------------------------------------------------------------ the seed
def test_seed_covers_the_pdf_categories_and_is_well_formed():
    cats = {t["loan_type"] for t in DATA["templates"]}
    assert cats >= {"Home Loan", "Personal Loan", "Business Loan", "LAP", "Working Capital", "Professional Loan",
                    "Machinery Loan", "Car Loan", "Commercial Vehicle", "Construction Equipment", "Education Loan",
                    "LRD", "Construction Finance", "Project Finance", "Medical Equipment Loan", "MSME Loan", "Other"}
    for t in DATA["templates"]:
        for s in t["sections"]:
            C.validate(s.get("when"), set(LIB) | {"profile"})
            for it in s["items"]:
                assert it["key"] in LIB, (t["category"], it["key"])
                C.validate(it.get("when"), set(LIB) | {"profile"})
        for name in t["derive"]:
            assert name in derive.DERIVES
        assert t["sections"][0]["key"] == "customer"                      # Part 1 first, every category
        assert t["sections"][-1]["key"] == "documents"                    # Part 3 last
    # personal fields never reach a model: the PDF's names, address and contacts are marked
    for k in ("name", "mobile", "res_address", "employer", "biz_name", "tenant", "promoters", "co_owners",
              "lead_practitioner", "registered_office", "bt_lender", "prop_owner"):
        assert LIB[k]["personal"], k
    # the engine's stored values are kept behind the PDF's wording (decision 9)
    vals = {o["label"]: o["value"] for o in LIB["salary_mode"]["options"]}
    assert vals["NEFT"] == vals["IMPS"] == "Bank Transfer"
    assert {o["value"] for o in LIB["employer_category"]["options"]} <= {"Government / PSU", "Listed company",
                                                                          "Unlisted company", "Other"}
    # the PDF's dropped checks are not asked (decision 8)
    asked = {it["key"] for t in DATA["templates"] for s in t["sections"] for it in s["items"]}
    assert not asked & {"overdue", "settled", "salary_credits", "card_dues", "income_method", "urgency",
                        "bt_credit_card", "bt_app_loan"}


# ------------------------------------------------------------------ walking every path
def _dummy(q: dict, key: str):
    t = q["type"]
    if key.endswith("_2y"):
        return "1000000, 1200000"
    if key == "rent_per_tenant":
        return "50000, 30000"
    if q.get("options"):
        return [q["options"][0]["value"]] if t == "multi" else q["options"][0]["value"]
    return {"number": "5", "currency": "100000", "percent": "10", "date": "2026-12-01", "pin": "411001",
            "mobile": "9876543210", "duration": "5", "score": "750", "email": "a@example.com"}.get(t, "x")


def _branch_keys(t: dict) -> set:
    keys = set()
    for s in t["sections"]:
        keys |= C.keys_in(s.get("when"))
        for it in s["items"]:
            keys |= C.keys_in(it.get("when"))
    for m in t["min_keys"]:
        keys |= C.keys_in(m.get("when"))
    return keys


def _paths(t: dict, limit=5000, required_only=False):
    """Every way through the template's branch questions (single-choice ones get every option). required_only: the
    partner answers only the required questions and skips every optional one (decision 1)."""
    branch = _branch_keys(t)
    done, todo = [], [{}]
    while todo and len(done) < limit:
        fixed = todo.pop()
        answers = dict(fixed)
        while True:
            q = walk.next_question(t, LIB, answers, required_only=required_only)
            if q is None:
                done.append(answers)
                break
            if q["key"] in branch and q["key"] not in fixed and q.get("options") and q["type"] != "multi":
                vals = list(dict.fromkeys(o["value"] for o in q["options"]))
                for v in vals[1:]:
                    todo.append({**fixed, **{k: answers[k] for k in answers}, q["key"]: v})
                answers[q["key"]] = fixed[q["key"]] = vals[0]
                continue
            answers[q["key"]] = _dummy(q, q["key"])
    return done


@pytest.mark.parametrize("category", sorted(TPL))
def test_every_path_reaches_the_engine_minimum_without_asking_twice(category):
    t = TPL[category]
    paths = _paths(t)
    assert paths and len(paths) < 5000                     # every path walked, none cut off by the limit
    for answers in paths:
        asked = [q["key"] for q in walk.applicable(t, LIB, walk.prepare(t, answers))]
        assert len(asked) == len(set(asked)), "a key asked twice"
        status = walk.min_status(t, answers)
        assert not status["missing"], (category, status["missing"], {k: answers.get(k) for k in _branch_keys(t)})
        assert not walk.missing(t, LIB, answers)["required"]
        prof = walk.prepare(t, answers).get("profile")
        if prof == seed.SALARIED:
            assert not set(asked) & {"itr_turnover", "receipts_annual", "monthly_net_profit", "prof_net_monthly"}
        if prof == seed.BUSINESS:
            assert not set(asked) & {"net_salary", "salary_mode", "employer_category", "receipts_annual"}
        if prof == seed.PROFESSIONAL:
            assert not set(asked) & {"net_salary", "salary_mode", "itr_turnover", "monthly_net_profit"}


@pytest.mark.parametrize("category", sorted(TPL))
def test_required_questions_alone_reach_the_engine_minimum(category):
    """Optional questions can be skipped: the engine minimum must never depend on one."""
    t = TPL[category]
    for answers in _paths(t, required_only=True):
        status = walk.min_status(t, answers)
        assert not status["missing"], (category, status["missing"])


def _asked(t, answers):
    a = dict(answers)
    while True:
        q = walk.next_question(t, LIB, a)
        if q is None:
            return {x["key"] for x in walk.applicable(t, LIB, walk.prepare(t, a))}
        a[q["key"]] = answers.get(q["key"], _dummy(q, q["key"]))


def test_branches_ask_only_their_own_questions():
    hl = TPL["home_loan"]
    builder = _asked(hl, {"profile": seed.SALARIED, "hl_purpose_pick": "Builder Purchase"})
    assert {"builder", "rera_no", "possession"} <= builder and not builder & {"plot_owner", "bt_roi", "seller_loan"}
    self_c = _asked(hl, {"profile": seed.SALARIED, "hl_purpose_pick": "Self-construction"})
    assert {"plot_owner", "constr_cost"} <= self_c and not self_c & {"builder", "agreement_value"}
    car = TPL["car_loan"]
    used = _asked(car, {"profile": seed.SALARIED, "car_txn": seed.CAR_USED})
    assert {"car_price", "km_run", "doc_rc"} <= used and "exshowroom" not in used
    cv = TPL["commercial_vehicle"]
    tip = _asked(cv, {"veh_type": seed.VEH[2], "cv_request": seed.CV_REQ[0]})
    assert {"hirer", "work_orders", "onroad"} <= tip and not tip & {"liquid_type", "seats", "seller_price"}
    edu = TPL["education_loan"]
    abroad = _asked(edu, {"edu_path": seed.EDU_ABROAD})
    assert {"visa_status", "living_exp", "cost_currency"} <= abroad and "hostel_fees" not in abroad
    lap = TPL["lap"]
    od = _asked(lap, {"profile": seed.BUSINESS, "facility": "Overdraft (OD)", "lap_bt": "Fresh"})
    assert {"od_limit", "od_use_peak"} <= od and "affordable_emi" not in od and "loan_amount" not in od


def test_partial_case_reports_the_engine_minimum():
    t = TPL["personal_loan"]
    s = walk.min_status(t, {"loan_amount": "300000"})
    assert "net_salary" in s["missing"] and "loan_amount" in s["have"]
    assert walk.next_question(t, LIB, {})["key"] == "name"
    assert walk.next_question(t, LIB, {"name": "A"}, required_only=True)["key"] == "mobile"


# ------------------------------------------------------------------ derived values
def test_derived_values_follow_their_sources_and_never_overwrite_answers():
    hl = TPL["home_loan"]
    c = walk.prepare(hl, {"hl_purpose_pick": "Seller BT", "monthly_net_profit": "50000", "dpd_6m_any": "No",
                          "profile": seed.BUSINESS, "itr_turnover": "2400000", "rera_no": "P521000"})
    assert c["hl_purpose"] == "Resale" and c["seller_loan"] == "Yes" and c["net_profit"] == "600000"
    assert c["max_dpd_6m"] == "0" and c["overdue_6m"] == "0" and c["turnover"] == "2400000" and c["rera"] == "Yes"
    c2 = dict(c)
    c2.pop("monthly_net_profit")
    c2 = derive.run(hl, c2)
    assert "net_profit" not in c2                                  # dropped with its source, never stale
    c3 = walk.prepare(hl, {"hl_purpose_pick": "Builder Purchase", "net_profit": "999"})
    assert c3["net_profit"] == "999"                               # answered directly: kept
    lap = walk.prepare(TPL["lap"], {"lap_prop_type": "Hospital", "prop_occupancy": "Partly rented",
                                    "facility": "Overdraft (OD)", "od_limit": "2000000"})
    assert (lap["prop_type"], lap["prop_use"], lap["occupancy"], lap["loan_amount"]) == \
        ("Special-use", "Commercial", "Rented", "2000000")
    car = TPL["car_loan"]
    new = walk.prepare(car, {"car_txn": seed.CAR_NEW, "onroad": "1000000", "booking_advance": "50000",
                             "down_payment": "150000"})
    assert new["loan_amount"] == "800000" and new["loan_type"] == "New Car" and new["veh_cost"] == "1000000"
    bt = walk.prepare(car, {"car_txn": seed.CAR_BT, "bt_closure": "400000", "topup_amount": "100000",
                            "valuation": "700000"})
    assert bt["loan_amount"] == "500000" and bt["loan_type"] == "Used Car"
    sal = walk.prepare(car, {"profile": seed.SALARIED, "income_monthly": "80000"})
    assert sal["net_salary"] == "80000" and "income_amt" not in sal
    lrd = walk.prepare(TPL["lrd"], {"net_rent_credited": "180000", "rent_per_tenant": "100000, 100000",
                                    "legal_structure": "LLP"})
    assert (lrd["monthly_rent"], lrd["gross_rent"], lrd["profile"], lrd["constitution"]) == \
        ("180000", "200000", seed.BUSINESS, "LLP")
    med = walk.prepare(TPL["medical_equipment"], {"procedures_month": "100", "fee_per_procedure": "2000",
                                                  "consumables_cost": "30000", "staff_cost": "20000",
                                                  "invoice_amt": "4000000", "med_cond": "New"})
    assert med["monthly_gain"] == "150000" and med["equip_cost"] == "4000000"
    edu = walk.prepare(TPL["education_loan"], {"edu_path": seed.EDU_ABROAD, "tuition": "30000", "cost_currency": "USD"})
    assert "course_cost" not in edu                                # never converted from another currency
    cf = walk.prepare(TPL["construction_finance"], {"promoter_land": "10", "promoter_cash": "5", "sold_value": "100",
                                                     "collection": "40"})
    assert cf["promoter_contribution"] == "15" and cf["receivables"] == "60"


def test_dropped_checks_report_not_verified_when_missing():
    """Decision 8: the rules engine says UNKNOWN for each dropped question, never PASS (rules.py helpers)."""
    from app.rag import rules
    for helper, args in ((rules._yes_no_check, ("x", None, True, "bad")),
                         (rules._count_check, ("x", None, 3)),
                         (rules._list_check, ("x", None, ["ITR"], "How income is shown")),
                         (rules._min_check, ("x", None, 6))):
        checks = []
        helper(checks, *args)
        assert checks[0][1] == rules.UNKNOWN


# ------------------------------------------------------------------ key map
def test_saved_cases_carry_old_answers_to_template_keys():
    old = {"loan_type": "Home Loan", "hl_purpose": "New Purchase", "overdue_6m": "0", "turnover": "5000000"}
    m = keymap.migrate(old)
    assert m["hl_purpose_pick"] == "Builder Purchase" and m["dpd_6m_any"] == "No" and m["itr_turnover"] == "5000000"
    assert m["hl_purpose"] == "New Purchase"                        # nothing stored is removed
    assert keymap.migrate({"hl_purpose": "Resale", "hl_purpose_pick": "Seller BT"})["hl_purpose_pick"] == "Seller BT"
    lap = keymap.migrate({"loan_type": "LAP", "prop_type": "Open plot"})
    assert lap["lap_prop_type"] == "Open Plot"
    t = TPL["home_loan"]
    nxt = walk.next_question(t, LIB, keymap.migrate({**old, "name": "A", "mobile": "9876543210", "age": "40"}))
    assert nxt["key"] == "res_address"                              # answered ones are not asked again


# ------------------------------------------------------------------ storage and the switch
def test_seed_is_stored_once_as_version_1():
    qt.init_db()
    again = qt.load_seed()
    assert again == {"questions": 0, "templates": 0}                # idempotent; nothing rewritten
    lib = qt.library()
    assert len(lib) == len(LIB) and lib["name"]["personal"] and lib["salary_mode"]["options"]
    rows = {r["category"]: r for r in qt.templates()}
    assert set(rows) == set(TPL) and all(r["current_version"] == 1 for r in rows.values())
    v = qt.version("home_loan")
    assert v["version"] == 1 and v["loan_type"] == "Home Loan" and v["sections"][0]["key"] == "customer"
    assert qt.for_loan_type("New Car")["category"] == "car_loan"
    assert qt.for_loan_type("Nope") is None and qt.version("home_loan", 99) is None
    # the stored version walks exactly like the seed
    stored = qt.version("lap")
    assert [q["key"] for q in walk.applicable(stored, lib, {"profile": seed.SALARIED})] == \
        [q["key"] for q in walk.applicable(TPL["lap"], LIB, {"profile": seed.SALARIED})]


def test_answer_history_masks_personal_values():
    ref = f"case-{uuid.uuid4().hex}"
    qt.record_answer(ref, 1, "name", None, "Amit Sharma", source="form")
    qt.record_answer(ref, 1, "net_salary", "40000", "45000", original="₹45,000", source="free_text")
    h = qt.answer_history(ref)
    assert h[0]["new_value"] == "•••" and h[0]["original"] is None
    assert (h[1]["old_value"], h[1]["new_value"], h[1]["original"], h[1]["source"]) == \
        ("40000", "45000", "₹45,000", "free_text")


def test_switch_is_off_by_default(monkeypatch):
    assert get_settings().question_templates == "off" and not qt.is_on()
    monkeypatch.setattr(get_settings(), "question_templates", "on")
    assert qt.is_on()
