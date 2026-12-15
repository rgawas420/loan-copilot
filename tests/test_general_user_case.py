"""General User case answers (CUSTOMER_CASE_ANSWERS=on): the same lenders, eligibility and layout as a partner's,
with no RM name, number, list passage, UM code or payout anywhere, and the 9paisa team's numbers instead."""
import pytest

import app.rag.chat as chat
from app.core import permissions
from app.core.config import get_settings
from app.rag import bankers, decision_card, followup, live_check, metering
from app.rag import profile as P
from tests.test_decision_card import _LLM, _match, _profile

RM_NAMES = ["RM Bajaj Finserv 0", "RM Bajaj Finserv 1", "RM HDFC Bank 0", "RM HDFC Bank 1", "RM Axis Bank 0"]


def _as(monkeypatch, kind, switch="on"):
    monkeypatch.setattr(get_settings(), "customer_case_answers", switch)
    monkeypatch.setattr(metering, "account_type", lambda: kind)
    monkeypatch.setattr(metering, "shows", lambda f: kind in permissions.FEATURES[f])


def _phones(m):
    return [b.phone for b in m.top]


# --- the match ------------------------------------------------------------------------------------------------------

def test_without_contacts_keeps_the_ranking_and_drops_every_contact():
    m = _match("Bajaj Finserv", "HDFC Bank", "Axis Bank", also=["Aavas Financiers"])
    m.top[0].notes.append("verify: also listed as 9800000000")
    out = bankers.without_contacts(m)
    assert [b.lender for b in out.top] == ["Bajaj Finserv", "HDFC Bank", "Axis Bank"]       # one row per lender
    assert all(not (b.name or b.phone or b.email or b.designation or b.branch or b.notes or b.ref) for b in out.top)
    assert out.contacts_hidden and out.rest == [] and out.more() is None and out.documents() == []
    assert out.also == ["Aavas Financiers"]
    table = out.table()
    assert table.splitlines()[0] == "| # | Lender | Contact |" and "| 1 | Bajaj Finserv | Through the 9paisa team |" in table
    assert not any(p in table for p in _phones(m)) and bankers.answer(out) == bankers.HIDDEN
    assert P.bankers_table(out) == table


def test_the_table_shows_five_and_the_rest_go_to_also_check():
    out = bankers.without_contacts(_match(*[f"Lender {i}" for i in range(7)], per=1))
    assert out.table().count("Through the 9paisa team") == 5
    assert P.also_check(out) == ["Lender 5", "Lender 6"]


@pytest.mark.parametrize("kind,switch,expected", [
    (permissions.CUSTOMER, "on", "lenders"), (permissions.CUSTOMER, "off", "hidden"),
    (permissions.PARTNER, "on", "bankers"), (permissions.BANKER, "on", "lenders"), (permissions.BANKER, "off", "hidden"),
    (permissions.PARTNER_PENDING, "on", "hidden"),
])
def test_find_for_case(kind, switch, expected, monkeypatch):
    _as(monkeypatch, kind, switch)
    monkeypatch.setattr(bankers, "_search", lambda *a, **k: _match("HDFC Bank", "Axis Bank"))
    m = bankers.find_for_case("Home Loan", "Pune")
    got = "hidden" if m.hidden else "lenders" if m.contacts_hidden else "bankers"
    assert got == expected
    if got != "bankers":
        assert not any(b.name or b.phone for b in m.top)


def test_a_customers_direct_rm_question_is_still_refused(monkeypatch):
    _as(monkeypatch, permissions.CUSTOMER)
    m = bankers.find("Home Loan", "Pune", ["HDFC Bank"])
    assert m.hidden and bankers.answer(m) == bankers.HIDDEN


def test_follow_ups_read_the_lenders_back():
    answer = ("### Lenders for this case\n\n| # | Lender | Contact |\n|---|---|---|\n| 1 | HDFC Bank | Through the 9paisa "
              "team |\n| 2 | Axis Bank | Through the 9paisa team |\n\n**Also check:** Aavas Financiers")
    assert followup.read_lenders(answer) == (["HDFC Bank", "Axis Bank"], ["Aavas Financiers"])


# --- the card -------------------------------------------------------------------------------------------------------

def test_card_for_a_general_user(monkeypatch):
    _as(monkeypatch, permissions.CUSTOMER)
    monkeypatch.setattr(get_settings(), "partner_card", "off")             # the partner switch does not matter
    from app.services import support
    monkeypatch.setattr(support, "contact_numbers", lambda: {"Home Loan": "9800011111", "customer_care": "18001234567"})
    card = decision_card.build(_profile(), bankers.without_contacts(_match("Bajaj Finserv", "HDFC Bank")))
    assert card["general"] is True and card["codes"] is False
    assert [x["rm"] for x in card["lenders"]] == [None, None]
    assert card["contact"] == {"product": "Home Loan", "phone": "9800011111", "tel": "+919800011111",
                               "customer_care": "18001234567", "customer_care_tel": "18001234567"}
    assert decision_card.with_codes(card) is None


def test_general_user_clear_first_points_to_the_9paisa_team(monkeypatch):
    _as(monkeypatch, permissions.CUSTOMER)
    p = _profile(); p.question = "Salaried. Customer has not filed ITR."
    card = decision_card.build(p, bankers.without_contacts(_match("HDFC Bank")))
    assert "The 9paisa team can check" in card["clear_first"] and "RM" not in card["clear_first"]


def test_no_card_for_a_customer_when_off(monkeypatch):
    _as(monkeypatch, permissions.CUSTOMER, "off")
    monkeypatch.setattr(get_settings(), "partner_card", "on")
    assert decision_card.build(_profile(), _match("HDFC Bank")) is None


# --- the whole answer -----------------------------------------------------------------------------------------------

def _stream(monkeypatch, kind, switch="on"):
    from langchain_core.documents import Document
    import app.rag.retrieval as retrieval
    _as(monkeypatch, kind, switch)
    monkeypatch.setattr(get_settings(), "partner_card", "off")
    doc = Document(page_content="Source: HL policy.pdf\nHDFC Bank funds salaried home loans in Pune.",
                   metadata={"source": "HL policy.pdf", "corpus": "urban_money"}, id="hl-1")
    monkeypatch.setattr(retrieval, "vector_hits", lambda q, k, lt, banks=None: [(doc, 0.8)])
    monkeypatch.setattr(retrieval, "keyword_hits", lambda q, k, exact: [])
    llm = _LLM()
    monkeypatch.setattr(chat, "_llm", lambda required=True: llm)
    monkeypatch.setattr(chat, "get_llm", lambda kind="fast", max_tokens=None: llm)
    monkeypatch.setattr(chat, "_read_profile", lambda q: _profile())
    monkeypatch.setattr(chat, "_typed_calc", lambda *a: False)
    monkeypatch.setattr(chat, "_is_profile", lambda *a: True)
    monkeypatch.setattr(P.Profile, "find_fit", lambda self: [])
    monkeypatch.setattr(bankers, "_search", lambda *a, **k: _match("Bajaj Finserv", "HDFC Bank", "Axis Bank"))
    monkeypatch.setattr(P, "um_codes", lambda lenders, lt: (_ for _ in ()).throw(AssertionError("codes looked up")))
    monkeypatch.setattr(chat, "_start_places", lambda prep: None)
    monkeypatch.setattr(live_check, "enabled", lambda: False)
    q = "Salaried, income 1.2 lakh a month, wants a 60 lakh home loan in Pune, give UM code too"
    return list(chat.stream("kb", q, history=[])), llm


def test_general_user_answer_has_lenders_and_no_contact_anywhere(monkeypatch):
    events, llm = _stream(monkeypatch, permissions.CUSTOMER)
    prompt = llm.prompts[0]
    assert "LENDERS TABLE" in prompt and "GENERAL USER" in prompt and "Bajaj Finserv" in prompt
    assert "| 1 | Bajaj Finserv | Through the 9paisa team |" in prompt
    assert not any(n in prompt for n in RM_NAMES) and "| Banker match" not in prompt and "BANKERS TABLE for" not in prompt
    card = dict(events)["decision"]
    assert card["general"] and all(x["rm"] is None for x in card["lenders"])
    blob = str(events)
    assert not any(n in blob for n in RM_NAMES)
    state = dict(events)["state"]
    assert not state.get("more_bankers")


def test_partner_answer_is_unchanged(monkeypatch):
    events, llm = _stream(monkeypatch, permissions.PARTNER)
    assert "BANKERS TABLE for" in llm.prompts[0] and "RM Bajaj Finserv 0" in llm.prompts[0]
    assert "GENERAL USER" not in llm.prompts[0] and "decision" not in dict(events)


def test_switch_off_customer_answer_is_as_before(monkeypatch):
    events, llm = _stream(monkeypatch, permissions.CUSTOMER, "off")
    assert "GENERAL USER" not in llm.prompts[0] and bankers.HIDDEN in llm.prompts[0]
    assert not any(n in llm.prompts[0] for n in RM_NAMES) and "decision" not in dict(events)
