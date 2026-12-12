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
from contextlib import closing
from datetime import timedelta
from pathlib import Path
from typing import List, Optional

from app.core.config import get_settings
from app.services import contacts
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
                   "Machinery Loan", "Education Loan", "Gold Loan", "Other"]

# Decision 8: PDF, Excel or Word, up to 10 MB (scanned PDFs are PDFs; no images).
UPLOAD_TYPES = (".pdf", ".xlsx", ".xls", ".docx", ".doc")
MAX_UPLOAD_MB = 10

MOBILE_RE = contacts.MOBILE_RE
PIN_RE = re.compile(r"^[1-9]\d{5}$")


class ApplicationError(Exception):
    def __init__(self, message: str, status: int = 400, code: str = "banker_application"):
        super().__init__(message)
        self.status, self.code = status, code


# Added in stage 3: the sign-in chosen on screen 2 (decision 2), kept only until the account is made at submit.
_COLUMNS = {"pw_hash": "TEXT", "google_sub": "TEXT", "google_email": "TEXT",
            "policy_answers": "TEXT NOT NULL DEFAULT '{}'",
            # stage 4: the policy staged into the Knowledge Base by an admin after approval (never automatic)
            "kb_pending_id": "TEXT", "kb_added_at": "TEXT", "kb_added_by": "TEXT"}


def init_db():
    with read() as c:
        c.executescript(SCHEMA)
        have = {r["name"] for r in c.execute("PRAGMA table_info(ba_applications)")}
        for col, kind in _COLUMNS.items():
            if col not in have:
                c.execute(f"ALTER TABLE ba_applications ADD COLUMN {col} {kind}")
        # Bankers made before users.mobile existed: the account takes its application's (verified) mobile, once,
        # unless another account already has that number (accounts.init_db runs first and adds the column).
        if "mobile" in {r["name"] for r in c.execute("PRAGMA table_info(users)")}:
            for u in c.execute("""SELECT u.id, a.mobile FROM users u JOIN ba_applications a ON a.user_id = u.id
                                  WHERE u.account_type='banker' AND u.mobile IS NULL AND a.mobile IS NOT NULL
                                    AND COALESCE(u.review_status, '') <> 'rejected'
                                  ORDER BY a.created DESC""").fetchall():
                if not c.execute("SELECT 1 FROM users WHERE mobile=?", (u["mobile"],)).fetchone():
                    c.execute("UPDATE users SET mobile=? WHERE id=? AND mobile IS NULL", (u["mobile"], u["id"]))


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
    from app.services import banker_policy_questions as policy
    return {"lenders": sorted(entities.BANKS), "designations": DESIGNATIONS, "states": STATES,
            "products": products(), "upload_types": [t.lstrip(".") for t in UPLOAD_TYPES],
            "policy_questions": policy.catalogue(), "policy_answer_max_length": policy.MAX_TEXT,
            "max_upload_mb": MAX_UPLOAD_MB}


# ------------------------------------------------------------------ masking
mask_mobile, mask_email = contacts.mask_mobile, contacts.mask_email    # the shared masks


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
    from app.services import banker_policy_questions as policy
    d["policy_answers"] = json.loads(r["policy_answers"] or "{}")
    d["answered_policy_questions"] = [
        {"id": key, "label": label, **d["policy_answers"][key]}
        for key, label, _ in policy.QUESTIONS if key in d["policy_answers"]
    ]
    d["status_label"] = STATUSES.get(r["status"], r["status"])
    d["mobile_verified"], d["email_verified"] = bool(r["mobile_verified_at"]), bool(r["email_verified_at"])
    d["authorised"] = bool(r["authorised_at"])
    d["purged"] = bool(r["purged_at"])
    d["google"], d["has_password"] = bool(r["google_sub"]), bool(r["pw_hash"])
    d["has_account"] = bool(r["user_id"])                  # then the personal email is the sign-in and stays
    d["editable"] = r["status"] in EDITABLE and not r["purged_at"]
    d["missing"] = missing(r)
    if as_admin:
        d.update(user_id=r["user_id"], reviewer_id=r["reviewer_id"], authorised_at=r["authorised_at"],
                 file_mime=r["file_mime"], file_sha256=r["file_sha256"], kb_added_at=r["kb_added_at"],
                 kb_added_by=r["kb_added_by"], kb_pending_id=r["kb_pending_id"])
    return d


def masked(r) -> dict:
    """One line of the admin queue: contacts masked."""
    return {"id": r["id"], "status": r["status"], "status_label": STATUSES.get(r["status"], r["status"]),
            "full_name": r["full_name"], "mobile": mask_mobile(r["mobile"]), "personal_email": mask_email(r["personal_email"]),
            "lender": r["lender"] or r["lender_other"], "designation": r["designation"] or r["designation_other"],
            "city": r["city"], "state": r["state"], "products": json.loads(r["products"] or "[]"),
            "submitted_at": r["submitted_at"], "reviewed_at": r["reviewed_at"],
            "days_waiting": _days_since(r["submitted_at"]) if r["status"] == "pending" else None}


def _days_since(ts: Optional[str]) -> Optional[int]:
    from app.services.db import parse
    try:
        return max(0, (now() - parse(ts)).days) if ts else None
    except (TypeError, ValueError):
        return None


def new_draft(google: Optional[dict] = None) -> tuple:
    """A new application before any account exists. Returns (application id, draft token): the token is the
    applicant's key to the draft (kept by the browser in an httpOnly cookie; only its hash is stored).
    google: {sub, email, name} from a verified Google sign-in on screen 1 or 2 (decision 2): the account will sign
    in with Google, and that email needs no code when it is the personal email."""
    import hashlib
    app_id, token = secrets.token_hex(12), secrets.token_urlsafe(32)
    t = iso(now())
    g = google or {}
    email = (g.get("email") or "").strip().lower() or None
    with transaction() as c:
        c.execute("INSERT INTO ba_applications(id, draft_token_hash, status, created, updated, google_sub, google_email, "
                  "full_name, personal_email, email_verified_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                  (app_id, hashlib.sha256(token.encode()).hexdigest(), "draft", t, t, g.get("sub"), email,
                   (g.get("name") or "").strip()[:120] or None, email, t if email else None))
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


def own_id(user_id: int) -> Optional[str]:
    """The id of the banker's own (newest) application."""
    with read() as c:
        r = c.execute("SELECT id FROM ba_applications WHERE user_id=? ORDER BY created DESC LIMIT 1", (user_id,)).fetchone()
    return r["id"] if r else None


def get(app_id: str, as_admin: bool = True) -> dict:
    with read() as c:
        return view(_row(c, app_id), as_admin)


def contact_taken(mobile: str = "", email: str = "", except_id: str = "") -> Optional[str]:
    """'mobile' / 'email' when a live application or any account (other than this application's own) already has
    it: one mobile is one account across every account type (app/services/accounts.py users.mobile)."""
    from app.services import accounts
    with read() as c:
        own = c.execute("SELECT user_id FROM ba_applications WHERE id=?", (except_id,)).fetchone() if except_id else None
        if mobile and accounts.mobile_taken(mobile, except_user_id=own["user_id"] if own else None):
            return "mobile"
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
EMAIL_RE = contacts.EMAIL_RE
EDITABLE = ("draft", "changes_requested")                # the applicant may change details only in these
CODE_PURPOSE = "banker_contact"


def _editable(r):
    if r["purged_at"] or r["status"] not in EDITABLE:
        raise ApplicationError("This application cannot be changed now.", 409, "not_editable")


def clean_mobile(m: str) -> str:
    """The shared rule (app/services/contacts.py), as this module's error."""
    try:
        return contacts.clean_mobile(m)
    except contacts.ContactError as e:
        raise ApplicationError(str(e), 422, e.code)


def clean_email(e: str, label: str = "email") -> str:
    try:
        return contacts.clean_email(e, label)
    except contacts.ContactError as err:
        raise ApplicationError(str(err), 422, err.code)


def set_contacts(app_id: str, full_name: str, mobile: str, personal_email: str, work_email: str = "",
                 password: Optional[str] = None) -> dict:
    """Screen 2: name, mobile, personal email (the sign-in), optional work email (format only, never sent to), and
    a password unless the applicant came through Google (decision 2). A changed mobile or personal email loses its
    verification and needs a new code; the Google account's own email counts as verified. A contact on another
    live application (or the email on any account) is refused: "already registered". Once the account exists
    (changes requested) the personal email is its sign-in and cannot change here."""
    from app.services import accounts
    name = re.sub(r"\s+", " ", full_name or "").strip()
    if not (2 <= len(name) <= 80):
        raise ApplicationError("Enter your full name.", 422, "bad_name")
    mob, em = clean_mobile(mobile), clean_email(personal_email, "personal email")
    work = clean_email(work_email, "official email") if (work_email or "").strip() else None
    with read() as c:
        r = _row(c, app_id)
    _editable(r)
    if r["user_id"] and em != (r["personal_email"] or "").lower():
        raise ApplicationError("Your personal email is your sign-in and cannot be changed here. Ask Help & Support.",
                               409, "email_locked")
    taken = contact_taken(mobile=mob, email="" if r["user_id"] else em, except_id=app_id)
    if taken:
        raise ApplicationError(f"This {'mobile number' if taken == 'mobile' else 'email'} is already registered. "
                               "Sign in instead.", 409, "already_registered")
    pw_hash = r["pw_hash"]
    if password:
        try:
            accounts._check_password(password)
        except accounts.AccountError as e:
            raise ApplicationError(str(e), 422, "bad_password")
        pw_hash = accounts.hash_password(password)
    elif not (r["user_id"] or r["google_sub"] or pw_hash):
        raise ApplicationError("Set a password (at least 8 characters).", 422, "password_needed")
    t = iso(now())
    with transaction() as c:
        r = _row(c, app_id)
        mob_at = r["mobile_verified_at"] if r["mobile"] == mob else None
        if (r["personal_email"] or "").lower() == em:
            em_at = r["email_verified_at"]
        else:
            em_at = t if r["google_email"] and r["google_email"] == em else None
        c.execute("UPDATE ba_applications SET full_name=?, mobile=?, personal_email=?, work_email=?, "
                  "mobile_verified_at=?, email_verified_at=?, pw_hash=?, step=?, updated=? WHERE id=?",
                  (name, mob, em, work, mob_at, em_at, pw_hash, max(r["step"], 3), t, app_id))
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
        if contacts_verified(r) and r["step"] < 4:
            c.execute("UPDATE ba_applications SET step=4 WHERE id=?", (app_id,))
            r = _row(c, app_id)
    return view(r)


def contacts_verified(r) -> bool:
    return bool(r["mobile_verified_at"] and r["email_verified_at"])


# ------------------------------------------------------------------ bank and professional details (screen 4)
def _pick(value: str, choices: List[str], other: str, label: str, max_len: int = 120):
    """(value, other text): a value from the list, or 'Other' with the typed text."""
    value, other = (value or "").strip(), re.sub(r"\s+", " ", other or "").strip()[:max_len]
    if value not in choices:
        raise ApplicationError(f"Choose your {label} from the list.", 422, "bad_choice")
    if value == "Other":
        if len(other) < 2:
            raise ApplicationError(f"Type your {label}.", 422, "bad_choice")
        return value, other
    return value, None


def set_professional(app_id: str, lender: str, designation: str, loan_category: str, state: str, city: str,
                     branch: str, branch_pin: str = "", district: str = "", lender_other: str = "",
                     designation_other: str = "") -> dict:
    """Screen 4. The bank or NBFC comes from the app's canonical lender list (decision: never a new lender made
    silently): a typed name that is a known lender's spelling is filed under it, any other stays 'Other' for the
    admin to map. The branch PIN fills city, district and state on the screen (decision 13); all can be corrected."""
    from app.rag import entities
    from app.services.banker_directory import canonical_lender
    lender = (lender or "").strip()
    if lender == "Other":
        typed = re.sub(r"\s+", " ", lender_other or "").strip()[:120]
        if len(typed) < 2:
            raise ApplicationError("Type the name of your bank or NBFC.", 422, "bad_choice")
        known, ok = canonical_lender(typed)
        lender, lender_other = (known, None) if ok and known in entities.BANKS else ("Other", typed)
    elif lender in entities.BANKS:
        lender_other = None
    else:
        raise ApplicationError("Choose your bank or NBFC from the list, or Other.", 422, "bad_choice")
    designation, designation_other = _pick(designation, DESIGNATIONS, designation_other, "designation")
    if loan_category not in products():
        raise ApplicationError("Choose your loan category or department from the list.", 422, "bad_choice")
    if state not in STATES:
        raise ApplicationError("Choose your working state.", 422, "bad_choice")
    pin = re.sub(r"\D", "", branch_pin or "")
    if pin and not PIN_RE.match(pin):
        raise ApplicationError("The branch PIN code has 6 digits.", 422, "bad_pin")
    city, district = re.sub(r"\s+", " ", city or "").strip()[:80], re.sub(r"\s+", " ", district or "").strip()[:80]
    branch = re.sub(r"\s+", " ", branch or "").strip()[:160]
    if len(city) < 2:
        raise ApplicationError("Enter your city.", 422, "bad_city")
    if len(branch) < 2:
        raise ApplicationError("Enter your branch or office.", 422, "bad_branch")
    with transaction() as c:
        r = _row(c, app_id)
        _editable(r)
        c.execute("UPDATE ba_applications SET lender=?, lender_other=?, designation=?, designation_other=?, "
                  "loan_category=?, branch_pin=?, state=?, district=?, city=?, branch=?, step=?, updated=? WHERE id=?",
                  (lender, lender_other, designation, designation_other, loan_category, pin or None, state,
                   district or None, city, branch, max(r["step"], 5), iso(now()), app_id))
        r = _row(c, app_id)
    return view(r)


# ------------------------------------------------------------------ products and policy (screen 5)
MAX_BENEFITS = 3000


def set_products(app_id: str, chosen: List[str], benefits: str = "", policy_answers: Optional[dict] = None) -> dict:
    """Screen 5: one or more products (from products()) and the key benefits and eligibility (the banker's claim:
    never read by a model, never in answers)."""
    allowed = products()
    picked = [p for p in allowed if p in set(chosen or [])]        # the list's order, no repeats
    if not picked or len(picked) != len(set(chosen or [])):
        raise ApplicationError("Choose one or more products from the list.", 422, "bad_products")
    benefits = (benefits or "").strip()
    if len(benefits) > MAX_BENEFITS:
        raise ApplicationError(f"Key benefits and eligibility: up to {MAX_BENEFITS} characters.", 422, "too_long")
    with transaction() as c:
        r = _row(c, app_id)
        _editable(r)
        from app.services import banker_policy_questions as policy
        applicable = policy.applicable(picked)
        if policy_answers is None:
            answers = {key: value for key, value in json.loads(r["policy_answers"] or "{}").items() if key in applicable}
        else:
            if policy_answers.keys() - applicable:
                raise ApplicationError("A questionnaire answer does not apply to the selected products.", 422,
                                       "invalid_policy_question")
            answers = {key: {name: text.strip() for name, text in fields.items()}
                       for key, fields in policy_answers.items() if any(text.strip() for text in fields.values())}
        c.execute("UPDATE ba_applications SET products=?, benefits=?, policy_answers=?, updated=? WHERE id=?",
                  (json.dumps(picked), benefits or None, json.dumps(answers), iso(now()), app_id))
        r = _row(c, app_id)
    return view(r)


_MIME = {".pdf": "application/pdf", ".doc": "application/msword", ".xls": "application/vnd.ms-excel",
         ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
         ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}


def attach_file(app_id: str, filename: str, stream) -> dict:
    """The latest policy (decision 8): PDF, Excel or Word up to 10 MB, the type checked by its content, Office files
    opened and macro files refused, stored under a generated name outside any public folder. A new file replaces
    the earlier one. Only the applicant and admins can fetch it (file_path())."""
    import hashlib
    from app.services.doc_chat_store import DocChatError, _check_content
    from app.services.support import SupportError, _check_office
    with read() as c:
        _editable(_row(c, app_id))
    name = Path((filename or "").replace("\\", "/")).name.strip()[:160] or "policy"
    ext = Path(name).suffix.lower()
    if ext not in UPLOAD_TYPES:
        raise ApplicationError(f"{name}: upload a PDF, Excel or Word file.", 415, "bad_type")
    folder = _file_root() / app_id
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{secrets.token_hex(12)}{ext}"
    limit = MAX_UPLOAD_MB * 1024 * 1024
    digest, size, head = hashlib.sha256(), 0, b""
    try:
        with open(target, "wb") as out:
            while True:
                piece = stream.read(1024 * 1024)
                if not piece:
                    break
                if not head:
                    head = piece[:8192]
                    try:
                        _check_content(ext, head, name)
                    except DocChatError as e:
                        raise ApplicationError(str(e), 415, "bad_type")
                size += len(piece)
                if size > limit:
                    raise ApplicationError(f"{name}: larger than {MAX_UPLOAD_MB} MB.", 413, "too_large")
                digest.update(piece)
                out.write(piece)
        if size == 0:
            raise ApplicationError(f"{name}: the file is empty.", 422, "empty")
        try:
            _check_office(target, ext, name)
        except SupportError as e:
            raise ApplicationError(str(e), 415, "bad_type")
    except BaseException:
        target.unlink(missing_ok=True)
        raise
    with transaction() as c:
        r = _row(c, app_id)
        old = r["file_path"]
        c.execute("UPDATE ba_applications SET file_name=?, file_ext=?, file_mime=?, file_size=?, file_sha256=?, "
                  "file_path=?, updated=? WHERE id=?", (name, ext, _MIME[ext], size, digest.hexdigest(),
                                                        target.relative_to(_file_root()).as_posix(), iso(now()), app_id))
        r = _row(c, app_id)
    if old and old != r["file_path"]:
        (_file_root() / old).unlink(missing_ok=True)
    return view(r)


def remove_file(app_id: str) -> dict:
    with transaction() as c:
        r = _row(c, app_id)
        _editable(r)
        old = r["file_path"]
        c.execute("UPDATE ba_applications SET file_name=NULL, file_ext=NULL, file_mime=NULL, file_size=NULL, "
                  "file_sha256=NULL, file_path=NULL, updated=? WHERE id=?", (iso(now()), app_id))
        r = _row(c, app_id)
    if old:
        (_file_root() / old).unlink(missing_ok=True)
    return view(r)


def file_path(app_id: str) -> Optional[tuple]:
    """(path, name, mime) of the policy file, or None. The caller checks who is asking."""
    with read() as c:
        r = _row(c, app_id)
    if not r["file_path"] or r["purged_at"]:
        return None
    p = _file_root() / r["file_path"]
    return (p, r["file_name"], r["file_mime"]) if p.is_file() else None


# ------------------------------------------------------------------ completeness and submit (screen 6)
def missing(r) -> dict:
    """What each screen still needs: {step: [what]}; empty when the application can be submitted."""
    out = {}
    need = [k for k, label in (("full_name", "full name"), ("mobile", "mobile"), ("personal_email", "personal email"))
            if not r[k]]
    if not need and not (r["user_id"] or r["google_sub"] or r["pw_hash"]):
        need.append("password")
    if need:
        out[2] = need
    ver = [k for k, col in (("mobile", "mobile_verified_at"), ("email", "email_verified_at")) if not r[col]]
    if ver:
        out[3] = ver
    pro = [k for k in ("lender", "designation", "loan_category", "state", "city", "branch") if not r[k]]
    if pro:
        out[4] = pro
    prod = ([] if json.loads(r["products"] or "[]") else ["products"]) + ([] if r["file_path"] else ["policy file"])
    if prod:
        out[5] = prod
    return out


def submit(app_id: str, authorised: bool, ip: Optional[str] = None, user: Optional[dict] = None) -> tuple:
    """Screen 6. Every screen complete, both contacts verified, the authorisation ticked. A draft becomes an
    account (accounts.create_banker: type banker, review 'pending'; the password or Google chosen on screen 2) and
    goes to the review queue; an application sent back for changes goes back to it. Returns (view, new account or
    None)."""
    from app.services import accounts
    if authorised is not True:
        raise ApplicationError("Tick \"I am authorised to share these details\" to submit.", 422, "not_authorised")
    with read() as c:
        r = _row(c, app_id)
    _editable(r)
    if r["user_id"] and (not user or user.get("id") != r["user_id"]):
        raise ApplicationError("Application not found.", 404, "not_found")
    gaps = missing(r)
    if gaps:
        step = min(gaps)
        raise ApplicationError("Complete every step first." if step != 3 else
                               "Verify your mobile number and personal email first.", 422, "incomplete")
    created = None
    if not r["user_id"]:
        taken = contact_taken(mobile=r["mobile"], email=r["personal_email"], except_id=app_id)
        if taken:
            raise ApplicationError(f"This {'mobile number' if taken == 'mobile' else 'email'} is already registered. "
                                   "Sign in instead.", 409, "already_registered")
        try:
            created = accounts.create_banker(r["personal_email"], r["full_name"], google_sub=r["google_sub"],
                                             password_hash=r["pw_hash"], mobile=r["mobile"])
        except accounts.AccountError as e:
            raise ApplicationError(str(e), 409, "already_registered")
    t = iso(now())
    with transaction() as c:
        c.execute("UPDATE ba_applications SET user_id=?, authorised_at=?, authorised_ip=?, pw_hash=NULL, "
                  "draft_token_hash=NULL, step=6, updated=? WHERE id=?",
                  (r["user_id"] or created["id"], t, (ip or "")[:64] or None, t, app_id))
    v = set_status(app_id, "pending", user or created, applicant=True)
    who = r["user_id"] or created["id"]
    accounts.log(who, "banker_application_submitted", f"application={app_id}" + (", again" if r["user_id"] else ""))
    from app.services import admin_push                    # as Help & Support does; never waits, never raises
    lender = r["lender_other"] if r["lender"] == "Other" else r["lender"]
    admin_push.notify("Banking Partner application" + (" resubmitted" if r["user_id"] else ""),
                      " · ".join(x for x in (lender, r["city"]) if x), "/#/admin/bankers", f"ba-{app_id}")
    return v, created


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
        if to == "rejected":
            # A rejected applicant's mobile is free again (Banking Partner decision): the account gives it up, and
            # the application keeps it for the duplicate check until its retention purge.
            accounts.set_mobile(r["user_id"], None)
    return view(r, as_admin=not applicant)


# ------------------------------------------------------------------ admin review (stage 4)
def masked_view(r) -> dict:
    """The full application with the contacts masked: what a Support Manager sees (decision 7: view only)."""
    d = view(r, as_admin=True)
    d.update(mobile=mask_mobile(r["mobile"]), personal_email=mask_email(r["personal_email"]),
             work_email=mask_email(r["work_email"]), file_sha256=None, policy_answers={}, answered_policy_questions=[])
    return d


def duplicates(app_id: str) -> List[dict]:
    """Decision 5: what the admin should know before deciding. The same mobile or personal email on another
    application or account, or the same bank + branch + name as another Banking Partner. Never a reason by itself."""
    from app.services import accounts
    with read() as c:
        r = _row(c, app_id)
        out = []
        if r["mobile"]:
            for o in c.execute("SELECT id, status FROM ba_applications WHERE mobile=? AND id<>? AND status<>'draft' "
                               "AND purged_at IS NULL", (r["mobile"], app_id)).fetchall():
                out.append({"kind": "mobile", "application_id": o["id"], "status": o["status"],
                            "text": f"Same mobile as another application ({STATUSES[o['status']].lower()})."})
        if r["personal_email"]:
            for o in c.execute("SELECT id, status FROM ba_applications WHERE lower(personal_email)=? AND id<>? AND "
                               "status<>'draft' AND purged_at IS NULL", (r["personal_email"].lower(), app_id)).fetchall():
                out.append({"kind": "email", "application_id": o["id"], "status": o["status"],
                            "text": f"Same personal email as another application ({STATUSES[o['status']].lower()})."})
        if r["full_name"] and r["branch"] and (r["lender"] or r["lender_other"]):
            for o in c.execute("SELECT id, status FROM ba_applications WHERE lower(full_name)=? AND lower(branch)=? AND "
                               "lower(COALESCE(lender_other, lender))=? AND id<>? AND status<>'draft' AND purged_at IS NULL",
                               (r["full_name"].lower(), r["branch"].lower(),
                                (r["lender_other"] or r["lender"]).lower(), app_id)).fetchall():
                out.append({"kind": "person", "application_id": o["id"], "status": o["status"],
                            "text": f"Same name, bank and branch as another application "
                                    f"({STATUSES[o['status']].lower()})."})
    if r["personal_email"]:
        with closing(accounts._conn()) as c:
            u = c.execute("SELECT id, account_type FROM users WHERE email=? AND id<>?",
                          (r["personal_email"].lower(), r["user_id"] or -1)).fetchone()
        if u:
            out.append({"kind": "account", "user_id": u["id"], "status": u["account_type"],
                        "text": "This personal email already has another account."})
    return out


def work_email_check(r) -> dict:
    """Decision 5: the official work email's domain against the bank's official domains (the institution registry).
    Shown to the admin as a hint; a match is never an approval and no email is ever sent to it."""
    email = (r["work_email"] or "").lower()
    if "@" not in email:
        return {"given": False}
    domain = email.rsplit("@", 1)[1]
    lender = r["lender"] if r["lender"] and r["lender"] != "Other" else None
    if not lender:
        return {"given": True, "domain": domain, "known": [], "matches": None}
    try:
        from app.rag import sources
        known = sorted(sources.lender_domains().get(lender, []))
    except Exception:
        known = []
    if not known:
        return {"given": True, "domain": domain, "known": [], "matches": None}
    ok = any(domain == d or domain.endswith("." + d) for d in known)
    return {"given": True, "domain": domain, "known": known, "matches": ok}


DECISION_TEMPLATES = {"approved": "banker_approved", "changes_requested": "banker_changes",
                      "rejected": "banker_rejected"}


def _tell(r, to: str, note: str) -> dict:
    """Email and SMS the banker about a decision. A failure is reported to the admin, never undoes the decision."""
    from app.services import notify
    base = (get_settings().public_base_url or "").strip().rstrip("/")
    values = {"name": r["full_name"] or "", "reason": note or "",
              "link": f"\n\nSign in: {base}/" if base else ""}
    out = {}
    for channel, target, send in (("email", r["personal_email"], notify.send_email),
                                  ("sms", r["mobile"], notify.send_sms)):
        if not target:
            out[channel] = "no contact"
            continue
        try:
            send(target, DECISION_TEMPLATES[to], values)
            out[channel] = "sent"
        except notify.NotifyError as e:
            out[channel] = str(e)
    return out


def decide(app_id: str, to: str, admin: dict, note: str = "") -> dict:
    """An admin's decision: approve, reject (reason required) or ask for changes (message required). The account
    follows (users.review_status), the banker is told by email and SMS, and the activity log keeps who, when and
    why. Returns {"application", "notified"}."""
    from app.services import accounts
    if to not in DECISION_TEMPLATES:
        raise ApplicationError("Choose approve, reject or ask for changes.", 422, "bad_decision")
    v = set_status(app_id, to, admin, note)
    with read() as c:
        r = _row(c, app_id)
    accounts.log(admin["id"], f"banker_application_{to}", f"application={app_id}"
                 + (f", lender={r['lender'] if r['lender'] != 'Other' else r['lender_other']}" if r["lender"] else ""))
    told = _tell(r, to, (note or "").strip())
    return {"application": v, "notified": told}


def add_to_kb(app_id: str, admin: dict, folder: str = "") -> dict:
    """Decision 14: after approving, the admin may add the banker's policy to the Knowledge Base. It goes through the
    normal admin upload (staged, checked, matched to an existing document or added new) in the admin's name, and
    the Knowledge Base's own approval applies. Nothing is added at submission or without this action."""
    from app.services import accounts, kb_admin, kb_staging
    with read() as c:
        r = _row(c, app_id)
    if r["status"] != "approved":
        raise ApplicationError("Approve the application first.", 409, "not_approved")
    f = file_path(app_id)
    if not f:
        raise ApplicationError("This application has no policy file.", 404, "no_file")
    lender = r["lender_other"] if r["lender"] == "Other" else r["lender"]
    folder = (folder or "").strip() or f"Banking Partner Policies/{lender}"
    try:
        staged = kb_staging.stage(f[1], f[0].read_bytes(), folder, by=admin["email"])
    except kb_staging.StagingError as e:
        raise ApplicationError(str(e), e.code if isinstance(e.code, int) else 422, "kb_refused")
    kb_admin.enqueue("stage", [staged["id"]], by=admin["email"])
    t = iso(now())
    with transaction() as c:
        c.execute("UPDATE ba_applications SET kb_pending_id=?, kb_added_at=?, kb_added_by=?, updated=? WHERE id=?",
                  (staged["id"], t, admin["email"], t, app_id))
    accounts.log(admin["id"], "banker_policy_to_kb", f"application={app_id}, folder={folder}"[:300])
    return {"staged": staged, "folder": folder}


# ------------------------------------------------------------------ retention
def _file_root() -> Path:
    return Path(get_settings().case_documents_dir).parent / "banker_applications"


def _purge(c, r):
    if r["file_path"]:
        (_file_root() / r["file_path"]).unlink(missing_ok=True)
    from app.services import banker_portal
    banker_portal.purge_updates(c, r["id"])              # later policy versions go with it (stage 5)
    c.execute("""UPDATE ba_applications SET full_name=NULL, mobile=NULL, personal_email=NULL, work_email=NULL,
                 branch=NULL, branch_pin=NULL, benefits=NULL, policy_answers='{}', file_name=NULL, file_path=NULL, file_sha256=NULL,
                 authorised_ip=NULL, draft_token_hash=NULL, user_id=NULL, pw_hash=NULL, google_sub=NULL,
                 google_email=NULL, purged_at=? WHERE id=?""",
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
