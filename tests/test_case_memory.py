"""Loan-case memory in New Chat (app/rag/case_memory.py, app/services/loan_cases.py): follow-ups keep the case,
details are stored and corrected with their history, what-ifs are never stored, several cases stay apart, a reopened
chat has its cases, and one user can never reach another's."""
import json
import uuid

from fastapi.testclient import TestClient
from langchain_core.documents import Document

import app.rag.chat as chat
import app.rag.retrieval as retrieval
from app.main import app
from app.rag import case_memory, typed_calc
from app.services import accounts, loan_cases


def _user_conv():
    u = accounts.register(f"cm-{uuid.uuid4().hex[:8]}@example.com", "Partner", "correct-horse")
    conv = accounts.create_conversation(u["id"], "Chat", {"messages": []})
    return u["id"], conv["id"]


def _say(uid, cid, text):
    """One message through the resolver, stored as the chat would."""
    return case_memory.resolve(text, uid, cid).commit()


LAP = "Which bank can provide a LAP loan to a self-employed customer in Pune?"


# ------------------------------------------------------------------ Test 1: basic follow-up
def test_followups_stay_on_the_lap_case():
    uid, cid = _user_conv()
    r = _say(uid, cid, LAP)
    assert r.relation == "new" and r.case.ordinal == 1
    assert r.case.facts == {"loan_type": "LAP", "employment": "Self-employed", "property_location": "Pune"}
    assert r.case.original_question == LAP
    for q in ["What is the minimum CIBIL score required?", "What is the maximum LTV?", "What documents are required?",
              "What is the maximum loan tenure?", "What interest rate can the customer get?"]:
        f = _say(uid, cid, q)
        assert f.relation == "followup" and f.case.ordinal == 1, q
        assert f.search_context() == {"loan_type": "LAP", "employment": "Self-employed", "property_location": "Pune"}
        assert "Original question: " + LAP in f.text()
    assert len(loan_cases.cases(uid, cid)) == 1


def test_a_property_type_in_a_question_is_asked_about_not_stored():
    uid, cid = _user_conv()
    _say(uid, cid, LAP)
    r = _say(uid, cid, "Which banks accept commercial property?")
    assert r.asked == {"property_type": "Commercial"} and not r.changes
    assert r.search_context()["property_type"] == "Commercial"
    assert "property_type" not in loan_cases.cases(uid, cid)[0].facts


# ------------------------------------------------------------------ Test 2: details given later are reused
def test_income_and_property_value_are_stored_and_used_for_eligibility():
    uid, cid = _user_conv()
    _say(uid, cid, LAP)
    r = _say(uid, cid, "Customer monthly income is 2 lakh.")
    assert r.facts_only and [c.text() for c in r.changes] == ["Monthly Income ₹2,00,000"]
    assert "Noted for Case 1 (LAP · Self-employed · Pune)" in r.noted_reply()
    _say(uid, cid, "Property value is 1 crore.")
    case = loan_cases.cases(uid, cid)[0]
    assert case.facts["monthly_income"] == "₹2,00,000" and case.amounts["property_value"] == 1e7
    calc = _say(uid, cid, "Calculate eligibility.")
    q = calc.calc_question("Calculate eligibility.")
    assert "Loan Type: LAP" in q and "Monthly Income: ₹2,00,000" in q and "Property Value: ₹1,00,00,000" in q
    assert typed_calc.wanted(q)                    # now a calculation the formula library takes
    assert "CIBIL" in calc.text() and "never assume" in calc.text()      # what is still missing is named


def test_without_figures_eligibility_is_not_given_invented_ones():
    uid, cid = _user_conv()
    _say(uid, cid, LAP)
    r = _say(uid, cid, "Calculate eligibility.")
    assert r.calc_question("Calculate eligibility.") == "Calculate eligibility."


# ------------------------------------------------------------------ Test 3: corrected information
def test_a_corrected_income_replaces_the_old_one_and_keeps_the_history():
    uid, cid = _user_conv()
    _say(uid, cid, LAP)
    _say(uid, cid, "Customer monthly income is 1.5 lakh")
    r = _say(uid, cid, "Sorry, actual income is 2 lakh.")
    assert r.correction and [c.text() for c in r.changes] == ["Monthly Income ₹1,50,000 → ₹2,00,000"]
    assert "Updated by this message" in r.text() and "₹1,50,000 → ₹2,00,000" in r.text()
    case = loan_cases.cases(uid, cid)[0]
    assert case.facts["monthly_income"] == "₹2,00,000" and case.amounts["monthly_income"] == 2e5
    hist = [(h["value"], bool(h["superseded_by"]), h["kind"]) for h in case.history if h["field"] == "monthly_income"]
    assert hist == [("₹1,50,000", True, "stated"), ("₹2,00,000", False, "correction")]
    assert "Monthly Income: ₹2,00,000" in r.calc_question("calculate eligibility")
    assert "₹1,50,000" not in r.calc_question("calculate eligibility")


def test_repeating_the_same_value_changes_nothing():
    uid, cid = _user_conv()
    _say(uid, cid, LAP)
    _say(uid, cid, "Customer monthly income is 2 lakh")
    r = _say(uid, cid, "income is 200000")
    assert r.changes == [] and "already recorded" in r.noted_reply()


# ------------------------------------------------------------------ Test 4: several cases stay apart
def test_two_cases_stay_separate_and_are_picked_by_number():
    uid, cid = _user_conv()
    _say(uid, cid, LAP)
    _say(uid, cid, "Customer monthly income is 2 lakh")
    hl = _say(uid, cid, "Now a salaried customer in Mumbai wants a home loan, income 1 lakh")
    assert hl.relation == "new" and hl.case.ordinal == 2
    assert hl.case.facts == {"loan_type": "Home Loan", "employment": "Salaried", "property_location": "Mumbai",
                             "monthly_income": "₹1,00,000"}
    first = _say(uid, cid, "What is the maximum LTV for the first customer?")
    assert first.switched and first.case.ordinal == 1 and first.search_context()["loan_type"] == "LAP"
    assert first.case.facts["monthly_income"] == "₹2,00,000"
    assert "Case 1 of 2" in first.text() and "do not apply" in first.text()
    second = _say(uid, cid, "What about the second customer?")
    assert second.case.ordinal == 2 and second.case.facts["monthly_income"] == "₹1,00,000"
    assert second.search_context()["employment"] == "Salaried"
    nxt = _say(uid, cid, "What is the minimum CIBIL?")                  # stays on the case named last
    assert nxt.case.ordinal == 2 and not nxt.switched
    cases = loan_cases.cases(uid, cid)
    assert [c.facts["loan_type"] for c in cases] == ["LAP", "Home Loan"] and [c.active for c in cases] == [False, True]


def test_the_answer_and_calculation_see_only_this_cases_turns():
    uid, cid = _user_conv()
    one = _say(uid, cid, LAP)
    loan_cases.tag(uid, cid, "a1", one.case.id)
    two = _say(uid, cid, "Now a salaried customer in Mumbai wants a home loan, income 1 lakh")
    loan_cases.tag(uid, cid, "a2", two.case.id)
    history = [{"role": "user", "text": LAP}, {"role": "assistant", "text": "LAP answer", "id": "a1"},
               {"role": "user", "text": "home loan, income 1 lakh, calculate EMI at 9% for 20 years"},
               {"role": "assistant", "text": "HL answer", "id": "a2"},
               {"role": "user", "text": "explain FOIR"}, {"role": "assistant", "text": "general", "id": "g1"}]
    back = _say(uid, cid, "Calculate at 10% for 20 years for the second customer")
    assert [m["text"] for m in back.history_for_case(history)] == [
        "home loan, income 1 lakh, calculate EMI at 9% for 20 years", "HL answer", "explain FOIR", "general"]
    first = _say(uid, cid, "What about the first customer?")
    assert [m["text"] for m in first.history_for_case(history)] == [LAP, "LAP answer", "explain FOIR", "general"]
    new = case_memory.resolve("For another customer, income is 3 lakh", uid, cid)    # before its case exists
    assert [m["text"] for m in new.history_for_case(history)] == ["explain FOIR", "general"]


def test_another_customer_opens_a_new_case_without_the_old_details():
    uid, cid = _user_conv()
    _say(uid, cid, LAP)
    r = _say(uid, cid, "For another customer, income is 1 lakh")
    assert r.relation == "new" and r.case.facts == {"monthly_income": "₹1,00,000"}


def test_an_unclear_case_reference_is_asked_not_guessed():
    uid, cid = _user_conv()
    _say(uid, cid, LAP)
    _say(uid, cid, "Now a salaried customer in Mumbai wants a home loan")
    _say(uid, cid, "Personal loan for a doctor in Delhi")
    r = case_memory.resolve("What about the earlier customer?", uid, cid)
    assert r.relation == "clarify" and "Which customer do you mean?" in r.direct and len(r.options) == 3
    r = case_memory.resolve("What about the fifth customer?", uid, cid)
    assert r.relation == "clarify"


def test_same_customer_for_another_product_carries_the_customer_not_the_property():
    uid, cid = _user_conv()
    _say(uid, cid, LAP)
    _say(uid, cid, "Customer monthly income is 2 lakh. Property is residential.")
    r = _say(uid, cid, "Can the same customer get a business loan?")
    assert r.relation == "new" and r.case.facts["loan_type"] == "Business Loan"
    assert r.case.facts["monthly_income"] == "₹2,00,000" and "property_type" not in r.case.facts
    assert any(h["kind"] == "carried" for h in r.case.history)


# ------------------------------------------------------------------ Test 5: hypothetical questions
def test_a_what_if_never_overwrites_the_property_type():
    uid, cid = _user_conv()
    _say(uid, cid, LAP)
    r = _say(uid, cid, "The property is residential.")
    assert [c.text() for c in r.changes] == ["Property Type Residential"]
    w = _say(uid, cid, "What if the property is commercial?")
    assert w.hypothetical == {"property_type": "Commercial"} and not w.changes and not w.facts_only
    assert "HYPOTHETICAL" in w.text() and "Commercial instead of Residential" in w.text()
    assert w.search_context()["property_type"] == "Commercial"
    assert loan_cases.cases(uid, cid)[0].facts["property_type"] == "Residential"


def test_a_what_if_the_router_finds_stores_nothing_however_it_is_worded():
    uid, cid = _user_conv()
    _say(uid, cid, LAP)
    _say(uid, cid, "Customer monthly income is 2 lakh")
    r = case_memory.resolve("And with 3 lakh income, how much loan?", uid, cid)
    assert r.stated == {"monthly_income": "₹3,00,000"}                  # the patterns alone would store it
    assert "Monthly Income: ₹3,00,000" in r.calc_question("how much loan")   # the calculation sees it either way
    r.suppose()
    r.commit()
    assert not r.changes and r.hypothetical == {"monthly_income": "₹3,00,000"}
    assert "HYPOTHETICAL" in r.text() and loan_cases.cases(uid, cid)[0].facts["monthly_income"] == "₹2,00,000"


def test_a_what_if_that_would_have_opened_a_case_opens_none():
    uid, cid = _user_conv()
    r = case_memory.resolve("with 3 lakh income how much loan?", uid, cid)
    assert r.relation == "new"
    r.suppose()
    r.commit()
    assert r.relation == "none" and loan_cases.cases(uid, cid) == []


def test_undo_restores_the_replaced_value():
    uid, cid = _user_conv()
    _say(uid, cid, LAP)
    _say(uid, cid, "Customer monthly income is 1.5 lakh")
    r = _say(uid, cid, "Income is 2 lakh")
    assert r.undo_action() == {"label": "Undo: Monthly Income back to ₹1,50,000",
                               "text": case_memory.UNDO_TEXT, "send": True}
    u = _say(uid, cid, case_memory.UNDO_TEXT)
    assert u.relation == "undo" and "Monthly Income: back to ₹1,50,000 (removed ₹2,00,000)" in u.undo_reply()
    case = loan_cases.cases(uid, cid)[0]
    assert case.facts["monthly_income"] == "₹1,50,000"
    assert [h["value"] for h in case.history if h["field"] == "monthly_income"] == ["₹1,50,000"]
    u2 = _say(uid, cid, "undo")                                        # the value before it: removed
    assert "Monthly Income: removed (₹1,50,000)" in u2.undo_reply()
    assert "monthly_income" not in loan_cases.cases(uid, cid)[0].facts


def test_undo_with_nothing_to_take_back():
    uid, cid = _user_conv()
    r = _say(uid, cid, "undo")
    assert r.relation == "none"


def test_a_stated_change_replaces_the_value_and_says_so():
    uid, cid = _user_conv()
    _say(uid, cid, LAP)
    _say(uid, cid, "The property is residential.")
    r = _say(uid, cid, "Property is commercial.")
    assert [c.text() for c in r.changes] == ["Property Type Residential → Commercial"]
    assert "no longer used" in r.noted_reply()


# ------------------------------------------------------------------ Test 6: a reopened chat keeps its cases
def test_a_reopened_conversation_restores_its_cases():
    uid, cid = _user_conv()
    _say(uid, cid, LAP)
    _say(uid, cid, "Customer monthly income is 2 lakh")
    r = case_memory.resolve("What is the maximum LTV?", uid, cid)        # a fresh request, nothing in memory
    assert r.case.facts["monthly_income"] == "₹2,00,000" and r.case.original_question == LAP
    c = TestClient(app)
    c.post("/api/auth/login", json={"email": accounts.get_user(uid)["email"], "password": "correct-horse"})
    body = c.get(f"/api/conversations/{cid}/cases").json()
    assert body["active"]["label"] == "LAP · Self-employed · Pune"
    assert "monthly_income" not in json.dumps(body["active"])                # the chip shows no figures
    assert body["cases"][0]["facts"][3] == {"field": "monthly_income", "label": "Monthly Income", "value": "₹2,00,000"}


def test_a_new_conversation_starts_clean_and_deleting_a_chat_deletes_its_cases():
    uid, cid = _user_conv()
    _say(uid, cid, LAP)
    other = accounts.create_conversation(uid, "Chat 2", {"messages": []})["id"]
    r = case_memory.resolve("What is the minimum CIBIL?", uid, other)
    assert r.case is None and r.relation == "none"
    accounts.delete_conversation(uid, cid)
    assert loan_cases.cases(uid, cid) == []


# ------------------------------------------------------------------ Test 7: unrelated questions
def test_an_unrelated_question_does_not_get_the_case():
    uid, cid = _user_conv()
    _say(uid, cid, LAP)
    r = _say(uid, cid, "Explain mutual funds")
    assert r.relation == "general" and not r.applies and r.search_context() == {} and r.section() is None
    after = _say(uid, cid, "What is the maximum LTV?")
    assert after.case.ordinal == 1 and after.applies                   # the case is still there afterwards


def test_a_general_question_about_another_product_pauses_the_case_without_opening_one():
    uid, cid = _user_conv()
    _say(uid, cid, LAP)
    _say(uid, cid, "Customer monthly income is 2 lakh")
    r = _say(uid, cid, "Now tell me about a Home Loan")
    assert r.relation == "general" and not r.applies and r.section() is None
    assert r.event()["paused"] and r.event()["label"] == "LAP · Self-employed · Pune"
    cases = loan_cases.cases(uid, cid)
    assert len(cases) == 1 and cases[0].paused                       # no near-empty Home Loan case
    nxt = _say(uid, cid, "What is the minimum CIBIL?")               # still general: not this customer's
    assert nxt.relation == "general" and nxt.calc_question("x") == "x"
    back = _say(uid, cid, "For the customer, what is the maximum LTV?")
    assert back.relation == "followup" and back.case.ordinal == 1 and not back.case.paused
    assert back.search_context()["loan_type"] == "LAP"


def test_a_detail_takes_the_paused_case_up_again():
    uid, cid = _user_conv()
    _say(uid, cid, LAP)
    _say(uid, cid, "HDFC home loan ROI?")
    r = _say(uid, cid, "Property value is 1 crore.")
    assert r.relation == "followup" and r.case.ordinal == 1 and not loan_cases.cases(uid, cid)[0].paused
    assert r.case.facts["property_value"] == "₹1,00,00,000"


def test_naming_the_first_customer_takes_a_paused_case_up_again():
    uid, cid = _user_conv()
    _say(uid, cid, LAP)
    _say(uid, cid, "Now tell me about a Home Loan")
    r = _say(uid, cid, "What is the maximum LTV for the first customer?")
    assert r.relation == "followup" and r.applies and not loan_cases.cases(uid, cid)[0].paused


# ------------------------------------------------------------------ Test 8: the search uses the case
def test_a_followup_is_searched_for_the_case_product_and_customer():
    plan = retrieval.understand("What is the minimum CIBIL score required?", [], None, use_llm=False,
                                case={"loan_type": "LAP", "employment": "Self-employed", "property_location": "Pune"})
    assert plan.products == ["LAP"] and plan.carried["products"] == ["LAP"]
    assert "LAP, Self-employed customer, Pune" in plan.standalone
    assert "Self-employed" in plan.queries[-1] and "Pune" not in plan.queries[-1]      # no city in the keywords
    assert plan.case["loan_type"] == "LAP"


def test_the_case_product_wins_over_another_customers_product_in_the_history():
    history = [{"role": "user", "text": "HDFC home loan for a salaried customer in Mumbai"},
               {"role": "assistant", "text": "..."}]
    plan = retrieval.understand("and the maximum LTV?", history, None, use_llm=False, case={"loan_type": "LAP"})
    assert plan.products == ["LAP"]


def test_a_question_naming_its_own_product_keeps_it():
    plan = retrieval.understand("Home loan maximum LTV?", [], None, use_llm=False, case={"loan_type": "LAP"})
    assert plan.products == ["Home Loan"]


class FakeLLM:
    def __init__(self, answer="Bank A asks for a CIBIL of 700 [S1]."):
        self.answer, self.prompts = answer, []

    def stream(self, prompt):
        self.prompts.append("\n".join(m.content for m in prompt))
        yield type("Chunk", (), {"content": self.answer})()


DOCS = [Document(page_content="Bank A LAP policy: self-employed borrowers need a CIBIL of 700.",
                 metadata={"source": "Bank A LAP.pdf", "corpus": "urban_money", "bank": "", "loan_type": "LAP"},
                 id="lap-1")]


def _client():
    c = TestClient(app)
    email = f"cs-{uuid.uuid4().hex[:8]}@example.com"
    u = c.post("/api/auth/register", json={"email": email, "name": "S", "password": "correct-horse"}).json()["user"]
    cid = accounts.create_conversation(u["id"], "Chat", {"messages": []})["id"]
    return c, u, cid


def _events(text):
    out = []
    for block in text.strip().split("\n\n"):
        kind = block.split("\n")[0].removeprefix("event: ")
        out.append((kind, json.loads(block.split("\n", 1)[1].removeprefix("data: "))))
    return out


def _ask(c, cid, question, history=()):
    r = c.post("/api/chat/stream", json={"mode": "kb", "question": question, "conversation_id": cid,
                                         "message_id": uuid.uuid4().hex[:12], "history": list(history)})
    return _events(r.text)


def test_the_stream_searches_and_answers_with_the_case(monkeypatch):
    llm = FakeLLM()
    monkeypatch.setattr(chat, "get_llm", lambda kind="fast", max_tokens=None: llm)
    queries = []
    monkeypatch.setattr(retrieval, "vector_hits", lambda q, k, lt, banks=None: queries.append((q, lt)) or [(DOCS[0], 0.8)])
    monkeypatch.setattr(retrieval, "keyword_hits", lambda q, k, exact: [])
    c, _, cid = _client()
    ev = _ask(c, cid, LAP)
    assert dict(ev)["case"]["label"] == "LAP · Self-employed · Pune" and dict(ev)["case"]["new"]
    queries.clear()
    history = [{"role": "user", "text": LAP}, {"role": "assistant", "text": "Bank A offers LAP [S1]."}]
    ev = _ask(c, cid, "What is the minimum CIBIL score required?", history)
    assert dict(ev)["case"]["ordinal"] == 1
    assert any("LAP" in q and "Self-employed" in q for q, _ in queries)        # the search had the case
    assert all(lt == "LAP" for _, lt in queries)
    assert "ACTIVE LOAN CASE" in llm.prompts[-1] and "- Employment: Self-employed" in llm.prompts[-1]


def test_the_stream_notes_details_without_searching_or_the_model(monkeypatch):
    llm = FakeLLM()
    monkeypatch.setattr(chat, "get_llm", lambda kind="fast", max_tokens=None: llm)
    monkeypatch.setattr(retrieval, "vector_hits", lambda q, k, lt, banks=None: [(DOCS[0], 0.8)])
    monkeypatch.setattr(retrieval, "keyword_hits", lambda q, k, exact: [])
    c, _, cid = _client()
    _ask(c, cid, LAP)
    n = len(llm.prompts)
    ev = _ask(c, cid, "Customer monthly income is 2 lakh.", [{"role": "user", "text": LAP},
                                                            {"role": "assistant", "text": "Bank A [S1]."}])
    text = "".join(p for k, p in ev if k == "token")
    assert text.startswith("Noted for Case 1 (LAP · Self-employed · Pune):") and "Monthly Income: ₹2,00,000" in text
    assert len(llm.prompts) == n and dict(ev)["state"]["state"] == "MORE_INFORMATION_REQUIRED"
    chip = json.dumps(dict(ev)["case"], ensure_ascii=False)
    assert "2,00,000" not in chip and "₹" not in chip                       # the chip carries no figures
    assert dict(ev)["case"]["updated"] == ["Monthly Income"]                # only which detail changed


def test_the_stream_gives_the_stored_figures_to_the_calculation(monkeypatch):
    llm = FakeLLM()
    monkeypatch.setattr(chat, "get_llm", lambda kind="fast", max_tokens=None: llm)
    monkeypatch.setattr(retrieval, "vector_hits", lambda q, k, lt, banks=None: [(DOCS[0], 0.8)])
    monkeypatch.setattr(retrieval, "keyword_hits", lambda q, k, exact: [])
    asked = []
    monkeypatch.setattr(typed_calc, "run", lambda q, history=None, a="", use_llm=True: asked.append(q) or None)
    c, _, cid = _client()
    h = [{"role": "user", "text": LAP}, {"role": "assistant", "text": "Bank A [S1]."}]
    _ask(c, cid, LAP)
    _ask(c, cid, "Customer monthly income is 2 lakh.", h)
    _ask(c, cid, "Property value is 1 crore.", h)
    _ask(c, cid, "Calculate eligibility", h)
    assert asked and "Monthly Income: ₹2,00,000" in asked[-1] and "Property Value: ₹1,00,00,000" in asked[-1]
    assert "Loan Type: LAP" in asked[-1]


def _kb_fakes(monkeypatch):
    llm = FakeLLM()
    monkeypatch.setattr(chat, "get_llm", lambda kind="fast", max_tokens=None: llm)
    monkeypatch.setattr(retrieval, "vector_hits", lambda q, k, lt, banks=None: [(DOCS[0], 0.8)])
    monkeypatch.setattr(retrieval, "keyword_hits", lambda q, k, exact: [])
    return llm


H = [{"role": "user", "text": LAP}, {"role": "assistant", "text": "Bank A [S1]."}]


def test_the_stream_stores_nothing_when_the_router_reads_a_what_if(monkeypatch):
    llm = _kb_fakes(monkeypatch)
    from app.rag import followup
    c, u, cid = _client()
    _ask(c, cid, LAP)
    _ask(c, cid, "Customer monthly income is 2 lakh.", H)
    monkeypatch.setattr(chat.followup, "resolve", lambda *a, **k: followup.Route(relation="what_if"))
    ev = _ask(c, cid, "And with 3 lakh income, which banks?", H)
    assert loan_cases.cases(u["id"], cid)[0].facts["monthly_income"] == "₹2,00,000"
    assert dict(ev)["case"]["updated"] == []
    assert not any(a["label"].startswith("Undo") for a in dict(ev)["state"]["actions"])
    ev = _ask(c, cid, "And with 3 lakh income, what CIBIL do self-employed LAP borrowers need?", H)
    assert "HYPOTHETICAL" in llm.prompts[-1] and "₹3,00,000 instead of ₹2,00,000" in llm.prompts[-1]
    assert loan_cases.cases(u["id"], cid)[0].facts["monthly_income"] == "₹2,00,000"


def test_the_stream_offers_undo_after_a_change_and_undo_works(monkeypatch):
    _kb_fakes(monkeypatch)
    c, u, cid = _client()
    _ask(c, cid, LAP)
    ev = _ask(c, cid, "Customer monthly income is 2 lakh.", H)
    assert dict(ev)["state"]["actions"][0] == {"label": "Undo: remove Monthly Income",
                                               "text": case_memory.UNDO_TEXT, "send": True}
    ev = _ask(c, cid, "Income is 2.5 lakh.", H)
    assert dict(ev)["state"]["actions"][0]["label"] == "Undo: Monthly Income back to ₹2,00,000"
    ev = _ask(c, cid, case_memory.UNDO_TEXT, H)
    assert "back to ₹2,00,000" in "".join(p for k, p in ev if k == "token")
    assert loan_cases.cases(u["id"], cid)[0].facts["monthly_income"] == "₹2,00,000"


def test_the_stream_tags_each_answer_with_its_case(monkeypatch):
    _kb_fakes(monkeypatch)
    c, u, cid = _client()
    r = c.post("/api/chat/stream", json={"mode": "kb", "question": LAP, "conversation_id": cid, "message_id": "m-lap"})
    assert r.status_code == 200
    case_id = loan_cases.cases(u["id"], cid)[0].id
    assert loan_cases.message_cases(u["id"], cid) == {"m-lap": case_id}


def test_an_unclear_case_is_asked_in_the_stream(monkeypatch):
    llm = FakeLLM()
    monkeypatch.setattr(chat, "get_llm", lambda kind="fast", max_tokens=None: llm)
    monkeypatch.setattr(retrieval, "vector_hits", lambda q, k, lt, banks=None: [(DOCS[0], 0.8)])
    monkeypatch.setattr(retrieval, "keyword_hits", lambda q, k, exact: [])
    c, u, cid = _client()
    for q in (LAP, "Now a salaried customer in Mumbai wants a home loan", "Personal loan for a doctor in Delhi"):
        case_memory.resolve(q, u["id"], cid).commit()
    n = len(llm.prompts)
    ev = _ask(c, cid, "What about the earlier customer?", [{"role": "user", "text": "x"}])
    assert "Which customer do you mean?" in "".join(p for k, p in ev if k == "token")
    assert dict(ev)["state"]["state"] == "CLARIFICATION_REQUIRED" and len(llm.prompts) == n


# ------------------------------------------------------------------ Test 9: security
def test_one_user_cannot_read_or_write_another_users_cases():
    uid, cid = _user_conv()
    _say(uid, cid, LAP)
    intruder, _ = _user_conv()
    assert loan_cases.cases(intruder, cid) == []
    assert case_memory.resolve("What is the max LTV?", intruder, cid).case is None
    assert loan_cases.create(intruder, cid, "x") is None                 # not their conversation: nothing written
    case_id = loan_cases.cases(uid, cid)[0].id
    assert loan_cases.record(intruder, cid, case_id, {"cibil": "300"}) == []
    assert loan_cases.activate(intruder, cid, case_id) is False
    assert "cibil" not in loan_cases.cases(uid, cid)[0].facts
    c = TestClient(app)
    c.post("/api/auth/login", json={"email": accounts.get_user(intruder)["email"], "password": "correct-horse"})
    assert c.get(f"/api/conversations/{cid}/cases").status_code == 404


def test_deleting_a_user_deletes_their_cases():
    uid, cid = _user_conv()
    _say(uid, cid, LAP)
    admin, _ = _user_conv()
    accounts.update_user(admin, -1, role="admin")
    accounts.delete_user(uid, admin)
    assert loan_cases.cases(uid, cid) == []


def test_without_a_conversation_nothing_is_stored_but_the_message_still_has_its_details():
    r = case_memory.resolve(LAP, None, None).commit()
    assert r.relation == "new" and r.case.facts["loan_type"] == "LAP" and r.case.id == ""


# ------------------------------------------------------------------ fix 4: wording the patterns miss
def test_number_words_are_read():
    f, a = case_memory.read("Customer earns three lakh a month, CIBIL seven hundred? no")
    assert f["monthly_income"] == "₹3,00,000" and a["monthly_income"] == 3e5
    assert case_memory.numwords("twenty five thousand EMI") == "25 thousand EMI"


def test_router_details_are_used_only_when_in_the_partners_words():
    uid, cid = _user_conv()
    _say(uid, cid, LAP)
    r = case_memory.resolve("He draws 2 lakh every month from the shop", uid, cid)
    assert r.stated == {}                                              # the patterns miss "draws"
    r.router_details({"monthly_income": "2 lakh", "cibil": "780", "property_location": "Nagpur",
                      "employment": "self employed", "tenure": "banana"})
    assert r.stated == {"monthly_income": "₹2,00,000"} and r.from_router == ["monthly_income"]
    assert r.facts_only                                                # a statement: the app notes it
    r.commit()
    assert loan_cases.cases(uid, cid)[0].facts["monthly_income"] == "₹2,00,000"


def test_router_details_never_override_the_patterns():
    uid, cid = _user_conv()
    _say(uid, cid, LAP)
    r = case_memory.resolve("Customer monthly income is 2 lakh", uid, cid)
    r.router_details({"monthly_income": "2 lakh 50 thousand"})
    assert r.stated == {"monthly_income": "₹2,00,000"} and r.from_router == []


def test_router_details_of_a_what_if_are_a_scenario():
    uid, cid = _user_conv()
    _say(uid, cid, LAP)
    _say(uid, cid, "Customer monthly income is 2 lakh")
    r = case_memory.resolve("He might draw 3 lakh next year, then which banks?", uid, cid)
    r.router_details({"monthly_income": "3 lakh"})
    r.suppose()
    r.commit()
    assert r.hypothetical == {"monthly_income": "₹3,00,000"} and not r.changes
    assert loan_cases.cases(uid, cid)[0].facts["monthly_income"] == "₹2,00,000"


def test_router_details_can_open_the_first_case():
    uid, cid = _user_conv()
    r = case_memory.resolve("My client draws 90k every month", uid, cid)
    assert r.relation == "none"
    r.router_details({"monthly_income": "90k"})
    r.commit()
    assert r.relation == "new" and r.case.facts == {"monthly_income": "₹90,000"}


def test_the_stream_notes_details_only_the_router_read(monkeypatch):
    llm = _kb_fakes(monkeypatch)
    from app.rag import followup
    c, u, cid = _client()
    _ask(c, cid, LAP)
    n = len(llm.prompts)
    monkeypatch.setattr(chat.followup, "resolve",
                        lambda *a, **k: followup.Route(relation="followup", details={"monthly_income": "2 lakh"}))
    ev = _ask(c, cid, "He draws 2 lakh every month from the shop", H)
    assert "".join(p for k, p in ev if k == "token").startswith("Noted for Case 1")
    assert len(llm.prompts) == n and loan_cases.cases(u["id"], cid)[0].facts["monthly_income"] == "₹2,00,000"


# ------------------------------------------------------------------ fix 5: the case sheet
from app.rag import case_sheet  # noqa: E402

SHEET = {"loan_type": "LAP", "loan_amount": "50 lakh", "profile": "Self-Employed Business", "cibil": "760",
         "age": "42", "market_value": "1.2 cr", "prop_use": "Residential", "turnover": "3 cr", "business_years": "6",
         "existing_emi": "25,000", "mobile": "9876543210"}


def test_the_case_sheet_maps_to_case_details_without_personal_data():
    facts, amounts = case_sheet.from_sheet(SHEET)
    assert facts == {"loan_type": "LAP", "employment": "Self-employed", "loan_amount": "₹50,00,000",
                     "existing_emi": "₹25,000", "annual_turnover": "₹3,00,00,000", "property_value": "₹1,20,00,000",
                     "cibil": "760", "age": "42 years", "business_vintage": "6 years", "property_type": "Residential"}
    assert amounts["property_value"] == 1.2e7


def test_the_case_sheet_fills_the_case_and_only_its_changes_are_copied_again():
    uid, cid = _user_conv()
    _say(uid, cid, LAP)
    case_sheet.sync(uid, cid, SHEET)
    case = loan_cases.cases(uid, cid)[0]
    assert case.facts["cibil"] == "760" and case.facts["property_value"] == "₹1,20,00,000"
    assert any(h["kind"] == "case_sheet" for h in case.history)
    _say(uid, cid, "Sorry, CIBIL is 740")                              # changed in chat
    assert case_sheet.sync(uid, cid, SHEET) == []                    # the sheet did not change: chat value stays
    assert loan_cases.cases(uid, cid)[0].facts["cibil"] == "740"
    got = case_sheet.sync(uid, cid, {**SHEET, "cibil": "780"})       # the sheet's own answer changed
    assert [c.text() for c in got] == ["CIBIL 740 → 780"]


def test_a_case_sheet_for_another_loan_type_gets_its_own_case():
    uid, cid = _user_conv()
    _say(uid, cid, "Home loan for a salaried customer in Mumbai, which banks?")
    case_sheet.sync(uid, cid, SHEET)
    cases = loan_cases.cases(uid, cid)
    assert [c.facts["loan_type"] for c in cases] == ["Home Loan", "LAP"] and cases[1].original_question == "Case sheet"


def test_the_stream_copies_the_case_sheet_into_the_case(monkeypatch):
    _kb_fakes(monkeypatch)
    c, u, cid = _client()
    r = c.post("/api/chat/stream", json={"mode": "kb", "question": "What is the maximum LTV?", "conversation_id": cid,
                                         "message_id": "m1", "case": SHEET})
    assert r.status_code == 200
    ev = dict(_events(r.text))
    assert ev["case"]["label"] == "LAP · Self-employed · Residential"
    assert loan_cases.cases(u["id"], cid)[0].facts["cibil"] == "760"


def test_copy_to_case_sheet_goes_through_the_questionnaire_and_keeps_answers():
    c, u, cid = _client()
    for q in (LAP, "Customer monthly income is 2 lakh", "Property value is 1 crore. The property is commercial.",
              "CIBIL 750, age 45, needs 60 lakh"):
        case_memory.resolve(q, u["id"], cid).commit()
    case_id = loan_cases.cases(u["id"], cid)[0].id
    r = c.post(f"/api/conversations/{cid}/cases/{case_id}/to-sheet", json={"case": {"cibil": "700"}})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["case"]["loan_type"] == "LAP" and body["case"]["profile"] == "Self-Employed Business"
    assert body["case"]["market_value"] == "₹1,00,00,000" and body["case"]["prop_use"] == "Commercial"
    assert body["case"]["loan_amount"] == "₹60,00,000" and body["case"]["age"] == "45"
    assert body["case"]["cibil"] == "700" and body["kept"] == ["cibil"]          # the sheet's own answer stays
    assert "net_salary" not in body["case"]              # monthly income has no field for a self-employed sheet
    assert loan_cases.sheet_link(u["id"], cid)[0] == case_id
    assert case_sheet.sync(u["id"], cid, body["case"]) == []     # linked: the copied sheet adds nothing back
    other, _ = _user_conv()
    c2 = TestClient(app)
    c2.post("/api/auth/login", json={"email": accounts.get_user(other)["email"], "password": "correct-horse"})
    assert c2.post(f"/api/conversations/{cid}/cases/{case_id}/to-sheet", json={"case": {}}).status_code == 404
