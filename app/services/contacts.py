"""Mobile numbers and email addresses: one way to check, normalise and mask them (CHANNEL_PARTNER_AUDIT.md section 3).

Used by account sign-up (app/services/accounts.py) and the Banking Partner registration
(app/services/banker_applications.py), so "one account per mobile" means the same number everywhere. A mobile is
kept as 10 digits (an Indian mobile starts with 6-9); "+91 98765 43210" and "919876543210" are the same number.
Neither value is ever written to a log or sent to a model; lists show the masked form.
"""
import re
from typing import Optional

MOBILE_RE = re.compile(r"^[6-9]\d{9}$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")   # a real top-level domain (.in, .com), not "a@b.1"


class ContactError(ValueError):
    def __init__(self, message: str, code: str):
        super().__init__(message)
        self.code = code


def clean_mobile(m: str) -> str:
    """10 digits, or ContactError("bad_mobile")."""
    m = re.sub(r"\D", "", m or "")
    if len(m) == 12 and m.startswith("91"):
        m = m[2:]
    elif len(m) == 11 and m.startswith("0"):
        m = m[1:]
    if not MOBILE_RE.match(m):
        raise ContactError("Enter a 10-digit Indian mobile number.", "bad_mobile")
    return m


def clean_email(e: str, label: str = "email") -> str:
    """Lower-case and checked, or ContactError("bad_email")."""
    e = (e or "").strip().lower()
    if len(e) > 254 or not EMAIL_RE.match(e):
        raise ContactError(f"Enter a valid {label}.", "bad_email")
    return e


def mask_mobile(m: Optional[str]) -> str:
    m = re.sub(r"\D", "", m or "")
    return f"{m[:2]}xxxxx{m[-3:]}" if len(m) == 10 else ("" if not m else "x" * len(m))


def mask_email(e: Optional[str]) -> str:
    e = (e or "").strip()
    if "@" not in e:
        return ""
    user, domain = e.split("@", 1)
    return f"{user[:1]}***@{domain}"
