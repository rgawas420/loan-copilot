"""Integration: the remaining routes no other test called over HTTP (found by walking the app's routes against the
test files, 2026-11-23): own API keys (test, change models), admin-created accounts, renaming a Document Chat
session, the support form's settings, institution candidates, and the knowledge-base admin's fact / archive /
banker-quality tools. Provider calls are stand-ins (no network)."""
import io
import uuid

import pytest
from fastapi.testclient import TestClient

from app.core import ratelimit
from app.main import app
from app.rag import providers
from app.services import accounts
from tests.byok_fakes import KEY, _add, on  # noqa: F401  (on: BYOK switched on with a test master key)
from tests.test_doc_chat_answer import isolated  # noqa: F401  (autouse: Document Chat on temp files, no models)


def _client(name="user"):
    for _ in range(2):                              # the very first account is an admin: take another one
        c = TestClient(app)
        u = c.post("/api/auth/register", json={"email": f"{name}-{uuid.uuid4().hex[:8]}@example.com", "name": name,
                                               "password": "correct-horse"}).json()["user"]
        if u["role"] != "admin":
            return c, u
    raise AssertionError("no ordinary account")


def _admin():
    c, u = _client("miscadmin")
    accounts.update_user(u["id"], -1, role="admin")
    return c, u


# ------------------------------------------------------------------ own API keys
def test_a_saved_key_is_tested_and_its_models_changed_without_ever_returning_it(on, monkeypatch):
    verdict = {"why": None}
    monkeypatch.setattr(providers, "test_key", lambda *a, **k: verdict["why"])
    c, _ = _client("byok")
    assert c.post("/api/byok/keys/anthropic/test").status_code == 404          # nothing saved yet
    assert _add(c).status_code == 200
    ok = c.post("/api/byok/keys/anthropic/test")
    assert ok.status_code == 200 and ok.json()["ok"] is True and KEY not in ok.text

    changed = c.patch("/api/byok/keys/anthropic", json={"fast_model": "claude-haiku-5-5",
                                                       "answer_model": "claude-opus-5-5"})
    assert changed.status_code == 200 and changed.json()["key"]["answer_model"] == "claude-opus-5-5"
    assert KEY not in changed.text
    bad = c.patch("/api/byok/keys/anthropic", json={"fast_model": "gpt-4o", "answer_model": "claude-opus-5-5"})
    assert bad.status_code in (400, 422) and "model_not_allowed" in bad.text

    ratelimit._hits.clear()                                                   # key checks are limited per minute
    verdict["why"] = providers.INVALID_KEY                                    # the provider now refuses the key
    failed = c.post("/api/byok/keys/anthropic/test")
    assert failed.json()["ok"] is False and KEY not in failed.text
    refused = c.patch("/api/byok/keys/anthropic", json={"fast_model": "claude-haiku-5-5",
                                                       "answer_model": "claude-sonnet-5-5"})
    assert refused.status_code == 422
    view = c.get("/api/byok").json()
    assert KEY not in str(view) and "claude-opus-5-5" in str(view)            # the refused change was not kept
    assert c.post("/api/byok/keys/not-a-provider/test").status_code == 422


def test_key_checks_are_rate_limited(on, monkeypatch):
    calls = []
    monkeypatch.setattr(providers, "test_key", lambda *a, **k: calls.append(1))
    c, _ = _client("byokspam")
    assert _add(c).status_code == 200
    codes = [c.post("/api/byok/keys/anthropic/test").status_code for _ in range(15)]
    assert 429 in codes and codes[0] == 200
    # each check tries both models (fast, answer); a refused check never reaches the provider (+1: the add)
    assert len(calls) == 2 * (codes.count(200) + 1)


def test_own_keys_switched_off_hide_the_key_routes(on, monkeypatch):
    c, _ = _client("byokoff")
    monkeypatch.setattr(on, "byok_enabled", False)
    assert c.post("/api/byok/keys/anthropic/test").status_code == 404
    assert c.patch("/api/byok/keys/anthropic", json={"fast_model": "a", "answer_model": "b"}).status_code == 404


# ------------------------------------------------------------------ admin-created accounts
def test_an_admin_creates_an_account_that_can_log_in():
    ac, admin = _admin()
    email = f"new-{uuid.uuid4().hex[:8]}@example.com"
    r = ac.post("/api/admin/users", json={"email": email, "name": "New Partner", "password": "correct-horse"})
    assert r.status_code == 200 and r.json()["user"]["role"] == "user" and "correct-horse" not in r.text
    assert TestClient(app).post("/api/auth/login", json={"email": email, "password": "correct-horse"}).status_code == 200
    dup = ac.post("/api/admin/users", json={"email": email.upper(), "name": "Again", "password": "correct-horse"})
    assert dup.status_code == 422
    assert ac.post("/api/admin/users", json={"email": "x@example.com", "name": "Short", "password": "1"}).status_code == 422


# ------------------------------------------------------------------ Document Chat rename
def test_renaming_a_document_chat_session():
    c, _ = _client("doc")
    sid = c.post("/api/doc-chat/sessions", json={}).json()["id"]
    r = c.patch(f"/api/doc-chat/sessions/{sid}", json={"title": "Ravi - LAP file"})
    assert r.status_code == 200
    assert c.get(f"/api/doc-chat/sessions/{sid}").json()["title"] == "Ravi - LAP file"
    assert any(s["title"] == "Ravi - LAP file" for s in c.get("/api/doc-chat/sessions").json()["sessions"])
    assert c.patch(f"/api/doc-chat/sessions/{sid}", json={"title": "x" * 121}).status_code == 422
    assert c.patch("/api/doc-chat/sessions/no-such-session", json={"title": "y"}).status_code == 404


# ------------------------------------------------------------------ support form settings
def test_the_support_form_settings_match_what_uploads_accept():
    c, _ = _client("helpme")
    assert TestClient(app).get("/api/support/config").status_code == 401
    cfg = c.get("/api/support/config").json()
    assert "eligibility" in cfg["categories"] and cfg["max_files_per_message"] >= 1
    conv = c.post("/api/support/conversations", json={"category": "eligibility", "text": "Help"}).json()
    cid = conv["conversation"]["id"] if "conversation" in conv else conv["id"]
    allowed = str(cfg["file_types"]).lower()
    for name, data in (("a.csv", b"a\n1\n"), ("a.exe", b"MZ")):
        r = c.post(f"/api/support/conversations/{cid}/attachments", files={"file": (name, io.BytesIO(data))})
        assert (r.status_code == 200) == (name.rsplit(".", 1)[1] in allowed), (name, r.status_code, r.text)


# ------------------------------------------------------------------ institution candidates
def test_an_unknown_institution_candidate_is_not_found():
    ac, _ = _admin()
    assert ac.post("/api/admin/institutions/candidates/no-such/ignore").status_code == 404
    r = ac.post("/api/admin/institutions/candidates/no-such/add", json={"url": "https://example.com/rates"})
    assert r.status_code in (404, 422)


# ------------------------------------------------------------------ knowledge-base admin tools
def test_kb_admin_fact_archive_and_quality_tools():
    ac, _ = _admin()
    assert ac.post("/api/admin/kb/facts/delete", json={"ids": [987654321]}).json() == {"deleted": 0}
    r = ac.post("/api/admin/kb/archived/delete", json={"paths": ["Policies/not-archived.md"]}).json()
    assert r["deleted"] == [] and r["errors"]
    bad = ac.post("/api/admin/kb/archived/delete", json={"paths": ["../../etc/passwd"]}).json()
    assert bad["deleted"] == [] and bad["errors"]
    assert ac.post("/api/admin/kb/facts/extract-payouts", json={"path": "../outside.xlsx"}).status_code == 400
    assert ac.post("/api/admin/kb/facts/extract-payouts", json={"path": "Payouts/missing.xlsx"}).status_code == 400
    q = ac.get("/api/admin/kb/banker-quality?limit=5000")
    assert q.status_code == 200 and isinstance(q.json(), dict)
