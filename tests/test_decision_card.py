"""The partner decision card (app/rag/decision_card.py, PARTNER_ANSWERS_PLAN.md Stage 1): built by the app from its
own calculation and banker ranking, sent before the model writes, never shown to customers."""
import contextvars

import pytest
from langchain_core.documents import Document

import app.rag.chat as chat
import app.rag.retrieval as retrieval
from app.core.config import get_settings
from app.rag import bankers, decision_card, detail_states, live_check, metering
from app.rag import profile as P

ADMIN, PARTNER = {"id": 1, "role": "admin"}, {"id": 2, "role": "user"}
HL = {"loan_type": "Home Loan", "employment": "Salaried", "monthly_income": "1,20,000", "loan_amount": "60 lakh",
      "cibil": "760", "existing_emi": "15000", "property_location": "Pune", "property_value": "80 lakh"}


def _profile(**fields):
    f = {**HL, **fields}
    f = {k: v for k, v in f.items() if v is not None}
    p = P.Profile(question="case", fields=f)
    p.calc = P.compute(f)
    return p


def _banker(lender, i=0, phone=None):
    return bankers.Banker(lender=lender, name=f"RM {lender} {i}", phone=phone or f"98{abs(hash(lender + str(i))) % 10**8:08d}",
                          match="Strong", path="rm.xlsx", title="RM list", recency=202612, priority=1, designation="RM")


def _match(*lenders, also=(), per=2):
    top = [_banker(l, i) for l in lenders for i in range(per)]
    return bankers.Match(loan_type="Home Loan", city="Pune", top=top, also=list(also))


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setattr(get_settings(), "partner_card", "on")


# --- the switch -----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("mode,viewer,expected", [
    ("off", ADMIN, False), ("off", PARTNER, False), (None, ADMIN, False), ("yes", ADMIN, False),
    ("on", ADMIN, True), ("on", PARTNER, True), (" On ", PARTNER, True),
    ("admins", ADMIN, True), ("admins", PARTNER, False), ("admins", None, False),
])
def test_switch(mode, viewer, expected, monkeypatch):
    monkeypatch.setattr(get_settings(), "partner_card", mode)

    def run():
        detail_states.set_viewer(viewer)
        return decision_card.is_on()
    assert contextvars.copy_context().run(run) is expected


def test_customers_and_bankers_never_get_the_card(on, monkeypatch):
    monkeypatch.setattr(metering, "shows", lambda feature: feature != "rm_contacts")
    assert decision_card.is_on() is False
    assert decision_card.build(_profile(), _match("HDFC Bank")) is None


def test_off_builds_nothing(monkeypatch):
    monkeypatch.setattr(get_settings(), "partner_card", "off")
    assert decision_card.build(_profile(), _match("HDFC Bank")) is None


# --- the amount -----------------------------------------------------------------------------------------------------

def test_amount_within_uses_the_apps_own_calculation(on):
    p = _profile()
    card = decision_card.build(p, _match("HDFC Bank"))
    a = card["amount"]
    assert a["status"] == "within" and a["requested"] == "₹60.00 lakh"
    assert a["headline"] == p.calc["headline"] and a["max_loan"] == P.lakh(p.calc["max_loan"])
    assert a["gap"] == P.lakh(p.calc["max_loan"] - 60e5) and "to spare" in a["text"]
    assert card["clear_first"] == ""                                  # nothing stands out


def test_amount_above_names_the_gap_and_what_closes_it(on):
    card = decision_card.build(_profile(loan_amount="1 crore", property_value="2 crore"), _match("HDFC Bank"))
    a = card["amount"]
    assert a["status"] == "above" and "above the indicative maximum" in a["text"]
    assert card["clear_first"].startswith(f"The amount asked is about {a['gap']} above")


def test_the_calculations_own_warning_comes_before_the_gap(on):
    card = decision_card.build(_profile(loan_amount="1 crore"), _match("HDFC Bank"))      # 1 crore on 80 lakh
    assert card["amount"]["status"] == "above" and card["clear_first"].startswith("LTV 125% is above")


def test_no_income_is_not_calculated_and_says_why(on):
    card = decision_card.build(_profile(monthly_income=None), _match("HDFC Bank"))
    assert card["amount"] == {"status": "not_calculated", "text": "Not calculated yet: monthly income not provided."}
    assert card["clear_first"] == "Ask for the customer's monthly net income."
    assert "the customer's monthly net income" in card["missing"]


def test_no_amount_asked(on):
    card = decision_card.build(_profile(loan_amount=None), _match("HDFC Bank"))
    assert card["amount"]["status"] == "no_amount" and card["amount"]["headline"]


def test_an_unknown_existing_emi_is_never_counted_as_zero(on):
    card = decision_card.build(_profile(existing_emi=None, existing_loans="car loan running"), _match("HDFC Bank"))
    assert card["amount"]["status"] == "unknown"
    assert card["clear_first"] == "Get the existing loan's EMI: whether the amount fits depends on it."


def test_not_given_emis_are_flagged_on_the_amount(on):
    card = decision_card.build(_profile(existing_emi=None), _match("HDFC Bank"))
    assert card["amount"]["text"].endswith("Existing EMIs not deducted.")


# --- the lenders ----------------------------------------------------------------------------------------------------

def test_three_lenders_in_the_apps_order_one_rm_each(on):
    m = _match("Bajaj Finserv", "HDFC Bank", "ICICI Home Finance", "Axis Bank")
    card = decision_card.build(_profile(), m)
    assert [x["lender"] for x in card["lenders"]] == ["Bajaj Finserv", "HDFC Bank", "ICICI Home Finance"]
    assert [x["rm"]["name"] for x in card["lenders"]] == ["RM Bajaj Finserv 0", "RM HDFC Bank 0", "RM ICICI Home Finance 0"]
    assert all(x["rm"]["tel"].startswith("+9198") for x in card["lenders"])
    assert card["basis"] == _profile().ranking_basis()


def test_fewer_ranked_lenders_are_filled_from_also_check_without_an_rm(on):
    card = decision_card.build(_profile(), _match("HDFC Bank", also=["Aavas Financiers", "LIC HFL"]))
    assert [(x["lender"], x["rm"]) for x in card["lenders"][1:]] == [("Aavas Financiers", None), ("LIC HFL", None)]


def test_a_number_that_is_not_a_mobile_gets_no_call_link(on):
    m = bankers.Match(loan_type="Home Loan", city="Pune", top=[_banker("HDFC Bank", phone="020-2567")])
    assert decision_card.build(_profile(), m)["lenders"][0]["rm"]["tel"] == ""
    assert decision_card._tel("+91 98765 43210") == "+919876543210" and decision_card._tel("09876543210") == "+919876543210"


def test_fit_lenders_are_marked(on):
    p = _profile()
    p.fit = {"Aavas Financiers": object()}
    card = decision_card.build(p, _match("Aavas Financiers", "HDFC Bank"))
    assert [x["fit"] for x in card["lenders"]] == [True, False]


def test_no_rm_lists_note(on):
    m = _match()
    m.error = "RM lists unavailable"
    card = decision_card.build(_profile(), m)
    assert card["lenders"] == [] and "could not be read" in card["note"]
    assert decision_card.prompt_section(card) is None


# --- shapes the card leaves alone, follow-ups, buttons ---------------------------------------------------------------

@pytest.mark.parametrize("attr,value", [("explain", ["HDFC Bank"]), ("compare", ["HDFC Bank", "Axis Bank"])])
def test_why_and_compare_answers_get_no_card(on, attr, value):
    p = _profile()
    setattr(p, attr, value)
    assert decision_card.build(p, _match("HDFC Bank")) is None


def test_more_lenders_and_what_if_are_labelled(on):
    p = _profile()
    p.exclude, p.hypothetical, p.scenario = ["HDFC Bank"], True, "income 1.5 lakh"
    card = decision_card.build(p, _match("Axis Bank"))
    assert card["more"] is True and card["scenario"] == "income 1.5 lakh"


def test_buttons_send_the_follow_ups_partners_ask_most(on):
    card = decision_card.build(_profile(), _match("HDFC Bank"))
    assert [a["label"] for a in card["actions"]] == ["More lenders", "Why these lenders?", "Documents"]
    assert all(a["send"] is True and a["text"] for a in card["actions"])


def test_a_failure_leaves_the_card_out_never_the_answer(on, monkeypatch):
    monkeypatch.setattr(decision_card, "_amount", lambda p: 1 / 0)
    assert decision_card.build(_profile(), _match("HDFC Bank")) is None


# --- UM codes (looked up while the answer is written) ---------------------------------------------------------------

def test_codes_are_added_later_and_missing_ones_left_blank(on, monkeypatch):
    monkeypatch.setattr(P, "um_codes", lambda lenders, lt: {"HDFC Bank": "616973", "Axis Bank": "Not in code book"})
    card = decision_card.build(_profile(), _match("HDFC Bank", "Axis Bank"))
    assert card["codes"] is True and all("code" not in x for x in card["lenders"])
    later = decision_card.with_codes(card)
    assert [x["code"] for x in later["lenders"]] == ["616973", ""] and later["codes"] is False
    assert all("code" not in x for x in card["lenders"])                   # the first card is not changed


def test_no_codes_for_accounts_without_partner_documents(on, monkeypatch):
    monkeypatch.setattr(metering, "shows", lambda feature: feature == "rm_contacts")
    card = decision_card.build(_profile(), _match("HDFC Bank"))
    assert card["codes"] is False and decision_card.with_codes(card) is None


def test_no_code_found_sends_no_second_card(on, monkeypatch):
    monkeypatch.setattr(P, "um_codes", lambda lenders, lt: {l: "Not in code book" for l in lenders})
    assert decision_card.with_codes(decision_card.build(_profile(), _match("HDFC Bank"))) is None


# --- the written answer is told the card's lenders ------------------------------------------------------------------

def test_prompt_section_names_the_cards_lenders_in_order(on):
    card = decision_card.build(_profile(), _match("Bajaj Finserv", "HDFC Bank"))
    title, body = decision_card.prompt_section(card)
    assert title.startswith("DECISION CARD") and "same order" in title and body == "Bajaj Finserv, HDFC Bank"


# --- in the stream --------------------------------------------------------------------------------------------------

class _LLM:
    def __init__(self):
        self.prompts = []

    def stream(self, messages):
        self.prompts.append("\n".join(m.content for m in messages))
        for p in ("I would start ", "with Bajaj Finserv."):
            yield type("Chunk", (), {"content": p})()

    def invoke(self, messages):
        return type("Msg", (), {"content": "ok"})()


def _stream(monkeypatch, mode):
    monkeypatch.setattr(get_settings(), "partner_card", mode)
    doc = Document(page_content="Source: HL policy.pdf\nBajaj Finserv funds salaried home loans in Pune.",
                   metadata={"source": "HL policy.pdf", "corpus": "urban_money"}, id="hl-1")
    monkeypatch.setattr(retrieval, "vector_hits", lambda q, k, lt, banks=None: [(doc, 0.8)])
    monkeypatch.setattr(retrieval, "keyword_hits", lambda q, k, exact: [])
    llm = _LLM()
    monkeypatch.setattr(chat, "_llm", lambda required=True: llm)
    monkeypatch.setattr(chat, "get_llm", lambda kind="fast", max_tokens=None: llm)
    monkeypatch.setattr(chat, "_read_profile", lambda q: _profile())
    monkeypatch.setattr(chat, "_typed_calc", lambda *a: False)              # the customer-profile route
    monkeypatch.setattr(chat, "_is_profile", lambda *a: True)
    monkeypatch.setattr(P.Profile, "find_fit", lambda self: [])
    monkeypatch.setattr(bankers, "find", lambda *a, **k: _match("Bajaj Finserv", "HDFC Bank", "Axis Bank"))
    monkeypatch.setattr(P, "um_codes", lambda lenders, lt: {"HDFC Bank": "616973"})
    monkeypatch.setattr(chat, "_start_places", lambda prep: None)
    monkeypatch.setattr(live_check, "enabled", lambda: False)
    q = "Salaried customer, income 1.2 lakh a month, wants a 60 lakh home loan in Pune, CIBIL 760, EMI 15000"
    return list(chat.stream("kb", q, history=[])), llm


def test_stream_sends_the_card_before_the_first_word_then_its_codes(monkeypatch):
    events, llm = _stream(monkeypatch, "on")
    kinds = [k for k, _ in events]
    first, token = kinds.index("decision"), kinds.index("token")
    assert first < token
    card = events[first][1]
    assert [x["lender"] for x in card["lenders"]] == ["Bajaj Finserv", "HDFC Bank", "Axis Bank"]
    later = [p for k, p in events if k == "decision"][1:]
    assert len(later) == 1 and [x["code"] for x in later[0]["lenders"]] == ["", "616973", ""]
    assert kinds.index("decision", first + 1) > token
    assert "DECISION CARD" in llm.prompts[0] and "Bajaj Finserv, HDFC Bank, Axis Bank" in llm.prompts[0]


def test_stream_off_is_exactly_as_before(monkeypatch):
    events, llm = _stream(monkeypatch, "off")
    assert "decision" not in [k for k, _ in events]
    assert "DECISION CARD" not in llm.prompts[0]


# --- the "Find suitable banks" result -------------------------------------------------------------------------------

RESULT = {"top_lender": "Aavas Financiers", "red_flags": [],
          "eligibility_calc": {"indicative_max_loan": 4200000, "requested": 4500000, "existing_emi_known": True},
          "rm_contacts": {"city": "Pune", "loan_type": "Home Loan", "lenders": [
              {"lender": "Aavas Financiers", "suggested": True, "bankers": [
                  {"name": "RM A", "phone": "9876543210"}, {"name": "RM A2", "phone": "9876500000"}]},
              {"lender": "HDFC Bank", "suggested": False, "bankers": []},
              {"lender": "Axis Bank", "suggested": False, "bankers": [{"name": "RM C", "phone": "020-1234"}]}]}}
CUSTOMER = {"id": 3, "role": "user", "account_type": "customer"}


def test_result_card_one_rm_per_suggested_lender(on):
    card = decision_card.for_result(RESULT, PARTNER)
    assert [(x["lender"], x["rm"] and x["rm"]["name"]) for x in card["lenders"]] == [
        ("Aavas Financiers", "RM A"), ("HDFC Bank", None), ("Axis Bank", "RM C")]
    assert card["lenders"][0]["rm"]["tel"] == "+919876543210" and card["lenders"][2]["rm"]["tel"] == ""
    a = card["amount"]
    assert a["status"] == "above" and a["gap"] == "₹3.00 lakh" and card["clear_first"].startswith("The amount asked")


def test_result_card_red_flag_comes_first(on):
    card = decision_card.for_result({**RESULT, "red_flags": ["CIBIL below 650"]}, PARTNER)
    assert card["clear_first"] == "CIBIL below 650"


@pytest.mark.parametrize("mode,user,expected", [
    ("on", PARTNER, True), ("on", ADMIN, True), ("on", None, False), ("off", ADMIN, False),
    ("admins", ADMIN, True), ("admins", PARTNER, False),
])
def test_result_card_switch(mode, user, expected, monkeypatch):
    monkeypatch.setattr(get_settings(), "partner_card", mode)
    assert (decision_card.for_result(RESULT, user) is not None) is expected


def test_result_card_never_for_customers_or_bankers(on, monkeypatch):
    monkeypatch.setattr(get_settings(), "account_types", "on")
    assert decision_card.for_result(RESULT, CUSTOMER) is None
    assert decision_card.for_result(RESULT, {"id": 4, "role": "user", "account_type": "banker"}) is None
    assert decision_card.for_result(RESULT, {"id": 5, "role": "user", "account_type": "partner",
                                             "review_status": "pending"}) is None


def test_result_without_a_lender_gets_no_card(on):
    assert decision_card.for_result({"status": "More Information Required"}, PARTNER) is None


# --- income nobody can document yet (2026-12-14, commercial vehicle case: "haven't filed ITR, only Udyam") -----------

CV_Q = ("Commercial vehicle purchase in Mumbai, loan 20 lakh, monthly income 1,20,000. Customer haven't filed ITR, "
        "only has Udyam as business proof. 7 years in business.")


def _cv(question=CV_Q, **fields):
    p = _profile(loan_type="Commercial Vehicle", employment=None, property_value=None, existing_emi=None,
                 loan_amount="20 lakh", property_location="Mumbai", **fields)
    p.question = question
    return p


@pytest.mark.parametrize("text", ["Customer haven't filed ITR", "no ITR", "ITR not filed", "has not filed ITRs yet",
                                  "ITR nahi hai", "without ITR", "salary in cash", "no income proof"])
def test_income_proof_gaps_are_found(text):
    assert decision_card.income_proof_gap(_cv(question=f"HL case. {text}."))


@pytest.mark.parametrize("text", ["ITR for 3 years available", "2 years ITR filed", "ITR income 14 lakh",
                                  "salaried, Form 16 available"])
def test_filed_itrs_are_not_a_gap(text):
    assert decision_card.income_proof_gap(_cv(question=f"HL case. {text}.")) == ""


def test_no_itr_comes_first_and_the_amount_says_unverified(on):
    card = decision_card.build(_cv(), _match("Tata Capital"))
    assert card["clear_first"].startswith("No ITR filed: lenders may not accept the stated ")
    assert "Ask each RM which income proof" in card["clear_first"]
    assert card["amount"]["income_unverified"] is True and card["amount"]["text"].endswith("no document supports yet.")


def test_a_documented_case_is_unchanged(on):
    card = decision_card.build(_profile(), _match("HDFC Bank"))
    assert "income_unverified" not in card["amount"] and card["clear_first"] == ""


# --- employment read from a business description ------------------------------------------------------------------

@pytest.mark.parametrize("question,expected", [
    (CV_Q, "Self-employed"),
    ("Customer runs a kirana shop in Pune for 10 years, needs 5 lakh", "Self-employed"),
    ("Transporter with a fleet of 3 trucks wants a CV loan", "Self-employed"),
    ("Salaried customer, salary 80k, also has a small side business", None),
    ("Customer has a job at TCS, wants a home loan", None),
    ("Customer wants a 40 lakh home loan in Pune", None),
])
def test_employment_is_read_from_a_business_description(question, expected):
    fields = {}
    P._infer_employment(question, fields)
    assert fields.get("employment") == expected


def test_a_stated_employment_is_never_replaced():
    fields = {"employment": "Salaried"}
    P._infer_employment("Udyam registered business", fields)
    assert fields["employment"] == "Salaried"
