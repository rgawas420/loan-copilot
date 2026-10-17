"""BYOK metering and billing: own-key requests reserve no plan tokens, keep the rate and concurrency limits,
are recorded as billed_to='user_key', and stay out of the plan's totals and the app's provider cost."""
import pytest

from app.rag import providers
from app.services import billing, usage
from app.services.db import read
from tests.byok_fakes import _plan, _user, on  # noqa: F401


def test_own_key_requests_use_no_plan_tokens_but_rate_and_concurrency_still_apply(on):
    _, u = _user()
    plan = _plan(token_limit=100, requests_per_minute=2, max_concurrent=1)
    billing.assign_plan(u["id"], plan["id"])
    with pytest.raises(usage.QuotaError):                            # the plan alone could not answer
        usage.reserve(u, "chat", 100)
    res = usage.reserve(u, "chat", 100, byok=True)
    assert res.reserved == 0 and res.billed_to == "user_key"
    with pytest.raises(usage.QuotaError) as e:
        usage.reserve(u, "chat", 100, byok=True)
    assert e.value.code == "too_many_concurrent"
    usage.record(res, provider="anthropic", model="claude-sonnet-5-5", input_tokens=5000, output_tokens=700,
                 billed_to="user_key")
    usage.settle(res)
    now = usage.current_usage(u["id"])
    assert now["used"] == 0 and now["requests"] == 0 and now["byok"]["total_tokens"] == 5700
    usage.settle(usage.reserve(u, "chat", 100, byok=True))
    with pytest.raises(usage.QuotaError) as e:
        usage.reserve(u, "chat", 100, byok=True)
    assert e.value.code == "rate_limited"
    usage.rebuild_totals()
    assert usage.current_usage(u["id"])["used"] == 0
    assert usage.admin_overview()["own_keys"]["total_tokens"] >= 5700

def test_the_byok_daily_request_cap(on):
    _, u = _user()
    billing.update_settings({"byok_daily_requests": 1})
    try:
        usage.settle(usage.reserve(u, "chat", 10, byok=True))
        with pytest.raises(usage.QuotaError) as e:
            usage.reserve(u, "chat", 10, byok=True)
        assert e.value.code == "byok_daily_limit"
        usage.settle(usage.reserve(u, "chat", 10))                     # the plan is not affected
    finally:
        billing.update_settings({"byok_daily_requests": 0})

def test_existing_rows_are_billed_to_the_plan_and_the_admin_cost_excludes_own_keys(on):
    with read() as c:
        cols = {r["name"]: r for r in c.execute("PRAGMA table_info(usage_ledger)")}
    assert cols["billed_to"]["dflt_value"] == "'plan'"
    _, u = _user()
    before = usage.admin_overview()["provider_cost_usd"]
    usage.set_price("anthropic", "claude-sonnet-5-5", 3.0, 15.0)
    rec = usage.record(None, provider="anthropic", model="claude-sonnet-5-5", input_tokens=1_000_000,
                       output_tokens=0, billed_to="user_key", user_id=u["id"])
    assert rec["billed_to"] == "user_key" and rec["cost"] == 3.0     # an estimate, at the provider's price
    ov = usage.admin_overview()
    assert ov["provider_cost_usd"] == before and ov["own_keys"]["estimated_cost_usd"] >= 3.0

def test_admin_settings_validate_the_provider_allowlists(on):
    out = billing.update_settings({"byok_providers": {"anthropic": {"enabled": False, "models": ["claude-haiku-5-5", " "]}}})
    try:
        assert out["byok_providers"]["anthropic"] == {"enabled": False, "models": ["claude-haiku-5-5"]}
        assert out["byok_providers"]["openai"]["enabled"] and not providers.enabled("anthropic")
        with pytest.raises(billing.BillingError):
            billing.update_settings({"byok_providers": {"mistral": {}}})
        with pytest.raises(billing.BillingError):
            billing.update_settings({"byok_vision_fallback": "maybe"})
    finally:
        billing.update_settings({"byok_providers": providers.default_admin_config()})
