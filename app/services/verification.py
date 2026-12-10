"""Verification codes for a mobile or an email (BANKING_PARTNER_PROMPT.md stage 2, screen 3).

    send(channel, target, purpose, ref, ip)  -> {"sent", "expires_in", "sends_left", ["dev_code"]}
    check(channel, target, purpose, ref, code) -> True, or a VerificationError saying why not

A code is 6 digits from the operating system's random source. Only a salted hash is stored, with its expiry, its
tries and the hash of the target (the mobile or email itself is not stored here). Limits:
    CODE_TTL_S      10 minutes
    MAX_TRIES       5 wrong codes, then a new code is needed
    SENDS_PER_HOUR  3 per contact (whatever the purpose or ref), and IP_SENDS_PER_HOUR per IP address
A new code replaces the earlier one for the same contact, purpose and ref. A code is used once.

"ref" ties the code to what is being verified (an application id), so a code sent for one application cannot
verify another. The code is never logged and never returned, except "dev_code" when the test sender is in use
outside production (the screen shows it, as the CIBIL test bureau does).

Table vc_codes (main database).
"""
import hashlib
import hmac
import secrets
from datetime import timedelta
from typing import Optional

from app.core.config import get_settings
from app.services import notify
from app.services.db import iso, now, parse, read, transaction

SCHEMA = """
CREATE TABLE IF NOT EXISTS vc_codes(id INTEGER PRIMARY KEY AUTOINCREMENT, channel TEXT NOT NULL, purpose TEXT NOT NULL,
    ref TEXT NOT NULL, target_hash TEXT NOT NULL, ip_hash TEXT, salt TEXT NOT NULL, code_hash TEXT NOT NULL,
    created TEXT NOT NULL, expires TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, used_at TEXT,
    replaced INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS vc_codes_target ON vc_codes(target_hash, created);
CREATE INDEX IF NOT EXISTS vc_codes_ip ON vc_codes(ip_hash, created);
CREATE INDEX IF NOT EXISTS vc_codes_lookup ON vc_codes(channel, purpose, ref, target_hash, id);
"""
CODE_TTL_S = 600
MAX_TRIES = 5
SENDS_PER_HOUR = 3
IP_SENDS_PER_HOUR = 20
CHANNELS = ("sms", "email")


class VerificationError(Exception):
    def __init__(self, message: str, status: int = 422, code: str = "verification"):
        super().__init__(message)
        self.status, self.code = status, code


def init_db():
    with read() as c:
        c.executescript(SCHEMA)


def _h(value: str) -> str:
    return hashlib.sha256((value or "").strip().lower().encode()).hexdigest()


def _code_hash(salt: str, code: str) -> str:
    return hashlib.sha256(f"{salt}:{code}".encode()).hexdigest()


def send(channel: str, target: str, purpose: str, ref: str, ip: Optional[str] = None) -> dict:
    """Make a new code for this contact and send it. Raises VerificationError (limits) or notify.NotifyError."""
    if channel not in CHANNELS:
        raise VerificationError("Unknown channel.")
    th, ih, t = _h(target), (_h(ip) if ip else None), now()
    hour_ago = iso(t - timedelta(hours=1))
    with read() as c:
        sends = c.execute("SELECT COUNT(*) FROM vc_codes WHERE target_hash=? AND created>?", (th, hour_ago)).fetchone()[0]
        ip_sends = c.execute("SELECT COUNT(*) FROM vc_codes WHERE ip_hash=? AND created>?",
                             (ih, hour_ago)).fetchone()[0] if ih else 0
    if sends >= SENDS_PER_HOUR:
        raise VerificationError(f"A code was sent {SENDS_PER_HOUR} times in the last hour. Try again later.", 429,
                                "too_many_sends")
    if ip_sends >= IP_SENDS_PER_HOUR:
        raise VerificationError("Too many codes were asked for from this network. Try again later.", 429,
                                "too_many_sends")
    code = f"{secrets.randbelow(1_000_000):06d}"
    values = {"code": code, "minutes": CODE_TTL_S // 60}
    if channel == "sms":
        out = notify.send_sms(target, "verify_code", values)
    else:
        out = notify.send_email(target, "verify_code", values)
    salt = secrets.token_hex(8)
    with transaction() as c:
        c.execute("UPDATE vc_codes SET replaced=1 WHERE channel=? AND purpose=? AND ref=? AND target_hash=? "
                  "AND used_at IS NULL", (channel, purpose, ref, th))
        c.execute("INSERT INTO vc_codes(channel, purpose, ref, target_hash, ip_hash, salt, code_hash, created, expires) "
                  "VALUES (?,?,?,?,?,?,?,?,?)", (channel, purpose, ref, th, ih, salt, _code_hash(salt, code), iso(t),
                                                 iso(t + timedelta(seconds=CODE_TTL_S))))
    res = {"sent": True, "expires_in": CODE_TTL_S, "sends_left": max(0, SENDS_PER_HOUR - sends - 1)}
    if out.get("provider") == "mock" and get_settings().app_env != "production":
        res["dev_code"] = code                               # the test sender: shown on screen in development only
    return res


def check(channel: str, target: str, purpose: str, ref: str, code: str) -> bool:
    """The code typed for this contact: True, or VerificationError (wrong, expired, too many tries, none sent)."""
    code = (code or "").strip()
    th = _h(target)
    with transaction() as c:
        r = c.execute("SELECT * FROM vc_codes WHERE channel=? AND purpose=? AND ref=? AND target_hash=? AND "
                      "used_at IS NULL AND replaced=0 ORDER BY id DESC LIMIT 1", (channel, purpose, ref, th)).fetchone()
        if r is None:
            raise VerificationError("Send a code first.", 422, "no_code")
        if parse(r["expires"]) < now():
            raise VerificationError("The code has expired. Send a new one.", 422, "expired")
        if r["attempts"] >= MAX_TRIES:
            raise VerificationError("Too many wrong codes. Send a new one.", 429, "too_many_tries")
        ok = len(code) == 6 and code.isdigit() and hmac.compare_digest(_code_hash(r["salt"], code), r["code_hash"])
        if ok:
            c.execute("UPDATE vc_codes SET used_at=? WHERE id=?", (iso(now()), r["id"]))
        else:
            c.execute("UPDATE vc_codes SET attempts=attempts+1 WHERE id=?", (r["id"],))
            left = MAX_TRIES - r["attempts"] - 1
    if not ok:                     # raised after the commit: inside the transaction the try would be rolled back
        raise VerificationError(f"The code does not match. {left} tries left." if left
                                else "The code does not match. Send a new one.", 422, "wrong_code")
    return True


def sweep(days: int = 2) -> int:
    """Codes are only needed for their hour of limits: older rows are removed."""
    with transaction() as c:
        cur = c.execute("DELETE FROM vc_codes WHERE created < ?", (iso(now() - timedelta(days=days)),))
        return cur.rowcount or 0
