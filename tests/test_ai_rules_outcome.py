"""Response instructions stage 3 (RESPONSE_INSTRUCTIONS_PROMPT.md): before publishing, the editor says what the rule
would do, from the live rules, in code (free): which rules it beats or loses to, whether one always wins over it,
whether it changes nothing, and its dates; and a preview of the layout and the exact text it adds."""
from datetime import date, timedelta

from app.intelligence import guide
from app.intelligence import instructions
from app.intelligence import rule_store as store
from tests.test_ai_rules import BASE, _account, empty  # noqa: F401  (the fixture empties the tables)

CASE = {"conditions": {"intents": ["customer_case"]}, "instructions": "Show the EMI first."}


def _live(c, name, spec):
    r = c.post(BASE, json={"kind": "response", "name": name, "spec": spec}).json()
    v = r["versions"][0]
    assert c.post(f"{BASE}/{r['id']}/publish", json={"version": 1, "revision": v["revision"]}).status_code == 200
    return r["id"]


def _outcome(spec, rule_id="", name="New"):
    return guide.outcome("response", store._parse("response", spec), rule_id, name)


def test_with_no_live_rule_nothing_overlaps():
    assert _outcome(CASE)["summary"] == ["No live rule overlaps it."]


def test_a_more_specific_rule_wins_over_a_general_one():
    c, _ = _account()
    _live(c, "Plain everything", {"conditions": {}, "instructions": "Use plain words."})
    o = _outcome(CASE)
    assert o["beats"] == ["Plain everything"] and o["loses_to"] == [] and not o["warnings"]
    assert o["summary"] == ['Where it overlaps "Plain everything" v1, this rule wins.']


def test_a_general_rule_loses_where_a_specific_one_overlaps():
    c, _ = _account()
    _live(c, "HL cases", {"conditions": {"intents": ["customer_case"], "products": ["Home Loan"]},
                          "instructions": "Show the EMI first."})
    o = _outcome(CASE)
    assert o["loses_to"] == ["HL cases"] and not o["warnings"]                 # it still applies to other products
    assert "that rule wins" in o["summary"][0]


def test_a_rule_that_another_always_beats_is_flagged():
    c, _ = _account()
    _live(c, "HL cases first", {"conditions": {"intents": ["customer_case"], "products": ["Home Loan", "LAP"]},
                                "instructions": "Show the EMI first.", "priority": 200})
    mine = {"conditions": {"intents": ["customer_case"], "products": ["Home Loan"]}, "instructions": "x"}
    o = _outcome(mine)
    assert any("always wins over it" in w and "never apply" in w for w in o["warnings"])


def test_rules_that_do_not_overlap_are_left_out():
    c, _ = _account()
    _live(c, "Statements", {"conditions": {"intents": ["statement_analysis"]}, "instructions": "Summary first."})
    assert _outcome(CASE)["summary"] == ["No live rule overlaps it."]


def test_its_own_live_version_is_not_compared_with_itself():
    c, _ = _account()
    rid = _live(c, "Mine", CASE)
    assert _outcome(CASE, rid)["summary"] == ["No live rule overlaps it."]


def test_dates_passed_or_ahead_are_said():
    past = (date.today() - timedelta(days=3)).isoformat()
    ahead = (date.today() + timedelta(days=5)).isoformat()
    assert any("has passed" in w for w in _outcome({**CASE, "effective_until": past})["warnings"])
    assert any(f"starts on {ahead}" in s for s in _outcome({**CASE, "effective_from": ahead})["summary"])


def test_a_rule_that_changes_nothing_is_flagged():
    seed = {"conditions": {"intents": ["customer_case"]},
            "required_sections": instructions.built_in_layouts()["customer_case"]}
    assert any("changes nothing" in w for w in _outcome(seed)["warnings"])
    assert not any("changes nothing" in w for w in _outcome(CASE)["warnings"])


def test_the_preview_shows_the_layout_and_the_exact_text_added():
    t = next(x for x in instructions.templates() if x["id"] == "short")
    spec = store._parse("response", t["spec"])
    p = guide.preview(spec)
    assert p["question_type"] == "Customer case" and p["example"]
    assert [s["name"] for s in p["sections"]] == instructions.built_in_layouts()["customer_case"]
    assert {s["name"]: s["length"] for s in p["sections"]}["Case summary"] == "short"
    assert p["prompt_text"] == instructions._text(spec, "customer_case")


def test_check_returns_the_outcome_and_preview():
    c, _ = _account()
    r = c.post(f"{BASE}/check", json={"kind": "response", "spec": CASE, "name": "x"}).json()
    assert r["ok"] and r["outcome"]["summary"] == ["No live rule overlaps it."] and r["preview"]["prompt_text"]
    lender = c.post(f"{BASE}/check", json={"kind": "lender", "name": "x", "spec": {
        "conditions": {"products": ["Personal Loan"]}, "lender_types": ["Public Bank"]}}).json()
    assert lender["ok"] and "preview" not in lender and lender["outcome"]["warnings"] == []
