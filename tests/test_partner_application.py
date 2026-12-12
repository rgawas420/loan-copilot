"""Channel Partner approval, stage 4 (CHANNEL_PARTNER_APPROVAL_PROMPT.md): the applicant's side. The status page and
what it allows in each status, correcting details, sending again after changes, applying again 30 days after a
rejection, a General User applying, setting one's own mobile, the deactivated message, and the /auth/me bits the
notices use."""
import uuid
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app
from app.services import accounts, notify
from app.services import partner_review as pr
from app.services.db import iso, transaction

PASSWORD = "correct-horse"
DETAILS = {"pin": "411001", "city": "Pune City", "state": "Maharashtra", "firm_name": "Shree Finserv"}
ADMIN = {"id": None, "name": "Asha Admin"}


def _email(tag="pa"):
    return f"{tag}-{uuid.uuid4().hex[:8]}@example.com"


def _mobile():
    return f"9{uuid.uuid4().int % 10**9:09d}"


@pytest.fixture(autouse=True)
def approval_on(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "account_types", "on")
    monkeypatch.setattr(s, "partner_approval", "on")
    notify.clear_outbox()
    accounts.register(_email("first"), "First", PASSWORD, "customer")   # never the first-account admin


@pytest.fixture
def admin():
    u = accounts.register(_email("admin"), "Asha Admin", PASSWORD, "partner")
    return accounts.update_user(u["id"], -1, role="admin")


def _signup(kind="partner", **more):
    c = TestClient(app)
    extra = DETAILS if kind == "partner" else {}
    r = c.post("/api/auth/register", json={"email": _email(), "name": "Prakash Agent", "password": PASSWORD,
                                           "account_type": kind, "mobile": _mobile(), **extra, **more})
    assert r.status_code == 200, r.text
    return c, r.json()["user"]


def _backdate_rejection(user_id, days):
    with transaction() as c:
        ts = c.execute("SELECT id, ts FROM account_reviews WHERE user_id=? AND to_status='rejected' ORDER BY id DESC",
                       (user_id,)).fetchone()
        c.execute("UPDATE account_reviews SET ts=? WHERE id=?",
                  (iso(datetime.fromisoformat(ts["ts"]) - timedelta(days=days)), ts["id"]))


# ------------------------------------------------------------------ status page
def test_a_new_applicant_sees_pending_with_their_details_and_may_edit():
    c, u = _signup()
    v = c.get("/api/partner/application").json()
    assert v["status"] == "pending" and v["status_label"]
    assert v["email"] == u["email"] and v["mobile"] == u["mobile"]
    assert v["details"]["pin"] == "411001" and v["details"]["firm_name"] == "Shree Finserv"
    assert v["can_edit"] and not v["can_resubmit"] and not v["can_reapply"] and v["note"] is None


def test_an_applicant_corrects_details_while_waiting():
    c, u = _signup()
    r = c.put("/api/partner/application", json={**DETAILS, "firm_name": "Shree Finserv LLP", "mobile": u["mobile"]})
    assert r.status_code == 200, r.text
    assert r.json()["details"]["firm_name"] == "Shree Finserv LLP"
    bad = c.put("/api/partner/application", json={**DETAILS, "pin": "12"})
    assert bad.status_code == 422
    assert pr.profile(u["id"])["firm_name"] == "Shree Finserv LLP"          # a refused edit changes nothing


def test_an_edit_cannot_take_another_accounts_mobile():
    _, other = _signup()
    c, u = _signup()
    r = c.put("/api/partner/application", json={**DETAILS, "mobile": other["mobile"]})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "bad_mobile"
    assert accounts.get_user(u["id"])["mobile"] == u["mobile"]


def test_changes_requested_shows_the_message_then_sending_again_returns_to_the_queue(admin):
    c, u = _signup()
    pr.decide(u["id"], "changes_requested", admin, "Add your firm's GST number in the firm name.")
    v = c.get("/api/partner/application").json()
    assert v["status"] == "changes_requested" and "GST" in v["note"] and v["can_edit"] and v["can_resubmit"]
    assert c.put("/api/partner/application", json={**DETAILS, "firm_name": "Shree Finserv 27ABCDE1234F1Z5"}).status_code == 200
    r = c.post("/api/partner/application/submit")
    assert r.status_code == 200 and r.json()["status"] == "pending"
    assert [h["to"] for h in pr.history(u["id"])] == ["pending", "changes_requested", "pending"]
    assert any(q["user_id"] == u["id"] for q in pr.queue("pending"))
    assert c.post("/api/partner/application/submit").status_code == 409          # already waiting


def test_a_rejected_applicant_sees_the_reason_and_waits_30_days(admin):
    c, u = _signup()
    pr.decide(u["id"], "rejected", admin, "We could not verify your firm.")
    v = c.get("/api/partner/application").json()
    assert v["status"] == "rejected" and "verify" in v["note"]
    assert v["reapply_on"] and not v["can_reapply"] and not v["can_edit"]
    r = c.post("/api/partner/application/submit")
    assert r.status_code == 409 and v["reapply_on"][:10] in r.json()["detail"]["message"]
    assert c.put("/api/partner/application", json=DETAILS).status_code == 409


def test_after_30_days_a_rejected_applicant_may_apply_again(admin):
    c, u = _signup()
    pr.decide(u["id"], "rejected", admin, "We could not verify your firm.")
    _backdate_rejection(u["id"], pr.REAPPLY_DAYS + 1)
    v = c.get("/api/partner/application").json()
    assert v["can_reapply"] and v["can_edit"] and v["can_resubmit"]
    assert c.put("/api/partner/application", json={**DETAILS, "firm_name": "Shree Finserv Pvt Ltd"}).status_code == 200
    assert c.post("/api/partner/application/submit").json()["status"] == "pending"


def test_an_approved_partner_leaves_the_status_page_and_me_carries_the_approval_time(admin):
    c, u = _signup()
    me = c.get("/api/auth/me").json()
    assert "approved_at" not in me and me["partner_apply"] is False
    pr.decide(u["id"], "approved", admin)
    me = c.get("/api/auth/me").json()
    assert me["kind"] == "partner" and me["approved_at"] == pr.approved_at(u["id"])
    assert c.get("/api/partner/application").status_code == 403                 # the page is for applicants only


def test_a_legacy_partner_has_no_approval_notice():
    u = accounts.register(_email("old"), "Old Partner", PASSWORD, "partner")
    with transaction() as c:
        c.execute("UPDATE users SET review_status=NULL WHERE id=?", (u["id"],))
    c = TestClient(app)
    c.post("/api/auth/login", json={"email": u["email"], "password": PASSWORD})
    me = c.get("/api/auth/me").json()
    assert me["kind"] == "partner" and "approved_at" not in me


# ------------------------------------------------------------------ a General User applies
def test_a_general_user_applies_and_becomes_a_pending_partner():
    c, u = _signup("customer")
    assert c.get("/api/auth/me").json()["partner_apply"] is True
    r = c.post("/api/partner/apply", json=DETAILS)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "pending"
    me = c.get("/api/auth/me").json()
    assert me["kind"] == "partner_pending" and me["partner_apply"] is False
    row = next(q for q in pr.queue("pending") if q["user_id"] == u["id"])
    assert row["applied"] == pr.history(u["id"])[-1]["ts"]               # the wait counts from the application
    assert c.post("/api/partner/apply", json=DETAILS).status_code == 409       # not a General User any more


def test_a_general_user_application_with_a_bad_pin_changes_nothing():
    c, u = _signup("customer")
    r = c.post("/api/partner/apply", json={**DETAILS, "pin": "abc"})
    assert r.status_code == 422
    got = accounts.get_user(u["id"])
    assert got["account_type"] == "customer" and got.get("review_status") is None


def test_applying_is_closed_when_approval_is_off(monkeypatch):
    c, _ = _signup("customer")
    monkeypatch.setattr(get_settings(), "partner_approval", "off")
    assert c.get("/api/auth/me").json()["partner_apply"] is False
    assert c.post("/api/partner/apply", json=DETAILS).status_code == 404


# ------------------------------------------------------------------ own mobile, deactivated
def test_an_account_without_a_mobile_adds_one_once_and_never_clears_it():
    u = accounts.register(_email("nomob"), "No Mobile", PASSWORD, "customer")
    assert not u.get("mobile")
    c = TestClient(app)
    c.post("/api/auth/login", json={"email": u["email"], "password": PASSWORD})
    assert c.put("/api/account/mobile", json={"mobile": ""}).status_code == 422
    assert c.put("/api/account/mobile", json={"mobile": "12345"}).status_code == 422
    m = _mobile()
    r = c.put("/api/account/mobile", json={"mobile": "+91 " + m})
    assert r.status_code == 200 and r.json()["user"]["mobile"] == m
    _, other = _signup("customer")
    assert c.put("/api/account/mobile", json={"mobile": other["mobile"]}).status_code == 422


def test_a_deactivated_account_is_told_to_contact_the_team(admin):
    _, u = _signup()
    pr.set_active(u["id"], False, admin, "Duplicate account")
    r = TestClient(app).post("/api/auth/login", json={"email": u["email"], "password": PASSWORD})
    assert r.status_code in (401, 403) and "Contact the 9paisa team" in r.text


# ------------------------------------------------------------------ decision D11: rejected applicants expire
def test_the_status_page_says_when_a_rejected_account_is_deleted(admin):
    c, u = _signup()
    pr.decide(u["id"], "rejected", admin, "We could not verify your firm.")
    v = c.get("/api/partner/application").json()
    assert v["expires_on"] and v["expires_on"] > v["reapply_on"] and v["back_to_general_user"] is False


def test_a_rejected_applicant_is_deleted_after_90_days_and_the_record_stays(admin):
    _, old = _signup()
    _, recent = _signup()
    for u in (old, recent):
        pr.decide(u["id"], "rejected", admin, "We could not verify your firm.")
    _backdate_rejection(old["id"], pr.get_settings().partner_retention_days + 1)
    _backdate_rejection(recent["id"], pr.get_settings().partner_retention_days - 1)
    done = pr.sweep()
    assert done["deleted"] >= 1
    assert accounts.get_user(old["id"]) is None and pr.profile(old["id"]) is None
    hist = pr.history(old["id"])
    assert [h["to"] for h in hist] == ["pending", "rejected"] and all(h["note"] is None for h in hist)
    assert accounts.get_user(recent["id"]) is not None                    # not yet 90 days
    pr.sweep()
    assert accounts.get_user(recent["id"]) is not None                    # running again changes nothing


def test_an_applicant_who_applied_again_is_never_swept(admin):
    c, u = _signup()
    pr.decide(u["id"], "rejected", admin, "We could not verify your firm.")
    _backdate_rejection(u["id"], pr.REAPPLY_DAYS + 1)
    assert c.post("/api/partner/application/submit").status_code == 200
    _backdate_rejection(u["id"], 365)
    pr.sweep()
    assert accounts.get_user(u["id"])["review_status"] == "pending"


def test_a_general_user_who_applied_and_was_rejected_becomes_a_general_user_again(admin):
    c, u = _signup("customer")
    assert c.post("/api/partner/apply", json=DETAILS).status_code == 200
    pr.decide(u["id"], "rejected", admin, "Not a DSA.")
    assert c.get("/api/partner/application").json()["back_to_general_user"] is True
    _backdate_rejection(u["id"], pr.get_settings().partner_retention_days + 1)
    pr.sweep()
    got = accounts.get_user(u["id"])
    assert got is not None and got["account_type"] == "customer" and got.get("review_status") is None
    assert pr.profile(u["id"]) is None
    me = c.get("/api/auth/me").json()                                     # still signed in, General User again
    assert me["kind"] == "customer" and me["partner_apply"] is True


def test_approved_and_waiting_applicants_are_never_swept(admin):
    _, ok = _signup()
    _, waiting = _signup()
    pr.decide(ok["id"], "approved", admin)
    with transaction() as c:
        c.execute("UPDATE account_reviews SET ts='2020-01-01T00:00:00+00:00' WHERE user_id IN (?,?)", (ok["id"], waiting["id"]))
    pr.sweep()
    assert accounts.get_user(ok["id"]) and accounts.get_user(waiting["id"])
