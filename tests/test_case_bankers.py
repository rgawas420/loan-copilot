"""A banker request in a chat about a customer ("provide rm list", 2026-11-24): the loan case's loan type and place
stand in for what the message leaves out; a town the RM lists do not name is searched as its district city, and the
answer says so; with no place, the app asks for the city. Never a model reading raw rows from every city."""
from types import SimpleNamespace

import pytest

import app.rag.bankers as bankers_mod
import app.rag.chat as chat
import app.rag.retrieval as retrieval
from app.rag import case_memory as cm, live_check, states
from app.services import banker_directory, places
from tests.test_profile import AUG

CITIES = {"solapur": "Solapur", "pune": "Pune"}
ROW = ("Lender Name: Bajaj Finserv | Type of Loan: Business Loan | City*: Solapur | Bank/ NBFC RM Name: Test Banker | "
       "Bank/ NBFC RM Contact No: 9876500011")


def _match(lt, city, lenders=None):
    m = bankers_mod.Match(loan_type=lt, city=city)
    return bankers_mod.rank(m, [(AUG, ROW.replace("Solapur", city))] if city == "Solapur" else [],
                            {AUG: {"title": "RM List Aug 2026"}}, {})


@pytest.fixture(autouse=True)
def directory(monkeypatch):
    monkeypatch.setattr(banker_directory, "known_city", lambda t: next((v for k, v in CITIES.items()
                                                                       if k in (t or "").lower()), ""))
    monkeypatch.setattr(places, "district", lambda t: {"mohol": "Solapur", "baramati": "Pune"}.get((t or "").lower()))
    found = []
    monkeypatch.setattr(bankers_mod, "find", lambda lt, city, lenders=None, **k: found.append((lt, city)) or _match(lt, city))
    return found


def _memory(**facts):
    case = SimpleNamespace(facts=facts, original_question="", id="c1")
    return SimpleNamespace(applies=True, case=case, hypothetical={}, trace=lambda: {"case": "c1"},
                           loan_type=lambda: facts.get("loan_type", ""), search_context=lambda: {"loan_type": facts.get("loan_type", "")},
                           section=lambda: None, details=lambda: {})


def _plan(q, lt="Business Loan"):
    return retrieval.understand(q, [], lt, use_llm=False)


# ------------------------------------------------------------------ the place a partner labelled
@pytest.mark.parametrize("text,place", [
    ("-Location: Royal Hotel and location : Mohol", "Mohol"),          # the 2026-11-24 case: the last label wins
    ("City - Baramati, Pune district", "Baramati"),
    ("Location: NA", ""), ("Customer location : near the highway", ""), ("Location: Opp. bus stand", ""),
])
def test_a_labelled_place_is_read_as_written(text, place):
    assert cm._labelled_place(text) == place


def test_the_case_keeps_a_town_the_lists_do_not_name():
    facts, _ = cm.read("Loan Type: Business Loan\n-Location: Royal Hotel and location : Mohol\n-CIBIL: 650")
    assert facts["property_location"] == "Mohol" and facts["loan_type"] == "Business Loan"


# ------------------------------------------------------------------ the decision
def test_a_town_is_searched_as_its_district_city_and_the_answer_says_so(directory):
    r = chat._case_bankers("provide rm list", _plan("provide rm list"), _memory(loan_type="Business Loan",
                                                                               property_location="Mohol"))
    assert r.match and r.match.top and directory == [("Business Loan", "Solapur")]
    assert "**Mohol**" in r.note and "**Solapur**" in r.note and "district" in r.note


def test_a_city_in_the_message_is_used_with_the_cases_loan_type(directory):
    r = chat._case_bankers("send banker list in Solapur", _plan("send banker list in Solapur"),
                           _memory(loan_type="Business Loan", property_location="Mohol"))
    assert r.match and r.note == "" and directory == [("Business Loan", "Solapur")]


def test_without_a_place_the_app_asks_for_the_city(directory):
    r = chat._case_bankers("provide rm list", _plan("provide rm list"), _memory(loan_type="Business Loan"))
    assert r.match is None and r.ask.startswith("Which city should I search?") and directory == []
    r = chat._case_bankers("provide rm list", _plan("provide rm list", lt=None), _memory())
    assert "loan type" in r.ask
    assert chat._case_bankers("provide rm list", _plan("provide rm list"), None) is None   # no case: usual routes


# ------------------------------------------------------------------ 2026-12-01: the case sheet and "About the result"
def test_the_case_sheets_pin_gives_the_city_when_nothing_was_typed(directory, monkeypatch):
    monkeypatch.setattr(places, "pin_place", lambda pin: {"413213": {"city": "Mohol", "district": "Solapur"}}.get(pin))
    sheet = {"loan_type": "Business Loan", "pin": "413213", "name": "Ravi"}
    r = chat._case_bankers("provide rm list", _plan("provide rm list"), None, sheet)
    assert r.match and r.match.top and directory == [("Business Loan", "Solapur")]
    assert "413213" in r.note and "Solapur" in r.note


def test_the_case_sheets_town_is_searched_as_its_district(directory):
    r = chat._case_bankers("rm list", _plan("rm list"), None, {"loan_type": "Business Loan", "location": "Mohol"})
    assert r.match and directory == [("Business Loan", "Solapur")] and "Mohol" in r.note


def test_about_the_result_the_rms_are_for_its_suggested_lenders(directory, monkeypatch):
    asked = []
    monkeypatch.setattr(bankers_mod, "find", lambda lt, city, lenders=None, **k: asked.append(lenders) or _match(lt, city))
    monkeypatch.setattr(banker_directory, "canonical_lender", lambda n: (n, True))
    result = {"top_lender": "Bajaj Finserv", "alternative_lenders": [
        {"lender": "Axis Bank", "status": "Not Suitable"}, {"lender": "HDFC Bank", "status": "Strong Match"}]}
    r = chat._case_bankers("give rm contact numbers", _plan("give rm contact numbers"), None,
                           {"loan_type": "Business Loan", "location": "Solapur"}, result)
    assert r.match and asked == [["Bajaj Finserv"], ["HDFC Bank"]]            # in order; never the "Not Suitable" one
    asked.clear()
    r = chat._case_bankers("Axis bank rm list", _plan("Axis bank rm list"), None,
                           {"loan_type": "Business Loan", "location": "Solapur"}, result)
    assert asked and asked[0] == ["Axis Bank"]                                  # a bank the partner names wins
    assert chat._case_bankers("why not HDFC?", _plan("why not HDFC?"), None,
                              {"loan_type": "Business Loan", "location": "Solapur"}, result) is None   # not an RM request


def test_a_place_with_no_district_or_no_rm_asks_for_a_nearby_city(directory):
    r = chat._case_bankers("provide rm list", _plan("provide rm list"), _memory(loan_type="Business Loan",
                                                                               property_location="Nowhereville"))
    assert "No Business Loan RM is listed for **Nowhereville**" in r.ask
    r = chat._case_bankers("rm list", _plan("rm list"), _memory(loan_type="Business Loan", property_location="Baramati"))
    assert r.ask.startswith("No Business Loan RM is listed for **Pune**")          # district found, no RM there


def test_other_questions_keep_their_routes():
    mem = _memory(loan_type="Business Loan", property_location="Mohol")
    assert chat._case_bankers("who is eligible?", _plan("who is eligible?"), mem) is None
    assert chat._case_bankers("RM payout for Bajaj", _plan("RM payout for Bajaj"), mem) is None
    kotak = chat._case_bankers("Kotak RM list", _plan("Kotak RM list"), mem)   # the case's place, that lender
    assert kotak.match is not None and "**Solapur**" in kotak.note
    assert chat._case_bankers("Kotak RM list", _plan("Kotak RM list"), _memory(loan_type="Business Loan")) is None
    assert chat._case_bankers("car loan RM in Pune", _plan("car loan RM in Pune"), mem) is None   # names it all


# ------------------------------------------------------------------ in the answer path
def _kb(monkeypatch):
    monkeypatch.setattr(retrieval, "vector_hits", lambda q, k, lt, banks=None: [])
    monkeypatch.setattr(retrieval, "keyword_hits", lambda q, k, exact: [])
    monkeypatch.setattr(retrieval, "bank_keyword_hits", lambda q, k, banks: [])
    monkeypatch.setattr(retrieval, "raw_hits", lambda q, k: [])
    monkeypatch.setattr(live_check, "enabled", lambda: False)


def test_provide_rm_list_answers_with_the_apps_banker_table(monkeypatch):
    _kb(monkeypatch)
    mem = _memory(loan_type="Business Loan", property_location="Mohol")
    prep = chat.Prepared("kb", "provide rm list", {}, {}, None, [], [], "", use_llm=False, memory=mem)
    assert prep.banker_table and prep.direct.startswith("No Business Loan RM is listed for **Mohol**")
    assert "Test Banker" in prep.direct and "9876500011" in prep.direct


def test_provide_rm_list_without_a_place_is_the_apps_question(monkeypatch):
    _kb(monkeypatch)
    prep = chat.Prepared("kb", "provide rm list", {}, {}, None, [], [], "", use_llm=False,
                         memory=_memory(loan_type="Business Loan"))
    assert prep.direct.startswith("Which city should I search?") and prep.state == states.MORE_INFORMATION_REQUIRED
    assert not prep.lookup and not prep.banker_table
