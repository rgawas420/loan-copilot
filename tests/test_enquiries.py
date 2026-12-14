"""Loan Health enquiries (app/services/enquiries.py, app/api/enquiries.py): the public form, the private status link,
Admin > Enquiries (list, follow-up, notes, replies) and the reply email."""
import uuid

import pytest
from fastapi.testclient import TestClient

import app.main as main
from app.core import ratelimit
from app.core.config import get_settings
from app.services import accounts, enquiries, notify

FORM = {"name": "Asha Rao", "email": "Asha@Example.com", "mobile": "+91 98765 43210", "topic": "rejection",
        "message": "My personal loan was rejected last week and I do not know why.", "company": "",
        "page": "/marketplace/loan-health/why-loans-get-rejected", "consent": True}


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    with enquiries.closing(enquiries._conn()) as c:
        c.executescript("DELETE FROM enquiry_events; DELETE FROM enquiries;")
        c.commit()
    ratelimit._hits.clear()
    monkeypatch.setattr(get_settings(), "public_base_url", "https://9paisa.example")
    notify.clear_outbox()


def _admin():
    c = TestClient(main.app)
    r = c.post("/api/auth/register", json={"email": f"eq-{uuid.uuid4().hex[:8]}@example.com", "name": "Admin One",
                                           "password": "correct-horse", "account_type": "customer"})
    accounts.update_user(r.json()["user"]["id"], -1, role="admin")
    return c


def test_mobile_numbers_are_read_from_common_formats():
    assert enquiries.mobile_of("+91 98765-43210") == "9876543210"
    assert enquiries.mobile_of("09876543210") == "9876543210"
    assert enquiries.mobile_of("12345") is None and enquiries.mobile_of("5876543210") is None


def test_form_saves_an_enquiry_and_the_private_link_shows_only_replies():
    c = TestClient(main.app)
    r = c.post("/api/enquiries", json=FORM)
    assert r.status_code == 200, r.text
    ref, token = r.json()["ref"], r.json()["token"]
    assert ref.startswith("EQ-") and len(token) > 20
    view = c.get(f"/api/enquiries/{token}").json()
    assert view["status"] == "new" and view["topic"] == "My loan was rejected" and view["replies"] == []
    assert c.get("/api/enquiries/not-a-token").status_code == 404

    admin = _admin()
    listed = admin.get("/api/admin/enquiries").json()
    e = listed["enquiries"][0]
    assert listed["counts"]["new"] == 1 and listed["counts"]["open"] == 1
    assert e["email"] == "asha@example.com" and e["mobile"] == "9876543210" and "token" not in e
    admin.post(f"/api/admin/enquiries/{e['id']}/notes", json={"text": "Called, no answer."})
    out = admin.post(f"/api/admin/enquiries/{e['id']}/replies",
                     json={"text": "Your report shows 5 enquiries in 3 months. Wait 3 months before applying again."}).json()
    assert out["status"] == "contacted" and out["delivery"]["email"] == "sent"
    mail = notify.outbox()[-1]
    assert mail["to"] == "asha@example.com" and "Wait 3 months" in mail["text"] and token in mail["text"]
    view = c.get(f"/api/enquiries/{token}").json()
    assert [x["text"][:16] for x in view["replies"]] == ["Your report show"]
    assert "Called" not in str(view)                       # internal notes never reach the visitor


def test_form_checks_fields_consent_and_rate_limit():
    c = TestClient(main.app)
    assert c.post("/api/enquiries", json={**FORM, "consent": False}).status_code == 400
    assert c.post("/api/enquiries", json={**FORM, "mobile": "123"}).status_code == 400
    assert c.post("/api/enquiries", json={**FORM, "topic": "packages"}).status_code == 400
    ratelimit._hits.clear()
    bot = c.post("/api/enquiries", json={**FORM, "website": "http://spam.example"})
    assert bot.status_code == 200 and bot.json()["token"] == ""
    codes = [c.post("/api/enquiries", json=FORM).status_code for _ in range(4)]
    assert codes[:2] == [200, 200] and codes[-1] == 429
    assert enquiries.counts()["all"] == 2


def test_admin_follow_up_status_search_and_access():
    TestClient(main.app).post("/api/enquiries", json={**FORM, "topic": "business", "company": "Rao Traders"})
    assert TestClient(main.app).get("/api/admin/enquiries").status_code in (401, 403)
    admin = _admin()
    e = admin.get("/api/admin/enquiries", params={"q": "rao traders"}).json()["enquiries"][0]
    assert admin.get("/api/admin/enquiries", params={"q": e["ref"]}).json()["enquiries"][0]["id"] == e["id"]
    out = admin.patch(f"/api/admin/enquiries/{e['id']}", json={"status": "follow_up", "follow_up": "2000-01-01"}).json()
    assert out["status"] == "follow_up" and out["follow_up"] == "2000-01-01"
    assert admin.get("/api/admin/enquiries", params={"status": "due"}).json()["counts"]["due"] == 1
    assert admin.patch(f"/api/admin/enquiries/{e['id']}", json={"status": "won"}).status_code == 400
    admin.patch(f"/api/admin/enquiries/{e['id']}", json={"status": "resolved"})
    assert admin.get("/api/admin/enquiries").json()["enquiries"] == []          # "open" hides resolved ones
    kinds = [x["kind"] for x in admin.get(f"/api/admin/enquiries/{e['id']}").json()["events"]]
    assert kinds == ["status", "follow_up", "status"]


def test_reply_is_kept_when_email_is_not_set_up(monkeypatch):
    TestClient(main.app).post("/api/enquiries", json=FORM)
    admin = _admin()
    e = admin.get("/api/admin/enquiries").json()["enquiries"][0]

    def refuse(*a, **k):
        raise notify.NotifyError("Email sending is not set up yet.")
    monkeypatch.setattr(notify, "send_email", refuse)
    out = admin.post(f"/api/admin/enquiries/{e['id']}/replies", json={"text": "We will call you today."}).json()
    assert out["delivery"]["email"].startswith("failed") and out["events"][-2]["kind"] == "reply" and out["events"][-2]["emailed"] == 0


def _signed_in(account_type):
    c = TestClient(main.app)
    r = c.post("/api/auth/register", json={"email": f"{account_type}-{uuid.uuid4().hex[:8]}@example.com", "name": "Ravi Agent",
                                           "password": "correct-horse", "account_type": account_type})
    return c, r.json()["user"]


def test_general_reply_goes_by_email_and_whatsapp(monkeypatch):
    monkeypatch.setattr(get_settings(), "notify_whatsapp_provider", "mock")
    c, _ = _signed_in("customer")                      # a signed-in User is a general enquirer
    assert c.get("/api/enquiries/me").json()["kind"] == "general"
    token = c.post("/api/enquiries", json=FORM).json()["token"]
    admin = _admin()
    e = admin.get("/api/admin/enquiries", params={"kind": "general"}).json()["enquiries"][0]
    assert e["kind"] == "general"
    out = admin.post(f"/api/admin/enquiries/{e['id']}/replies", json={"text": "Wait three months,\nthen apply once."}).json()
    d = out["delivery"]
    assert d["email"] == "sent" and d["whatsapp"] == "sent" and "support" not in d and out["email"] == "asha@example.com"
    wa = [m for m in notify.outbox() if m["channel"] == "whatsapp"][-1]
    assert wa["to"] == "9876543210" and "three months" in wa["text"]
    off = admin.post(f"/api/admin/enquiries/{e['id']}/replies", json={"text": "Only on the link.", "send_email": False,
                                                                      "send_whatsapp": False}).json()
    assert off["delivery"] == {"email": "off", "whatsapp": "off"}
    assert len(c.get(f"/api/enquiries/{token}").json()["replies"]) == 2


def test_whatsapp_without_a_provider_is_sent_by_hand(monkeypatch):
    monkeypatch.setattr(get_settings(), "notify_whatsapp_provider", "link")
    TestClient(main.app).post("/api/enquiries", json=FORM)
    admin = _admin()
    e = admin.get("/api/admin/enquiries").json()["enquiries"][0]
    assert admin.post(f"/api/admin/enquiries/{e['id']}/replies", json={"text": "Call us."}).json()["delivery"]["whatsapp"] == "manual"
    assert notify._wa_param("a\n\nb    c", 10) == {"type": "text", "text": "a b c"}


def test_channel_partner_enquiry_is_answered_in_help_and_support():
    from app.services import support
    c, partner = _signed_in("partner")
    assert c.get("/api/enquiries/me").json()["kind"] == "partner"
    form = {"topic": "rejection", "message": "Client's home loan was rejected by two banks last month.",
            "client_name": "Meena Shah", "loan_amount": "45,00,000", "consent": True,
            "name": "Someone Else", "email": "spoof@example.com", "mobile": "9999999999"}
    assert c.post("/api/enquiries", json={**form, "client_name": ""}).status_code == 400
    r = c.post("/api/enquiries", json=form)
    assert r.status_code == 200 and r.json()["kind"] == "partner"
    admin = _admin()
    listed = admin.get("/api/admin/enquiries", params={"kind": "partner"}).json()
    e = listed["enquiries"][0]
    assert listed["counts"]["open_partner"] == 1
    assert (e["email"], e["client_name"], e["loan_amount"]) == (partner["email"], "Meena Shah", 4500000)   # the account, not the form
    out = admin.post(f"/api/admin/enquiries/{e['id']}/replies", json={"text": "Share the rejection letters, please."}).json()
    assert out["delivery"] == {"support": "sent"} and out["support_id"]
    admin.post(f"/api/admin/enquiries/{e['id']}/replies", json={"text": "Thanks, checking now."})
    inbox = support.list_for_user(partner["id"])
    assert len(inbox) == 1 and "Meena Shah" in inbox[0]["subject"]
    assert TestClient(main.app).get("/api/enquiries/me").json()["kind"] == "general"     # signed out: general
