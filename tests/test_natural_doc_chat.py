"""Natural Document Chat answers (NATURAL_ANSWERS_PROMPT.md stage 5): the advisor-style formatting and a rule against
claiming a file was read when it was not, a natural opening and plain wording added after an analysis's own rules
(its numbered sections stay), and the claim check with one rewrite; with NATURAL_ANSWERS=off nothing changes."""
import pytest

from app.core.config import get_settings
from app.intelligence import validator as v
from app.rag import doc_chat_answer as dca, grounding
from app.services import doc_chat_store as store
from tests.test_doc_chat_answer import FakeLLM, _ask, _setup, isolated  # noqa: F401  (isolated: autouse fixture)
from tests.test_validator import Q, _doc_setup


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setattr(get_settings(), "natural_answers", "on")


@pytest.fixture
def off(monkeypatch):
    monkeypatch.setattr(get_settings(), "natural_answers", "off")


# ------------------------------------------------------------------ the system prompt
def test_off_the_document_prompt_is_unchanged(off):
    assert dca.system() == dca.SYSTEM


def test_on_only_the_formatting_changes_and_no_unread_file_is_claimed(on):
    s = dca.system()
    assert s == dca.NATURAL_SYSTEM and s.startswith(dca.SYSTEM[:dca.SYSTEM.index(dca._FORMAT)])
    assert grounding.NATURAL_FORMAT in s and "9. A passage whose label ends in \"OCR\"" in s
    assert "Never say you read, checked or reviewed a file, page or period" in s


def test_the_model_gets_the_natural_prompt_when_on(on, monkeypatch):
    c, u, sid, llm = _setup(monkeypatch)
    _ask(c, sid, "What is the processing fee?")
    assert llm.msgs[-1][0].content == dca.NATURAL_SYSTEM


def test_the_model_gets_the_old_prompt_when_off(off, monkeypatch):
    c, u, sid, llm = _setup(monkeypatch)
    _ask(c, sid, "What is the processing fee?")
    assert llm.msgs[-1][0].content == dca.SYSTEM


# ------------------------------------------------------------------ an analysis's rules
def test_an_app_section_gets_the_natural_wording_after_its_own_rules(on, monkeypatch):
    c, u, sid, llm = _doc_setup(monkeypatch, "Bank A is not suitable: CIBIL is low.")
    _ask(c, sid, Q)
    prompt = llm.prompts[-1]
    assert "Natural wording (the sections and tables above stay exactly as they are)" in prompt
    assert prompt.index("RULES FOR THIS QUESTION") < prompt.index("Natural wording")


def test_off_no_natural_wording_is_added(off, monkeypatch):
    c, u, sid, llm = _doc_setup(monkeypatch, "Bank A is not suitable: CIBIL is low.")
    _ask(c, sid, Q)
    assert "Natural wording" not in llm.prompts[-1]


def test_a_plain_document_question_gets_no_analysis_wording(on, monkeypatch):
    c, u, sid, llm = _setup(monkeypatch)
    _ask(c, sid, "What is the processing fee?")
    assert "Natural wording" not in llm.prompts[-1]


# ------------------------------------------------------------------ claims not on record
CLAIM = "The processing fee is **1% plus GST** [D1]. The RM has confirmed the funding."
CLEAN = "The processing fee is **1% plus GST** [D1]."


def test_a_claim_is_rewritten_once(on, monkeypatch):
    c, u, sid, llm = _setup(monkeypatch, FakeLLM(answer=CLAIM, fixed=CLEAN))
    ev, _, _ = _ask(c, sid, "What is the processing fee?")
    assert any(k == "replace" and p == CLEAN for k, p in ev)
    assert store.messages(u["id"], sid)[-1]["text"] == CLEAN


def test_a_claim_the_rewrite_keeps_is_removed(on, monkeypatch):
    c, u, sid, llm = _setup(monkeypatch, FakeLLM(answer=CLAIM, fixed=CLAIM))
    _ask(c, sid, "What is the processing fee?")
    text = store.messages(u["id"], sid)[-1]["text"]
    assert "RM has confirmed" not in text and v.REMOVED_NOTE in text


def test_the_saved_answer_records_style_and_keeps_the_transaction_count(on, monkeypatch):
    c, u, sid, llm = _setup(monkeypatch, FakeLLM(answer="Based on the available data, " + CLEAN))
    _ask(c, sid, "What is the processing fee?")
    meta = store.messages(u["id"], sid)[-1]["meta"]
    assert meta["answer_style"] == {"style": ["stock_opener"], "claims": []}
    assert meta["transactions_found"] == 0


def test_off_a_claim_is_left_as_before(off, monkeypatch):
    c, u, sid, llm = _setup(monkeypatch, FakeLLM(answer=CLAIM, fixed=CLEAN))
    _ask(c, sid, "What is the processing fee?")
    assert store.messages(u["id"], sid)[-1]["text"] == CLAIM
