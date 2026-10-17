"""Shared fakes for the BYOK tests: a provider chat model, fake keys, and fixtures that switch BYOK on and
replace every client on a user's key with the fake (no network)."""
import base64
import os
import sys
import uuid
from typing import Optional

import pytest
from fastapi.testclient import TestClient
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult

from app.core import logging as applog, ratelimit
from app.main import app
from app.rag import llm, metering, providers
from app.rag.providers import Credentials

_BUILDERS = (llm._build, llm._build_openai)              # the real lru_cache'd builders (tests patch them)
KEY = "sk-ant-api03-" + "Zq7" * 14                      # looks like an Anthropic key (fake)
OTHER = "AIza" + "Y" * 35                              # looks like a Gemini key (fake)


class ProviderError(Exception):
    def __init__(self, text, status_code=None):
        super().__init__(text)
        self.status_code = status_code


class FakeChat(BaseChatModel):
    """A provider's chat model: answers with usage like a real provider, or raises the provider's error."""
    pieces: list = ["Axis code ", "is 6159MUM [S1]."]
    model: str = "claude-sonnet-5-5"
    error: Optional[str] = None
    status: Optional[int] = None

    @property
    def _llm_type(self):
        return "byok-fake"

    @property
    def model_name(self):
        return self.model

    def _check(self):
        if self.error:
            raise ProviderError(self.error, self.status)

    def _usage(self):
        return {"input_tokens": 900, "output_tokens": 100, "total_tokens": 1000}

    def _generate(self, messages, stop=None, run_manager=None, **kw):
        self._check()
        msg = AIMessage(content="".join(self.pieces), usage_metadata=self._usage(), response_metadata={"model_name": self.model})
        return ChatResult(generations=[ChatGeneration(message=msg)])

    def _stream(self, messages, stop=None, run_manager=None, **kw):
        self._check()
        for p in self.pieces:
            yield ChatGenerationChunk(message=AIMessageChunk(content=p))
        yield ChatGenerationChunk(message=AIMessageChunk(content="", usage_metadata=self._usage(),
                                                         response_metadata={"model_name": self.model}))


@pytest.fixture
def on(monkeypatch):
    s = llm.get_settings()
    monkeypatch.setattr(s, "byok_enabled", True)
    monkeypatch.setattr(s, "byok_encryption_key", base64.urlsafe_b64encode(os.urandom(32)).decode())
    applog.install_redaction()
    ratelimit._hits.clear()
    yield s
    byok = sys.modules.get("app.services.byok")         # session-only keys and use stamps of this test
    if byok is not None:
        byok._sessions.clear()
        byok._touched.clear()
    for b in _BUILDERS:
        b.cache_clear()


@pytest.fixture
def fake_provider(monkeypatch):
    """Every client on a user's key is a FakeChat (no network); records what was built."""
    built, behaviour = [], {}

    def client(creds, kind, max_tokens, cap=None):
        model = providers.model_for(creds, kind)
        built.append({"provider": creds.provider, "kind": kind, "key": creds.api_key, "model": model})
        return FakeChat(model=model, callbacks=[metering.user_key_callback(creds.provider)], **behaviour)
    monkeypatch.setattr(providers, "_client", client)
    return built, behaviour


def _user(name="Byok"):
    c = TestClient(app)
    r = c.post("/api/auth/register", json={"email": f"{name.lower()}-{uuid.uuid4().hex[:8]}@example.com",
                                           "name": name, "password": "correct-horse"})
    return c, r.json()["user"]


def _creds(uid=1, provider="anthropic", key=KEY, fast="claude-haiku-5-5", answer="claude-sonnet-5-5", **kw):
    return Credentials(uid, provider, key, fast, answer, **kw)


def _plan(**kw):
    base = {"name": f"T{uuid.uuid4().hex[:6]}", "price_minor": 0, "token_limit": 100_000, "allowed_models": [],
            "requests_per_minute": 1000, "max_concurrent": 100, "max_output_tokens": 1000, "max_context_tokens": 50_000}
    from app.services import billing
    return billing.save_plan({**base, **kw})


def _add(c, provider="anthropic", key=KEY, **kw):
    return c.post("/api/byok/keys", json={"provider": provider, "api_key": key, "fast_model": "claude-haiku-5-5",
                                          "answer_model": "claude-sonnet-5-5", **kw})
