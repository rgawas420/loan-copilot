"""The monthly hard AI budget (app/services/spend.py): admission under the write lock, every call guarded (background
and fallback calls included), the app's spend only (not partners' own keys), unpriced models never free, alerts once
per month, and a clear refusal at the cap."""
import threading
import uuid
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app
from app.rag import failover, metering
from app.services import accounts, billing, spend, usage
from app.services.db import transaction
from tests.test_billing import UsageLLM, _kb


@pytest.fixture(autouse=True)
def clean_budget():
    """Each test starts at zero spend this month, no open reservations, and the default budget settings."""
    def reset():
        with transaction() as c:
            c.execute("DELETE FROM spend_months")
            c.execute("DELETE FROM spend_alerts")
            c.execute("UPDATE ai_requests SET status='expired' WHERE status='reserved'")
        billing.update_settings({k: billing.DEFAULT_SETTINGS[k]
                                 for k in ("llm_budget_enabled", "llm_budget_monthly_inr", "llm_budget_alerts")})
    reset()
    yield
    reset()


def _budget(inr, alerts=(70, 90)):
    billing.update_settings({"llm_budget_monthly_inr": inr, "llm_budget_alerts": list(alerts), "llm_budget_enabled": True})


def _spent() -> float:
    with transaction() as c:
        return spend.spent(c)


def _users(n):
    return [accounts.register(f"sp-{uuid.uuid4().hex[:10]}@example.com", "Spend", "correct-horse") for _ in range(n)]


def _estimate(chars=0) -> float:
    u = _users(1)[0]                                      # before the transaction: registering writes too
    with transaction() as c:
        s = get_settings()
        plan = billing.current(c, u["id"])["plan"]
        return spend.estimate_inr(c, s.usage_estimate_chat + usage.estimate_tokens(chars), usage._output_estimate(plan))


def _rupees_per_call(model="openai/gpt-oss-120b", i=1250, o=680) -> float:
    with transaction() as c:
        p = usage.price_for(c, "groq", model, usage.iso(usage.now()))
        return (i * p["input_per_1m"] + o * p["output_per_1m"]) / 1e6 * spend.config(c)["usd_to_inr"]


# ------------------------------------------------------------------ admission
def test_a_request_that_does_not_fit_the_budget_is_refused_before_any_model_call():
    est = _estimate()
    _budget(est * 2.5)                                   # room for two requests' worst case
    a, b, c = _users(3)
    r1, r2 = usage.reserve(a, "chat"), usage.reserve(b, "chat")
    with pytest.raises(usage.QuotaError) as e:
        usage.reserve(c, "chat")
    assert e.value.status == 503 and e.value.code == "ai_budget_reached" and "spending limit" in e.value.message
    usage.settle(r1)                                     # a finished request frees what it did not spend
    usage.settle(r2, "completed")
    usage.reserve(c, "chat")


def test_the_budget_applies_with_plan_limits_switched_off(monkeypatch):
    monkeypatch.setattr(get_settings(), "plan_limits_enabled", False)
    _budget(_estimate() * 0.5)
    with pytest.raises(usage.QuotaError) as e:
        usage.reserve(_users(1)[0], "chat")
    assert e.value.code == "ai_budget_reached"


def test_concurrent_reservations_never_oversubscribe_the_budget():
    est = _estimate()
    _budget(est * 10.5)                                  # exactly ten fit
    users, got, refused = _users(40), [], []

    def one(u):
        try:
            got.append(usage.reserve(u, "chat"))
        except usage.QuotaError as e:
            refused.append(e.code)
    threads = [threading.Thread(target=one, args=(u,)) for u in users]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    with transaction() as c:
        held = spend.held(c)
    assert len(got) == 10 and set(refused) == {"ai_budget_reached"} and len(refused) == 30
    assert held <= est * 10.5


def test_own_key_requests_reserve_nothing_from_the_budget():
    _budget(_estimate() * 0.5)                           # no plan request fits
    u = _users(1)[0]
    res = usage.reserve(u, "chat", byok=True)            # the partner pays their provider: not refused
    usage.record(res, provider="anthropic", model="claude-x", input_tokens=10_000, output_tokens=5_000)
    assert _spent() == 0


# ------------------------------------------------------------------ what is counted
def test_every_call_on_the_app_s_keys_is_counted_and_an_unpriced_model_is_never_free():
    usage.record(None, provider="groq", model="openai/gpt-oss-120b", input_tokens=1250, output_tokens=680)  # system
    assert _spent() == pytest.approx(_rupees_per_call())
    usage.record(None, provider="groq", model="some/new-model", input_tokens=1_000_000, output_tokens=0)
    with transaction() as c:
        top = c.execute("SELECT MAX(input_per_1m) FROM model_prices").fetchone()[0]
        fx = spend.config(c)["usd_to_inr"]
    assert _spent() == pytest.approx(_rupees_per_call() + top * fx)          # at the highest price on the list


def test_alerts_fire_once_at_each_threshold(monkeypatch):
    per = _rupees_per_call()
    _budget(per * 10)
    posted = []
    monkeypatch.setattr(get_settings(), "spend_alert_webhook_url", "https://hooks.example.com/x")
    monkeypatch.setattr(spend, "_post", lambda url, payload: posted.append(payload["threshold"]))
    monkeypatch.setattr(spend.threading, "Thread", lambda target, args, daemon: type(
        "T", (), {"start": lambda self: target(*args)})())
    for _ in range(10):
        usage.record(None, provider="groq", model="openai/gpt-oss-120b", input_tokens=1250, output_tokens=680)
    with transaction() as c:
        rows = [r["threshold"] for r in c.execute("SELECT threshold FROM spend_alerts ORDER BY threshold")]
    assert rows == [70, 90, 100] and posted == [70, 90, 100]
    st = spend.status()
    assert st["blocked"] and st["percent"] == pytest.approx(100.0) and [a["threshold"] for a in st["alerts_sent"]] == [70, 90, 100]


def test_a_month_is_an_india_calendar_month():
    assert spend.month(datetime(2026, 10, 31, 18, 29, tzinfo=timezone.utc)) == "2026-10"
    assert spend.month(datetime(2026, 10, 31, 18, 31, tzinfo=timezone.utc)) == "2026-11"   # 00:01 on 1 Nov in IST


# ------------------------------------------------------------------ every call guarded
def _guarded(**kw):
    return UsageLLM(callbacks=[metering.guard, metering.callback], **kw)


def test_a_call_outside_a_request_stops_at_the_budget_and_records_nothing():
    per = _rupees_per_call()
    _budget(per * 1.5)
    llm = _guarded()
    llm.invoke("hi")                                      # golden tests, background reading: no reservation
    llm.invoke("hi")                                      # spent 1x < 1.5x: still allowed
    with pytest.raises(spend.SpendCapReached):
        llm.invoke("hi")                                  # spent 2x >= budget: refused before the provider
    assert _spent() == pytest.approx(per * 2)


def test_a_request_uses_its_own_reservation_while_others_wait():
    est = _estimate()
    _budget(est)                                          # the request's reservation takes all of it
    a, b = _users(2)
    res = usage.reserve(a, "chat")
    llm = _guarded(input_tokens=10, output_tokens=10)
    with metering.metered(metering.Meter(res)):
        llm.invoke("hi")                                  # within its reservation
    with pytest.raises(spend.SpendCapReached):
        llm.invoke("hi")                                  # no reservation: the room left is held by the request
    usage.settle(res)
    llm.invoke("hi")                                      # released: room again


def test_a_budget_refusal_never_switches_to_the_fallback_provider():
    assert failover.reason(spend.SpendCapReached()) is None


def test_the_chat_says_why_when_the_budget_is_reached(monkeypatch):
    _kb(monkeypatch, _guarded())
    c = TestClient(app)
    c.post("/api/auth/register", json={"email": f"sp-{uuid.uuid4().hex[:8]}@example.com", "name": "S",
                                       "password": "correct-horse"})
    _budget(0.000001)
    r = c.post("/api/chat/stream", json={"question": "What is the Axis code?", "mode": "kb"})
    assert r.status_code == 503 and r.json()["detail"]["code"] == "ai_budget_reached"
    assert "spending limit" in r.json()["detail"]["message"]


def test_settings_are_validated():
    with pytest.raises(billing.BillingError):
        billing.update_settings({"llm_budget_monthly_inr": -5})
    out = billing.update_settings({"llm_budget_alerts": [90, 70, 150, 0], "llm_budget_monthly_inr": 75000})
    assert out["llm_budget_alerts"] == [70, 90] and out["llm_budget_monthly_inr"] == 75000
