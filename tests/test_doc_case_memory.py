"""Document Chat customer-case memory (app/rag/case_memory.py with single=True, app/rag/doc_chat_answer.py): the
loan type and figures a partner types are kept for the whole chat with corrections and what-ifs, reach the
calculation and the answer, are restored when the chat is reopened, never reach another user, and go with the chat.
The documents' own figures are not stored (they are read from the files)."""
import json

from fastapi.testclient import TestClient

from app.main import app
from app.rag import case_memory, doc_calc, doc_chat_answer
from app.services import accounts, doc_chat_store as store, loan_cases
from tests.test_doc_chat_answer import FakeLLM, _ask, _setup, isolated  # noqa: F401  (isolated: autouse fixture)

LAP = "Analyse these documents and tell me whether this customer is eligible for a LAP loan."


def _case(u, sid):
    cases = loan_cases.cases(u["id"], loan_cases.doc_scope(sid))
    assert len(cases) <= 1                                   # one customer per Document Chat
    return cases[0] if cases else None


def test_the_loan_type_is_kept_and_every_followup_gets_the_case(monkeypatch):
    c, u, sid, llm = _setup(monkeypatch)
    ev, _, _ = _ask(c, sid, LAP)
    assert dict(ev)["case"]["label"] == "LAP" and _case(u, sid).original_question == LAP
    for q in ("What is the average monthly bank balance?", "How much is the annual turnover?", "Calculate FOIR."):
        _ask(c, sid, q)
        assert "CUSTOMER CASE" in llm.prompts[-1] and "- Loan Type: LAP" in llm.prompts[-1], q
        assert "not evidence from the documents" in llm.prompts[-1]


def test_a_typed_detail_is_noted_without_reading_the_documents_again(monkeypatch):
    c, u, sid, llm = _setup(monkeypatch)
    _ask(c, sid, LAP)
    n = len(llm.prompts)
    ev, text, _ = _ask(c, sid, "Customer's CIBIL score is 720.")
    assert text.startswith("Noted for Case 1 (LAP):") and "- CIBIL: 720" in text and 'Type "undo"' in text
    assert len(llm.prompts) == n                              # no model call, no document search
    assert _case(u, sid).facts["cibil"] == "720"


def test_a_what_if_is_a_scenario_and_the_actual_value_stays(monkeypatch):
    c, u, sid, llm = _setup(monkeypatch)
    _ask(c, sid, LAP)
    _ask(c, sid, "Customer's CIBIL score is 720.")
    _ask(c, sid, "What if the CIBIL score is 780?")
    assert "HYPOTHETICAL" in llm.prompts[-1] and "CIBIL 780 instead of 720" in llm.prompts[-1]
    assert _case(u, sid).facts["cibil"] == "720"


def test_a_correction_replaces_the_income_and_the_calculation_gets_the_new_one(monkeypatch):
    asked = []
    monkeypatch.setattr(doc_calc, "run", lambda question, *a, **k: asked.append(question) or None)
    c, u, sid, llm = _setup(monkeypatch)
    _ask(c, sid, LAP)
    _ask(c, sid, "The customer's monthly income is 1.5 lakh.")
    ev, text, _ = _ask(c, sid, "Correction, monthly income is 2 lakh.")
    assert "Monthly Income updated: ₹1,50,000 → ₹2,00,000" in text
    _ask(c, sid, "Calculate FOIR.")
    assert asked and "Loan Type: LAP" in asked[-1] and "Monthly Income: ₹2,00,000" in asked[-1]
    assert "₹1,50,000" not in asked[-1]
    hist = [(h["value"], bool(h["superseded_by"])) for h in _case(u, sid).history if h["field"] == "monthly_income"]
    assert hist == [("₹1,50,000", True), ("₹2,00,000", False)]


def test_a_what_if_figure_is_not_passed_to_the_calculation_as_typed(monkeypatch):
    asked = []
    monkeypatch.setattr(doc_calc, "run", lambda question, *a, **k: asked.append(question) or None)
    c, u, sid, llm = _setup(monkeypatch)
    _ask(c, sid, LAP)
    _ask(c, sid, "Customer's CIBIL score is 720.")
    _ask(c, sid, "What if the CIBIL is 780, calculate eligibility")
    assert asked and "CIBIL: 720" not in asked[-1].split("(Details")[-1] and "780" in asked[-1]


def test_an_earlier_answer_is_not_reused_after_the_typed_details_changed(monkeypatch):
    c, u, sid, llm = _setup(monkeypatch)
    _ask(c, sid, LAP)
    _ask(c, sid, "What is the processing fee?")
    n = len(llm.prompts)
    ev, _, _ = _ask(c, sid, "What is the processing fee?")
    assert len(llm.prompts) == n                              # unchanged: reused as before
    _ask(c, sid, "Customer's CIBIL score is 720.")
    _ask(c, sid, "What is the processing fee?")
    assert len(llm.prompts) == n + 1                          # the case changed: answered again


def test_another_customer_is_sent_to_a_new_chat(monkeypatch):
    c, u, sid, llm = _setup(monkeypatch)
    _ask(c, sid, LAP)
    ev, text, _ = _ask(c, sid, "Now analyse another customer's documents")
    assert text == case_memory.OTHER_CUSTOMER_REPLY
    assert len(loan_cases.cases(u["id"], loan_cases.doc_scope(sid))) == 1


def test_another_product_is_this_customers_loan_type(monkeypatch):
    c, u, sid, llm = _setup(monkeypatch)
    _ask(c, sid, LAP)
    _ask(c, sid, "What about home loan eligibility from these documents?")
    assert _case(u, sid).facts["loan_type"] == "Home Loan"
    assert "Loan Type LAP → Home Loan" in llm.prompts[-1]


def test_undo_takes_back_the_last_typed_detail(monkeypatch):
    c, u, sid, llm = _setup(monkeypatch)
    _ask(c, sid, LAP)
    _ask(c, sid, "Customer's CIBIL score is 720.")
    _ask(c, sid, "CIBIL is 750 actually")
    ev, text, _ = _ask(c, sid, "undo")
    assert "CIBIL: back to 720" in text and _case(u, sid).facts["cibil"] == "720"


def test_each_answer_names_the_files_it_used_and_the_case_comes_back_on_reopening(monkeypatch):
    c, u, sid, llm = _setup(monkeypatch)
    ev, _, _ = _ask(c, sid, LAP)
    assert dict(ev)["message"]["files"] == ["hdfc-lap.pdf"]
    _ask(c, sid, "Customer's CIBIL score is 720.")
    body = c.get(f"/api/doc-chat/sessions/{sid}/messages").json()
    assert body["case"]["label"] == "LAP" and "720" not in json.dumps(body["case"]["items"])     # subject only
    answers = [m for m in body["messages"] if m["role"] == "assistant"]
    assert answers[0]["files"] == ["hdfc-lap.pdf"] and answers[1]["files"] == []


def test_nobody_else_reaches_the_chat_case(monkeypatch):
    c, u, sid, llm = _setup(monkeypatch)
    _ask(c, sid, LAP)
    _ask(c, sid, "Customer's CIBIL score is 720.")
    other = accounts.register("intruder-doc@example.com", "I", "correct-horse")
    scope = loan_cases.doc_scope(sid)
    assert loan_cases.cases(other["id"], scope) == []
    assert loan_cases.create(other["id"], scope, "x") is None
    assert loan_cases.record(other["id"], scope, _case(u, sid).id, {"cibil": "300"}) == []
    c2 = TestClient(app)
    c2.post("/api/auth/login", json={"email": "intruder-doc@example.com", "password": "correct-horse"})
    assert c2.get(f"/api/doc-chat/sessions/{sid}/messages").status_code == 404
    assert _case(u, sid).facts["cibil"] == "720"


def test_deleting_or_expiring_the_chat_deletes_its_case(monkeypatch):
    c, u, sid, llm = _setup(monkeypatch)
    _ask(c, sid, LAP)
    assert _case(u, sid) is not None
    store.delete_session(u["id"], sid)
    assert loan_cases.cases(u["id"], loan_cases.doc_scope(sid)) == []
    c2, u2, sid2, _ = _setup(monkeypatch)
    _ask(c2, sid2, LAP)
    import time
    store.sweep(now=time.time() + 10 ** 9)                   # long after its expiry
    assert loan_cases.cases(u2["id"], loan_cases.doc_scope(sid2)) == []


def test_an_earlier_calculation_is_found_when_the_question_refers_back():
    calc = [{"formula_id": "loan.foir", "inputs": {}}]
    history = [{"role": "assistant", "text": "FOIR", "meta": {"calc": calc}},
               {"role": "user", "text": "what is the ABB?", "meta": {}},
               {"role": "assistant", "text": "ABB", "meta": {}}]
    assert doc_calc.previous_calc(history) is None
    assert doc_calc.earlier_calc(history, "recalculate the FOIR with salary 80,000") == calc
    assert doc_calc.earlier_calc(history, "what are the credits?") is None


def test_a_chat_without_typed_details_is_answered_as_before(monkeypatch):
    c, u, sid, llm = _setup(monkeypatch)
    ev, _, _ = _ask(c, sid, "What is the processing fee?")
    assert "case" not in dict(ev) and "CUSTOMER CASE" not in llm.prompts[-1] and _case(u, sid) is None
    assert doc_chat_answer._with_case("Calculate FOIR", None) == "Calculate FOIR"


def test_non_admins_do_not_get_the_file_names_an_answer_used(monkeypatch):
    c, u, sid, llm = _setup(monkeypatch, admin=False)
    ev, _, _ = _ask(c, sid, LAP)
    assert "files" not in dict(ev)["message"] and "hdfc-lap.pdf" not in str(ev)
    assert all(m["files"] == [] for m in c.get(f"/api/doc-chat/sessions/{sid}/messages").json()["messages"])
    assert dict(ev)["case"]["label"] == "LAP"                # the case indicator is for everyone


def _pdf_text(c, sid, mid):
    import pymupdf
    r = c.get(f"/api/doc-chat/sessions/{sid}/messages/{mid}/pdf")
    assert r.status_code == 200
    return " ".join("".join(p.get_text() for p in pymupdf.open("pdf", r.content)).split())


def test_the_pdf_report_shows_the_customer_case_as_it_was_for_that_answer(monkeypatch):
    c, u, sid, llm = _setup(monkeypatch, admin=False)
    _ask(c, sid, LAP)
    _ask(c, sid, "Customer's CIBIL score is 720.")
    ev, _, _ = _ask(c, sid, "What is the processing fee?")
    first = dict(ev)["message"]["id"]
    _ask(c, sid, "Correction, CIBIL is 750.")
    ev, _, _ = _ask(c, sid, "And the maximum tenure?")
    second = dict(ev)["message"]["id"]
    old, new = _pdf_text(c, sid, first), _pdf_text(c, sid, second)
    assert "Customer case" in old and "Loan Type LAP" in old and "CIBIL 720" in old and "750" not in old
    assert "CIBIL 750" in new and "Typed by the partner in this chat" in new
    assert "Sources and document trail" not in new and "hdfc-lap.pdf" not in new     # non-admins: no sources


def test_a_report_without_a_case_keeps_its_old_layout(monkeypatch):
    c, u, sid, llm = _setup(monkeypatch)
    ev, _, _ = _ask(c, sid, "What is the processing fee?")
    text = _pdf_text(c, sid, dict(ev)["message"]["id"])
    assert "Customer case" not in text and "02 | Question" in text


def _replace(c, sid, q):
    r = c.post(f"/api/doc-chat/sessions/{sid}/ask", json={"question": q, "replace_last": True})
    assert r.status_code == 200, r.text


def test_editing_the_last_question_forgets_what_the_old_wording_said(monkeypatch):
    c, u, sid, llm = _setup(monkeypatch)
    _ask(c, sid, LAP)
    _ask(c, sid, "Customer's CIBIL score is 720.")
    _replace(c, sid, "Customer's CIBIL score is 750.")
    case = _case(u, sid)
    assert case.facts["cibil"] == "750" and "720" not in str([h["value"] for h in case.history])
    _replace(c, sid, "What is the average monthly bank balance?")
    case = _case(u, sid)
    assert "cibil" not in case.facts and case.facts["loan_type"] == "LAP"    # the earlier question's details stay


def test_a_correction_edited_away_brings_back_the_value_it_replaced(monkeypatch):
    c, u, sid, llm = _setup(monkeypatch)
    _ask(c, sid, LAP)
    _ask(c, sid, "Customer's CIBIL score is 720.")
    _ask(c, sid, "Sorry, the CIBIL score is 680.")
    assert _case(u, sid).facts["cibil"] == "680"
    _replace(c, sid, "What is the average monthly bank balance?")
    assert _case(u, sid).facts["cibil"] == "720"


def test_regenerating_keeps_the_case_as_it_was(monkeypatch):
    c, u, sid, llm = _setup(monkeypatch)
    _ask(c, sid, LAP)
    _replace(c, sid, LAP)
    case = _case(u, sid)
    assert case.facts["loan_type"] == "LAP" and len(loan_cases.cases(u["id"], loan_cases.doc_scope(sid))) == 1
