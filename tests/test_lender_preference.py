"""Lender Preference Rules (app/intelligence/preference.py): a rule orders lenders inside an eligibility band and can never
move one across a band or change its status; New Chat, Document Chat and recommendations agree; partners see why."""
import random

import pytest

import app.rag.bankers as bankers_mod
import app.rag.chat as chat
import app.rag.retrieval as retrieval
import app.rag.workflow as wf
from app.core.config import get_settings
from app.intelligence import bands, context, preference as pref, rule_store as store
from app.rag import doc_lenders, lender_eligibility as le, rules
from app.rag.policies import Program
from app.services import db
from tests.test_chat_stream import DOCS
from tests.test_profile import AUG, PROFILE_Q, _match, _profile

FIELDS = {"loan_type": "Personal Loan", "employment": "Salaried", "cibil": "760", "age": "35", "loan_amount": "5 lakh",
          "monthly_income": "150000", "existing_emi": "0", "property_location": "Pune"}
CASE = {"loan_type": "Personal Loan", "profile": "Salaried", "cibil": "760", "age": "35", "loan_amount": "5 lakh",
        "net_salary": "150000", "existing_emi": "0", "overdue": "No", "settled": "No", "property_location": "Pune"}
TYPES = {"pubbank": "Public Bank", "pvtbank": "Private Bank", "nbfcone": "NBFC", "nbfctwo": "NBFC"}


@pytest.fixture(autouse=True)
def empty():
    store.init_db()
    with db.read() as c:
        for t in ("ai_rules", "ai_rule_versions", "ai_rule_events"):
            c.execute(f"DELETE FROM {t}")
    yield


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setattr(get_settings(), "ai_engine", "on")
    monkeypatch.setattr(pref, "confirmed_types", lambda: dict(TYPES))
    monkeypatch.setattr(pref, "_key", lambda n: n.lower().replace(" ", ""))


def _program(lender, **kw):
    return Program(**{"id": lender, "lender": lender, "name": f"{lender} PL", "loan_type": "Personal Loan", "foir": 0.5,
                      "roi": 11, "tenure_years": 5, **kw})


PASSES = dict(min_cibil=700)
DEVIATES = dict(min_cibil=800, cibil_deviation_floor=750)
FAILS = dict(min_cibil=800)


def _loaded(monkeypatch, *programs):
    monkeypatch.setattr(le, "programs_for", lambda lt: list(programs))
    monkeypatch.setattr(rules, "programs_for", lambda lt: list(programs))
    monkeypatch.setattr(le, "_key", lambda n: n.lower())
    read = le.case_from_profile
    monkeypatch.setattr(le, "case_from_profile", lambda f, t="": {**read(f), "overdue": "No", "settled": "No"})


def _publish(name="PL order", priority=100, types=("Public Bank", "Private Bank", "NBFC"), lenders=(), **conditions):
    r = store.create("lender", name, {"conditions": conditions or {"products": ["Personal Loan"]}, "priority": priority,
                                      "lender_types": list(types), "lenders": list(lenders)}, "a@b.c")
    return store.publish(r["id"], 1, 1, "a@b.c")


def _results(fields, names):
    return le.evaluate_all(fields, names)


def _order(names, fields=FIELDS):
    return [r["lender"] for r in pref.for_chat(fields, None, _results(fields, names))[1]]


def test_off_and_shadow_change_nothing(monkeypatch):
    _loaded(monkeypatch, _program("NBFC One", **PASSES), _program("Pub Bank", **FAILS))
    _publish()
    results = _results(FIELDS, ["Pub Bank", "NBFC One"])
    for mode in ("off", "shadow"):
        monkeypatch.setattr(get_settings(), "ai_engine", mode)
        m, r, plan = pref.for_chat(FIELDS, "the match", results)
        assert m == "the match" and r is results and plan is None
        assert pref.for_programs(results, CASE) == (results, None) and pref.plan_for(CASE) is None


def test_the_admins_type_order_applies_inside_a_band(monkeypatch, on):
    _loaded(monkeypatch, *[_program(n, **PASSES) for n in ("NBFC One", "Pvt Bank", "Pub Bank")])
    _publish()
    assert _order(["NBFC One", "Pvt Bank", "Pub Bank"]) == ["Pub Bank", "Pvt Bank", "NBFC One"]


def test_an_ineligible_public_bank_never_goes_above_an_eligible_private_bank(monkeypatch, on):
    _loaded(monkeypatch, _program("Pub Bank", **FAILS), _program("Pvt Bank", **PASSES), _program("NBFC One", **DEVIATES))
    _publish()
    got = pref.for_chat(FIELDS, None, _results(FIELDS, ["Pub Bank", "NBFC One", "Pvt Bank"]))[1]
    assert [(r["lender"], r["band"]) for r in got] == [("Pvt Bank", bands.ELIGIBLE), ("NBFC One", bands.CONDITIONAL),
                                                       ("Pub Bank", bands.NOT_ELIGIBLE)]


def test_named_lenders_come_before_types(monkeypatch, on):
    _loaded(monkeypatch, *[_program(n, **PASSES) for n in ("NBFC One", "Pvt Bank", "Pub Bank")])
    _publish(lenders=["NBFC One"])
    assert _order(["Pub Bank", "Pvt Bank", "NBFC One"]) == ["NBFC One", "Pub Bank", "Pvt Bank"]


def test_a_lender_with_no_confirmed_type_is_last_in_its_band_never_guessed(monkeypatch, on):
    _loaded(monkeypatch, *[_program(n, **PASSES) for n in ("Unknown Co", "NBFC One")])
    _publish()
    assert _order(["Unknown Co", "NBFC One"]) == ["NBFC One", "Unknown Co"]


def test_only_confirmed_institution_types_count(monkeypatch):
    from app.services import institutions
    monkeypatch.setattr(institutions, "listing", lambda: [
        {"name": "Sure Bank", "type": "Public Bank", "type_checked": True, "aliases": ["SB"]},
        {"name": "Guess Bank", "type": "Public Bank", "type_checked": False, "aliases": []},
        {"name": "Odd Co", "type": "Unclassified", "type_checked": True, "aliases": []}])
    assert pref.confirmed_types() == {"surebank": "Public Bank", "sb": "Public Bank"}


def test_no_rule_keeps_each_flows_order_inside_the_bands(monkeypatch, on):
    _loaded(monkeypatch, _program("B", **PASSES), _program("A", **PASSES), _program("C", **FAILS))
    assert _order(["C", "B", "A"]) == ["B", "A", "C"]


def test_a_lender_with_no_rules_stays_not_verified_and_above_rejections(monkeypatch, on):
    _loaded(monkeypatch, _program("Pub Bank", **FAILS))
    _publish()
    got = pref.for_chat(FIELDS, None, _results(FIELDS, ["Pub Bank", "NBFC Two"]))[1]
    assert [(r["lender"], r["band"]) for r in got] == [("NBFC Two", bands.NOT_VERIFIED), ("Pub Bank", bands.NOT_ELIGIBLE)]
    assert got[0]["outcome"] == le.NO_POLICY


def test_rules_silent_on_the_property_are_labelled_so(monkeypatch, on):
    _loaded(monkeypatch, _program("Pub Bank", **PASSES))
    fields = {**FIELDS, "property_type": "Commercial"}
    r = pref.for_chat(fields, None, _results(fields, ["Pub Bank"]))[1][0]
    assert r["band"] == bands.NOT_VERIFIED and "do not cover" in r["missing"][0] and r["label"].startswith("Unverified")


def test_figures_read_from_documents_keep_a_lender_conditional(monkeypatch, on):
    _loaded(monkeypatch, _program("Pub Bank", **PASSES))
    got = pref.for_chat(FIELDS, None, _results(FIELDS, ["Pub Bank"]), inferred=True)[1]
    assert got[0]["band"] == bands.CONDITIONAL


# ------------------------------------------------------------------ which rule applies
def _rule(rid="a", version=1, priority=100, **cond):
    full = {"products": [], "customer_profiles": [], "property_types": [], "locations": [],
            **{f"{k}_{e}": None for k in ("amount", "credit_score", "income", "tenure") for e in ("min", "max")}, **cond}
    return {"id": rid, "name": rid, "version": version, "spec": {"conditions": full, "priority": priority}}


FACTS = pref.CaseFacts("LAP", "Salaried", "Commercial", "Pune", 15000000, 760, 200000, 15)


@pytest.mark.parametrize("cond,hit", [
    ({"products": ["LAP"]}, True), ({"products": ["Home Loan"]}, False),
    ({"customer_profiles": ["Salaried"]}, True), ({"customer_profiles": ["Self-Employed Business"]}, False),
    ({"property_types": ["Commercial"]}, True), ({"property_types": ["Residential"]}, False),
    ({"locations": ["pune"]}, True), ({"locations": ["Nashik"]}, False),
    ({"amount_min": 15000000}, True), ({"amount_min": 15000001}, False), ({"amount_max": 15000000}, True),
    ({"amount_max": 14999999}, False), ({"credit_score_min": 760}, True), ({"credit_score_min": 761}, False),
    ({"income_max": 200000}, True), ({"income_max": 199999}, False), ({"tenure_min": 15}, True), ({"tenure_max": 14}, False)])
def test_rule_conditions_at_their_boundaries(cond, hit):
    assert (pref.choose(FACTS, [_rule(**cond)]) is not None) == hit


@pytest.mark.parametrize("cond", [{"credit_score_min": 700}, {"income_min": 1}, {"tenure_max": 30}, {"amount_max": 1e9}])
def test_an_unknown_detail_never_meets_a_range(cond):
    assert pref.choose(pref.CaseFacts("LAP"), [_rule(**cond)]) is None


def test_the_most_specific_rule_then_priority_then_newest():
    wide, narrow = _rule("wide", priority=900, products=["LAP"]), _rule("narrow", products=["LAP"], locations=["Pune"])
    assert pref.choose(FACTS, [wide, narrow])["id"] == "narrow"
    assert pref.choose(FACTS, [_rule("a", priority=5), _rule("b", priority=9)])["id"] == "b"
    assert pref.choose(FACTS, [_rule("a", version=1), _rule("b", version=3)])["id"] == "b"


def test_a_full_case_gives_the_facts_rules_match_on():
    f = pref.facts_of({**CASE, "prop_use": "Commercial", "tenure": "60 months"})
    assert (f.product, f.customer_profile, f.property_type, f.location) == ("Personal Loan", "Salaried", "Commercial", "Pune")
    assert f.amount == 500000 and f.credit_score == 760 and f.income == 150000 and f.tenure == 5
    assert pref.facts_of({"cibil": "Not Checked"}).credit_score is None


def test_a_lender_rule_cannot_name_an_unknown_property_type():
    with pytest.raises(store.RuleError):
        store.create("lender", "Bad", {"conditions": {"property_types": ["Castle"]}, "lender_types": ["NBFC"]}, "a@b.c")


# ------------------------------------------------------------------ the guarantee
def test_no_rule_can_move_a_lender_across_a_band_or_change_its_status(monkeypatch, on):
    gen = random.Random(20261106)
    names = list(TYPES) + ["Unknown A", "Unknown B", "No Rules"]
    kinds = [PASSES, DEVIATES, FAILS]
    for _ in range(300):
        programs = [_program(n, **gen.choice(kinds), **({"property_types_excluded": ["Agricultural"]} if gen.random() < .3 else {}))
                    for n in names if n != "No Rules"]
        _loaded(monkeypatch, *programs)
        fields = {**FIELDS, **({"property_type": gen.choice(["Commercial", "sheti", "school building"])} if gen.random() < .5 else {})}
        spec = {"conditions": {k: [] for k in ("products", "customer_profiles", "property_types", "locations")},
                "lender_types": gen.sample(["Public Bank", "Private Bank", "NBFC", "HFC"], gen.randint(0, 4)),
                "lenders": gen.sample(names, gen.randint(0, 3)), "priority": gen.randint(0, 1000)}
        if not spec["lender_types"] and not spec["lenders"]:
            spec["lenders"] = [names[0]]
        rule = {"id": "r", "name": "r", "version": 1, "spec": {**spec, "conditions": _rule()["spec"]["conditions"]}}
        monkeypatch.setattr(pref, "_rule_for", lambda f, rule=rule: (rule, dict(TYPES)))
        shuffled = gen.sample(names, len(names))
        before = {r["lender"]: dict(r) for r in _results(fields, shuffled)}
        expected = {b.lender: b.band for b in bands.for_lenders(fields, shuffled)}
        got = pref.for_chat(fields, None, _results(fields, shuffled))[1]
        assert {r["lender"]: r["band"] for r in got} == expected
        assert [bands.BANDS.index(r["band"]) for r in got] == sorted(bands.BANDS.index(r["band"]) for r in got)
        assert sorted(r["lender"] for r in got) == sorted(names)
        for r in got:
            silent = r["band"] == bands.NOT_VERIFIED and before[r["lender"]]["outcome"] != le.NO_POLICY
            assert silent or r["outcome"] == before[r["lender"]]["outcome"]
        results = [rules.evaluate(p, CASE) for p in programs]
        statuses = {r["program_id"]: r["status"] for r in results}
        ordered = pref.for_programs(results, CASE)[0]
        assert {r["program_id"]: r["status"] for r in ordered} == statuses
        seen = [bands.BANDS.index(bands.for_program(r, CASE).band) for r in ordered]
        assert seen == sorted(seen)


# ------------------------------------------------------------------ the three flows
def _rm(*lenders):
    return _match([(AUG, f"Lender Name: {n} | Type of Loan: Home Loan | City*: Pune | Bank/ NBFC RM Name: RM {i} | "
                         f"Bank/ NBFC RM Contact No: 98765{i:05d}") for i, n in enumerate(lenders)])


def _new_chat(monkeypatch, lenders):
    monkeypatch.setattr(retrieval, "vector_hits", lambda q, k, lt, banks=None: [(DOCS[0], 0.8)])
    monkeypatch.setattr(retrieval, "keyword_hits", lambda q, k, exact: [])
    monkeypatch.setattr(bankers_mod, "find", lambda *a, **k: _rm(*lenders))
    p = _profile()
    p.fields = dict(FIELDS)
    return chat.Prepared("kb", PROFILE_Q, {}, {}, None, [], [], "", use_llm=False, profile=p)


def _document_chat(monkeypatch, lenders):
    monkeypatch.setattr(bankers_mod, "find", lambda *a, **k: _rm(*lenders))
    return doc_lenders.run(dict(FIELDS), [], use_llm=False)


def _recommendation(monkeypatch, programs):
    state = {"case": CASE}
    monkeypatch.setattr(wf, "match", lambda case: [rules.evaluate(p, case) for p in programs])
    return [r["lender"] for r in wf.match_policies(state)["matches"]]


def test_all_three_flows_agree_on_the_order(monkeypatch, on):
    programs = [_program(n, **PASSES) for n in ("NBFC Two", "NBFC One", "Pvt Bank", "Pub Bank")] + [_program("Late Co", **FAILS)]
    _loaded(monkeypatch, *programs)
    _publish()
    names = [p.lender for p in programs]
    expected = ["Pub Bank", "Pvt Bank", "NBFC One", "NBFC Two", "Late Co"]
    new_chat = _new_chat(monkeypatch, names)
    assert [r["lender"] for r in new_chat.profile.eligibility] == expected
    assert list(dict.fromkeys(b.lender for b in new_chat.bankers.top)) == expected
    doc = _document_chat(monkeypatch, list(reversed(names)))
    assert [r["lender"] for r in doc.results] == expected
    assert list(dict.fromkeys(b.lender for b in doc.match.top)) == expected
    assert _recommendation(monkeypatch, list(reversed(programs))) == expected


def test_the_partner_is_told_when_the_order_is_a_preference(monkeypatch, on):
    _loaded(monkeypatch, _program("Pub Bank", **PASSES))
    r = _publish("Internal commercial reasons")
    prep = _new_chat(monkeypatch, ["Pub Bank"])
    basis = prep.profile.ranking_basis()
    assert "9paisa's own preference (rule v1)" in basis and "not the lenders' terms" in basis
    assert "Internal commercial reasons" not in basis
    assert any("preference" in body for _, body in prep.profile.sections(prep.bankers))
    assert prep.trace("x", prep.finish("x"), None, {})["lender_rule"]["rule_versions"] == {r["id"]: 1}
    assert "9paisa's own preference" in _document_chat(monkeypatch, ["Pub Bank"]).section()[1]


def test_without_a_rule_the_partner_is_told_the_real_basis(monkeypatch, on):
    _loaded(monkeypatch, _program("Pub Bank", **PASSES))
    basis = _new_chat(monkeypatch, ["Pub Bank"]).profile.ranking_basis()
    assert "grouped by eligibility" in basis and "RM availability" in basis and "preference" not in basis


def test_show_more_bankers_is_untouched(monkeypatch, on):
    _loaded(monkeypatch, _program("Pub Bank", **PASSES), _program("NBFC One", **FAILS))
    _publish()
    match = _rm("NBFC One", "Pub Bank")
    match.rest = ["the same rest"]
    moved, _, _ = pref.for_chat(FIELDS, match, _results(FIELDS, ["NBFC One", "Pub Bank"]))
    assert moved.rest == ["the same rest"] and match.top[0].lender == "NBFC One"       # the original is not changed
    assert [b.lender for b in moved.top] == ["Pub Bank", "NBFC One"]
    assert {(b.lender, b.name, b.phone) for b in moved.top} == {(b.lender, b.name, b.phone) for b in match.top}


def test_a_failing_rule_store_leaves_eligibility_order(monkeypatch, on):
    _loaded(monkeypatch, _program("B", **PASSES), _program("A", **FAILS))

    def boom(*a):
        raise RuntimeError("db down")
    monkeypatch.setattr(store, "in_force", boom)
    assert _order(["A", "B"]) == ["B", "A"]


def test_a_recommendation_result_carries_the_note_not_the_rule(monkeypatch, on):
    from tests.test_api import HL, client, no_kb
    no_kb(monkeypatch)
    r = _publish("Internal name", types=("Private Bank",), products=["Home Loan"])
    out = client.post("/api/recommend", json={"case": HL}).json()
    assert "9paisa's own preference" in out["lender_order_note"]
    assert "Internal name" not in str(out) and r["id"] not in str(out) and "lender_rule" not in out


def test_the_rule_used_reaches_the_audit_log(monkeypatch, on):
    import json
    from tests.test_api import ADMIN, HL, client, no_kb
    no_kb(monkeypatch)
    r = _publish(types=("Private Bank",), products=["Home Loan"])
    client.post("/api/recommend", json={"case": HL})
    turn = json.loads(client.get("/api/audit", headers=ADMIN).json()[0]["intelligence"])
    assert turn["rule_versions"] == {r["id"]: 1}


def test_the_turn_context_records_each_lenders_band():
    data = {"mode": "kb", "lender_outcomes": [{"lender": "A", "outcome": "eligible", "band": bands.ELIGIBLE}],
            "lender_rule": {"rule_versions": {"r1": 2}}}
    turn = context._from_chat(data)
    assert turn.lenders[0]["band"] == bands.ELIGIBLE and turn.rule_versions == {"r1": 2}
