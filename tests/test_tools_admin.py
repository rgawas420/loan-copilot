"""Admin > Tools (PARTNER_TOOLS_PROMPT.md Stage 6): switches, the FOIR default and who sees each tool, saved over the
.env values; nothing saved means exactly the .env behaviour."""
import uuid

import pytest
from fastapi.testclient import TestClient

from app.core import permissions
from app.core.config import get_settings
from app.main import app
from app.rag import tools_calc
from app.services import accounts, tool_settings


@pytest.fixture(autouse=True)
def clean():
    _client()                         # on a fresh database the first account is made an admin: not the ones tested
    tool_settings.reset()
    yield
    tool_settings.reset()


def _client(kind="partner", role=None):
    c = TestClient(app)
    r = c.post("/api/auth/register", json={"email": f"tadm-{uuid.uuid4().hex[:8]}@example.com", "name": "T",
                                           "password": "correct-horse", "account_type": kind})
    assert r.status_code == 200, r.text
    if role:
        accounts.update_user(r.json()["user"]["id"], -1, role=role)
    return c


def test_only_admins_reach_the_settings():
    assert _client().get("/api/admin/tools/settings").status_code == 403
    assert TestClient(app).get("/api/admin/tools/settings").status_code == 401
    v = _client(role="admin").get("/api/admin/tools/settings").json()
    assert v["settings"]["tools_page"] == get_settings().tools_page and v["saved"] == []
    assert v["choices"]["tools_page"] == ["off", "on"] and v["choices"]["tool_cibil"] == ["off", "admin", "on"]
    assert v["access"]["tools_company"] == ["banker", "customer", "partner"] and v["access"]["tools_calculators"] == ["banker", "customer", "partner"]


def test_nothing_saved_follows_env(monkeypatch):
    monkeypatch.setattr(get_settings(), "tool_pincode", "admin")
    assert tool_settings.get("tool_pincode") == "admin"
    monkeypatch.setattr(get_settings(), "tool_pincode", "off")
    assert tool_settings.get("tool_pincode") == "off"


def test_switch_saved_in_the_console_opens_the_tools(monkeypatch):
    monkeypatch.setattr(get_settings(), "tools_page", "off")
    monkeypatch.setattr(get_settings(), "tool_calculators", "off")
    admin, partner = _client(role="admin"), _client()
    assert partner.get("/api/tools").json() == {"enabled": False, "tools": []}
    r = admin.put("/api/admin/tools/settings", json={"tools_page": "on", "tool_calculators": "on"})
    assert r.status_code == 200 and sorted(r.json()["saved"]) == ["tool_calculators", "tools_page"]
    assert r.json()["defaults"]["tools_page"] == "off"                 # .env still shown beside it
    tools = partner.get("/api/tools").json()
    assert tools["enabled"] and [t["id"] for t in tools["tools"]] == ["emi", "foir", "ltv", "dscr"]
    assert partner.post("/api/tools/calc/emi", json={"amount": "10 lakh", "rate": 9, "tenure": 5}).status_code == 200
    admin.delete("/api/admin/tools/settings")
    assert partner.get("/api/tools").json()["enabled"] is False


def test_bad_values_save_nothing():
    admin = _client(role="admin")
    for body in ({"tools_page": "admin"}, {"tool_cibil": "maybe"}, {"tool_foir_default": 95},
                 {"tool_foir_default": 10}, {"access": {"tools_cibil": ["auditor"]}}, {"access": {"tools_xyz": ["partner"]}}):
        r = admin.put("/api/admin/tools/settings", json=body)
        assert r.status_code == 400, body
    # all or nothing: a good value beside a bad one is not saved either
    assert admin.put("/api/admin/tools/settings", json={"tools_page": "on", "tool_cibil": "x"}).status_code == 400
    assert admin.get("/api/admin/tools/settings").json()["saved"] == []


def test_foir_default_changes_the_calculator_and_its_hint(monkeypatch):
    monkeypatch.setattr(get_settings(), "tools_page", "on")
    monkeypatch.setattr(get_settings(), "tool_calculators", "on")
    admin, partner = _client(role="admin"), _client()
    before = tools_calc.run("foir", {"income": "1 lakh"})
    assert before["extra"]["limit"] == 0.5
    assert admin.put("/api/admin/tools/settings", json={"tool_foir_default": 60}).status_code == 200
    after = partner.post("/api/tools/calc/foir", json={"income": "1 lakh"}).json()
    assert after["extra"]["limit"] == 0.6
    assert "FOIR limit 60% is a common market figure, not a lender's rule" in after["assumptions"][0]
    assert dict(after["rows"])["Most total EMI at the limit"] == "₹60,000"
    foir = next(t for t in partner.get("/api/tools").json()["tools"] if t["id"] == "foir")
    assert foir["foir_default"] == 60
    # a limit the partner types still wins; 0.55 typed as a fraction is accepted by the console too
    assert partner.post("/api/tools/calc/foir", json={"income": "1 lakh", "foir_limit": 40}).json()["extra"]["limit"] == 0.4
    assert admin.put("/api/admin/tools/settings", json={"tool_foir_default": 0.55}).json()["settings"]["tool_foir_default"] == 0.55


def test_who_sees_each_tool(monkeypatch):
    for k, v in {"tools_page": "on", "tool_calculators": "on", "account_types": "on"}.items():
        monkeypatch.setattr(get_settings(), k, v)
    admin, partner, customer = _client(role="admin"), _client(), _client(kind="customer")
    assert len(customer.get("/api/tools").json()["tools"]) == 4
    r = admin.put("/api/admin/tools/settings", json={"access": {"tools_calculators": ["partner"]}})
    assert r.json()["access"]["tools_calculators"] == ["partner"] and r.json()["access_saved"] == ["tools_calculators"]
    assert customer.get("/api/tools").json()["tools"] == []
    assert customer.post("/api/tools/calc/emi", json={"amount": "10 lakh", "rate": 9, "tenure": 5}).status_code == 403
    assert "tools_calculators" not in customer.get("/api/auth/me").json()["features"]
    assert len(partner.get("/api/tools").json()["tools"]) == 4
    # nobody ticked: staff still see it
    admin.put("/api/admin/tools/settings", json={"access": {"tools_calculators": []}})
    assert partner.get("/api/tools").json()["tools"] == []
    assert len(admin.get("/api/tools").json()["tools"]) == 4
    # null goes back to the built-in rule; other tools' saved choices are kept
    admin.put("/api/admin/tools/settings", json={"access": {"tools_cibil": ["partner"]}})
    r = admin.put("/api/admin/tools/settings", json={"access": {"tools_calculators": None}})
    assert r.json()["access_saved"] == ["tools_cibil"] and r.json()["access"]["tools_calculators"] == ["banker", "customer", "partner"]
    assert len(customer.get("/api/tools").json()["tools"]) == 4


def test_lender_lists_are_open_to_every_type_and_an_admin_can_narrow_them(monkeypatch):
    monkeypatch.setattr(get_settings(), "account_types", "on")
    cust = {"role": "user", "account_type": "customer"}
    assert permissions.allowed(cust, "tools_company")                             # every tool for every type (2026-12-15)
    tool_settings.update({"access": {"tools_company": ["partner"]}})
    assert not permissions.allowed(cust, "tools_company")                         # Admin > Tools can still narrow it
    assert permissions.FEATURES["tools_company"] == permissions.EVERYONE          # the built-in rule is unchanged
    assert not permissions.allowed(cust, "rm_contacts")                           # only tools_* can be changed


def test_saved_values_reach_other_processes_within_the_cache_time(monkeypatch):
    monkeypatch.setattr(get_settings(), "tool_knowledge", "off")
    tool_settings.update({"tool_knowledge": "admin"})
    from app.services import knowledge
    assert knowledge.mode() == "admin"
    # another process: its cache still holds the old values until CACHE_TTL_S has passed
    tool_settings._cache.update(values={}, at=tool_settings.time.monotonic())
    assert knowledge.mode() == "off"
    tool_settings._cache.update(at=-1e9)
    assert knowledge.mode() == "admin"


def test_every_change_is_logged():
    admin = _client(role="admin")
    me_json = admin.get("/api/auth/me").json()
    me = (me_json.get("user") or me_json)["id"]
    admin.put("/api/admin/tools/settings", json={"tool_pincode": "admin"})
    admin.delete("/api/admin/tools/settings")
    acts = [(a["action"], a["detail"]) for a in accounts.recent_activity(20, user_id=me)]
    assert ("admin_tools_settings", "tool_pincode") in acts and ("admin_tools_settings_reset", "") in acts
