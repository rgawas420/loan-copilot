"""Natural general answers, follow-ups and languages (NATURAL_ANSWERS_PROMPT.md stage 4): the advisor-style formatting
replaces only the "Formatting" part of the system prompt, recommendation follow-ups and case follow-ups answer the
follow-up instead of the whole case, "compare both" compares the lenders already discussed, Hindi / Marathi answers
keep the partners' loan words, and with NATURAL_ANSWERS=off every prompt is exactly as before."""
import pytest

from app.core.config import get_settings
from app.rag import followup, grounding, language, profile
from tests.test_profile import FIELDS, _profile


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setattr(get_settings(), "natural_answers", "on")


@pytest.fixture
def off(monkeypatch):
    monkeypatch.setattr(get_settings(), "natural_answers", "off")


# ------------------------------------------------------------------ the system prompt
def test_off_the_system_prompt_is_unchanged(off):
    assert grounding.system_prompt() == grounding.SYSTEM_PROMPT
    assert grounding.messages("q", "ctx")[0].content == grounding.SYSTEM_PROMPT


def test_on_only_the_formatting_part_changes(on):
    sp = grounding.system_prompt()
    head = grounding.SYSTEM_PROMPT[:grounding.SYSTEM_PROMPT.index("Formatting (Markdown")]
    assert sp == head + grounding.NATURAL_FORMAT
    assert "19. You may end with one short" in sp and "1. Do not invent information." in sp     # rules 1-19 stay
    assert grounding.messages("q", "ctx")[0].content == sp


def test_the_natural_formatting_keeps_every_table_rule_word_for_word():
    old = grounding.SYSTEM_PROMPT[grounding.SYSTEM_PROMPT.index("Formatting (Markdown"):]
    rule = old[old.index("- Use a table whenever"):old.index("- Use bullets")]
    assert rule in grounding.NATURAL_FORMAT
    calc = old[old.index("- Calculations:"):old.index("- Bold only")]
    assert calc in grounding.NATURAL_FORMAT


@pytest.mark.parametrize("must", ["Never open with \"Based on the available data\"", "Ask at most two questions",
                                  "never repeat what the last answer already\n  said", "never that the lender declines",
                                  "never say that a person, an RM or a lender checked", "One such note at most"])
def test_the_natural_formatting_says_what_the_brief_asks(must):
    assert must in grounding.NATURAL_FORMAT


def test_the_natural_formatting_is_within_the_size_budget():
    old = grounding.SYSTEM_PROMPT
    head = old[:old.index("Formatting (Markdown")]
    assert len(head + grounding.NATURAL_FORMAT) <= 1.10 * len(old)


def test_recommendation_follow_up_rules(on, monkeypatch):
    assert grounding.ask_rules().startswith(grounding.ASK_RULES) and "Compare both" in grounding.ask_rules()
    monkeypatch.setattr(get_settings(), "natural_answers", "off")
    assert grounding.ask_rules() == grounding.ASK_RULES


# ------------------------------------------------------------------ languages
@pytest.mark.parametrize("lang", ["hi", "mr", "hi-latn", "mr-latn"])
def test_hindi_and_marathi_keep_the_partners_loan_words(on, lang):
    r = language.rules(lang)
    assert "EMI, CIBIL, FOIR, LTV" in r and "never an awkward literal translation" in r
    assert "### Customer Profile on record" in r


def test_off_the_language_rule_is_unchanged(off):
    assert language.rules("hi") == language.RULES["hi"]
    assert language.rules("en") == ""


# ------------------------------------------------------------------ case follow-ups
@pytest.mark.parametrize("relation", ["what_if", "ask_lender", "explain_lender", "alternative_lenders", "update_profile",
                                      "contact_followup", "compare_lenders"])
def test_a_case_follow_up_answers_the_follow_up(on, relation):
    p = _profile()
    p.relation = relation
    assert profile.rules_for(p) == profile.NATURAL_PROFILE_RULES + profile.NATURAL_FOLLOWUP_RULES


def test_a_new_loan_type_and_a_first_answer_get_the_full_layout(on):
    p = _profile()
    assert profile.rules_for(p) == profile.NATURAL_PROFILE_RULES
    p.relation = "loan_type_change"
    assert profile.rules_for(p) == profile.NATURAL_PROFILE_RULES


def test_off_a_follow_up_keeps_the_old_layout(off):
    p = _profile()
    p.relation = "what_if"
    assert profile.rules_for(p) == profile.PROFILE_RULES


def test_the_follow_up_profile_table_is_still_read_back():
    p = _profile()
    answer = ("With ₹25 lakh the EMI fits comfortably.\n\n### Eligibility\n...\n\n### Customer Profile on record\n\n"
              + p.profile_table())
    fields, _ = followup.read_table(answer)
    assert fields["loan_type"] == "Home Loan" and fields["cibil"] == "845"


def test_the_compare_section_names_the_lenders():
    p = _profile()
    p.compare = ["HDFC Bank", "ICICI Bank"]
    assert dict(p.sections())["COMPARE (the partner asked to compare these lenders for this customer)"] == \
        "HDFC Bank, ICICI Bank"
    assert "COMPARE" not in " ".join(t for t, _ in _profile().sections())


# ------------------------------------------------------------------ "compare both"
KNOWN = ["HDFC Bank", "ICICI Bank", "Axis Bank", "Bajaj Finance"]


@pytest.fixture
def banks(monkeypatch):
    monkeypatch.setattr(followup, "_known_banks", lambda: KNOWN)


def _act():
    return followup.Active(question="salaried, home loan 98 lakh in Pune", fields=dict(FIELDS),
                           shown=["HDFC Bank", "ICICI Bank", "Axis Bank"], also=["Bajaj Finance"])


def _route(question, lenders=()):
    act = _act()
    d = followup._Decision(relation=followup.COMPARE, lenders=list(lenders))
    r = followup.Route(relation=followup.COMPARE, active=act)
    return followup._apply(r, d, question, [{"role": "user", "text": act.question}], act)


def test_compare_both_takes_the_two_lenders_the_last_answer_led_with(on, banks):
    r = _route("compare both")
    assert r.relation == followup.COMPARE and r.lenders == ["HDFC Bank", "ICICI Bank"]
    assert r.profile.compare == ["HDFC Bank", "ICICI Bank"] and r.profile.lenders == ["HDFC Bank", "ICICI Bank"]
    assert r.profile.fields["loan_amount"] == FIELDS["loan_amount"]       # the customer is not asked for again


def test_compare_named_lenders_and_all_three(on, banks):
    assert _route("compare HDFC and Axis").lenders == ["HDFC Bank", "Axis Bank"]
    assert _route("compare all three").lenders == ["HDFC Bank", "ICICI Bank", "Axis Bank"]
    assert _route("dono mein kaunsa better hai?").lenders == ["HDFC Bank", "ICICI Bank"]


def test_compare_with_one_lender_and_nothing_listed_falls_back(on, banks):
    act = followup.Active(question="q", fields=dict(FIELDS))
    d = followup._Decision(relation=followup.COMPARE)
    r = followup._apply(followup.Route(relation=followup.COMPARE, active=act), d, "compare both", [], act)
    assert r.relation == "followup" and r.profile is None


def _resolve(monkeypatch, relation):
    import app.rag.llm as llm_mod
    from app.services import recommendations
    monkeypatch.setattr(get_settings(), "chat_followup_router", True)
    monkeypatch.setattr(llm_mod, "get_llm", lambda kind="fast", **k: object())
    monkeypatch.setattr(recommendations, "latest", lambda *a: None)
    monkeypatch.setattr(followup, "active", lambda h, r=None: _act())
    monkeypatch.setattr(followup, "_decide", lambda *a: followup._Decision(relation=relation))
    return followup.resolve("compare both", [{"role": "user", "text": "q"}, {"role": "assistant", "text": "a"}])


def test_the_router_keeps_compare_only_when_on(on, banks, monkeypatch):
    assert _resolve(monkeypatch, "compare_lenders").relation == followup.COMPARE
    monkeypatch.setattr(get_settings(), "natural_answers", "off")
    assert _resolve(monkeypatch, "compare_lenders").relation == "followup"


def test_the_router_is_told_about_compare_only_when_on(on, monkeypatch):
    import app.rag.llm as llm_mod
    seen = []
    monkeypatch.setattr(llm_mod, "structured", lambda llm, model, prompt: seen.append(prompt) or followup._Decision(relation="new"))
    followup._decide(object(), "compare both", [{"role": "user", "text": "q"}], _act())
    monkeypatch.setattr(get_settings(), "natural_answers", "off")
    followup._decide(object(), "compare both", [{"role": "user", "text": "q"}], _act())
    assert "- compare_lenders:" in seen[0] and "compare_lenders" not in seen[1] and "{compare}" not in seen[1]
