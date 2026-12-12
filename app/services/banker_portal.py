"""The Banking Partner portal (BANKING_PARTNER_PROMPT.md stage 5; decision 4): what an approved banker can do.

    My products and policies   a newer policy (file, products, key benefits) is a policy update that waits for an
                               admin, as the first policy did. The current policy is the latest approved update, else
                               the one in the application. Nothing a banker sends reaches answers until an admin adds
                               it to the Knowledge Base (decision 14), after approving it.
    Profile                    name and official work email change at once; a new mobile only after its code; the
                               personal email is the sign-in and stays (Help & Support can change it).

Table ba_policy_updates (main database). Files sit next to the application's (banker_applications._file_root()) and
are deleted with its personal details (banker_applications._purge calls purge_updates).
"""
import json
import re
import secrets
from typing import List, Optional

from app.services import banker_applications as ba
from app.services.db import iso, now, read, transaction

SCHEMA = """
CREATE TABLE IF NOT EXISTS ba_policy_updates(id TEXT PRIMARY KEY, application_id TEXT NOT NULL, user_id INTEGER,
    status TEXT NOT NULL DEFAULT 'pending', products TEXT NOT NULL DEFAULT '[]', benefits TEXT,
    file_name TEXT, file_ext TEXT, file_mime TEXT, file_size INTEGER, file_sha256 TEXT, file_path TEXT,
    reviewer_id INTEGER, reviewed_at TEXT, reason TEXT, kb_pending_id TEXT, kb_added_at TEXT, kb_added_by TEXT,
    created TEXT NOT NULL, updated TEXT NOT NULL, purged_at TEXT);
CREATE INDEX IF NOT EXISTS ba_policy_updates_app ON ba_policy_updates(application_id, created);
CREATE INDEX IF NOT EXISTS ba_policy_updates_status ON ba_policy_updates(status, created);
"""
UPDATE_STATUSES = {"pending": "Waiting for the 9paisa team", "approved": "Approved", "rejected": "Not accepted",
                   "withdrawn": "Withdrawn"}
MOBILE_PURPOSE = "banker_mobile_change"


def init_db():
    with read() as c:
        c.executescript(SCHEMA)


# ------------------------------------------------------------------ the banker's own application
def own(user: dict):
    """The approved banker's application row (raises when there is none or it is not approved)."""
    app_id = ba.own_id(user["id"])
    if not app_id:
        raise ba.ApplicationError("Application not found.", 404, "not_found")
    with read() as c:
        r = ba._row(c, app_id)
    if r["status"] != "approved" or r["purged_at"]:
        raise ba.ApplicationError("Your account is not approved.", 403, "not_approved")
    return r


def _uview(u, as_admin: bool = False) -> dict:
    d = {k: u[k] for k in ("id", "application_id", "status", "benefits", "file_name", "file_size", "reviewed_at",
                           "reason", "created", "updated")}
    d["products"] = json.loads(u["products"] or "[]")
    d["status_label"] = UPDATE_STATUSES.get(u["status"], u["status"])
    if as_admin:
        d.update(user_id=u["user_id"], reviewer_id=u["reviewer_id"], kb_added_at=u["kb_added_at"],
                 kb_added_by=u["kb_added_by"], kb_pending_id=u["kb_pending_id"])
    return d


def updates(app_id: str, as_admin: bool = False) -> List[dict]:
    with read() as c:
        rows = c.execute("SELECT * FROM ba_policy_updates WHERE application_id=? AND purged_at IS NULL "
                         "ORDER BY created DESC", (app_id,)).fetchall()
    return [_uview(u, as_admin) for u in rows]


def current_policy(r) -> dict:
    """The policy in force: the latest approved update, else the application's own."""
    with read() as c:
        u = c.execute("SELECT * FROM ba_policy_updates WHERE application_id=? AND status='approved' AND purged_at "
                      "IS NULL ORDER BY reviewed_at DESC LIMIT 1", (r["id"],)).fetchone()
    src = u or r
    return {"source": "update" if u else "application", "update_id": u["id"] if u else None,
            "products": json.loads(src["products"] or "[]"), "benefits": src["benefits"],
            "file_name": src["file_name"], "file_size": src["file_size"],
            "since": (u["reviewed_at"] if u else r["reviewed_at"])}


def portal(user: dict) -> dict:
    r = own(user)
    return {"application": ba.view(r), "policy": current_policy(r), "updates": updates(r["id"]),
            "options": {"products": ba.products(), "upload_types": [t.lstrip(".") for t in ba.UPLOAD_TYPES],
                        "max_upload_mb": ba.MAX_UPLOAD_MB}}


# ------------------------------------------------------------------ policy updates
def _get(c, uid: str):
    u = c.execute("SELECT * FROM ba_policy_updates WHERE id=? AND purged_at IS NULL", (uid,)).fetchone()
    if u is None:
        raise ba.ApplicationError("Policy update not found.", 404, "not_found")
    return u


def submit_update(user: dict, chosen: List[str], benefits: str, filename: str, stream) -> dict:
    """A newer policy: checked like the first (ba.attach_file's rules), then waits for an admin. A pending update
    is replaced by a newer one (one waits at a time)."""
    import hashlib
    from pathlib import Path
    from app.services.doc_chat_store import DocChatError, _check_content
    from app.services.support import SupportError, _check_office
    r = own(user)
    allowed = ba.products()
    picked = [p for p in allowed if p in set(chosen or [])]
    if not picked or len(picked) != len(set(chosen or [])):
        raise ba.ApplicationError("Choose one or more products from the list.", 422, "bad_products")
    benefits = (benefits or "").strip()
    if len(benefits) > ba.MAX_BENEFITS:
        raise ba.ApplicationError(f"Key benefits and eligibility: up to {ba.MAX_BENEFITS} characters.", 422, "too_long")
    name = Path((filename or "").replace("\\", "/")).name.strip()[:160] or "policy"
    ext = Path(name).suffix.lower()
    if ext not in ba.UPLOAD_TYPES:
        raise ba.ApplicationError(f"{name}: upload a PDF, Excel or Word file.", 415, "bad_type")
    folder = ba._file_root() / r["id"]
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"u-{secrets.token_hex(12)}{ext}"
    limit = ba.MAX_UPLOAD_MB * 1024 * 1024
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
                        raise ba.ApplicationError(str(e), 415, "bad_type")
                size += len(piece)
                if size > limit:
                    raise ba.ApplicationError(f"{name}: larger than {ba.MAX_UPLOAD_MB} MB.", 413, "too_large")
                digest.update(piece)
                out.write(piece)
        if size == 0:
            raise ba.ApplicationError(f"{name}: the file is empty.", 422, "empty")
        try:
            _check_office(target, ext, name)
        except SupportError as e:
            raise ba.ApplicationError(str(e), 415, "bad_type")
    except BaseException:
        target.unlink(missing_ok=True)
        raise
    uid, t = secrets.token_hex(10), iso(now())
    with transaction() as c:
        old = c.execute("SELECT * FROM ba_policy_updates WHERE application_id=? AND status='pending' AND purged_at IS NULL",
                        (r["id"],)).fetchall()
        for o in old:                                   # one waits at a time: the newer replaces it
            c.execute("UPDATE ba_policy_updates SET status='withdrawn', updated=? WHERE id=?", (t, o["id"]))
        c.execute("INSERT INTO ba_policy_updates(id, application_id, user_id, status, products, benefits, file_name, "
                  "file_ext, file_mime, file_size, file_sha256, file_path, created, updated) "
                  "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (uid, r["id"], user["id"], "pending", json.dumps(picked), benefits or None, name, ext, ba._MIME[ext],
                   size, digest.hexdigest(), target.relative_to(ba._file_root()).as_posix(), t, t))
        u = _get(c, uid)
    for o in old:
        _drop_file(o)
    from app.services import accounts, admin_push
    accounts.log(user["id"], "banker_policy_update_sent", f"update={uid}")
    lender = r["lender_other"] if r["lender"] == "Other" else r["lender"]
    admin_push.notify("Banking Partner policy update", " · ".join(x for x in (lender, r["city"]) if x),
                      "/#/admin/bankers", f"bau-{uid}")
    return _uview(u)


def _drop_file(u):
    if u["file_path"]:
        (ba._file_root() / u["file_path"]).unlink(missing_ok=True)
    with transaction() as c:
        c.execute("UPDATE ba_policy_updates SET file_path=NULL WHERE id=?", (u["id"],))


def withdraw_update(user: dict, uid: str) -> dict:
    r = own(user)
    with transaction() as c:
        u = _get(c, uid)
        if u["application_id"] != r["id"]:
            raise ba.ApplicationError("Policy update not found.", 404, "not_found")
        if u["status"] != "pending":
            raise ba.ApplicationError("Only an update that is still waiting can be withdrawn.", 409, "not_pending")
        c.execute("UPDATE ba_policy_updates SET status='withdrawn', updated=? WHERE id=?", (iso(now()), uid))
        u = _get(c, uid)
    _drop_file(u)
    return _uview(u)


def update_file(uid: str, app_id: Optional[str] = None) -> Optional[tuple]:
    """(path, name, mime) of an update's file; app_id: only if it belongs to that application."""
    with read() as c:
        u = _get(c, uid)
    if app_id and u["application_id"] != app_id:
        raise ba.ApplicationError("Policy update not found.", 404, "not_found")
    if not u["file_path"]:
        return None
    p = ba._file_root() / u["file_path"]
    return (p, u["file_name"], u["file_mime"]) if p.is_file() else None


# ------------------------------------------------------------------ admin side
def queue(status: Optional[str] = "pending") -> List[dict]:
    """Policy updates for the admin, with the banker's (masked) name, bank and place."""
    where, args = ("u.status=?", [status]) if status else ("u.status<>'withdrawn'", [])
    with read() as c:
        rows = c.execute(f"SELECT u.*, a.full_name, a.lender, a.lender_other, a.city, a.state FROM ba_policy_updates u "
                         f"JOIN ba_applications a ON a.id=u.application_id WHERE {where} AND u.purged_at IS NULL "
                         f"ORDER BY u.created LIMIT 200", args).fetchall()
    out = []
    for u in rows:
        d = _uview(u, as_admin=True)
        d.update(full_name=u["full_name"], lender=u["lender_other"] if u["lender"] == "Other" else u["lender"],
                 city=u["city"], state=u["state"])
        out.append(d)
    return out


def counts() -> dict:
    with read() as c:
        rows = c.execute("SELECT status, COUNT(*) AS n FROM ba_policy_updates WHERE purged_at IS NULL GROUP BY status").fetchall()
    return {r["status"]: r["n"] for r in rows}


def decide(uid: str, to: str, admin: dict, note: str = "") -> dict:
    """Approve (it becomes the current policy) or reject (reason required, the banker sees it). The banker is told
    by email. Adding the file to the Knowledge Base stays a separate admin action (add_to_kb)."""
    from app.services import accounts, notify
    if to not in ("approved", "rejected"):
        raise ba.ApplicationError("Choose approve or reject.", 422, "bad_decision")
    note = (note or "").strip()[:2000]
    if to == "rejected" and not note:
        raise ba.ApplicationError("Write the reason the banker will see.", 422, "reason_needed")
    t = iso(now())
    with transaction() as c:
        u = _get(c, uid)
        if u["status"] != "pending":
            raise ba.ApplicationError("This update is not waiting for a decision.", 409, "not_pending")
        c.execute("UPDATE ba_policy_updates SET status=?, reviewer_id=?, reviewed_at=?, reason=?, updated=? WHERE id=?",
                  (to, admin["id"], t, note or None, t, uid))
        c.execute("INSERT INTO ba_events(application_id, ts, actor_id, from_status, to_status, note) VALUES (?,?,?,?,?,?)",
                  (u["application_id"], t, admin["id"], "policy_update", f"policy_{to}", note or None))
        u = _get(c, uid)
        r = ba._row(c, u["application_id"])
    accounts.log(admin["id"], f"banker_policy_update_{to}", f"update={uid}, application={u['application_id']}")
    told = "no contact"
    if r["personal_email"]:
        try:
            notify.send_email(r["personal_email"], f"banker_policy_{to}",
                              {"name": r["full_name"] or "", "reason": note, "file": u["file_name"] or ""})
            told = "sent"
        except notify.NotifyError as e:
            told = str(e)
    return {"update": _uview(u, as_admin=True), "notified": {"email": told}}


def add_to_kb(uid: str, admin: dict, folder: str = "") -> dict:
    """Decision 14 for an update: the normal admin Knowledge Base upload, after approving, on the admin's action."""
    from app.services import accounts, kb_admin, kb_staging
    with read() as c:
        u = _get(c, uid)
        r = ba._row(c, u["application_id"])
    if u["status"] != "approved":
        raise ba.ApplicationError("Approve the update first.", 409, "not_approved")
    f = update_file(uid)
    if not f:
        raise ba.ApplicationError("This update has no file.", 404, "no_file")
    lender = r["lender_other"] if r["lender"] == "Other" else r["lender"]
    folder = (folder or "").strip() or f"Banking Partner Policies/{lender}"
    try:
        staged = kb_staging.stage(f[1], f[0].read_bytes(), folder, by=admin["email"])
    except kb_staging.StagingError as e:
        raise ba.ApplicationError(str(e), e.code if isinstance(e.code, int) else 422, "kb_refused")
    kb_admin.enqueue("stage", [staged["id"]], by=admin["email"])
    t = iso(now())
    with transaction() as c:
        c.execute("UPDATE ba_policy_updates SET kb_pending_id=?, kb_added_at=?, kb_added_by=?, updated=? WHERE id=?",
                  (staged["id"], t, admin["email"], t, uid))
    accounts.log(admin["id"], "banker_policy_to_kb", f"update={uid}, folder={folder}"[:300])
    return {"staged": staged, "folder": folder}


def purge_updates(c, app_id: str):
    """Called inside banker_applications._purge: the updates' files and texts go with the application's details."""
    for u in c.execute("SELECT id, file_path FROM ba_policy_updates WHERE application_id=? AND purged_at IS NULL",
                       (app_id,)).fetchall():
        if u["file_path"]:
            (ba._file_root() / u["file_path"]).unlink(missing_ok=True)
    c.execute("UPDATE ba_policy_updates SET benefits=NULL, file_name=NULL, file_path=NULL, file_sha256=NULL, "
              "user_id=NULL, purged_at=? WHERE application_id=? AND purged_at IS NULL", (iso(now()), app_id))


# ------------------------------------------------------------------ profile
def set_profile(user: dict, full_name: str, work_email: str = "") -> dict:
    from app.services import accounts
    r = own(user)
    name = re.sub(r"\s+", " ", full_name or "").strip()
    if not (2 <= len(name) <= 80):
        raise ba.ApplicationError("Enter your full name.", 422, "bad_name")
    work = ba.clean_email(work_email, "official email") if (work_email or "").strip() else None
    with transaction() as c:
        c.execute("UPDATE ba_applications SET full_name=?, work_email=?, updated=? WHERE id=?",
                  (name, work, iso(now()), r["id"]))
        r = ba._row(c, r["id"])
    accounts.log(user["id"], "banker_profile_changed", "name / work email")
    return ba.view(r)


def send_mobile_code(user: dict, mobile: str, ip: Optional[str] = None) -> dict:
    """A code to the NEW mobile; the mobile on record changes only when that code is typed (verify_mobile)."""
    from app.services import notify, verification
    r = own(user)
    mob = ba.clean_mobile(mobile)
    if mob == r["mobile"]:
        raise ba.ApplicationError("That is already your mobile number.", 422, "same_mobile")
    if ba.contact_taken(mobile=mob, except_id=r["id"]):
        raise ba.ApplicationError("This mobile number is already registered.", 409, "already_registered")
    try:
        return verification.send("sms", mob, MOBILE_PURPOSE, r["id"], ip)
    except verification.VerificationError as e:
        raise ba.ApplicationError(str(e), e.status, e.code)
    except notify.NotifyError as e:
        raise ba.ApplicationError(str(e), 503, "send_failed")


def verify_mobile(user: dict, mobile: str, code: str) -> dict:
    from app.services import accounts, verification
    r = own(user)
    mob = ba.clean_mobile(mobile)
    try:
        verification.check("sms", mob, MOBILE_PURPOSE, r["id"], code)
    except verification.VerificationError as e:
        raise ba.ApplicationError(str(e), e.status, e.code)
    if ba.contact_taken(mobile=mob, except_id=r["id"]):
        raise ba.ApplicationError("This mobile number is already registered.", 409, "already_registered")
    try:
        accounts.set_mobile(user["id"], mob)            # the account's mobile first (one mobile, one account)
    except accounts.AccountError:
        raise ba.ApplicationError("This mobile number is already registered.", 409, "already_registered")
    t = iso(now())
    with transaction() as c:
        c.execute("UPDATE ba_applications SET mobile=?, mobile_verified_at=?, updated=? WHERE id=?", (mob, t, t, r["id"]))
        r = ba._row(c, r["id"])
    accounts.log(user["id"], "banker_mobile_changed", "verified with a code")
    return ba.view(r)
