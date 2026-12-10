"""Unit tests for the payment providers (app/services/payments.py), mainly the Razorpay signature checks that stop a
forged browser confirmation or webhook from switching on a paid plan. Razorpay's API is never called: _call /
urlopen are stand-ins, and the keys are fake test values."""
import hashlib
import hmac
import io
import json
import urllib.error

import pytest

from app.core.config import get_settings
from app.services import payments as pm

KEY_SECRET, WEBHOOK_SECRET = "test_key_secret", "test_webhook_secret"


def sig(secret: str, message: bytes) -> str:
    return hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()


@pytest.fixture
def rzp(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "razorpay_key_id", "rzp_test_key")
    monkeypatch.setattr(s, "razorpay_key_secret", KEY_SECRET)
    monkeypatch.setattr(s, "razorpay_webhook_secret", WEBHOOK_SECRET)
    p = pm.RazorpayProvider()
    p.calls = []
    p.api = {}                                   # path -> response

    def call(method, path, body=None):
        p.calls.append((method, path, body))
        return p.api.get(path, {"id": "x"})
    monkeypatch.setattr(p, "_call", call)
    return p


# ---- get_provider ----

def test_mock_provider_is_refused_in_production(monkeypatch):
    monkeypatch.setattr(get_settings(), "app_env", "production")
    with pytest.raises(pm.PaymentError, match="cannot be used in production"):
        pm.get_provider("mock")


def test_get_provider_by_name(monkeypatch):
    assert isinstance(pm.get_provider("MOCK"), pm.MockProvider)
    with pytest.raises(pm.PaymentError, match="Unknown payment provider: stripe"):
        pm.get_provider("stripe")


def test_razorpay_needs_its_keys(monkeypatch):
    monkeypatch.setattr(get_settings(), "razorpay_key_id", "")
    with pytest.raises(pm.PaymentError, match="not configured"):
        pm.get_provider("razorpay")


# ---- mock provider: the same signature path as real webhooks ----

def test_mock_webhook_round_trip_and_tamper():
    m = pm.MockProvider()
    headers, body = m.event("payment.success", subscription_id="s1", payment_id="p1", amount_minor=99900)
    (e,) = m.parse_webhook(headers, body)
    assert (e.type, e.external_subscription_id, e.external_payment_id, e.amount_minor) == ("payment.success", "s1",
                                                                                          "p1", 99900)
    with pytest.raises(pm.SignatureError):
        m.parse_webhook(headers, body.replace(b"99900", b"1"))
    with pytest.raises(pm.SignatureError):
        m.parse_webhook({}, body)


def test_mock_checkout_cannot_be_verified_from_the_browser():
    with pytest.raises(pm.PaymentError):
        pm.MockProvider().verify_checkout({}, "x")


# ---- Razorpay: checkout confirmed by the browser ----

def confirmation(pid="pay_1", sid="sub_1", secret=KEY_SECRET):
    return {"razorpay_payment_id": pid, "razorpay_subscription_id": sid,
            "razorpay_signature": sig(secret, f"{pid}|{sid}".encode())}


def test_verify_checkout_accepts_a_signed_and_paid_confirmation(rzp):
    rzp.api = {"/subscriptions/sub_1": {"status": "active"},
               "/payments/pay_1": {"status": "captured", "amount": 117882, "currency": "INR"}}
    (e,) = rzp.verify_checkout(confirmation(), "sub_1")
    assert (e.id, e.type, e.external_subscription_id, e.external_payment_id, e.amount_minor) == \
        ("verify:pay_1", "payment.success", "sub_1", "pay_1", 117882)


@pytest.mark.parametrize("payload,why", [
    ({}, "nothing sent"),
    ({**confirmation(), "razorpay_signature": ""}, "no signature"),
    ({**confirmation(), "razorpay_payment_id": ""}, "no payment id"),
    (confirmation(sid="sub_OTHER"), "another checkout's subscription"),
])
def test_verify_checkout_refuses_incomplete_confirmations(rzp, payload, why):
    with pytest.raises(pm.SignatureError, match="Incomplete"):
        rzp.verify_checkout(payload, "sub_1")
    assert rzp.calls == [], why                        # refused before any call to Razorpay


@pytest.mark.parametrize("payload", [
    confirmation(secret="wrong_secret"),                                   # signed with another key
    {**confirmation(), "razorpay_payment_id": "pay_FORGED"},               # ids swapped after signing
    {**confirmation(), "razorpay_signature": confirmation()["razorpay_signature"].upper()},
])
def test_verify_checkout_refuses_a_bad_signature(rzp, payload):
    with pytest.raises(pm.SignatureError, match="does not match"):
        rzp.verify_checkout(payload, "sub_1")
    assert rzp.calls == []


@pytest.mark.parametrize("sub_status,pay_status,ok", [
    ("authenticated", "authorized", True), ("active", "captured", True),
    ("created", "captured", False), ("active", "failed", False), ("active", "created", False), (None, None, False),
])
def test_verify_checkout_needs_razorpay_to_confirm_the_money(rzp, sub_status, pay_status, ok):
    rzp.api = {"/subscriptions/sub_1": {"status": sub_status}, "/payments/pay_1": {"status": pay_status}}
    if ok:
        assert rzp.verify_checkout(confirmation(), "sub_1")
    else:
        with pytest.raises(pm.PaymentError, match="not been confirmed"):
            rzp.verify_checkout(confirmation(), "sub_1")


# ---- Razorpay: webhooks ----

def webhook(event: str, payload: dict, secret=WEBHOOK_SECRET, event_id="evt_1"):
    body = json.dumps({"event": event, "payload": payload}).encode()
    headers = {"x-razorpay-signature": sig(secret, body)}
    if event_id:
        headers["x-razorpay-event-id"] = event_id
    return headers, body


CHARGED = {"subscription": {"entity": {"id": "sub_1", "plan_id": "plan_1"}},
           "payment": {"entity": {"id": "pay_1", "amount": 117882, "currency": "INR", "subscription_id": "sub_1"}}}


def test_charged_webhook_becomes_a_payment(rzp):
    (e,) = rzp.parse_webhook(*webhook("subscription.charged", CHARGED))
    assert (e.id, e.type, e.external_subscription_id, e.external_payment_id, e.amount_minor, e.currency,
            e.external_plan_id, e.raw_type) == ("evt_1", "payment.success", "sub_1", "pay_1", 117882, "INR", "plan_1",
                                                "subscription.charged")


def test_webhook_signature_is_required(rzp):
    headers, body = webhook("subscription.charged", CHARGED)
    with pytest.raises(pm.SignatureError):
        rzp.parse_webhook(headers, body.replace(b"117882", b"100"))          # amount changed in transit
    with pytest.raises(pm.SignatureError):
        rzp.parse_webhook(*webhook("subscription.charged", CHARGED, secret="attacker"))
    with pytest.raises(pm.SignatureError):
        rzp.parse_webhook({"x-razorpay-event-id": "evt_1"}, body)           # no signature header


def test_webhooks_are_refused_without_a_webhook_secret(rzp):
    rzp.webhook_secret = ""
    with pytest.raises(pm.SignatureError, match="RAZORPAY_WEBHOOK_SECRET"):
        rzp.parse_webhook(*webhook("subscription.charged", CHARGED, secret=""))


def test_webhook_without_an_event_id_gets_a_stable_one(rzp):
    h, body = webhook("subscription.charged", CHARGED, event_id=None)
    (a,), (b,) = rzp.parse_webhook(h, body), rzp.parse_webhook(h, body)
    assert a.id == b.id == hashlib.sha256(body).hexdigest()                  # a repeat is still a duplicate


@pytest.mark.parametrize("rzp_event,internal", sorted(pm._RZP_EVENTS.items()))
def test_every_razorpay_event_maps(rzp, rzp_event, internal):
    assert rzp.parse_webhook(*webhook(rzp_event, CHARGED))[0].type == internal


def test_unknown_events_are_ignored_not_failed(rzp):
    # (order.paid is no longer unknown: it settles a one-time order, Tools > CIBIL Check)
    (e,) = rzp.parse_webhook(*webhook("invoice.expired", {}))
    assert e.type == "ignored" and e.raw_type == "invoice.expired"


def test_payment_failed_reads_the_subscription_from_the_payment(rzp):
    p = {"payment": {"entity": {"id": "pay_2", "amount": 500, "subscription_id": "sub_9"}}}
    (e,) = rzp.parse_webhook(*webhook("payment.failed", p))
    assert (e.type, e.external_subscription_id, e.external_payment_id) == ("payment.failed", "sub_9", "pay_2")


def test_refund_webhook_uses_the_refund_amount(rzp):
    p = {**CHARGED, "refund": {"entity": {"payment_id": "pay_1", "amount": 50000, "currency": "INR"}}}
    (e,) = rzp.parse_webhook(*webhook("refund.processed", p))
    assert (e.type, e.external_payment_id, e.amount_minor) == ("refund.created", "pay_1", 50000)


# ---- Razorpay: calls we make ----

def test_ensure_plan_reuses_or_recreates_on_price_change(rzp):
    plan = {"id": 5, "name": "Pro", "billing_interval": "monthly", "external_ids": {"razorpay": "plan_old",
                                                                                     "razorpay_amount": 117882}}
    assert rzp.ensure_plan(plan, 117882) == plan["external_ids"] and rzp.calls == []
    rzp.api = {"/plans": {"id": "plan_new"}}
    ids = rzp.ensure_plan(plan, 129800)                                     # price or GST changed
    assert ids == {"razorpay": "plan_new", "razorpay_amount": 129800}
    method, path, body = rzp.calls[0]
    assert (method, path, body["period"], body["item"]["amount"]) == ("POST", "/plans", "monthly", 129800)


def test_ensure_plan_keeps_an_admin_entered_id(rzp):
    assert rzp.ensure_plan({"external_ids": {"razorpay": "plan_admin"}}, 999) == {"razorpay": "plan_admin"}
    assert rzp.calls == []


def test_checkout_needs_a_razorpay_plan(rzp):
    with pytest.raises(pm.PaymentError, match="no Razorpay plan id"):
        rzp.create_checkout({"id": 1}, {"name": "Pro", "billing_interval": "monthly", "external_ids": {}}, "co_1")


def test_checkout_sends_our_ids_and_never_the_secret(rzp):
    rzp.api = {"/subscriptions": {"id": "sub_new"}}
    out = rzp.create_checkout({"id": 7, "name": "A", "email": "a@example.com"},
                              {"name": "Pro", "billing_interval": "yearly", "external_ids": {"razorpay": "plan_1"}}, "co_1")
    body = rzp.calls[0][2]
    assert body["notes"] == {"checkout_id": "co_1", "user_id": "7"} and body["total_count"] == 10
    assert out["external_id"] == "sub_new" and out["client"]["key"] == "rzp_test_key"
    assert KEY_SECRET not in json.dumps(out) and WEBHOOK_SECRET not in json.dumps(out)


@pytest.mark.parametrize("at_end,flag", [(True, 1), (False, 0)])
def test_cancel(rzp, at_end, flag):
    rzp.cancel("sub_1", at_period_end=at_end)
    assert rzp.calls == [("POST", "/subscriptions/sub_1/cancel", {"cancel_at_cycle_end": flag})]


def test_partial_refund_sends_the_amount(rzp):
    rzp.refund("pay_1", 5000)
    assert rzp.calls == [("POST", "/payments/pay_1/refund", {"amount": 5000})]


@pytest.mark.parametrize("amount", [0, -100])
def test_a_zero_or_negative_refund_never_becomes_a_full_refund(rzp, amount):
    """An empty body is a FULL refund at Razorpay: 0 used to send one."""
    with pytest.raises(pm.PaymentError, match="more than zero"):
        rzp.refund("pay_1", amount)
    assert rzp.calls == []


def test_full_refund_only_when_no_amount_is_given(rzp):
    rzp.refund("pay_1")
    assert rzp.calls == [("POST", "/payments/pay_1/refund", {})]


# ---- Razorpay: HTTP errors become PaymentError (urlopen stand-in, no network) ----

@pytest.fixture
def raw_rzp(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "razorpay_key_id", "rzp_test_key")
    monkeypatch.setattr(s, "razorpay_key_secret", KEY_SECRET)
    return pm.RazorpayProvider()


def test_http_error_carries_razorpay_description(raw_rzp, monkeypatch):
    def boom(req, timeout):
        assert req.headers["Authorization"].startswith("Basic ") and timeout == 20
        raise urllib.error.HTTPError(req.full_url, 400, "Bad Request", {},
                                     io.BytesIO(b'{"error": {"description": "Plan does not exist"}}'))
    monkeypatch.setattr(pm.urllib.request, "urlopen", boom)
    with pytest.raises(pm.PaymentError, match="Razorpay: Plan does not exist"):
        raw_rzp.cancel("sub_1")


def test_http_error_without_json_uses_the_reason(raw_rzp, monkeypatch):
    def boom(req, timeout):
        raise urllib.error.HTTPError(req.full_url, 502, "Bad Gateway", {}, io.BytesIO(b"<html>"))
    monkeypatch.setattr(pm.urllib.request, "urlopen", boom)
    with pytest.raises(pm.PaymentError, match="Razorpay: Bad Gateway"):
        raw_rzp.cancel("sub_1")


def test_network_error(raw_rzp, monkeypatch):
    def boom(req, timeout):
        raise urllib.error.URLError("timed out")
    monkeypatch.setattr(pm.urllib.request, "urlopen", boom)
    with pytest.raises(pm.PaymentError, match="Could not reach Razorpay"):
        raw_rzp.cancel("sub_1")
