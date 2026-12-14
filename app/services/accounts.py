"""SQLite: user accounts, login sessions, private conversations and the activity log.

Passwords are hashed with scrypt (salted, standard library). Sessions are random tokens held in an HttpOnly
cookie; only their SHA-256 is stored. Every conversation query is scoped to its owner's user id, so one user
can never read, change or delete another user's conversations.
"""
import hashlib
import hmac
import json
import re
import secrets
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone

from app.core.config import get_settings
from app.services import contacts, db, sqldb

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_SCRYPT = {"n": 2 ** 14, "r": 8, "p": 1, "dklen": 32}
# Verified against when the email is unknown, so a failed login takes the same time either way.
_DUMMY_HASH = None


class AccountError(Exception):
    pass


class AccountTypeNeeded(AccountError):
    """A Google sign-in would make a new account but no account type was chosen (ACCOUNT_TYPES=on): nothing is
    made; the sign-in screen asks partner or customer and sends the same Google token again."""
    code = "account_type_needed"


class MobileNeeded(AccountTypeNeeded):
    """The same, for the mobile number every sign-up asks for (Google gives the email, not the mobile)."""
    code = "mobile_needed"


class PartnerDetailsNeeded(AccountTypeNeeded):
    """The same, for a Channel Partner applicant's PIN code (PARTNER_APPROVAL=on, decision D9)."""
    code = "partner_details_needed"


def _conn():
    pg = db.postgres()                           # DATABASE_URL set
    if pg is not None:
        return pg
    c = sqlite3.connect(get_settings().audit_db, timeout=db.BUSY_TIMEOUT_S)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys = ON")
    return db.tune(c)


def init_db():
    get_settings().audit_db.parent.mkdir(parents=True, exist_ok=True)
    with closing(_conn()) as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY AUTOINCREMENT, email TEXT UNIQUE NOT NULL,
            name TEXT NOT NULL, password_hash TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'user',
            active INTEGER NOT NULL DEFAULT 1, created TEXT, last_login TEXT);
        CREATE TABLE IF NOT EXISTS sessions(token_hash TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, created TEXT, expires TEXT);
        CREATE TABLE IF NOT EXISTS conversations(id TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, title TEXT NOT NULL,
            data TEXT NOT NULL, search_text TEXT NOT NULL DEFAULT '', created TEXT, updated TEXT);
        CREATE INDEX IF NOT EXISTS conversations_user ON conversations(user_id, updated);
        CREATE TABLE IF NOT EXISTS activity(id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, user_id INTEGER,
            action TEXT, detail TEXT);
        CREATE INDEX IF NOT EXISTS sessions_expires ON sessions(expires);
        CREATE INDEX IF NOT EXISTS sessions_user ON sessions(user_id);
        CREATE INDEX IF NOT EXISTS activity_ts ON activity(ts, action);
        CREATE INDEX IF NOT EXISTS activity_user ON activity(user_id, id);
        """)
        cols = {r["name"] for r in c.execute("PRAGMA table_info(conversations)")}
        if "pinned" not in cols:                 # added after the first release
            c.execute("ALTER TABLE conversations ADD COLUMN pinned INTEGER NOT NULL DEFAULT 0")
        if "archived" not in cols:
            c.execute("ALTER TABLE conversations ADD COLUMN archived INTEGER NOT NULL DEFAULT 0")
        user_cols = {r["name"] for r in c.execute("PRAGMA table_info(users)")}
        if "google_sub" not in user_cols:
            c.execute("ALTER TABLE users ADD COLUMN google_sub TEXT")      # Google account id, once linked
        if "account_type" not in user_cols:     # every account made before the types existed is a partner
            c.execute(f"ALTER TABLE users ADD COLUMN account_type TEXT NOT NULL DEFAULT '{PARTNER}'")
        if "review_status" not in user_cols:    # a Banking Partner's application: pending / ... / approved (else NULL)
            c.execute("ALTER TABLE users ADD COLUMN review_status TEXT")
        # Channel Partner approval (CHANNEL_PARTNER_AUDIT.md): the review status is also a Channel Partner's
        # ('pending' after sign-up with PARTNER_APPROVAL=on; NULL = approved, every existing partner: decision D2).
        if "mobile" not in user_cols:           # 10 digits (app/services/contacts.py); one account per mobile
            c.execute("ALTER TABLE users ADD COLUMN mobile TEXT")
        # OTP_AUTH.md: when the email and the mobile were last proved with a one-time code (Google proves the email)
        if "email_verified" not in user_cols:
            c.execute("ALTER TABLE users ADD COLUMN email_verified TEXT")
        if "mobile_verified" not in user_cols:
            c.execute("ALTER TABLE users ADD COLUMN mobile_verified TEXT")
        c.execute("CREATE UNIQUE INDEX IF NOT EXISTS users_google ON users(google_sub) WHERE google_sub IS NOT NULL")
        c.execute("CREATE UNIQUE INDEX IF NOT EXISTS users_mobile ON users(mobile) WHERE mobile IS NOT NULL")
        c.commit()


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _sha(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# ------------------------------------------------------------------ passwords
def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode(), salt=salt, **_SCRYPT)
    return f"scrypt${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, salt, dk = stored.split("$")
        got = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), **_SCRYPT)
        return hmac.compare_digest(got.hex(), dk)
    except (ValueError, TypeError):
        return False


def _check_password(password: str):
    if len(password) < 8:
        raise AccountError("Use at least 8 characters for the password.")
    if len(password) > 200:
        raise AccountError("The password is too long.")


# Accounts made with Google have no password: this marker never verifies (verify_password needs salt$hash).
NO_PASSWORD = "google$"

# Account types, apart from the staff role above them (role: user / admin / support_manager). A partner is a DSA or
# channel partner (every account made before the types existed); a customer is a borrower, shown as "User".
# A banker is a Banking Partner (BANKING_PARTNER_PROMPT.md): made only by its own registration, never chosen in the
# ordinary sign-up or set by an admin, so no one becomes a banker without an application.
PARTNER, CUSTOMER, BANKER = "partner", "customer", "banker"
ACCOUNT_TYPES = (PARTNER, CUSTOMER)                 # what the sign-up and Admin > Users may choose
ALL_TYPES = (PARTNER, CUSTOMER, BANKER)
REVIEW_STATUSES = ("pending", "changes_requested", "approved", "rejected")


def account_type(value) -> str:
    """A valid account type: None means a partner (sign-ups and admin-made accounts that did not choose)."""
    if value is None:
        return PARTNER
    if value == BANKER:
        raise AccountError("Banking Partner accounts are made by the Banking Partner registration.")
    if value not in ACCOUNT_TYPES:
        raise AccountError("Account type must be partner or customer.")
    return value


def public_user(row) -> dict:
    keys = row.keys()
    return {"id": row["id"], "email": row["email"], "name": row["name"], "role": row["role"],
            "account_type": row["account_type"] if "account_type" in keys and row["account_type"] else PARTNER,
            "review_status": row["review_status"] if "review_status" in keys else None,
            "mobile": row["mobile"] if "mobile" in keys else None,
            "active": bool(row["active"]), "created": row["created"], "last_login": row["last_login"],
            "google": bool("google_sub" in keys and row["google_sub"]),
            "email_verified": bool(("email_verified" in keys and row["email_verified"]) or ("google_sub" in keys and row["google_sub"])),
            "mobile_verified": bool("mobile_verified" in keys and row["mobile_verified"]),
            "has_password": row["password_hash"] != NO_PASSWORD}


def _new_role(c, email: str) -> str:
    """Same rule for every sign-up: listed admin emails and the very first account are admins."""
    admins = {e.strip().lower() for e in get_settings().admin_emails.split(",") if e.strip()}
    first = c.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0
    return "admin" if email in admins or first else "user"


# ------------------------------------------------------------------ users
def _mobile(mobile) -> str | None:
    """A mobile in the stored form (10 digits), None when not given, or AccountError."""
    if mobile is None or not str(mobile).strip():
        return None
    try:
        return contacts.clean_mobile(str(mobile))
    except contacts.ContactError as e:
        raise AccountError(str(e))


MOBILE_TAKEN = "An account with this mobile number already exists. Log in instead."


def _mobile_taken(c, mobile: str | None, except_user_id: int | None = None) -> bool:
    return bool(mobile) and c.execute("SELECT 1 FROM users WHERE mobile=? AND id<>?",
                                      (mobile, except_user_id or 0)).fetchone() is not None


def mobile_taken(mobile: str, except_user_id: int | None = None) -> bool:
    """Another account already has this mobile (any format: it is normalised first; an invalid one is not taken)."""
    try:
        m = contacts.clean_mobile(mobile)
    except contacts.ContactError:
        return False
    with closing(_conn()) as c:
        return _mobile_taken(c, m, except_user_id)


def _signup_review(kind: str, role: str) -> str | None:
    """A self-registered Channel Partner waits for an admin when PARTNER_APPROVAL=on; nobody else does."""
    from app.core import permissions
    return "pending" if kind == PARTNER and role != "admin" and permissions.partner_approval_on() else None


def register(email: str, name: str, password: str, kind: str | None = None, mobile: str | None = None,
             self_signup: bool = False) -> dict:
    """kind: the account type chosen at sign-up (None = partner). mobile: optional here (the sign-up route requires
    it); one account per mobile. self_signup: the person's own sign-up (not Admin > Add user), so a Channel Partner
    starts 'pending' when PARTNER_APPROVAL=on. An account an admin makes is approved by that act."""
    email, name = email.strip().lower(), name.strip()
    if not EMAIL_RE.match(email) or len(email) > 200:
        raise AccountError("Enter a valid email address.")
    if not name or len(name) > 80:
        raise AccountError("Enter your name (up to 80 characters).")
    _check_password(password)
    kind = account_type(kind)
    mobile = _mobile(mobile)
    with closing(_conn()) as c:
        if c.execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone():
            raise AccountError("An account with this email already exists. Log in instead.")
        if _mobile_taken(c, mobile):
            raise AccountError(MOBILE_TAKEN)
        role = _new_role(c, email)
        review = _signup_review(kind, role) if self_signup else None
        uid = c.execute("INSERT INTO users(email,name,password_hash,role,active,created,account_type,mobile,"
                        "review_status) VALUES (?,?,?,?,1,?,?,?,?) RETURNING id",
                        (email, name, hash_password(password), role, _now(), kind, mobile, review)).fetchone()[0]
        c.commit()
        row = c.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    return public_user(row)


def create_banker(email: str, name: str, password: str | None = None, google_sub: str | None = None,
                  password_hash: str | None = None, mobile: str | None = None) -> dict:
    """A Banking Partner's account, made when the registration is submitted (app/services/banker_applications.py):
    type banker, review 'pending', never an admin (not even the first account or a listed admin email). Signs in
    with the password, or with Google (google_sub), and sees only the application until an admin approves it.
    password_hash: the hash made on screen 2 (the registration keeps only the hash until submit). mobile: the
    application's verified mobile, kept on the account too so one mobile is one account across every type."""
    email, name = email.strip().lower(), name.strip()
    if not EMAIL_RE.match(email) or len(email) > 200:
        raise AccountError("Enter a valid email address.")
    if not name or len(name) > 80:
        raise AccountError("Enter your name (up to 80 characters).")
    if password is None and not google_sub and not password_hash:
        raise AccountError("Set a password, or sign up with Google.")
    if password is not None:
        _check_password(password)
        password_hash = hash_password(password)
    elif password_hash and not password_hash.startswith("scrypt$"):
        raise AccountError("Set a password, or sign up with Google.")
    mobile = _mobile(mobile)
    with closing(_conn()) as c:
        if c.execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone():
            raise AccountError("An account with this email already exists. Sign in instead.")
        if google_sub and c.execute("SELECT 1 FROM users WHERE google_sub=?", (google_sub,)).fetchone():
            raise AccountError("This Google account already has an account here. Sign in instead.")
        if _mobile_taken(c, mobile):
            raise AccountError("An account with this mobile number already exists. Sign in instead.")
        uid = c.execute("INSERT INTO users(email,name,password_hash,role,active,created,account_type,review_status,"
                        "google_sub,mobile) VALUES (?,?,?,?,1,?,?,?,?,?) RETURNING id",
                        (email, name, password_hash or NO_PASSWORD, "user",
                         _now(), BANKER, "pending", google_sub, mobile)).fetchone()[0]
        c.commit()
        row = c.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    return public_user(row)


def email_exists(email: str) -> bool:
    with closing(_conn()) as c:
        return c.execute("SELECT 1 FROM users WHERE email=?", ((email or "").strip().lower(),)).fetchone() is not None


def google_sub_exists(sub: str) -> bool:
    with closing(_conn()) as c:
        return bool(sub) and c.execute("SELECT 1 FROM users WHERE google_sub=?", (sub,)).fetchone() is not None


def set_review_status(user_id: int, status: str) -> dict:
    """A banker's review status (banker_applications.set_status keeps this in step with the application), or a
    Channel Partner's (the partner review, CHANNEL_PARTNER_AUDIT.md). Never a customer's."""
    if status not in REVIEW_STATUSES:
        raise AccountError(f"Review status must be one of: {', '.join(REVIEW_STATUSES)}.")
    with closing(_conn()) as c:
        row = c.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
        if row is None or row["account_type"] not in (BANKER, PARTNER):
            raise AccountError("Not a Banking Partner or Channel Partner account.")
        c.execute("UPDATE users SET review_status=? WHERE id=?", (status, user_id))
        c.commit()
        row = c.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    return public_user(row)


def authenticate(email: str, password: str) -> dict:
    global _DUMMY_HASH
    with closing(_conn()) as c:
        row = c.execute("SELECT * FROM users WHERE email=?", (email.strip().lower(),)).fetchone()
    if row is None:
        _DUMMY_HASH = _DUMMY_HASH or hash_password(secrets.token_hex(8))
        verify_password(password, _DUMMY_HASH)
        raise AccountError("Email or password is incorrect.")
    if not verify_password(password, row["password_hash"]):
        raise AccountError("Email or password is incorrect.")
    if not row["active"]:
        raise AccountError("This account is deactivated. Contact the 9paisa team for help.")
    return public_user(row)


def find_by_contact(channel: str, target: str):
    """The account with this email (channel "email") or mobile ("sms"), already cleaned, or None (OTP sign-in)."""
    col = "email" if channel == "email" else "mobile"
    with closing(_conn()) as c:
        row = c.execute(f"SELECT * FROM users WHERE {col}=?", (target,)).fetchone()
    return row


def email_taken(email: str) -> bool:
    with closing(_conn()) as c:
        return c.execute("SELECT 1 FROM users WHERE email=?", (email.strip().lower(),)).fetchone() is not None


def google_known(sub: str, email: str) -> bool:
    """A Google sign-in for this identity would reach an existing account (by its Google id or its email)."""
    with closing(_conn()) as c:
        return c.execute("SELECT 1 FROM users WHERE google_sub=? OR email=?", (sub, email.strip().lower())).fetchone() is not None


def mark_verified(user_id: int, email: bool = False, mobile: bool = False):
    """The email and / or the mobile was just proved with a one-time code (OTP_AUTH.md)."""
    sets = [f"{k}_verified=?" for k, on in (("email", email), ("mobile", mobile)) if on]
    if not sets:
        return
    with closing(_conn()) as c:
        c.execute(f"UPDATE users SET {', '.join(sets)} WHERE id=?", (*([_now()] * len(sets)), user_id))
        c.commit()


def google_login(sub: str, email: str, name: str, allow_new: bool, kind: str | None = None,
                 ask_type: bool = False, mobile: str | None = None, ask_mobile: bool = False,
                 partner_details: bool = False) -> tuple:
    """(user, created) for a verified Google identity (app/services/google_auth.py). The account is found by its
    Google id; else the account with the same (Google-verified) email gets linked to it, keeping its password,
    chats, role and account type; else, when sign-up is open, a new account without a password is made, of the
    type chosen at sign-up (kind; None = partner). ask_type (ACCOUNT_TYPES=on): a new non-admin account with no
    kind raises AccountTypeNeeded instead of becoming a partner. A new account is the person's own sign-up: a
    Channel Partner starts 'pending' when PARTNER_APPROVAL=on, and the mobile (when given) must be free.
    ask_mobile: a new non-admin account with no mobile raises MobileNeeded; a new Channel Partner applicant without
    partner_details (the route has checked them) raises PartnerDetailsNeeded. Nothing is made until all is there."""
    email = email.strip().lower()
    chosen = kind is not None
    kind = account_type(kind)
    with closing(_conn()) as c:
        row = c.execute("SELECT * FROM users WHERE google_sub=?", (sub,)).fetchone()
        created = False
        if row is None:
            row = c.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
            if row is not None:
                if row["google_sub"] and row["google_sub"] != sub:
                    raise AccountError("This email is linked to a different Google account.")
                c.execute("UPDATE users SET google_sub=? WHERE id=?", (sub, row["id"]))
            elif not allow_new:
                raise AccountError("Sign-up is closed. Ask an administrator for an account.")
            elif not EMAIL_RE.match(email) or len(email) > 200:
                raise AccountError("This Google account's email address can't be used.")
            else:
                role = _new_role(c, email)
                if ask_type and not chosen and role != "admin":
                    raise AccountTypeNeeded("Choose General User or Channel Partner to create your account.")
                mobile = _mobile(mobile)                   # checked only when an account is made
                if ask_mobile and not mobile and role != "admin":
                    raise MobileNeeded("Enter your mobile number to create your account.")
                if _signup_review(kind, role) and not partner_details:
                    raise PartnerDetailsNeeded("Enter your PIN code to apply as a Channel Partner.")
                if _mobile_taken(c, mobile):
                    raise AccountError(MOBILE_TAKEN)
                uid = c.execute("INSERT INTO users(email,name,password_hash,role,active,created,google_sub,"
                                "account_type,mobile,review_status) VALUES (?,?,?,?,1,?,?,?,?,?) RETURNING id",
                                (email, (name or email.split("@")[0])[:80], NO_PASSWORD, role, _now(),
                                 sub, kind, mobile, _signup_review(kind, role))).fetchone()[0]
                created = True
                row = c.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
            c.commit()
            row = c.execute("SELECT * FROM users WHERE id=?", (row["id"],)).fetchone()
    if not row["active"]:
        raise AccountError("This account is deactivated. Contact the 9paisa team for help.")
    return public_user(row), created


def get_user(user_id: int):
    with closing(_conn()) as c:
        row = c.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    return public_user(row) if row else None


def set_mobile(user_id: int, mobile: str | None) -> dict:
    """Set (or, with None / "", clear) an account's mobile. One account per mobile: AccountError when another
    account has it. The caller decides whether a code was needed first (a Banking Partner's change is verified)."""
    mobile = _mobile(mobile)
    with closing(_conn()) as c:
        if c.execute("SELECT 1 FROM users WHERE id=?", (user_id,)).fetchone() is None:
            raise LookupError("User not found.")
        if _mobile_taken(c, mobile, user_id):
            raise AccountError("Another account already has this mobile number.")
        c.execute("UPDATE users SET mobile=? WHERE id=?", (mobile, user_id))
        c.commit()
        row = c.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    return public_user(row)


def change_password(user_id: int, current: str, new: str):
    with closing(_conn()) as c:
        row = c.execute("SELECT password_hash FROM users WHERE id=?", (user_id,)).fetchone()
        if row is not None and row["password_hash"] == NO_PASSWORD:
            raise AccountError("This account signs in with Google and has no password. Ask an administrator to set one.")
        if row is None or not verify_password(current, row["password_hash"]):
            raise AccountError("The current password is incorrect.")
        _check_password(new)
        c.execute("UPDATE users SET password_hash=? WHERE id=?", (hash_password(new), user_id))
        c.commit()


def list_users() -> list:
    with closing(_conn()) as c:
        rows = c.execute("""SELECT u.*, (SELECT COUNT(*) FROM conversations v WHERE v.user_id=u.id) AS conversations
                            FROM users u ORDER BY u.created DESC""").fetchall()
    return [{**public_user(r), "conversations": r["conversations"]} for r in rows]


ROLES = ("user", "admin", "support_manager")     # support_manager: Help & Support only (app/api/deps.py support_staff)


def _admin_count(c) -> int:
    return c.execute("SELECT COUNT(*) FROM users WHERE role='admin' AND active=1").fetchone()[0]


def update_user(user_id: int, actor_id: int, role=None, active=None, password=None, kind=None) -> dict:
    """kind: a new account type (partner / customer); None keeps it. The type is read on every request
    (session_user), so the change applies from the person's next request without logging them out."""
    if kind is not None:
        account_type(kind)
    with closing(_conn()) as c:
        row = c.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
        if row is None:
            raise LookupError("User not found.")
        was_staff = row["role"] in ("admin", "support_manager") and bool(row["active"])
        losing_admin = row["role"] == "admin" and row["active"] and (role not in (None, "admin") or active is False)
        if losing_admin and user_id == actor_id:
            raise AccountError("You cannot remove your own admin access or disable your own account.")
        if losing_admin and _admin_count(c) <= 1:
            raise AccountError("Keep at least one active admin.")
        if role is not None:
            if role not in ROLES:
                raise AccountError("Role must be user, admin or support_manager.")
            c.execute("UPDATE users SET role=? WHERE id=?", (role, user_id))
        if kind is not None and kind != row["account_type"]:
            if row["account_type"] == BANKER:     # a bank employee never becomes a partner or customer by a click
                raise AccountError("A Banking Partner's type cannot be changed. Reject the application instead.")
            # An admin's switch is the approval (decision D2): a partner made this way has no pending review, and a
            # customer has no review status at all.
            c.execute("UPDATE users SET account_type=?, review_status=NULL WHERE id=?", (kind, user_id))
        if active is not None:
            c.execute("UPDATE users SET active=? WHERE id=?", (1 if active else 0, user_id))
            if not active:
                c.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
        if password is not None:
            _check_password(password)
            c.execute("UPDATE users SET password_hash=? WHERE id=?", (hash_password(password), user_id))
            c.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
        c.commit()
        row = c.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    if was_staff and (row["role"] == "user" or not row["active"]):
        from app.services import support
        support.release_assignee(user_id)              # their open tickets go back to the team
    return public_user(row)


def delete_user(user_id: int, actor_id: int) -> dict:
    if user_id == actor_id:
        raise AccountError("You cannot delete your own account here.")
    with closing(_conn()) as c:
        row = c.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
        if row is None:
            raise LookupError("User not found.")
        if row["role"] == "admin" and row["active"] and _admin_count(c) <= 1:
            raise AccountError("Keep at least one active admin.")
        from app.services import byok
        byok.forget_user(user_id)                                   # own API keys: overwritten, then removed
        from app.services import support
        support.forget_user(user_id)                                # support conversations and their files
        from app.services import case_documents
        case_documents.forget_user(user_id)                         # loan case documents (KYC, statements)
        from app.services import answer_log
        answer_log.forget_user(user_id)                             # monitored answers and notice acknowledgements
        from app.services import knowledge_gaps
        knowledge_gaps.forget_user(user_id)                         # knowledge gap hits (the gaps hold no user data)
        from app.services import cibil_check
        cibil_check.forget_user(user_id)                            # CIBIL reports and customer details (masked rows stay)
        from app.services import banker_applications
        banker_applications.forget_user(user_id)                    # a Banking Partner's application details and file
        from app.services import partner_review
        partner_review.forget_user(user_id)                         # a Channel Partner applicant's PIN, firm, referrer
        from app.services import loan_cases
        loan_cases.forget_user(user_id, c)                          # loan case memory of their chats
        from app.services import leads
        leads.forget_user(user_id, c)                               # their leads (Leads CRM), cases and timelines
        from app.services import multilingual
        multilingual.forget_user(user_id, c)                        # language preference, chats' languages
        from app.services import voice_history
        voice_history.forget_user(user_id, c)                       # voice sessions and voice settings
        c.execute("DELETE FROM users WHERE id=?", (user_id,))      # sessions and conversations cascade
        c.commit()
    return public_user(row)


# ------------------------------------------------------------------ sessions
def create_session(user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    expires = now + timedelta(days=get_settings().session_days)
    with closing(_conn()) as c:
        c.execute("DELETE FROM sessions WHERE expires < ?", (now.isoformat(timespec="seconds"),))
        c.execute("INSERT INTO sessions(token_hash,user_id,created,expires) VALUES (?,?,?,?)",
                  (_sha(token), user_id, now.isoformat(timespec="seconds"), expires.isoformat(timespec="seconds")))
        c.execute("UPDATE users SET last_login=? WHERE id=?", (_now(), user_id))
        c.commit()
    return token


def session_user(token: str | None):
    """The active user for a session token, or None (unknown, expired or disabled)."""
    if not token:
        return None
    with closing(_conn()) as c:
        row = c.execute("""SELECT u.* FROM sessions s JOIN users u ON u.id = s.user_id
                           WHERE s.token_hash=? AND s.expires > ? AND u.active=1""",
                        (_sha(token), _now())).fetchone()
    return public_user(row) if row else None


def end_session(token: str | None):
    if token:
        with closing(_conn()) as c:
            c.execute("DELETE FROM sessions WHERE token_hash=?", (_sha(token),))
            c.commit()


# ------------------------------------------------------------------ conversations (always scoped to user_id)
def _search_text(title: str, data: dict) -> str:
    parts = [title] + [m.get("text", "") for m in data.get("messages", []) if isinstance(m, dict)]
    return " ".join(p for p in parts if isinstance(p, str)).lower()[:200_000]


def _encode(data: dict) -> str:
    raw = json.dumps(data, default=str)
    if len(raw) > get_settings().max_conversation_kb * 1024:
        raise AccountError("This conversation is too long to save. Start a new chat.")
    return raw


def _summary(r) -> dict:
    return {"id": r["id"], "title": r["title"], "created": r["created"], "updated": r["updated"],
            "pinned": bool(r["pinned"]), "archived": bool(r["archived"])}


SUMMARY_COLS = "id,title,created,updated,pinned,archived"


def list_conversations(user_id: int, query: str = "", archived: bool = False) -> list:
    sql = f"SELECT {SUMMARY_COLS} FROM conversations WHERE user_id=? AND archived=?"
    args: list = [user_id, 1 if archived else 0]
    if query.strip():
        sql += " AND search_text LIKE ? ESCAPE '\\'"
        q = query.strip().lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        args.append(f"%{q}%")
    with closing(_conn()) as c:
        rows = c.execute(sql + " ORDER BY pinned DESC, updated DESC LIMIT 500", args).fetchall()
    return [_summary(r) for r in rows]


def create_conversation(user_id: int, title: str, data: dict) -> dict:
    cid, now = secrets.token_hex(12), _now()
    title = (title.strip() or "New chat")[:120]
    with closing(_conn()) as c:
        c.execute("INSERT INTO conversations(id,user_id,title,data,search_text,created,updated) VALUES (?,?,?,?,?,?,?)",
                  (cid, user_id, title, _encode(data), _search_text(title, data), now, now))
        c.commit()
    return {"id": cid, "title": title, "created": now, "updated": now, "pinned": False, "archived": False, "data": data}


def owns_conversation(user_id: int, cid: str) -> bool:
    with closing(_conn()) as c:
        return c.execute("SELECT 1 FROM conversations WHERE id=? AND user_id=?", (cid, user_id)).fetchone() is not None


def get_conversation(user_id: int, cid: str):
    with closing(_conn()) as c:
        r = c.execute("SELECT * FROM conversations WHERE id=? AND user_id=?", (cid, user_id)).fetchone()
    return {**_summary(r), "data": json.loads(r["data"])} if r else None


class StaleConversation(Exception):
    """A save from a copy older than the last edit of a sent question (another tab): it would bring removed messages back."""


def update_conversation(user_id: int, cid: str, title: str | None = None, data: dict | None = None,
                        pinned: bool | None = None, archived: bool | None = None):
    """Only new messages (data) move a chat up the history; renaming, pinning and archiving do not."""
    with closing(_conn()) as c:
        r = c.execute("SELECT * FROM conversations WHERE id=? AND user_id=?", (cid, user_id)).fetchone()
        if r is None:
            return None
        stored = json.loads(r["data"])
        if data is not None and int(data.get("rev") or 0) < int(stored.get("rev") or 0):
            raise StaleConversation()
        new_title = (title.strip()[:120] or r["title"]) if title is not None else r["title"]
        new_data = data if data is not None else stored
        c.execute("""UPDATE conversations SET title=?, data=?, search_text=?, updated=?, pinned=?, archived=?
                     WHERE id=? AND user_id=?""",
                  (new_title, _encode(new_data), _search_text(new_title, new_data),
                   _now() if data is not None else r["updated"],
                   int(pinned) if pinned is not None else r["pinned"],
                   int(archived) if archived is not None else r["archived"], cid, user_id))
        c.commit()
        r = c.execute(f"SELECT {SUMMARY_COLS} FROM conversations WHERE id=?", (cid,)).fetchone()
    return _summary(r)


def delete_conversation(user_id: int, cid: str) -> bool:
    with closing(_conn()) as c:
        n = c.execute("DELETE FROM conversations WHERE id=? AND user_id=?", (cid, user_id)).rowcount
        if n and sqldb.table_exists(c, "recommendations"):
            c.execute("DELETE FROM recommendations WHERE conversation_id=? AND user_id=?", (cid, user_id))
        if n:
            from app.services import loan_cases, multilingual
            loan_cases.forget(user_id, cid, c)                      # the chat's loan case memory
            multilingual.forget(user_id, cid, c)                    # the chat's language
            from app.services import voice_history
            voice_history.forget(user_id, cid, c)                   # the chat's voice sessions
        c.commit()
    return n > 0


# ------------------------------------------------------------------ activity (no case details or personal data)
def log(user_id, action: str, detail: str = ""):
    with closing(_conn()) as c:
        c.execute("INSERT INTO activity(ts,user_id,action,detail) VALUES (?,?,?,?)",
                  (_now(), user_id, action, detail[:300]))
        c.commit()


def recent_activity(limit: int = 100, user_id: int | None = None) -> list:
    sql = """SELECT a.id, a.ts, a.action, a.detail, a.user_id, u.email, u.name
             FROM activity a LEFT JOIN users u ON u.id = a.user_id"""
    args: list = []
    if user_id is not None:
        sql += " WHERE a.user_id=?"
        args.append(user_id)
    with closing(_conn()) as c:
        return [dict(r) for r in c.execute(sql + " ORDER BY a.id DESC LIMIT ?", (*args, limit)).fetchall()]


def stats() -> dict:
    day_ago = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat(timespec="seconds")
    with closing(_conn()) as c:
        one = lambda sql, *a: c.execute(sql, a).fetchone()[0]
        return {
            "users": one("SELECT COUNT(*) FROM users"),
            "active_users": one("SELECT COUNT(*) FROM users WHERE active=1"),
            "admins": one("SELECT COUNT(*) FROM users WHERE role='admin'"),
            "conversations": one("SELECT COUNT(*) FROM conversations"),
            "logins_24h": one("SELECT COUNT(*) FROM activity WHERE action='login' AND ts > ?", day_ago),
            "recommendations_24h": one("SELECT COUNT(*) FROM activity WHERE action='recommendation' AND ts > ?", day_ago),
            "questions_24h": one("SELECT COUNT(*) FROM activity WHERE action IN ('chat','kb_question') AND ts > ?", day_ago),
            "likes_24h": one("SELECT COUNT(*) FROM activity WHERE action='feedback' AND detail LIKE 'up%' AND ts > ?", day_ago),
            "dislikes_24h": one("SELECT COUNT(*) FROM activity WHERE action='feedback' AND detail LIKE 'down%' AND ts > ?", day_ago),
            "active_users_24h": one("SELECT COUNT(DISTINCT user_id) FROM activity WHERE ts > ?", day_ago),
        }
