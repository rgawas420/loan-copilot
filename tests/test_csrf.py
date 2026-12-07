"""Cross-site API writes are refused (app/core/csrf.py, AUTH_ROLES_AUDIT.md stage 3)."""
import uuid

from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app

HOST = "testserver"                       # TestClient's Host


def _logged_in():
    c = TestClient(app)
    r = c.post("/api/auth/register", json={"email": f"o-{uuid.uuid4().hex[:8]}@example.com", "name": "O",
                                           "password": "correct-horse"})
    assert r.status_code == 200
    return c


def test_a_write_from_another_site_is_refused_and_changes_nothing():
    c = _logged_in()
    r = c.post("/api/conversations", json={"title": "x"}, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403 and "another website" in r.json()["detail"]
    assert c.get("/api/conversations").json()["conversations"] == []
    assert c.post("/api/auth/logout", headers={"Origin": "null"}).status_code == 403


def test_same_site_no_origin_and_reads_pass():
    c = _logged_in()
    assert c.post("/api/conversations", json={"title": "a"}, headers={"Origin": f"https://{HOST}"}).status_code == 200
    assert c.post("/api/conversations", json={"title": "b"}).status_code == 200            # mobile app, scripts
    assert c.get("/api/conversations", headers={"Origin": "https://evil.example"}).status_code == 200


def test_trusted_origins_and_local_development(monkeypatch):
    c = _logged_in()
    assert c.post("/api/conversations", json={}, headers={"Origin": "http://localhost:5173"}).status_code == 200
    monkeypatch.setattr(get_settings(), "app_env", "production")
    assert c.post("/api/conversations", json={}, headers={"Origin": "http://localhost:5173"}).status_code == 403
    monkeypatch.setattr(get_settings(), "trusted_origins", "https://partner.example/, https://other.example")
    assert c.post("/api/conversations", json={}, headers={"Origin": "https://partner.example"}).status_code == 200


def test_the_payment_webhook_is_not_checked():
    r = TestClient(app).post("/api/webhooks/payment", content=b"{}", headers={"Origin": "https://evil.example"})
    assert r.status_code != 403 or "another website" not in r.text
