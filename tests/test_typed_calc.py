"""New Chat calculations from typed figures (app/rag/typed_calc.py): FOIR, EMI and eligibility go to the formula
library with only the figures the user wrote; a missing figure is asked for, never assumed; a figure the user never
wrote is rejected; an eligibility question with no product asks which loan; a follow-up keeps the earlier figures;
a question asking for banks or RMs stays with the customer-profile flow; the calculators New Chat already had keep
their questions. The planner (a model) is replaced here by fixed plans: what is tested is the app's side."""
import pytest

import app.rag.calc_question as cq
import app.rag.chat as chat
import app.rag.retrieval as retrieval
from app.rag import doc_calc, typed_calc
from app.rag.doc_calc import Item, Pick, Plan

HISTORY = [{"role": "user", "text": "Calculate EMI for 25 lakh at 9.5% for 20 years"},
           {"role": "assistant", "text": "The EMI is ..."}]


# ------------------------------------------------------------------ which questions come here
@pytest.mark.parametrize("q, history", [
    ("Income 2L, existing EMI 40k, calculate FOIR and loan eligibility", []),
    ("custmer incom 2 lakh emi 40k calclate foir", []),
    ("customer income 2 lakh monthly property 1 cr how much loan", []),
    ("Calculate EMI for 25 lakh at 9.5% for 20 years", []),
    ("Calculate home loan eligibility for monthly income of 2 lakh", []),
    ("Calculate at 10% for 20 years", HISTORY),
    ("What if income is 2.5 lakh?", [{"role": "user", "text": "Calculate home loan eligibility, income 2 lakh"}]),
    ("Existing EMI is 35,000", [{"role": "user", "text": "Calculate home loan eligibility, income 2 lakh"}]),
])
def test_calculation_requests_go_to_the_formula_library(q, history):
    assert chat._typed_calc("kb", q, history, [], "")


@pytest.mark.parametrize("q, history", [
    ("Salaried customer income 85,000 a month wants a 40 lakh home loan in Pune, which bank can fund him?", []),
    ("Income 2L, EMI 40k, which lenders can do LAP?", []),
    ("Bajaj RM contact in Pune for 50 lakh LAP", []),
    ("What is the max LTV for 1 cr LAP at ICICI?", []),
    ("HDFC home loan ROI for 50 lakh?", []),
    ("Explain FOIR", []),
    ("DSCR for PAT 12L, depreciation 3L, interest 4L, repayment 10L a year", []),   # New Chat's own calculator
    ("Existing EMI is 35,000", []),                       # no calculation asked for anywhere
    ("City Pune", [{"role": "user", "text": "Calculate home loan eligibility, income 2 lakh"}]),
    ("HDFC LAP for 50 lakh?", [{"role": "user", "text": "Bajaj LAP RM in Pune"}]),
])
def test_other_questions_keep_their_route(q, history):
    assert not chat._typed_calc("kb", q, history, [], "")


def test_never_for_uploads_continuations_or_case_follow_ups():
    q = "Income 2L, existing EMI 40k, calculate FOIR"
    assert not chat._typed_calc("kb", q, [], [("a.pdf", "text")], "")
    assert not chat._typed_calc("kb", q, [], [], "partial answer")
    assert not chat._typed_calc("ask", q, [], [], "")


# ------------------------------------------------------------------ the app's side of the calculation
def _plan(monkeypatch, plan):
    seen = []
    monkeypatch.setattr(doc_calc, "_plan", lambda q, fs, ps, prev, h: seen.append((q, fs, ps, h)) or plan)
    return seen


def test_foir_is_computed_from_the_typed_figures_only(monkeypatch):
    seen = _plan(monkeypatch, Plan(calculate=True, items=[Item(formula="loan.foir", inputs=[
        Pick(input="monthly_income", source="user", value="2L"),
        Pick(input="existing_emis", source="user", value="40k", label="Existing EMI")])]))
    t = typed_calc.run("Income 2L, existing EMI 40k, calculate FOIR", [])
    assert seen and seen[0][1] == [] and seen[0][2] == []          # no documents: no facts, no passages
    c = t.outcome.calcs[0]
    assert c.result.value == pytest.approx(0.2)                   # 40,000 / 2,00,000
    assert c.inputs["monthly_income"].source == "your message"
    title, body = t.section()
    assert title.startswith("CALCULATION") and "20" in body and "your message" in body
    assert t.trace()["calcs"][0]["formula"] == "loan.foir"


def test_a_figure_the_user_never_wrote_is_rejected_and_reported_missing(monkeypatch):
    _plan(monkeypatch, Plan(calculate=True, items=[Item(formula="loan.foir", inputs=[
        Pick(input="monthly_income", source="user", value="3 lakh"),            # invented
        Pick(input="existing_emis", source="user", value="40k", label="EMI")])]))
    t = typed_calc.run("Existing EMI 40k, calculate FOIR", [])
    c = t.outcome.calcs[0]
    assert "monthly_income" not in c.inputs and any("not in your message" in r for r in c.rejected)
    assert "Missing inputs: monthly_income" in t.section()[1]


def test_a_follow_up_keeps_the_earlier_figures_and_changes_only_the_new_one(monkeypatch):
    _plan(monkeypatch, Plan(calculate=True, items=[Item(formula="loan.emi", inputs=[
        Pick(input="principal", source="user", value="25 lakh"),                # from the earlier message
        Pick(input="roi", source="user", value="10%"), Pick(input="years", source="user", value="20")])]))
    t = typed_calc.run("Calculate at 10% for 20 years", HISTORY)
    c = t.outcome.calcs[0]
    assert c.inputs["principal"].value == 2_500_000 and c.inputs["roi"].value == 10 and c.result.value
    assert not c.rejected


def test_figures_from_the_assistants_answer_are_never_inputs(monkeypatch):
    _plan(monkeypatch, Plan(calculate=True, items=[Item(formula="loan.emi", inputs=[
        Pick(input="principal", source="user", value="30 lakh"),                # only in the assistant's text
        Pick(input="roi", source="user", value="10%"), Pick(input="years", source="user", value="20")])]))
    history = [{"role": "user", "text": "Calculate EMI at 9.5% for 20 years"},
               {"role": "assistant", "text": "For a loan of 30 lakh the EMI is ..."}]
    c = typed_calc.run("Calculate at 10% for 20 years", history).outcome.calcs[0]
    assert "principal" not in c.inputs and any("not in your message" in r for r in c.rejected)
    assert c.result is None or c.result.value is None


def test_eligibility_without_a_product_asks_which_loan(monkeypatch):
    _plan(monkeypatch, Plan(calculate=True, items=[Item(formula="loan.max_by_foir", inputs=[
        Pick(input="monthly_income", source="user", value="2 lakh")])]))
    t = typed_calc.run("customer income 2 lakh, how much loan can he get? calculate", [])
    assert t.outcome.ask == doc_calc.PRODUCT_QUESTION and t.section()[1] == doc_calc.PRODUCT_QUESTION


def test_foir_and_eligibility_without_a_product_computes_foir_and_asks_the_product(monkeypatch):
    """The spec's example: "Income 2 lakh, existing EMI 40k. Calculate FOIR and loan eligibility"."""
    _plan(monkeypatch, Plan(calculate=True, items=[
        Item(formula="loan.foir", inputs=[Pick(input="monthly_income", source="user", value="2 lakh"),
                                          Pick(input="existing_emis", source="user", value="40k", label="EMI")]),
        Item(formula="loan.max_by_foir", inputs=[Pick(input="monthly_income", source="user", value="2 lakh")])]))
    t = typed_calc.run("Customer income 2 lakh monthly, existing EMI 40k. Calculate FOIR and loan eligibility.", [])
    assert [c.formula.id for c in t.outcome.calcs] == ["loan.foir"]
    assert t.outcome.calcs[0].result.value == pytest.approx(0.2)
    body = t.section()[1]
    assert "Loan eligibility (not started: the loan product is needed)" in body and doc_calc.PRODUCT_QUESTION in body


def test_eligibility_for_a_named_product_uses_its_formula(monkeypatch):
    _plan(monkeypatch, Plan(calculate=True, items=[Item(formula="loan.max_by_foir", inputs=[
        Pick(input="monthly_income", source="user", value="2 lakh")])]))
    t = typed_calc.run("Calculate home loan eligibility for monthly income of 2 lakh", [])
    assert t.outcome.calcs[0].formula.id == "eligibility.hl"


def test_nothing_to_calculate_falls_back_to_the_usual_answer(monkeypatch):
    _plan(monkeypatch, Plan(calculate=False))
    assert typed_calc.run("Income 2L, existing EMI 40k, calculate FOIR", []) is None
    _plan(monkeypatch, None)                                                     # the planner failed
    assert typed_calc.run("Income 2L, existing EMI 40k, calculate FOIR", []) is None


def test_no_model_no_calculation(monkeypatch):
    _plan(monkeypatch, Plan(calculate=True))
    assert typed_calc.run("Income 2L, existing EMI 40k, calculate FOIR", [], use_llm=False) is None


# ------------------------------------------------------------------ end to end in New Chat
class _FakeLLM:
    def __init__(self):
        self.prompts = []

    def stream(self, prompt):
        self.prompts.append("\n".join(m.content for m in prompt))
        yield type("Chunk", (), {"content": "**Result** FOIR 20%."})()

    def invoke(self, prompt):
        return type("R", (), {"content": "[]"})()


def _stream(monkeypatch, question, history=None):
    monkeypatch.setattr(retrieval, "vector_hits", lambda q, k, lt, banks=None: [])
    monkeypatch.setattr(retrieval, "keyword_hits", lambda q, k, exact: [])
    llm = _FakeLLM()
    monkeypatch.setattr(chat, "_llm", lambda required=True: llm)
    monkeypatch.setattr(chat, "get_llm", lambda kind="fast", max_tokens=None: llm)
    return list(chat.stream("kb", question, history=history or [])), llm


def test_new_chat_answers_a_typed_foir_with_the_apps_calculation_not_the_banker_flow(monkeypatch):
    _plan(monkeypatch, Plan(calculate=True, items=[Item(formula="loan.foir", inputs=[
        Pick(input="monthly_income", source="user", value="2L"),
        Pick(input="existing_emis", source="user", value="40k", label="Existing EMI")])]))
    monkeypatch.setattr(chat, "_read_profile", lambda q: (_ for _ in ()).throw(AssertionError("banker flow")))
    events, llm = _stream(monkeypatch, "Income 2L, existing EMI 40k, calculate FOIR and loan eligibility")
    assert ("status", {"stage": "search", "text": "Working out the calculation"}) in events
    prompt = llm.prompts[0]
    assert "CALCULATION (computed by the app with the formula library" in prompt
    assert "figures they typed" in prompt and "never assume a figure" in prompt
    assert "2,00,000" in prompt and "your message" in prompt
    assert doc_calc.PRODUCT_QUESTION in prompt                                   # no product named: asked


def test_a_bank_question_still_gets_the_banker_flow(monkeypatch):
    monkeypatch.setattr(doc_calc, "_plan", lambda *a: (_ for _ in ()).throw(AssertionError("formula library")))
    read = []
    monkeypatch.setattr(chat, "_read_profile", lambda q: read.append(q) or None)
    _stream(monkeypatch, "Salaried customer income 85,000 a month wants a 40 lakh home loan in Pune, which bank can fund him?")
    assert read                                                                  # the customer-profile flow, as before


def test_new_chats_own_calculators_keep_their_questions(monkeypatch):
    monkeypatch.setattr(doc_calc, "_plan", lambda *a: (_ for _ in ()).throw(AssertionError("formula library")))
    got = []
    monkeypatch.setattr(cq, "compute", lambda q, use_llm=True: got.append(q) or None)
    _stream(monkeypatch, "DSCR for PAT 12L, depreciation 3L, interest 4L, repayment 10L a year")
    assert got
