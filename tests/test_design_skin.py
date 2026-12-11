"""Design refresh Stage 1 (DESIGN_REFRESH_PROMPT.md): DESIGN_SKIN says who gets the new look. off = no one; admin =
admins once signed in (never the sign-in page, which has no account yet); on = everyone, the sign-in page included.
The look itself is all CSS in the browser; the server only reports the switch."""
import uuid

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app
from app.services import accounts, design_skin


@pytest.fixture
def skin(monkeypatch):
    def set_mode(m):
        monkeypatch.setattr(get_settings(), "design_skin", m)
    return set_mode


def _client(role=None):
    for _ in range(2):                    # a fresh database makes its very first account an admin: take another one
        c = TestClient(app)
        r = c.post("/api/auth/register", json={"email": f"skin-{uuid.uuid4().hex[:8]}@example.com", "name": "Skin",
                                               "password": "correct-horse"})
        assert r.status_code == 200, r.text
        u = r.json()["user"]
        if u["role"] != "admin":
            break
    if role:
        accounts.update_user(u["id"], -1, role=role)
    return c


@pytest.mark.parametrize("value,expected", [("off", "off"), ("admin", "admin"), ("on", "on"), (" ON ", "on"),
                                            ("", "off"), ("yes", "off"), (None, "off")])
def test_mode_reads_only_the_three_values(skin, value, expected):
    skin(value)
    assert design_skin.mode() == expected


def test_off_by_default():
    from app.core.config import Settings
    assert Settings.model_fields["design_skin"].default == "off"


def test_allowed_per_mode(skin):
    admin, partner = {"role": "admin"}, {"role": "user"}
    skin("off")
    assert not design_skin.allowed(admin) and not design_skin.allowed(partner) and not design_skin.for_everyone()
    skin("admin")
    assert design_skin.allowed(admin) and not design_skin.allowed(partner) and not design_skin.allowed(None)
    assert not design_skin.for_everyone()
    skin("on")
    assert design_skin.allowed(admin) and design_skin.allowed(partner) and design_skin.for_everyone()


def test_me_and_config_report_the_switch(skin):
    partner, admin = _client(), _client(role="admin")
    skin("off")
    assert partner.get("/api/auth/me").json()["design_skin"] is False
    assert admin.get("/api/auth/me").json()["design_skin"] is False
    assert TestClient(app).get("/api/auth/config").json()["design_skin"] is False
    skin("admin")
    assert partner.get("/api/auth/me").json()["design_skin"] is False
    assert admin.get("/api/auth/me").json()["design_skin"] is True
    assert TestClient(app).get("/api/auth/config").json()["design_skin"] is False     # no account on the sign-in page
    skin("on")
    assert partner.get("/api/auth/me").json()["design_skin"] is True
    assert TestClient(app).get("/api/auth/config").json()["design_skin"] is True
