"""Teams and seats, the per-seat AI allowance in rupees, full cost accounting, overage, GST invoices and profit maths.
Provider usage and payments are mocked: no paid API call is made."""
import json
import threading
import uuid

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import accounts, billing, invoices, payments, profit, spend, teams, usage
from app.services.db import iso, transaction

FX = 100.0                                    # 1 USD = Rs 100 in these tests: easy arithmetic


@pytest.fixture(autouse=True)
def _settings():
    billing.update_settings({"usd_to_inr": FX, "overage_enabled": False, "overage_multiplier": 3.1,
                             "near_limit_policy": "block", "gst_rate_pct": 18.0, "warn_thresholds": [70, 90]})
    # a test model: 10 USD per 1M input tokens (1,000 tokens = Rs 1), cached input at 1 USD per 1M
    usage.set_price("groq", "seat-test", 10.0, 20.0, cached_input_per_1m=1.0)
    yield
    billing.update_settings({"overage_enabled": False})


@pytest.fixture
def est(monkeypatch):
    """A fixed worst-case estimate per request (Rs 2), so allowance arithmetic is exact."""
    monkeypatch.setattr(spend, "estimate_inr", lambda c, i, o: 2.0)


def _user(name="Seat"):
    c = TestClient(app)
    r = c.post("/api/auth/register", json={"email": f"{name.lower()}-{uuid.uuid4().hex[:8]}@example.com",
                                           "name": name, "password": "correct-horse"})
    return c, r.json()["user"]


def _ai_plan(allowance_inr=10, seats=3, **kw):
    base = {"name": f"S{uuid.uuid4().hex[:6]}", "price_minor": 199_900, "token_limit": 1, "allowed_models": [],
            "requests_per_minute": 1000, "max_concurrent": 100, "max_output_tokens": 1000, "max_context_tokens": 50_000,
            "seats": seats, "ai_allowance_minor": int(allowance_inr * 100)}
    return billing.save_plan({**base, **kw})


def _spend_inr(user, rupees, cached=0):
    """One metered request that costs exactly `rupees` (input tokens on the test model)."""
    res = usage.reserve(user, "chat", 10)
    usage.record(res, provider="groq", model="seat-test", input_tokens=int(rupees * 1000), output_tokens=0,
                 cached_input_tokens=cached)
    usage.settle(res)
    return res


def _team(allowance_inr=10, seats=3, **kw):
    oc, owner = _user("Owner")
    mc, member = _user("Member")
    plan = _ai_plan(allowance_inr, seats, **kw)
    billing.assign_plan(owner["id"], plan["id"])
    teams.add_member(owner["id"], member["email"])
    return (oc, owner), (mc, member), plan


# ------------------------------------------------------------------ cost calculation
def test_token_cached_and_per_call_costs_and_inr_rounding():
    price = {"input_per_1m": 1.25, "output_per_1m": 10.0, "cached_input_per_1m": 0.125, "per_call": None}
    i, o, t = usage.cost(price, 1_000_000, 100_000, cached_tokens=400_000)
    assert (i, o, t) == (0.6 * 1.25 + 0.4 * 0.125, 1.0, 0.6 * 1.25 + 0.4 * 0.125 + 1.0)
    assert usage.cost({**price, "cached_input_per_1m": None}, 1_000_000, 0, 400_000)[0] == 1.25   # no cached rate: full
    assert usage.cost({"input_per_1m": 0, "output_per_1m": 0, "per_call": 0.008}, 0, 0) == (0.0, 0.0, 0.008)
    _, u = _user()
    rec = usage.record(None, provider="groq", model="seat-test", input_tokens=1234, output_tokens=0, user_id=u["id"])
    assert rec["cost_inr"] == round(1234 / 1e6 * 10 * FX, 6)            # Rs 1.234
    with transaction() as c:
        row = c.execute("SELECT fx_rate, cost_inr, cached_input_tokens FROM usage_ledger ORDER BY id DESC LIMIT 1").fetchone()
    assert row["fx_rate"] == FX and row["cost_inr"] == 1.234 and row["cached_input_tokens"] == 0


def test_cached_tokens_are_recorded_and_cheaper():
    _, u = _user()
    full = usage.record(None, provider="groq", model="seat-test", input_tokens=10_000, output_tokens=0, user_id=u["id"])
    half = usage.record(None, provider="groq", model="seat-test", input_tokens=10_000, output_tokens=0, user_id=u["id"],
                        cached_input_tokens=5_000)
    assert half["cached_input_tokens"] == 5_000 and half["cost_inr"] < full["cost_inr"]
    assert half["cost_inr"] == round((5_000 * 10 + 5_000 * 1) / 1e6 * FX, 6)


def test_web_search_is_recorded_per_call_under_the_request(est):
    (_, owner), _, _ = _team()
    res = usage.reserve(owner, "chat", 10)
    from app.rag import metering
    with metering.metered(metering.Meter(res)):
        rec = usage.record_search("search-basic")
    usage.settle(res)
    assert rec["cost_inr"] == round(0.008 * FX, 6)
    with transaction() as c:
        row = c.execute("SELECT provider, purpose, request_id FROM usage_ledger ORDER BY id DESC LIMIT 1").fetchone()
        seat = usage.seat_used_uinr(c, res.subscription_id, res.period_start, owner["id"])
    assert row["provider"] == "tavily" and row["purpose"] == "web_search" and row["request_id"] == res.id
    assert seat == int(0.8 * usage.UINR)                                 # counts toward the seat's allowance


# ------------------------------------------------------------------ per-seat allowance
def test_one_seat_exhausted_while_another_still_works(est):
    (_, owner), (_, member), _ = _team(allowance_inr=10)
    _spend_inr(owner, 9)
    with pytest.raises(usage.QuotaError) as e:                           # 9 used + 2 worst case > 10
        usage.reserve(owner, "chat", 10)
    assert e.value.code == "insufficient_quota" and e.value.details["unit"] == "percent"
    assert "used" in e.value.details and "cost" not in json.dumps(e.value.details)
    usage.settle(usage.reserve(member, "chat", 10))                      # the member's own seat is untouched
    s = usage.current_usage(member["id"])
    assert s["mode"] == "ai" and s["percentage"] == 0


def test_parallel_requests_from_one_seat_cannot_overrun_it(est):
    (_, owner), _, _ = _team(allowance_inr=10)
    ok, refused = [], []

    def go():
        try:
            ok.append(usage.reserve(owner, "chat", 10))
        except usage.QuotaError:
            refused.append(1)
    threads = [threading.Thread(target=go) for _ in range(12)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(ok) == 5 and len(refused) == 7                            # 5 x Rs 2 worst case = the Rs 10 allowance
    for r in ok:
        usage.settle(r)


def test_quota_exceeded_and_upgrade_message_at_the_hard_limit(est):
    (_, owner), _, _ = _team(allowance_inr=4)
    _spend_inr(owner, 4)
    with pytest.raises(usage.QuotaError) as e:
        usage.reserve(owner, "chat", 10)
    assert e.value.code == "quota_exceeded" and e.value.status == 402
    s = usage.current_usage(owner["id"])
    assert s["blocked"] and s["percentage"] == 100.0 and s["warning"]["level"] == "blocked"


def test_warnings_at_70_and_90_percent_of_the_seat(est):
    (_, owner), _, _ = _team(allowance_inr=10)
    _spend_inr(owner, 7)
    assert usage.current_usage(owner["id"])["warning"]["threshold"] == 70
    _spend_inr(owner, 2)
    w = usage.current_usage(owner["id"])["warning"]
    assert w["threshold"] == 90 and "AI allowance" in w["message"]


def test_users_see_percentages_never_rupees_tokens_or_providers(est):
    (oc, owner), _, plan = _team(allowance_inr=10)
    _spend_inr(owner, 3)
    s = oc.get("/api/usage/current").json()
    assert s["percentage"] == 30.0 and s["remaining_percent"] == 70.0
    s.pop("byok")                       # usage on the partner's OWN provider key: their own account, shown to them
    text = json.dumps(s)
    for leak in ("cost", "token", "groq", "seat-test", "allowance_uinr"):
        assert leak not in text.replace("in_progress_percent", ""), leak
    h = oc.get("/api/usage/history").json()["items"][0]
    assert "model" not in h and "provider" not in h and "total_tokens" not in h
    d = oc.get("/api/usage/daily?range=7d").json()
    assert d["unit"] == "percent" and "total_tokens" not in json.dumps(d)
    plans = oc.get("/api/plans").json()["plans"]
    mine = next(p for p in plans if p["id"] == plan["id"])
    assert "ai_allowance_minor" not in mine and "ai_allowance" not in mine and mine["allowance_mode"] == "ai"


def test_monthly_reset_starts_the_seat_at_zero(est):
    (_, owner), _, _ = _team(allowance_inr=10)
    _spend_inr(owner, 8)
    assert usage.current_usage(owner["id"])["percentage"] == 80.0
    with transaction() as c:                                             # the period ended 10 days ago
        sub = billing._live(c, owner["id"])
        start = billing.parse(sub["current_period_start"])
        from datetime import timedelta
        c.execute("UPDATE subscriptions SET start_date=?, current_period_start=?, current_period_end=? WHERE id=?",
                  (iso(start - timedelta(days=40)), iso(start - timedelta(days=40)), iso(start - timedelta(days=10)),
                   sub["id"]))
    s = usage.current_usage(owner["id"])
    assert s["percentage"] == 0 and s["period_start"] != sub["current_period_start"]


def test_admin_adjustment_adds_allowance_and_is_audited(est):
    (_, owner), _, _ = _team(allowance_inr=4)
    _spend_inr(owner, 4)
    with pytest.raises(usage.QuotaError):
        usage.reserve(owner, "chat", 10)
    teams.adjust_allowance(owner["id"], owner["id"], 1000, "Goodwill: KB outage on 20 Oct")   # + Rs 10
    usage.settle(usage.reserve(owner, "chat", 10))
    entry = billing.audit_list(5, "allowance_adjusted")[0]
    assert entry["reason"].startswith("Goodwill") and entry["after"]["amount_minor"] == 1000
    with pytest.raises(teams.TeamError):
        teams.adjust_allowance(owner["id"], owner["id"], 100, "  ")       # a reason is required


def test_a_billing_failure_refuses_the_request(est, monkeypatch):
    (_, owner), _, _ = _team()
    monkeypatch.setattr(teams, "adjustment_minor", lambda *a: (_ for _ in ()).throw(RuntimeError("db down")))
    with pytest.raises(RuntimeError):
        usage.reserve(owner, "chat", 10)                                 # never admitted without a working check


# ------------------------------------------------------------------ teams and isolation
def test_seats_are_limited_by_the_plan():
    (_, owner), _, _ = _team(seats=2)
    _, third = _user("Third")
    with pytest.raises(teams.TeamError) as e:
        teams.add_member(owner["id"], third["email"])
    assert e.value.code == 409 and "seats" in str(e.value)


def test_only_the_owner_changes_the_plan_and_members_see_only_their_own_usage(est):
    (oc, owner), (mc, member), plan = _team()
    r = mc.post("/api/subscription/checkout", json={"plan_id": plan["id"]})
    assert r.status_code == 403
    _spend_inr(owner, 5)
    seen_by_member = mc.get("/api/team").json()
    others = [m for m in seen_by_member["members"] if not m["you"]]
    assert others and all("percentage" not in m for m in others)        # a member never sees another seat's usage
    seen_by_owner = oc.get("/api/team").json()
    assert {m["user_id"]: m["percentage"] for m in seen_by_owner["members"]}[owner["id"]] == 50.0
    assert mc.get("/api/invoices").json()["invoices"] == []             # invoices are the payer's (owner / admin)


def test_another_organisation_cannot_touch_the_team():
    (_, owner), (_, member), _ = _team()
    _, stranger = _user("Stranger")
    with pytest.raises(teams.TeamError):
        teams.remove_member(stranger["id"], member["id"])
    with pytest.raises(teams.TeamError):
        teams.add_member(stranger["id"], member["email"])                # already in another team


def test_removed_member_keeps_history_and_returns_to_their_own_plan(est):
    (_, owner), (_, member), _ = _team()
    _spend_inr(member, 1)
    teams.remove_member(owner["id"], member["id"])
    assert usage.current_usage(member["id"]).get("mode") != "ai"         # back on their own free plan
    with transaction() as c:
        assert c.execute("SELECT COUNT(*) FROM usage_ledger WHERE user_id=?", (member["id"],)).fetchone()[0] == 1


# ------------------------------------------------------------------ overage
def test_overage_is_off_until_enabled_and_needs_opt_in_and_a_cap(est):
    (_, owner), _, plan = _team(allowance_inr=4, allow_overage=True, max_overage_minor=5_000)
    _spend_inr(owner, 4)
    with pytest.raises(usage.QuotaError):                                # overage disabled by the admin
        usage.reserve(owner, "chat", 10)
    with pytest.raises(teams.TeamError):
        teams.set_overage_opt_in(owner["id"], True)                      # cannot opt in while it is off
    billing.update_settings({"overage_enabled": True})
    with pytest.raises(usage.QuotaError):                                # enabled, but this seat has not opted in
        usage.reserve(owner, "chat", 10)
    teams.set_overage_opt_in(owner["id"], True)
    _spend_inr(owner, 3)                                                 # admitted as overage
    s = usage.current_usage(owner["id"])
    assert s["allow_overage"] and s["overage_amount"] == round(3 * 3.1, 2)


def test_period_close_charges_eligible_overage_times_multiplier_capped(est):
    (_, owner), (_, member), plan = _team(allowance_inr=4, allow_overage=True, max_overage_minor=1_000)
    billing.update_settings({"overage_enabled": True})
    teams.set_overage_opt_in(owner["id"], True)
    _spend_inr(owner, 4)
    _spend_inr(owner, 2)                                                 # Rs 2 over -> Rs 6.20 at 3.1x
    _spend_inr(member, 3.5)                                              # inside the member's allowance: nothing
    with transaction() as c:
        sub = billing.current(c, owner["id"])
        billing._close_period(c, sub, sub["plan"])
        ch = c.execute("SELECT * FROM charges WHERE subscription_id=? AND kind='overage'", (sub["id"],)).fetchone()
    detail = json.loads(ch["detail"])
    assert ch["amount_minor"] == 620 and ch["status"] == "due" and [s["user_id"] for s in detail["seats"]] == [owner["id"]]
    assert billing.overage_charge_minor(10.0, 3.1, 1_000) == 1_000       # the cap per seat


def test_a_request_inside_the_allowance_that_ends_above_it_is_not_charged(est):
    (_, owner), _, _ = _team(allowance_inr=4)
    billing.update_settings({"near_limit_policy": "allow"})              # admit while anything is left
    _spend_inr(owner, 3)
    _spend_inr(owner, 1.9)                                               # admitted at 3 used, ends at 4.9 > 4
    with transaction() as c:
        sub = billing.current(c, owner["id"])
        row = c.execute("SELECT overage_uinr FROM seat_usage WHERE subscription_id=? AND user_id=?",
                        (sub["id"], owner["id"])).fetchone()
    assert row["overage_uinr"] == 0                                      # no opt-in: the app absorbs it


# ------------------------------------------------------------------ payments, GST invoices, credit notes
def _paid_subscription():
    c, u = _user("Payer")
    plan = billing.save_plan({"name": f"P{uuid.uuid4().hex[:6]}", "price_minor": 199_900, "token_limit": 100_000})
    co = c.post("/api/subscription/checkout", json={"plan_id": plan["id"]}).json()["checkout"]
    assert c.post("/api/subscription/mock/complete", json={"checkout_id": co["checkout_id"]}).status_code == 200
    with transaction() as db:
        sub = billing._live(db, u["id"])
    return c, u, sub


def test_gst_split_and_sequential_invoice_numbers():
    assert invoices.split_gst(235_882, 18.0) == (199_900, 35_982)       # Rs 1,999 + 18% GST
    t, g = invoices.split_gst(100_001, 18.0)
    assert t + g == 100_001
    _, u1, _ = _paid_subscription()
    _, u2, _ = _paid_subscription()
    with transaction() as c:
        rows = c.execute("SELECT number, seq, fy FROM invoices WHERE user_id IN (?,?) ORDER BY id", (u1["id"], u2["id"])).fetchall()
    assert len(rows) == 2 and rows[1]["seq"] == rows[0]["seq"] + 1 and rows[0]["number"].startswith("9P/")


def test_duplicate_webhooks_issue_one_invoice_and_a_refund_issues_a_credit_note():
    c, u, sub = _paid_subscription()
    mock = payments.get_provider("mock")
    headers, body = mock.event("payment.success", subscription_id=sub["external_subscription_id"],
                               payment_id="pay_dup_1", amount_minor=235_882, currency="INR")
    first = billing.handle_webhook("mock", headers, body)[0]
    again = billing.handle_webhook("mock", headers, body)[0]
    assert again["status"] == "duplicate"
    h2, b2 = mock.event("payment.success", subscription_id=sub["external_subscription_id"], payment_id="pay_dup_1",
                        amount_minor=235_882, currency="INR")            # a new event for the same payment
    billing.handle_webhook("mock", h2, b2)
    with transaction() as db:
        n = db.execute("""SELECT COUNT(*) FROM invoices i JOIN payments p ON p.id=i.payment_id
                          WHERE p.external_payment_id='pay_dup_1' AND i.kind='invoice'""").fetchone()[0]
    assert first["status"] == "processed" and n == 1
    hr, br = mock.event("refund.created", payment_id="pay_dup_1", amount_minor=117_941)
    billing.handle_webhook("mock", hr, br)
    billing.handle_webhook("mock", hr, br)                               # repeated: still one credit note
    with transaction() as db:
        cn = db.execute("SELECT * FROM invoices WHERE kind='credit_note' AND user_id=?", (u["id"],)).fetchall()
    assert len(cn) == 1 and cn[0]["total_minor"] == 117_941 and "/CN/" in cn[0]["number"]
    assert billing.audit_list(5, "refund")


def test_failed_payment_issues_no_invoice_and_invoices_download_as_pdf():
    c, u, sub = _paid_subscription()
    mock = payments.get_provider("mock")
    h, b = mock.event("payment.failed", subscription_id=sub["external_subscription_id"], payment_id="pay_fail_1",
                      amount_minor=235_882)
    billing.handle_webhook("mock", h, b)
    with transaction() as db:
        assert db.execute("""SELECT COUNT(*) FROM invoices i JOIN payments p ON p.id=i.payment_id
                             WHERE p.external_payment_id='pay_fail_1'""").fetchone()[0] == 0
    inv = c.get("/api/invoices").json()["invoices"][0]
    assert inv["total"] == inv["taxable"] + inv["gst"]
    r = c.get(f"/api/invoices/{inv['id']}/pdf")
    assert r.status_code == 200 and r.content[:4] == b"%PDF"
    _, other = _user("Other")
    other_client = TestClient(app)
    other_client.post("/api/auth/login", json={"email": other["email"], "password": "correct-horse"})
    assert other_client.get(f"/api/invoices/{inv['id']}/pdf").status_code == 404     # tenant isolation


def test_collecting_an_overage_charge_happens_once(monkeypatch):
    c, u, sub = _paid_subscription()
    _, admin = _user("Admin")
    billing.update_settings({"overage_enabled": True})
    with transaction() as db:
        cid = db.execute("""INSERT INTO charges(user_id, subscription_id, kind, period_start, period_end, tokens, amount_minor,
                            currency, status, created, updated) VALUES (?,?,?,?,?,?,?,?,?,?,?) RETURNING id""",
                         (u["id"], sub["id"], "overage", "2026-01-01", "2026-02-01", 0, 620, "INR", "due", "t", "t")).fetchone()[0]
    sent = []
    monkeypatch.setattr(payments.MockProvider, "add_charge",
                        lambda self, ext, amt, desc, key: sent.append((ext, amt, key)) or {"id": "ao_1"})
    ch = billing.collect_charge(admin["id"], cid)
    assert ch["status"] == "billed" and sent == [(sub["external_subscription_id"], 732, f"charge-{cid}")]   # 620 + GST
    with pytest.raises(billing.BillingError):
        billing.collect_charge(admin["id"], cid)
    assert len(sent) == 1


# ------------------------------------------------------------------ profit maths
CFG = {"gst": 0.18, "fee": 0.02, "fee_gst": 0.18, "fixed": 10_000.0, "target": 2 / 3, "fx": 88.0, "overage_multiplier": 3.1}


def test_plan_economics_meets_the_target_at_full_allowance():
    e = profit.plan_economics(1999, 1, CFG, fixed_share_per_seat=200)
    assert e["customer_pays"] == 2358.82 and e["gst"] == 359.82
    assert e["payment_fee"] == round(2358.82 * 0.02 * 1.18, 2)
    assert e["cost_ceiling_per_seat"] == round(e["net_revenue"] / 3, 2)
    assert e["ai_allowance_per_seat"] == round(e["net_revenue"] / 3 - 200, 2)
    assert e["meets_target"] and abs(e["profit_to_cost"] - 2.0) < 0.01 and abs(e["margin_pct"] - 66.7) < 0.1
    heavy = profit.plan_economics(1999, 1, CFG, 200, ai_cost_per_seat=e["ai_allowance_per_seat"] + 100)
    assert not heavy["meets_target"]


def test_more_seats_at_the_same_price_leave_less_allowance_per_seat():
    starter = profit.plan_economics(1999, 1, CFG, 200)
    business = profit.plan_economics(9999, 10, CFG, 200)
    assert business["ai_allowance_per_seat"] < starter["ai_allowance_per_seat"] / 3


def test_break_even_and_simulation():
    assert profit.break_even(10_000, 1_500) == 6.7 and profit.break_even(10_000, 0) is None
    rows = profit.simulate([{"name": "Starter", "price": 1999, "seats": 1}], 50, {"median": 0.5, "full": 1.0}, CFG)
    full = next(r for r in rows if r["usage"] == "full")
    median = next(r for r in rows if r["usage"] == "median")
    assert full["meets_target"] and median["profit"] > full["profit"]


def test_admin_profit_report_runs_with_filters(est):
    (_, owner), _, plan = _team()
    _spend_inr(owner, 2)
    admin = TestClient(app)
    _, a = _user("Boss")
    accounts.update_user(a["id"], -1, role="admin")
    admin.post("/api/auth/login", json={"email": a["email"], "password": "correct-horse"})
    r = admin.get(f"/api/admin/billing/profit?plan_id={plan['id']}").json()
    assert r["costs"]["ai"] >= 2 and "gross_margin_pct" in r["profit"] and r["range"]["days"] > 0
    assert admin.get("/api/admin/billing/simulate?seats_total=50").status_code == 200
    assert admin.get("/api/admin/billing/audit").status_code == 200
