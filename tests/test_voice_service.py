"""Voice stage 1 (app/services/voice.py, app/api/voice.py): the switch and rollout, plan voice minutes, the AI
budget and seat allowance, provider fallback, metering into the ledger, and privacy. Providers are fakes: no network,
no paid call."""
import logging
import uuid

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app
from app.services import accounts, billing, spend, usage, voice
from app.services.db import transaction

FX = 100.0
AUDIO = b"\x1aE\xdf\xa3" + b"\x00" * 2000            # bytes that look like a small WebM file; never decoded here


@pytest.fixture(autouse=True)
def _voice(monkeypatch):
    billing.update_settings({"usd_to_inr": FX})
    s = get_settings()
    for k, v in {"voice_assistant": "on", "voice_assistant_only": "", "sarvam_api_key": "", "groq_api_key": "test-groq",
                 "voice_stt_provider": "groq",
                 "voice_stt_fallback": "sarvam", "voice_tts_provider": "sarvam", "voice_tts_speakers": "priya,rahul",
                 "voice_groq_usd_per_hour": 0.111, "voice_sarvam_stt_inr_per_hour": 30.0,
                 "voice_sarvam_tts_inr_per_10k_chars": 30.0, "voice_max_seconds": 60, "voice_max_upload_kb": 2048,
                 "voice_tts_max_chars": 2500}.items():
        monkeypatch.setattr(s, k, v)
    calls = {"groq": 0, "sarvam_stt": 0, "sarvam_tts": 0}

    def groq(audio, filename, ctype, language=None):
        calls["groq"] += 1
        return "Net salary is 45,000 per month.", 4.2

    def sarvam_stt(audio, filename, ctype, language=None):
        calls["sarvam_stt"] += 1
        return "Customer ka salary 50,000 hai"

    def sarvam_tts(text, speaker, language=None):
        calls["sarvam_tts"] += 1
        calls["speaker"] = speaker
        return b"ID3fake-mp3"

    monkeypatch.setattr(voice, "groq_transcribe", groq)
    monkeypatch.setattr(voice, "sarvam_transcribe", sarvam_stt)
    monkeypatch.setattr(voice, "sarvam_speak", sarvam_tts)
    return calls


def _user(minutes=None, **plan_kw):
    """An ordinary account (the first account of a run becomes admin: skip it), on a plan with these voice minutes
    (None: the default Free plan)."""
    for _ in range(3):
        c = TestClient(app)
        r = c.post("/api/auth/register", json={"email": f"voice-{uuid.uuid4().hex[:8]}@example.com", "name": "Voice",
                                               "password": "correct-horse"})
        u = r.json()["user"]
        if u["role"] != "admin":
            break
    if minutes is not None:
        plan = billing.save_plan({"name": f"V{uuid.uuid4().hex[:6]}", "price_minor": 99_900, "token_limit": 100_000,
                                  "requests_per_minute": 1000, "max_concurrent": 100, "voice_minutes": minutes, **plan_kw})
        billing.assign_plan(u["id"], plan["id"])
    return c, u


def _say(c, seconds=4, ctype="audio/webm"):
    return c.post("/api/voice/transcribe", files={"file": ("speech.webm", AUDIO, ctype)}, data={"seconds": str(seconds)})


def _voice_rows(user_id):
    with transaction() as c:
        return [dict(r) for r in c.execute("SELECT * FROM usage_ledger WHERE user_id=? AND feature='voice' ORDER BY id",
                                           (user_id,))]


# ------------------------------------------------------------------ switch and rollout
def test_switch_off_every_route_is_absent(monkeypatch, _voice):
    monkeypatch.setattr(get_settings(), "voice_assistant", "off")
    c, u = _user(minutes=60)
    assert c.get("/api/voice/config").status_code == 404
    assert _say(c).status_code == 404
    assert c.post("/api/voice/speak", json={"text": "Hello"}).status_code == 404
    assert _voice["groq"] == 0 and _voice["sarvam_tts"] == 0 and not _voice_rows(u["id"])


def test_logged_out_is_refused():
    assert TestClient(app).get("/api/voice/config").status_code == 401


def test_rollout_admins_only(monkeypatch):
    monkeypatch.setattr(get_settings(), "voice_assistant_only", "admins")
    c, u = _user(minutes=60)
    assert u.get("role") != "admin"
    assert c.get("/api/voice/config").status_code == 404
    assert voice.allowed({**u, "role": "admin"})


def test_rollout_by_email(monkeypatch):
    c, u = _user(minutes=60)
    monkeypatch.setattr(get_settings(), "voice_assistant_only", f"someone@example.com, {u['email'].upper()}")
    assert c.get("/api/voice/config").status_code == 200
    assert not voice.allowed({"email": "other@example.com"})


# ------------------------------------------------------------------ plans and minutes
def test_seeded_plans_carry_the_decided_minutes():
    plans = {p["code"]: p for p in billing.list_plans(include_inactive=True, admin=True)}
    assert plans["free"]["voice_minutes"] == 0
    assert (plans["starter"]["voice_minutes"], plans["pro"]["voice_minutes"], plans["business"]["voice_minutes"]) \
        == (60, 300, 1000)


def test_free_plan_has_no_voice(_voice):
    c, u = _user()                                        # the default Free plan
    cfg = c.get("/api/voice/config").json()
    assert cfg["in_plan"] is False and cfg["minutes"] == 0
    r = _say(c)
    assert r.status_code == 402 and r.json()["detail"]["code"] == "voice_not_in_plan"
    assert _voice["groq"] == 0 and not _voice_rows(u["id"])


def test_minutes_are_counted_and_run_out(_voice):
    c, u = _user(minutes=1)                               # 60 seconds
    assert _say(c).json()["text"] == "Net salary is 45,000 per month."
    cfg = c.get("/api/voice/config").json()
    assert cfg["used_seconds"] == 4.2 and cfg["left_seconds"] == 55.8
    ticket = voice.admit(u, 0.0)                          # use the rest: 56 seconds more
    voice._record(ticket, "speech_to_text", "groq", "whisper-large-v3", 0.0, 56, voice.STT_UNIT)
    r = _say(c)
    assert r.status_code == 402 and r.json()["detail"]["code"] == "voice_minutes_used"
    assert _voice["groq"] == 1


def test_limits_off_means_no_minute_limit(monkeypatch, _voice):
    c, u = _user()                                        # Free plan, but plan limits are off
    monkeypatch.setattr(get_settings(), "plan_limits_enabled", False)
    assert c.get("/api/voice/config").json()["minutes"] is None
    assert _say(c).status_code == 200


def test_admin_can_set_voice_minutes_on_a_plan():
    admin, au = _user()
    accounts.update_user(au["id"], -1, role="admin")
    plan = billing.save_plan({"name": f"A{uuid.uuid4().hex[:6]}", "token_limit": 1000})
    assert plan["voice_minutes"] == 0
    r = admin.put(f"/api/admin/billing/plans/{plan['id']}", json={"voice_minutes": 120})
    assert r.status_code == 200, r.text
    assert next(p for p in billing.list_plans(True, admin=True) if p["id"] == plan["id"])["voice_minutes"] == 120
    assert admin.put(f"/api/admin/billing/plans/{plan['id']}", json={"voice_minutes": -1}).status_code == 422
    with pytest.raises(billing.BillingError):
        billing.save_plan({"voice_minutes": -1}, plan["id"])


# ------------------------------------------------------------------ money
def test_listening_is_metered_in_the_ledger_and_budget(_voice):
    c, u = _user(minutes=60)
    with transaction() as db:
        before = spend.spent(db)
    r = _say(c, seconds=30)
    assert r.status_code == 200 and r.json() == {"text": "Net salary is 45,000 per month.", "seconds": 4.2,
                                                 "provider": "groq", "warning": None}
    [row] = _voice_rows(u["id"])
    # Groq's measured 4.2 s are the minutes; the charge is Groq's 10-second minimum
    assert (row["provider"], row["model"], row["purpose"], row["unit"], row["units"]) == \
        ("groq", "whisper-large-v3", "speech_to_text", "audio_s", 4.2)
    assert row["total_tokens"] == 0 and row["billed_to"] == "plan"
    assert row["total_cost"] == pytest.approx(10 / 3600 * 0.111, abs=1e-8)
    assert row["cost_inr"] == pytest.approx(10 / 3600 * 0.111 * FX, abs=1e-6)      # rupees kept to 6 decimals
    with transaction() as db:
        assert spend.spent(db) == pytest.approx(before + row["cost_inr"])


def test_voice_adds_no_tokens_to_a_token_plan(_voice):
    c, u = _user(minutes=60)
    _say(c)
    with transaction() as db:
        sub = billing.current(db, u["id"])
        used = usage._period_used(db, sub["id"], sub["current_period_start"])
    assert used["total_tokens"] == 0 and used["cost"] > 0


def test_seat_rupee_allowance_used_up_blocks_voice(_voice):
    c, u = _user(minutes=60, ai_allowance_minor=100, token_limit=1)     # Rs 1 of AI cost per seat
    ticket = voice.admit(u, 0.0)
    voice._record(ticket, "speech_to_text", "groq", "whisper-large-v3", 2.0 / FX, 1, voice.STT_UNIT)   # Rs 2
    r = _say(c)
    assert r.status_code == 402 and r.json()["detail"]["code"] == "quota_exceeded"


def test_ai_budget_reached_refuses_before_any_provider_call(monkeypatch, _voice):
    c, u = _user(minutes=60)

    def full(db, estimate):
        raise usage.QuotaError(503, spend.SpendCapReached.code, spend.user_message())
    monkeypatch.setattr(spend, "admit", full)
    r = _say(c)
    assert r.status_code == 503 and r.json()["detail"]["code"] == "ai_budget_reached"
    assert c.post("/api/voice/speak", json={"text": "Hello"}).status_code in (503,)
    assert _voice["groq"] == 0 and _voice["sarvam_tts"] == 0


# ------------------------------------------------------------------ providers
def test_groq_failure_falls_back_to_sarvam(monkeypatch, _voice):
    monkeypatch.setattr(get_settings(), "sarvam_api_key", "test-key")

    def down(*a):
        raise RuntimeError("Groq is down")
    monkeypatch.setattr(voice, "groq_transcribe", down)
    c, u = _user(minutes=60)
    r = _say(c, seconds=7)
    assert r.json() == {"text": "Customer ka salary 50,000 hai", "seconds": 7.0, "provider": "sarvam", "warning": None}
    [row] = _voice_rows(u["id"])                          # billed once, by the provider that answered
    assert (row["provider"], row["units"]) == ("sarvam", 7.0)
    assert row["cost_inr"] == pytest.approx(7 / 3600 * 30.0, abs=1e-6)


def test_client_seconds_are_clamped(monkeypatch, _voice):
    """Sarvam does not measure the audio: the browser's figure is used, within 1 s .. voice_max_seconds."""
    monkeypatch.setattr(get_settings(), "sarvam_api_key", "test-key")
    monkeypatch.setattr(voice, "groq_transcribe", lambda *a: (_ for _ in ()).throw(RuntimeError("down")))
    c, u = _user(minutes=600)
    assert _say(c, seconds=3000).json()["seconds"] == 60.0      # never more than voice_max_seconds
    assert _say(c, seconds=0).json()["seconds"] == 1.0


def test_every_provider_down_is_one_plain_message_and_no_charge(monkeypatch, _voice):
    monkeypatch.setattr(voice, "groq_transcribe", lambda *a: (_ for _ in ()).throw(RuntimeError("down")))
    c, u = _user(minutes=60)                              # no Sarvam key: no fallback, and it is not even tried
    r = _say(c)
    assert r.status_code == 503 and r.json()["detail"] == {"code": "voice_unavailable", "message": voice.UNAVAILABLE}
    assert not _voice_rows(u["id"]) and _voice["sarvam_stt"] == 0


def test_no_speech_key_at_all_is_unavailable(monkeypatch, _voice):
    monkeypatch.setattr(get_settings(), "groq_api_key", "")
    c, u = _user(minutes=60)
    assert _say(c).json()["detail"]["code"] == "voice_unavailable"
    assert _voice["groq"] == 0 and _voice["sarvam_stt"] == 0


def test_upload_checks(_voice):
    c, u = _user(minutes=60)
    assert _say(c, ctype="text/plain").status_code == 415
    empty = c.post("/api/voice/transcribe", files={"file": ("s.webm", b"", "audio/webm")})
    assert empty.status_code == 400 and empty.json()["detail"]["code"] == "voice_empty"
    big = c.post("/api/voice/transcribe", files={"file": ("s.webm", b"\x00" * (2048 * 1024 + 10), "audio/webm")})
    assert big.status_code == 413
    assert _say(c, ctype="audio/webm;codecs=opus").status_code == 200
    assert _voice["groq"] == 1


# ------------------------------------------------------------------ speaking
def test_no_paid_voice_means_the_device_voice_and_no_charge(_voice):
    c, u = _user(minutes=60)                              # no Sarvam key
    cfg = c.get("/api/voice/config").json()
    assert cfg["premium_voice"] is False and cfg["speakers"] == []
    r = c.post("/api/voice/speak", json={"text": "Three lenders match."})
    assert r.status_code == 503 and r.json()["detail"]["code"] == "use_browser_voice"
    assert _voice["sarvam_tts"] == 0 and not _voice_rows(u["id"])


def test_paid_voice_is_spoken_and_metered(monkeypatch, _voice):
    monkeypatch.setattr(get_settings(), "sarvam_api_key", "test-key")
    c, u = _user(minutes=60)
    cfg = c.get("/api/voice/config").json()
    assert cfg["premium_voice"] and cfg["speakers"] == ["priya", "rahul"] and cfg["default_speaker"] == "priya"
    text = "Three lenders match. Indicative only. Not a sanction."
    r = c.post("/api/voice/speak", json={"text": text, "speaker": "rahul"})
    assert r.status_code == 200 and r.content == b"ID3fake-mp3" and r.headers["content-type"] == "audio/mpeg"
    assert _voice["speaker"] == "rahul"
    [row] = _voice_rows(u["id"])
    assert (row["provider"], row["purpose"], row["unit"], row["units"]) == ("sarvam", "text_to_speech", "chars", len(text))
    assert row["cost_inr"] == pytest.approx(len(text) / 10_000 * 30.0)
    assert c.get("/api/voice/config").json()["used_seconds"] == pytest.approx(round(len(text) / 15, 1))
    c.post("/api/voice/speak", json={"text": "Hello", "speaker": "not-a-voice"})
    assert _voice["speaker"] == "priya"                   # an unknown speaker gets the default


def test_paid_voice_failure_falls_back_to_device_voice_without_charge(monkeypatch, _voice):
    monkeypatch.setattr(get_settings(), "sarvam_api_key", "test-key")
    monkeypatch.setattr(voice, "sarvam_speak", lambda *a: (_ for _ in ()).throw(RuntimeError("Sarvam is down")))
    c, u = _user(minutes=60)
    r = c.post("/api/voice/speak", json={"text": "Hello"})
    assert r.status_code == 503 and r.json()["detail"]["code"] == "use_browser_voice"
    assert not _voice_rows(u["id"])


def test_speech_length_limit(monkeypatch, _voice):
    monkeypatch.setattr(get_settings(), "sarvam_api_key", "test-key")
    c, u = _user(minutes=60)
    r = c.post("/api/voice/speak", json={"text": "a" * 2501})
    assert r.status_code == 413 and _voice["sarvam_tts"] == 0


# ------------------------------------------------------------------ stage 7: admin views
def test_admin_overview_counts_voice_minutes_and_cost(monkeypatch, _voice):
    monkeypatch.setattr(get_settings(), "sarvam_api_key", "test-key")
    before = usage.admin_overview()["voice"]
    c, u = _user(minutes=60)
    _say(c)                                               # 4.2 s heard (charged 10 s)
    text = "Three lenders match."                         # 20 characters spoken: 20 / 15 s
    c.post("/api/voice/speak", json={"text": text})
    v = usage.admin_overview()["voice"]
    assert v["calls"] - before["calls"] == 2
    assert v["heard_s"] - before["heard_s"] == pytest.approx(4.2)
    assert v["spoken_chars"] - before["spoken_chars"] == len(text)
    assert v["minutes"] - before["minutes"] == pytest.approx((4.2 + len(text) / 15) / 60, abs=0.11)
    expected = 10 / 3600 * 0.111 * FX + len(text) / 10_000 * 30
    assert v["cost_inr"] - before["cost_inr"] == pytest.approx(expected, abs=0.02)
    feats = {f["feature"]: f for f in usage.admin_overview()["features"]}
    assert feats["voice"]["label"] == "Voice" and feats["voice"]["total_tokens"] == 0


def test_spoken_answers_are_marked_in_answer_monitoring(monkeypatch):
    from app.services import answer_log
    monkeypatch.setattr(answer_log, "should_log", lambda uid, source: True)
    monkeypatch.setattr(answer_log, "_maybe_judge", lambda *a: None)
    c, u = _user()
    spoken = answer_log.record(u, "chat", "answer", "What LTV does Sample Lender A give?", "80%.", mode="kb", via="voice")
    typed = answer_log.record(u, "chat", "answer", "What LTV does Sample Lender A give?", "80%.", mode="kb")
    with transaction() as db:
        rows = dict(db.execute("SELECT id, via FROM answer_log WHERE id IN (?,?)", (spoken, typed)).fetchall())
    assert rows == {spoken: "voice", typed: ""}
    admin = {"id": u["id"], "name": "Admin", "role": "admin"}
    assert answer_log.answer(spoken, admin)["via"] == "voice"          # what the Answer quality detail shows


def test_only_known_via_values_are_accepted(_voice):
    c, u = _user(minutes=60)
    r = c.post("/api/chat/stream", json={"mode": "kb", "question": "What LTV?", "via": "telepathy"})
    assert r.status_code == 422
    r = c.post("/api/doc-chat/sessions/none/ask", json={"question": "What LTV?", "via": "telepathy"})
    assert r.status_code in (404, 422)


# ------------------------------------------------------------------ privacy
def test_transcripts_and_audio_are_never_logged(monkeypatch, caplog, _voice):
    monkeypatch.setattr(get_settings(), "sarvam_api_key", "test-key")
    c, u = _user(minutes=60)
    with caplog.at_level(logging.DEBUG):
        _say(c)
        monkeypatch.setattr(voice, "groq_transcribe", lambda *a: (_ for _ in ()).throw(RuntimeError("down")))
        _say(c)                                           # the fallback path logs the failure
    text = caplog.text
    assert "45,000" not in text and "50,000" not in text and "Customer ka" not in text
    assert "speech to text failed on groq (RuntimeError)" in text
