"""Channel Partner applications (CHANNEL_PARTNER_APPROVAL_PROMPT.md; CHANNEL_PARTNER_AUDIT.md).

A Channel Partner who signs up while PARTNER_APPROVAL=on is a partner account with users.review_status 'pending'
(app/services/accounts.py). This module keeps what the sign-up asks a partner besides name, mobile and email
(decision D9): the PIN code with its city, district and state, an optional firm name and an optional "referred by".
These are the applicant's own words for the admin to judge, never facts: they never reach a model, a web query or
the logs. The review itself (queue, decisions, history) is stage 3.
"""
import re
from typing import Optional

from app.services.db import iso, now, read, transaction

SCHEMA = """
CREATE TABLE IF NOT EXISTS partner_profiles(user_id INTEGER PRIMARY KEY, pin TEXT, city TEXT, district TEXT,
    state TEXT, firm_name TEXT, referred_by TEXT, created TEXT NOT NULL, updated TEXT NOT NULL);
"""

PIN_RE = re.compile(r"^[1-9]\d{5}$")
FIELDS = ("pin", "city", "district", "state", "firm_name", "referred_by")
_LIMITS = {"city": 80, "district": 80, "state": 60, "firm_name": 120, "referred_by": 120}


class DetailsError(ValueError):
    def __init__(self, message: str, code: str = "bad_partner_details"):
        super().__init__(message)
        self.code = code


def init_db():
    with read() as c:
        c.executescript(SCHEMA)


def _text(value, limit: int) -> Optional[str]:
    v = re.sub(r"\s+", " ", str(value or "")).strip()
    return v[:limit] or None


def given(data: dict) -> bool:
    """The sign-up sent any partner detail."""
    return any(str((data or {}).get(k) or "").strip() for k in FIELDS)


def clean(data: dict) -> dict:
    """The partner details from a sign-up form: the PIN is required (6 digits, not starting with 0); city, district
    and state come from the PIN lookup on the form (the person can correct them); firm name and "referred by" are
    optional. Raises DetailsError."""
    data = data or {}
    pin = re.sub(r"\D", "", str(data.get("pin") or ""))
    if not PIN_RE.match(pin):
        raise DetailsError("Enter your 6-digit PIN code.", "bad_pin")
    out = {"pin": pin}
    for k, limit in _LIMITS.items():
        out[k] = _text(data.get(k), limit)
    return out


def save(user_id: int, details: dict):
    """Store (or replace) an applicant's details, already clean()ed."""
    t = iso(now())
    with transaction() as c:
        c.execute("DELETE FROM partner_profiles WHERE user_id=?", (user_id,))
        c.execute("INSERT INTO partner_profiles(user_id, pin, city, district, state, firm_name, referred_by, created, "
                  "updated) VALUES (?,?,?,?,?,?,?,?,?)",
                  (user_id, *(details.get(k) for k in FIELDS), t, t))


def profile(user_id: int) -> Optional[dict]:
    with read() as c:
        r = c.execute("SELECT * FROM partner_profiles WHERE user_id=?", (user_id,)).fetchone()
    return {k: r[k] for k in FIELDS} if r else None


def forget_user(user_id: int):
    with transaction() as c:
        c.execute("DELETE FROM partner_profiles WHERE user_id=?", (user_id,))
