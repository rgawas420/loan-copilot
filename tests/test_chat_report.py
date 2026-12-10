"""New Chat answer PDF (GET /api/conversations/{cid}/messages/{mid}/pdf, app/services/chat_report.py): built from the
saved chat, owner only, only for finished answers, and sources per source_policy (admins only, web pages for others)."""
import uuid

import pymupdf
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import accounts, chat_report

SECRET = "Internal passage from the HDFC policy grid"
ANSWER = ("## Eligibility\nHDFC Bank lends up to **Rs 50 lakh** for this profile [S1].\n\n"
          "| Lender | Rate |\n|---|---|\n| HDFC Bank | 8.5% |\n\n## Next steps\nCollect 6 months of salary slips [W1].")
MESSAGES = [
    {"id": "u1", "role": "user", "mode": "ask", "text": "Home loan for a salaried customer earning 1 lakh a month?"},
    {"id": "a1", "role": "assistant", "kind": "answer", "mode": "ask", "text": ANSWER, "replyTo": "u1",
     "ts": 1765360000000,
     "sources": [{"ref": "S1", "title": "HDFC grid.xlsx", "source": "HDFC grid.xlsx", "excerpt": SECRET},
                 {"ref": "W1", "web": True, "title": "HDFC Bank home loans", "url": "https://www.hdfcbank.com/home-loan"}]},
    {"id": "a2", "role": "assistant", "kind": "answer", "text": "", "streaming": True, "replyTo": "u1"},
]


def _client():
    TestClient(app).post("/api/auth/register", json={"email": f"first-{uuid.uuid4().hex[:8]}@example.com", "name": "F",
                                                     "password": "correct-horse"})   # the very first account is admin
    c = TestClient(app)
    r = c.post("/api/auth/register", json={"email": f"pdf-{uuid.uuid4().hex[:8]}@example.com", "name": "Asha",
                                           "password": "correct-horse"})
    assert r.status_code == 200 and r.json()["user"]["role"] == "user", r.text
    return c, r.json()["user"]


def _chat(c):
    r = c.post("/api/conversations", json={"title": "Home loan check", "data": {"messages": MESSAGES}})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _text(pdf: bytes) -> str:
    return "".join(p.get_text() for p in pymupdf.open("pdf", pdf))


def test_a_partner_downloads_the_answer_without_internal_sources():
    c, _ = _client()
    cid = _chat(c)
    r = c.get(f"/api/conversations/{cid}/messages/a1/pdf")
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "application/pdf"
    assert 'filename="9paisa-Loan-Guidance-' in r.headers["content-disposition"]
    text = _text(r.content)
    assert "Loan Guidance Report" in text and "Home loan for a salaried customer" in text
    assert "Eligibility" in text and "Next steps" in text and "8.5%" in text
    assert SECRET not in text and "HDFC grid.xlsx" not in text and "[S1]" not in text
    assert "hdfcbank.com/home-loan" in text                      # public web pages stay


def test_an_admin_gets_the_sources_table(monkeypatch):
    user = {"id": 1, "role": "admin", "name": "Admin", "email": "a@example.com"}
    q, m = chat_report.locate(MESSAGES, "a1")
    pdf, _ = chat_report.build(q, m, "Home loan check", user)
    text = _text(pdf)
    assert SECRET in text and "[S1]" in text and "Sources" in text


def test_only_finished_answers_and_only_the_owner():
    c, _ = _client()
    cid = _chat(c)
    assert c.get(f"/api/conversations/{cid}/messages/u1/pdf").status_code == 404      # a question
    assert c.get(f"/api/conversations/{cid}/messages/a2/pdf").status_code == 404      # still streaming
    assert c.get(f"/api/conversations/{cid}/messages/nope/pdf").status_code == 404
    other, _ = _client()
    assert other.get(f"/api/conversations/{cid}/messages/a1/pdf").status_code == 404  # someone else's chat
    assert TestClient(app).get(f"/api/conversations/{cid}/messages/a1/pdf").status_code == 401


def test_the_question_is_the_one_the_answer_replies_to():
    msgs = [{"id": "u1", "role": "user", "text": "first"}, {"id": "u2", "role": "user", "text": "second"},
            {"id": "a1", "role": "assistant", "kind": "answer", "text": "x", "replyTo": "u1"}]
    assert chat_report.locate(msgs, "a1")[0] == "first"
    with pytest.raises(chat_report.NotAnAnswer):
        chat_report.locate(msgs, "u2")
