"""Banking Partner, stage 5 (BANKING_PARTNER_PROMPT.md; decision 4): the portal of an approved banker. The portal
itself, newer policies that wait for an admin like the first (one at a time, withdraw, files private), the admin's
decision and the Knowledge Base step, profile edits and a new mobile only after its code, and retention."""
from app.services import accounts, notify
from app.services import banker_applications as ba
from app.services import banker_portal as bp
from tests.test_banker_registration import PDF, _mobile, on  # noqa: F401  (on: a fixture)
from tests.test_banker_review import _staff, _submitted


def _approved(**contacts):
    banker, body, a = _submitted(**contacts)
    admin, me = _staff("admin")
    admin.post(f"/api/admin/bankers/{a['id']}/decision", json={"status": "approved"})
    notify.clear_outbox()
    return banker, body, a, admin, me


def _send(banker, products=("Home Loan",), benefits="New: LTV up to 85%.", data=PDF, name="policy-2027.pdf"):
    import json
    return banker.post("/api/banker/portal/policy", data={"products": json.dumps(list(products)), "benefits": benefits},
                       files={"file": (name, data, "application/pdf")})


# ------------------------------------------------------------------ who reaches the portal
def test_only_an_approved_banker_reaches_the_portal(on):
    banker, body, a = _submitted()
    assert banker.get("/api/banker/portal").status_code == 403              # pending
    partner, _ = _staff("user")
    assert partner.get("/api/banker/portal").status_code == 403
    admin, _ = _staff("admin")
    admin.post(f"/api/admin/bankers/{a['id']}/decision", json={"status": "approved"})
    p = banker.get("/api/banker/portal").json()
    assert p["application"]["status"] == "approved" and p["policy"]["source"] == "application"
    assert p["policy"]["file_name"] == "policy.pdf" and p["policy"]["products"] == ["Home Loan", "LAP"]
    assert p["updates"] == [] and "Home Loan" in p["options"]["products"]
    assert banker.get("/api/banker/portal/file").content == PDF
    assert admin.get("/api/banker/portal").status_code in (403, 404)       # staff have no application


def test_the_portal_is_gone_when_the_switch_is_off(on, monkeypatch):
    banker, *_ = _approved()
    monkeypatch.setattr(on, "banking_partner", "off")
    assert banker.get("/api/banker/portal").status_code in (403, 404)


# ------------------------------------------------------------------ newer policies
def test_a_newer_policy_waits_for_an_admin_then_becomes_current(on, monkeypatch):
    from app.services import admin_push
    alerts = []
    monkeypatch.setattr(admin_push, "notify", lambda *a: alerts.append(a))
    banker, body, a, admin, me = _approved()
    r = _send(banker, products=("Home Loan", "Business Loan"))
    assert r.status_code == 200, r.text
    u = r.json()["update"]
    assert u["status"] == "pending" and u["products"] == ["Home Loan", "Business Loan"]
    assert alerts and alerts[-1][0] == "Banking Partner policy update" and body["mobile"] not in str(alerts)
    p = banker.get("/api/banker/portal").json()
    assert p["policy"]["source"] == "application"                          # not yet: it waits
    q = admin.get("/api/admin/banker-updates").json()
    row = next(x for x in q["updates"] if x["id"] == u["id"])
    assert row["lender"] == "HDFC Bank" and q["can_decide"]
    assert admin.get(f"/api/admin/banker-updates/{u['id']}/file").content == PDF
    r = admin.post(f"/api/admin/banker-updates/{u['id']}/decision", json={"status": "approved"}).json()
    assert r["update"]["status"] == "approved" and r["notified"] == {"email": "sent"}
    mail = notify.outbox()[-1]
    assert mail["to"] == body["personal_email"] and mail["subject"] == "Your policy update was accepted"
    p = banker.get("/api/banker/portal").json()
    assert p["policy"]["source"] == "update" and p["policy"]["products"] == ["Home Loan", "Business Loan"]
    assert p["policy"]["benefits"] == "New: LTV up to 85%." and p["policy"]["file_name"] == "policy-2027.pdf"
    acts = [x["action"] for x in accounts.recent_activity(30, user_id=me["id"])]
    assert "banker_policy_update_approved" in acts and "banker_policy_opened" in acts
    hist = [(h["from_status"], h["to_status"]) for h in ba.history(a["id"])]
    assert ("policy_update", "policy_approved") in hist


def test_a_rejected_update_keeps_the_old_policy_and_says_why(on):
    banker, body, a, admin, _ = _approved()
    u = _send(banker).json()["update"]
    r = admin.post(f"/api/admin/banker-updates/{u['id']}/decision", json={"status": "rejected", "note": " "})
    assert r.status_code == 422
    r = admin.post(f"/api/admin/banker-updates/{u['id']}/decision",
                   json={"status": "rejected", "note": "This is the 2024 policy again."}).json()
    assert r["update"]["status"] == "rejected"
    assert "This is the 2024 policy again." in notify.outbox()[-1]["text"]
    p = banker.get("/api/banker/portal").json()
    assert p["policy"]["source"] == "application" and p["updates"][0]["reason"] == "This is the 2024 policy again."
    again = admin.post(f"/api/admin/banker-updates/{u['id']}/decision", json={"status": "approved"})
    assert again.status_code == 409


def test_one_update_waits_at_a_time_and_can_be_withdrawn(on):
    banker, _, a, admin, _ = _approved()
    first = _send(banker, name="one.pdf").json()["update"]
    second = _send(banker, name="two.pdf").json()["update"]
    states = {u["id"]: u["status"] for u in banker.get("/api/banker/portal").json()["updates"]}
    assert states == {first["id"]: "withdrawn", second["id"]: "pending"}
    assert bp.update_file(first["id"]) is None                            # the replaced file is deleted
    assert banker.delete(f"/api/banker/portal/policy/{second['id']}").json()["update"]["status"] == "withdrawn"
    assert banker.delete(f"/api/banker/portal/policy/{second['id']}").status_code == 409
    waiting = admin.get("/api/admin/banker-updates").json()["updates"]
    assert all(x["application_id"] != a["id"] for x in waiting)            # nothing of theirs waits any more


def test_updates_are_checked_like_the_first_policy(on):
    banker, *_ = _approved()
    assert _send(banker, products=()).status_code == 422
    assert _send(banker, products=("Spaceships",)).status_code == 422
    assert _send(banker, data=b"MZ not a pdf").status_code == 415
    assert _send(banker, name="policy.exe").status_code == 415
    assert _send(banker, data=b"").status_code == 422
    assert _send(banker, benefits="x" * 3001).status_code == 422
    r = banker.post("/api/banker/portal/policy", data={"products": "not json"}, files={"file": ("p.pdf", PDF)})
    assert r.status_code == 422


def test_one_bankers_update_is_private_from_another(on):
    b1, *_ = _approved()
    b2, *_ = _approved()
    u = _send(b1).json()["update"]
    assert b2.get(f"/api/banker/portal/policy/{u['id']}/file").status_code == 404
    assert b2.delete(f"/api/banker/portal/policy/{u['id']}").status_code == 404
    assert b1.get(f"/api/banker/portal/policy/{u['id']}/file").content == PDF


def test_support_managers_see_updates_but_never_decide(on):
    banker, *_ = _approved()
    u = _send(banker).json()["update"]
    sm, _ = _staff("support_manager")
    v = sm.get("/api/admin/banker-updates").json()
    assert v["can_decide"] is False and any(x["id"] == u["id"] for x in v["updates"])
    assert sm.get(f"/api/admin/banker-updates/{u['id']}/file").status_code == 403
    assert sm.post(f"/api/admin/banker-updates/{u['id']}/decision", json={"status": "approved"}).status_code == 403


def test_an_approved_update_reaches_the_knowledge_base_only_on_the_admins_action(on, monkeypatch):
    from app.services import kb_admin, kb_staging
    staged = []
    monkeypatch.setattr(kb_staging, "stage", lambda name, data, folder="", target_path="", by="":
                        staged.append((name, folder, by)) or {"id": "kbu1", "name": name})
    monkeypatch.setattr(kb_admin, "enqueue", lambda *a, **k: None)
    banker, _, _, admin, me = _approved()
    u = _send(banker).json()["update"]
    assert admin.post(f"/api/admin/banker-updates/{u['id']}/kb", json={}).status_code == 409
    admin.post(f"/api/admin/banker-updates/{u['id']}/decision", json={"status": "approved"})
    assert staged == []
    r = admin.post(f"/api/admin/banker-updates/{u['id']}/kb", json={}).json()
    assert staged == [("policy-2027.pdf", "Banking Partner Policies/HDFC Bank", me["email"])]
    assert r["folder"] == "Banking Partner Policies/HDFC Bank"
    row = next(x for x in admin.get("/api/admin/banker-updates?status=approved").json()["updates"] if x["id"] == u["id"])
    assert row["kb_added_by"] == me["email"]


# ------------------------------------------------------------------ profile
def test_name_and_work_email_change_at_once(on):
    banker, *_ = _approved()
    a = banker.put("/api/banker/portal/profile", json={"full_name": "Bina K Banker", "work_email": "bina.k@hdfcbank.com"})
    assert a.status_code == 200 and a.json()["application"]["full_name"] == "Bina K Banker"
    assert banker.put("/api/banker/portal/profile", json={"full_name": "B", "work_email": ""}).status_code == 422
    assert banker.put("/api/banker/portal/profile", json={"full_name": "Bina", "work_email": "x@"}).status_code == 422
    assert notify.outbox() == []                                           # nothing is sent to the work email


def test_a_new_mobile_only_after_its_code(on):
    banker, body, a, _, _ = _approved()
    new = _mobile()
    assert banker.post("/api/banker/portal/mobile/code", json={"mobile": body["mobile"]}).status_code == 422
    code = banker.post("/api/banker/portal/mobile/code", json={"mobile": new}).json()["dev_code"]
    assert notify.outbox()[-1]["to"] == new
    p = banker.get("/api/banker/portal").json()
    assert p["application"]["mobile"] == body["mobile"]                    # unchanged until the code is typed
    wrong = "000000" if code != "000000" else "111111"
    assert banker.post("/api/banker/portal/mobile/verify", json={"mobile": new, "code": wrong}).status_code == 422
    other = _mobile()                                                       # a code for one number never fits another
    assert banker.post("/api/banker/portal/mobile/verify", json={"mobile": other, "code": code}).status_code == 422
    r = banker.post("/api/banker/portal/mobile/verify", json={"mobile": new, "code": code})
    assert r.status_code == 200 and r.json()["application"]["mobile"] == new and r.json()["application"]["mobile_verified"]


def test_a_mobile_already_registered_is_refused(on):
    b1, body1, *_ = _approved()
    b2, *_ = _approved()
    r = b2.post("/api/banker/portal/mobile/code", json={"mobile": body1["mobile"]})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "already_registered"


# ------------------------------------------------------------------ retention
def test_updates_go_with_the_application_when_its_details_are_deleted(on):
    banker, _, a, admin, _ = _approved()
    u = _send(banker).json()["update"]
    path = bp.update_file(u["id"])[0]
    with ba.transaction() as c:
        ba._purge(c, ba._row(c, a["id"]))
    assert not path.exists()
    with ba.read() as c:
        row = c.execute("SELECT * FROM ba_policy_updates WHERE id=?", (u["id"],)).fetchone()
    assert row["purged_at"] and row["file_name"] is None and row["benefits"] is None and row["user_id"] is None


def test_the_policy_update_templates_are_email_only():
    for name in ("banker_policy_approved", "banker_policy_rejected"):
        t = notify.TEMPLATES[name]
        assert "sms" not in t and t["version"] == 1
