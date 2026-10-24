"""Razorpay plans are created on first checkout, with the price including GST, and recreated when it changes."""
from app.services import payments


def _provider(monkeypatch):
    p = object.__new__(payments.RazorpayProvider)
    calls = []

    def call(method, path, body=None):
        calls.append((method, path, body))
        return {"id": f"plan_new{len(calls)}"}
    monkeypatch.setattr(p, "_call", call)
    return p, calls


PLAN = {"id": 2, "code": "starter", "name": "Starter", "billing_interval": "monthly", "external_ids": {}}


def test_creates_plan_with_gst_inclusive_amount(monkeypatch):
    p, calls = _provider(monkeypatch)
    ids = p.ensure_plan(PLAN, 35282)
    assert ids == {"razorpay": "plan_new1", "razorpay_amount": 35282}
    method, path, body = calls[0]
    assert (method, path, body["period"], body["interval"]) == ("POST", "/plans", "monthly", 1)
    assert body["item"]["amount"] == 35282 and body["item"]["currency"] == "INR"


def test_reuses_plan_while_amount_matches(monkeypatch):
    p, calls = _provider(monkeypatch)
    plan = {**PLAN, "external_ids": {"razorpay": "plan_old", "razorpay_amount": 35282}}
    assert p.ensure_plan(plan, 35282) == plan["external_ids"] and calls == []


def test_recreates_plan_when_price_changes(monkeypatch):
    p, calls = _provider(monkeypatch)
    plan = {**PLAN, "external_ids": {"razorpay": "plan_old", "razorpay_amount": 35282}}
    assert p.ensure_plan(plan, 47082)["razorpay"] == "plan_new1" and len(calls) == 1


def test_hand_entered_id_is_kept(monkeypatch):
    p, calls = _provider(monkeypatch)
    plan = {**PLAN, "billing_interval": "yearly", "external_ids": {"razorpay": "plan_admin"}}
    assert p.ensure_plan(plan, 99999)["razorpay"] == "plan_admin" and calls == []


def test_mock_provider_needs_no_plan():
    assert payments.MockProvider().ensure_plan(PLAN, 35282) == {}
