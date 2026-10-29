"""Answer monitoring: off until the notice is approved and acknowledged, redaction, what each chat records, ratings,
the admin list / review / tasks / groups / export, access, retention, account deletion and spot checks."""
import json
import uuid
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

import app.rag.chat as chat
from app.main import app
from app.rag import states
from app.services import accounts, answer_log as al
from app.services.db import iso, now, read, transaction


@pytest.fixture(autouse=True)
def _fresh_monitoring():
    """Each test starts with monitoring off and no recorded answers (the settings live in the shared test DB)."""
    def clear():
        with transaction() as c:
            for t in ("answer_log_settings", "answer_log", "answer_daily", "monitoring_ack", "quality_tasks",
                      "answer_gap_fixed"):
                c.execute(f"DELETE FROM {t}")
        al._forget_cache()
    clear()
    yield
    clear()


def _user(name="Ravi Partner"):
    c = TestClient(app)
    email = f"m-{uuid.uuid4().hex[:8]}@example.com"
    u = c.post("/api/auth/register", json={"email": email, "name": name, "password": "correct-horse"}).json()["user"]
    u["email"] = email
    return c, u


def _admin():
    c, u = _user("Asha Admin")
    accounts.update_user(u["id"], -1, role="admin")
    u["role"] = "admin"
    return c, u


def _switch_on(admin_client, **extra):
    r = admin_client.put("/api/admin/quality/settings", json={"enabled": True, **extra})
    assert r.status_code == 200, r.text
    return r.json()


def _ack(client):
    n = client.get("/api/monitoring/notice").json()
    assert n["active"]
    assert client.post("/api/monitoring/notice/ack", json={"version": n["version"]}).status_code == 200


def _rows():
    with read() as c:
        return [dict(r) for r in c.execute("SELECT * FROM answer_log ORDER BY id")]


def _fake_chat(monkeypatch, answer="The Axis code is 6159MUM.", state=states.ANSWER_VERIFIED, unsupported=(), fail=None):
    def fake(mode, question, *a, **k):
        yield "token", answer
        if fail:
            raise fail
        yield "sources", [{"ref": "S1", "title": "Code Book-5.xlsx", "page": "Sheet: Codes", "text": "secret passage"}]
        yield "confidence", {"level": "high"}
        yield "state", {"state": state}
        if unsupported:
            yield "verification", {"unsupported": list(unsupported)}
    monkeypatch.setattr(chat, "stream", fake)


def _ask(client, question="Axis home loan code?", conv="c1", msg="a1", **body):
    r = client.post("/api/chat/stream", json={"mode": "kb", "question": question, "conversation_id": conv,
                                              "message_id": msg, **body})
    assert r.status_code == 200
    return r.text


# ------------------------------------------------------------------ switched off until approved and acknowledged
def test_nothing_is_recorded_until_switched_on_and_acknowledged(monkeypatch):
    _fake_chat(monkeypatch)
    p, _ = _user()
    a, _ = _admin()
    _ask(p)
    assert _rows() == [] and p.get("/api/monitoring/notice").json() == {"active": False}

    # switching on is enough: the admin who does it is recorded as setting the current wording
    s = a.put("/api/admin/quality/settings", json={"enabled": True}).json()
    assert s["active"] and s["notice_text"] == al.PROPOSED_NOTICE and s["notice_approved_by"] == "Asha Admin"
    _ask(p)
    assert _rows() == []                                             # the partner has not acknowledged it yet
    _ack(p)
    _ask(p)
    assert len(_rows()) == 1

    # a new wording: monitoring stays on, and partners acknowledge the new version before more is recorded
    s = a.put("/api/admin/quality/settings", json={"notice_text": al.PROPOSED_NOTICE + " Updated."}).json()
    assert s["notice_version"] == 2 and s["active"]
    n = p.get("/api/monitoring/notice").json()
    assert n["active"] and n["version"] == 2 and not n["acknowledged"]
    _ask(p, msg="a2")
    assert len(_rows()) == 1
    assert p.post("/api/monitoring/notice/ack", json={"version": 1}).status_code == 409
    _ack(p)
    _ask(p, msg="a3")
    assert len(_rows()) == 2
    assert "monitoring_settings" in [x["action"] for x in accounts.recent_activity(50)]


def test_settings_are_validated():
    a, _ = _admin()
    assert a.put("/api/admin/quality/settings", json={"retention_days": 3}).status_code == 400
    assert a.put("/api/admin/quality/settings", json={"retention_days": 400}).status_code == 400
    assert a.put("/api/admin/quality/settings", json={"notice_text": "too short"}).status_code == 400
    s = a.put("/api/admin/quality/settings", json={"retention_days": 60, "doc_chat": False}).json()
    assert s["retention_days"] == 60 and s["doc_chat"] is False
    assert a.get("/api/admin/quality/settings").json()["judge_enabled"] is False


# ------------------------------------------------------------------ redaction and what is recorded
def test_redaction():
    text = ("Call Ramesh Kumar on +91 98765 43210 or ramesh.k@mail.com. PAN ABCPK1234F, Aadhaar 1234 5678 9012, "
            "GSTIN 27ABCPK1234F1Z5, IFSC HDFC0001234, a/c 123456789012345. Loan Rs 40,00,000 at 8.6% for 240 months.")
    out = al.redact(text, al.personal_values({"name": "Ramesh Kumar", "loan_type": "Home Loan"}))
    for secret in ("Ramesh", "98765", "ramesh.k@", "ABCPK1234F", "1234 5678 9012", "27ABCPK", "HDFC0001234",
                   "123456789012345"):
        assert secret not in out, secret
    assert "Rs 40,00,000" in out and "8.6%" in out and "240 months" in out
    assert "[phone]" in out and "[PAN]" in out and "[Aadhaar]" in out and "[GSTIN]" in out


def test_a_chat_answer_is_recorded_redacted_with_its_signals(monkeypatch):
    p, u = _user()
    a, _ = _admin()
    _switch_on(a)
    _ack(p)
    _fake_chat(monkeypatch, answer="Not found in the documents for 9876543210.", state=states.KNOWLEDGE_BASE_GAP,
               unsupported=["Rs 5 lakh"])
    _ask(p, question="HDFC home loan for Ramesh Kumar, mobile 9876543210?",
         case={"name": "Ramesh Kumar", "loan_type": "Home Loan"})
    [r] = _rows()
    assert r["source"] == "chat" and r["kind"] == "answer" and r["mode"] == "kb" and r["user_id"] == u["id"]
    assert "Ramesh" not in r["question"] and "9876543210" not in r["question"] + r["answer"]
    assert r["not_found"] == 1 and r["flagged"] == 1 and r["confidence"] == "high"
    assert r["loan_type"] == "Home Loan" and "HDFC" in r["lenders"] and r["provider"] == "plan"
    assert r["conversation_id"] == "c1" and r["message_id"] == "a1" and r["latency_ms"] is not None
    src = json.loads(r["sources"])
    assert src == [{"ref": "S1", "file": "Code Book-5.xlsx", "label": "Sheet: Codes"}]   # names only, no passage
    with read() as c:
        d = dict(c.execute("SELECT * FROM answer_daily").fetchone())
    assert d["answers"] == 1 and d["not_found"] == 1 and d["flagged"] == 1 and d["source"] == "chat"
    # answered again for the same message: a regenerated answer
    _ask(p, question="HDFC home loan?")
    assert _rows()[-1]["regenerated"] == 1


def test_a_failed_answer_is_recorded_as_an_error(monkeypatch):
    p, _ = _user()
    a, _ = _admin()
    _switch_on(a)
    _ack(p)
    _fake_chat(monkeypatch, fail=RuntimeError("boom"))
    text = _ask(p)
    assert "event: error" in text
    [r] = _rows()
    assert r["kind"] == "error" and r["error_state"]


def test_recording_never_breaks_an_answer(monkeypatch):
    p, _ = _user()
    a, _ = _admin()
    _switch_on(a)
    _ack(p)
    _fake_chat(monkeypatch)
    def broken():
        raise RuntimeError("database down")
    monkeypatch.setattr(al, "transaction", broken)
    text = _ask(p)
    assert "event: done" in text and "6159MUM" in text


def test_a_recommendation_card_is_recorded_without_banker_contacts(monkeypatch):
    import app.rag.workflow as workflow
    p, _ = _user()
    a, _ = _admin()
    _switch_on(a)
    _ack(p)
    result = {"status": "Strong Match", "top_lender": "Axis Bank", "program": "HL Salaried",
              "indicative_eligibility": "Up to Rs 35,00,000", "banker_rm": "Mr RM Sharma", "mobile": "9876543210",
              "urban_money_code": "6159MUM"}
    monkeypatch.setattr(workflow, "stream_recommendation", lambda case: iter([("step", "Rules"), ("result", result)]))
    r = p.post("/api/recommend/stream", json={"case": {"loan_type": "Home Loan", "loan_amount": "4000000"}})
    assert r.status_code == 200
    [row] = _rows()
    assert row["kind"] == "result" and row["mode"] == "recommend" and row["lenders"].startswith("Axis Bank")
    assert "Strong Match" in row["answer"] and "Rs 35,00,000" in row["answer"]
    assert "Sharma" not in row["answer"] and "9876543210" not in row["answer"] and "6159MUM" not in row["answer"]


def _doc_stream(monkeypatch, answer="Net salary is Rs 58,000 [D1]. Phone 9876543210.", mid=7):
    import app.rag.doc_chat_answer as dca
    def fake(owner, sid, question, budget=None, replace_last=False):
        yield "token", answer
        yield "sources", [{"ref": "D1", "file": "slip.pdf", "label": "page 1",
                           "excerpt": "Net pay 58,000 PAN ABCPK1234F " + "x" * 900}]
        yield "message", {"id": mid}
    monkeypatch.setattr(dca, "answer_stream", fake)


def test_a_document_chat_answer_keeps_names_and_short_redacted_excerpts_only(monkeypatch):
    p, pu = _user()
    a, _ = _admin()
    _switch_on(a)
    _ack(p)
    _doc_stream(monkeypatch)
    sid = p.post("/api/doc-chat/sessions", json={"title": "Slips"}).json()["id"]
    r = p.post(f"/api/doc-chat/sessions/{sid}/ask", json={"question": "Net salary for PAN ABCPK1234F?"})
    assert r.status_code == 200 and "event: done" in r.text
    [row] = _rows()
    assert row["source"] == "doc" and row["doc_session_id"] == sid and row["doc_message_id"] == 7
    assert "ABCPK1234F" not in row["question"] and "9876543210" not in row["answer"]
    [s] = json.loads(row["sources"])
    assert s["file"] == "slip.pdf" and len(s["excerpt"]) <= 300 and "ABCPK1234F" not in s["excerpt"]

    # the thumbs on a Document Chat answer reach the record
    from app.services import doc_chat_store as store
    store.add_message(pu["id"], sid, "user", "q")
    mid = store.add_message(pu["id"], sid, "assistant", "a")
    _doc_stream(monkeypatch, mid=mid)
    p.post(f"/api/doc-chat/sessions/{sid}/ask", json={"question": "Again?"})
    p.post(f"/api/doc-chat/sessions/{sid}/messages/{mid}/feedback", json={"rating": "down"})
    assert _rows()[-1]["rating"] == "down"

    # Document Chat excluded: nothing new
    a.put("/api/admin/quality/settings", json={"doc_chat": False})
    p.post(f"/api/doc-chat/sessions/{sid}/ask", json={"question": "Once more?"})
    assert len(_rows()) == 2


def test_thumbs_in_new_chat_update_the_record_and_the_daily_counts(monkeypatch):
    p, _ = _user()
    a, _ = _admin()
    _switch_on(a)
    _ack(p)
    _fake_chat(monkeypatch)
    conv = p.post("/api/conversations", json={"title": "C", "data": {"messages": [
        {"id": "q1", "role": "user", "text": "Axis code?"}, {"id": "a1", "role": "assistant", "text": "6159MUM"}]}}).json()
    _ask(p, conv=conv["id"], msg="a1")
    p.post("/api/feedback", json={"conversation_id": conv["id"], "message_id": "a1", "rating": "down",
                                  "reason": "wrong_figure"})
    r = _rows()[0]
    assert r["rating"] == "down" and r["rating_reason"] == "wrong_figure"
    p.post("/api/feedback", json={"conversation_id": conv["id"], "message_id": "a1", "rating": "up"})
    with read() as c:
        d = c.execute("SELECT thumbs_up, thumbs_down FROM answer_daily").fetchone()
    assert (d["thumbs_up"], d["thumbs_down"]) == (1, 0)


# ------------------------------------------------------------------ admin
def _seed(monkeypatch, p, n_found=2, n_missing=3):
    _fake_chat(monkeypatch)
    for i in range(n_found):
        _ask(p, question=f"Axis home loan code {i}?", msg=f"f{i}")
    _fake_chat(monkeypatch, answer="Not found in the documents.", state=states.KNOWLEDGE_BASE_GAP)
    for i in range(n_missing):
        _ask(p, question=f"Kotak LAP margin for {i} lakh?", msg=f"m{i}")


def test_admin_list_overview_detail_and_export(monkeypatch):
    p, pu = _user()
    a, au = _admin()
    _switch_on(a)
    _ack(p)
    _seed(monkeypatch, p)
    data = a.get("/api/admin/quality/answers").json()
    assert data["total"] == 5 and data["items"][0]["user_email"] == pu["email"]
    missing = a.get("/api/admin/quality/answers?signal=not_found").json()
    assert missing["total"] == 3 and all("not_found" in x["signals"] for x in missing["items"])
    assert a.get("/api/admin/quality/answers?q=kotak").json()["total"] == 3
    assert a.get("/api/admin/quality/answers?lender=Axis").json()["total"] == 2
    assert a.get("/api/admin/quality/answers?limit=2&offset=4").json()["items"].__len__() == 1
    assert a.get("/api/admin/quality/answers?signal=nonsense").status_code == 400

    o = a.get("/api/admin/quality/overview?days=7").json()
    assert o["totals"]["answers"] == 5 and o["totals"]["not_found"] == 3 and o["rates"]["not_found"] == 60.0
    assert o["by"]["source"][0]["name"] == "chat" and o["daily"][0]["answers"] == 5

    rid = data["items"][0]["id"]
    d = a.get(f"/api/admin/quality/answers/{rid}").json()
    assert d["question"] and isinstance(d["sources"], list)
    assert any(x["action"] == "answer_log_view" and f"#{rid}" in x["detail"] for x in accounts.recent_activity(20, au["id"]))
    csv = a.get("/api/admin/quality/answers.csv?signal=not_found")
    assert csv.status_code == 200 and csv.text.count("\n") == 4 and "Kotak" in csv.text
    assert any(x["action"] == "answer_log_export" for x in accounts.recent_activity(20, au["id"]))


def test_review_golden_tasks_and_unanswered_groups(monkeypatch):
    from app.services import rag_debug
    p, _ = _user()
    a, au = _admin()
    _switch_on(a)
    _ack(p)
    _seed(monkeypatch, p)
    ids = [x["id"] for x in a.get("/api/admin/quality/answers?signal=not_found").json()["items"]]
    assert a.post("/api/admin/quality/review", json={"ids": ids, "status": "incomplete"}).json()["updated"] == 3
    r = a.post("/api/admin/quality/review", json={"ids": [ids[0]], "status": "incorrect",
                                                   "corrected_answer": "Kotak LAP margin is 40%."})
    assert r.status_code == 200
    assert a.post("/api/admin/quality/review", json={"ids": ids, "status": "wrong"}).status_code == 422
    d = a.get(f"/api/admin/quality/answers/{ids[0]}").json()
    assert d["review_status"] == "incorrect" and d["reviewer"] == "Asha Admin" and d["corrected_answer"]

    g = a.post(f"/api/admin/quality/answers/{ids[0]}/golden", json={"expected_answer": "40%"}).json()
    assert g["reference_answer"] == "Kotak LAP margin is 40%." and f"answer log #{ids[0]}" in g["notes"]
    rag_debug.golden_delete(g["id"])

    t = a.post("/api/admin/quality/tasks", json={"kind": "kb", "title": "Add Kotak LAP margin", "lender": "Kotak",
                                                 "answer_id": ids[0]}).json()
    pt = a.post("/api/admin/quality/tasks", json={"kind": "policy", "title": "Kotak LAP margin rule missing"}).json()
    assert {x["id"] for x in a.get("/api/admin/quality/tasks?status=open").json()["tasks"]} == {t["id"], pt["id"]}
    assert a.patch(f"/api/admin/quality/tasks/{t['id']}", json={"status": "done"}).json()["done_by"] == "Asha Admin"
    assert a.get(f"/api/admin/quality/answers/{ids[0]}").json()["tasks"][0]["status"] == "done"

    groups = a.get("/api/admin/quality/groups?kind=unanswered").json()["groups"]
    assert len(groups) == 1 and groups[0]["asked"] == 3 and "kotak" in groups[0]["example"].lower()
    top = a.get("/api/admin/quality/groups?kind=top").json()["groups"]
    assert {g_["asked"] for g_ in top} == {2, 3}
    a.post("/api/admin/quality/groups/fixed", json={"group_key": groups[0]["group_key"], "note": "KB updated"})
    assert a.get("/api/admin/quality/groups?kind=unanswered").json()["groups"] == []
    assert a.get("/api/admin/quality/groups?kind=unanswered&show_fixed=true").json()["groups"][0]["fixed"]
    acts = {x["action"] for x in accounts.recent_activity(50, au["id"])}
    assert {"answer_review", "answer_golden", "quality_task_created", "quality_task_updated", "answer_gap_fixed"} <= acts


def test_only_signed_in_admins_reach_the_monitoring_data():
    p, _ = _user()
    anon = TestClient(app)
    for path in ("/api/admin/quality/answers", "/api/admin/quality/overview", "/api/admin/quality/settings",
                 "/api/admin/quality/answers.csv", "/api/admin/quality/tasks", "/api/admin/quality/groups"):
        assert p.get(path).status_code == 403, path
        assert anon.get(path, headers={"X-Admin-Key": "test-admin-key"}).status_code == 401, path
    assert p.put("/api/admin/quality/settings", json={"enabled": True}).status_code == 403


def test_saved_new_chat_answers_can_be_imported_once_redacted(monkeypatch):
    import time as _time
    p, pu = _user()
    a, au = _admin()
    recent, ancient = int(_time.time() * 1000), int((_time.time() - 200 * 86400) * 1000)
    data = {"case": {"name": "Ramesh Kumar", "loan_type": "Home Loan", "loan_amount": "4000000"}, "messages": [
        {"id": "q1", "role": "user", "text": "Axis code for Ramesh Kumar, 9876543210?", "ts": recent},
        {"id": "a1", "role": "assistant", "kind": "answer", "text": "Axis code is 6159MUM.", "ts": recent,
         "feedback": "down", "feedbackReason": "wrong_figure", "sources": [{"ref": "S1", "title": "Code Book.xlsx"}]},
        {"id": "r1", "role": "assistant", "kind": "result", "text": "Axis Bank - Strong Match", "ts": recent,
         "result": {"top_lender": "Axis Bank"}},
        {"id": "k1", "role": "assistant", "kind": "question", "text": "Age?", "ts": recent},
        {"id": "q0", "role": "user", "text": "Old question", "ts": ancient},
        {"id": "a0", "role": "assistant", "kind": "answer", "text": "Old answer", "ts": ancient}]}
    p.post("/api/conversations", json={"title": "Saved", "data": data})
    assert p.post("/api/admin/quality/import-saved").status_code == 403
    r = a.post("/api/admin/quality/import-saved").json()               # (other tests' chats are in this DB too)
    assert r["imported"] >= 2 and r["too_old"] >= 1
    rows = [x for x in _rows() if x["user_id"] == pu["id"]]
    assert {x["message_id"] for x in rows} == {"a1", "r1"}             # not the question card, not the 200-day-old one
    ans = next(x for x in rows if x["message_id"] == "a1")
    assert "Ramesh" not in ans["question"] and "9876543210" not in ans["question"]
    assert ans["rating"] == "down" and ans["rating_reason"] == "wrong_figure" and ans["loan_type"] == "Home Loan"
    res = next(x for x in rows if x["message_id"] == "r1")
    assert res["kind"] == "result" and res["question"].startswith("Lender recommendation: Home Loan")
    with read() as c:
        assert c.execute("SELECT SUM(thumbs_down) FROM answer_daily").fetchone()[0] >= 1
    assert a.post("/api/admin/quality/import-saved").json()["imported"] == 0     # run again: nothing twice
    assert len([x for x in _rows() if x["user_id"] == pu["id"]]) == 2
    assert any(x["action"] == "answer_log_import" for x in accounts.recent_activity(20, au["id"]))


# ------------------------------------------------------------------ retention, account deletion
def test_retention_purge_keeps_only_the_daily_counts_and_account_deletion(monkeypatch):
    p, pu = _user()
    a, _ = _admin()
    _switch_on(a)
    _ack(p)
    _seed(monkeypatch, p, 1, 1)
    with transaction() as c:
        c.execute("UPDATE answer_log SET ts=? WHERE question LIKE 'Axis%'", (iso(now() - timedelta(days=91)),))
    assert al.purge()["deleted"] == 1
    assert len(_rows()) == 1
    with read() as c:
        assert c.execute("SELECT SUM(answers) FROM answer_daily").fetchone()[0] == 2     # counts stay
    assert a.delete(f"/api/admin/users/{pu['id']}").status_code == 200
    assert _rows() == []


# ------------------------------------------------------------------ AI-graded spot checks
def test_spot_checks_are_off_by_default_and_need_explicit_consent(monkeypatch):
    from app.rag import judge
    calls = []
    monkeypatch.setattr(judge, "judge", lambda q, ans, trace, **k: calls.append((q, ans, trace)) or {"verdict": "PASS"})
    monkeypatch.setattr(al._pool, "submit", lambda fn, *args: fn(*args))          # run in line
    p, _ = _user()
    a, _ = _admin()
    _switch_on(a)
    _ack(p)
    _fake_chat(monkeypatch, answer="Call 9876543210 for the Axis code.")
    _ask(p)
    assert calls == []                                                              # off by default
    assert a.put("/api/admin/quality/settings", json={"judge_enabled": True, "judge_sample_pct": 20}).status_code == 409
    assert a.put("/api/admin/quality/settings", json={"judge_enabled": True, "judge_provider_ack": True}).status_code == 400
    s = a.put("/api/admin/quality/settings", json={"judge_enabled": True, "judge_provider_ack": True,
                                                   "judge_sample_pct": 20, "judge_monthly_limit": 1}).json()
    assert s["judge_enabled"]
    monkeypatch.setattr(al.random, "random", lambda: 0.0)                           # always sampled
    _ask(p, msg="a2")
    assert len(calls) == 1 and "9876543210" not in calls[0][1]                      # redacted text only
    assert _rows()[-1]["judge_verdict"] == "PASS"
    _ask(p, msg="a3")
    assert len(calls) == 1                                                          # monthly limit reached
    # never an answer made with a partner's own key, nor Document Chat unless included
    al._maybe_judge(1, "chat", "user_key")
    al._maybe_judge(1, "doc", "plan")
    assert len(calls) == 1
