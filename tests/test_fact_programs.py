"""Lender programs built from approved policy facts: values read safely, the cautious rules (no condition-specific,
conflicting or one-profile rules), hand-written files win, and the rules engine then uses the programs."""
from contextlib import closing

import pytest

import app.services.fact_programs as fp
from app.rag import lender_eligibility, policies
from app.services import policy_facts


def F(fact, value, cond="", lender="Testco Finance", product="Home Loan", eff=None):
    return {"lender": lender, "product": product, "fact": fact, "value": value, "customer_category": cond,
            "effective_from": eff}


def test_values_are_read_safely():
    assert fp.parse("min_cibil", "CIBIL 650+") == {"min_cibil": 650}
    assert fp.parse("min_cibil", "670+/675+") == {"min_cibil": 675}
    assert fp.parse("foir", "FOIR up to 60%") == {"foir": 0.6}
    assert fp.parse("ltv", "Residential :70%") == {"max_ltv": 0.7}
    assert fp.parse("ltv", "70% / 60%") == {}                                  # two values: not used
    # the cautious (higher) rate for the EMI; the range itself is the lender term of checkpoint 10 (21-point checklist)
    assert fp.parse("roi", "11% - 14%") == {"roi": 14.0, "roi_min": 11.0, "roi_max": 14.0}
    assert fp.parse("max_amount", "20 lacs to 2 Cr") == {"amount_max": 2e7}
    assert fp.parse("min_amount", "₹7 lakh–₹50 lakh") == {"amount_min": 7e5}
    assert fp.parse("min_income", "₹20,000 net salary") == {"min_monthly_income": 20000}
    assert fp.parse("min_income", "3 lakh p.a.") == {"min_monthly_income": 25000}
    assert fp.parse("age", "21-60 years") == {"age_min": 21, "age_max": 60}
    assert fp.parse("age", "max 65 years") == {"age_max": 65}
    assert fp.parse("tenure", "Up to 15 years") == {"tenure_years": 15.0}
    assert fp.parse("tenure", "104,156,234 and 313 days") == {"tenure_years": 0.86}
    assert fp.parse("min_cibil", "good score") == {} and fp.parse("foir", "standard norms") == {}


GOOD = [F("min_cibil", "700+"), F("foir", "60%"), F("ltv", "75%"), F("max_amount", "Up to 2 Cr"), F("roi", "9.5%")]


def test_a_general_program():
    progs, report = fp.build(GOOD, set())
    [p] = progs
    assert p["lender"] == "Testco Finance" and p["loan_type"] == "Home Loan" and "profiles" not in p
    assert (p["min_cibil"], p["foir"], p["max_ltv"], p["amount_max"], p["roi"]) == (700, 0.6, 0.75, 2e7, 9.5)
    assert p["source"] == "Approved policy facts (5)" and not report
    policies.parse_policy(fp.yaml.safe_dump({"lender": "x", "programs": progs}))          # a valid policy file


def test_too_few_criteria_is_not_a_program():
    progs, report = fp.build([F("min_cibil", "700+"), F("roi", "9%")], set())
    assert progs == [] and "needs a minimum CIBIL and two more criteria" in report[0]


def test_condition_specific_values_are_left_for_a_hand_written_rule():
    progs, report = fp.build(GOOD + [F("ltv", "50%", "Industrial")], set())
    assert progs[0]["max_ltv"] == 0.75 and any("applies only to 'Industrial'" in r for r in report)


def test_conflicting_values_are_not_used():
    progs, report = fp.build(GOOD + [F("foir", "55%")], set())
    assert "foir" not in progs[0] and any("different values" in r for r in report)


def test_profile_programs_only_when_every_profile_is_covered():
    base = [F("foir", "60%"), F("max_amount", "2 Cr")]
    both, _ = fp.build(base + [F("min_cibil", "700+", "Salaried"), F("min_cibil", "675+", "Self-employed")], set())
    assert sorted((p["profiles"][0], p["min_cibil"]) for p in both) == [("Salaried", 700), ("Self-Employed Professional", 675)]
    one, report = fp.build(base + [F("min_cibil", "700+", "Salaried")], set())
    assert one == [] and any("would reject the other customers" in r for r in report)


def test_hand_written_files_and_other_products_win():
    assert fp.build(GOOD, {("testcofinance", "Home Loan")})[0] == []
    progs, report = fp.build([dict(f, product="Gold Loan") for f in GOOD], set())
    assert progs == [] and "not a questionnaire loan type" in report[0]


def test_one_lender_written_several_ways_is_one_program():
    facts = [F("min_cibil", "700+", lender="DBS Bank India"), F("foir", "60%", lender="DBS Bank India Ltd"),
             F("ltv", "75%", lender="DBS Bank India Ltd.")]
    progs, report = fp.build(facts, set())
    [p] = progs                                                               # one program, all three criteria
    assert (p["min_cibil"], p["foir"], p["max_ltv"]) == (700, 0.6, 0.75) and p["source"] == "Approved policy facts (3)"
    assert any("read as one lender" in r for r in report)
    split = fp.build([F("min_cibil", "700+", lender="DBS Bank India"), F("foir", "70%", lender="DBS Bank India Ltd"),
                      F("foir", "60%", lender="DBS Bank India")], set())[1]
    assert any("foir has different values" in r for r in split)               # a conflict across spellings is seen


def test_a_known_bank_is_named_canonically_and_different_lenders_stay_apart():
    progs, _ = fp.build([dict(f, lender="HDFC Bank Ltd") for f in GOOD], set())
    assert progs[0]["lender"] == "HDFC Bank"
    assert fp.lender_group("Testco Housing Finance") != fp.lender_group("Testco Finance")    # the words that matter stay
    from app.services.banker_directory import canonical_lender                              # a known bank: the app's list
    assert (fp.lender_group("Bajaj Housing Finance") == fp.lender_group("Bajaj Finance")) == \
        (canonical_lender("Bajaj Housing Finance")[0] == canonical_lender("Bajaj Finance")[0])
    assert fp.lender_group("Cholamandalam Investment & Finance Co. Ltd.") == \
        fp.lender_group("CHOLAMANDALAM INVESTMENT AND FINANCE CO Ltd")
    assert fp.lender_group("MAHINDRA_HOME_FINANCE") == fp.lender_group("Mahindra Home Finance")


def test_a_hand_written_file_wins_under_another_spelling():
    assert fp.build([dict(f, lender="Testco Finance Ltd") for f in GOOD], {(fp.lender_group("Testco Finance"), "Home Loan")})[0] == []


def test_everyone_and_sal_are_read_as_the_customers_they_mean():
    assert fp.profile_of("Everyone") == "" and fp.profile_of("All customers") == "" and fp.profile_of("Salaried & Self-employed") == ""
    assert fp.profile_of("SAL") == fp.SALARIED and fp.profile_of("Bank Salaried") == fp.SALARIED
    assert fp.profile_of("NA") is None                                        # a legal category, not a profile
    assert fp.profile_of("Residential") is None and fp.profile_of("Salary account holders") == fp.SALARIED
    progs, report = fp.build([F("min_cibil", "700+", "Everyone"), F("foir", "60%"), F("ltv", "75%", "everyone")], set())
    assert progs and "profiles" not in progs[0] and not any("applies only to" in r for r in report)


@pytest.fixture
def approved_facts():
    rows = [("Testco Finance", "testcofinance", "Home Loan", f["fact"], f["value"]) for f in GOOD]
    with closing(policy_facts._db()) as db:
        db.executemany("INSERT INTO policy_facts(lender, lender_key, product, fact, value, status, source) "
                       "VALUES (?,?,?,?,?, 'approved', 'test')", rows)
        db.commit()
    yield
    with closing(policy_facts._db()) as db:
        db.execute("DELETE FROM policy_facts WHERE source='test'")
        db.commit()
    fp.rebuild()


def test_rebuild_feeds_the_rules_engine(approved_facts):
    preview = fp.rebuild(write=False)
    assert preview["programs"] == 1 and preview["built"] == ["Testco Finance / Home Loan (from approved policy facts)"]
    r = fp.rebuild()
    assert r["programs"] == 1 and (fp.get_settings().policy_dir / fp.FILE_NAME).exists()
    fields = {"loan_type": "Home Loan", "employment": "Salaried", "monthly_income": "₹2,00,000",
              "loan_amount": "₹50,00,000", "cibil": "760", "existing_emi": "None", "property_value": "₹1,00,00,000"}
    ok = lender_eligibility.evaluate_lender(fields, "Testco Finance")
    # the program is used: nothing fails and CIBIL passes; overdue / settled stay open until the CIBIL report
    # is pulled, so the engine says a detail is missing rather than "rules not loaded"
    assert ok["outcome"] == lender_eligibility.MISSING and ok["failed"] == []
    assert ok["source"] == "Approved policy facts (5)" and "from approved policy facts" in ok["program"]
    low = lender_eligibility.evaluate_lender({**fields, "cibil": "650"}, "Testco Finance")
    assert low["outcome"] == lender_eligibility.NOT_ELIGIBLE


def test_rebuild_removes_the_file_when_nothing_qualifies():
    fp.rebuild()
    assert not (fp.get_settings().policy_dir / fp.FILE_NAME).exists()


def test_regulator_ceilings_public_values_and_amount_slabs_are_not_lender_rules():
    rbi = dict(F("ltv", "90%"), source_type="regulator")                     # an RBI ceiling for every lender
    blog = dict(F("foir", "70%"), source_type="public")                       # a third-party article only
    slab = dict(F("ltv", "80%"), amount_max=3e6)                              # one loan-amount slab
    progs, report = fp.build([F("min_cibil", "700+"), F("max_amount", "Up to 2 Cr"), rbi, blog, slab], set())
    assert progs == []                                                        # CIBIL + amount only: too few criteria
    assert any("regulator's ceiling" in r for r in report) and any("public (non-official)" in r for r in report)
    assert any("one loan-amount slab" in r for r in report)
    progs, _ = fp.build(GOOD + [rbi], set())
    assert progs[0]["max_ltv"] == 0.75                                        # the lender's own 75%, not RBI's 90%
