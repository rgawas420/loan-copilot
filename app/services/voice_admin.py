"""Admin > AI Intelligence > Voice (VOICE_V2_PLAN.md stage 6): voice settings over the .env defaults, the providers and
their health, usage and cost from the ledger, and the voice audit.

Settings   fields of app.core.config.Settings (VOICE_ASSISTANT, VOICE_V2, VOICE_STT_PROVIDER, ...). As in Admin > New
           Chat (app/services/chat_settings.py), refresh() writes the stored values onto the shared Settings object, at
           most once per CONF_TTL_S, so every reader of get_settings() sees them; app/services/voice.py calls it from
           is_on() and v2_on(), the first thing every voice route asks. It never runs at startup.
Audit      voice_events: session starts and ends (sent by the app), microphone permission refusals (the app), limit
           refusals, provider errors and each provider call's latency (the server), and admin setting changes. No audio,
           no words, no transcript: a kind, a provider, a duration, a code. Kept AUDIT_DAYS.
Usage      only what was measured: seconds heard and characters spoken from the ledger rows voice writes (with their
           configured prices), sessions and lengths from the audit. Nothing is estimated or invented."""
import json
import logging
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from app.core.config import get_settings
from app.services.db import iso, read, transaction

log = logging.getLogger(__name__)

ONLY = "only"                       # "", "admins" or comma-separated emails
SPEAKERS = "speakers"               # comma-separated voice names
SETTINGS = {
    "voice_assistant": (str, ("off", "on")),
    "voice_assistant_only": (ONLY,),
    "voice_v2": (str, ("off", "on")),
    "voice_stt_provider": (str, ("groq", "sarvam")),
    "voice_stt_fallback": (str, ("", "groq", "sarvam")),
    "voice_tts_provider": (str, ("sarvam", "browser")),
    "voice_tts_speakers": (SPEAKERS,),
    "voice_max_seconds": (int, 10, 120),
    "voice_max_session_min": (int, 0, 240),
    "voice_default_hands_free": (bool,),
    "voice_hands_free_allowed": (bool,),
}
CONF_TTL_S = 5.0
AUDIT_DAYS = 90
_SCHEMA = """
CREATE TABLE IF NOT EXISTS voice_settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS voice_events(id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, user_id INTEGER,
    kind TEXT NOT NULL, provider TEXT NOT NULL DEFAULT '', ms INTEGER, seconds REAL, detail TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS voice_events_ts ON voice_events(ts);
CREATE INDEX IF NOT EXISTS voice_events_kind ON voice_events(kind, ts);
"""
# what the app may report (POST /api/voice/events); the rest are written by the server itself
CLIENT_KINDS = ("session_start", "session_end", "permission_denied")
KINDS = CLIENT_KINDS + ("limit_refused", "provider_error", "stt", "tts", "settings_changed")
LABELS = {"session_start": "Session started", "session_end": "Session ended",
          "permission_denied": "Microphone permission refused", "limit_refused": "Refused by a limit",
          "provider_error": "Provider error", "stt": "Speech to text", "tts": "Text to speech",
          "settings_changed": "Settings changed"}

_lock = threading.Lock()
_owner: list = [None]
_env: dict = {}
_read_at = [0.0]


class VoiceAdminError(Exception):
    pass


def init_db() -> None:
    with read() as c:
        c.executescript(_SCHEMA)


# ------------------------------------------------------------------ settings
def _snapshot(s) -> dict:
    if _owner[0] != id(s):
        _env.clear()
        _owner[0] = id(s)
    return _env


def defaults() -> dict:
    s = get_settings()
    with _lock:
        env = _snapshot(s)
        return {k: env[k] if k in env else getattr(s, k) for k in SETTINGS}


def stored() -> dict:
    with read() as c:
        c.executescript(_SCHEMA)
        return {r["key"]: json.loads(r["value"]) for r in c.execute("SELECT key, value FROM voice_settings")
                if r["key"] in SETTINGS}


def conf() -> dict:
    return {**defaults(), **stored()}


def _apply(values: dict) -> None:
    s = get_settings()
    with _lock:
        env = _snapshot(s)
        for k in [k for k in env if k not in values]:
            object.__setattr__(s, k, env.pop(k))
        for k, v in values.items():
            if k not in env:
                env[k] = getattr(s, k)
            object.__setattr__(s, k, v)


def refresh(force: bool = False) -> None:
    """The stored values onto the shared Settings object (at most once per CONF_TTL_S). Never raises."""
    if not force and time.monotonic() - _read_at[0] < CONF_TTL_S and _owner[0] == id(get_settings()):
        return
    _read_at[0] = time.monotonic()                            # first: a failing database is not asked on every call
    try:
        _apply(stored())
    except Exception:                                         # noqa: BLE001 - voice must not fail over this
        log.exception("Voice settings could not be read")


def _clean(k: str, v):
    spec = SETTINGS[k]
    kind = spec[0]
    if kind is bool:
        if not isinstance(v, bool):
            raise VoiceAdminError(f"{k} must be true or false.")
        return v
    if kind == ONLY:
        v = re.sub(r"\s+", "", str(v or "")).lower()
        if v in ("", "admins"):
            return v
        emails = [e for e in v.split(",") if e]
        if not emails or len(v) > 2000 or not all(re.fullmatch(r"[^@,\s]+@[^@,\s]+\.[^@,\s]+", e) for e in emails):
            raise VoiceAdminError("Who gets voice: empty (everyone), \"admins\", or email addresses separated by commas.")
        return ",".join(dict.fromkeys(emails))
    if kind == SPEAKERS:
        names = [x.strip().lower() for x in str(v or "").split(",") if x.strip()]
        if not 1 <= len(names) <= 10 or not all(re.fullmatch(r"[a-z][a-z0-9_-]{1,30}", x) for x in names):
            raise VoiceAdminError("Voices: 1 to 10 names separated by commas (the first is the default).")
        return ",".join(dict.fromkeys(names))
    if kind is str:
        v = "" if v is None else str(v).strip().lower()
        if v not in spec[1]:
            raise VoiceAdminError(f"{k} must be one of: {', '.join(x or '(none)' for x in spec[1])}.")
        return v
    if isinstance(v, bool):
        raise VoiceAdminError(f"{k} must be a whole number.")
    try:
        v = int(v)
    except (TypeError, ValueError):
        raise VoiceAdminError(f"{k} must be a whole number.")
    if not spec[1] <= v <= spec[2]:
        raise VoiceAdminError(f"{k} must be between {spec[1]} and {spec[2]}.")
    return v


def update(values: dict, admin_id: Optional[int] = None) -> dict:
    """Validate (all or nothing), store, apply here at once, and audit which settings changed (not their values:
    an email list is personal data)."""
    clean = {k: _clean(k, v) for k, v in values.items() if k in SETTINGS}
    before = conf()
    after = {**before, **clean}
    if after["voice_stt_fallback"] and after["voice_stt_fallback"] == after["voice_stt_provider"]:
        raise VoiceAdminError("The fallback must differ from the speech-to-text provider.")
    changed = sorted(k for k, v in clean.items() if before.get(k) != v)
    if clean:
        init_db()
        with transaction() as c:
            for k, v in clean.items():
                c.execute("INSERT INTO voice_settings(key, value) VALUES (?,?) "
                          "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (k, json.dumps(v)))
    refresh(force=True)
    if changed:
        event("settings_changed", admin_id, detail=",".join(changed))
    return conf()


def reset(admin_id: Optional[int] = None) -> dict:
    init_db()
    with transaction() as c:
        c.execute("DELETE FROM voice_settings")
    refresh(force=True)
    event("settings_changed", admin_id, detail="reset to .env defaults")
    return conf()


def limits() -> dict:
    out = {}
    for k, spec in SETTINGS.items():
        if spec[0] is int:
            out[k] = {"min": spec[1], "max": spec[2]}
        elif spec[0] is str:
            out[k] = {"choices": list(spec[1])}
    return out


def warnings(values: Optional[dict] = None) -> List[str]:
    """What will not work as set (a provider chosen without its key, voice on without speech to text)."""
    v = values or conf()
    s = get_settings()
    keys = {"groq": bool(s.voice_groq_api_key or s.groq_api_key), "sarvam": bool(s.sarvam_api_key)}
    out = []
    if not keys.get(v["voice_stt_provider"]):
        out.append(f"Speech to text is set to {v['voice_stt_provider']}, but its API key is not set on the server.")
    if v["voice_stt_fallback"] and not keys.get(v["voice_stt_fallback"]):
        out.append(f"The fallback {v['voice_stt_fallback']} has no API key: it will be skipped.")
    if v["voice_tts_provider"] == "sarvam" and not keys["sarvam"]:
        out.append("The paid voice (Sarvam) has no API key: partners hear their device's own voice.")
    if v["voice_assistant"] == "on" and not any(keys.values()):
        out.append("Voice is on, but no speech-to-text key is set: every spoken question will fail.")
    if v["voice_v2"] == "on" and v["voice_assistant"] != "on":
        out.append("Voice v2 needs voice to be on.")
    return out


# ------------------------------------------------------------------ audit
def event(kind: str, user_id: Optional[int] = None, provider: str = "", ms: Optional[float] = None,
          seconds: Optional[float] = None, detail: str = "") -> None:
    """One audit row. Never raises: voice must work even when the audit cannot be written."""
    if kind not in KINDS:
        return
    try:
        init_db()
        with transaction() as c:
            c.execute("INSERT INTO voice_events(ts, user_id, kind, provider, ms, seconds, detail) VALUES (?,?,?,?,?,?,?)",
                      (iso(datetime.now(timezone.utc)), user_id, kind, (provider or "")[:20],
                       None if ms is None else int(ms), None if seconds is None else round(float(seconds), 1),
                       (detail or "")[:200]))
    except Exception:                                         # noqa: BLE001
        log.exception("Voice audit row could not be written")


def audit(kind: str = "", limit: int = 200, hours: Optional[int] = None) -> List[dict]:
    """Newest first, with the account's name and email (admins only see this)."""
    init_db()
    sql, args = "SELECT e.*, u.name AS user_name, u.email AS user_email FROM voice_events e " \
                "LEFT JOIN users u ON u.id = e.user_id WHERE 1=1", []
    if kind:
        sql += " AND e.kind=?"
        args.append(kind)
    if hours:
        sql += " AND e.ts>=?"
        args.append(iso(datetime.now(timezone.utc) - timedelta(hours=hours)))
    with transaction() as c:
        c.execute("DELETE FROM voice_events WHERE ts<?",                       # retention
                  (iso(datetime.now(timezone.utc) - timedelta(days=AUDIT_DAYS)),))
        rows = c.execute(sql + " ORDER BY e.id DESC LIMIT ?", (*args, max(1, min(int(limit), 1000)))).fetchall()
    return [{"id": r["id"], "ts": r["ts"], "kind": r["kind"], "label": LABELS.get(r["kind"], r["kind"]),
             "provider": r["provider"], "ms": r["ms"], "seconds": r["seconds"], "detail": r["detail"],
             "user_id": r["user_id"], "user_name": r["user_name"], "user_email": r["user_email"]} for r in rows]


# ------------------------------------------------------------------ providers and usage
def _pct(xs: list, p: float) -> Optional[int]:
    if not xs:
        return None
    xs = sorted(xs)
    return int(xs[min(len(xs) - 1, int(round(p * (len(xs) - 1))))])


def providers(hours: int = 24) -> List[dict]:
    """Each provider: what it does here, whether its key is set, its languages, and its health in the period."""
    s = get_settings()
    v = conf()
    since = iso(datetime.now(timezone.utc) - timedelta(hours=hours))
    rows = [
        {"provider": "groq", "name": "Groq Whisper", "does": "Speech to text", "model": s.voice_stt_model,
         "key": bool(s.voice_groq_api_key or s.groq_api_key), "languages": ["English", "Hinglish", "Hindi", "Marathi"],
         "role": "primary" if v["voice_stt_provider"] == "groq" else "fallback" if v["voice_stt_fallback"] == "groq" else "off",
         "kinds": ("stt",)},
        {"provider": "sarvam", "name": "Sarvam", "does": "Speech to text and the paid voice",
         "model": f"saaras:v4 / {s.voice_tts_model}", "key": bool(s.sarvam_api_key),
         "languages": ["English (India)", "Hindi", "Marathi"],
         "role": ", ".join(x for x in [
             "speech to text" if v["voice_stt_provider"] == "sarvam" else
             "speech-to-text fallback" if v["voice_stt_fallback"] == "sarvam" else "",
             "voice" if v["voice_tts_provider"] == "sarvam" else ""] if x) or "off",
         "kinds": ("stt", "tts")},
        {"provider": "browser", "name": "Device voice", "does": "Text to speech on the partner's device (no cost)",
         "model": "", "key": True, "languages": ["Whatever the device has (Marathi often missing)"],
         "role": "voice" if v["voice_tts_provider"] == "browser" else "used when the paid voice fails", "kinds": ()},
    ]
    init_db()
    with read() as c:
        for p in rows:
            name, kinds = p["provider"], p.pop("kinds")
            lat = [r["ms"] for r in c.execute(
                f"SELECT ms FROM voice_events WHERE provider=? AND ts>=? AND ms IS NOT NULL AND kind IN "
                f"({','.join('?' * len(kinds)) or 'NULL'})", (name, since, *kinds))] if kinds else []
            err = c.execute("SELECT COUNT(*) n, MAX(ts) last FROM voice_events WHERE provider=? AND kind='provider_error' "
                            "AND ts>=?", (name, since)).fetchone()
            last = c.execute("SELECT ts, detail FROM voice_events WHERE provider=? AND kind='provider_error' "
                             "ORDER BY id DESC LIMIT 1", (name,)).fetchone()
            p["health"] = {"calls": len(lat), "errors": err["n"], "latency_p50_ms": _pct(lat, 0.5),
                           "latency_p95_ms": _pct(lat, 0.95),
                           "last_error": {"ts": last["ts"], "detail": last["detail"]} if last else None}
    return rows


def usage(hours: int = 24) -> dict:
    """Sessions and people from the audit; seconds, characters and cost from the ledger (feature "voice")."""
    from app.services import billing
    from app.services.voice import FEATURE, STT_UNIT, TTS_CHARS_PER_SECOND, TTS_UNIT
    since = iso(datetime.now(timezone.utc) - timedelta(hours=hours))
    init_db()
    with read() as c:
        ends = c.execute("SELECT seconds FROM voice_events WHERE kind='session_end' AND ts>=?", (since,)).fetchall()
        starts = c.execute("SELECT COUNT(*) n FROM voice_events WHERE kind='session_start' AND ts>=?", (since,)).fetchone()
        people = c.execute("SELECT COUNT(DISTINCT user_id) n FROM (SELECT user_id FROM voice_events WHERE ts>=? AND "
                           "kind IN ('session_start','session_end','stt','tts') UNION SELECT user_id FROM usage_ledger "
                           "WHERE feature=? AND created>=?) AS who WHERE user_id IS NOT NULL",
                           (since, FEATURE, since)).fetchone()
        by = {r["unit"]: r for r in c.execute(
            "SELECT unit, COUNT(*) calls, COALESCE(SUM(units),0) units, COALESCE(SUM(total_cost),0) cost "
            "FROM usage_ledger WHERE feature=? AND created>=? GROUP BY unit", (FEATURE, since))}
        prov = c.execute("SELECT provider, model, unit, COUNT(*) calls, COALESCE(SUM(units),0) units, "
                         "COALESCE(SUM(total_cost),0) cost FROM usage_ledger WHERE feature=? AND created>=? "
                         "GROUP BY provider, model, unit ORDER BY SUM(total_cost) DESC", (FEATURE, since)).fetchall()
        kinds = {r["kind"]: r["n"] for r in c.execute(
            "SELECT kind, COUNT(*) n FROM voice_events WHERE ts>=? GROUP BY kind", (since,))}
    lengths = [r["seconds"] for r in ends if r["seconds"] is not None]
    stt, tts = by.get(STT_UNIT), by.get(TTS_UNIT)
    calls = kinds.get("stt", 0) + kinds.get("tts", 0) + kinds.get("provider_error", 0)
    plans = [{"name": p["name"], "voice_minutes": int(p.get("voice_minutes") or 0), "active": bool(p.get("is_active", True))}
             for p in billing.list_plans(include_inactive=True, admin=True)]
    return {
        "hours": hours,
        "sessions": {"started": starts["n"], "ended": len(ends),
                     "average_seconds": round(sum(lengths) / len(lengths), 1) if lengths else None,
                     "longest_seconds": max(lengths) if lengths else None},
        "active_users": people["n"],
        "input_seconds": round(stt["units"], 1) if stt else 0,
        "output_chars": int(tts["units"]) if tts else 0,
        "output_seconds": round(tts["units"] / TTS_CHARS_PER_SECOND, 1) if tts else 0,
        "cost_usd": round(sum(r["cost"] for r in by.values()), 4),
        "calls": {"speech_to_text": stt["calls"] if stt else 0, "text_to_speech": tts["calls"] if tts else 0},
        "error_rate": round(kinds.get("provider_error", 0) / calls, 3) if calls else None,
        "refusals": {"limits": kinds.get("limit_refused", 0), "permission": kinds.get("permission_denied", 0)},
        "providers": [{"provider": r["provider"], "model": r["model"], "unit": r["unit"], "calls": r["calls"],
                       "units": round(r["units"], 1), "cost_usd": round(r["cost"], 4)} for r in prov],
        "plans": plans,
    }
