"""Each account's voice settings (VOICE_V2_PLAN.md stage 2): how 9paisa sounds and how a voice conversation runs.

Kept on the account so they follow the partner to another device. What belongs to one device (the microphone, the
speaker / headphones, the device's own voice) is kept in that browser instead, because those ids mean nothing on
another one. The language is the account's language preference (app/services/multilingual.py), not repeated here.

Only values the app can honour are accepted: the voice must be one of the paid voices the server offers (VOICE_TTS_
SPEAKERS, and only when the paid voice is on); anything else is refused, never stored."""
import json
from typing import Optional

from app.services.db import iso, now, read, transaction

SCHEMA = ("CREATE TABLE IF NOT EXISTS voice_prefs(user_id INTEGER PRIMARY KEY, prefs TEXT NOT NULL DEFAULT '{}', "
          "updated TEXT NOT NULL)")

# key: (type, default, lowest, highest) for numbers; (bool, default) for switches
SPEC = {
    "rate": (float, 1.0, 0.7, 1.5),          # speaking speed (1 = normal)
    "volume": (float, 1.0, 0.0, 1.0),
    "autoplay": (bool, True),                # say answers aloud (off: shown and in the transcript only)
    "transcript": (bool, True),              # the transcript open on the voice screen
    "hands_free": (bool, True),              # off: hold to talk
    "interrupt": (bool, True),               # talking over an answer stops it
    "auto_listen": (bool, True),             # off: after an answer, voice pauses until Resume
    "idle_stop_s": (int, 0, 0, 900),         # end voice after this long with nothing said (0 = never; else 30-900)
}
DEFAULTS = {k: v[1] for k, v in SPEC.items()} | {"speaker": None}


class PrefsError(ValueError):
    pass


def init_db() -> None:
    with read() as c:
        c.executescript(SCHEMA + ";")


def get(user_id: int) -> dict:
    """The account's settings over the defaults (a key no longer known is ignored)."""
    init_db()
    with read() as c:
        r = c.execute("SELECT prefs FROM voice_prefs WHERE user_id=?", (user_id,)).fetchone()
    stored = json.loads(r["prefs"]) if r else {}
    return {**DEFAULTS, **{k: v for k, v in stored.items() if k in DEFAULTS}}


def _clean(k: str, v, speakers: list):
    if k == "speaker":
        if v in (None, ""):
            return None
        if not isinstance(v, str) or v not in speakers:
            raise PrefsError("That voice is not offered.")
        return v
    spec = SPEC[k]
    if spec[0] is bool:
        if not isinstance(v, bool):
            raise PrefsError(f"{k} must be true or false.")
        return v
    if isinstance(v, bool):
        raise PrefsError(f"{k} must be a number.")
    try:
        v = spec[0](v)
    except (TypeError, ValueError):
        raise PrefsError(f"{k} must be a number.")
    if v != v or not spec[2] <= v <= spec[3]:                 # NaN too
        raise PrefsError(f"{k} must be between {spec[2]} and {spec[3]}.")
    if k == "idle_stop_s" and 0 < v < 30:
        raise PrefsError("Stop after at least 30 seconds, or never (0).")
    return v


def update(user_id: int, values: dict, speakers: Optional[list] = None) -> dict:
    """Validate (all or nothing) and store the changed settings; returns the settings in force."""
    clean = {k: _clean(k, v, speakers or []) for k, v in values.items() if k in DEFAULTS}
    merged = {**get(user_id), **clean}
    stored = {k: v for k, v in merged.items() if v != DEFAULTS[k]}
    with transaction() as c:
        c.execute("INSERT INTO voice_prefs(user_id, prefs, updated) VALUES (?,?,?) ON CONFLICT(user_id) DO UPDATE "
                  "SET prefs=excluded.prefs, updated=excluded.updated", (user_id, json.dumps(stored), iso(now())))
    return merged


def limits() -> dict:
    return {k: {"min": s[2], "max": s[3]} for k, s in SPEC.items() if s[0] is not bool}
