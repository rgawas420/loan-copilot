"""The answer feedback review-and-resolution workflow (FEEDBACK_REVIEW.md): lifecycle rules, timeline, triage,
queue filters, re-run, Support Manager access, partner messages, bulk actions, Document Chat feedback, migration."""
import uuid
from contextlib import closing
from datetime import datetime, timedelta, timezone

import pytest

import app.rag.chat as chat
from app.core.config import get_settings
from app.services import accounts, feedback, support
from tests.test_feedback import _chat_with_answer
from tests.test_chat_stream import _user

API = "/api/admin/rag/feedback"


def _admin():
    c, u = _user()
    accounts.update_user(u["id"], -1, role="admin")
    return c, u


def _flagged(monkeypatch, reason="wrong_figure"):
    """A partner's disliked New Chat answer: (partner client, partner, admin client, admin, feedback id)."""
    c, u, conv = _chat_with_answer(monkeypatch)
    assert c.post("/api/feedback", json={"conversation_id": conv["id"], "message_id": "a1", "rating": "down",
                                         "reason": reason, "comment": "wrong"}).status_code == 200
    admin, au = _admin()
    fid = next(x["id"] for x in admin.get(f"{API}?limit=500").json()["items"] if x["conversation_id"] == conv["id"])
    return c, u, admin, au, fid


def _status(admin, fid, status, **kw):
    return admin.post(f"{API}/{fid}/status", json={"status": status, **kw})


def _fake_run(answer="Axis home loan code: 6159MUM2"):
    return lambda *a, **k: {"answer": answer, "sources": [{"title": "Code Book-5.xlsx"}], "trace_id": "t-re",
                            "not_found": False, "llm_skipped": False, "unsupported_figures": [], "trace": {}}


def test_full_lifecycle_with_rules_and_timeline(monkeypatch):
    _, _, admin, au, fid = _flagged(monkeypatch)
    d = admin.get(f"{API}/{fid}").json()
    assert d["status"] == "new" and d["priority"] == "high" and d["source"] == "new_chat" and d["can_rerun"]
    assert [e["kind"] for e in d["events"]] == ["rated"]

    assert _status(admin, fid, "resolved").status_code == 409                    # not from "new"
    r = _status(admin, fid, "in_review")
    assert r.status_code == 200 and r.json()["assignee"] == au["id"]             # taking it assigns it
    assert _status(admin, fid, "in_review").status_code == 409                   # already there
    assert _status(admin, fid, "confirmed", note="Code changed").status_code == 200
    assert _status(admin, fid, "fix_in_progress").status_code == 200

    # resolving needs a root cause and fix type, and a note unless the fix is a golden test
    assert _status(admin, fid, "resolved").status_code == 400
    assert admin.post(f"{API}/{fid}/triage", json={"root_cause": "bogus"}).status_code == 400
    t = admin.post(f"{API}/{fid}/triage", json={"root_cause": "kb_outdated", "fix_type": "kb_updated",
                                                "lender": "Axis Bank"}).json()
    assert (t["root_cause"], t["fix_type"], t["lender"]) == ("kb_outdated", "kb_updated", "Axis Bank")
    assert _status(admin, fid, "resolved").status_code == 200                    # the note from "confirmed" counts
    assert admin.get(f"{API}/{fid}").json()["resolved_at"]

    # verifying needs a re-run after the fix
    assert _status(admin, fid, "verified").status_code == 400
    monkeypatch.setattr(chat, "run", _fake_run())
    rr = admin.post(f"{API}/{fid}/rerun").json()
    assert rr["answer"].endswith("6159MUM2") and rr["sources"] == ["Code Book-5.xlsx"]
    assert _status(admin, fid, "verified").status_code == 200

    # reopen, then dismiss (a reason is required) and mark duplicate (not of itself)
    assert _status(admin, fid, "in_review").json()["verified_at"] is None
    assert _status(admin, fid, "dismissed").status_code == 400
    assert _status(admin, fid, "dismissed", dismiss_reason="answer_correct").json()["dismiss_reason"] == "answer_correct"
    assert _status(admin, fid, "duplicate", duplicate_of=fid).status_code == 409   # not allowed from dismissed
    _status(admin, fid, "new")
    assert _status(admin, fid, "duplicate", duplicate_of=fid).status_code == 400
    assert _status(admin, fid, "duplicate", duplicate_of=99999999).status_code == 404

    kinds = [e["kind"] for e in admin.get(f"{API}/{fid}").json()["events"]]
    assert kinds[0] == "rated" and "root_cause" in kinds and "rerun" in kinds and "reopened" in kinds
    assert admin.post(f"{API}/999999/status", json={"status": "confirmed"}).status_code == 404


def test_queue_filters_paging_summary_and_csv(monkeypatch):
    _, _, admin, au, fid = _flagged(monkeypatch)
    _status(admin, fid, "in_review")
    mine = admin.get(f"{API}?assignee=me&limit=500").json()
    assert fid in [x["id"] for x in mine["items"]] and all(x["assignee"] == au["id"] for x in mine["items"])
    assert fid not in [x["id"] for x in admin.get(f"{API}?assignee=none&limit=500").json()["items"]]
    assert fid in [x["id"] for x in admin.get(f"{API}?q=AXIS%20HOME&status=new,in_review&limit=500").json()["items"]]
    assert fid not in [x["id"] for x in admin.get(f"{API}?source=doc_chat&limit=500").json()["items"]]
    p = admin.get(f"{API}?limit=1&offset=0").json()
    assert len(p["items"]) == 1 and p["total"] >= 1 and "summary" in p

    # overdue: older than the high-priority SLA
    old = (datetime.now(timezone.utc) - timedelta(days=3)).isoformat(timespec="seconds")
    with closing(feedback._conn()) as c:
        c.execute("UPDATE answer_feedback SET created=? WHERE id=?", (old, fid))
        c.commit()
    row = next(x for x in admin.get(f"{API}?overdue=true&limit=500").json()["items"] if x["id"] == fid)
    assert row["overdue"] and admin.get(f"{API}/summary").json()["overdue"] >= 1

    csv = admin.get(f"{API}/export.csv?assignee=me").text
    assert csv.lstrip("﻿").startswith("id,created") and str(fid) in csv
    meta = admin.get(f"{API}/meta").json()
    assert meta["can_review"] and au["id"] in [a["id"] for a in meta["admins"]] and "resolved" in meta["transitions"]["confirmed"]


def test_support_manager_reads_and_notes_but_does_not_review(monkeypatch):
    _, _, admin, _, fid = _flagged(monkeypatch)
    sm, su = _user()
    accounts.update_user(su["id"], -1, role="support_manager")
    assert sm.get(f"{API}?limit=5").status_code == 200
    assert sm.get(f"{API}/meta").json()["can_review"] is False
    assert sm.post(f"{API}/{fid}/note", json={"text": "Partner called about this"}).status_code == 200
    for path, body in (("status", {"status": "confirmed"}), ("triage", {"priority": "low"}), ("rerun", None)):
        assert sm.post(f"{API}/{fid}/{path}", json=body).status_code == 403
    assert sm.post(f"{API}/bulk", json={"ids": [fid], "action": "priority", "value": "low"}).status_code == 403
    partner, _ = _user()
    assert partner.get(f"{API}/{fid}").status_code == 403
    assert any(e["kind"] == "note" for e in admin.get(f"{API}/{fid}").json()["events"])


def test_ask_the_partner_and_their_reply_reopens_review(monkeypatch):
    _, u, admin, au, fid = _flagged(monkeypatch)
    s = get_settings()
    monkeypatch.setattr(s, "feedback_notify", "off")
    assert admin.post(f"{API}/{fid}/ask", json={"text": "Which code did the bank give you?"}).status_code == 403
    monkeypatch.setattr(s, "feedback_notify", "on")
    r = admin.post(f"{API}/{fid}/ask", json={"text": "Which code did the bank give you?"})
    assert r.status_code == 200 and r.json()["status"] == "needs_info"
    cid = r.json()["support_conversation_id"]
    conv = support.get_for_user(u["id"], cid)                                     # in the partner's inbox
    assert conv["status"] == "waiting_user"

    support.send(cid, {"id": u["id"], "name": "S"}, "They said 6159MUM2")
    d = admin.get(f"{API}/{fid}").json()
    assert d["status"] == "in_review" and d["events"][-1]["kind"] == "partner_reply"
    assert d["support"]["number"].startswith("SUP-")

    text = admin.get(f"{API}/{fid}/notify-text").json()["text"]
    assert "corrected" in text
    n = admin.post(f"{API}/{fid}/notify", json={"text": ""}).json()
    assert n["partner_notified_at"] and n["support_conversation_id"] == cid       # same conversation reused


def test_bulk_actions_report_each_item(monkeypatch):
    _, _, admin, au, a = _flagged(monkeypatch)
    _, _, _, _, b = _flagged(monkeypatch)
    out = admin.post(f"{API}/bulk", json={"ids": [a, b], "action": "assign", "value": str(au["id"])}).json()
    assert sorted(out["done"]) == sorted([a, b])
    out = admin.post(f"{API}/bulk", json={"ids": [a, b], "action": "dismiss", "value": "nope"}).json()
    assert not out["done"] and set(out["errors"]) == {str(a), str(b)}
    out = admin.post(f"{API}/bulk", json={"ids": [a], "action": "dismiss", "value": "cannot_reproduce"}).json()
    assert out["done"] == [a]
    out = admin.post(f"{API}/bulk", json={"ids": [b], "action": "duplicate", "value": str(a)}).json()
    assert out["done"] == [b] and admin.get(f"{API}/{a}").json()["duplicates"][0]["id"] == b
    partner, pu = _user()
    assert admin.post(f"{API}/bulk", json={"ids": [a], "action": "assign", "value": str(pu["id"])}).json()["errors"]


def test_document_chat_feedback_joins_the_queue_and_is_purged(monkeypatch):
    from app.services import doc_chat_store
    _, u = _user()
    sid = uuid.uuid4().hex
    msgs = [{"id": 1, "role": "user", "text": "Earlier?", "meta": {}},
            {"id": 2, "role": "user", "text": "What is the ABB?", "meta": {}},
            {"id": 3, "role": "assistant", "text": "ABB is ₹1,20,000", "meta": {"used_files": [{"name": "bank.pdf"}]}}]
    monkeypatch.setattr(doc_chat_store, "messages", lambda owner, s, limit=200: msgs)
    f = feedback.save_doc(u["id"], sid, 3, "down")
    assert f["source"] == "doc_chat" and f["question"] == "What is the ABB?" and f["history"] == "Earlier?"
    d = feedback.detail(f["id"])
    assert d["files"] == ["bank.pdf"] and d["can_rerun"] is False
    with pytest.raises(feedback.FeedbackError):
        feedback.rerun(f["id"], {"id": u["id"], "name": "S"})

    feedback.purge_doc_session(sid)
    d = feedback.detail(f["id"])
    assert d["purged"] == 1 and d["answer"] == "" and d["files"] == [] and d["status"] == "new"
    assert feedback.save_doc(u["id"], sid, 3, None) is None                     # taking the rating back removes it
    assert feedback.get(f["id"]) is None


def test_old_golden_rows_are_migrated_with_an_imported_event():
    with closing(feedback._conn()) as c:
        fid = c.execute("INSERT INTO answer_feedback(user_id, conversation_id, message_id, rating, status, golden_id, "
                        "created, updated) VALUES (?,?,?,?,?,?,?,?) RETURNING id",
                        (1, f"legacy-{uuid.uuid4().hex}", "m", "down", "golden", 7, "2026-10-01T00:00:00+00:00",
                         "2026-10-02T00:00:00+00:00")).fetchone()[0]
        c.commit()
    feedback.init_db()
    f = feedback.get(fid)
    assert f["status"] == "resolved" and f["fix_type"] == "golden_added" and f["resolved_at"] == "2026-10-02T00:00:00+00:00"
    assert [e["kind"] for e in feedback.events(fid)] == ["imported"]
    feedback.init_db()                                                            # idempotent
    assert len(feedback.events(fid)) == 1


def test_insights_count_dislikes_and_causes(monkeypatch):
    _, _, admin, _, fid = _flagged(monkeypatch)
    admin.post(f"{API}/{fid}/triage", json={"root_cause": "kb_outdated"})
    i = admin.get(f"{API}/insights").json()
    assert i["disliked"] >= 1 and i["weeks"] and any(r["key"] == "kb_outdated" for r in i["root_causes"])
    assert any(r["key"] == "wrong_figure" for r in i["reasons"])
