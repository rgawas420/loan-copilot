"""BYOK routing: a partner's request runs on their provider, model and key; app-owned calls (golden-test judge,
fact extraction) stay on the app's keys; a failing own key is never retried on the app's keys unless the partner
asks; credentials survive streaming across threads; the cached app builders never see a user's key."""
import json
from concurrent.futures import ThreadPoolExecutor

import pytest
from langchain_core.documents import Document

import app.rag.retrieval as retrieval
from app.rag import llm, metering, providers
from app.rag.providers import ByokError
from app.services import billing, byok, usage
from app.services.db import read
from tests.byok_fakes import (KEY, OTHER, FakeChat, _add, _creds, _plan, _user,  # noqa: F401
                              fake_provider, on)


def test_user_calls_run_on_the_users_key_and_app_owned_calls_on_the_apps(on, monkeypatch):
    for k, v in {"groq_api_key": "gsk_app" + "A" * 20, "openai_api_key": "sk-app" + "B" * 20,
                 "llm_provider": "groq", "eval_judge_provider": "groq"}.items():
        monkeypatch.setattr(on, k, v)
    creds = _creds()
    with metering.metered(metering.Meter(None, creds)):
        rag, fast = llm.get_llm("rag"), llm.get_llm("fast")
        assert isinstance(rag, providers.ByokChat) and type(rag.model).__name__ == "ChatAnthropic"
        assert rag.model.model == "claude-sonnet-5-5" and fast.model.model == "claude-haiku-5-5"
        assert rag.model.anthropic_api_key.get_secret_value() == KEY
        assert rag.model.top_p is None and rag.structured_method == "function_calling"
        assert metering.user_key_callback("anthropic") in rag.model.callbacks
        assert llm.get_llm("rag") is rag                            # one client per request and kind
        judge = llm.get_llm("judge")                                # golden-test judge: the app's key
        assert type(judge).__name__ == "ChatGroq" and judge.groq_api_key.get_secret_value() == on.groq_api_key
        from app.services import fact_extraction
        fx = fact_extraction._model()                              # fact extraction: the app's key
        assert fx.groq_api_key.get_secret_value() == on.groq_api_key
        assert llm.answer_params()["provider"] == "anthropic" and llm.answer_params()["billed_to"] == "user_key"
    outside = llm.get_llm("rag")                                    # no partner request: unchanged
    assert not isinstance(outside, providers.ByokChat)
    assert llm.answer_params()["provider"] == "groq" and "billed_to" not in llm.answer_params()

@pytest.mark.parametrize("provider,fast,answer,cls,method", [
    ("groq", "openai/gpt-oss-20b", "openai/gpt-oss-120b", "ChatGroq", "json_mode"),
    ("openai", "gpt-5-mini", "gpt-5", "ChatOpenAI", "json_mode"),
    ("anthropic", "claude-haiku-5-5", "claude-sonnet-5-5", "ChatAnthropic", "function_calling"),
    ("gemini", "gemini-2.5-flash", "gemini-2.5-pro", "ChatGoogleGenerativeAI", "json_mode"),
])
def test_each_provider_gets_its_own_client_parameters_and_structured_output(on, provider, fast, answer, cls, method):
    creds = _creds(provider=provider, key=OTHER, fast=fast, answer=answer)
    with metering.metered(metering.Meter(None, creds)):
        m = llm.get_llm("rag")
    assert type(m.model).__name__ == cls and m.structured_method == method and m.model_name == answer
    if provider == "openai":
        assert m.model.reasoning_effort and m.model.temperature is None
    if provider == "gemini":
        assert m.model.max_output_tokens >= 8000

def test_a_failing_user_provider_never_falls_back_to_the_apps_keys(on, fake_provider, monkeypatch):
    monkeypatch.setattr(on, "groq_api_key", "gsk_app" + "A" * 20)
    monkeypatch.setattr(on, "openai_api_key", "sk-app" + "B" * 20)
    app_calls = []
    monkeypatch.setattr(llm, "_build", lambda frozen: app_calls.append(frozen))
    monkeypatch.setattr(llm, "_build_openai", lambda frozen: app_calls.append(frozen))
    _, behaviour = fake_provider
    behaviour.update(error="Rate limit reached", status=429)
    with metering.metered(metering.Meter(None, _creds())):
        m = llm.get_llm("rag")
        with pytest.raises(ByokError) as e:
            m.invoke("hi")
        assert e.value.reason == providers.RATE_LIMIT and "Anthropic" in str(e.value)
        with pytest.raises(ByokError):
            list(m.stream("hi"))
    assert app_calls == []

def test_own_failover_switches_only_between_the_users_keys(on, fake_provider, monkeypatch):
    built, behaviour = fake_provider
    behaviour.update(error="insufficient_quota", status=429)
    creds = _creds(backup=_creds(provider="gemini", key=OTHER, fast="gemini-2.5-flash", answer="gemini-2.5-flash"))
    with metering.metered(metering.Meter(None, creds)):
        m = llm.get_llm("rag")
        assert isinstance(m, providers.ByokFailover)
        with pytest.raises(ByokError) as e:
            m.invoke("hi")
    assert e.value.provider == "anthropic" and {b["provider"] for b in built} == {"anthropic", "gemini"}

def _chat_setup(monkeypatch, on):
    docs = [Document(page_content="Source: Code Book.xlsx\nBANK NAME: Axis Bank | HL: 6159MUM",
                     metadata={"source": "Code Book.xlsx", "corpus": "urban_money"}, id="um-1")]
    monkeypatch.setattr(retrieval, "vector_hits", lambda q, k, lt, banks=None: [(d, 0.8) for d in docs])
    monkeypatch.setattr(retrieval, "keyword_hits", lambda q, k, exact: [])
    monkeypatch.setattr(on, "rag_query_rewrite", False)
    monkeypatch.setattr(on, "chat_followup_router", False)

def _events(text):
    out = []
    for block in text.strip().split("\n\n"):
        lines = block.split("\n")
        out.append((lines[0].removeprefix("event: "), json.loads(lines[1].removeprefix("data: "))))
    return out

def test_chat_on_a_failing_key_names_the_provider_and_retries_on_the_plan_only_when_asked(on, fake_provider, monkeypatch):
    _chat_setup(monkeypatch, on)
    c, u = _user()
    assert _add(c).status_code == 200
    assert c.put("/api/byok/prefs", json={"mode": "user_key", "active_provider": "anthropic"}).json()["prefs"]["mode"] == "user_key"
    _, behaviour = fake_provider
    behaviour.update(error="Your credit balance is too low", status=400)
    app_models = []

    def app_build(frozen):
        app_models.append(frozen)
        return FakeChat(model="openai/gpt-oss-120b", callbacks=[metering.callback])
    monkeypatch.setattr(llm, "_build", app_build)
    monkeypatch.setattr(on, "groq_api_key", "gsk_app" + "A" * 20)
    monkeypatch.setattr(on, "llm_fallback_provider", "")
    body = {"mode": "kb", "question": "What is the Axis HL code?"}
    ev = _events(c.post("/api/chat/stream", json=body).text)
    err = [p for k, p in ev if k == "error"][0]
    assert err["code"] == "byok_failed" and err["provider"] == "anthropic" and err["reason"] == providers.NO_CREDIT
    assert err["can_use_plan"] is True and "Anthropic" in err["message"]
    assert app_models == []                                          # the app's model was never built or called
    assert c.get("/api/byok").json()["keys"][0]["status"] == providers.NO_CREDIT
    ev = _events(c.post("/api/chat/stream", json={**body, "use_plan": True}).text)   # the partner chose the plan
    assert "6159MUM" in "".join(p for k, p in ev if k == "token") and app_models
    with read() as conn:
        rows = conn.execute("SELECT billed_to FROM usage_ledger WHERE user_id=? AND purpose='answer'", (u["id"],)).fetchall()
    assert [r["billed_to"] for r in rows] == ["plan"]

def test_chat_on_the_users_key_is_metered_to_them_not_to_the_plan(on, fake_provider, monkeypatch):
    _chat_setup(monkeypatch, on)
    c, u = _user()
    _add(c)
    c.put("/api/byok/prefs", json={"mode": "user_key", "active_provider": "anthropic"})
    before = usage.current_usage(u["id"])["used"]
    ev = _events(c.post("/api/chat/stream", json={"mode": "kb", "question": "What is the Axis HL code?"}).text)
    assert "6159MUM" in "".join(p for k, p in ev if k == "token")
    after = usage.current_usage(u["id"])
    assert after["used"] == before and after["byok"]["total_tokens"] >= 1000
    assert after["byok"]["providers"][0]["provider"] == "anthropic"
    hist = c.get("/api/usage/history").json()["items"]
    assert hist[0]["billed_to"] == "user_key" and hist[0]["provider"] == "anthropic"
    from contextlib import closing
    from app.services import rag_debug
    with closing(rag_debug._conn()) as conn:                         # the answer's trace names the user's key
        data = conn.execute("SELECT data FROM rag_traces WHERE user_id=? ORDER BY ts DESC LIMIT 1", (u["id"],)).fetchone()[0]
    gen = json.loads(data)["generation"]
    assert gen["provider"] == "anthropic" and gen["model"] == "claude-sonnet-5-5" and gen["billed_to"] == "user_key"
    assert KEY not in data

def test_byok_off_or_plan_mode_changes_nothing(on, fake_provider, monkeypatch):
    c, u = _user()
    _add(c)
    assert byok.credentials_for(u, None) is None                     # saved, but "Use Urban Money plan"
    byok.set_prefs(u, None, "user_key", "anthropic")
    assert byok.credentials_for(u, None).provider == "anthropic"
    assert byok.credentials_for(u, None, use_plan=True) is None
    monkeypatch.setattr(on, "byok_enabled", False)
    assert byok.credentials_for(u, None) is None
    monkeypatch.setattr(on, "byok_enabled", True)
    plan = _plan(byok_allowed=False)
    billing.assign_plan(u["id"], plan["id"])
    assert byok.credentials_for(u, None) is None                     # the plan does not include BYOK

def test_streaming_keeps_the_credentials_across_worker_threads(on, fake_provider):
    creds = _creds()

    def steps():
        for _ in range(4):
            yield metering.credentials(), llm.get_llm("rag")
    gen = metering.bind(metering.Meter(None, creds), steps())
    with ThreadPoolExecutor(4) as ex:
        got = [ex.submit(next, gen).result() for _ in range(4)]
    assert all(c is creds for c, _ in got)
    assert all(isinstance(m, providers.ByokChat) and m is got[0][1] for _, m in got)
    assert metering.credentials() is None

def test_the_cached_app_builders_never_receive_a_users_key(on, monkeypatch):
    monkeypatch.setattr(on, "groq_api_key", "gsk_app" + "A" * 20)
    monkeypatch.setattr(on, "vision_model", "qwen/qwen3.8-27b")
    seen = []
    real_build, real_openai = llm._build, llm._build_openai
    monkeypatch.setattr(llm, "_build", lambda frozen: seen.append(frozen) or real_build(frozen))
    monkeypatch.setattr(llm, "_build_openai", lambda frozen: seen.append(frozen) or real_openai(frozen))
    for prov, fast, answer in (("groq", "openai/gpt-oss-20b", "openai/gpt-oss-120b"), ("openai", "gpt-5-mini", "gpt-5"),
                               ("anthropic", "claude-haiku-5-5", "claude-sonnet-5-5"),
                               ("gemini", "gemini-2.5-flash", "gemini-2.5-pro")):
        with metering.metered(metering.Meter(None, _creds(provider=prov, fast=fast, answer=answer))):
            for kind in ("fast", "smart", "rag", "vision"):
                llm.get_llm(kind)
            llm.get_llm("rag", max_tokens=12000)
    assert KEY not in repr(seen)
    assert len(seen) == 1                                            # only Groq's vision fallback, on the app's key

def test_vision_on_a_provider_without_images_follows_the_admin_setting(on, monkeypatch):
    monkeypatch.setattr(on, "groq_api_key", "gsk_app" + "A" * 20)
    monkeypatch.setattr(on, "vision_model", "qwen/qwen3.8-27b")
    creds = _creds(provider="groq", fast="openai/gpt-oss-20b", answer="openai/gpt-oss-120b")
    with metering.metered(metering.Meter(None, creds)):
        app_vision = llm.get_llm("vision")
        assert type(app_vision).__name__ == "ChatGroq" and app_vision.groq_api_key.get_secret_value() != KEY
        billing.update_settings({"byok_vision_fallback": "ocr"})
        try:
            assert llm.get_llm("vision") is None
        finally:
            billing.update_settings({"byok_vision_fallback": "app"})
    with metering.metered(metering.Meter(None, _creds())):
        assert isinstance(llm.get_llm("vision"), providers.ByokChat)  # Anthropic reads images itself
