"""Lender screening rules (LENDER_RULES_PROMPT.md Stage 1): the three-valued evaluator, each seeded rule, the store's
lifecycle and seeding, and the fixes the audit asked for first (CIBIL -1 / 0 is NTC, the HFCs apart from their
parents' names). No model call anywhere."""
from contextlib import closing
from datetime import date

import pytest

from app.core.config import get_settings
from app.rag import entities, rules, screening_eval as ev, screening_seed as seed
from app.rag.eligibility import cibil_reading
from app.rag.policies import Program
from app.services import screening

CLEAN = {"overdue": "No", "settled": "No", "overdue_6m": "0", "age": "35"}


def _c(field, op, value=None):
    return {"field": field, "op": op, "value": value}


def _sets():
    return {s["key"]: s for s in seed.all_sets()}


def run(case, loan_type=""):
    return ev.screen(case, seed.RULES, _sets(), loan_type)


def outcome(res, key):
    return next((r["outcome"] for r in res["rules"] if r["key"] == key), None)


def names(res):
    return {l["lender"] for l in res["lenders"]}


# ---------------------------------------------------------------------------------------------- CIBIL reading
@pytest.mark.parametrize("answer, want", [("780", (780, "score")), ("-1", (None, "ntc")), ("0", (None, "ntc")),
                                          ("NTC", (None, "ntc")), ("Customer is new to credit", (None, "ntc")),
                                          ("Not Checked", (None, "unknown")), ("Do Not Know", (None, "unknown")),
                                          ("", (None, "unknown")), (None, (None, "unknown"))])
def test_cibil_reading(answer, want):
    assert cibil_reading(answer) == want


def test_ntc_is_unknown_in_the_rules_engine_never_a_fail():
    p = Program(id="1", lender="X", name="X PL", loan_type="Personal Loan", foir=0.55, roi=12, tenure_years=5,
                policy_last_verified=date(2026, 10, 1), min_cibil=700)
    for cibil in ("-1", "0"):
        got = rules.evaluate(p, {"loan_type": "Personal Loan", "cibil": cibil, **CLEAN}, date(2026, 12, 8))
        check = next(c for c in got["checks"] if c["criterion"] == "CIBIL")
        assert check["result"] == rules.UNKNOWN and "New to credit" in check["detail"]
        assert got["status"] != "Not Suitable"


def test_the_housing_finance_companies_are_apart_from_their_parents():
    assert entities.find_banks("Muthoot Homefin India Ltd") == ["Muthoot Housing Finance"]
    assert entities.find_banks("Muthoot Finance gold loan") == ["Muthoot Finance"]
    assert entities.find_banks("MAS Rural Housing and Mortgage Finance") == ["MAS Rural Housing Finance"]
    assert entities.find_banks("MAS Financial Services") == ["MAS Financial Services"]
    assert entities.find_banks("Bajaj Housing Finance") == ["Bajaj Housing Finance"]
    assert entities.find_banks("Bajaj Finance personal loan") == ["Bajaj Finserv"]


# ---------------------------------------------------------------------------------------------- operators
F = {"n": 10, "b": True, "f": False, "t": "Salaried", "u": None}


@pytest.mark.parametrize("op, have, want, got", [
    ("==", 10, 10, True), ("!=", 10, 10, False), (">=", 10, 10, True), (">", 10, 10, False), ("<=", 10, 9, False),
    ("<", 9, 10, True), ("between", 700, [700, 749], True), ("between", 749, [700, 749], True),
    ("between", 750, [700, 749], False), ("in", "salaried", ["Salaried"], True), ("in", "Other", ["Salaried"], False),
    ("==", "Home  loan", "home loan", True), ("==", None, 1, None), (">=", None, 1, None), ("in", None, ["a"], None),
    ("is_unknown", None, None, True), ("is_unknown", 3, None, False), ("is_known", None, None, False),
    (">", "text", 3, None)])
def test_operators(op, have, want, got):
    assert ev._cmp(op, have, want) is got


def test_three_valued_all_and_any():
    t, f, u = _c("b", "==", True), _c("f", "==", True), _c("u", "==", True)
    fact = {"b": True, "f": False, "u": None}
    assert ev.check({"all": [t, t]}, fact) is True
    assert ev.check({"all": [t, f, u]}, fact) is False             # one false part decides "all"
    assert ev.check({"all": [t, u]}, fact) is None
    assert ev.check({"any": [f, t, u]}, fact) is True              # one true part decides "any"
    assert ev.check({"any": [f, u]}, fact) is None
    assert ev.check({"any": [f, f]}, fact) is False
    assert ev.check({"not": u}, fact) is None and ev.check({"not": f}, fact) is True
    assert ev.check({"all": [t, {"any": [f, u]}]}, fact) is None


def test_validate_catches_bad_conditions():
    assert ev.validate({"all": [_c("cibil_score", ">=", 750), _c("has_dpd", "==", False)]}) == []
    assert ev.validate(_c("nope", "==", 1))
    assert ev.validate(_c("cibil_score", "~", 1))
    assert ev.validate(_c("cibil_score", "between", [749, 700]))
    assert ev.validate(_c("has_dpd", "==", "No"))                  # yes / no compared with true / false only
    assert ev.validate(_c("profile", ">", 3))
    assert ev.validate({"all": []}) and ev.validate({"all": [], "any": []})
    for r in seed.RULES:
        assert ev.validate(r["body"]["conditions"]) == [], r["key"]


# ---------------------------------------------------------------------------------------------- facts
def test_facts_read_the_intake_answers():
    f = ev.facts({"loan_type": "New Car", "cibil": "720", "overdue": "Yes", "settled": "No", "overdue_6m": "2",
                  "bt_app_loan": "Yes", "bt_credit_card": "Do Not Know", "age": "40 years"})
    assert f["loan_type"] == "Car Loan" and f["cibil_score"] == 720 and f["has_dpd"] is True
    assert f["active_overdue"] is True and f["settled_or_written_off"] is False
    assert f["pl_app_bt"] is True and f["pl_cc_bt"] is None and f["applicant_age"] == 40
    assert f["cibil_issue"] is True and f["emi_bounce"] is None and f["adverse_remarks"] is None


def test_emi_bounce_and_dpd():
    assert ev.facts({"overdue_6m": "0"})["emi_bounce"] is False           # no payment late: no bounce
    assert ev.facts({"overdue_6m": "0", "bounces_6m": "Yes"})["emi_bounce"] is True
    assert ev.facts({})["has_dpd"] is None
    assert ev.facts({"overdue_6m": "0", "dpd_older": "Yes"})["has_dpd"] is True
    assert ev.facts({"overdue_6m": "0", "dpd_older": "Do Not Know"})["has_dpd"] is None
    assert ev.facts({"overdue_6m": "Do Not Know"})["has_dpd"] is None


# ---------------------------------------------------------------------------------------------- the seeded rules
@pytest.mark.parametrize("score, prime, standard, below, affordable", [
    ("750", "match", "no", "no", "no"), ("749", "no", "match", "no", "match"), ("700", "no", "match", "no", "match"),
    ("699", "no", "no", "match", "match"), ("650", "no", "no", "match", "match")])
def test_cibil_boundaries(score, prime, standard, below, affordable):
    res = run({"loan_type": "Home Loan", "cibil": score, **CLEAN})
    assert (outcome(res, "CIBIL_750_CLEAN"), outcome(res, "CIBIL_700_749_CLEAN"), outcome(res, "CIBIL_BELOW_700"),
            outcome(res, "AFFORDABLE")) == (prime, standard, below, affordable)


def test_750_clean_brings_the_prime_lists():
    res = run({"loan_type": "Home Loan", "cibil": "780", **CLEAN})
    got = names(res)
    assert {"HDFC Bank", "Deutsche Bank", "Bandhan Bank"} <= got                     # the nine (rule 1)
    assert {"State Bank of India", "LIC Housing Finance", "Bajaj Housing Finance"} <= got   # prime HL
    assert "Tata Capital" not in got                                                # prime PL only
    assert res["band"] == {"label": "750-900", "action": "Normal matching"}
    assert res["disclaimer"] == ev.INDICATIVE


def test_750_with_a_settlement_is_not_prime_and_goes_to_cibil_call():
    res = run({"loan_type": "Home Loan", "cibil": "780", **CLEAN, "settled": "Yes"})
    assert outcome(res, "CIBIL_750_CLEAN") == "no" and outcome(res, "ADVERSE_CREDIT") == "match"
    assert res["cibil_call"] and "Equitas Small Finance Bank" in names(res)
    assert "Deutsche Bank" not in names(res)


def test_unknown_history_is_never_a_match():
    res = run({"loan_type": "Home Loan", "cibil": "780"})
    assert outcome(res, "CIBIL_750_CLEAN") == "needs answers"
    missing = next(r["missing"] for r in res["rules"] if r["key"] == "CIBIL_750_CLEAN")
    assert "Current overdue" in missing and "CIBIL score" not in missing
    assert "HDFC Bank" not in names(res)


def test_cibil_call_floors_tiers_and_deviation():
    res = run({"loan_type": "Home Loan", "cibil": "620", **CLEAN})
    by = {l["lender"]: l for l in res["lenders"]}
    assert by["Equitas Small Finance Bank"]["deviation"] is True
    truhome = by["TruHome Finance"]                                  # 630 floor: only via the affordable list
    assert truhome["deviation"] is False and "CIBIL Call" not in str(truhome["why"])
    assert any("needs CIBIL 630+" in n for n in truhome["notes"])
    assert any("needs CIBIL 700+" in n for n in by["Mahindra Rural Housing Finance"]["notes"])   # via affordable HL
    out = {e["lender"] for e in run({"loan_type": "LAP", "cibil": "620", **CLEAN})["excluded"]}
    assert "Mahindra Rural Housing Finance" in out                  # 700+ floor, on no LAP list
    assert "Sundaram Home Finance" not in out and "Muthoot Housing Finance" in by   # 600 and 550 floors
    assert res["band"]["action"] == "Flexible-credit screening"
    lap_only = run({"loan_type": "Home Loan", "cibil": "680", **CLEAN})
    assert "Anand Rathi Global Finance" not in names(lap_only)      # LAP only in the master list
    assert "Anand Rathi Global Finance" in names(run({"loan_type": "LAP", "cibil": "680", **CLEAN}))


def test_a_lender_below_one_lists_floor_but_on_another_list_stays_with_a_note():
    res = run({"loan_type": "Home Loan", "cibil": "620", **CLEAN})
    kifs = next(l for l in res["lenders"] if l["lender"] == "KIFS Housing Finance")   # affordable HL list
    assert any(n.startswith("Not via CIBIL Call") for n in kifs["notes"])
    assert "KIFS Housing Finance" not in {e["lender"] for e in res["excluded"]}


def test_sundaram_is_for_salaried_profiles_and_deviation_only_if_adverse():
    sal = run({"loan_type": "Home Loan", "cibil": "640", **CLEAN, "profile": "Salaried"})
    s = next(l for l in sal["lenders"] if l["lender"] == "Sundaram Home Finance")
    assert s["deviation"] is False
    biz = run({"loan_type": "Home Loan", "cibil": "640", **CLEAN, "profile": "Self-Employed Business"})
    assert "Sundaram Home Finance" in {e["lender"] for e in biz["excluded"]}
    adverse = run({"loan_type": "Home Loan", "cibil": "640", **CLEAN, "profile": "Salaried", "settled": "Yes"})
    assert next(l for l in adverse["lenders"] if l["lender"] == "Sundaram Home Finance")["deviation"] is True


def test_ntc_has_its_own_band_and_is_never_a_low_score():
    for cibil in ("-1", "0"):
        res = run({"loan_type": "Home Loan", "cibil": cibil, **CLEAN})
        assert res["band"] == {"label": "NTC (new to credit)", "action": seed.NTC_ACTION}
        assert outcome(res, "CIBIL_BELOW_700") == "needs answers" and outcome(res, "AFFORDABLE") == "needs answers"
        assert not res["cibil_call"]


def test_personal_loan_special_lists():
    res = run({"loan_type": "Personal Loan", "cibil": "760", **CLEAN, "bt_app_loan": "Yes", "bt_credit_card": "Yes"})
    got = names(res)
    assert {"SMFG India Credit", "L&T Finance", "Piramal Finance", "Utkarsh Small Finance Bank"} <= got
    assert outcome(res, "PL_OD") == "needs answers"                 # asked from Stage 2
    od = run({"loan_type": "Personal Loan", "cibil": "760", **CLEAN, "pl_od": "Yes"})
    assert "Poonawalla Fincorp" in names(od)
    issue = run({"loan_type": "Personal Loan", "cibil": "660", **CLEAN})
    assert outcome(issue, "PL_CIBIL_ISSUE") == "match"
    assert "Utkarsh Small Finance Bank" in names(issue)
    assert "Piramal Finance" in {e["lender"] for e in issue["excluded"]} or \
        any("Not via" in n for l in issue["lenders"] if l["lender"] == "Piramal Finance" for n in l["notes"])
    home = run({"loan_type": "Home Loan", "cibil": "760", **CLEAN, "bt_app_loan": "Yes"})
    assert outcome(home, "PL_APP_LOAN_BT") is None                  # a Personal Loan rule only


def test_home_loan_od():
    res = run({"loan_type": "Home Loan", "cibil": "760", **CLEAN, "hl_od": "Yes"})
    by = {l["lender"]: l for l in res["lenders"]}
    assert "Bank of Baroda" in by and "Ready properties only" in by["Bank of Baroda"]["notes"]
    assert by["Central Bank of India"]["needs_confirmation"]


def test_age_warnings_at_the_edges():
    for age, warned in (("21", False), ("65", False), ("20", True), ("66", True)):
        res = run({"loan_type": "Personal Loan", "cibil": "760", **CLEAN, "age": age})
        assert bool(res["warnings"]) is warned, age
    res = run({"loan_type": "Home Loan", "cibil": "760", **CLEAN, "coapp_age": "70"})
    assert any("co-applicant" in w for w in res["warnings"])


def test_property_type_and_legal_category():
    res = run({"loan_type": "Home Loan", "cibil": "760", **CLEAN, "prop_type": "Flat", "legal_cat": "Gram Panchayat"})
    assert outcome(res, "PROPERTY_TYPE") == "match"
    # the property list is a filter, never a source: it brings in no lender of its own (decided 2026-12-08) ...
    assert not any("PROPERTY" in l["categories"] for l in res["lenders"])
    assert all(l["lists"] for l in res["lenders"]) and "Property types per lender and product" not in \
        {n for l in res["lenders"] for n in l["lists"]}
    # ... it checks the lenders the other rules bring in: each one gets a property status
    assert res["lenders"] and all(l.get("property") for l in res["lenders"])
    # with an unknown CIBIL no rule brings lenders in, so the property list shows none either
    unknown = run({"loan_type": "Home Loan", "prop_type": "Flat", "legal_cat": "Gram Panchayat"})
    assert unknown["lenders"] == []
    row = {"types": ["Flat", "House"]}
    assert ev.property_match(row, {"property_type": "Flat", "legal_cat": "NA-TP"}) == (False, "Flat / NA-TP")
    assert ev.property_match(row, {"property_type": "Row House", "legal_cat": None})[0] is True
    assert ev.property_match(row, {"property_type": "Special-use", "legal_cat": None}) == (None, "")
    pl = run({"loan_type": "Personal Loan", "cibil": "760", **CLEAN, "prop_type": "Flat"})
    assert outcome(pl, "PROPERTY_TYPE") is None


def test_a_lender_from_several_rules_is_listed_once_with_every_reason():
    res = run({"loan_type": "Personal Loan", "cibil": "780", **CLEAN, "bt_credit_card": "Yes"})
    icici = [l for l in res["lenders"] if l["lender"] == "ICICI Bank"]
    assert len(icici) == 1 and len(icici[0]["why"]) == 3          # prime 9, prime PL, card BT
    assert res["lenders"][0]["lender"] == "ICICI Bank"            # most reasons first
    keys = [ev._key(l["lender"])[0] for l in res["lenders"]]
    assert len(keys) == len(set(keys))


def test_bt_affordable_list_only_for_balance_transfer():
    plain = run({"loan_type": "Home Loan", "cibil": "720", **CLEAN, "hl_purpose": "New Purchase"})
    bt = run({"loan_type": "Home Loan", "cibil": "720", **CLEAN, "hl_purpose": "Balance Transfer"})
    assert "Affordable lenders: Home Loan BT + top-up" not in {x for l in plain["lenders"] for x in l["lists"]}
    assert "Affordable lenders: Home Loan BT + top-up" in {x for l in bt["lenders"] for x in l["lists"]}


def test_the_result_holds_no_names_and_shows_the_values_that_decided():
    res = run({"loan_type": "Home Loan", "cibil": "612", **CLEAN, "age": "47", "customer_name": "Asha Rao"})
    assert "Asha" not in str(res)
    below = next(r for r in res["rules"] if r["key"] == "CIBIL_BELOW_700")
    assert below["met"] == ["CIBIL score below 700 (case: 612)"]


def test_every_list_a_rule_names_exists_and_every_list_is_valid():
    sets = _sets()
    for r in seed.RULES:
        assert screening.validate("rule", r["body"]) == [], r["key"]
        for k in r["body"]["actions"].get("sets", []):
            assert k in sets, (r["key"], k)
    for k, s in sets.items():
        assert screening.validate("set", s["body"], s["verification"]) == [], k
    assert len(sets["CIBIL_CALL_HL_LAP"]["body"]["rows"]) == 21
    assert len(sets["PRIME_9"]["body"]["rows"]) == 9


# ---------------------------------------------------------------------------------------------- the store
@pytest.fixture
def store():
    screening.init_db()
    with closing(screening._conn()) as c:
        c.execute("DELETE FROM sr_items")
        c.execute("DELETE FROM sr_runs")
        c.commit()
    yield screening


def test_seed_adds_drafts_once_and_never_overwrites(store):
    first = store.seed()["added"]
    assert len(first) == len(seed.all_sets()) + len(seed.RULES)
    assert all(i["status"] == "draft" and i["seeded"] for i in store.list_items())
    assert store.active("rule") == {}                               # nothing is read until an admin approves
    item = next(i for i in store.list_items("set") if i["key"] == "PL_OD")
    body = {**item["body"], "rows": item["body"]["rows"][:2]}
    store.update_draft(item["id"], body)
    assert store.seed()["added"] == []
    assert len(store.get_item(item["id"])["body"]["rows"]) == 2


def test_lifecycle_approve_archive_restore(store):
    body = {"type": "lenders", "name": "Test list", "loan_types": [], "rows": [{"lender": "HDFC Bank"}]}
    v1 = store.approve(store.create_draft("set", "test list", body)["id"])
    assert v1["key"] == "TEST_LIST" and v1["status"] == "active" and v1["version"] == 1
    with pytest.raises(screening.ScreeningError):
        store.update_draft(v1["id"], body)
    v2 = store.copy_as_draft(v1["id"])
    store.update_draft(v2["id"], {**body, "rows": [{"lender": "ICICI Bank"}]})
    v2 = store.approve(v2["id"])
    assert v2["version"] == 2 and store.get_item(v1["id"])["status"] == "archived"
    store.restore(v1["id"])
    assert store.active("set")["TEST_LIST"]["id"] == v1["id"]
    assert store.get_item(v2["id"])["status"] == "archived"
    store.withdraw(v1["id"])
    assert "TEST_LIST" not in store.active("set")
    d = store.create_draft("set", "TEST_LIST", body)
    assert store.reject(d["id"])["status"] == "rejected"


def test_bad_items_are_refused(store):
    with pytest.raises(screening.ScreeningError):
        store.create_draft("rule", "X", {"name": "x", "conditions": _c("nope", "==", 1), "actions": {"category": "A"}})
    with pytest.raises(screening.ScreeningError):
        store.create_draft("set", "Y", {"type": "lenders", "name": "y", "rows": [{"lender": ""}]})
    with pytest.raises(screening.ScreeningError):
        store.create_draft("set", "Y", {"type": "lenders", "name": "y", "rows": [{"lender": "A", "min_cibil": 1000}]})
    rule = store.create_draft("rule", "R", {"name": "r", "conditions": {}, "actions": {"sets": ["MISSING"]}})
    with pytest.raises(screening.ScreeningError, match="MISSING"):
        store.approve(rule["id"])


def test_screen_reads_active_items_and_logs_no_answers(store):
    store.seed()
    case = {"loan_type": "Home Loan", "cibil": "781", **CLEAN}
    assert store.screen(case)["lenders"] == []                      # drafts are not read
    preview = store.screen(case, use_drafts=True)
    assert "Deutsche Bank" in names(preview)
    for i in store.list_items():
        store.approve(i["id"]) if i["item_type"] == "set" else None
    for i in store.list_items("rule", "draft"):
        store.approve(i["id"])
    assert names(store.screen(case)) == names(preview)
    with closing(screening._conn()) as c:
        logged = [dict(r) for r in c.execute("SELECT * FROM sr_runs")]
    assert logged and "781" not in str(logged) and "CIBIL_750_CLEAN" in logged[-1]["matched"]


def test_mode_switch(monkeypatch):
    for v, want in (("off", "off"), ("shadow", "shadow"), ("ADMIN", "admin"), ("on", "on"), ("maybe", "off")):
        monkeypatch.setattr(get_settings(), "lender_rules", v)
        assert screening.mode() == want
