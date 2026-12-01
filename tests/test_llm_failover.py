"""Automatic fallback from Groq to OpenAI (app/rag/failover.py): which errors switch, pausing and recovery, streams,
budgets, metering, and the chat pipeline answering unchanged on the fallback."""
import json
import uuid

import groq
import httpx
import openai
import pytest
from fastapi.testclient import TestClient
from langchain_core.exceptions import OutputParserException
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from langchain_core.runnables import RunnableLambda

import app.rag.chat as chat
from app.main import app
from app.rag import failover, llm, metering
from app.services import usage
from app.services.db import read
from tests.test_chat_stream import DOCS, _events, _kb


def _status_error(cls, status: int, message: str, code: str = ""):
    url = "https://api.groq.com/openai/v1/chat/completions" if cls.__module__.startswith("groq") else \
        "https://api.openai.com/v1/chat/completions"
    resp = httpx.Response(status, request=httpx.Request("POST", url))
    return cls(f"Error code: {status} - {{'error': {{'message': '{message}', 'code': '{code}'}}}}", response=resp,
               body=None)


def groq_429(wait="7.5s", per="tokens per minute (TPM)"):
    return _status_error(groq.RateLimitError, 429, f"Rate limit reached for model `openai/gpt-oss-120b` on {per}: "
                                                   f"Limit 8000, Used 7900. Please try again in {wait}.",
                         "rate_limit_exceeded")


class Midway:
    """A stream that sends some text, then fails."""

    def __init__(self, text, error):
        self.text, self.error = text, error


class Fake(BaseChatModel):
    """A chat model whose calls return (or raise) the next reply; counts its calls."""
    replies: list
    model_name: str = "fake"
    calls: int = 0

    @property
    def _llm_type(self) -> str:
        return "fake"

    def _next(self):
        self.calls += 1
        r = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(r, Exception):
            raise r
        return r

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=self._next()))])

    def with_structured_output(self, schema, method=None, **kwargs):
        return self | RunnableLambda(lambda m: json.loads(m.content))      # invalid JSON raises, like a parser

    def _stream(self, messages, stop=None, run_manager=None, **kwargs):
        r = self._next()
        text = r.text if isinstance(r, Midway) else r
        for part in text.split("|"):
            if run_manager:
                run_manager.on_llm_new_token(part)
            yield ChatGenerationChunk(message=AIMessageChunk(content=part))
        if isinstance(r, Midway):
            raise r.error


def pair(groq_replies, openai_replies):
    g = Fake(replies=list(groq_replies), model_name="openai/gpt-oss-120b", callbacks=[metering.callback])
    o = Fake(replies=list(openai_replies), model_name="gpt-5", callbacks=[metering.openai_callback])
    return g, o, failover.FailoverChat([("groq", g, g.model_name), ("openai", o, o.model_name)])


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    failover.reset()
    s = llm.get_settings()
    monkeypatch.setattr(s, "llm_fallback_daily_tokens", 2_000_000)
    monkeypatch.setattr(s, "llm_fallback_cooldown_s", 60)
    monkeypatch.setattr(s, "llm_fallback_max_cooldown_s", 900)
    yield
    failover.reset()
    llm._build.cache_clear()
    llm._build_openai.cache_clear()


@pytest.fixture
def metered():
    with metering.metered(metering.Meter(None)):
        yield


# ------------------------------------------------------------------ which errors switch
@pytest.mark.parametrize("error, why", [
    (groq_429(), failover.RATE_LIMIT),
    (groq_429("22m30s", "tokens per day (TPD)"), failover.RATE_LIMIT),
    (_status_error(groq.APIStatusError, 413, "Request too large for model on tokens per minute (TPM): Limit 8000, "
                   "Requested 9100", "rate_limit_exceeded"), failover.TOO_LARGE),
    (_status_error(openai.RateLimitError, 429, "You exceeded your current quota", "insufficient_quota"), failover.NO_CREDIT),
    (_status_error(groq.InternalServerError, 503, "Service Unavailable"), failover.UNAVAILABLE),
    (_status_error(groq.APIStatusError, 498, "Flex tier capacity exceeded"), failover.UNAVAILABLE),
    (groq.APITimeoutError(request=httpx.Request("POST", "https://api.groq.com")), failover.UNAVAILABLE),
    (groq.APIConnectionError(request=httpx.Request("POST", "https://api.groq.com")), failover.UNAVAILABLE),
    (TimeoutError("read timed out"), failover.UNAVAILABLE),
    (_status_error(groq.BadRequestError, 400, "messages: must not be empty"), None),
    (_status_error(groq.AuthenticationError, 401, "Invalid API Key"), None),
    (_status_error(groq.PermissionDeniedError, 403, "Forbidden"), None),
    (_status_error(groq.NotFoundError, 404, "The model does not exist"), None),
    (OutputParserException("Invalid json output: Sure! Here"), None),
    (ValueError("bug"), None),
])
def test_only_limits_and_outages_switch_provider(error, why):
    assert failover.reason(error) == why


# ------------------------------------------------------------------ invoke: switch, pause, recovery
def test_rate_limit_answers_on_openai_then_pauses_groq_until_it_recovers(metered):
    g, o, chat_model = pair([groq_429("7.5s"), "groq again"], ["from openai"])
    assert chat_model.invoke("q").content == "from openai"
    assert (g.calls, o.calls) == (1, 1) and chat_model.model_name == "gpt-5"
    paused = failover.status()["paused"]["groq"]
    assert paused["reason"] == "rate_limit" and 1 <= paused["seconds_left"] <= 8          # Groq's own suggested wait
    assert chat_model.invoke("q").content == "from openai" and g.calls == 1             # paused: Groq not asked
    failover._paused["groq"]["until"] = 0                                                # the pause has passed
    assert chat_model.invoke("q").content == "groq again" and (g.calls, o.calls) == (2, 2)
    assert failover.status()["paused"] == {} and chat_model.model_name == "openai/gpt-oss-120b"
    assert failover.status()["fallback_calls"] == 2


def test_pause_is_capped_and_out_of_credit_pauses_longest(metered, monkeypatch):
    _, _, chat_model = pair([groq_429("3h10m", "requests per day (RPD)")], ["ok"])
    chat_model.invoke("q")
    assert 890 <= failover.status()["paused"]["groq"]["seconds_left"] <= 900            # LLM_FALLBACK_MAX_COOLDOWN_S
    failover.reset()
    monkeypatch.setattr(llm.get_settings(), "llm_fallback_max_cooldown_s", 300)
    _, _, chat_model = pair([_status_error(groq.RateLimitError, 429, "no credits remaining")], ["ok"])
    chat_model.invoke("q")
    assert failover.status()["paused"]["groq"]["reason"] == "no_credit"


def test_one_oversized_request_switches_without_pausing_groq(metered):
    too_big = _status_error(groq.APIStatusError, 413, "Request too large on tokens per minute (TPM)", "rate_limit_exceeded")
    g, o, chat_model = pair([too_big, "small one"], ["big one"])
    assert chat_model.invoke("q").content == "big one"
    assert failover.status()["paused"] == {}
    assert chat_model.invoke("q").content == "small one" and g.calls == 2


def test_timeout_and_server_error_switch_with_the_default_pause(metered):
    _, _, chat_model = pair([groq.APITimeoutError(request=httpx.Request("POST", "https://api.groq.com"))], ["ok"])
    assert chat_model.invoke("q").content == "ok"
    assert 55 <= failover.status()["paused"]["groq"]["seconds_left"] <= 60


@pytest.mark.parametrize("error", [_status_error(groq.AuthenticationError, 401, "Invalid API Key"),
                                   _status_error(groq.BadRequestError, 400, "bad request"),
                                   OutputParserException("Invalid json output")])
def test_invalid_requests_auth_failures_and_malformed_output_never_switch(metered, error):
    g, o, chat_model = pair([error], ["should not be used"])
    with pytest.raises(type(error)):
        chat_model.invoke("q")
    assert (g.calls, o.calls) == (1, 0) and failover.status()["paused"] == {}


def test_malformed_structured_output_is_retried_on_the_same_provider(metered):
    """llm.structured() retries invalid JSON once; the retry is not a reason to change provider."""
    g, o, chat_model = pair(["not json", '{"a": 1}'], ['{"a": 2}'])
    assert llm.structured(chat_model, dict, "q") == {"a": 1}
    assert (g.calls, o.calls) == (2, 0)


def test_requests_outside_a_partner_request_never_switch():
    """Golden tests and the admin bench (no meter) measure the configured provider only."""
    g, o, chat_model = pair([groq_429()], ["ok"])
    with pytest.raises(groq.RateLimitError):
        chat_model.invoke("q")
    assert o.calls == 0


def test_both_providers_failing_raises_the_main_providers_error(metered):
    g, o, chat_model = pair([groq_429("1m2s", "requests per day (RPD)")],
                            [_status_error(openai.RateLimitError, 429, "quota", "insufficient_quota")])
    with pytest.raises(groq.RateLimitError) as e:
        chat_model.invoke("q")
    assert "daily usage limit" in llm.rate_limit_message(e.value) and "about 2 minutes" in llm.rate_limit_message(e.value)
    assert (g.calls, o.calls) == (1, 1)
    g2, o2, chat_model = pair([groq_429()], [_status_error(openai.AuthenticationError, 401, "Incorrect API key")])
    with pytest.raises(groq.RateLimitError):                       # OpenAI's broken key is logged, not shown
        chat_model.invoke("q")


def test_while_groq_is_paused_a_failing_openai_falls_back_to_groq(metered):
    g, o, chat_model = pair([groq_429(), "groq recovered early"],
                            [_status_error(openai.InternalServerError, 500, "server error")])
    with pytest.raises(groq.RateLimitError):
        chat_model.invoke("q")
    assert chat_model.invoke("q").content == "groq recovered early" and failover.status()["paused"] == {"openai": {
        "reason": "unavailable", "seconds_left": failover.status()["paused"]["openai"]["seconds_left"]}}


def test_a_paused_main_provider_out_of_credit_is_still_the_error_reported(metered):
    """OpenAI main and out of credit, so paused and tried last; Groq then refuses a big request. The partner must
    hear about the empty account (an admin can fix it), not about Groq's size limit."""
    no_credit = _status_error(openai.RateLimitError, 429, "You have no credits remaining", "insufficient_quota")
    too_big = _status_error(groq.APIStatusError, 413, "Request too large on tokens per minute (TPM)", "rate_limit_exceeded")
    o = Fake(replies=[no_credit], model_name="gpt-5-mini")
    g = Fake(replies=[too_big], model_name="openai/gpt-oss-120b")
    chat_model = failover.FailoverChat([("openai", o, o.model_name), ("groq", g, g.model_name)])
    with pytest.raises(openai.RateLimitError):
        chat_model.invoke("q")                            # openai is paused now
    with pytest.raises(openai.RateLimitError) as e:
        list(chat_model.stream("q"))                      # groq first, then the paused openai
    assert (o.calls, g.calls) == (2, 2)
    assert "run out of credit" in llm.rate_limit_message(e.value)


# ------------------------------------------------------------------ budget
def test_fallback_stops_at_its_daily_token_budget(metered, monkeypatch):
    monkeypatch.setattr(llm.get_settings(), "llm_fallback_daily_tokens", 1000)
    monkeypatch.setattr(usage, "provider_tokens_today", lambda p: 1000 if p == "openai" else 0)
    g, o, chat_model = pair([groq_429()], ["ok"])
    with pytest.raises(groq.RateLimitError):
        chat_model.invoke("q")
    assert o.calls == 0
    failover.reset()
    monkeypatch.setattr(llm.get_settings(), "llm_fallback_daily_tokens", 0)          # 0 = no cap
    assert pair([groq_429()], ["ok"])[2].invoke("q").content == "ok"


def test_budget_counts_partner_requests_on_that_provider_today():
    usage.init_db()
    before = usage.provider_tokens_today("openai")
    usage.record(None, provider="openai", model="gpt-5-2025-08-07", input_tokens=100, output_tokens=20)  # system call
    res = usage.Reservation("r-" + uuid.uuid4().hex, None, "chat", 0)
    usage.record(res, provider="openai", model="gpt-5-2025-08-07", input_tokens=300, output_tokens=50)
    assert usage.provider_tokens_today("openai") == before + 350


def test_dated_openai_models_are_priced():
    usage.init_db()
    rec = usage.record(None, provider="openai", model="gpt-5-2025-08-07", input_tokens=1_000_000, output_tokens=100_000)
    assert rec["cost"] == pytest.approx(1.25 + 1.0)


# ------------------------------------------------------------------ streams
def test_stream_failing_before_its_first_token_switches(metered):
    g, o, chat_model = pair([groq_429()], ["Hello |from |OpenAI"])
    assert "".join(c.content for c in chat_model.stream("q")) == "Hello from OpenAI"
    assert chat_model.model_name == "gpt-5"


def test_stream_failing_midway_is_not_restarted_elsewhere(metered):
    g, o, chat_model = pair([Midway("Partial |answer", groq.APITimeoutError(request=httpx.Request("POST", "https://x")))],
                            ["never"])
    got = []
    with pytest.raises(groq.APITimeoutError):
        for c in chat_model.stream("q"):
            got.append(c.content)
    assert got == ["Partial ", "answer"] and o.calls == 0


def test_a_failed_attempt_is_not_billed_and_the_fallback_is_billed_once():
    usage.init_db()
    meter = metering.Meter(None)
    with metering.metered(meter):
        _, _, chat_model = pair([groq_429()], ["one|two"])
        list(chat_model.stream("q"))
    assert [c["total_tokens"] > 0 for c in meter.calls] == [True]
    with read() as c:
        last = c.execute("SELECT provider FROM usage_ledger ORDER BY id DESC LIMIT 1").fetchone()
    assert last["provider"] == "openai"                                  # one row, on the provider that answered


# ------------------------------------------------------------------ get_llm wiring
@pytest.fixture
def both_keys(monkeypatch):
    s = llm.get_settings()
    for k, v in {"llm_provider": "groq", "groq_api_key": "gsk-test", "openai_api_key": "sk-test",
                 "llm_fallback_provider": "openai", "llm_fallback_primary_retries": 0, "rag_model": "",
                 "rag_reasoning_effort": "", "openai_model": "gpt-5-mini", "openai_model_smart": "gpt-5",
                 "vision_model": "qwen/qwen3.8-27b"}.items():
        monkeypatch.setattr(s, k, v)
    return s


def test_get_llm_pairs_groq_with_openai_and_fails_fast_on_groq(both_keys):
    rag = llm.get_llm("rag")
    assert isinstance(rag, failover.FailoverChat) and [p for p, _, _ in rag.models] == ["groq", "openai"]
    assert rag.model_name == "openai/gpt-oss-120b" and rag.max_tokens == 1200          # the main model's settings
    assert rag.models[0][1].max_retries == 0 and rag.models[1][1].max_retries == 3
    assert rag.models[1][1].model_name == "gpt-5"
    assert llm.get_llm("rag", max_tokens=4000).max_tokens == 4000
    assert llm.model_name(llm.get_llm("fast")) == "openai/gpt-oss-20b"
    assert type(llm.get_llm("vision")).__name__ == "ChatGroq"                           # images stay on Groq
    assert failover.status()["fallback"] == "openai"


def test_calls_that_never_switch_keep_their_normal_retries(both_keys):
    """Golden tests, the admin bench and scripts stay on Groq: with the switch's 0 retries a single rate limit
    would fail them, so they get Groq with its usual retries; partners' requests keep the fast switch."""
    rag = llm.get_llm("rag")
    [(prov, model, _)] = rag._candidates()                                             # no metered request
    assert prov == "groq" and model.max_retries == 2
    token = metering._meter.set(type("M", (), {"plan": {}})())
    try:
        tries = llm.get_llm("rag")._candidates()
    finally:
        metering._meter.reset(token)
    assert [p for p, _, _ in tries] == ["groq", "openai"] and tries[0][1].max_retries == 0
    structured = rag.with_structured_output(dict, method="json_mode")
    assert structured.solo is not None and structured._candidates()[0][1] is not structured.models[0][1]


def test_the_model_that_answered_is_never_taken_from_another_chat(both_keys):
    """model_name follows the chat that answered, by a key of its own (id() is reused after garbage collection)."""
    a, b = llm.get_llm("rag"), llm.get_llm("rag")
    a._answered("openai", "gpt-5", 0.0)
    assert a.model_name == "gpt-5" and b.model_name == "openai/gpt-oss-120b" and a.key != b.key
    failover._served.set(None)


def test_no_fallback_without_its_key_or_when_turned_off(both_keys, monkeypatch):
    monkeypatch.setattr(both_keys, "openai_api_key", "")
    rag = llm.get_llm("rag")
    assert type(rag).__name__ == "ChatGroq" and rag.max_retries == 2                   # unchanged behaviour
    monkeypatch.setattr(both_keys, "openai_api_key", "sk-test")
    monkeypatch.setattr(both_keys, "llm_fallback_provider", "")
    assert type(llm.get_llm("rag")).__name__ == "ChatGroq"
    monkeypatch.setattr(both_keys, "llm_fallback_provider", "openai")
    monkeypatch.setattr(both_keys, "groq_api_key", "")                                  # only the fallback has a key
    assert type(llm.get_llm("rag")).__name__ == "ChatOpenAI" and llm.configured()


def test_plan_model_limits_still_apply_on_groq_but_not_on_the_openai_fallback(both_keys):
    plan = {"allowed_models": ["openai/gpt-oss-20b"], "max_output_tokens": 600}
    token = metering._meter.set(type("M", (), {"plan": plan})())
    try:
        rag = llm.get_llm("rag")
    finally:
        metering._meter.reset(token)
    groq_model, openai_model = rag.models[0][1], rag.models[1][1]
    assert (groq_model.model_name, groq_model.max_tokens) == ("openai/gpt-oss-20b", 600)
    assert (openai_model.model_name, openai_model.max_tokens) == ("gpt-5", 16000)   # OPENAI_MAX_OUTPUT_TOKENS default


# ------------------------------------------------------------------ the chat pipeline on the fallback
def _user():
    c = TestClient(app)
    r = c.post("/api/auth/register", json={"email": f"f-{uuid.uuid4().hex[:8]}@example.com", "name": "F",
                                           "password": "correct-horse"})
    return c, r.json()["user"]


def test_chat_answer_on_openai_keeps_sources_state_and_usage(monkeypatch):
    g, o, chat_model = pair([groq_429()], ["Based on |the documents, |**Axis** code is 6159MUM."])
    monkeypatch.setattr(chat, "get_llm", lambda kind="fast", max_tokens=None: chat_model)
    _kb(monkeypatch, DOCS)
    c, _ = _user()
    ev = _events(c.post("/api/chat/stream", json={"mode": "kb", "question": "Axis home loan code?"}).text)
    kinds = [k for k, _ in ev]
    assert "".join(p for k, p in ev if k == "token") == "Based on the documents, **Axis** code is 6159MUM."
    assert kinds[-4:] == ["sources", "state", "usage", "done"] and "error" not in kinds
    assert (g.calls, o.calls) == (1, 1)
    assert dict(ev)["usage"]["request"]["total_tokens"] > 0


def test_chat_with_both_providers_down_shows_a_clear_error_and_no_answer(monkeypatch):
    _, _, chat_model = pair([groq_429("5m", "tokens per day (TPD)")],
                            [_status_error(openai.RateLimitError, 429, "quota", "insufficient_quota")])
    monkeypatch.setattr(chat, "get_llm", lambda kind="fast", max_tokens=None: chat_model)
    _kb(monkeypatch, DOCS)
    c, _ = _user()
    ev = _events(c.post("/api/chat/stream", json={"mode": "kb", "question": "Axis home loan code?"}).text)
    err = dict(ev)["error"]
    assert err["code"] == "rate_limited" and "daily usage limit" in err["message"] and not err["partial"]
    assert not [k for k, _ in ev if k == "token"]


def test_the_prompt_cache_key_reaches_openai_only():
    from langchain_groq import ChatGroq
    from langchain_openai import ChatOpenAI
    oa = ChatOpenAI(model="gpt-5-mini", api_key="x")
    gq = ChatGroq(model="llama-3.3-70b-versatile", api_key="x")
    compatible = ChatOpenAI(model="some-model", api_key="x", base_url="https://llm.example.com/v1")
    keyed = llm.cache_keyed(oa, "doc-chat-k1")
    assert keyed.kwargs == {"prompt_cache_key": "doc-chat-k1"} and llm.model_name(keyed) == "gpt-5-mini"
    assert oa._get_request_payload([("user", "hi")], **keyed.kwargs)["prompt_cache_key"] == "doc-chat-k1"
    assert llm.cache_keyed(gq, "k") is gq and llm.cache_keyed(compatible, "k") is compatible and llm.cache_keyed(None, "k") is None
    both = llm.cache_keyed(failover.FailoverChat([("openai", oa, "gpt-5-mini"), ("groq", gq, "llama")], oa), "k2")
    assert both.models[0][1].kwargs == {"prompt_cache_key": "k2"} and both.models[1][1] is gq   # Groq never gets it
    assert both.solo.kwargs == {"prompt_cache_key": "k2"} and both.model_name == "gpt-5-mini"
