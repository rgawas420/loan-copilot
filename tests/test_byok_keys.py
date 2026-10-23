"""BYOK key storage and the settings API: encryption at rest, rotation, the minimal check before a key is kept,
session-only keys, removal, account deletion, and the key never leaving the server."""
import json
import logging

import pytest
from fastapi.testclient import TestClient

from app.core import logging as applog, ratelimit
from app.main import app
from app.rag import providers
from app.rag.providers import ByokError
from app.services import accounts, byok
from app.services.db import read
from tests.byok_fakes import KEY, ProviderError, _add, _creds, _user, fake_provider, on  # noqa: F401


def test_keys_are_encrypted_bound_to_their_row_and_survive_rotation(on, monkeypatch):
    ct = byok.encrypt(7, "anthropic", KEY)
    assert KEY not in ct and ct.startswith("v1:")
    assert byok.decrypt(7, "anthropic", ct) == KEY
    for uid, prov in ((8, "anthropic"), (7, "openai")):        # copied to another user or provider: unreadable
        with pytest.raises(ValueError):
            byok.decrypt(uid, prov, ct)
    old = on.byok_encryption_key
    new = byok.generate_key()
    monkeypatch.setattr(on, "byok_encryption_key", f"{new},{old}")
    assert byok.decrypt(7, "anthropic", ct) == KEY                  # old master key still opens it
    with read() as c:
        c.execute("DELETE FROM byok_keys")          # keys other tests stored under their own master keys
    c, u = _user()
    with read() as conn:
        conn.execute("""INSERT INTO byok_keys(user_id, provider, ciphertext, key_last4, fingerprint, fast_model,
                        answer_model, created) VALUES (?,?,?,?,?,?,?,?)""",
                     (u["id"], "anthropic", byok.encrypt(u["id"], "anthropic", KEY), "Zq7", "f", "a", "b", "t"))
    assert byok.rotate() >= 1
    monkeypatch.setattr(on, "byok_encryption_key", new)               # the old master key retired
    with read() as conn:
        row = conn.execute("SELECT ciphertext FROM byok_keys WHERE user_id=?", (u["id"],)).fetchone()
    assert byok.decrypt(u["id"], "anthropic", row["ciphertext"]) == KEY

def test_production_refuses_to_start_without_a_master_key(on, monkeypatch):
    monkeypatch.setattr(on, "byok_encryption_key", "")
    byok.check_startup()                                              # development: session-only keys
    monkeypatch.setattr(on, "app_env", "production")
    with pytest.raises(RuntimeError, match="BYOK_ENCRYPTION_KEY"):
        byok.check_startup()
    monkeypatch.setattr(on, "byok_encryption_key", "not-a-key")
    with pytest.raises(RuntimeError, match="invalid"):
        byok.check_startup()
    monkeypatch.setattr(on, "byok_enabled", False)
    byok.check_startup()                                              # BYOK off: nothing needed

def test_the_key_never_appears_in_responses_logs_or_the_ledger(on, fake_provider, caplog):
    c, u = _user()
    caplog.set_level(logging.DEBUG)
    r = _add(c)
    assert r.status_code == 200, r.text
    assert KEY not in r.text and r.json()["key"]["last4"] == KEY[-4:]
    page = c.get("/api/byok")
    assert KEY not in page.text and page.json()["keys"][0]["status"] == "ok"
    logging.getLogger("app.test").warning("provider said: Incorrect API key provided: %s", KEY)
    try:
        raise ProviderError(f"401 invalid x-api-key {KEY}", 401)
    except ProviderError:
        logging.getLogger("app.test").exception("call failed")
    for rec in caplog.records:
        assert KEY not in rec.getMessage() and KEY not in (rec.exc_text or "")
    assert any(applog.MASK in rec.getMessage() for rec in caplog.records)
    with read() as conn:
        for table in ("usage_ledger", "byok_keys", "activity", "byok_prefs", "ai_requests"):
            assert KEY not in json.dumps([dict(x) for x in conn.execute(f"SELECT * FROM {table}")], default=str)
        test_rows = conn.execute("SELECT * FROM usage_ledger WHERE user_id=? AND purpose='key_test'", (u["id"],)).fetchall()
    assert test_rows and all(r["billed_to"] == "user_key" for r in test_rows)
    assert "KeyIn" in repr(__import__("app.api.byok", fromlist=["KeyIn"]).KeyIn(provider="anthropic", api_key=KEY))
    assert KEY not in repr(_creds())

def test_a_key_that_fails_its_check_is_not_stored_and_the_reason_is_clear(on, monkeypatch):
    c, _ = _user()
    for reason in (providers.INVALID_KEY, providers.NO_CREDIT, providers.MODEL_DENIED, providers.RATE_LIMIT):
        monkeypatch.setattr(providers, "test_key", lambda *a, _r=reason, **k: _r)
        r = _add(c)
        assert r.status_code == 422
        assert r.json()["detail"] == {"code": reason, "message": providers.message("anthropic", reason)}
        assert KEY not in r.text
    assert c.get("/api/byok").json()["keys"] == []
    ratelimit._hits.clear()
    assert _add(c, key="short").status_code == 400
    r = _add(c, fast_model="claude-unknown")
    assert r.status_code == 400 and "not one of the models allowed" in r.json()["detail"]["message"]

def test_session_only_keys_stay_in_memory_and_removal_erases_stored_keys(on, fake_provider):
    c, u = _user()
    r = _add(c, session_only=True)
    assert r.status_code == 200 and r.json()["key"]["session_only"]
    with read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM byok_keys WHERE user_id=?", (u["id"],)).fetchone()[0] == 0
    assert c.get("/api/byok").json()["keys"][0]["session_only"]
    other = TestClient(app)                                           # the same user in another session: no key
    other.post("/api/auth/login", json={"email": u["email"], "password": "correct-horse"})
    assert other.get("/api/byok").json()["keys"] == []
    c.put("/api/byok/prefs", json={"mode": "user_key", "active_provider": "anthropic"})
    with pytest.raises(ByokError) as e:
        byok.credentials_for(u, None)                                 # chosen, but not in this session
    assert e.value.reason == providers.KEY_MISSING
    c.post("/api/auth/logout")
    assert not byok._sessions
    c2 = TestClient(app)
    c2.post("/api/auth/login", json={"email": u["email"], "password": "correct-horse"})
    assert _add(c2).status_code == 200
    with read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM byok_keys WHERE user_id=?", (u["id"],)).fetchone()[0] == 1
    assert c2.delete("/api/byok/keys/anthropic").status_code == 200
    with read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM byok_keys WHERE user_id=?", (u["id"],)).fetchone()[0] == 0
        acts = [r["action"] for r in conn.execute("SELECT action FROM activity WHERE user_id=?", (u["id"],))]
    assert {"byok_key_added", "byok_key_removed", "byok_key_tested"} <= set(acts)
    assert byok.get_prefs(u["id"])["mode"] == "plan"

def test_deleting_the_account_erases_its_keys_and_admins_see_only_the_last_four(on, fake_provider):
    admin_c, admin = _user("Admin")
    accounts.update_user(admin["id"], -1, role="admin")
    c, u = _user()
    _add(c)
    detail = admin_c.get(f"/api/admin/billing/users/{u['id']}")
    assert detail.status_code == 200 and KEY not in detail.text
    assert detail.json()["own_keys"]["keys"][0]["last4"] == KEY[-4:]
    assert admin_c.delete(f"/api/admin/users/{u['id']}").status_code == 200
    with read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM byok_keys WHERE user_id=?", (u["id"],)).fetchone()[0] == 0

def test_key_checks_are_rate_limited(on, monkeypatch):
    monkeypatch.setattr(providers, "test_key", lambda *a, **k: providers.INVALID_KEY)
    c, _ = _user()
    codes = [_add(c).status_code for _ in range(7)]
    assert codes[:5] == [422] * 5 and 429 in codes[5:]
