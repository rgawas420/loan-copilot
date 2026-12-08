"""Lender screening in the matching pipeline (LENDER_RULES_PROMPT.md Stage 3): each lender's class against the
existing hard checks, "Why this lender matched", the switch modes, who sees what, the run log and the Bank Fit
universe. No model call anywhere."""
import json
from contextlib import closing

import pytest

from app.core.config import get_settings
from app.intelligence import bank_case
from app.services import screening, source_policy

CLEAN = {"overdue": "No", "settled": "No", "overdue_6m": "0", "age": "35", "profile": "Salaried"}
PL = {"loan_type": "Personal Loan", "cibil": "780", **CLEAN}
ADMIN = {"id": 1, "role": "admin"}
PARTNER = {"id": 2, "role": "user", "account_type": "partner"}
CUSTOMER = {"id": 3, "role": "user", "account_type": "customer"}


def prog(lender, status="Strong Match", checks=None, program=None):
    return {"lender": lender, "program": program or f"{lender} plan", "status": status, "checks": checks or []}


@pytest.fixture
def active(monkeypatch):
    """Every seeded rule and list approved; the switch at admin."""
    screening.init_db()
    with closing(screening._conn()) as c:
        c.execute("DELETE FROM sr_items")
        c.execute("DELETE FROM sr_runs")
        c.commit()
    screening.seed()
    for kind in ("set", "rule"):
        for i in screening.list_items(kind, "draft"):
            screening.approve(i["id"])
    monkeypatch.setattr(get_settings(), "lender_rules", "admin")
    monkeypatch.setattr(screening, "_facts_lenders", lambda lt: set())
    return screening


def by_name(res):
    return {l["lender"]: l for l in res["lenders"]}


def runs():
    with closing(screening._conn()) as c:
        return [dict(r) for r in c.execute("SELECT * FROM sr_runs ORDER BY id")]


# ---------------------------------------------------------------------------------------------- classes
def test_classes_follow_the_hard_checks(active):
    comparison = [prog("HDFC Bank"),
                  prog("ICICI Bank", "Possible - Credit Check Required",
                       [{"criterion": "Employer category", "result": "unknown", "detail": "Not known yet"}]),
                  prog("Axis Bank", "Not Suitable", [{"criterion": "FOIR", "result": "fail", "detail": "72% > 60%"}])]
    res = active.screen(PL, comparison=comparison)
    got = by_name(res)
    assert got["HDFC Bank"]["class"] == screening.SCREENING_OPTION and got["HDFC Bank"]["to_verify"] == []
    assert got["ICICI Bank"]["class"] == screening.VERIFY
    assert "Employer category: Not known yet" in got["ICICI Bank"]["to_verify"]
    assert "Axis Bank" not in got                                   # its own program failed: never lifted
    axis = next(n for n in res["not_shown"] if n["lender"] == "Axis Bank")
    assert axis["checks"] == ["FOIR"]
    kotak = got["Kotak Mahindra Bank"]                               # prime list, no program loaded
    assert kotak["class"] == screening.VERIFY and kotak["loaded"] is False
    assert any("policy is not loaded" in v for v in kotak["to_verify"])
    assert res["groups"][screening.SCREENING_OPTION][0] == "HDFC Bank"


def test_a_lender_from_the_all_products_list_only_needs_its_product_confirmed(active):
    res = active.screen({"loan_type": "Home Loan", "cibil": "780", **CLEAN, "prop_type": "Flat", "legal_cat": "NA-TP"},
                        comparison=[])
    deutsche = by_name(res)["Deutsche Bank"]                         # prime 9, not on the prime HL list
    assert any(v.startswith("Product and lender-code availability") for v in deutsche["to_verify"])
    sbi = by_name(res)["State Bank of India"]                        # on the prime HL list
    assert not any(v.startswith("Product and lender-code") for v in sbi["to_verify"])


def test_why_this_lender_matched(active):
    res = active.screen(PL, comparison=[prog("HDFC Bank")])
    why = by_name(res)["HDFC Bank"]["why"]
    prime = next(w for w in why if w["rule"].startswith("CIBIL 750+ with a clean history: prime screening"))
    assert "CIBIL score at least 750 (case: 780)" in prime["met"]
    assert "Settled or written-off account: No" in prime["met"]
    assert prime["unknown"] == []


def test_deviation_lenders_are_never_a_plain_option(active):
    case = {"loan_type": "Home Loan", "cibil": "640", **CLEAN, "prop_type": "Flat", "legal_cat": "NA-TP"}
    res = active.screen(case, comparison=[prog("Equitas Small Finance Bank")])
    eq = by_name(res)["Equitas Small Finance Bank"]
    assert eq["class"] == screening.DEVIATION
    assert "Credit deviation approval from the lender" in eq["to_verify"]


def test_property_is_a_confirmation_never_a_reason_to_hide(active):
    case = {"loan_type": "Home Loan", "cibil": "780", **CLEAN, "prop_type": "Flat", "legal_cat": "Gram Panchayat"}
    res = active.screen(case, comparison=[prog("HDFC Bank")])
    hdfc = by_name(res)["HDFC Bank"]
    assert hdfc["class"] == screening.VERIFY                          # program passed, property not confirmed
    assert any(v.startswith("Property eligibility confirmation required") for v in hdfc["to_verify"])
    unknown = active.screen({"loan_type": "Home Loan", "cibil": "780", **CLEAN}, comparison=[])
    assert all(any("Property eligibility confirmation required" in v for v in l["to_verify"])
               for l in unknown["lenders"])


def test_a_missing_answer_never_shows_or_hides_a_lender(active):
    res = active.screen({"loan_type": "Personal Loan", "cibil": "780"}, comparison=[])
    assert res["lenders"] == [] and res["not_shown"] == []
    assert any(r["outcome"] == "needs answers" and r["unknown"] for r in res["rules"])


# ---------------------------------------------------------------------------------------------- modes and who sees it
def test_off_runs_nothing(active, monkeypatch):
    monkeypatch.setattr(get_settings(), "lender_rules", "off")
    assert screening.for_result(PL, comparison=[]) is None and runs() == []


def test_shadow_logs_and_shows_nothing(active, monkeypatch):
    monkeypatch.setattr(get_settings(), "lender_rules", "shadow")
    assert screening.for_result(PL, comparison=[prog("HDFC Bank")]) is None
    logged = runs()
    assert len(logged) == 1 and logged[0]["mode"] == "shadow"
    details = json.loads(logged[0]["details"])
    assert details["rules"]["CIBIL_750_CLEAN"] == "match"
    assert details["classes"]["HDFC Bank"] == screening.SCREENING_OPTION
    assert "780" not in logged[0]["details"]                        # no answers in the log


def test_admin_mode_is_for_admins_only(active):
    block = screening.for_result(PL, comparison=[prog("Axis Bank", "Not Suitable",
                                                      [{"criterion": "FOIR", "result": "fail", "detail": ""}])])
    assert block["mode"] == "admin"
    result = {"status": "Strong Match", "screening": block}
    assert source_policy.result_for(ADMIN, result)["screening"]["not_shown"]
    assert "screening" not in source_policy.result_for(PARTNER, result)


def test_on_mode_partners_see_it_without_the_not_shown_list_and_customers_never(active, monkeypatch):
    monkeypatch.setattr(get_settings(), "lender_rules", "on")
    monkeypatch.setattr(get_settings(), "account_types", "on")
    block = screening.for_result(PL, comparison=[])
    result = {"status": "Strong Match", "screening": block}
    seen = source_policy.result_for(PARTNER, result)["screening"]
    assert seen["lenders"] and "not_shown" not in seen
    assert seen["disclaimer"] == "Indicative only. The lender makes the final decision."
    assert "screening" not in source_policy.result_for(CUSTOMER, result)
    saved = source_policy.conversation_for(PARTNER, {"messages": [{"role": "assistant", "result": result}]})
    assert "not_shown" not in saved["messages"][0]["result"]["screening"]


def test_the_recommendation_carries_it(active, monkeypatch):
    from app.rag import workflow
    monkeypatch.setattr(get_settings(), "bank_compare", "off")
    out = workflow._finish({"status": "Strong Match", "evidence_source": "structured_policy", "comparison": []},
                           {**PL, "loan_amount": "5 lakh", "net_salary": "80000", "existing_emi": "0"})
    assert out["screening"]["loan_type"] == "Personal Loan"
    assert "Tata Capital" in out["screening"]["groups"][screening.VERIFY]


def test_screened_lenders_join_the_bank_fit_universe_without_rules():
    uni = {l.name: l for l in bank_case.universe("Personal Loan", screened=["Poonawalla Fincorp"], with_facts=False)}
    assert bank_case.SCREENING in uni["Poonawalla Fincorp"].found_in
    assert not uni["Poonawalla Fincorp"].has_rules                   # no Fit Score from a screening list


# ---------------------------------------------------------------------------------------------- Stage 4 panels
def test_cibil_call_panel(active):
    case = {"loan_type": "Home Loan", "cibil": "640", **CLEAN, "settled": "Yes", "overdue_6m": "2", "max_dpd_6m": "30",
            "prop_type": "Flat", "legal_cat": "NA-TP"}
    panel = active.screen(case, comparison=[])["cibil_call_panel"]
    assert panel["band"]["action"] == "Flexible-credit screening"
    assert panel["issues"] == ["DPD in the credit history", "Settled or written-off account"]
    status = {c["name"]: c["status"] for c in panel["checks"]}
    assert len(status) == 6 and status["Active overdue"] == "None found"
    assert status["Highest DPD (last 6 months)"] == "Found" and status["Date of the last DPD"] == "Not known"
    floors = {l["lender"]: l["floor"] for l in panel["lenders"]}
    assert floors["Muthoot Housing Finance"] == "CIBIL 550+"
    assert floors["Arka Fincap"] == "No floor in the source list"            # never an invented threshold
    assert "KIFS Housing Finance" not in floors                              # 650 floor: not a CIBIL Call option
    clean = active.screen({**PL, "cibil": "780"}, comparison=[])
    assert "cibil_call_panel" not in clean and clean["cibil_call"] is False


def test_special_requirement_rows_keep_each_lists_own_product(active):
    case = {"loan_type": "Home Loan", "cibil": "720", **CLEAN, "hl_od": "Yes", "prop_type": "Flat", "legal_cat": "NA-TP"}
    special = active.screen(case, comparison=[])["special"]
    od = next(s for s in special if s["rule"] == "Home Loan overdraft")
    axis = next(l for l in od["lenders"] if l["lender"] == "Axis Bank")
    assert axis["product"] == "Super Saver Home Loan"                        # not ASHA from the affordable list
    central = next(l for l in od["lenders"] if l["lender"] == "Central Bank of India")
    assert central["condition"].count("requires confirmation") == 1


def test_age_panel_with_each_loaded_programs_longest_tenure(active, monkeypatch):
    from datetime import date
    from app.rag import policies
    p = policies.Program(id="t1", lender="HDFC Bank", name="HDFC Home Loan", loan_type="Home Loan", foir=0.5, roi=9,
                         tenure_years=30, policy_last_verified=date(2026, 12, 1), age_max_at_maturity=75)
    monkeypatch.setattr(policies, "programs_for", lambda lt: [p] if lt == "Home Loan" else [])
    case = {"loan_type": "Home Loan", "cibil": "780", **CLEAN, "age": "66", "prop_type": "Flat", "legal_cat": "NA-TP"}
    age = active.screen(case, comparison=[])["age"]
    assert age["applicant"] is True and age["coapplicant"] is False
    assert age["tenure"] == [{"lender": "HDFC Bank", "program": "HDFC Home Loan", "years": 9,
                              "basis": "age 75 at maturity, up to 30 years"}]
