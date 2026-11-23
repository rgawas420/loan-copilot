"""Stage 5 of the 21-point loan checklist: the AI Intelligence layer reads the checklist.
- bands: a lender with a checkpoint still open in the checklist is Conditional, never Eligible;
- validator: an answer's claim about a lender's checkpoint ("meets HDFC's FOIR limit") must match the checklist;
- Response Instructions: an admin rule lays out the checklist reply (order, compact or full), never its results.
Fictitious sample lenders only (tests/fixtures/policies)."""
import pytest

from app.core.config import get_settings
from app.intelligence import bands, context, instructions, rule_store, validator
from app.rag import checklist as cl
from app.rag import checklist_flow as cf
from app.rag import rules
from tests.test_workflow_routing import HL


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setattr(get_settings(), "loan_checklist", "on")


def _rows(case):
    return cl.view(case)["lenders"]


# ------------------------------------------------------------------ bands
def test_bands_agree_with_the_checklist_for_every_program(on):
    for case in (dict(HL), {**HL, "enquiries_6m": cf.DO_NOT_KNOW}, {**HL, "cibil": "560"}):
        for r in rules.match(case):
            b = bands.for_program(r, case)
            program = next(p for p in __import__("app.rag.policies", fromlist=["x"]).programs_for("Home Loan")
                           if p.id == r["program_id"])
            kinds = {x.result for x in cl.evaluate_checklist(case, program, r)}
            if b.band == bands.ELIGIBLE:
                assert not kinds & {cl.NEEDS_DETAIL, cl.DEVIATION, cl.NOT_MET}, (r["program_id"], kinds)
            if kinds & {cl.NEEDS_DETAIL, cl.DEVIATION} and r["status"] != "Not Suitable":
                assert b.band == bands.CONDITIONAL or b.band == bands.NOT_VERIFIED


def test_an_open_checkpoint_makes_an_eligible_lender_conditional(on, monkeypatch):
    case = dict(HL)
    r = rules.match(case)[0]                       # made a clean Strong Match, so only the checklist can move it
    r = {**r, "status": "Strong Match",
         "checks": [c for c in r["checks"] if c["result"] not in (rules.FAIL, rules.DEV, rules.UNKNOWN)]}
    monkeypatch.setattr(bands, "_silent", lambda *a: None)
    monkeypatch.setattr(bands, "_checklist_open", lambda res, c: [])
    assert bands.for_program(r, case).band == bands.ELIGIBLE
    monkeypatch.setattr(bands, "_checklist_open", lambda res, c: ["CIBIL criteria: detail needed (Ask for the report)"])
    b = bands.for_program(r, case)
    assert b.band == bands.CONDITIONAL and "CIBIL criteria: detail needed (Ask for the report)" in b.reasons


def test_with_the_switch_off_the_band_is_the_rules_engines(monkeypatch):
    monkeypatch.setattr(get_settings(), "loan_checklist", "off")
    case = {**HL, "enquiries_6m": cf.DO_NOT_KNOW}
    for r in rules.match(case):
        assert bands._checklist_open(r, case) == []


def test_a_checklist_failure_leaves_the_band_alone(on, monkeypatch):
    case = dict(HL)
    r = rules.match(case)[0]
    before = bands.for_program(r, case).band

    def boom(*a, **k):
        raise RuntimeError("checklist down")
    monkeypatch.setattr(bands, "_checklist_open", boom)
    assert bands.for_program(r, case).band in (before, bands.CONDITIONAL, bands.NOT_VERIFIED)


# ------------------------------------------------------------------ validator
def _one(case, want):
    """A lender row and one of its checkpoints with the wanted result, or skip."""
    for l in _rows(case):
        for r in l["checkpoints"]:
            if r["result"] == want and r["id"] in validator._CHECKPOINT_WORDS:
                return l, r
    pytest.skip(f"no sample lender has a {want} checkpoint with claim words")


WORD = {2: "age", 4: "PIN code", 6: "CIBIL", 7: "FOIR", 11: "tenure", 13: "work experience", 14: "salary mode",
        15: "business vintage", 16: "constitution", 19: "LTV", 20: "employer category"}


def test_a_met_claim_on_a_checkpoint_that_is_not_met_is_an_issue(on):
    case = {**HL, "cibil": "560"}
    lender, r = _one(case, "not_met")
    issues = validator.checkpoint_issues(f"{lender['lender']} meets the {WORD[r['id']]} rule.", _rows(case))
    assert len(issues) == 1 and issues[0].kind == "checkpoint" and "described as met" in issues[0].text


def test_a_met_claim_that_the_checklist_shows_met_passes(on):
    case = dict(HL)
    lender, r = _one(case, "met")
    assert validator.checkpoint_issues(f"{lender['lender']}: the {WORD[r['id']]} is within the limit.", _rows(case)) == []


def test_a_failed_claim_on_a_met_checkpoint_is_an_issue(on):
    case = dict(HL)
    lender, r = _one(case, "met")
    issues = validator.checkpoint_issues(f"The customer fails {lender['lender']}'s {WORD[r['id']]} rule.", _rows(case))
    assert len(issues) == 1 and "described as failed" in issues[0].text


def test_a_rule_that_is_not_loaded_can_be_neither_met_nor_failed(on):
    case = dict(HL)
    lender, r = _one(case, "rule_not_loaded")
    for claim in (f"{lender['lender']} meets the {WORD[r['id']]} rule.", f"{lender['lender']} fails on {WORD[r['id']]}."):
        assert len(validator.checkpoint_issues(claim, _rows(case))) == 1


def test_sentences_about_two_lenders_or_no_checkpoint_are_left_alone(on):
    case = dict(HL)
    rows = _rows(case)
    names = [l["lender"] for l in rows]
    text = f"{names[0]} meets every rule. The FOIR is within the limit for most lenders."
    if len(set(names)) > 1:
        text += f" {names[0]} and {names[1]} both meet the CIBIL rule."
    assert validator.checkpoint_issues(text, rows) == []


def test_the_chat_check_only_runs_with_the_switch_on(monkeypatch):
    from app.rag.chat import Prepared
    monkeypatch.setattr(get_settings(), "loan_checklist", "off")
    fake = type("R", (), {"case": dict(HL), "memory": None})()
    assert Prepared._checkpoint_issues(fake, "Sample Lender A meets the CIBIL rule.") == []


def test_chat_case_prefers_the_sheet_then_the_loan_case():
    assert cl.chat_case(dict(HL)) == dict(HL)
    assert cl.chat_case({}, None) == {}
    memory = type("M", (), {"case": None})()
    assert cl.chat_case({"cibil": "700"}, memory) == {}


# ------------------------------------------------------------------ Response Instructions
def _rule(**spec):
    base = {"conditions": {"chat_types": [], "products": [], "intents": [context.CHECKLIST], "customer_profiles": []},
            "instructions": "", "required_sections": [], "priority": 100}
    return {"id": "r1", "name": "Checklist layout", "version": 2, "spec": {**base, **spec}}


def test_a_rule_may_set_only_the_checklist_layout():
    out = rule_store._parse(rule_store.RESPONSE, {"conditions": {"intents": [context.CHECKLIST]},
                                                  "checklist_order": "checkpoint", "checklist_detail": "compact"})
    assert out["checklist_order"] == "checkpoint" and out["checklist_detail"] == "compact"
    with pytest.raises(rule_store.RuleError):
        rule_store._parse(rule_store.RESPONSE, {"checklist_order": "random"})
    with pytest.raises(rule_store.RuleError):
        rule_store._parse(rule_store.RESPONSE, {"conditions": {"intents": [context.CHECKLIST]}})


def test_the_default_layout_without_a_rule_or_with_ai_off(monkeypatch):
    monkeypatch.setattr(context, "mode", lambda: "off")
    assert instructions.checklist_format("Home Loan") == {"order": "most_lenders", "detail": "full"}


def test_a_published_rule_changes_the_layout_never_the_items(on, monkeypatch):
    case = {**HL, "enquiries_6m": cf.DO_NOT_KNOW, "cibil": "Not Checked"}
    monkeypatch.setattr(context, "mode", lambda: context.ON)
    monkeypatch.setattr(rule_store, "in_force", lambda kind: [])
    full = cl.pending_reply("what is still pending?", case)
    monkeypatch.setattr(rule_store, "in_force", lambda kind: [_rule(checklist_order="checkpoint", checklist_detail="compact")])
    assert instructions.checklist_format("Home Loan")["rule"] == "Checklist layout v2"
    compact = cl.pending_reply("what is still pending?", case)
    asks = cl.view(case)["asks"]
    if not asks:
        pytest.skip("no open details for the sample lenders")
    for a in asks:                                            # the same items either way
        assert a["ask"] in full and a["ask"] in compact
    assert "needed by" in full and "needed by" not in compact
    by_id = [a["ask"] for a in sorted(asks, key=lambda a: a["id"])]
    assert [compact.index(x) for x in by_id] == sorted(compact.index(x) for x in by_id)
