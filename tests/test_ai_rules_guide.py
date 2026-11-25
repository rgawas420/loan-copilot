"""Response instructions stage 1 (RESPONSE_INSTRUCTIONS_PROMPT.md, decisions in RESPONSE_INSTRUCTIONS_AUDIT.md):
plain words on the admin screens. Every condition value has a screen name (and question types an example); each
rule reads back as one "Applies to" sentence; instructions that hide or filter lenders are refused (decision 6) and
every refusal says what to write instead; lender preferences warn about names the app does not know and about
names that look like lender policy (decision 3). Nothing here changes which rule applies or what an answer says."""
import pytest

from app.intelligence import guide
from app.intelligence import rule_store as store
from tests.test_ai_rules import BASE, LENDER, SPEC, _account, empty  # noqa: F401  (the fixture empties the tables)


# ------------------------------------------------------------------ names and examples
def test_every_condition_value_has_a_screen_name():
    cat = store.catalogue()
    labels = guide.labels()
    assert set(labels["chat_types"]) == set(cat["chat_types"])
    assert set(labels["intents"]) == set(cat["intents"])
    for v in labels["intents"].values():
        assert v["name"] and "_" not in v["name"] and v["example"]
    for v in labels["chat_types"].values():
        assert v["name"] and v["help"]


def test_the_catalogue_carries_the_labels():
    c, _ = _account()
    cat = c.get(f"{BASE}/catalogue").json()
    assert cat["labels"]["intents"]["table_lookup"]["name"] == "Codes, payouts and rates tables"


# ------------------------------------------------------------------ "Applies to"
@pytest.mark.parametrize("spec,sentence", [
    (SPEC, "Applies to customer case in every chat, for Home Loan."),
    ({"conditions": {}, "instructions": "x"}, "Applies to every question type in every chat, for every loan type."),
    ({"conditions": {"chat_types": ["new_chat"], "products": ["Home Loan", "LAP"], "intents": ["customer_case", "calculation"],
                     "customer_profiles": ["Salaried"]}, "instructions": "x"},
     "Applies to customer case and calculation in New Chat, for Home Loan and LAP for salaried customers."),
])
def test_a_response_rule_reads_back_as_one_sentence(spec, sentence):
    assert guide.describe("response", spec) == sentence


def test_a_lender_rule_reads_back_as_one_sentence():
    spec = {"conditions": {"products": ["Home Loan"], "customer_profiles": ["Salaried"], "locations": ["pune"],
                           "credit_score_min": 700, "credit_score_max": 860}}
    assert guide.describe("lender", spec) == ("Orders lenders inside each eligibility band for Home Loan cases for "
                                              "salaried customers, in Pune, credit score 700–860.")


# ------------------------------------------------------------------ filtering refused (decision 6)
@pytest.mark.parametrize("text", [
    "Shows only public bank and public bank bankers",          # the rule published in production on 2026-11-13
    "Only show HDFC and ICICI",
    "Do not show NBFCs",
    "Hide lenders that are Not eligible",
    "Exclude Bajaj Finance",
    "Never recommend private banks for this case",
])
def test_instructions_that_hide_or_filter_lenders_are_refused_with_what_to_do_instead(text):
    assert store.FILTER_MESSAGE in store.lint({"instructions": text})
    c, _ = _account()
    r = c.post(BASE, json={"kind": "response", "name": "Filter", "spec": {**SPEC, "instructions": text}})
    assert r.status_code == 400
    msg = next(e for e in r.json()["detail"]["errors"] if e.startswith("Instructions cannot hide or filter lenders"))
    assert "use Lender preferences" in msg                    # what to do instead


@pytest.mark.parametrize("text", [
    "Do not show long paragraphs; list lenders in a table",
    "Skip the intro, then show lenders",
    "Only show sections that have content",
    "Keep the answer short and put the lender table first.",
    "Show the EMI first, then lenders",
])
def test_layout_wording_about_lenders_is_still_accepted(text):
    assert store.lint({"instructions": text}) == []


def test_every_refusal_says_what_to_write_instead():
    for _, message in store._LINT:
        assert guide.with_instead(message) != message, message
    assert guide.with_instead(store.FILTER_MESSAGE) != store.FILTER_MESSAGE


# ------------------------------------------------------------------ warnings that never block (decision 3)
def test_unknown_lender_names_are_flagged_but_saved():
    c, _ = _account()
    spec = {**LENDER, "lenders": ["HDFC Bank", "HDFC HL", "1. Anand Rathi Global Finance Ltd"]}
    check = c.post(f"{BASE}/check", json={"kind": "lender", "spec": spec, "name": "Private first"}).json()
    assert check["ok"] is True                                # a warning, not an error
    unmatched = " ".join(check["warnings"]).split("Write the lender")[0]          # the names listed, not the example
    assert '"HDFC HL"' in unmatched and '"1. Anand Rathi Global Finance Ltd"' in unmatched
    assert '"HDFC Bank"' not in unmatched
    assert check["applies_to"].startswith("Orders lenders inside each eligibility band for Personal Loan")
    r = c.post(BASE, json={"kind": "lender", "name": "Private first", "spec": spec})
    assert r.status_code == 200
    listed = c.get(f"{BASE}?kind=lender").json()["rules"][0]
    assert listed["applies_to"] and any('"HDFC HL"' in w for w in listed["warnings"])


@pytest.mark.parametrize("name,nudged", [("cibil issue", True), ("insurance nil", True), ("Minimum CIBIL 650", True),
                                         ("Public banks first", False), ("Pune salaried HL", False)])
def test_a_lender_preference_named_like_policy_points_to_policy_facts(name, nudged):
    w = guide.warnings("lender", {**LENDER, "lenders": []}, name)
    assert any("Policy facts" in x for x in w) is nudged


def test_response_rules_carry_no_lender_warnings():
    c, _ = _account()
    check = c.post(f"{BASE}/check", json={"kind": "response", "spec": SPEC, "name": "cibil issue"}).json()
    assert check["ok"] is True and check["warnings"] == []
    assert check["applies_to"] == "Applies to customer case in every chat, for Home Loan."


def test_an_unfinished_rule_still_reads_back():
    """The sentence shows while the admin is still ticking conditions, before any instructions are typed."""
    c, _ = _account()
    r = c.post(f"{BASE}/check", json={"kind": "response", "spec": {"conditions": {"intents": ["customer_case"]}}}).json()
    assert r["ok"] is False and r["applies_to"] == "Applies to customer case in every chat, for every loan type."


def test_a_lender_rule_for_every_loan_type_reads_naturally():
    assert guide.describe("lender", {"conditions": {}}) == "Orders lenders inside each eligibility band for cases of every loan type."
