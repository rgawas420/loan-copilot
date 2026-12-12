"""Channel Partner approval, stage 3 (CHANNEL_PARTNER_APPROVAL_PROMPT.md): the admin review. The queue (contacts
masked), the decisions and who may make them, the history and activity log, the email, and deactivating an
account; and that each decision applies on the applicant's very next request."""
import uuid

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app
from app.services import accounts, admin_push, notify
from app.services import partner_review as pr

PASSWORD = "correct-horse"
DETAILS = {"pin": "411001", "city": "Pune City", "state": "Maharashtra", "firm_name": "Shree Finserv"}


def _email(tag="pr"):
    return f"{tag}-{uuid.uuid4().hex[:8]}@example.com"


def _mobile():
    return f"9{uuid.uuid4().int % 10**9:09d}"


@pytest.fixture(autouse=True)
def approval_on(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "account_types", "on")
    monkeypatch.setattr(s, "partner_approval", "on")
    monkeypatch.setattr(s, "public_base_url", "https://9paisa.example")
    notify.clear_outbox()
    accounts.register(_email("first"), "First", PASSWORD, "customer")   # never the first-account admin


def _staff(role="admin"):
    u = accounts.register(_email(role), "Asha " + role, PASSWORD, "partner")
    accounts.update_user(u["id"], -1, role=role)
    c = TestClient(app)
    assert c.post("/api/auth/login", json={"email": u["email"], "password": PASSWORD}).status_code == 200
    return c, u


def _applicant(name="Prakash Agent", **more):
    c = TestClient(app)
    r = c.post("/api/auth/register", json={"email": _email(), "name": name, "password": PASSWORD,
                                           "account_type": "partner", "mobile": _mobile(), **DETAILS, **more})
    assert r.status_code == 200, r.text
    return c, r.json()["user"]


# ------------------------------------------------------------------ queue
def test_a_sign_up_starts_the_history_and_alerts_the_admins(monkeypatch):
    alerts = []
    monkeypatch.setattr(admin_push, "notify", lambda *a: alerts.append(a))
    _, u = _applicant("Alert Me")
    assert [(h["to"], h["by"]) for h in pr.history(u["id"])] == [("pending", "Applicant")]
    assert alerts and alerts[0][0] == "Channel Partner application" and "Alert Me" in alerts[0][1]
    assert alerts[0][2] == "/#/admin/partners"


def test_the_queue_masks_contacts_finds_by_firm_or_mobile_and_counts():
    admin, _ = _staff()
    firm = f"Firm {uuid.uuid4().hex[:6]}"
    _, u = _applicant(firm_name=firm)
    r = admin.get("/api/admin/partners", params={"status": "pending", "q": firm.lower()}).json()
    [row] = r["applications"]
    assert row["user_id"] == u["id"] and row["mobile"] == f"{u['mobile'][:2]}xxxxx{u['mobile'][-3:]}"
    assert row["email"].startswith(u["email"][0] + "***@") and row["status_label"] == "Under review"
    assert row["waiting_days"] == 0 and row["firm_name"] == firm and r["can_decide"] is True
    by_mobile = admin.get("/api/admin/partners", params={"status": "", "q": u["mobile"][-6:]}).json()["applications"]
    assert u["id"] in [x["user_id"] for x in by_mobile]
    assert r["counts"]["pending"] >= 1


def test_an_existing_partner_is_never_in_the_queue():
    admin, _ = _staff()
    old = accounts.register(_email("old"), "Old Partner", PASSWORD, "partner")       # approved (no review)
    every = admin.get("/api/admin/partners", params={"status": ""}).json()["applications"]
    assert old["id"] not in [x["user_id"] for x in every]


def test_an_admin_sees_the_details_in_full():
    admin, _ = _staff()
    _, u = _applicant(referred_by="Anil HDFC")
    d = admin.get(f"/api/admin/partners/{u['id']}").json()
    a = d["application"]
    assert a["mobile"] == u["mobile"] and a["email"] == u["email"] and a["pin"] == "411001"
    assert a["referred_by"] == "Anil HDFC" and a["email_verified"] is False and d["can_decide"] is True


# ------------------------------------------------------------------ who may do what
def test_a_support_manager_looks_masked_and_never_decides():
    sm, _ = _staff("support_manager")
    _, u = _applicant()
    d = sm.get(f"/api/admin/partners/{u['id']}").json()
    assert d["can_decide"] is False and "xxxxx" in d["application"]["mobile"] and "***@" in d["application"]["email"]
    assert sm.post(f"/api/admin/partners/{u['id']}/decision", json={"status": "approved"}).status_code == 403
    assert sm.post(f"/api/admin/partners/{u['id']}/active", json={"active": False}).status_code == 403
    assert accounts.get_user(u["id"])["review_status"] == "pending"


def test_partners_and_general_users_get_nothing_here():
    applicant, u = _applicant()
    for c in (applicant, TestClient(app)):
        assert c.get("/api/admin/partners").status_code in (401, 403)
        assert c.post(f"/api/admin/partners/{u['id']}/decision", json={"status": "approved"}).status_code in (401, 403)


def test_only_a_channel_partner_can_be_decided():
    admin, boss = _staff()
    cust = accounts.register(_email("c"), "Cust", PASSWORD, "customer")
    for uid in (cust["id"], boss["id"], 999_999):
        r = admin.post(f"/api/admin/partners/{uid}/decision", json={"status": "approved"})
        assert r.status_code == 404


# ------------------------------------------------------------------ decisions
def test_approving_opens_partner_features_on_the_next_request_and_emails_them():
    admin, boss = _staff()
    applicant, u = _applicant("Approve Me")
    assert applicant.get("/api/auth/me").json()["kind"] == "partner_pending"
    r = admin.post(f"/api/admin/partners/{u['id']}/decision", json={"status": "approved"})
    assert r.status_code == 200 and r.json()["notified"] == {"email": "sent"}
    me = applicant.get("/api/auth/me").json()                          # the same session, next request
    assert me["kind"] == "partner" and "rm_contacts" in me["features"] and "billing" in me["features"]
    [mail] = [m for m in notify.outbox() if m["to"] == u["email"]]
    assert mail["template"] == "partner_approved" and "https://9paisa.example/" in mail["text"]
    assert [h["to"] for h in pr.history(u["id"])] == ["pending", "approved"]
    assert pr.history(u["id"])[-1]["by"] == boss["name"]
    log = admin.get("/api/admin/activity", params={"user_id": boss["id"]}).json()["activity"]
    assert any(x["action"] == "partner_application_approved" for x in log)


@pytest.mark.parametrize("to", ["changes_requested", "rejected"])
def test_asking_for_changes_or_rejecting_needs_words_the_applicant_sees(to):
    admin, _ = _staff()
    applicant, u = _applicant()
    r = admin.post(f"/api/admin/partners/{u['id']}/decision", json={"status": to, "note": "   "})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "reason_needed"
    words = "Add your DSA code." if to == "changes_requested" else "We could not verify the firm."
    r = admin.post(f"/api/admin/partners/{u['id']}/decision", json={"status": to, "note": words})
    assert r.status_code == 200 and r.json()["application"]["note"] == words
    assert pr.latest_note(u["id"]) == words
    assert applicant.get("/api/auth/me").json()["kind"] == "partner_pending"     # still no partner feature
    mail = [m for m in notify.outbox() if m["to"] == u["email"]][-1]
    assert words in mail["text"]


def test_moves_that_make_no_sense_are_refused():
    admin, _ = _staff()
    _, u = _applicant()
    admin.post(f"/api/admin/partners/{u['id']}/decision", json={"status": "rejected", "note": "No."})
    r = admin.post(f"/api/admin/partners/{u['id']}/decision", json={"status": "approved"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "bad_move"


def test_withdrawing_an_approval_closes_partner_features_again():
    admin, _ = _staff()
    applicant, u = _applicant()
    admin.post(f"/api/admin/partners/{u['id']}/decision", json={"status": "approved"})
    assert applicant.get("/api/auth/me").json()["kind"] == "partner"
    admin.post(f"/api/admin/partners/{u['id']}/decision", json={"status": "rejected", "note": "Misuse reported."})
    assert applicant.get("/api/auth/me").json()["kind"] == "partner_pending"
    assert applicant.get("/api/usage/history").status_code in (403, 404)


def test_a_failed_email_never_undoes_the_decision(monkeypatch):
    admin, _ = _staff()
    _, u = _applicant()

    def fail(*a, **k):
        raise notify.NotifyError("Email sending is not set up yet.")
    monkeypatch.setattr(notify, "send_email", fail)
    r = admin.post(f"/api/admin/partners/{u['id']}/decision", json={"status": "approved"})
    assert r.status_code == 200 and r.json()["notified"] == {"email": "Email sending is not set up yet."}
    assert accounts.get_user(u["id"])["review_status"] == "approved"


# ------------------------------------------------------------------ deactivate
def test_deactivating_signs_them_out_everywhere_and_reactivating_lets_them_back():
    admin, _ = _staff()
    applicant, u = _applicant()
    admin.post(f"/api/admin/partners/{u['id']}/decision", json={"status": "approved"})
    r = admin.post(f"/api/admin/partners/{u['id']}/active", json={"active": False})
    assert r.status_code == 200 and r.json()["application"]["active"] is False
    assert applicant.get("/api/auth/me").status_code == 401
    login = {"email": u["email"], "password": PASSWORD}
    assert TestClient(app).post("/api/auth/login", json=login).status_code == 401
    assert admin.post(f"/api/admin/partners/{u['id']}/active", json={"active": False}).status_code == 409
    admin.post(f"/api/admin/partners/{u['id']}/active", json={"active": True})
    assert TestClient(app).post("/api/auth/login", json=login).status_code == 200
    assert [h["to"] for h in pr.history(u["id"])][-2:] == ["deactivated", "reactivated"]


def test_deleting_the_account_keeps_the_decisions_without_their_notes():
    admin, _ = _staff()
    _, u = _applicant()
    admin.post(f"/api/admin/partners/{u['id']}/decision", json={"status": "rejected", "note": "Name mismatch."})
    accounts.delete_user(u["id"], -1)
    steps = pr.history(u["id"])
    assert [h["to"] for h in steps] == ["pending", "rejected"] and all(h["note"] is None for h in steps)
