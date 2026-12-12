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


def test_admin_configures_loan_and_customer_care_numbers(monkeypatch):
    monkeypatch.setattr(get_settings(), "account_types", "off")
    monkeypatch.setattr(get_settings(), "allow_registration", True)
    admin, _ = _admin()
    customer, user = _user("Borrower")
    accounts.update_user(user["id"], -1, role="user", kind="customer")
    partner, partner_user = _user()
    accounts.update_user(partner_user["id"], -1, role="user")
    monkeypatch.setattr(get_settings(), "account_types", "on")
    settings = "/api/admin/customer-contacts"
    lookup = "/api/support/loan-contact"
    numbers = {"Personal Loan": "+1 (202) 555-0101", "Home Loan": "+12025550102",
               "customer_care": "1800 000 0100"}

    try:
        assert customer.put(settings, json={"numbers": numbers}).status_code == 403
        assert admin.put(settings, json={"numbers": numbers}).status_code == 200
        assert partner.post(lookup, json={"question": "personal loan"}).status_code == 403
        result = customer.post(lookup, json={"question": "Which lender can give me a personal loan?"})
        assert result.json() == {"product": "Personal Loan", "partner_phone": "+12025550101",
                                 "customer_care": "18000000100"}
        assert customer.post(lookup, json={"products": ["Home Loan"]}).json()["partner_phone"] == "+12025550102"
        for question in ("HDFC RM number", "Can I get the banker number?", "आरएम का नंबर"):
            assert customer.post(lookup, json={"question": question}).json() == {
                "product": None, "partner_phone": None, "customer_care": "18000000100",
            }
        assert customer.post(lookup, json={"question": "Home loan RM number"}).json()["partner_phone"] == "+12025550102"
        question = "Who is the home loan RM for Bajaj Finserv in Pune?"
        from app.rag import chat

        def unexpected_model_call(*args, **kwargs):
            raise AssertionError("Banker contact handoff must happen before generation")

        monkeypatch.setattr(chat, "stream", unexpected_model_call)
        monkeypatch.setattr(chat, "ask_kb", unexpected_model_call)
        response = customer.post("/api/chat/stream", json={"mode": "ask", "question": question})
        assert response.status_code == 200
        assert "event: token" not in response.text
        assert "BANKER_CONTACT_HANDOFF" in response.text and '"Home Loan"' in response.text
        assert "Help & Support" in response.text and "event: done" in response.text
        followup = customer.post("/api/chat/stream", json={
            "mode": "ask", "question": "What is their number?",
            "history": [{"role": "user", "text": question}],
        })
        assert "BANKER_CONTACT_HANDOFF" in followup.text and '"Home Loan"' in followup.text
        assert "Help & Support" in customer.post("/api/kb/ask", json={"question": question}).json()["answer"]
        saved = accounts.create_conversation(user["id"], question, {"messages": [
            {"id": "q", "role": "user", "text": question},
            {"id": "a", "role": "assistant", "kind": "answer", "replyTo": "q", "text": "Call 2025550142."},
        ]})
        loaded = customer.get(f"/api/conversations/{saved['id']}").json()["data"]["messages"][1]
        assert "2025550142" not in loaded["text"]
        assert loaded["state"]["loan_products"] == ["Home Loan"]
        assert customer.post(lookup, json={"question": "Personal loan vs home loan"}).json()["partner_phone"] is None
        assert customer.post(lookup, json={"question": "Hello"}).json() is None
        assert admin.put(settings, json={"numbers": {"Personal Loan": "tel:123"}}).status_code == 400
        assert admin.put(settings, json={"numbers": {"Personal Loan": ""}}).status_code == 200
        assert customer.post(lookup, json={"question": "personal loan"}).json()["partner_phone"] is None
        assert customer.post(lookup, json={"question": "home loan"}).json()["partner_phone"] == "+12025550102"
    finally:
        with transaction() as connection:
            connection.execute("DELETE FROM customer_contact_numbers")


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


# ------------------------------------------------------------------ raised from New Chat and Document Chat
RESULT = {"status": "Strong Match", "top_lender": "Axis Bank", "program": "Home Loan Salaried",
          "indicative_eligibility": "Up to Rs 35 lakh (FOIR 50%)", "banker_rm": "Mr RM", "mobile": "9876543210",
          "urban_money_code": "6159MUM", "concerns_or_deviations": ["CIBIL not checked"],
          "comparison": [{"lender": "Axis Bank", "program": "Home Loan Salaried", "status": "Strong Match",
                          "max_loan": 3500000, "checks": [{"x": 1}], "sample": False}]}
CASE = {"loan_type": "Home Loan", "loan_amount": "4000000", "net_salary": "60000", "city": "Pune",
        "name": "Ramesh Kumar", "mobile": "9876543210"}


def _chat_with_result(p):
    data = {"case": CASE, "messages": [
        {"id": "q1", "role": "user", "text": "Home loan 40 lakh, salary 60k"},
        {"id": "r1", "role": "assistant", "kind": "result", "result": RESULT, "text": "Axis Bank - Strong Match"},
        {"id": "e1", "role": "assistant", "kind": "error", "text": "Something went wrong."},
        {"id": "k1", "role": "assistant", "kind": "question", "text": "What is the age of the customer?"}]}
    return p.post("/api/conversations", json={"title": "Case", "data": data}).json()


def test_a_recommendation_card_is_sent_with_its_summary_and_the_case_only_when_chosen():
    p, _ = _user()
    chat = _chat_with_result(p)
    conv = _new(p, "Axis said 40 lakh is fine", "eligibility", ai_conversation_id=chat["id"], ai_message_id="r1")
    ctx = conv["context"]
    assert ctx["source"] == "chat" and ctx["kind"] == "result" and conv["source"] == "chat"
    s = ctx["result_summary"]
    assert s["top_lender"] == "Axis Bank" and s["comparison"][0]["max_loan"] == 3500000
    assert "banker_rm" not in s and "9876543210" not in str(s) and "6159MUM" not in str(s) and "checks" not in str(s)
    assert "case" not in ctx                                                     # not chosen

    fields = p.get(f"/api/support/case-preview?conversation_id={chat['id']}").json()["fields"]
    keys = {f["key"] for f in fields}
    assert {"loan_type", "net_salary"} <= keys and not keys & {"name", "mobile"}
    p2 = _new(p, "Please check the case", "eligibility", ai_conversation_id=chat["id"], ai_message_id="e1",
              include_case=True)
    assert p2["context"]["kind"] == "error" and {f["key"] for f in p2["context"]["case"]} == keys
    assert "Ramesh" not in str(p2["context"]) and "9876543210" not in str(p2["context"])
    # an intake question is not an AI response to send
    assert p.post("/api/support/conversations", json={"category": "other", "text": "?", "ai_conversation_id": chat["id"],
                                                      "ai_message_id": "k1"}).status_code == 404
    other, _ = _user("Other")
    assert other.get(f"/api/support/case-preview?conversation_id={chat['id']}").status_code == 404


def _doc_chat(owner_id):
    from app.services import doc_chat_store as store
    s = store.create_session(owner_id, "Salary slips")
    f = store.add_file(owner_id, s["id"], "slip.pdf", io.BytesIO(PDF))
    t = store.add_file(owner_id, s["id"], "notes.txt", io.BytesIO(b"plain notes"))
    store.add_message(owner_id, s["id"], "user", "What is the net salary?")
    mid = store.add_message(owner_id, s["id"], "assistant", "Net salary is Rs 58,000 [D1].",
                            sources=[{"ref": "D1", "file": "slip.pdf", "file_id": f["id"], "label": "page 1",
                                      "order": 0, "excerpt": "Net pay 58,000 " + "x" * 900}])
    return s, mid, f, t


def test_a_document_chat_answer_is_copied_and_outlives_the_chat():
    from app.services import doc_chat_store as store
    p, pu = _user()
    s, mid, f, _ = _doc_chat(pu["id"])
    conv = _new(p, "Salary is 62,000 on the slip", "documents", doc_session_id=s["id"], doc_message_id=mid)
    ctx = conv["context"]
    assert conv["source"] == "doc" and ctx["kind"] == "doc_answer"
    assert ctx["question"] == "What is the net salary?" and "58,000" in ctx["answer"]
    assert ctx["doc_sources"][0]["file"] == "slip.pdf" and len(ctx["doc_sources"][0]["excerpt"]) <= 400
    assert ctx["doc_files"] == ["slip.pdf", "notes.txt"] and ctx["doc_session_title"] == "Salary slips"
    assert "doc_message_id" not in ctx and "doc_session_id" not in conv                  # staff only
    assert conv["messages"][0]["attachments"] == []                                      # no files without opt-in
    a, _ = _admin()
    full = a.get(f"/api/admin/support/conversations/{conv['id']}").json()
    assert full["context"]["doc_message_id"] == mid and full["doc_session_id"] == s["id"]
    assert conv["id"] in [x["id"] for x in a.get("/api/admin/support/conversations?source=doc").json()["items"]]
    assert conv["id"] not in [x["id"] for x in a.get("/api/admin/support/conversations?source=chat").json()["items"]]
    assert a.get("/api/admin/support/conversations?source=web").status_code == 400

    store.delete_session(pu["id"], s["id"])
    assert "58,000" in p.get(f"/api/support/conversations/{conv['id']}").json()["context"]["answer"]
    assert p.post("/api/support/conversations", json={"category": "documents", "text": "?", "doc_session_id": s["id"],
                                                      "doc_message_id": mid}).status_code == 404


def test_document_chat_ownership_and_message_checks():
    p, pu = _user()
    s, mid, _, _ = _doc_chat(pu["id"])
    other, _ = _user("Other")
    body = {"category": "documents", "text": "?", "doc_session_id": s["id"], "doc_message_id": mid}
    assert other.post("/api/support/conversations", json=body).status_code == 404
    assert other.get(f"/api/support/links?doc_session_id={s['id']}").json()["links"] == {}
    assert p.post("/api/support/conversations", json={**body, "doc_message_id": mid - 1}).status_code == 404   # question
    assert p.post("/api/support/conversations", json={**body, "doc_message_id": 999999}).status_code == 404
    assert p.post("/api/support/conversations", json={"category": "other", "text": "?",
                                                      "doc_file_ids": ["x"]}).status_code == 400


def test_document_files_are_sent_only_when_chosen_and_only_if_support_takes_them():
    p, pu = _user()
    s, mid, f, t = _doc_chat(pu["id"])
    conv = _new(p, "See the slip", "documents", doc_session_id=s["id"], doc_message_id=mid,
                doc_file_ids=[f["id"], t["id"], "0" * 24])
    files = [a for m in conv["messages"] for a in m["attachments"]]
    assert [x["name"] for x in files] == ["slip.pdf"]                                      # .txt is not a support type
    assert len(conv["file_errors"]) == 2 and any("notes.txt" in e for e in conv["file_errors"])
    assert p.get(f"/api/support/attachments/{files[0]['id']}/download").content == PDF


def test_one_open_conversation_per_response_and_the_sent_to_support_note():
    p, _ = _user()
    data = {"messages": [{"id": "q1", "role": "user", "text": "Axis code?"},
                         {"id": "a1", "role": "assistant", "text": "6159MUM"}]}
    chat = p.post("/api/conversations", json={"title": "Codes", "data": data}).json()
    first = _new(p, "Is this current?", "ai_answer", ai_conversation_id=chat["id"], ai_message_id="a1")
    assert not first["existing"]
    again = _new(p, "Any update?", "ai_answer", ai_conversation_id=chat["id"], ai_message_id="a1")
    assert again["existing"] and again["id"] == first["id"]
    assert [m["text"] for m in again["messages"] if m["sender_role"] == "user"] == ["Is this current?", "Any update?"]
    note = p.get(f"/api/support/links?conversation_id={chat['id']}").json()["links"]
    assert note == {"a1": {"id": first["id"], "number": first["number"], "status": "open", "status_label": "Open"}}

    a, _ = _admin()
    a.patch(f"/api/admin/support/conversations/{first['id']}", json={"status": "resolved"})
    third = _new(p, "Changed again", "ai_answer", ai_conversation_id=chat["id"], ai_message_id="a1")
    assert not third["existing"] and third["id"] != first["id"]
    assert p.get(f"/api/support/links?conversation_id={chat['id']}").json()["links"]["a1"]["id"] == third["id"]
    other, _ = _user("Other")
    assert other.get(f"/api/support/links?conversation_id={chat['id']}").json()["links"] == {}
    assert p.get("/api/support/links").status_code == 400


def test_the_new_columns_are_on_the_table():
    from contextlib import closing
    from app.services import db
    with closing(db.connect()) as c:
        cols = {r["name"] for r in c.execute("PRAGMA table_info(support_conversations)")}
    assert {"source", "doc_message_id"} <= cols
    support.init_db()                                       # again: nothing added twice, nothing lost


CHAT = {"case": {"name": "Sunita Patil"}, "messages": [
    {"id": "q0", "role": "user", "text": "I have a customer with a school business, annual turnover 2 crore"},
    {"id": "a0", "role": "assistant", "text": "Noted. Which loan type?"},
    {"id": "q1", "role": "user", "text": "LAP for Sunita Patil, PAN ABCDE1234F, mobile 9876543210"},
    {"id": "e1", "role": "assistant", "kind": "error", "text": "Something went wrong"},
    {"id": "a1", "role": "assistant", "text": "LAP noted."},
    {"id": "q2", "role": "user", "text": "what is home loan"},
    {"id": "a2", "role": "assistant", "text": "I don't have this information yet."},
    {"id": "q3", "role": "user", "text": "a later question"},
    {"id": "a3", "role": "assistant", "text": "A later answer."}]}


def _chat(p):
    return p.post("/api/conversations", json={"title": "School case", "data": CHAT}).json()


def test_support_sees_the_earlier_messages_with_personal_details_hidden():
    p, _ = _user()
    chat = _chat(p)
    conv = _new(p, "give me ans", "ai_answer", ai_conversation_id=chat["id"], ai_message_id="a2", include_history=True)
    a, _ = _admin()
    ctx = a.get(f"/api/admin/support/conversations/{conv['id']}").json()["context"]
    assert ctx["question"] == "what is home loan"
    texts = [m["text"] for m in ctx["history"]]
    assert [m["role"] for m in ctx["history"]] == ["user", "assistant", "user", "assistant"]
    assert "school business" in texts[0] and texts[-1] == "LAP noted."
    joined = " ".join(texts)
    for private in ("ABCDE1234F", "9876543210", "Sunita Patil"):
        assert private not in joined
    assert "[PAN]" in joined and "[phone]" in joined and "[personal detail]" in joined
    assert "Something went wrong" not in joined                    # errors are not conversation
    assert "what is home loan" not in joined and "later" not in joined   # not the question, nothing after it


def test_earlier_messages_are_sent_only_when_kept_and_the_preview_matches():
    p, _ = _user()
    chat = _chat(p)
    conv = _new(p, "no history", "ai_answer", ai_conversation_id=chat["id"], ai_message_id="a2")
    assert "history" not in conv["context"]                        # not asked for: nothing beyond the answer
    shown = p.get("/api/support/history-preview", params={"conversation_id": chat["id"], "message_id": "a2"}).json()
    saved = _new(p, "with history", "ai_answer", ai_conversation_id=chat["id"], ai_message_id="a3", include_history=True)
    assert shown["messages"] == saved["context"]["history"][:4]
    first = p.get("/api/support/history-preview", params={"conversation_id": chat["id"], "message_id": "a0"}).json()
    assert first["messages"] == []                                 # the first question has nothing before it
    other, _ = _user("Other")
    assert other.get("/api/support/history-preview", params={"conversation_id": chat["id"], "message_id": "a2"}).status_code == 404
    assert p.get("/api/support/history-preview").status_code == 400


def test_earlier_messages_are_short_and_only_the_latest():
    p, _ = _user()
    msgs = []
    for n in range(10):
        msgs += [{"id": f"q{n}", "role": "user", "text": f"question {n} " + "x" * 3000},
                 {"id": f"a{n}", "role": "assistant", "text": f"answer {n} " + "y" * 3000}]
    chat = p.post("/api/conversations", json={"title": "Long", "data": {"messages": msgs}}).json()
    got = p.get("/api/support/history-preview", params={"conversation_id": chat["id"], "message_id": "a9"}).json()["messages"]
    assert len(got) == support.MAX_HISTORY and got[-1]["text"].startswith("answer 8")
    assert all(len(m["text"]) <= support.MAX_HISTORY_USER + 1 for m in got)


def test_a_document_chat_ticket_carries_the_earlier_messages():
    from app.services import doc_chat_store as store
    p, pu = _user()
    s, mid, _, _ = _doc_chat(pu["id"])
    store.add_message(pu["id"], s["id"], "user", "and for the co-applicant, 9876543210?", [], {})
    later = store.add_message(pu["id"], s["id"], "assistant", "The co-applicant earns 40,000.", [], {})
    conv = _new(p, "please check", "documents", doc_session_id=s["id"], doc_message_id=later, include_history=True)
    got = conv["context"]["history"]
    assert [m["role"] for m in got] == ["user", "assistant"] and got[0]["text"] == "What is the net salary?"
    assert "58,000" in got[1]["text"] and conv["context"]["question"].startswith("and for the co-applicant")
    shown = p.get("/api/support/history-preview", params={"doc_session_id": s["id"], "doc_message_id": later}).json()
    assert shown["messages"] == got
    assert "history" not in _new(p, "first one", "documents", doc_session_id=s["id"], doc_message_id=mid)["context"]
