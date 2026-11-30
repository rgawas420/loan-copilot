"""Admin > New Chat: settings over the .env defaults (applied onto get_settings() for every reader), validation,
reset, admin-only access, the history / attachment sizes they control, and the metrics endpoint."""
import uuid

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app
from app.rag import grounding
from app.services import accounts, chat_settings


@pytest.fixture(autouse=True)
def clean():
    chat_settings.reset()
    yield
    chat_settings.reset()                              # the .env values again for every later test


def _user(admin=False):
    c = TestClient(app)
    r = c.post("/api/auth/register", json={"email": f"nca-{uuid.uuid4().hex[:8]}@example.com", "name": "N",
                                           "password": "correct-horse"})
    u = r.json()["user"]
    if admin:
        accounts.update_user(u["id"], -1, role="admin")
    return c, u


def test_settings_override_env_and_reset_restores_it():
    s = get_settings()
    env_tokens, env_top_k = s.rag_max_tokens, s.rag_top_k
    a, _ = _user(admin=True)
    got = a.get("/api/chat-admin/settings").json()
    assert got["settings"]["rag_max_tokens"] == env_tokens == got["defaults"]["rag_max_tokens"]
    assert got["limits"]["rag_top_k"]["min"] == 1 and got["limits"]["rag_reasoning_effort"]["choices"][0] == ""
    r = a.put("/api/chat-admin/settings", json={"rag_max_tokens": 3000, "rag_top_k": 9, "rag_temperature": 0.3,
                                                "live_check": False, "rag_reasoning_effort": "high"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["settings"]["rag_max_tokens"] == 3000 and body["defaults"]["rag_max_tokens"] == env_tokens
    assert (s.rag_max_tokens, s.rag_top_k, s.rag_temperature, s.live_check, s.rag_reasoning_effort) == \
        (3000, 9, 0.3, False, "high")                  # every get_settings() reader sees them
    from app.rag.llm import rag_params
    assert rag_params("groq")["max_tokens"] == 3000
    assert a.put("/api/chat-admin/settings", json={"rag_reasoning_effort": ""}).json()["settings"]["rag_reasoning_effort"] == ""
    a.delete("/api/chat-admin/settings")
    assert (s.rag_max_tokens, s.rag_top_k) == (env_tokens, env_top_k)


def test_invalid_values_are_refused_whole():
    a, _ = _user(admin=True)
    before = get_settings().rag_top_k
    for bad in ({"rag_top_k": 0}, {"rag_max_tokens": 10**7}, {"rag_temperature": 2}, {"rag_reasoning_effort": "max"},
                {"rag_top_k": 5, "chat_history_turns": -1}):
        assert a.put("/api/chat-admin/settings", json=bad).status_code in (400, 422), bad
    assert get_settings().rag_top_k == before


def test_admin_only():
    c, _ = _user()
    assert c.get("/api/chat-admin/settings").status_code == 403
    assert c.put("/api/chat-admin/settings", json={"rag_top_k": 5}).status_code == 403
    assert c.get("/api/chat-admin/metrics").status_code == 403


def test_history_and_attachment_sizes_follow_the_settings():
    hist = [{"role": "user", "text": f"m{i} " + "x" * 2000} for i in range(10)]
    assert grounding.history_text(hist).count("USER:") == 6 and "x" * 801 not in grounding.history_text(hist)
    chat_settings.update({"chat_history_turns": 2, "chat_history_chars": 150, "chat_attachment_chars": 5000})
    text = grounding.history_text(hist)
    assert text.count("USER:") == 2 and "m9" in text and "x" * 150 not in text
    from app.rag.chat import attachment_chars
    assert attachment_chars() == 5000
    chat_settings.update({"chat_history_turns": 0})
    assert grounding.history_text(hist) == ""


def test_a_value_set_elsewhere_is_left_alone(monkeypatch):
    monkeypatch.setattr(get_settings(), "rag_top_k", 3)    # nothing stored for it: refresh never touches it
    chat_settings.update({"rag_max_tokens": 2500})
    chat_settings.refresh(force=True)
    assert get_settings().rag_top_k == 3


def test_metrics_shape():
    a, _ = _user(admin=True)
    m = a.get("/api/chat-admin/metrics?hours=24").json()
    assert {"requests", "tokens", "input_breakdown", "models", "purposes", "quality"} <= set(m)
    assert {"input", "output", "input_per_request", "output_p95", "cost"} <= set(m["tokens"])
