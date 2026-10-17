"""Answers that hit the AI provider's limits: a prompt over its token limit is retried with shortened passages
(every source kept), a prompt that still does not fit and an empty answer get their own states and messages."""
import re

import app.rag.chat as chat
from app.rag import states
from tests.test_chat_stream import _events, _kb, _user
from langchain_core.documents import Document

def _rows(n):
    return "\n".join(f"Lender {n}-{i} | R-Zone plots accepted | LTV {50 + i}% | Branch row {i} " + "x" * 60 for i in range(60))


DOCS = [Document(page_content=f"Source: R-Zone survey {n}.md\n{_rows(n)}", id=f"rz-{n}",
                 metadata={"source": f"rzone-{n}.md", "corpus": "urban_money"}) for n in range(3)]


class TooLarge(Exception):
    """Groq's refusal of a request over the free tier's tokens-per-minute limit."""
    status_code = 413

    def __init__(self, requested=9758, limit=8000):
        super().__init__("Error code: 413 - {'error': {'message': 'Request too large for model `openai/gpt-oss-120b` "
                         "on tokens per minute (TPM): Limit %d, Requested %d, please reduce your message size', "
                         "'type': 'tokens', 'code': 'rate_limit_exceeded'}}" % (limit, requested))


class LimitedLLM:
    """Refuses prompts longer than `limit` characters (like a provider's token limit, reporting both sizes in
    tokens of 3.5 characters), else streams `pieces`. requested: report this size instead (a hopeless request)."""

    def __init__(self, limit, pieces=("Lender 1 accepts R-Zone plots.",), requested=None):
        self.limit, self.pieces, self.requested, self.prompts = limit, pieces, requested, []

    def stream(self, messages):
        text = "\n".join(m.content for m in messages)
        self.prompts.append(text)
        if len(text) > self.limit:
            raise TooLarge(self.requested or int(len(text) / 3.5), int(self.limit / 3.5))
        for p in self.pieces:
            yield type("Chunk", (), {"content": p})()


def _ask(monkeypatch, llm):
    monkeypatch.setattr(chat, "get_llm", lambda kind="fast", max_tokens=None: llm)
    _kb(monkeypatch, DOCS)
    c, _ = _user()
    return _events(c.post("/api/chat/stream", json={"mode": "kb", "question": "Which lenders accept R-Zone plots?"}).text)


def test_a_prompt_over_the_token_limit_is_answered_from_shortened_passages(monkeypatch):
    llm = LimitedLLM(limit=10**9)                              # the full prompt's size, first
    _ask(monkeypatch, llm)
    full = len(llm.prompts[0])
    llm = LimitedLLM(limit=int(full * 0.8))
    ev = _ask(monkeypatch, llm)
    assert "".join(p for k, p in ev if k == "token") == "Lender 1 accepts R-Zone plots."
    assert [k for k, _ in ev][-1] == "done" and len(llm.prompts) == 2
    assert len(llm.prompts[1]) < len(llm.prompts[0]) and "[…shortened]" in llm.prompts[1]
    heads = lambda p: re.findall(r"^\[S\d+\] .*$", p, re.M)
    assert heads(llm.prompts[1]) == heads(llm.prompts[0]) and len(heads(llm.prompts[0])) >= 2   # every source kept


def test_a_prompt_that_cannot_fit_says_so_without_offering_a_retry(monkeypatch):
    ev = _ask(monkeypatch, LimitedLLM(limit=100, requested=90000))
    err = dict(ev)["error"]
    assert err["state"] == states.REQUEST_TOO_LARGE and "more document text" in err["message"]
    assert states.REQUEST_TOO_LARGE not in states.RETRY


def test_an_empty_answer_is_reported_as_cut_off(monkeypatch):
    ev = _ask(monkeypatch, LimitedLLM(limit=10**9, pieces=("", "  ")))
    err = dict(ev)["error"]
    assert err["state"] == states.ANSWER_CUT_OFF and "output allowance" in err["message"]
    assert not any(k == "done" for k, _ in ev)


def test_the_groq_limit_error_is_too_large_not_an_internal_error():
    assert states.for_error(TooLarge()) == states.REQUEST_TOO_LARGE
    assert states.for_error(states.EmptyAnswer()) == states.ANSWER_CUT_OFF
    assert states.for_error(ValueError("boom")) == states.INTERNAL_ERROR
