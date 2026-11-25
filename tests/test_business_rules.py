"""Lender rules for the four business loans (NEW_LOAN_TYPES.md section 6): the new fact kinds are read into rules
(minimum DSCR, minimum promoter contribution, LTV by asset condition, machine age at loan end, CGTMSE, Udyam class),
the rules engine checks them against the code's figures, a missing figure is unknown (never a pass), and the CGTMSE
ceiling comes from an approved scheme fact when there is one. Fictitious lenders only."""
from datetime import date

import pytest

from app.core.config import get_settings
from app.rag import business_figures as bf
from app.rag import rules
from app.rag.policies import Program
from app.services import fact_programs, policy_facts
from app.services.banker_directory import fact_product
from tests.test_business_intake import walk


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setattr(get_settings(), "new_loan_types", "on")


@pytest.fixture
def clean():
    yield
    policy_facts.delete([f["fact_id"] for f in policy_facts.listing()])


def program(loan_type, **rule):
    return Program(id="t", lender="Test Bank", name="t", loan_type=loan_type, **rule)


def checks(p, case):
    return {c["criterion"]: (c["result"], c["detail"]) for c in rules.evaluate(p, case)["checks"]}


# ------------------------------------------------------------------ reading fact values
@pytest.mark.parametrize("fact,value,want", [
    ("min_dscr", "1.25", {"min_dscr": 1.25}),
    ("min_dscr", "1.25x", {"min_dscr": 1.25}),
    ("min_dscr", "1.2 to 1.5", {}),                       # two values: not read
    ("min_dscr", "125", {}),                              # not a ratio
    ("min_promoter_share", "25%", {"min_promoter_share": 0.25}),
    ("min_promoter_share", "25", {}),                     # no % sign: not read
    ("ltv_by_condition", "New 85%, Used 65%", {"max_ltv_by_condition": (("New", 0.85), ("Used", 0.65))}),
    ("ltv_by_condition", "new machines: up to 80% / refurbished 60%",
     {"max_ltv_by_condition": (("New", 0.8), ("Refurbished", 0.6))}),
    ("ltv_by_condition", "New 85%, Old 60%", {}),         # one part not read: the whole value is not used
    ("ltv_by_condition", "85%", {}),                      # no condition
    ("max_asset_age", "15", {"max_asset_age_at_maturity": 15}),
    ("max_asset_age", "15 years", {"max_asset_age_at_maturity": 15}),
    ("max_asset_age", "100", {}),
    ("cgtmse_accepted", "Yes", {"cgtmse_accepted": True}),
    ("cgtmse_accepted", "No", {"cgtmse_accepted": False}),
    ("cgtmse_accepted", "Sometimes", {}),
    ("udyam_classes", "Micro, Small", {"udyam_classes": ("Micro", "Small")}),
    ("udyam_classes", "Micro, Tiny", {}),
])
def test_each_new_fact_kind_is_read_only_when_safe(fact, value, want):
    assert fact_programs.parse(fact, value) == want


def _fact(fact, value, product="MSME Loan", lender="Test Bank"):
    return {"lender": lender, "product": product, "fact": fact, "value": value, "customer_category": "",
            "effective_from": "2026-11-01", "source_type": ""}


def test_a_business_program_is_built_from_cibil_and_two_business_criteria(on):
    facts = [_fact("min_cibil", "700"), _fact("min_dscr", "1.3"), _fact("min_promoter_share", "20%"),
             _fact("udyam_classes", "Micro, Small"), _fact("cgtmse_accepted", "Yes"),
             _fact("ltv_by_condition", "New 80%, Used 60%", product="Machinery Loan"),
             _fact("max_asset_age", "15", product="Machinery Loan"), _fact("min_cibil", "720", product="Machinery Loan")]
    programs, report = fact_programs.build(facts, set())
    by_type = {p["loan_type"]: Program(**p) for p in programs}
    msme = by_type["MSME Loan"]
    assert (msme.min_cibil, msme.min_dscr, msme.min_promoter_share) == (700, 1.3, 0.2)
    assert msme.udyam_classes == ["Micro", "Small"] and msme.cgtmse_accepted is True
    mach = by_type["Machinery Loan"]
    assert mach.max_ltv_by_condition == {"New": 0.8, "Used": 0.6} and mach.max_asset_age_at_maturity == 15
    assert not [r for r in report if "needs a minimum CIBIL" in r]


def test_a_scheme_ceiling_never_becomes_a_lender_program(on):
    facts = [_fact("cgtmse_ceiling", "10 crore", lender="CGTMSE"), _fact("min_cibil", "700", lender="CGTMSE")]
    programs, report = fact_programs.build(facts, set())
    assert programs == [] and any("needs a minimum CIBIL" in r for r in report)


# ------------------------------------------------------------------ checks against the code's figures
def test_dscr_and_promoter_share_are_checked_against_the_project_figures(on):
    case, _, _ = walk("Project Finance")
    x = bf.rule_inputs(case)
    # tests/test_business_figures.py works these by hand: DSCR 7.96, promoter share 1.7 cr ÷ 6.5 cr = 26.2%
    assert x["dscr"] == 7.96 and x["own_share"] == 0.262
    c = checks(program("Project Finance", min_dscr=1.25, min_promoter_share=0.25), case)
    assert c["DSCR"][0] == rules.PASS and "7.96 meets the minimum 1.25" in c["DSCR"][1]
    assert c["Promoter contribution"] == (rules.PASS, "26.2% of the cost meets the minimum 25%")
    c = checks(program("Project Finance", min_dscr=8.0, min_promoter_share=0.30), case)
    assert c["DSCR"][0] == rules.FAIL and c["Promoter contribution"][0] == rules.FAIL
    assert rules.evaluate(program("Project Finance", min_promoter_share=0.30), case)["status"] == "Not Suitable"


def test_a_figure_the_answers_do_not_give_is_unknown_never_a_pass(on):
    case, _, _ = walk("Project Finance")
    case = {k: v for k, v in case.items() if k != "cfads"}            # no cash-for-repayment figure: no DSCR
    c = checks(program("Project Finance", min_dscr=1.25), case)
    assert c["DSCR"][0] == rules.UNKNOWN and "not worked out" in c["DSCR"][1]


def test_ltv_is_read_for_the_assets_condition(on):
    new, _, _ = walk("Machinery Loan")                                  # a new machine
    used, _, _ = walk("Machinery Loan", {"mach_request": "Used machine", "mach_purpose": "Other", "valuation": "45 lakh"})
    assert bf.asset_condition(new) == "New" and bf.asset_condition(used) == "Used"
    ltv_new = bf.rule_inputs(new)["ltv"]
    p = program("Machinery Loan", max_ltv_by_condition={"New": 0.9, "Used": 0.5})
    assert checks(p, new)["LTV for the asset's condition"][0] == (rules.PASS if ltv_new <= 0.9 else rules.FAIL)
    ltv_used = bf.rule_inputs(used)["ltv"]
    assert ltv_used > 0.5
    assert checks(p, used)["LTV for the asset's condition"][0] == rules.FAIL
    only_new = program("Machinery Loan", max_ltv_by_condition={"New": 0.9})
    assert checks(only_new, used)["LTV for the asset's condition"] == (
        rules.UNKNOWN, "The lender's LTV for used assets is not loaded")


def test_refurbished_medical_equipment_uses_the_refurbished_ltv(on):
    case, _, _ = walk("Medical Equipment Loan", {"med_cond": "Refurbished", "valuation": "Do Not Know"})
    assert bf.asset_condition(case) == "Refurbished"
    c = checks(program("Medical Equipment Loan", max_ltv_by_condition={"New": 0.9, "Refurbished": 0.6}), case)
    assert "refurbished" in c["LTV for the asset's condition"][1]


def test_machine_age_at_loan_end(on):
    case, _, _ = walk("Machinery Loan", {"mach_request": "Used machine", "mach_purpose": "Other", "mfg_year": "2016"})
    age = bf.rule_inputs(case)["asset_age_at_end"]
    # made 2016, tenure 60 months: (this year − 2016) + 5
    assert age == date.today().year - 2016 + 5
    assert checks(program("Machinery Loan", max_asset_age_at_maturity=age), case)["Machine age at loan end"][0] == rules.PASS
    assert checks(program("Machinery Loan", max_asset_age_at_maturity=age - 1), case)["Machine age at loan end"][0] == rules.FAIL


def test_udyam_class_and_cgtmse(on):
    case, _, _ = walk("MSME Loan", {"udyam_class": "Medium", "collateral_free": "Yes, without collateral"})
    c = checks(program("MSME Loan", udyam_classes=["Micro", "Small"], cgtmse_accepted=False), case)
    assert c["Udyam class"][0] == rules.FAIL
    assert c["CGTMSE"][0] == rules.DEV                                    # unsecured needs another route there
    case["udyam_class"] = "Do Not Know"
    assert checks(program("MSME Loan", udyam_classes=["Micro"]), case)["Udyam class"][0] == rules.UNKNOWN
    case["collateral_free"] = "No, collateral is available"            # CGTMSE does not matter then
    assert "CGTMSE" not in checks(program("MSME Loan", cgtmse_accepted=False), case)


def test_off_or_without_these_rules_nothing_is_added(on, monkeypatch):
    case, _, _ = walk("MSME Loan")
    plain = program("MSME Loan", min_cibil=650)
    assert rules.business_checks(plain, case) == []
    ruled = program("MSME Loan", min_dscr=1.25)
    assert rules.business_checks(ruled, case)
    monkeypatch.setattr(get_settings(), "new_loan_types", "off")
    assert rules.business_checks(ruled, case) == []


# ------------------------------------------------------------------ the CGTMSE ceiling from an approved fact
def test_the_cgtmse_ceiling_is_an_assumption_until_an_admin_approves_the_scheme_fact(on, clean):
    case, _, _ = walk("MSME Loan", {"udyam_class": "Micro", "collateral_free": "Yes, without collateral",
                                    "loan_amount": "6 crore"})
    assert bf.cgtmse_ceiling() == bf.CGTMSE_CEILING
    assert bf.cgtmse_screen(case)[0] == "Looks eligible to be screened"       # 6 cr within the assumed 10 cr
    policy_facts.import_csv("lender,product,fact,value,effective_from,source,source_type,source_url\n"
                            "CGTMSE,MSME Loan,cgtmse_ceiling,5 crore,2026-01-01,Scheme circular,regulator,"
                            "https://www.cgtmse.in/\n")
    assert bf.cgtmse_ceiling() == bf.CGTMSE_CEILING                          # pending: not used
    policy_facts.approve([f["fact_id"] for f in policy_facts.listing("pending")])
    ceiling, label = bf.cgtmse_ceiling()
    assert ceiling == 5e7 and "approved fact" in label and "2026-01-01" in label
    result, why = bf.cgtmse_screen(case)
    assert result == "Above the ceiling" and "approved fact" in why


# ------------------------------------------------------------------ facts are filed under the new types
def test_facts_for_the_new_types_keep_their_product(on, clean):
    assert fact_product("MSME Loan") == "MSME Loan" and fact_product("medical equipment loan") == "Medical Equipment Loan"
    assert fact_product("HL") == "Home Loan"                                   # anything else as before
    policy_facts.import_csv("lender,product,fact,value\nTest Bank,MSME Loan,min_dscr,1.3\n")
    assert [f["product"] for f in policy_facts.listing("pending")] == ["MSME Loan"]


def test_off_the_new_type_names_are_read_as_before(monkeypatch):
    monkeypatch.setattr(get_settings(), "new_loan_types", "off")
    assert fact_product("MSME Loan") == "Business Loan"
