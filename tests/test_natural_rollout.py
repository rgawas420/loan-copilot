"""NATURAL_ANSWERS rollout switch: off / admins / on, and that the chat routes tell the switch who is asking."""
import contextvars

import pytest

import app.rag.chat as chat
from app.core.config import get_settings
from app.intelligence import answer_style
from app.rag import detail_states, grounding
from tests.test_chat_stream import DOCS, FakeLLM, _kb, _user
from app.services import accounts

ADMIN, PARTNER = {"id": 1, "role": "admin"}, {"id": 2, "role": "user"}


def _in_context(mode, viewer, monkeypatch):
    """is_on() for one switch value and one viewer, in a fresh context (the viewer never leaks between tests)."""
    monkeypatch.setattr(get_settings(), "natural_answers", mode)

    def run():
        detail_states.set_viewer(viewer)
        return detail_states.is_on(), answer_style.is_on(), grounding.system_prompt()
    return contextvars.copy_context().run(run)


@pytest.mark.parametrize("mode,viewer,expected", [
    ("off", ADMIN, False), ("off", PARTNER, False), ("off", None, False),
    ("on", ADMIN, True), ("on", PARTNER, True), ("on", None, True),
    ("admins", ADMIN, True), ("admins", PARTNER, False), ("admins", None, False),
    ("ADMINS ", ADMIN, True), (" On", PARTNER, True), ("", ADMIN, False), ("yes", ADMIN, False),
])
def test_switch_modes(mode, viewer, expected, monkeypatch):
    on, styled, prompt = _in_context(mode, viewer, monkeypatch)
    assert on is expected and styled is expected
    assert (grounding.NATURAL_FORMAT in prompt) is expected
    assert prompt.startswith(grounding.SYSTEM_PROMPT[:200])           # the rules part never changes


def test_off_prompt_is_exactly_the_old_prompt(monkeypatch):
    assert _in_context("off", ADMIN, monkeypatch)[2] == grounding.SYSTEM_PROMPT


def test_none_setting_counts_as_off(monkeypatch):
    assert _in_context(None, ADMIN, monkeypatch)[0] is False


def _asked_prompt(monkeypatch, mode, admin):
    llm = FakeLLM()
    monkeypatch.setattr(chat, "get_llm", lambda kind="fast": llm)
    monkeypatch.setattr(get_settings(), "natural_answers", mode)
    _kb(monkeypatch, DOCS)
    c, u = _user()
    if admin:
        accounts.update_user(u["id"], -1, role="admin")
    r = c.post("/api/chat/stream", json={"mode": "kb", "question": "Axis home loan code?"})
    assert r.status_code == 200
    return llm.prompts[0]


@pytest.mark.parametrize("mode,admin,expected", [
    ("admins", True, True), ("admins", False, False), ("on", False, True), ("off", True, False),
])
def test_chat_stream_route_sets_the_viewer(mode, admin, expected, monkeypatch):
    prompt = _asked_prompt(monkeypatch, mode, admin)
    assert (grounding.NATURAL_FORMAT[:120] in prompt) is expected


def test_doc_chat_route_sets_the_viewer_before_bind():
    """Document Chat's stream copies the context in bind(), so the viewer has to be set before it."""
    import inspect
    from app.api import doc_chat
    src = inspect.getsource(doc_chat)
    at = src.index("detail_states.set_viewer(user)")
    assert at < src.index("metering.bind(", at) < at + 300
