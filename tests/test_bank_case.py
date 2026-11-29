"""Bank recommendation Stage 1 (app/intelligence/bank_case.py, BANK_RECOMMENDATION_PROMPT.md): one rules case with
where each detail came from, the loan's subcategory, the lender universe, lender rules from LTV slab facts and approval
dates. With BANK_COMPARE off (or AI_ENGINE off) everything is exactly as before."""
from contextlib import closing

import pytest

import app.services.fact_programs as fp
from app.core.config import get_settings
from app.intelligence import bank_case as bc
from app.rag import lender_eligibility as le, policies, rules
from app.rag.policies import Program
from app.services import policy_facts

FIELDS = {"loan_type": "LAP", "employment": "Self-employed business", "monthly_income": "₹1,50,000",
          "loan_amount": "₹60 lakh", "cibil": "745", "age": "42", "existing_emi": "₹20,000",
          "property_value": "₹1.2 crore", "property_location": "Pune", "tenure": "15 years",
          "business_vintage": "8 yrs", "annual_turnover": "₹2.5 cr", "borrower_constitution": "Pvt Ltd company",
          "co_applicant_income": "₹40,000", "credit_history": "no bounces, never settled"}


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setattr(get_settings(), "ai_engine", "on")
    monkeypatch.setattr(get_settings(), "bank_compare", "on")


# ------------------------------------------------------------------ the switch
def test_off_by_default_and_needs_the_ai_engine(monkeypatch):
    assert get_settings().bank_compare == "off" and not bc.is_on()
    monkeypatch.setattr(get_settings(), "bank_compare", "on")
    monkeypatch.setattr(get_settings(), "ai_engine", "off")
    assert not bc.is_on()                                         # BANK_COMPARE alone does nothing
    monkeypatch.setattr(get_settings(), "ai_engine", "shadow")
    assert not bc.is_on()
    monkeypatch.setattr(get_settings(), "ai_engine", "on")
    assert bc.is_on()


def test_off_keeps_the_old_mapping_exactly():
    assert le.case_from_profile(FIELDS, "2 enquiries in 6 months, no bounces") == le.base_case(FIELDS)
    case = le.case_from_profile(FIELDS)
    for k in ("tenure_months", "business_years", "turnover", "constitution", "market_value", "bounce_overdue"):
        assert k not in case


# ------------------------------------------------------------------ the typed case
def test_on_passes_the_details_the_profile_already_has(on):
    b = bc.from_profile(FIELDS, "Customer has 2 enquiries in last 6 months")
    c = b.case
    assert c["tenure_months"] == 180 and c["business_years"] == 8 and c["turnover"] == 2.5e7
    assert c["constitution"] == "Private Limited" and c["market_value"] == 1.2e7
    assert c["bounce_overdue"] == "No" and c["settled"] == "No" and c["enquiries_6m"] == "2"
    assert le.case_from_profile(FIELDS, "Customer has 2 enquiries in last 6 months") == c
    for k, v in le.base_case(FIELDS).items():                     # the old keys are untouched
        assert c[k] == v
    assert b.sources["cibil"] == bc.MESSAGE and b.sources["tenure_months"] == bc.WORKED_OUT
    assert b.sources["bounce_overdue"] == bc.WORDS and b.sources["profile"] == bc.WORKED_OUT
    assert "co_applicant_income" in b.not_used and "co_applicant_income" not in c   # never added to income silently


def test_nothing_is_assumed(on):
    c = bc.from_profile({"loan_type": "Home Loan", "monthly_income": "90000"}).case
    for k in ("tenure_months", "business_years", "turnover", "market_value", "overdue", "settled", "bounce_overdue",
              "enquiries_6m", "cibil"):
        assert k not in c
    assert bc.from_profile({"loan_type": "BL", "business_vintage": "since 2015"}).case.get("business_years") is None
    assert bc.from_profile({"loan_type": "HL", "tenure": "20"}).case.get("tenure_months") is None   # no unit: not read


@pytest.mark.parametrize("text, expected", [
    ("no bounces, no settlement, no current overdue", {"bounce_overdue": "No", "settled": "No", "overdue": "No"}),
    ("never bounced", {"bounce_overdue": "No"}),
    ("2 EMI bounces last year", {"bounce_overdue": "Yes"}),
    ("one account settled in 2019", {"settled": "Yes"}),
    ("running overdue of 30 days", {"overdue": "Yes"}),
    ("koi bounce nahi, settlement nahi", {"bounce_overdue": "No", "settled": "No"}),          # Hinglish
    ("बाउंस नहीं, सेटलमेंट नहीं", {"bounce_overdue": "No", "settled": "No"}),                 # Hindi
    ("बाऊन्स नाही, ओवरड्यू नाही", {"bounce_overdue": "No", "overdue": "No"}),                  # Marathi
    ("3 enquiries in the last 6 months and DPD 30", {"enquiries_6m": "3", "max_dpd_6m": "30"}),
    ("CIBIL 760, salaried", {}),
])
def test_credit_behaviour_from_the_words(text, expected):
    got = {k: v for k, v in bc.credit_details(text).items()
           if k in ("bounce_overdue", "settled", "overdue", "enquiries_6m", "max_dpd_6m")}
    assert got == expected


def test_three_enquiries_without_a_period_are_not_read_as_six_months():
    assert "enquiries_6m" not in bc.credit_details("3 enquiries")


# ------------------------------------------------------------------ subcategory
@pytest.mark.parametrize("case, text, expected", [
    ({"hl_purpose": "Resale"}, "", ("Resale", bc.QUESTIONNAIRE)),
    ({"bt_kind": "Both"}, "", ("BT + Top-up", bc.QUESTIONNAIRE)),
    ({"mach_request": "Takeover of machinery loan"}, "", ("Takeover", bc.QUESTIONNAIRE)),
    ({}, "HL BT from SBI with 10 lakh top up", ("BT + Top-up", bc.WORDS)),
    ({}, "balance transfer of existing LAP", ("Balance Transfer", bc.WORDS)),
    ({}, "machinery loan takeover from Tata Capital", ("Takeover", bc.WORDS)),
    ({}, "resale flat in Thane", ("Resale", bc.WORDS)),
    ({}, "booking with builder, under construction", ("New Purchase", bc.WORDS)),
    ({}, "plot purchase plus construction", ("Plot + Construction", bc.WORDS)),
    ({}, "ghar banana hai apne plot pe", ("Self Construction", bc.WORDS)),                     # Hinglish: own plot
    ({}, "होम लोन बैलेंस ट्रांसफर करना है", ("Balance Transfer", bc.WORDS)),                     # Hindi
    ({}, "रिसेल फ्लॅट साठी गृहकर्ज", ("Resale", bc.WORDS)),                                      # Marathi
    ({}, "स्वतःच्या जागेवर बांधकाम", ("Self Construction", bc.WORDS)),                            # Marathi
    ({}, "salaried, 85k, needs home loan", ("", "")),                                           # never assumed
])
def test_subcategory(case, text, expected):
    assert bc.subcategory("Home Loan", case, text) == expected


def test_questionnaire_case(on):
    b = bc.from_questionnaire({"loan_type": "Home Loan", "hl_purpose": "Balance Transfer", "cibil": "760", "x": ""})
    assert b.subcategory == "Balance Transfer" and "x" not in b.case and b.sources["cibil"] == bc.QUESTIONNAIRE


# ------------------------------------------------------------------ lender universe
def test_universe_one_entry_per_lender_from_every_list(monkeypatch):
    progs = [Program(id="a", lender="ICICI Bank", name="HL", loan_type="Home Loan", min_cibil=700)]
    monkeypatch.setattr(policies, "programs_for", lambda lt: progs)
    monkeypatch.setattr(policy_facts, "lenders_for", lambda p: ["ICICIBank", "Testco Housing"])
    from app.intelligence import preference
    monkeypatch.setattr(preference, "confirmed_types", lambda: {bc.lender_key("ICICI Bank"): "Private Bank"})
    u = bc.universe("Home Loan", rm_lenders=["ICICI Bank Ltd", "Axis Bank"], fit_lenders=["Avanse"])
    names = [l.name for l in u]
    assert names[0] == "ICICI Bank" and names.count("ICICI Bank") == 1          # three spellings, one lender
    icici = u[0]
    assert icici.found_in == [bc.RULES, bc.RM_LIST, bc.FACTS] and icici.has_rules and icici.type == "Private Bank"
    assert [l.found_in for l in u[1:]] == [[bc.RM_LIST], [bc.FACTS], [bc.KB]]
    assert all(l.type == "" for l in u[1:])                                       # unconfirmed types stay unknown


@pytest.fixture
def facts_rows():
    rows = [("Testco Finance", "testcofinance", "Home Loan", "roi", "9%"),
            ("Testco Finance", "testcofinance", "Home Loan", "ltv", "80%"),
            ("Payco", "payco", "Home Loan", "payout", "1%"),
            ("Otherco", "otherco", "LAP", "roi", "10%"),
            ("Anyco", "anyco", "", "roi", "10%")]
    with closing(policy_facts._db()) as db:
        db.executemany("INSERT INTO policy_facts(lender, lender_key, product, fact, value, status, source) "
                       "VALUES (?,?,?,?,?, 'approved', 'bank-case-test')", rows)
        db.commit()
    yield
    with closing(policy_facts._db()) as db:
        db.execute("DELETE FROM policy_facts WHERE source='bank-case-test'")
        db.commit()


def test_lenders_with_facts_for_a_product(facts_rows):
    got = policy_facts.lenders_for("Home Loan")
    assert "Testco Finance" in got and "Payco" not in got and "Otherco" not in got and "Anyco" not in got
    assert policy_facts.lenders_for("") == []


# ------------------------------------------------------------------ rules from LTV slabs, approval dates
def F(fact, value, lo=None, hi=None, cond="", verified_at=None):
    return {"lender": "Tierco Finance", "product": "Home Loan", "fact": fact, "value": value, "customer_category": cond,
            "effective_from": None, "amount_min": lo, "amount_max": hi, "verified_at": verified_at}


BASE = [F("min_cibil", "700+", verified_at="2026-11-20T10:00:00+00:00"), F("foir", "60%")]
SLABS = [F("ltv", "90%", None, 30e5), F("ltv", "80%", 3000001, 75e5), F("ltv", "75%", 75e5, None)]


def test_off_slabs_stay_in_the_report_and_no_date():
    progs, report = fp.build(BASE + SLABS + [F("max_amount", "5 Cr")], set())
    [p] = progs
    assert "ltv_slabs" not in p and "policy_last_verified" not in p
    assert sum("applies to one loan-amount slab" in r for r in report) == 3


def test_on_slabs_become_a_rule_and_the_approval_date_is_used(on):
    progs, report = fp.build(BASE + SLABS, set())
    [p] = progs                                    # CIBIL + FOIR + LTV: qualifies only thanks to the slabs
    assert p["ltv_slabs"] == [[30e5, 0.9], [75e5, 0.8], [None, 0.75]]
    assert p["policy_last_verified"] == "2026-11-20" and not any("slab" in r for r in report)
    prog = policies.parse_policy(fp.yaml.safe_dump({"lender": "x", "programs": progs})).programs[0]
    assert rules._ltv_limit(prog, 25e5) == 0.9 and rules._ltv_limit(prog, 50e5) == 0.8 and rules._ltv_limit(prog, 9e6) == 0.75
    r = rules.evaluate(prog, {"loan_type": "Home Loan", "loan_amount": 50e5, "agreement_value": 60e5})
    ltv = next(c for c in r["checks"] if c["criterion"] == "LTV")
    assert ltv["result"] == rules.FAIL and "loan up to ₹48,00,000 fits" in ltv["detail"]


def test_on_slabs_written_as_up_to_follow_on(on):
    slabs = [F("ltv", "90%", None, 30e5), F("ltv", "80%", None, 75e5), F("ltv", "75%", 75e5, None)]
    [p], _ = fp.build(BASE + slabs, set())                # up to 30L, up to 75L (= 30L-75L), above 75L
    assert p["ltv_slabs"] == [[30e5, 0.9], [75e5, 0.8], [None, 0.75]]


@pytest.mark.parametrize("slabs, why", [
    ([F("ltv", "80%", 3000001, 75e5), F("ltv", "75%", 75e5, None)], "do not start at zero"),        # nothing below 30L
    ([F("ltv", "90%", None, 30e5), F("ltv", "75%", 75e5, None)], "do not join up"),                 # 30L-75L missing
    ([F("ltv", "90%", None, 30e5), F("ltv", "85%", None, 30e5)], "different values"),
    ([F("ltv", "90%", None, 50e5), F("ltv", "80%", 30e5, 75e5)], "do not join up"),                 # overlap
])
def test_on_a_slab_table_with_a_hole_is_not_used(on, slabs, why):
    progs, report = fp.build(BASE + slabs, set())
    assert progs == [] and any(why in r for r in report)


def test_on_other_slab_facts_still_need_a_hand_written_rule(on):
    _, report = fp.build(BASE + SLABS + [F("min_cibil", "750", 75e5, None)], set())
    assert sum("applies to one loan-amount slab" in r for r in report) == 1


def test_on_slabs_per_profile(on):
    facts = BASE + [F("ltv", "90%", None, 30e5, "Salaried"), F("ltv", "80%", 30e5, None, "Salaried"),
                    F("ltv", "75%", None, None, "Self-employed")]
    progs, _ = fp.build(facts, set())
    by = {p["profiles"][0]: p for p in progs}
    assert by["Salaried"]["ltv_slabs"] == [[30e5, 0.9], [None, 0.8]]
    assert by["Self-Employed Professional"]["max_ltv"] == 0.75 and "ltv_slabs" not in by["Self-Employed Professional"]


# ------------------------------------------------------------------ the rules engine sees the new details
def test_on_the_typed_case_reaches_more_rules(on, monkeypatch):
    prog = Program(id="t", lender="Testco", name="LAP", loan_type="LAP", min_cibil=700, no_bounces=True,
                   min_business_years=3, max_ltv=0.6, foir=0.6, roi=10, tenure_years=15)
    monkeypatch.setattr(le, "programs_for", lambda lt: [prog])
    monkeypatch.setattr(le, "_key", lambda n: n.lower())
    r = le.evaluate_lender(FIELDS, "Testco", "existing LAP, no bounces")
    got = {c.split(":")[0] for c in r["checked"]}
    res = {c["criterion"]: c["result"] for c in rules.evaluate(prog, le.case_from_profile(FIELDS, ""))["checks"]}
    assert {"Bounces", "Business vintage", "LTV"} <= got
    assert res["Bounces"] == rules.PASS and res["Business vintage"] == rules.PASS and res["LTV"] == rules.PASS


def test_off_the_same_lender_cannot_check_those_details(monkeypatch):
    prog = Program(id="t", lender="Testco", name="LAP", loan_type="LAP", min_cibil=700, no_bounces=True,
                   min_business_years=3, max_ltv=0.6, foir=0.6, roi=10, tenure_years=15)
    res = {c["criterion"]: c["result"] for c in rules.evaluate(prog, le.case_from_profile(FIELDS, "no bounces"))["checks"]}
    assert res["Bounces"] == rules.UNKNOWN and res["Business vintage"] == rules.UNKNOWN and res["LTV"] == rules.UNKNOWN
