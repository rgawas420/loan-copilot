"""Voice v2 stage 6 (VOICE_V2_PLAN.md): Admin > AI Intelligence > Voice. Admins only; saved values apply over .env
for every reader of get_settings() (the voice routes, the app's config, the partner's defaults); invalid values store
nothing; the audit gets session starts / ends, permission and limit refusals, provider errors with latency, and
setting changes (which settings, never their values); usage and cost come from the ledger. Providers are the fakes of
tests/test_voice_service.py: no network, no paid call."""
import uuid

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app
from app.services import accounts, voice, voice_admin
from app.services.db import transaction
from tests.test_voice_service import _voice, _say, _user  # noqa: F401 - _voice: the fake providers, autouse

ADMIN_ROUTES = [("get", "/api/voice-admin/settings"), ("put", "/api/voice-admin/settings"),
                ("delete", "/api/voice-admin/settings"), ("get", "/api/voice-admin/providers"),
                ("get", "/api/voice-admin/usage"), ("get", "/api/voice-admin/audit")]


@pytest.fixture(autouse=True)
def _clean(monkeypatch, _voice):  # noqa: F811
    monkeypatch.setattr(get_settings(), "voice_v2", "on")
    voice_admin.reset()
    yield
    voice_admin.reset()                                   # the .env values again before monkeypatch puts its own back


def _admin():
    c = TestClient(app)
    u = c.post("/api/auth/register", json={"email": f"va-{uuid.uuid4().hex[:8]}@example.com", "name": "Voice Admin",
                                           "password": "correct-horse"}).json()["user"]
    accounts.update_user(u["id"], -1, role="admin")
    return c, u


def _events(kind=None, user_id=None):
    sql, args = "SELECT * FROM voice_events WHERE 1=1", []
    if kind:
        sql += " AND kind=?"
        args.append(kind)
    if user_id:
        sql += " AND user_id=?"
        args.append(user_id)
    with transaction() as db:
        return [dict(r) for r in db.execute(sql + " ORDER BY id", args)]


def test_only_admins_reach_voice_management():
    c, _ = _user(minutes=60)
    for method, path in ADMIN_ROUTES:
        r = getattr(c, method)(path, **({"json": {"voice_v2": "off"}} if method == "put" else {}))
        assert r.status_code == 403, (method, path, r.status_code)
    assert TestClient(app).get("/api/voice-admin/settings").status_code == 401
    a, _ = _admin()
    for method, path in ADMIN_ROUTES:
        r = getattr(a, method)(path, **({"json": {}} if method == "put" else {}))
        assert r.status_code == 200, (method, path, r.text)


def test_the_switch_and_rollout_apply_to_partners_at_once():
    a, admin = _admin()
    p, _ = _user(minutes=60)
    assert p.get("/api/voice/config").status_code == 200
    assert a.put("/api/voice-admin/settings", json={"voice_assistant": "off"}).status_code == 200
    assert p.get("/api/voice/config").status_code == 404                     # no voice for anyone
    assert get_settings().voice_assistant == "off"                            # every reader sees it
    a.put("/api/voice-admin/settings", json={"voice_assistant": "on", "voice_assistant_only": "admins"})
    assert p.get("/api/voice/config").status_code == 404
    assert a.get("/api/voice/config").status_code == 200                      # the admin is in the rollout
    a.put("/api/voice-admin/settings", json={"voice_assistant_only": ""})
    cfg = p.get("/api/voice/config").json()
    assert cfg["v2"] is True and cfg["max_session_s"] == 30 * 60
    a.put("/api/voice-admin/settings", json={"voice_v2": "off"})
    assert p.get("/api/voice/config").json()["v2"] is False
    got = a.delete("/api/voice-admin/settings").json()                       # reset: the .env values again
    assert got["settings"] == got["defaults"] and get_settings().voice_v2 == "on"


def test_session_and_talking_settings_reach_the_app():
    a, _ = _admin()
    p, _ = _user(minutes=60)
    chose, _ = _user(minutes=60)
    chose.put("/api/voice/settings", json={"hands_free": True})               # an explicit choice, equal to today's default
    a.put("/api/voice-admin/settings", json={"voice_max_session_min": 5, "voice_hands_free_allowed": False,
                                              "voice_default_hands_free": False, "voice_max_seconds": 30,
                                              "voice_tts_speakers": "Rahul, priya"})
    cfg = p.get("/api/voice/config").json()
    assert cfg["max_session_s"] == 300 and cfg["hands_free_allowed"] is False and cfg["max_seconds"] == 30
    assert cfg["prefs"]["hands_free"] is False                               # a partner who never chose: the new default
    assert chose.get("/api/voice/settings").json()["settings"]["hands_free"] is True   # a partner who chose keeps it
    assert voice.speakers() == ["rahul", "priya"]                            # the first is the default voice
    assert _say(p, seconds=45).json()["seconds"] <= 30                        # the longest utterance applies


@pytest.mark.parametrize("bad", [
    {"voice_stt_provider": "openai"}, {"voice_assistant": "maybe"}, {"voice_max_seconds": 5},
    {"voice_max_session_min": 1000}, {"voice_assistant_only": "not-an-email"}, {"voice_tts_speakers": "Priya!"},
    {"voice_tts_speakers": ""}, {"voice_stt_provider": "groq", "voice_stt_fallback": "groq"},
    {"voice_hands_free_allowed": "yes"}, {"voice_max_seconds": 40, "voice_stt_provider": "nobody"},
])
def test_invalid_values_store_nothing(bad):
    a, _ = _admin()
    before = a.get("/api/voice-admin/settings").json()["settings"]
    assert a.put("/api/voice-admin/settings", json=bad).status_code in (400, 422), bad
    assert a.get("/api/voice-admin/settings").json()["settings"] == before


def test_settings_changes_are_audited_without_their_values():
    a, admin = _admin()
    a.put("/api/voice-admin/settings", json={"voice_assistant_only": "ravi@example.com, meena@example.com",
                                              "voice_max_session_min": 20})
    row = _events("settings_changed", admin["id"])[-1]
    assert row["detail"] == "voice_assistant_only,voice_max_session_min"
    assert "example.com" not in row["detail"]                                # an email list is personal data
    a.put("/api/voice-admin/settings", json={"voice_max_session_min": 20})  # no change: no row
    assert len(_events("settings_changed", admin["id"])) == 1
    shown = a.get("/api/voice-admin/audit?kind=settings_changed").json()["events"][0]
    assert shown["user_email"] == admin["email"] and shown["label"] == "Settings changed"


def test_the_app_reports_sessions_and_refused_microphones():
    p, u = _user(minutes=60)
    assert p.post("/api/voice/events", json={"kind": "session_start", "detail": "chat"}).status_code == 200
    assert p.post("/api/voice/events", json={"kind": "session_end", "seconds": 95.5, "detail": "chat"}).status_code == 200
    assert p.post("/api/voice/events", json={"kind": "permission_denied", "detail": "blocked"}).status_code == 200
    assert [e["kind"] for e in _events(user_id=u["id"])] == ["session_start", "session_end", "permission_denied"]
    assert _events("session_end", u["id"])[0]["seconds"] == 95.5
    for kind in ("provider_error", "settings_changed", "anything"):          # the server's own kinds: not from the app
        assert p.post("/api/voice/events", json={"kind": kind}).status_code == 422
    get_settings().voice_v2 = "off"
    try:
        assert p.post("/api/voice/events", json={"kind": "session_start"}).status_code == 404
    finally:
        get_settings().voice_v2 = "on"


def test_provider_calls_errors_and_limit_refusals_are_audited(monkeypatch, _voice):  # noqa: F811
    p, u = _user(minutes=60)
    assert _say(p, seconds=4).status_code == 200
    ok = _events("stt", u["id"])
    assert len(ok) == 1 and ok[0]["provider"] == "groq" and ok[0]["ms"] is not None and ok[0]["seconds"] == 4.2

    def down(*a, **k):
        raise TimeoutError("slow")
    monkeypatch.setattr(voice, "groq_transcribe", down)
    assert _say(p, seconds=4).status_code == 503                             # no fallback key: unavailable
    err = _events("provider_error", u["id"])
    assert err[-1]["provider"] == "groq" and err[-1]["detail"] == "speech to text: TimeoutError"

    q, uq = _user()                                                          # the Free plan: no voice minutes
    r = _say(q, seconds=4)
    assert r.status_code == 402
    assert _events("limit_refused", uq["id"])[-1]["detail"] == "voice_not_in_plan"


def test_usage_and_providers_come_from_what_was_measured():
    a, _ = _admin()
    p, u = _user(minutes=60)
    before = a.get("/api/voice-admin/usage?hours=1").json()
    _say(p, seconds=4)
    p.post("/api/voice/events", json={"kind": "session_start"})
    p.post("/api/voice/events", json={"kind": "session_end", "seconds": 60})
    after = a.get("/api/voice-admin/usage?hours=1").json()
    assert after["calls"]["speech_to_text"] == before["calls"]["speech_to_text"] + 1
    assert round(after["input_seconds"] - before["input_seconds"], 1) == 4.2      # Groq's measured length
    assert after["sessions"]["ended"] == before["sessions"]["ended"] + 1
    assert after["cost_usd"] > before["cost_usd"]
    assert any(pl["voice_minutes"] == 60 for pl in after["plans"])
    prov = {x["provider"]: x for x in a.get("/api/voice-admin/providers?hours=1").json()["providers"]}
    assert prov["groq"]["key"] is True and prov["groq"]["role"] == "primary"
    assert prov["sarvam"]["key"] is False and prov["groq"]["health"]["calls"] >= 1
    assert prov["groq"]["health"]["latency_p50_ms"] is not None
    warn = a.get("/api/voice-admin/settings").json()["warnings"]
    assert any("paid voice" in w for w in warn)                              # Sarvam chosen, no key
