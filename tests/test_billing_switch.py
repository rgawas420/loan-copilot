"""BILLING_ENABLED=false: users get no usage, plans or checkout and no plan limits; usage is still recorded and
admins still see it."""
import uuid

from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app
from app.services import accounts


def _user(admin=False):
    c = TestClient(app)
    u = c.post("/api/auth/register", json={"email": f"bs-{uuid.uuid4().hex[:8]}@example.com", "name": "B",
                                           "password": "correct-horse"}).json()["user"]
    if admin:
        accounts.update_user(u["id"], -1, role="admin")
    return c, u


def test_billing_off_hides_usage_and_plans_and_lifts_limits(monkeypatch):
    s = get_settings()
    c, _ = _user()
    on = c.get("/api/usage/current").json()
    assert on["enabled"] is True and "limit" in on and c.get("/api/plans").status_code == 200
    assert s.limits_on
    monkeypatch.setattr(s, "billing_enabled", False)
    assert c.get("/api/usage/current").json() == {"enabled": False}
    for path in ("/api/usage/history", "/api/usage/daily", "/api/plans", "/api/subscription"):
        assert c.get(path).status_code == 404, path
    assert c.post("/api/subscription/checkout", json={"plan_id": 1}).status_code == 404
    assert not s.limits_on                                    # no plan limit applies
    a, _ = _user(admin=True)
    assert a.get("/api/admin/billing/overview").status_code == 200   # admins keep the cost view
