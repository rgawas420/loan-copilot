"""Banking Partner applications (BANKING_PARTNER_PROMPT.md; decisions in BANKING_PARTNER_AUDIT.md section 9a).

A bank or NBFC employee registers in 7 screens. The application is kept here from its first saved step (a draft,
before any account exists) to the admin's decision:

    draft  ->  pending  ->  approved
                       ->  changes_requested  ->  pending (the banker edits and submits again)
                       ->  rejected
    approved -> rejected (an admin withdraws the approval)

Submitting makes the banker's account (accounts.create_banker: type banker, review 'pending'); every later change of
status is copied to users.review_status, which the permissions read (app/core/permissions.py: until 'approved' the
banker sees only the application). Every change is a row in ba_events: who, when, from, to and why.

The policy file and "key benefits and eligibility" are the banker's claims: they stay here, are never retrieved or
read by a model, and reach answers only when an admin adds the file to the Knowledge Base after approving
(audit finding 3). Mobile and emails are personal data: never logged, masked in lists. A rejected application's
personal details, its file and its account are deleted BANKER_RETENTION_DAYS after the decision (sweep()); the
decision record stays.

Tables ba_applications, ba_events (main database).
"""
import json
import re
import secrets
from datetime import timedelta
from pathlib import Path
from typing import List, Optional

from app.core.config import get_settings
from app.services.db import iso, now, read, transaction

SCHEMA = """
CREATE TABLE IF NOT EXISTS ba_applications(id TEXT PRIMARY KEY, user_id INTEGER, draft_token_hash TEXT,
    status TEXT NOT NULL DEFAULT 'draft', step INTEGER NOT NULL DEFAULT 1,
    full_name TEXT, mobile TEXT, personal_email TEXT, work_email TEXT, mobile_verified_at TEXT, email_verified_at TEXT,
    lender TEXT, lender_other TEXT, designation TEXT, designation_other TEXT, loan_category TEXT,
    branch_pin TEXT, state TEXT, district TEXT, city TEXT, branch TEXT,
    products TEXT NOT NULL DEFAULT '[]', benefits TEXT,
    file_name TEXT, file_ext TEXT, file_mime TEXT, file_size INTEGER, file_sha256 TEXT, file_path TEXT,
    authorised_at TEXT, authorised_ip TEXT, submitted_at TEXT,
    reviewer_id INTEGER, reviewed_at TEXT, reason TEXT,
    created TEXT NOT NULL, updated TEXT NOT NULL, purged_at TEXT);
CREATE INDEX IF NOT EXISTS ba_applications_status ON ba_applications(status, submitted_at);
CREATE INDEX IF NOT EXISTS ba_applications_user ON ba_applications(user_id);
CREATE UNIQUE INDEX IF NOT EXISTS ba_applications_draft ON ba_applications(draft_token_hash)
    WHERE draft_token_hash IS NOT NULL;
CREATE TABLE IF NOT EXISTS ba_events(id INTEGER PRIMARY KEY AUTOINCREMENT, application_id TEXT NOT NULL,
    ts TEXT NOT NULL, actor_id INTEGER, from_status TEXT, to_status TEXT NOT NULL, note TEXT);
CREATE INDEX IF NOT EXISTS ba_events_app ON ba_events(application_id, id);
"""

STATUSES = {"draft": "Not submitted", "pending": "Under review", "changes_requested": "Changes requested",
            "approved": "Approved", "rejected": "Rejected"}
# who may move an application from one status to another
APPLICANT_MOVES = {("draft", "pending"), ("changes_requested", "pending")}
ADMIN_MOVES = {("pending", "approved"), ("pending", "rejected"), ("pending", "changes_requested"),
               ("approved", "rejected")}
NEEDS_REASON = {"rejected", "changes_requested"}
OPEN = ("pending", "changes_requested", "approved")       # a live application: its mobile and email are taken

# Decision 12: a fixed list (the RM lists' titles in plain words).
DESIGNATIONS = ["Relationship Manager", "Sales Officer", "Sales Manager", "Area Sales Manager",
                "Regional Sales Manager", "Zonal Sales Manager", "Branch Manager", "Credit Manager", "Credit Head",
                "Product Head", "Other"]

# Decision 13: the branch PIN code fills city, district and state (India Post, app/services/places.py); the banker
# can correct them. The 28 states and 8 union territories.
STATES = ["Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chhattisgarh", "Goa", "Gujarat", "Haryana",
          "Himachal Pradesh", "Jharkhand", "Karnataka", "Kerala", "Madhya Pradesh", "Maharashtra", "Manipur",
          "Meghalaya", "Mizoram", "Nagaland", "Odisha", "Punjab", "Rajasthan", "Sikkim", "Tamil Nadu", "Telangana",
          "Tripura", "Uttar Pradesh", "Uttarakhand", "West Bengal",
          "Andaman and Nicobar Islands", "Chandigarh", "Dadra and Nagar Haveli and Daman and Diu", "Delhi",
          "Jammu and Kashmir", "Ladakh", "Lakshadweep", "Puducherry"]

# Decision 9: the design's nine products first, then the rest of the app's product list (the names New Chat and the
# lender facts use), so a banker's policy is filed under the same names.
DESIGN_PRODUCTS = ["Personal Loan", "Home Loan", "LAP", "Business Loan", "Working Capital", "Car Loan",
                   "Machinery Loan", "Education Loan", "Other"]

# Decision 8: PDF, Excel or Word, up to 10 MB (scanned PDFs are PDFs; no images).
UPLOAD_TYPES = (".pdf", ".xlsx", ".xls", ".docx", ".doc")
MAX_UPLOAD_MB = 10

MOBILE_RE = re.compile(r"^[6-9]\d{9}$")
PIN_RE = re.compile(r"^[1-9]\d{5}$")


class ApplicationError(Exception):
    def __init__(self, message: str, status: int = 400, code: str = "banker_application"):
        super().__init__(message)
        self.status, self.code = status, code


def init_db():
    with read() as c:
        c.executescript(SCHEMA)


def mode() -> str:
    """off / admin / on (BANKING_PARTNER)."""
    from app.core import permissions
    return permissions.banking_mode()


def products() -> List[str]:
    """The products a banker can tick: the design's nine first, then the app's other product types."""
    from app.rag.questionnaire import product_types
    rest = [p for p in product_types() if p not in DESIGN_PRODUCTS and p not in ("New Car", "Used Car")]
    return DESIGN_PRODUCTS[:-1] + rest + ["Other"]


def options() -> dict:
    """The lists the registration screens show (screen 4 and 5)."""
    from app.rag import entities
    return {"lenders": sorted(entities.BANKS), "designations": DESIGNATIONS, "states": STATES,
            "products": products(), "upload_types": [t.lstrip(".") for t in UPLOAD_TYPES],
            "max_upload_mb": MAX_UPLOAD_MB}


# ------------------------------------------------------------------ masking
def mask_mobile(m: Optional[str]) -> str:
    m = re.sub(r"\D", "", m or "")
    return f"{m[:2]}xxxxx{m[-3:]}" if len(m) == 10 else ("" if not m else "x" * len(m))


def mask_email(e: Optional[str]) -> str:
    e = (e or "").strip()
    if "@" not in e:
        return ""
    user, domain = e.split("@", 1)
    return f"{user[:1]}***@{domain}"


# ------------------------------------------------------------------ records
def _row(c, app_id: str):
    r = c.execute("SELECT * FROM ba_applications WHERE id=?", (app_id,)).fetchone()
    if r is None:
        raise ApplicationError("Application not found.", 404, "not_found")
    return r


def view(r, as_admin: bool = False) -> dict:
    """The application as the banker (or an admin) sees it. Lists use masked() instead."""
    keys = ("id", "status", "step", "full_name", "mobile", "personal_email", "work_email", "lender", "lender_other",
            "designation", "designation_other", "loan_category", "branch_pin", "state", "district", "city", "branch",
            "benefits", "file_name", "file_size", "submitted_at", "reviewed_at", "reason", "created", "updated")
    d = {k: r[k] for k in keys}
    d["products"] = json.loads(r["products"] or "[]")
    d["status_label"] = STATUSES.get(r["status"], r["status"])
    d["mobile_verified"], d["email_verified"] = bool(r["mobile_verified_at"]), bool(r["email_verified_at"])
    d["authorised"] = bool(r["authorised_at"])
    d["purged"] = bool(r["purged_at"])
    if as_admin:
        d.update(user_id=r["user_id"], reviewer_id=r["reviewer_id"], authorised_at=r["authorised_at"])
    return d


def masked(r) -> dict:
    """One line of the admin queue: contacts masked."""
    return {"id": r["id"], "status": r["status"], "status_label": STATUSES.get(r["status"], r["status"]),
            "full_name": r["full_name"], "mobile": mask_mobile(r["mobile"]), "personal_email": mask_email(r["personal_email"]),
            "lender": r["lender"] or r["lender_other"], "designation": r["designation"] or r["designation_other"],
            "city": r["city"], "state": r["state"], "products": json.loads(r["products"] or "[]"),
            "submitted_at": r["submitted_at"], "reviewed_at": r["reviewed_at"]}


def new_draft() -> tuple:
    """A new application before any account exists. Returns (application id, draft token): the token is the
    applicant's key to the draft (kept by the browser in an httpOnly cookie; only its hash is stored)."""
    import hashlib
    app_id, token = secrets.token_hex(12), secrets.token_urlsafe(32)
    t = iso(now())
    with transaction() as c:
        c.execute("INSERT INTO ba_applications(id, draft_token_hash, status, created, updated) VALUES (?,?,?,?,?)",
                  (app_id, hashlib.sha256(token.encode()).hexdigest(), "draft", t, t))
    return app_id, token


def by_draft_token(token: str) -> Optional[dict]:
    import hashlib
    if not token:
        return None
    with read() as c:
        r = c.execute("SELECT * FROM ba_applications WHERE draft_token_hash=? AND purged_at IS NULL",
                      (hashlib.sha256(token.encode()).hexdigest(),)).fetchone()
    return dict(r) if r else None


def for_user(user_id: int) -> Optional[dict]:
    """The banker's own application (the newest), as they see it."""
    with read() as c:
        r = c.execute("SELECT * FROM ba_applications WHERE user_id=? ORDER BY created DESC LIMIT 1", (user_id,)).fetchone()
    return view(r) if r else None


def get(app_id: str, as_admin: bool = True) -> dict:
    with read() as c:
        return view(_row(c, app_id), as_admin)


def contact_taken(mobile: str = "", email: str = "", except_id: str = "") -> Optional[str]:
    """'mobile' / 'email' when a live application (or, for the email, any account) already has it."""
    from app.services import accounts
    with read() as c:
        if mobile and c.execute(f"SELECT 1 FROM ba_applications WHERE mobile=? AND id<>? AND status IN "
                                f"({','.join('?' * len(OPEN))}) AND purged_at IS NULL",
                                (mobile, except_id, *OPEN)).fetchone():
            return "mobile"
        if email and c.execute(f"SELECT 1 FROM ba_applications WHERE lower(personal_email)=? AND id<>? AND status IN "
                               f"({','.join('?' * len(OPEN))}) AND purged_at IS NULL",
                               (email.strip().lower(), except_id, *OPEN)).fetchone():
            return "email"
    if email and accounts.email_exists(email):
        return "email"
    return None


def queue(status: Optional[str] = "pending", limit: int = 200) -> List[dict]:
    """The admin queue: pending first (oldest first), masked."""
    where, args = ("status=?", [status]) if status else ("status<>'draft'", [])
    with read() as c:
        rows = c.execute(f"SELECT * FROM ba_applications WHERE {where} AND purged_at IS NULL "
                         "ORDER BY CASE status WHEN 'pending' THEN 0 WHEN 'changes_requested' THEN 1 ELSE 2 END, "
                         "submitted_at LIMIT ?", (*args, limit)).fetchall()
    return [masked(r) for r in rows]


def counts() -> dict:
    with read() as c:
        rows = c.execute("SELECT status, COUNT(*) AS n FROM ba_applications WHERE purged_at IS NULL "
                         "GROUP BY status").fetchall()
    return {r["status"]: r["n"] for r in rows}


def history(app_id: str) -> List[dict]:
    with read() as c:
        return [dict(r) for r in c.execute("SELECT ts, actor_id, from_status, to_status, note FROM ba_events "
                                           "WHERE application_id=? ORDER BY id", (app_id,)).fetchall()]


# ------------------------------------------------------------------ contacts (screen 3)
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")
EDITABLE = ("draft", "changes_requested")                # the applicant may change details only in these
CODE_PURPOSE = "banker_contact"


def _editable(r):
    if r["purged_at"] or r["status"] not in EDITABLE:
        raise ApplicationError("This application cannot be changed now.", 409, "not_editable")


def clean_mobile(m: str) -> str:
    m = re.sub(r"\D", "", m or "")
    if len(m) == 12 and m.startswith("91"):
        m = m[2:]
    if not MOBILE_RE.match(m):
        raise ApplicationError("Enter a 10-digit Indian mobile number.", 422, "bad_mobile")
    return m


def clean_email(e: str, label: str = "email") -> str:
    e = (e or "").strip().lower()
    if len(e) > 254 or not EMAIL_RE.match(e):
        raise ApplicationError(f"Enter a valid {label}.", 422, "bad_email")
    return e


def set_contacts(app_id: str, full_name: str, mobile: str, personal_email: str, work_email: str = "") -> dict:
    """Screen 2/3: name, mobile, personal email, optional work email (format only, never sent to). A changed
    mobile or personal email loses its verification and needs a new code. A contact on another live application
    (or the email on any account) is refused: "already registered"."""
    name = re.sub(r"\s+", " ", full_name or "").strip()
    if not (2 <= len(name) <= 120):
        raise ApplicationError("Enter your full name.", 422, "bad_name")
    mob, em = clean_mobile(mobile), clean_email(personal_email, "personal email")
    work = clean_email(work_email, "official email") if (work_email or "").strip() else None
    taken = contact_taken(mobile=mob, email=em, except_id=app_id)
    if taken:
        raise ApplicationError(f"This {'mobile number' if taken == 'mobile' else 'email'} is already registered. "
                               "Sign in instead.", 409, "already_registered")
    with transaction() as c:
        r = _row(c, app_id)
        _editable(r)
        mob_at = r["mobile_verified_at"] if r["mobile"] == mob else None
        em_at = r["email_verified_at"] if (r["personal_email"] or "").lower() == em else None
        c.execute("UPDATE ba_applications SET full_name=?, mobile=?, personal_email=?, work_email=?, "
                  "mobile_verified_at=?, email_verified_at=?, updated=? WHERE id=?",
                  (name, mob, em, work, mob_at, em_at, iso(now()), app_id))
        r = _row(c, app_id)
    return view(r)


def _contact(r, channel: str) -> str:
    if channel not in ("sms", "email"):
        raise ApplicationError("Unknown channel.", 422)
    target = r["mobile"] if channel == "sms" else r["personal_email"]
    if not target:
        raise ApplicationError("Enter your contact details first.", 422, "no_contact")
    return target


def send_contact_code(app_id: str, channel: str, ip: Optional[str] = None) -> dict:
    """Send a code to the application's mobile (sms) or personal email (email)."""
    from app.services import notify, verification
    with read() as c:
        r = _row(c, app_id)
    _editable(r)
    target = _contact(r, channel)
    if (r["mobile_verified_at"] if channel == "sms" else r["email_verified_at"]):
        return {"sent": False, "verified": True}
    try:
        return verification.send(channel, target, CODE_PURPOSE, app_id, ip)
    except verification.VerificationError as e:
        raise ApplicationError(str(e), e.status, e.code)
    except notify.NotifyError as e:
        raise ApplicationError(str(e), 503, "send_failed")


def verify_contact(app_id: str, channel: str, code: str) -> dict:
    """The code typed on screen 3: marks the mobile or the personal email verified."""
    from app.services import verification
    with read() as c:
        r = _row(c, app_id)
    _editable(r)
    target = _contact(r, channel)
    try:
        verification.check(channel, target, CODE_PURPOSE, app_id, code)
    except verification.VerificationError as e:
        raise ApplicationError(str(e), e.status, e.code)
    col = "mobile_verified_at" if channel == "sms" else "email_verified_at"
    t = iso(now())
    with transaction() as c:
        # only if the contact is still the one the code was sent to
        c.execute(f"UPDATE ba_applications SET {col}=?, updated=? WHERE id=? AND "
                  f"{'mobile' if channel == 'sms' else 'personal_email'}=?", (t, t, app_id, target))
        r = _row(c, app_id)
    return view(r)


def contacts_verified(r) -> bool:
    return bool(r["mobile_verified_at"] and r["email_verified_at"])


# ------------------------------------------------------------------ status
def set_status(app_id: str, to: str, actor: Optional[dict], note: str = "", applicant: bool = False) -> dict:
    """Move an application to another status. applicant=True: the banker's own move (submit, resubmit); else an
    admin's decision. A reason is required to reject or ask for changes. users.review_status follows."""
    from app.services import accounts
    if to not in STATUSES:
        raise ApplicationError("Unknown status.")
    note = (note or "").strip()[:2000]
    if to in NEEDS_REASON and not applicant and not note:
        raise ApplicationError("Write the reason the applicant will see.", 422, "reason_needed")
    with transaction() as c:
        r = _row(c, app_id)
        if r["purged_at"]:
            raise ApplicationError("This application's details were deleted after its retention period.", 409)
        frm = r["status"]
        allowed = APPLICANT_MOVES if applicant else ADMIN_MOVES
        if (frm, to) not in allowed:
            raise ApplicationError(f"An application that is {STATUSES[frm].lower()} cannot become "
                                   f"{STATUSES[to].lower()}.", 409, "bad_move")
        if applicant and actor and r["user_id"] not in (None, actor.get("id")):
            raise ApplicationError("Application not found.", 404, "not_found")
        t = iso(now())
        if applicant:
            c.execute("UPDATE ba_applications SET status=?, submitted_at=?, reason=NULL, updated=? WHERE id=?",
                      (to, t, t, app_id))
        else:
            c.execute("UPDATE ba_applications SET status=?, reviewer_id=?, reviewed_at=?, reason=?, updated=? "
                      "WHERE id=?", (to, (actor or {}).get("id"), t, note or None, t, app_id))
        c.execute("INSERT INTO ba_events(application_id, ts, actor_id, from_status, to_status, note) "
                  "VALUES (?,?,?,?,?,?)", (app_id, t, (actor or {}).get("id"), frm, to, note or None))
        r = _row(c, app_id)
    if r["user_id"] and to != "draft":
        accounts.set_review_status(r["user_id"], to)
    return view(r, as_admin=not applicant)


# ------------------------------------------------------------------ retention
def _file_root() -> Path:
    return Path(get_settings().case_documents_dir).parent / "banker_applications"


def _purge(c, r):
    if r["file_path"]:
        (_file_root() / r["file_path"]).unlink(missing_ok=True)
    c.execute("""UPDATE ba_applications SET full_name=NULL, mobile=NULL, personal_email=NULL, work_email=NULL,
                 branch=NULL, branch_pin=NULL, benefits=NULL, file_name=NULL, file_path=NULL, file_sha256=NULL,
                 authorised_ip=NULL, draft_token_hash=NULL, user_id=NULL, purged_at=? WHERE id=?""",
              (iso(now()), r["id"]))


def sweep() -> int:
    """Decision 6: a rejected application's personal details, file and account are deleted
    BANKER_RETENTION_DAYS after the decision; drafts nobody submitted go after the same time. The decision record
    (status, bank, dates, ba_events) stays."""
    from app.services import accounts
    cutoff = iso(now() - timedelta(days=max(1, get_settings().banker_retention_days)))
    with read() as c:
        rows = c.execute("""SELECT * FROM ba_applications WHERE purged_at IS NULL AND (
                              (status='rejected' AND reviewed_at < ?) OR (status='draft' AND updated < ?))""",
                         (cutoff, cutoff)).fetchall()
    n = 0
    for r in rows:
        uid = r["user_id"]
        with transaction() as c:
            _purge(c, r)
        if uid:
            try:
                accounts.delete_user(uid, -1)
            except (LookupError, accounts.AccountError):
                pass
        n += 1
    return n


def forget_user(user_id: int):
    """The account is being deleted (accounts.delete_user): its applications' personal details and files go too."""
    with read() as c:
        rows = c.execute("SELECT * FROM ba_applications WHERE user_id=? AND purged_at IS NULL", (user_id,)).fetchall()
    for r in rows:
        with transaction() as c:
            _purge(c, r)
