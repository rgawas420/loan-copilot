"""Multilingual Stage 5 (MULTILINGUAL_PROMPT.md): Document Chat in the partner's language. The session keeps its
language for short replies; the app's own replies (no files yet, details noted, which city, the calculation table,
"not found") come in it; the model is told the language, and quotes lender conditions in English (MULTILINGUAL=on)."""
import pytest

from app.core.config import get_settings
from app.rag import language
from app.services import loan_cases, multilingual
from tests.test_doc_chat_answer import FakeLLM, _ask, _setup, isolated  # noqa: F401  (the fixture is autouse there)

ENGLISH = {"या पॉलिसीमध्ये प्रोसेसिंग फी किती आहे?": "What is the processing fee in this policy?",
           "ग्राहकाचा पगार 2 लाख आहे": "The customer's salary is 2 lakh.",
           "is policy mein processing fee kitni hai?": "What is the processing fee in this policy?"}


@pytest.fixture
def ml(monkeypatch):
    monkeypatch.setattr(get_settings(), "multilingual", "on")
    monkeypatch.setattr(get_settings(), "multilingual_only", "")
    monkeypatch.setattr(language, "_translate", lambda q: ENGLISH.get(q, q))


def _rules(llm):
    return llm.prompts[-1]


def test_the_session_keeps_its_language_and_the_model_is_told(monkeypatch, ml):
    c, u, sid, llm = _setup(monkeypatch, FakeLLM(answer="प्रोसेसिंग फी **कर्जाच्या 1% अधिक GST** आहे [D1]."))
    _, text, _ = _ask(c, sid, "या पॉलिसीमध्ये प्रोसेसिंग फी किती आहे?")
    assert "Marathi" in _rules(llm) and "lender's English wording" in _rules(llm)
    assert multilingual.conversation_language(u["id"], loan_cases.doc_scope(sid))["language"] == "mr"
    _ask(c, sid, "page 30")                                         # a short reply keeps Marathi
    assert "Write the whole answer in clear, simple Marathi" in _rules(llm)


def test_not_found_is_shown_in_the_language_and_still_counted(monkeypatch, ml):
    from app.rag.doc_chat_answer import NOT_FOUND
    from app.services import doc_chat_store as store
    c, u, sid, llm = _setup(monkeypatch, FakeLLM(answer=NOT_FOUND))
    _, text, _ = _ask(c, sid, "is policy mein processing fee kitni hai?")
    assert text.startswith(NOT_FOUND)                               # streamed as written ...
    last = [m for m in store.messages(u["id"], sid) if m["role"] == "assistant"][-1]
    assert last["text"] == "Attached documents mein yeh nahi mila."  # ... saved and shown in Hinglish
    assert last["meta"]["not_found"] is True                        # the check still counts it


def test_with_the_switch_off_nothing_changes(monkeypatch):
    monkeypatch.setattr(get_settings(), "multilingual", "off")
    from app.rag.doc_chat_answer import NOT_FOUND
    from app.services import doc_chat_store as store
    c, u, sid, llm = _setup(monkeypatch, FakeLLM(answer=NOT_FOUND))
    _ask(c, sid, "is policy mein processing fee kitni hai?")
    last = [m for m in store.messages(u["id"], sid) if m["role"] == "assistant"][-1]
    assert last["text"] == NOT_FOUND and "lender's English wording" not in _rules(llm)


def test_an_empty_session_answers_in_the_language(monkeypatch, ml):
    c, u, sid, llm = _setup(monkeypatch, files=())
    _, text, _ = _ask(c, sid, "या पॉलिसीमध्ये प्रोसेसिंग फी किती आहे?")
    assert text == "आधी या चॅटमध्ये कागदपत्र जोडा, मग प्रश्न विचारा."


def test_details_typed_in_marathi_are_noted_in_marathi_with_the_same_value(monkeypatch, ml):
    c, u, sid, llm = _setup(monkeypatch)
    n = len(llm.prompts)
    ev, text, _ = _ask(c, sid, "ग्राहकाचा पगार 2 लाख आहे")
    assert "नोंदवले" in text and "मासिक उत्पन्न: ₹2,00,000" in text and len(llm.prompts) == n   # no model call
    case = loan_cases.cases(u["id"], loan_cases.doc_scope(sid))[0]
    assert case.facts["monthly_income"] == "₹2,00,000"


def test_deleting_the_session_forgets_its_language(monkeypatch, ml):
    c, u, sid, llm = _setup(monkeypatch)
    _ask(c, sid, "या पॉलिसीमध्ये प्रोसेसिंग फी किती आहे?")
    assert multilingual.conversation_language(u["id"], loan_cases.doc_scope(sid))
    assert c.delete(f"/api/doc-chat/sessions/{sid}").status_code in (200, 204)
    assert multilingual.conversation_language(u["id"], loan_cases.doc_scope(sid)) is None


def test_the_answer_log_keeps_the_doc_turns_language(monkeypatch, ml):
    from app.services import answer_log
    from app.services.db import transaction
    monkeypatch.setattr(answer_log, "should_log", lambda uid, source: True)
    monkeypatch.setattr(answer_log, "_maybe_judge", lambda *a: None)
    c, u, sid, llm = _setup(monkeypatch, FakeLLM(answer="प्रोसेसिंग फी 1% आहे [D1]."))
    _ask(c, sid, "या पॉलिसीमध्ये प्रोसेसिंग फी किती आहे?")
    with transaction() as cx:
        row = cx.execute("SELECT language, answer_language, working_text FROM answer_log WHERE doc_session_id=? "
                         "ORDER BY id DESC", (sid,)).fetchone()
    assert row is not None and dict(row) == {"language": "mr", "answer_language": "mr",
                                             "working_text": "What is the processing fee in this policy?"}


def test_a_marathi_answer_report_has_marathi_labels(monkeypatch):
    from app.services import doc_chat_report as report
    msg = {"text": "प्रोसेसिंग फी कर्जाच्या 1% आहे.", "created": 1764300000, "sources": []}
    session = {"title": "HDFC LAP", "files": [{"name": "hdfc-lap.pdf", "pages": 31}]}
    user = {"id": 1, "name": "A", "email": "a@example.com", "role": "user"}
    monkeypatch.setattr(get_settings(), "multilingual", "on")
    monkeypatch.setattr(get_settings(), "multilingual_only", "")
    _, html = report.body("प्रोसेसिंग फी किती?", msg, session, user, "R-1", case=[("Monthly Income", "₹2,00,000")])
    for label in ("अहवालाचा तपशील", "तयार करणारे", "ग्राहकाचा केस", "मासिक उत्पन्न", "प्रश्न", "महत्त्वाचे:"):
        assert label in html, label
    assert "₹2,00,000" in html and "1%" in html                       # values as written
    monkeypatch.setattr(get_settings(), "multilingual", "off")
    _, html = report.body("प्रोसेसिंग फी किती?", msg, session, user, "R-1")
    assert "Report details" in html and "अहवालाचा तपशील" not in html
    pdf = report.render(html, "Report", "R-1", "28-11-2026")               # renders
    assert pdf[:4] == b"%PDF"
