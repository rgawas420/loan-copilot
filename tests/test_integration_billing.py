"""Integration: money and seats through the real API (routes + access checks + billing/teams services + database +
the mock payment provider). The service rules are unit-tested in test_billing*.py; these tests drive the same flows
the way the app's screens do, over HTTP, as the owner, a team admin, a member, a stranger and the site admin.
No real payment provider is called (PAYMENT_PROVIDER=mock in conftest)."""
import uuid

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import accounts, billing, usage
from app.services.db import transaction


@pytest.fixture(autouse=True)
def _billing_defaults():
    """Known settings for these tests, and the previous ones back afterwards (later test files depend on them)."""
    changed = {"overage_enabled": False, "usd_to_inr": 100.0, "gst_rate_pct": 18.0}
    before = {k: billing.get_settings_all()[k] for k in changed}
    billing.update_settings(changed)
    usage.set_price("groq", "flow-test", 10.0, 20.0)
    yield
    billing.update_settings(before)


def _client(name="user"):
    for _ in range(2):                              # the very first account is an admin: take another one
        c = TestClient(app)
        u = c.post("/api/auth/register", json={"email": f"{name}-{uuid.uuid4().hex[:8]}@example.com", "name": name,
                                               "password": "correct-horse"}).json()["user"]
        if u["role"] != "admin":
            return c, u
    raise AssertionError("no ordinary account")


def _admin():
    c, u = _client("siteadmin")
    accounts.update_user(u["id"], -1, role="admin")
    return c, u


def _plan(price_rupees, **kw):
    return billing.save_plan({"name": f"F{uuid.uuid4().hex[:6]}", "price_minor": int(price_rupees * 100),
                              "token_limit": 100_000, "requests_per_minute": 1000, "max_concurrent": 100, **kw})


def _team_plan(seats=3):
    return _plan(1999, token_limit=1, seats=seats, ai_allowance_minor=1000)


def _paid(price_rupees=1999):
    c, u = _client("payer")
    plan = _plan(price_rupees)
    co = c.post("/api/subscription/checkout", json={"plan_id": plan["id"]}).json()["checkout"]
    assert c.post("/api/subscription/mock/complete", json={"checkout_id": co["checkout_id"]}).status_code == 200
    with transaction() as db:
        sub = billing._live(db, u["id"])
    return c, u, sub, plan


def _ids(team):
    return {m["email"]: m for m in team["members"]}


# ------------------------------------------------------------------ team seats
def test_team_lifecycle_owner_admin_and_member_rights():
    ac, _ = _admin()
    oc, owner = _client("owner")
    (m1c, m1), (m2c, m2), (m3c, m3) = _client("m1"), _client("m2"), _client("m3")
    plan = _team_plan(seats=3)
    assert ac.post(f"/api/admin/billing/users/{owner['id']}/plan", json={"plan_id": plan["id"]}).status_code == 200

    r = oc.post("/api/team/members", json={"email": m1["email"]})
    assert r.status_code == 200 and r.json()["used_seats"] == 2
    assert m1c.post("/api/team/members", json={"email": m3["email"]}).status_code == 403   # a member cannot add
    assert oc.post("/api/team/members", json={"email": m1["email"]}).status_code == 400    # already in the team
    assert oc.post("/api/team/members", json={"email": "nobody@example.com"}).status_code == 404
    assert oc.post("/api/team/members", json={"email": "not-an-email"}).status_code == 422
    assert oc.post("/api/team/members", json={"email": m2["email"]}).status_code == 200
    full = oc.post("/api/team/members", json={"email": m3["email"]})
    assert full.status_code == 409 and "seats" in full.json()["detail"]                    # all 3 seats in use

    # the owner makes m1 a team admin; m1 can then remove a member and add one, but never an admin
    assert m1c.patch(f"/api/team/members/{m2['id']}", json={"role": "admin"}).status_code == 403   # owner only
    assert oc.patch(f"/api/team/members/{m1['id']}", json={"role": "admin"}).json()["members"][1]["role"] == "admin"
    assert m1c.delete(f"/api/team/members/{m2['id']}").status_code == 200
    assert m1c.post("/api/team/members", json={"email": m3["email"], "role": "admin"}).status_code == 403
    assert m1c.post("/api/team/members", json={"email": m3["email"]}).status_code == 200
    assert m1c.delete(f"/api/team/members/{owner['id']}").status_code == 400             # the owner stays

    # what each sees: a member sees names and roles, only their own usage; leads see every seat's usage
    lead = oc.get("/api/team").json()
    assert lead["can_manage"] and all("percentage" in m for m in lead["members"])
    mine = m3c.get("/api/team").json()
    assert not mine["can_manage"] and [m["email"] for m in mine["members"] if "percentage" in m] == [m3["email"]]
    assert set(_ids(lead)) == {owner["email"], m1["email"], m3["email"]}

    # the removed member is back on their own account of one
    back = m2c.get("/api/team").json()
    assert back["role"] == "owner" and back["used_seats"] == 1 and back["org"]["id"] != lead["org"]["id"]
    assert m1c.delete(f"/api/team/members/{m2['id']}").status_code == 404                # no longer in this team


def test_a_member_can_leave_and_a_stranger_cannot_touch_the_team():
    ac, _ = _admin()
    oc, owner = _client("owner")
    mc, member = _client("member")
    sc, stranger = _client("stranger")
    ac.post(f"/api/admin/billing/users/{owner['id']}/plan", json={"plan_id": _team_plan()["id"]})
    oc.post("/api/team/members", json={"email": member["email"]})
    assert sc.delete(f"/api/team/members/{member['id']}").status_code == 404
    assert sc.patch(f"/api/team/members/{member['id']}", json={"role": "admin"}).status_code in (403, 404)
    assert oc.get("/api/team").json()["used_seats"] == 2
    assert mc.delete(f"/api/team/members/{member['id']}").status_code == 200              # leaving is allowed
    assert oc.get("/api/team").json()["used_seats"] == 1


def test_someone_on_their_own_paid_plan_cannot_be_added_to_a_team():
    ac, _ = _admin()
    oc, owner = _client("owner")
    ac.post(f"/api/admin/billing/users/{owner['id']}/plan", json={"plan_id": _team_plan()["id"]})
    _, payer, _, _ = _paid()
    r = oc.post("/api/team/members", json={"email": payer["email"]})
    assert r.status_code == 400 and "own paid plan" in r.json()["detail"]


def test_overage_opt_in_follows_the_admin_switch():
    ac, _ = _admin()
    c, _ = _client("seat")
    assert c.put("/api/team/overage", json={"opt_in": True}).status_code == 409             # switched off
    assert ac.put("/api/admin/billing/settings", json={"overage_enabled": True}).status_code == 200
    assert c.put("/api/team/overage", json={"opt_in": True}).json()["overage_opt_in"] is True
    assert c.get("/api/team").json()["overage_opt_in"] is True
    assert ac.put("/api/admin/billing/settings", json={"overage_enabled": False}).status_code == 200
    assert c.put("/api/team/overage", json={"opt_in": False}).json()["overage_opt_in"] is False   # leaving always works


# ------------------------------------------------------------------ checkout, verify, upgrade, downgrade
def test_the_browser_alone_cannot_activate_a_plan():
    c, u = _client("buyer")
    plan = _plan(999)
    co = c.post("/api/subscription/checkout", json={"plan_id": plan["id"]}).json()["checkout"]
    other, _ = _client("other")
    assert other.post("/api/subscription/verify", json={"checkout_id": co["checkout_id"]}).status_code == 404
    forged = c.post("/api/subscription/verify", json={"checkout_id": co["checkout_id"],
                                                     "payload": {"razorpay_payment_id": "pay_x", "razorpay_signature": "x"}})
    assert forged.status_code == 402                                     # the mock never trusts the browser
    still = c.get("/api/subscription").json()
    assert still["subscription"]["is_free"] is True and still["payments"] == []
    assert c.post("/api/subscription/verify", json={"checkout_id": "x" * 65}).status_code == 422
    assert other.post("/api/subscription/mock/complete", json={"checkout_id": co["checkout_id"]}).status_code == 404
    assert c.post("/api/subscription/mock/complete", json={"checkout_id": co["checkout_id"]}).status_code == 200
    sub = c.get("/api/subscription").json()["subscription"]
    assert sub["status"] == "active" and sub["plan"]["id"] == plan["id"]
    inv = c.get("/api/invoices").json()["invoices"]
    paid = c.get("/api/subscription").json()["payments"]
    # the invoice is for what was paid, GST inside it (the mock pays the bare plan price; Razorpay charges price + GST)
    assert len(inv) == 1 and len(paid) == 1 and inv[0]["total"] == paid[0]["amount"]
    assert round(inv[0]["taxable"] + inv[0]["gst"], 2) == inv[0]["total"]
    assert other.get("/api/invoices").json()["invoices"] == []


def test_upgrade_and_downgrade_rules_over_http():
    c, u, sub, plan = _paid(1999)
    cheaper, dearer = _plan(999), _plan(4999)
    assert c.post("/api/subscription/upgrade", json={"plan_id": cheaper["id"]}).status_code == 400
    assert c.post("/api/subscription/upgrade", json={"plan_id": plan["id"]}).status_code == 400   # already on it
    assert "checkout_id" in c.post("/api/subscription/upgrade", json={"plan_id": dearer["id"]}).json()["checkout"]
    assert c.post("/api/subscription/downgrade", json={"plan_id": dearer["id"]}).status_code == 400
    down = c.post("/api/subscription/downgrade", json={"plan_id": cheaper["id"]}).json()["subscription"]
    assert down["plan"]["id"] == plan["id"] and down["pending_plan"]["id"] == cheaper["id"]   # at the period's end
    assert c.post("/api/subscription/upgrade", json={"plan_id": 999_999}).status_code in (400, 404)


# ------------------------------------------------------------------ admin money tools
def test_admin_seat_adjustment_is_validated_and_audited():
    ac, admin = _admin()
    _, u = _client("seat")
    url = f"/api/admin/billing/seats/{u['id']}/adjust"
    assert ac.post(url, json={"amount": 0, "reason": "goodwill"}).status_code == 400
    assert ac.post(url, json={"amount": 5, "reason": "ab"}).status_code == 422
    assert ac.post(url, json={"amount": 5_000_000, "reason": "typo"}).status_code == 422
    assert ac.post("/api/admin/billing/seats/999999/adjust", json={"amount": 5, "reason": "goodwill"}).status_code == 404
    assert ac.post(url, json={"amount": 5.5, "reason": "goodwill"}).json()["adjustment_total"] == 5.5
    assert ac.post(url, json={"amount": -2, "reason": "correction"}).json()["adjustment_total"] == 3.5
    audit = ac.get("/api/admin/billing/audit?action=allowance_adjusted").json()["entries"]
    assert [e["reason"] for e in audit[:2]] == ["correction", "goodwill"]


def test_rebuilding_totals_from_the_ledger_changes_nothing():
    ac, _ = _admin()
    c, u = _client("metered")
    res = usage.reserve(u, "chat", 10)
    usage.record(res, provider="groq", model="flow-test", input_tokens=1500, output_tokens=300)
    usage.settle(res)
    before = c.get("/api/usage/current").json()
    by_model = c.get("/api/usage/by-model").json()
    assert before["used"] > 0 and any(m.get("model") == "flow-test" for m in by_model.get("models", []))
    assert ac.post("/api/admin/billing/rebuild-totals").json()["periods"] >= 1
    after = c.get("/api/usage/current").json()
    assert {k: after[k] for k in ("used", "percentage")} == {k: before[k] for k in ("used", "percentage")}


def _due_charge(user_id, sub_id, amount_minor=620):
    with transaction() as db:
        return db.execute("""INSERT INTO charges(user_id, subscription_id, kind, period_start, period_end, tokens,
                             amount_minor, currency, status, created, updated) VALUES (?,?,?,?,?,?,?,?,?,?,?)
                             RETURNING id""", (user_id, sub_id, "overage", f"2026-0{uuid.uuid4().int % 9 + 1}-01",
                                               "2026-12-01", 0, amount_minor, "INR", "due", "t", "t")).fetchone()[0]


def test_charges_are_collected_once_through_the_admin_api():
    ac, _ = _admin()
    _, u, sub, _ = _paid()
    cid = _due_charge(u["id"], sub["id"])
    assert ac.post(f"/api/admin/billing/charges/{cid}/collect").status_code == 409       # overage switched off
    ac.put("/api/admin/billing/settings", json={"overage_enabled": True})
    ch = ac.post(f"/api/admin/billing/charges/{cid}/collect").json()["charge"]
    assert ch["status"] == "billed" and ch["external_id"].startswith("ao_mock_")
    assert ac.post(f"/api/admin/billing/charges/{cid}/collect").status_code == 409
    assert ac.post("/api/admin/billing/charges/999999/collect").status_code == 404
    assert ac.patch("/api/admin/billing/charges/999999", json={"status": "paid"}).status_code == 404
    assert ac.patch(f"/api/admin/billing/charges/{cid}", json={"status": "refunded"}).status_code == 422
    listed = {c["id"]: c for c in ac.get("/api/admin/billing/payments").json()["charges"]}
    assert listed[cid]["status"] == "billed" and listed[cid]["amount"] == 6.2


def test_a_manually_settled_charge_can_be_marked_and_reopened():
    ac, _ = _admin()
    _, u, sub, _ = _paid()
    cid = _due_charge(u["id"], sub["id"])
    assert ac.patch(f"/api/admin/billing/charges/{cid}", json={"status": "waived"}).json()["charge"]["status"] == "waived"
    assert ac.patch(f"/api/admin/billing/charges/{cid}", json={"status": "due"}).json()["charge"]["status"] == "due"
    audit = ac.get("/api/admin/billing/audit?action=charge_status").json()["entries"]
    assert len([e for e in audit if e["target"] == f"charge {cid}"]) == 2


def test_a_billed_charge_cannot_be_reopened_and_charged_twice(monkeypatch):
    """Fixed 2026-11-23: the server, not only the admin screen, refuses to change a billed charge."""
    from app.services import payments
    sent = []
    monkeypatch.setattr(payments.MockProvider, "add_charge",
                        lambda self, ext, amt, desc, key: sent.append(key) or {"id": f"ao_{len(sent)}"})
    ac, _ = _admin()
    _, u, sub, _ = _paid()
    cid = _due_charge(u["id"], sub["id"])
    ac.put("/api/admin/billing/settings", json={"overage_enabled": True})
    assert ac.post(f"/api/admin/billing/charges/{cid}/collect").status_code == 200
    for status in ("due", "paid", "waived"):
        r = ac.patch(f"/api/admin/billing/charges/{cid}", json={"status": status})
        assert r.status_code == 409 and "already sent" in r.json()["detail"]
    assert ac.post(f"/api/admin/billing/charges/{cid}/collect").status_code == 409
    assert sent == [f"charge-{cid}"]                                     # sent to the provider exactly once
    charge = {c["id"]: c for c in ac.get("/api/admin/billing/payments").json()["charges"]}[cid]
    assert charge["status"] == "billed"
