"""System: what partners and admins do, end to end, on the running server: an account from the Admin console, a
knowledge-base answer streamed from the model, the usage meter and the admin's ledger, Document Chat (upload, read
by the server's own worker, answer), Help & Support both ways, and everything still there after a restart."""
import time

import httpx

from tests.system.harness import ANSWER, sse

QUESTION = "What LTV does Sample Lender A offer for home loans?"


def _ask(b, conv_id, mid="m1", question=QUESTION):
    r = b.post("/api/chat/stream", json={"mode": "kb", "question": question, "conversation_id": conv_id, "message_id": mid})
    assert r.status_code == 200, r.text
    return sse(r.text)


def test_a_partner_gets_a_streamed_knowledge_base_answer_and_is_metered(system):
    p, user = system.partner("Asha Partner")
    conv = p.post("/api/conversations", json={"title": "Home loan for Ravi"}).json()
    ev = _ask(p, conv["id"])
    kinds = [k for k, _ in ev]
    tokens = [d for k, d in ev if k == "token"]
    assert len(tokens) > 3 and "".join(tokens).strip() == ANSWER             # streamed piece by piece, complete
    assert kinds[-1] == "done" and "error" not in kinds
    assert dict(ev)["sources"] == []                                        # partners never see the source files
    answer_call = next(c for c in system.fake.calls if c.get("stream"))
    prompt = str(answer_call["messages"])
    assert "Sample Lender A" in prompt and "80%" in prompt                  # the KB passage reached the model

    used = p.get("/api/usage/current").json()
    assert used["enabled"] is True and used["used"] > 0
    ledger = system.admin.get(f"/api/admin/billing/ledger?user_id={user['id']}").json()
    rows = ledger.get("rows", ledger.get("items", ledger))
    assert any(r.get("conversation_id") == conv["id"] and r.get("message_id") == "m1" for r in rows), ledger


def test_document_chat_reads_an_upload_and_answers_from_it(system):
    p, _ = system.partner("Doc Partner")
    sid = p.post("/api/doc-chat/sessions", json={}).json()["id"]
    text = ("Sanction letter\nBorrower: Ravi Kumar\nLoan amount: Rs 45,00,000\nRate of interest: 8.75% floating\n"
            "Tenure: 240 months\nProcessing fee: 0.5% of the loan amount plus GST\n")
    f = p.post(f"/api/doc-chat/sessions/{sid}/files", files={"file": ("sanction.txt", text.encode())})
    assert f.status_code == 200, f.text
    fid = f.json()["id"]
    end = time.time() + 90                                                  # read by the server's worker
    status = None
    while time.time() < end:
        files = p.get(f"/api/doc-chat/sessions/{sid}").json()["files"]
        status = next(x for x in files if x["id"] == fid)["status"]
        if status in ("ready", "failed"):
            break
        time.sleep(1)
    assert status == "ready", status
    system.fake.answer = "The processing fee is 0.5% of the loan amount plus GST."
    r = p.post(f"/api/doc-chat/sessions/{sid}/ask", json={"question": "What is the processing fee?"})
    assert r.status_code == 200
    ev = sse(r.text)
    assert "0.5%" in "".join(d for k, d in ev if k == "token")
    sent = str([c["messages"] for c in system.fake.calls if c.get("stream")])
    assert "Processing fee: 0.5%" in sent                                   # the document itself reached the model
    msgs = p.get(f"/api/doc-chat/sessions/{sid}/messages").json()["messages"]
    assert [m["role"] for m in msgs][-2:] == ["user", "assistant"]


def test_help_and_support_round_trip(system):
    p, user = system.partner("Support Partner")
    r = p.post("/api/support/conversations", json={"category": "eligibility", "text": "Is a co-applicant needed?"})
    assert r.status_code == 200, r.text
    conv = r.json().get("conversation", r.json())
    cid = conv["id"]
    inbox = system.admin.get("/api/admin/support/conversations").json()
    listed = inbox.get("conversations", inbox.get("items", []))
    assert any(c["id"] == cid for c in listed)
    reply = system.admin.post(f"/api/admin/support/conversations/{cid}/messages",
                              json={"text": "Yes, for an income above the limit."})
    assert reply.status_code == 200, reply.text
    assert p.get("/api/support/unread").json()["unread"] >= 1
    thread = p.get(f"/api/support/conversations/{cid}").text
    assert "Yes, for an income above the limit." in thread


def test_everything_survives_a_restart(system):
    p, user = system.partner("Restart Partner")
    conv = p.post("/api/conversations", json={"title": "Kept across restarts", "data": {"messages": [1, 2]}}).json()
    _ask(p, conv["id"], "m-restart")
    used = p.get("/api/usage/current").json()["used"]
    log_before = system.server.text()

    system.restart()

    assert p.get("/api/auth/me").json()["user"]["id"] == user["id"]         # still signed in (sessions are stored)
    kept = p.get(f"/api/conversations/{conv['id']}").json()
    assert kept["title"] == "Kept across restarts" and kept["data"] == {"messages": [1, 2]}
    assert p.get("/api/usage/current").json()["used"] == used
    new_log = system.server.text()[len(log_before):]
    assert "0 indexed" in new_log and "3 unchanged" in new_log              # the KB was not re-indexed
    assert "".join(d for k, d in _ask(p, conv["id"], "m-after") if k == "token").strip() == ANSWER
    assert httpx.get(system.base + "/api/health").json()["status"] == "ok"
