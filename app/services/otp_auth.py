"""OTP sign-up and sign-in (OTP_AUTH.md; switch OTP_AUTH).

Sign-up, step 1, before any account exists: the person asks for a code at their email and at their mobile, types each
one, and gets back a *proof* for each (a random token, only its hash stored, valid PROOF_TTL_S, used once). Step 2
sends the details with both proofs; the account is made only if the proofs match the email and the mobile given.

Sign-in: a code sent to the email or mobile of an existing, active account signs in to it (password and Google
sign-in stay as they are).

The codes themselves (6 digits, 10 minutes, 5 tries, 3 sends an hour per contact and 20 per network) are
app/services/verification.py's; the messages go through app/services/notify.py (MSG91 for SMS, SMTP for email).
Neither a code nor a contact is logged, and a contact is stored here only as a hash.
"""
import hashlib
import secrets
from datetime import timedelta
from typing import Optional

from app.core.config import get_settings
from app.services import accounts, contacts, notify, verification
from app.services.db import iso, now, parse, read, transaction

PROOF_TTL_S = 30 * 60
PURPOSES = ("signup", "login")
CHANNELS = ("email", "sms")

SCHEMA = """
CREATE TABLE IF NOT EXISTS otp_proofs(id INTEGER PRIMARY KEY AUTOINCREMENT, token_hash TEXT NOT NULL UNIQUE,
    channel TEXT NOT NULL, target_hash TEXT NOT NULL, created TEXT NOT NULL, expires TEXT NOT NULL, used_at TEXT);
"""


class OtpError(Exception):
    def __init__(self, message: str, status: int = 422, code: str = "otp"):
        super().__init__(message)
        self.status, self.code = status, code


def init_db():
    with read() as c:
        c.executescript(SCHEMA)


def enabled() -> bool:
    return (get_settings().otp_auth or "off").strip().lower() == "on"


def _h(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def clean(channel: str, target: str) -> str:
    """The email (lower case) or the 10-digit mobile. Raises OtpError."""
    if channel not in CHANNELS:
        raise OtpError("Choose email or mobile.", 422, "bad_channel")
    try:
        return contacts.clean_email(target) if channel == "email" else contacts.clean_mobile(target)
    except contacts.ContactError as e:
        raise OtpError(str(e), 422, e.code)


def _wrap(fn):
    try:
        return fn()
    except verification.VerificationError as e:
        raise OtpError(str(e), getattr(e, "status", 422), getattr(e, "code", "otp"))
    except notify.NotifyError as e:
        raise OtpError(str(e), 503, "not_sent")


def send(channel: str, target: str, purpose: str, ip: Optional[str] = None) -> dict:
    """Send a code. Sign-up: the email or mobile must be free (else "log in instead"). Sign-in: it must belong to an
    active account. Returns verification.send's answer (with dev_code from the test sender outside production)."""
    if purpose not in PURPOSES:
        raise OtpError("Unknown purpose.", 422, "bad_purpose")
    target = clean(channel, target)
    if purpose == "signup":
        taken = accounts.email_taken(target) if channel == "email" else accounts.mobile_taken(target)
        if taken:
            raise OtpError(f"An account with this {'email' if channel == 'email' else 'mobile number'} already exists. "
                           "Log in instead.", 409, "taken")
    else:
        row = accounts.find_by_contact(channel, target)
        if row is None:
            raise OtpError(f"No account has this {'email' if channel == 'email' else 'mobile number'}. "
                           "Sign up first, or log in another way.", 404, "no_account")
        if not row["active"]:
            raise OtpError("This account is deactivated. Contact the 9paisa team for help.", 403, "deactivated")
    return _wrap(lambda: verification.send(channel, target, purpose, purpose, ip))


def verify(channel: str, target: str, code: str) -> dict:
    """Sign-up: check the code and hand back a proof for this email or mobile: {"token", "expires_in"}."""
    target = clean(channel, target)
    _wrap(lambda: verification.check(channel, target, "signup", "signup", code))
    token = secrets.token_urlsafe(24)
    t = now()
    with transaction() as c:
        c.execute("INSERT INTO otp_proofs(token_hash, channel, target_hash, created, expires) VALUES (?,?,?,?,?)",
                  (_h(token), channel, _h(target), iso(t), iso(t + timedelta(seconds=PROOF_TTL_S))))
    return {"token": token, "expires_in": PROOF_TTL_S}


def _proof(c, channel: str, target: str, token: Optional[str]):
    if not token:
        return None
    r = c.execute("SELECT * FROM otp_proofs WHERE token_hash=? AND channel=? AND used_at IS NULL",
                  (_h(token), channel)).fetchone()
    if r is None or r["target_hash"] != _h(target) or parse(r["expires"]) < now():
        return None
    return r


def check_proofs(mobile: str, mobile_token: Optional[str], email: Optional[str] = None,
                 email_token: Optional[str] = None, need_email: bool = True):
    """Before an account is made: each proof must be for this very mobile / email and still valid. Raises OtpError
    naming what to verify again. need_email=False: Google has proved the email."""
    with read() as c:
        if need_email and _proof(c, "email", clean("email", email or ""), email_token) is None:
            raise OtpError("Verify your email with the code we send to it.", 422, "email_not_verified")
        if _proof(c, "sms", clean("sms", mobile or ""), mobile_token) is None:
            raise OtpError("Verify your mobile number with the code we send to it.", 422, "mobile_not_verified")


def use_proofs(*tokens: Optional[str]):
    """The account was made: its proofs cannot be used again."""
    with transaction() as c:
        for tk in tokens:
            if tk:
                c.execute("UPDATE otp_proofs SET used_at=? WHERE token_hash=? AND used_at IS NULL", (iso(now()), _h(tk)))


def login(channel: str, target: str, code: str) -> dict:
    """Sign in with a code sent to the account's email or mobile: the account (public form), or OtpError."""
    target = clean(channel, target)
    row = accounts.find_by_contact(channel, target)
    if row is None:
        raise OtpError("No account has this email or mobile number.", 404, "no_account")
    _wrap(lambda: verification.check(channel, target, "login", "login", code))
    if not row["active"]:                              # checked again: it may have changed since the code was sent
        raise OtpError("This account is deactivated. Contact the 9paisa team for help.", 403, "deactivated")
    accounts.mark_verified(row["id"], email=channel == "email", mobile=channel == "sms")
    return accounts.get_user(row["id"])


def sweep(days: int = 2) -> int:
    with transaction() as c:
        cur = c.execute("DELETE FROM otp_proofs WHERE created < ?", (iso(now() - timedelta(days=days)),))
        return cur.rowcount or 0
