"""Stage 3 of the formula masters: Document Chat routes eligibility and the new formulas through the planner, asks for
the loan product when it is unclear, shows the binding cap, parameter labels and status, recalculates follow-ups,
and falls back to the app's own table when the model's answer carries a figure the app did not compute."""
import pytest

from app.rag import doc_calc, grounding, statement
from app.rag.doc_calc import Item, Pick, Plan
from app.services import doc_chat_store as store
from tests.test_doc_calc import _planned, _statement
from tests.test_doc_chat_answer import FakeLLM, _ask, _setup, isolated  # noqa: F401  (isolated: autouse fixture)


@pytest.fixture(autouse=True)
def no_models(monkeypatch):
    monkeypatch.setattr(statement, "_model_labels", lambda *a, **k: None)
    doc_calc._analyses.clear()


def _meta(u, sid):
    return store.messages(u["id"], sid)[-1]["meta"]


def _user(**v):
    return [Pick(input=k, source="user", value=x) for k, x in v.items()]


# ------------------------------------------------------------------ routing without a model
@pytest.mark.parametrize("q,pid", [
    ("How much machinery loan can he get on this invoice?", "machinery"), ("home loan eligibility", "hl"),
    ("max LAP for this property", "lap"), ("can we do a car loan of 8 lakh", "car"), ("CC limit for this stock", "wc"),
])
def test_products_are_recognised(q, pid):
    assert doc_calc.product_named(q) == pid


def test_eligibility_questions_are_wanted_and_their_formulas_asked_for():
    q = "How much home loan can he get?"
    assert doc_calc.wanted(q, None) and doc_calc.asked_for("eligibility.hl", q)
    assert doc_calc.wanted("what is the drawing power on this stock statement", None)
    assert doc_calc.asked_for("business.drawing_power", "drawing power please")
    assert doc_calc.asked_for("education.max_loan", "education loan after moratorium")
    assert not doc_calc.asked_for("eligibility.hl", "summarise the sanction letter")


def test_the_planner_sees_a_relevant_catalogue_not_all_160_formulas():
    ids = doc_calc.relevant("How much home loan can he get? FOIR 60%")
    assert len(ids) <= doc_calc.CATALOGUE_MAX and "eligibility.hl" in ids and "loan.foir" in ids
    ids = doc_calc.relevant("drawing power on this stock statement")
    assert "business.drawing_power" in ids and not any(i.startswith("eligibility.") for i in ids)
    prev = [{"formula_id": "education.max_loan"}]
    assert doc_calc.relevant("now with 48 months", previous=prev)[0] == "education.max_loan"


def test_code_routes_a_named_product_even_when_the_planner_picks_plain_foir():
    plain = Plan(calculate=True, items=[Item(formula="loan.foir", inputs=_user(monthly_income="1,00,000")
                                             + [Pick(input="existing_emis", source="user", value="20,000")])])
    p = doc_calc.route_eligibility(plain, "How much home loan can he get?", "", None)
    assert [i.formula for i in p.items] == ["eligibility.hl"]
    assert {x.input for x in p.items[0].inputs} == {"monthly_income", "existing_emi"}
    vague = doc_calc.route_eligibility(plain, "How much loan can he get?", "", None)
    assert vague.ask_product and not vague.items
    later = doc_calc.route_eligibility(plain, "How much loan can he get?", "we discussed his car loan", None)
    assert [i.formula for i in later.items] == ["eligibility.car"]                     # named earlier in the chat
    asked = Plan(calculate=True, items=[Item(formula="loan.foir")])
    assert doc_calc.route_eligibility(asked, "calculate FOIR", "", None) is asked       # not an eligibility question


# ------------------------------------------------------------------ through Document Chat
def test_an_unclear_product_is_asked_for_not_guessed(monkeypatch):
    c, u, sid, llm = _setup(monkeypatch, files=(("statement.txt", _statement()),))
    _planned(monkeypatch, Plan(calculate=False, ask_product=True))
    _ask(c, sid, "How much loan can he get?")
    p = llm.prompts[-1]
    assert "the loan product is needed" in p and "Which loan is this for?" in p
    assert _meta(u, sid).get("calc_ask") == "product"


def test_home_loan_eligibility_shows_binding_cap_parameters_and_status(monkeypatch):
    c, u, sid, llm = _setup(monkeypatch, files=(("statement.txt", _statement()),))
    plan = Plan(calculate=True, items=[Item(formula="eligibility.hl", inputs=_user(
        monthly_income="1,00,000", existing_emi="20,000", value="48 lakh", lender="ICICI"))])
    _planned(monkeypatch, plan)
    _ask(c, sid, "How much home loan can he get with income 1,00,000, EMI 20,000, property value 48 lakh, ICICI?")
    p = llm.prompts[-1]
    assert "Home loan: indicative eligibility" in p and "| Indicative loan | ₹38,40,000 |" in p
    assert "| Binding | LTV |" in p and "ICICI Bank evidence, pending verification" in p
    assert "illustrative default, not a lender rule" in p and "Document Chat status | Unverified" in p
    assert "Binding constraint" in p and "Please provide" in p                       # the answer rules
    saved = _meta(u, sid)["calc"][0]
    assert saved["formula_id"] == "eligibility.hl" and saved["result"]["value"] == 3840000


def test_a_follow_up_changes_one_input_and_keeps_the_rest(monkeypatch):
    c, u, sid, llm = _setup(monkeypatch, files=(("statement.txt", _statement()),))
    first = Plan(calculate=True, items=[Item(formula="eligibility.pl", inputs=_user(
        monthly_income="1,00,000", existing_emi="20,000", foir="60%", roi="12%", years="5 years"))])
    again = Plan(calculate=True, uses_previous=True, items=[Item(formula="eligibility.pl", inputs=[
        Pick(input="years", source="user", value="84 months", hypothetical=True)])])
    _planned(monkeypatch, first, again)
    _ask(c, sid, "Personal loan eligibility: income 1,00,000, EMI 20,000, FOIR 60%, 12%, 5 years")
    assert _meta(u, sid)["calc"][0]["result"]["value"] == 1798202
    _ask(c, sid, "what if the tenure is 84 months?")
    second = _meta(u, sid)["calc"][0]
    assert second["hypothetical"] and second["inputs"]["years"]["value"] == 7
    assert second["inputs"]["monthly_income"]["value"] == 100000                      # kept from the first
    assert second["result"]["value"] == pytest.approx(40000 / doc_calc.formulas.FORMULAS["loan.emi_factor"]
                                                      .compute({"roi": 12, "years": 7}).value, abs=50)


def test_a_figure_the_app_did_not_compute_gives_the_apps_table(monkeypatch):
    c, u, sid, llm = _setup(monkeypatch, files=(("statement.txt", _statement()),))
    plan = Plan(calculate=True, items=[Item(formula="eligibility.pl", inputs=_user(
        monthly_income="1,00,000", existing_emi="20,000", foir="60%", roi="12%", years="5 years"))])
    _planned(monkeypatch, plan)
    monkeypatch.setattr(grounding, "verify_figures", lambda answer, evidence, q: ["₹99,99,999"]
                        if "Indicative calculation only" not in answer or "99,99,999" in answer else [])
    ev, _, _ = _ask(c, sid, "Personal loan eligibility: income 1,00,000, EMI 20,000, FOIR 60%, 12%, 5 years")
    text = [p for k, p in ev if k == "replace"][-1]                                   # the app's table replaced it
    assert "₹17,98,202" in text and "Indicative calculation only" in text
    assert store.messages(u["id"], sid)[-1]["text"] == text
    assert _meta(u, sid)["calc_template"] is True
