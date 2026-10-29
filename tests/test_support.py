"""Help & Support: partner conversations with the admins, files both ways, internal notes, isolation, unread counts,
AI answer context, retention and account deletion."""
import io
import uuid
import zipfile
from datetime import timedelta

from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app
from app.services import accounts, support
from app.services.db import iso, now, transaction

PDF = b"%PDF-1.4\n1 0 obj << >> endobj\ntrailer << >>\n%%EOF\n"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def _user(name="Partner"):
    c = TestClient(app)
    email = f"sup-{uuid.uuid4().hex[:8]}@example.com"
    r = c.post("/api/auth/register", json={"email": email, "name": name, "password": "correct-horse"})
    u = r.json()["user"]
    u["email"] = email
    return c, u


def _admin(name="Asha Admin"):
    c, u = _user(name)
    accounts.update_user(u["id"], -1, role="admin")
    return c, u


def _office(ext: str, macro: bool = False, real: bool = True) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        if real:
            z.writestr("word/document.xml" if ext == ".docx" else "xl/workbook.xml", "<x/>")
        if macro:
            z.writestr("word/vbaProject.bin" if ext == ".docx" else "xl/vbaProject.bin", b"\x00")
    return buf.getvalue()


def _new(c, text="My eligibility answer looks wrong", category="eligibility", **extra):
    r = c.post("/api/support/conversations", json={"category": category, "text": text, **extra})
    assert r.status_code == 200, r.text
    return r.json()


def _upload(c, cid, name, data, admin=False):
    base = "/api/admin/support" if admin else "/api/support"
    return c.post(f"{base}/conversations/{cid}/attachments", files={"file": (name, data, "application/octet-stream")})


def test_partner_and_admin_talk_and_status_and_unread_follow():
    p, pu = _user()
    conv = _new(p)
    assert conv["number"] == f"SUP-{conv['id']:06d}" and conv["status"] == "open" and conv["awaiting_support"]
    assert conv["subject"] == "My eligibility answer looks wrong" and len(conv["messages"]) == 1
    assert [x["id"] for x in p.get("/api/support/conversations").json()["conversations"]][0] == conv["id"]

    a, au = _admin()
    s = a.get("/api/admin/support/summary").json()
    assert s["counts"]["new"] >= 1 and s["counts"]["unread"] >= 1 and any(x["id"] == au["id"] for x in s["admins"])
    row = next(x for x in a.get("/api/admin/support/conversations?bucket=new").json()["items"] if x["id"] == conv["id"])
    assert row["unread"] == 1 and row["user_email"] == pu["email"] and row["priority"] == "normal"
    assert a.get(f"/api/admin/support/conversations?q={conv['number']}").json()["items"][0]["id"] == conv["id"]

    r = a.post(f"/api/admin/support/conversations/{conv['id']}/messages", json={"text": "Checking with the lender."})
    assert r.status_code == 200 and r.json()["sender_role"] == "admin"
    d = p.get(f"/api/support/conversations/{conv['id']}").json()
    assert d["status"] == "waiting_user" and d["unread"] == 1 and d["replied"] and not d["awaiting_support"]
    assert d["messages"][-1]["sender_name"] == "Asha (9paisa Support)"
    assert d["support_read_upto"] >= d["messages"][0]["id"]               # the admin read the partner's message
    assert p.get("/api/support/unread").json()["unread"] == 1
    assert [x["id"] for x in p.get("/api/support/conversations?bucket=unread").json()["conversations"]] == [conv["id"]]

    assert p.post(f"/api/support/conversations/{conv['id']}/read").status_code == 200
    assert p.get("/api/support/unread").json()["unread"] == 0
    assert a.get(f"/api/admin/support/conversations/{conv['id']}").json()["user_read_upto"] == d["messages"][-1]["id"]

    p.post(f"/api/support/conversations/{conv['id']}/messages", json={"text": "Thanks, waiting."})
    row = next(x for x in a.get("/api/admin/support/conversations?bucket=waiting_admin").json()["items"]
               if x["id"] == conv["id"])
    assert row["status"] == "open" and row["unread"] == 1 and row["last_preview"] == "Thanks, waiting."
    a.post(f"/api/admin/support/conversations/{conv['id']}/read")
    assert a.get(f"/api/admin/support/conversations/{conv['id']}").json()["unread"] == 0

    # history stays after logging out and in again
    p.post("/api/auth/logout")
    assert p.get(f"/api/support/conversations/{conv['id']}").status_code == 401
    p.post("/api/auth/login", json={"email": pu["email"], "password": "correct-horse"})
    assert len(p.get(f"/api/support/conversations/{conv['id']}").json()["messages"]) == 3


def test_team_member_partner_can_open_a_conversation_too():
    owner, ou = _user("Owner")
    from app.services import teams
    from app.services.db import transaction as tx
    with tx() as c:
        teams.ensure_org(c, ou["id"])
    conv = _new(owner, "Login fails on my phone", "login")
    a, _ = _admin()
    row = next(x for x in a.get("/api/admin/support/conversations").json()["items"] if x["id"] == conv["id"])
    assert row["category"] == "login" and row["org_name"]


def test_no_one_reaches_another_partners_conversation_or_files():
    p, _ = _user()
    conv = _new(p)
    f = _upload(p, conv["id"], "statement.pdf", PDF).json()
    p.post(f"/api/support/conversations/{conv['id']}/messages", json={"attachment_ids": [f["id"]]})

    other, _ = _user("Other")
    cid = conv["id"]
    assert other.get(f"/api/support/conversations/{cid}").status_code == 404
    assert other.post(f"/api/support/conversations/{cid}/messages", json={"text": "hi"}).status_code == 404
    assert other.post(f"/api/support/conversations/{cid}/read").status_code == 404
    assert _upload(other, cid, "x.pdf", PDF).status_code == 404
    assert other.get(f"/api/support/attachments/{f['id']}/download").status_code == 404
    assert other.delete(f"/api/support/attachments/{f['id']}").status_code == 404
    assert cid not in [x["id"] for x in other.get("/api/support/conversations").json()["conversations"]]
    # someone else's unsent upload cannot be attached to a message
    pending = _upload(p, cid, "later.pdf", PDF).json()
    own, _ = _user("Third")
    mine = _new(own)
    assert own.post(f"/api/support/conversations/{mine['id']}/messages",
                    json={"attachment_ids": [pending["id"]]}).status_code == 404
    # admin routes: partners are refused, anonymous callers too, and the shared admin key is not enough
    assert other.get("/api/admin/support/conversations").status_code == 403
    assert other.get(f"/api/admin/support/conversations/{cid}").status_code == 403
    assert other.patch(f"/api/admin/support/conversations/{cid}", json={"status": "closed"}).status_code == 403
    anon = TestClient(app)
    assert anon.get("/api/support/conversations").status_code == 401
    assert anon.get(f"/api/support/attachments/{f['id']}/download").status_code == 401
    assert anon.get("/api/admin/support/conversations", headers={"X-Admin-Key": "test-admin-key"}).status_code == 401


def test_internal_notes_and_staff_changes_never_reach_the_partner():
    p, _ = _user()
    conv = _new(p)
    a, au = _admin()
    note_file = _upload(a, conv["id"], "internal.pdf", PDF, admin=True).json()
    r = a.post(f"/api/admin/support/conversations/{conv['id']}/messages",
               json={"text": "Partner is on the old plan", "internal": True, "attachment_ids": [note_file["id"]]})
    assert r.json()["internal"] and r.json()["kind"] == "internal_note"
    a.patch(f"/api/admin/support/conversations/{conv['id']}",
            json={"assigned_admin_id": au["id"], "priority": "high", "status": "in_progress"})

    d = p.get(f"/api/support/conversations/{conv['id']}").json()
    texts = [m["text"] for m in d["messages"]]
    assert "Partner is on the old plan" not in texts and not any(m["internal"] for m in d["messages"])
    assert "Support is working on this" in texts and not any("Assigned" in t or "Priority" in t for t in texts)
    assert "priority" not in d and "assigned_admin_id" not in d and d["unread"] == 1      # the status event only
    assert p.get(f"/api/support/attachments/{note_file['id']}/download").status_code == 404
    assert d["status"] == "in_progress" and not d["replied"]                 # a note is not a reply

    full = a.get(f"/api/admin/support/conversations/{conv['id']}").json()
    assert any(m["internal"] and m["text"] == "Partner is on the old plan" for m in full["messages"])
    assert any(m["text"] == "Assigned to Asha Admin by Asha Admin" for m in full["messages"])
    assert full["assignee_name"] == "Asha Admin" and full["priority"] == "high"
    assert a.get(f"/api/support/attachments/{note_file['id']}/download").status_code == 200


def test_files_go_both_ways_and_downloads_are_safe():
    p, _ = _user()
    conv = _new(p)
    f = _upload(p, conv["id"], "Bank statement.pdf", PDF)
    assert f.status_code == 200 and f.json()["mime"] == "application/pdf" and f.json()["size"] == len(PDF)
    m = p.post(f"/api/support/conversations/{conv['id']}/messages", json={"attachment_ids": [f.json()["id"]]}).json()
    assert m["kind"] == "file" and m["attachments"][0]["name"] == "Bank statement.pdf"

    a, _ = _admin()
    r = a.get(f"/api/support/attachments/{f.json()['id']}/download")
    assert r.status_code == 200 and r.content == PDF
    assert r.headers["content-disposition"].startswith("attachment") and r.headers["x-content-type-options"] == "nosniff"
    row = next(x for x in a.get("/api/admin/support/conversations").json()["items"] if x["id"] == conv["id"])
    assert row["last_preview"] == "Attachment: Bank statement.pdf"

    g = _upload(a, conv["id"], "checklist.png", PNG, admin=True).json()
    a.post(f"/api/admin/support/conversations/{conv['id']}/messages",
           json={"text": "Here is the checklist", "attachment_ids": [g["id"]]})
    d = p.get(f"/api/support/conversations/{conv['id']}").json()
    att = d["messages"][-1]["attachments"][0]
    assert att["image"] and att["uploader_role"] == "admin"
    r = p.get(f"/api/support/attachments/{g['id']}/download?inline=true")
    assert r.status_code == 200 and r.headers["content-disposition"].startswith("inline")
    assert r.headers["content-type"] == "image/png"
    # inline is for images only
    assert p.get(f"/api/support/attachments/{f.json()['id']}/download?inline=true").headers[
        "content-disposition"].startswith("attachment")

    # an upload removed before sending is gone
    x = _upload(p, conv["id"], "wrong.pdf", PDF).json()
    assert p.delete(f"/api/support/attachments/{x['id']}").status_code == 200
    assert p.post(f"/api/support/conversations/{conv['id']}/messages",
                  json={"attachment_ids": [x["id"]]}).status_code == 404


def test_bad_and_oversized_files_are_refused(monkeypatch):
    p, _ = _user()
    cid = _new(p)["id"]
    assert _upload(p, cid, "setup.exe", b"MZ\x90\x00").status_code == 415
    assert _upload(p, cid, "invoice.pdf", b"MZ\x90\x00 not a pdf").status_code == 415      # renamed executable
    assert _upload(p, cid, "photo.png", PDF).status_code == 415
    assert _upload(p, cid, "archive.zip", b"PK\x03\x04").status_code == 415
    assert _upload(p, cid, "notes.docx", _office(".docx", real=False)).status_code == 415     # a zip, not Word
    assert _upload(p, cid, "macro.xlsx", _office(".xlsx", macro=True)).status_code == 415
    assert _upload(p, cid, "empty.pdf", b"").status_code == 400
    assert _upload(p, cid, "letter.docx", _office(".docx")).status_code == 200
    assert _upload(p, cid, "sheet.xlsx", _office(".xlsx")).status_code == 200
    assert _upload(p, cid, "data.csv", b"name,amount\nA,100\n").status_code == 200
    monkeypatch.setattr(get_settings(), "support_max_file_mb", 1)
    assert _upload(p, cid, "big.pdf", PDF + b"0" * (1024 * 1024)).status_code == 413
    monkeypatch.setattr(get_settings(), "support_file_types", "pdf")
    assert _upload(p, cid, "shot.png", PNG).status_code == 415
    # nothing refused was left on disk
    names = [x.name for x in (support._root() / str(cid)).iterdir()]
    assert len(names) == 3


def test_admin_assigns_prioritises_resolves_and_the_partner_reopens():
    p, _ = _user()
    conv = _new(p)
    cid = conv["id"]
    a, au = _admin()
    stranger, su = _user("Not Staff")
    assert a.patch(f"/api/admin/support/conversations/{cid}", json={"assigned_admin_id": su["id"]}).status_code == 400
    assert a.patch(f"/api/admin/support/conversations/{cid}", json={"status": "lost"}).status_code == 422
    d = a.patch(f"/api/admin/support/conversations/{cid}",
                json={"assigned_admin_id": au["id"], "priority": "urgent", "category": "lender"}).json()
    assert d["assigned_admin_id"] == au["id"] and d["priority"] == "urgent" and d["category"] == "lender"
    assert cid in [x["id"] for x in a.get("/api/admin/support/conversations?bucket=mine").json()["items"]]
    assert cid not in [x["id"] for x in a.get("/api/admin/support/conversations?bucket=unassigned").json()["items"]]
    assert a.get("/api/admin/support/conversations?sort=priority&status=open").json()["items"][0]["priority"] == "urgent"

    d = a.patch(f"/api/admin/support/conversations/{cid}", json={"status": "resolved"}).json()
    assert d["status"] == "resolved" and d["resolved_at"]
    assert cid in [x["id"] for x in p.get("/api/support/conversations?bucket=resolved").json()["conversations"]]
    p.post(f"/api/support/conversations/{cid}/messages", json={"text": "Still not working"})
    d = p.get(f"/api/support/conversations/{cid}").json()
    assert d["status"] == "open" and d["resolved_at"] is None

    a.patch(f"/api/admin/support/conversations/{cid}", json={"status": "closed"})
    assert p.post(f"/api/support/conversations/{cid}/messages", json={"text": "?"}).status_code == 409
    assert _upload(p, cid, "x.pdf", PDF).status_code == 409
    d = a.patch(f"/api/admin/support/conversations/{cid}", json={"assigned_admin_id": None}).json()
    assert d["assigned_admin_id"] is None
    assert any(x["action"] == "support_update" and conv["number"] in x["detail"]
               for x in accounts.recent_activity(50, au["id"]))


def test_ai_answer_context_only_from_the_partners_own_answer():
    p, pu = _user()
    data = {"messages": [{"id": "q1", "role": "user", "text": "Axis home loan code?"},
                         {"id": "a1", "role": "assistant", "text": "Axis code is 6159MUM."}]}
    chat = p.post("/api/conversations", json={"title": "Axis codes", "data": data}).json()
    conv = _new(p, "Is this code current?", "ai_answer", ai_conversation_id=chat["id"], ai_message_id="a1")
    assert conv["context"]["question"] == "Axis home loan code?" and "6159MUM" in conv["context"]["answer"]
    assert conv["context"]["conversation_title"] == "Axis codes" and "trace_id" not in conv["context"]
    a, _ = _admin()
    full = a.get(f"/api/admin/support/conversations/{conv['id']}").json()
    assert "trace_id" in full["context"] and full["context"]["answer"] == "Axis code is 6159MUM."

    assert p.post("/api/support/conversations", json={"category": "ai_answer", "text": "?", "ai_conversation_id":
                                                      chat["id"], "ai_message_id": "q1"}).status_code == 404
    assert p.post("/api/support/conversations", json={"category": "ai_answer", "text": "?", "ai_conversation_id":
                                                      chat["id"]}).status_code == 400
    other, _ = _user("Other")
    assert other.post("/api/support/conversations", json={"category": "ai_answer", "text": "?", "ai_conversation_id":
                                                          chat["id"], "ai_message_id": "a1"}).status_code == 404
    plain = _new(p, "General question", "other")
    assert plain["context"] is None


def test_validation_and_rate_limit(monkeypatch):
    p, _ = _user()
    assert p.post("/api/support/conversations", json={"category": "nope", "text": "hi"}).status_code == 400
    assert p.post("/api/support/conversations", json={"category": "other", "text": "   "}).status_code == 400
    conv = _new(p, "Hello\x00 there\x07", "other")
    assert conv["messages"][0]["text"] == "Hello there"
    assert p.post(f"/api/support/conversations/{conv['id']}/messages", json={}).status_code == 400
    monkeypatch.setattr(get_settings(), "support_messages_per_min", 2)
    q, _ = _user()
    cid = _new(q)["id"]
    codes = [q.post(f"/api/support/conversations/{cid}/messages", json={"text": "x"}).status_code for _ in range(3)]
    assert codes[-1] == 429


def test_retention_sweep_and_account_deletion_remove_files():
    p, pu = _user()
    conv = _new(p)
    sent = _upload(p, conv["id"], "kyc.pdf", PDF).json()
    p.post(f"/api/support/conversations/{conv['id']}/messages", json={"attachment_ids": [sent["id"]]})
    unsent = _upload(p, conv["id"], "draft.pdf", PDF).json()
    a, au = _admin()
    a.patch(f"/api/admin/support/conversations/{conv['id']}", json={"status": "resolved"})
    old = iso(now() - timedelta(days=get_settings().support_retention_days + 1))
    with transaction() as c:
        c.execute("UPDATE support_conversations SET resolved_at=? WHERE id=?", (old, conv["id"]))
        c.execute("UPDATE support_attachments SET created=? WHERE id=?", (old, unsent["id"]))
    out = support.sweep()
    assert out["unsent_removed"] >= 1 and out["expired_removed"] >= 1
    assert p.get(f"/api/support/attachments/{sent['id']}/download").status_code == 404
    d = p.get(f"/api/support/conversations/{conv['id']}").json()
    assert d["messages"][1]["attachments"][0]["removed"] and len(d["messages"]) >= 2

    q, qu = _user()
    c2 = _new(q)
    _upload(q, c2["id"], "pan.png", PNG)
    folder = support._root() / str(c2["id"])
    assert folder.is_dir()
    assert a.delete(f"/api/admin/users/{qu['id']}").status_code == 200
    assert not folder.exists()
    assert a.get(f"/api/admin/support/conversations/{c2['id']}").status_code == 404


def test_schema_upgrade_keeps_existing_rows():
    p, _ = _user()
    conv = _new(p)
    support.init_db()                      # every start runs it again: nothing is dropped or reset
    assert p.get(f"/api/support/conversations/{conv['id']}").json()["subject"] == conv["subject"]
