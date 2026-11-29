"""Eligibility bands (app/intelligence/bands.py), property and location rules, and the three engine corrections: what is
unknown stays unknown, and with AI_ENGINE off every result is what it was."""
import pytest

from app.core.config import get_settings
from app.intelligence import bands
from app.rag import lender_eligibility as le, questionnaire, rules
from app.rag.policies import Program
from app.services import fact_extraction, fact_programs

CASE = {"loan_type": "LAP", "profile": "Salaried", "cibil": "760", "age": "40", "loan_amount": "30 lakh",
        "market_value": "80 lakh", "net_salary": "150000", "existing_emi": "0", "overdue": "No", "settled": "No"}
FIELDS = {"loan_type": "LAP", "employment": "Salaried", "cibil": "760", "age": "40", "loan_amount": "30 lakh",
          "monthly_income": "150000", "existing_emi": "0", "property_value": "80 lakh"}


def _mode(monkeypatch, value):
    monkeypatch.setattr(get_settings(), "ai_engine", value)


def _program(lender="Bank A", **kw):
    return Program(**{"id": lender, "lender": lender, "name": f"{lender} LAP", "loan_type": "LAP", "foir": 0.5, "roi": 9.5,
                      "tenure_years": 15, **kw})


def _loaded(monkeypatch, *programs):
    monkeypatch.setattr(le, "programs_for", lambda lt: list(programs))
    monkeypatch.setattr(le, "_key", lambda n: n.lower())
    read = le.case_from_profile                  # chat does not capture these yet (see the test below)
    monkeypatch.setattr(le, "case_from_profile", lambda f, t="": {**read(f), "overdue": "No", "settled": "No"})


def _check(p, case, name):
    return next((c for c in rules.evaluate(p, case)["checks"] if c["criterion"] == name), None)


# ------------------------------------------------------------------ bands
def test_a_lender_whose_rules_all_pass_is_eligible(monkeypatch):
    _loaded(monkeypatch, _program(min_cibil=700))
    b = bands.for_lender(FIELDS, "Bank A")
    assert b.band == bands.ELIGIBLE and b.reasons == [] and b.program == "Bank A LAP"


def test_a_chat_customer_stays_conditional_while_overdue_and_settled_are_unknown(monkeypatch):
    monkeypatch.setattr(le, "programs_for", lambda lt: [_program(min_cibil=700)])
    monkeypatch.setattr(le, "_key", lambda n: n.lower())
    b = bands.for_lender(FIELDS, "Bank A")
    assert b.band == bands.CONDITIONAL and any("overdue" in x.lower() for x in b.reasons)


def test_a_lender_with_no_rules_is_not_verified_never_a_rejection(monkeypatch):
    _loaded(monkeypatch)
    b = bands.for_lender(FIELDS, "Bank Z")
    assert b.band == bands.NOT_VERIFIED and "not loaded" in b.reasons[0] and b.band != bands.NOT_ELIGIBLE


def test_a_failed_rule_is_not_eligible_with_the_reason(monkeypatch):
    _loaded(monkeypatch, _program(min_cibil=800))
    b = bands.for_lender(FIELDS, "Bank A")
    assert b.band == bands.NOT_ELIGIBLE and "760 is below the minimum 800" in b.reasons[0]


def test_a_deviation_is_conditional(monkeypatch):
    _loaded(monkeypatch, _program(min_cibil=800, cibil_deviation_floor=750))
    b = bands.for_lender(FIELDS, "Bank A")
    assert b.band == bands.CONDITIONAL and "deviation" in b.reasons[0]


def test_a_missing_customer_detail_is_conditional(monkeypatch):
    _loaded(monkeypatch, _program(min_cibil=700))
    b = bands.for_lender({k: v for k, v in FIELDS.items() if k != "cibil"}, "Bank A")
    assert b.band == bands.CONDITIONAL and "CIBIL" in b.reasons[0]


def test_bands_come_in_order_and_the_given_order_stays_inside_a_band(monkeypatch):
    _loaded(monkeypatch, _program("Pass 1", min_cibil=700), _program("Fail", min_cibil=800), _program("Pass 2", min_cibil=700),
            _program("Dev", min_cibil=800, cibil_deviation_floor=750))
    got = bands.for_lenders(FIELDS, ["Fail", "None", "Pass 2", "Dev", "Pass 1", "Pass 2"])
    assert [(b.lender, b.band) for b in got] == [
        ("Pass 2", bands.ELIGIBLE), ("Pass 1", bands.ELIGIBLE), ("Dev", bands.CONDITIONAL),
        ("None", bands.NOT_VERIFIED), ("Fail", bands.NOT_ELIGIBLE)]


def test_a_stale_policy_is_a_note_and_the_date_is_shown(monkeypatch):
    from datetime import date
    _loaded(monkeypatch, _program(policy_last_verified=date(2020, 1, 1)))
    b = bands.for_lender(FIELDS, "Bank A")
    assert b.band == bands.ELIGIBLE and b.policy_date == "2020-01-01" and "confirm with the RM" in b.notes[0]


def test_rules_silent_on_the_property_are_not_verified_not_eligible(monkeypatch):
    _loaded(monkeypatch, _program(min_cibil=700))
    b = bands.for_lender({**FIELDS, "property_type": "Agricultural land"}, "Bank A")
    assert b.band == bands.NOT_VERIFIED and "do not cover Agricultural land" in b.reasons[0]


def test_silence_does_not_lift_or_sink_a_lender_already_decided_otherwise(monkeypatch):
    fields = {**FIELDS, "property_type": "Commercial"}
    _loaded(monkeypatch, _program(min_cibil=800, cibil_deviation_floor=750))
    b = bands.for_lender(fields, "Bank A")
    assert b.band == bands.CONDITIONAL and len(b.reasons) == 2
    _loaded(monkeypatch, _program(min_cibil=800))
    assert bands.for_lender(fields, "Bank A").band == bands.NOT_ELIGIBLE


def test_a_full_case_gets_the_same_bands_from_the_program_results():
    p = _program(min_cibil=700)
    assert bands.for_program(rules.evaluate(p, CASE), CASE).band == bands.ELIGIBLE
    case = {**CASE, "prop_use": "Commercial"}
    assert bands.for_program(rules.evaluate(p, case), case).band == bands.NOT_VERIFIED
    failed = rules.evaluate(_program(min_cibil=800), CASE)
    b = bands.for_program(failed, CASE)
    assert b.band == bands.NOT_ELIGIBLE and "CIBIL" in b.reasons[0]


# ------------------------------------------------------------------ property and location rules
@pytest.mark.parametrize("text,cat", [
    ("Flat", "Residential"), ("Independent House", "Residential"), ("Row House", "Residential"), ("Residential", "Residential"),
    ("Commercial", "Commercial"), ("shop", "Commercial"), ("Office premises", "Commercial"), ("Industrial", "Industrial"),
    ("factory shed", "Industrial"), ("Agricultural land", "Agricultural"), ("sheti", "Agricultural"), ("NA plot", "Plot"),
    ("Plot + Construction", "Plot"), ("school building", None), ("", None)])
def test_property_words_are_read_into_categories(text, cat):
    assert rules.property_category(text) == cat


def test_a_blank_rule_adds_no_check():
    p = _program()
    assert _check(p, {**CASE, "property_type": "Commercial", "property_location": "Pune"}, rules.PROPERTY_CHECK) is None
    assert _check(p, {**CASE, "property_location": "Pune"}, rules.LOCATION_CHECK) is None


@pytest.mark.parametrize("kw,prop,result", [
    ({"property_types_allowed": ["Residential"]}, "Flat", rules.PASS),
    ({"property_types_allowed": ["Residential"]}, "Commercial", rules.FAIL),
    ({"property_types_excluded": ["Agricultural"]}, "Commercial", rules.PASS),
    ({"property_types_excluded": ["Agricultural"]}, "sheti", rules.FAIL),
    ({"property_types_allowed": ["Residential", "Commercial"], "property_types_excluded": ["Commercial"]}, "shop", rules.FAIL),
    ({"property_types_allowed": ["Residential"]}, "", rules.UNKNOWN),
    ({"property_types_allowed": ["Residential"]}, "Other", rules.UNKNOWN),
    ({"property_types_excluded": ["Agricultural"]}, "school building", rules.UNKNOWN)])
def test_property_rules(kw, prop, result):
    assert _check(_program(**kw), {**CASE, "property_type": prop}, rules.PROPERTY_CHECK)["result"] == result


def test_the_questionnaires_answers_are_read_too():
    p = _program(property_types_allowed=["Commercial"])
    assert _check(p, {**CASE, "prop_use": "Commercial"}, rules.PROPERTY_CHECK)["result"] == rules.PASS
    assert _check(p, {**CASE, "prop_type": "Flat"}, rules.PROPERTY_CHECK)["result"] == rules.FAIL


@pytest.mark.parametrize("kw,place,result", [
    ({"locations_allowed": ["Pune", "Mumbai"]}, "pune", rules.PASS),
    ({"locations_allowed": ["Pune"]}, "Nashik", rules.FAIL),
    ({"locations_excluded": ["Nashik"]}, "NASHIK", rules.FAIL),
    ({"locations_excluded": ["Nashik"]}, "Pune", rules.PASS),
    ({"locations_allowed": ["Pune"]}, "", rules.UNKNOWN)])
def test_location_rules(kw, place, result):
    assert _check(_program(**kw), {**CASE, "property_location": place}, rules.LOCATION_CHECK)["result"] == result


def test_chat_details_reach_the_rules(monkeypatch):
    _loaded(monkeypatch, _program(property_types_excluded=["Agricultural"], locations_allowed=["Pune"]))
    assert bands.for_lender({**FIELDS, "property_type": "sheti", "property_location": "Pune"}, "Bank A").band == bands.NOT_ELIGIBLE
    assert bands.for_lender({**FIELDS, "property_type": "Commercial", "property_location": "Nashik"}, "Bank A").band == bands.NOT_ELIGIBLE
    assert bands.for_lender({**FIELDS, "property_type": "Commercial", "property_location": "Pune"}, "Bank A").band == bands.ELIGIBLE


def test_a_property_the_rules_cannot_place_is_conditional_never_assumed(monkeypatch):
    _loaded(monkeypatch, _program(property_types_allowed=["Residential"]))
    b = bands.for_lender({**FIELDS, "property_type": "school building"}, "Bank A")
    assert b.band == bands.CONDITIONAL and "confirm with the lender" in b.reasons[0]


# ------------------------------------------------------------------ facts into programs
@pytest.mark.parametrize("fact,value,field,expected", [
    ("property_types", "Residential, Commercial", "property_types_allowed", ("Commercial", "Residential")),
    ("property_types", "residential and commercial", "property_types_allowed", ("Commercial", "Residential")),
    ("property_excluded", "Agricultural", "property_types_excluded", ("Agricultural",)),
    ("locations", "Pune / Mumbai", "locations_allowed", ("Mumbai", "Pune")),
    ("locations_excluded", "Nashik", "locations_excluded", ("Nashik",))])
def test_facts_are_read_into_program_fields(fact, value, field, expected):
    assert fact_programs.parse(fact, value) == {field: expected}


def test_a_property_type_the_app_does_not_know_is_not_read():
    assert fact_programs.parse("property_types", "Residential, School") == {}
    assert fact_programs.parse("property_types", "") == {}


def _fact(fact, value):
    return {"lender": "HDFC Bank", "product": "LAP", "fact": fact, "value": value, "customer_category": "",
            "effective_from": "2026-01-01"}


def test_a_built_program_carries_the_property_rule_and_loads():
    facts = [_fact("min_cibil", "700"), _fact("foir", "50%"), _fact("ltv", "60%"),
             _fact("property_types", "Residential, Commercial"), _fact("locations_excluded", "Nashik")]
    programs, _ = fact_programs.build(facts, set())
    p = Program(**programs[0])
    assert p.property_types_allowed == ["Commercial", "Residential"] and p.locations_excluded == ["Nashik"]
    assert _check(p, {**CASE, "property_type": "sheti"}, rules.PROPERTY_CHECK)["result"] == rules.FAIL


def test_conflicting_property_facts_are_dropped_and_reported():
    facts = [_fact("min_cibil", "700"), _fact("foir", "50%"), _fact("ltv", "60%"), _fact("property_types", "Residential"),
             _fact("property_types", "Commercial")]
    programs, report = fact_programs.build(facts, set())
    assert "property_types_allowed" not in programs[0] and any("different values" in r for r in report)


def test_acceptance_facts_are_never_extracted_by_a_model():
    assert not {"property_types", "property_excluded", "locations", "locations_excluded"} & set(fact_extraction.FACT_KINDS)


# ------------------------------------------------------------------ the three corrections
LTV_CASE = {**CASE, "loan_amount": "64.24 lakh"}                         # 80.3% of 80 lakh


def test_ltv_is_not_rounded_into_nonsense_when_on(monkeypatch):
    p = _program(max_ltv=0.8)
    _mode(monkeypatch, "off")
    off = _check(p, LTV_CASE, "LTV")
    assert off["result"] == rules.FAIL and "80% of" in off["detail"]
    _mode(monkeypatch, "on")
    on = _check(p, LTV_CASE, "LTV")
    assert on["result"] == rules.FAIL and "80.3% of" in on["detail"] and "maximum 80%" in on["detail"]


def test_an_odd_limit_is_shown_exactly_when_on(monkeypatch):
    _mode(monkeypatch, "on")
    assert "82.5%" in _check(_program(max_ltv=0.825), {**CASE, "loan_amount": "70 lakh"}, "LTV")["detail"]


HIGH = {**CASE, "net_salary": "1 crore"}


def test_an_implausible_salary_needs_confirming_when_on(monkeypatch):
    p = _program()
    _mode(monkeypatch, "off")
    assert rules.evaluate(p, HIGH)["status"] == "Strong Match"
    _mode(monkeypatch, "on")
    r = rules.evaluate(p, HIGH)
    assert r["status"] == "Possible - Credit Check Required"
    assert any("confirm it is monthly" in c["detail"] for c in r["checks"])
    assert bands.for_program(r, HIGH).band == bands.CONDITIONAL


def test_a_salary_at_the_limit_is_not_questioned(monkeypatch):
    _mode(monkeypatch, "on")
    assert _check(_program(), {**CASE, "net_salary": "5000000"}, "Income check") is None
    assert _check(_program(), {**CASE, "net_salary": "5000001"}, "Income check") is not None


@pytest.mark.parametrize("amount", ["0", None])
def test_no_loan_amount_is_not_a_rejection_when_on(monkeypatch, amount):
    p, case = _program(amount_min=500000), {**CASE, "loan_amount": amount}
    _mode(monkeypatch, "off")
    assert rules.evaluate(p, case)["status"] == "Not Suitable"
    _mode(monkeypatch, "on")
    assert _check(p, case, "Loan amount")["result"] == rules.UNKNOWN
    assert rules.evaluate(p, case)["status"] == "Possible - Credit Check Required"


def test_a_chat_customer_with_no_amount_is_conditional_when_on(monkeypatch):
    _loaded(monkeypatch, _program(amount_min=500000))
    fields = {k: v for k, v in FIELDS.items() if k != "loan_amount"}
    _mode(monkeypatch, "off")
    assert bands.for_lender(fields, "Bank A").band == bands.NOT_ELIGIBLE
    _mode(monkeypatch, "on")
    assert bands.for_lender(fields, "Bank A").band == bands.CONDITIONAL


def test_a_zero_amount_is_asked_for_when_on(monkeypatch):
    case = {"loan_type": "Personal Loan", "loan_amount": "0"}
    _mode(monkeypatch, "off")
    assert "loan_amount" not in questionnaire.missing_critical(case)
    _mode(monkeypatch, "on")
    assert "loan_amount" in questionnaire.missing_critical(case)
    assert "loan_amount" not in questionnaire.missing_critical({**case, "loan_amount": "5 lakh"})


# ------------------------------------------------------------------ nothing else moves
PROGRAMS = [_program("A", min_cibil=700, max_ltv=0.75, amount_min=500000, amount_max=50000000, min_monthly_income=30000),
            _program("B", min_cibil=750, cibil_deviation_floor=700, legal_allowed=["NA"], legal_case_to_case=["Gram Panchayat"]),
            _program("C", min_cibil=800, age_min=21, age_max=60, profiles=["Salaried"])]
CASES = [CASE, {**CASE, "cibil": "720"}, {**CASE, "cibil": "650"}, {**CASE, "age": "65"}, {**CASE, "legal_cat": "GP"},
         {**CASE, "loan_amount": "70 lakh"}, {**CASE, "net_salary": "20000"}, {k: v for k, v in CASE.items() if k != "cibil"},
         {**CASE, "profile": "Self-Employed Business"}, {**CASE, "property_type": "Commercial", "property_location": "Pune"}]


@pytest.mark.parametrize("case", CASES)
def test_existing_programs_give_the_same_results_in_every_mode(monkeypatch, case):
    seen = {}
    for mode in ("off", "shadow", "on"):
        _mode(monkeypatch, mode)
        seen[mode] = [(r["status"], r["max_loan"], [(c["criterion"], c["result"]) for c in r["checks"]])
                      for r in (rules.evaluate(p, case) for p in PROGRAMS)]
    assert seen["off"] == seen["shadow"] == seen["on"]
