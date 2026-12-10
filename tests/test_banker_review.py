"""Banking Partner, stage 4 (BANKING_PARTNER_PROMPT.md): Admin > Banking Partners. The queue, one application with its
history, duplicates and work email hint, the decisions and the messages they send, Support Managers view-only,
the policy file, the admin alert, and adding the policy to the Knowledge Base only on the admin's action."""
import logging
import uuid

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import accounts, notify
from app.services import banker_applications as ba
from tests.test_banker_registration import PDF, PRO, _contacts, _filled, on  # noqa: F401  (on: a fixture)

APPROVED = {"application_status", "banker_portal", "support", "tools_calculators", "tools_knowledge"}


def _staff(role):
    c = TestClient(app)
    r = c.post("/api/auth/register", json={"email": f"{role}-{uuid.uuid4().hex[:6]}@example.com", "name": role.title(),
                                           "password": "correct-horse", "account_type": "partner"})
    u = accounts.update_user(r.json()["user"]["id"], -1, role=role) if role != "user" else r.json()["user"]
    return c, u


def _submitted(**contacts):
    body = _contacts(**{"work_email": "bina@hdfcbank.com", **contacts})
    c, body = _filled(body)
    a = c.post("/api/banker/submit", json={"authorised": True}).json()["application"]
    notify.clear_outbox()
    return c, body, a


# ------------------------------------------------------------------ who sees what
def test_off_hides_the_review(on, monkeypatch):
    admin, _ = _staff("admin")
    monkeypatch.setattr(on, "banking_partner", "off")
    assert admin.get("/api/admin/bankers").status_code == 404


def test_the_queue_pending_first_with_contacts_masked(on):
    _, body, a = _submitted()
    admin, _ = _staff("admin")
    v = admin.get("/api/admin/bankers").json()
    assert v["can_decide"] and v["counts"]["pending"] >= 1
    row = next(x for x in v["applications"] if x["id"] == a["id"])
    assert row["mobile"] == ba.mask_mobile(body["mobile"]) and body["mobile"] not in str(v)
    assert row["personal_email"] == ba.mask_email(body["personal_email"]) and body["personal_email"] not in str(v)
    assert row["lender"] == "HDFC Bank" and row["days_waiting"] == 0 and row["products"] == ["Home Loan", "LAP"]
    assert all(x["status"] == "pending" for x in v["applications"])
    every = admin.get("/api/admin/bankers?status=").json()["applications"]
    assert all(x["status"] != "draft" for x in every)                      # drafts are the applicants' own
    assert admin.get("/api/admin/bankers?status=bogus").status_code == 422


def test_ordinary_accounts_and_bankers_cannot_look(on):
    banker, _, a = _submitted()
    partner, _ = _staff("user")
    for c in (partner, banker):
        assert c.get("/api/admin/bankers").status_code == 403
        assert c.get(f"/api/admin/bankers/{a['id']}").status_code == 403
        assert c.post(f"/api/admin/bankers/{a['id']}/decision", json={"status": "approved"}).status_code == 403


def test_support_managers_view_masked_and_never_decide(on):
    _, body, a = _submitted()
    sm, _ = _staff("support_manager")
    v = sm.get("/api/admin/bankers").json()
    assert v["can_decide"] is False and any(x["id"] == a["id"] for x in v["applications"])
    d = sm.get(f"/api/admin/bankers/{a['id']}").json()
    assert d["can_decide"] is False and d["work_email"] is None
    assert body["mobile"] not in str(d) and body["personal_email"] not in str(d)
    assert d["application"]["work_email"] == "b***@hdfcbank.com" and d["application"]["file_sha256"] is None
    assert d["application"]["branch"] == "Fort branch"
    assert sm.get(f"/api/admin/bankers/{a['id']}/file").status_code == 403          # the file: admins only
    assert sm.post(f"/api/admin/bankers/{a['id']}/decision", json={"status": "approved"}).status_code == 403
    assert sm.post(f"/api/admin/bankers/{a['id']}/kb", json={}).status_code == 403


def test_a_draft_is_not_in_review(on):
    c = TestClient(app)
    draft = c.post("/api/banker/start", json={}).json()["application"]
    admin, _ = _staff("admin")
    assert admin.get(f"/api/admin/bankers/{draft['id']}").status_code == 404
    assert admin.get(f"/api/admin/bankers/{draft['id']}/file").status_code == 404
    assert admin.get("/api/admin/bankers/nope").status_code == 404


# ------------------------------------------------------------------ one application
def test_detail_has_everything_history_and_the_policy_file(on):
    _, body, a = _submitted()
    admin, me = _staff("admin")
    d = admin.get(f"/api/admin/bankers/{a['id']}").json()
    assert d["can_decide"] and d["application"]["mobile"] == body["mobile"]
    assert d["application"]["personal_email"] == body["personal_email"]
    assert d["application"]["benefits"].startswith("Up to 80% LTV")
    assert [(h["from_status"], h["to_status"]) for h in d["history"]] == [("draft", "pending")]
    r = admin.get(f"/api/admin/bankers/{a['id']}/file")
    assert r.status_code == 200 and r.content == PDF and r.headers["cache-control"] == "no-store"
    acts = [(x["action"], x["detail"]) for x in accounts.recent_activity(20, user_id=me["id"])]
    assert ("banker_policy_opened", f"application={a['id']}") in acts


def test_the_work_email_domain_is_shown_against_the_bank(on, monkeypatch):
    from app.rag import sources
    monkeypatch.setattr(sources, "lender_domains", lambda: {"HDFC Bank": ["hdfcbank.com", "hdfc.bank.in"]})
    _, _, a = _submitted()
    admin, _ = _staff("admin")
    w = admin.get(f"/api/admin/bankers/{a['id']}").json()["work_email"]
    assert w == {"given": True, "domain": "hdfcbank.com", "known": ["hdfc.bank.in", "hdfcbank.com"], "matches": True}
    _, _, b = _submitted(work_email="bina@gmail.com")
    w = admin.get(f"/api/admin/bankers/{b['id']}").json()["work_email"]
    assert w["matches"] is False and w["domain"] == "gmail.com"
    _, _, c = _submitted(work_email="")
    assert admin.get(f"/api/admin/bankers/{c['id']}").json()["work_email"] == {"given": False}


def test_duplicates_are_shown(on):
    name = f"Dup Person {uuid.uuid4().hex[:6]}"          # other tests' applicants share the helper's name and branch
    first, body, a = _submitted(full_name=name)
    admin, _ = _staff("admin")
    admin.post(f"/api/admin/bankers/{a['id']}/decision", json={"status": "rejected", "note": "Not verifiable."})
    _, _, b = _submitted(full_name=name)         # same name, bank and branch, other contacts
    dup = admin.get(f"/api/admin/bankers/{b['id']}").json()["duplicates"]
    assert [x["kind"] for x in dup] == ["person"] and dup[0]["application_id"] == a["id"]
    assert "rejected" in dup[0]["text"]
    # the rejected applicant's mobile is free again (not a live application) and shows as a duplicate
    _, _, c = _submitted(mobile=body["mobile"], full_name="Someone Else")
    kinds = {x["kind"] for x in admin.get(f"/api/admin/bankers/{c['id']}").json()["duplicates"]}
    assert "mobile" in kinds


# ------------------------------------------------------------------ decisions
def test_a_reason_is_needed_to_reject_or_ask_for_changes(on):
    _, _, a = _submitted()
    admin, _ = _staff("admin")
    for status in ("rejected", "changes_requested"):
        r = admin.post(f"/api/admin/bankers/{a['id']}/decision", json={"status": status, "note": "  "})
        assert r.status_code == 422 and r.json()["detail"]["code"] == "reason_needed"
    assert admin.post(f"/api/admin/bankers/{a['id']}/decision", json={"status": "pending"}).status_code == 422
    assert notify.outbox() == []


def test_changes_requested_tells_the_banker_with_the_reason_by_email_only(on, caplog):
    banker, body, a = _submitted()
    admin, me = _staff("admin")
    caplog.set_level(logging.DEBUG)
    r = admin.post(f"/api/admin/bankers/{a['id']}/decision",
                   json={"status": "changes_requested", "note": "Please upload the 2026 policy."}).json()
    assert r["application"]["status"] == "changes_requested" and r["notified"] == {"email": "sent", "sms": "sent"}
    sent = {m["channel"]: m for m in notify.outbox()}
    assert sent["email"]["to"] == body["personal_email"] and "Please upload the 2026 policy." in sent["email"]["text"]
    assert sent["sms"]["to"] == body["mobile"] and "2026 policy" not in sent["sms"]["text"]   # DLT: fixed text
    assert "hdfcbank.com" not in str(notify.outbox())                       # never sent to the work email
    assert banker.get("/api/banker/application").json()["application"]["reason"] == "Please upload the 2026 policy."
    acts = [x["action"] for x in accounts.recent_activity(20, user_id=me["id"])]
    assert "banker_application_changes_requested" in acts
    for secret in (body["mobile"], body["personal_email"], "Please upload"):
        assert secret not in caplog.text


def test_approve_opens_the_account_and_sends_the_sign_in_link(on, monkeypatch):
    monkeypatch.setattr(on, "public_base_url", "https://9paisa.example/")
    banker, body, a = _submitted()
    admin, me = _staff("admin")
    assert banker.get("/api/auth/me").json()["features"] == ["application_status"]
    r = admin.post(f"/api/admin/bankers/{a['id']}/decision", json={"status": "approved"}).json()
    assert r["application"]["status"] == "approved" and r["application"]["reviewed_at"]
    assert set(banker.get("/api/auth/me").json()["features"]) == APPROVED
    email = next(m for m in notify.outbox() if m["channel"] == "email")
    assert email["subject"] == "Your 9paisa Banking Partner account is approved"
    assert "Sign in: https://9paisa.example/" in email["text"] and "Dear Bina Banker" in email["text"]
    moves = [(h["from_status"], h["to_status"], h["actor_id"]) for h in ba.history(a["id"])]
    assert moves[-1] == ("pending", "approved", me["id"])
    # an approval can be withdrawn (rejected, with a reason); the account goes back to the application only
    r = admin.post(f"/api/admin/bankers/{a['id']}/decision", json={"status": "rejected", "note": "Left the bank."})
    assert r.status_code == 200 and banker.get("/api/auth/me").json()["features"] == ["application_status"]
    assert banker.get("/api/banker/application").json()["application"]["reason"] == "Left the bank."
    assert admin.post(f"/api/admin/bankers/{a['id']}/decision", json={"status": "approved"}).status_code == 409


def test_no_link_without_a_public_address(on, monkeypatch):
    monkeypatch.setattr(on, "public_base_url", "")
    _, _, a = _submitted()
    admin, _ = _staff("admin")
    admin.post(f"/api/admin/bankers/{a['id']}/decision", json={"status": "approved"})
    email = next(m for m in notify.outbox() if m["channel"] == "email")
    assert "Sign in:" not in email["text"] and "{link}" not in email["text"]


def test_a_failed_message_never_undoes_the_decision(on, monkeypatch):
    _, _, a = _submitted()
    admin, _ = _staff("admin")

    def down(*a, **k):
        raise notify.NotifyError("SMS sending is not set up yet.")
    monkeypatch.setattr(notify, "send_sms", down)
    r = admin.post(f"/api/admin/bankers/{a['id']}/decision", json={"status": "approved"}).json()
    assert r["application"]["status"] == "approved"
    assert r["notified"] == {"email": "sent", "sms": "SMS sending is not set up yet."}


def test_admins_are_alerted_without_personal_details(on, monkeypatch):
    from app.services import admin_push
    alerts = []
    monkeypatch.setattr(admin_push, "notify", lambda title, body, url, tag: alerts.append((title, body, url, tag)))
    _, body, a = _submitted()
    assert alerts and alerts[-1][0] == "Banking Partner application" and alerts[-1][2] == "/#/admin/bankers"
    assert alerts[-1][1] == "HDFC Bank · Mumbai"
    assert body["mobile"] not in str(alerts) and body["personal_email"] not in str(alerts) and "Bina" not in str(alerts)


# ------------------------------------------------------------------ the policy into the Knowledge Base
def test_the_policy_reaches_the_knowledge_base_only_when_an_admin_adds_it(on, monkeypatch):
    from app.services import kb_admin, kb_staging
    staged, queued = [], []
    monkeypatch.setattr(kb_staging, "stage", lambda name, data, folder="", target_path="", by="":
                        staged.append((name, data, folder, by)) or {"id": "kbp1", "name": name})
    monkeypatch.setattr(kb_admin, "enqueue", lambda kind, ids, by="": queued.append((kind, ids, by)))
    _, _, a = _submitted()
    assert staged == []                                                     # nothing at submission
    admin, me = _staff("admin")
    r = admin.post(f"/api/admin/bankers/{a['id']}/kb", json={})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "not_approved"
    admin.post(f"/api/admin/bankers/{a['id']}/decision", json={"status": "approved"})
    assert staged == []                                                     # nor at approval
    r = admin.post(f"/api/admin/bankers/{a['id']}/kb", json={}).json()
    assert r["folder"] == "Banking Partner Policies/HDFC Bank"
    assert staged == [("policy.pdf", PDF, "Banking Partner Policies/HDFC Bank", me["email"])]   # in the admin's name
    assert queued == [("stage", ["kbp1"], me["email"])]
    d = admin.get(f"/api/admin/bankers/{a['id']}").json()["application"]
    assert d["kb_added_by"] == me["email"] and d["kb_pending_id"] == "kbp1"
    admin.post(f"/api/admin/bankers/{a['id']}/kb", json={"folder": "Home Loan/HDFC Bank"})
    assert staged[-1][2] == "Home Loan/HDFC Bank"
    acts = [x["action"] for x in accounts.recent_activity(20, user_id=me["id"])]
    assert "banker_policy_to_kb" in acts


def test_a_refused_knowledge_base_upload_is_explained(on, monkeypatch):
    from app.services import kb_staging

    def refuse(*a, **k):
        raise kb_staging.StagingError("policy.pdf: larger than 5 MB.", 413)
    monkeypatch.setattr(kb_staging, "stage", refuse)
    _, _, a = _submitted()
    admin, _ = _staff("admin")
    admin.post(f"/api/admin/bankers/{a['id']}/decision", json={"status": "approved"})
    r = admin.post(f"/api/admin/bankers/{a['id']}/kb", json={})
    assert r.status_code == 413 and "larger than" in r.json()["detail"]["message"]


def test_the_decision_templates_are_fixed_and_versioned():
    for name in ("banker_approved", "banker_changes", "banker_rejected"):
        t = notify.TEMPLATES[name]
        assert t["version"] == 1 and "{reason}" not in t["sms"] and "{name}" not in t["sms"]
    assert "{reason}" in notify.TEMPLATES["banker_rejected"]["email_body"]


@pytest.mark.parametrize("status", ["approved", "rejected"])
def test_a_decided_application_cannot_be_edited_by_the_banker(on, status):
    banker, body, a = _submitted()
    admin, _ = _staff("admin")
    admin.post(f"/api/admin/bankers/{a['id']}/decision", json={"status": status, "note": "x"})
    assert banker.put("/api/banker/contacts", json={**body, "password": ""}).status_code in (404, 409)
