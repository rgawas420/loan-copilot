"""Channel Partner applications (CHANNEL_PARTNER_APPROVAL_PROMPT.md; CHANNEL_PARTNER_AUDIT.md).

A Channel Partner who signs up while PARTNER_APPROVAL=on is a partner account with users.review_status 'pending'
(app/services/accounts.py). This module keeps what the sign-up asks a partner besides name, mobile and email
(decision D9): the PIN code with its city, district and state, an optional firm name and an optional "referred by".
These are the applicant's own words for the admin to judge, never facts: they never reach a model, a web query or
the logs.

The review (stage 3): Admin > Customers > Channel Partners lists the applicants (contacts masked), an admin approves,
asks for changes (a message the applicant sees) or rejects (a reason the applicant sees), and can deactivate or
reactivate an account (users.active: sign-in stops at once). Support Managers look, masked, and never decide
(decision D7). Every step is in account_reviews (who, when, from, to, note) and in the activity log; the applicant is
told by email (decision D10; a failed email is reported to the admin and never undoes the decision).
"""
import re
from typing import List, Optional

from app.core.config import get_settings
from app.services import contacts
from app.services.db import iso, now, read, transaction

SCHEMA = """
CREATE TABLE IF NOT EXISTS partner_profiles(user_id INTEGER PRIMARY KEY, pin TEXT, city TEXT, district TEXT,
    state TEXT, firm_name TEXT, referred_by TEXT, created TEXT NOT NULL, updated TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS account_reviews(id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
    ts TEXT NOT NULL, actor_id INTEGER, from_status TEXT, to_status TEXT NOT NULL, note TEXT);
CREATE INDEX IF NOT EXISTS account_reviews_user ON account_reviews(user_id, id);
"""

STATUSES = {"pending": "Under review", "changes_requested": "Changes requested", "approved": "Approved",
            "rejected": "Rejected"}
# who may move an application from one status to another (the applicant's own moves are stage 4)
APPLICANT_MOVES = {("changes_requested", "pending"), ("rejected", "pending")}
ADMIN_MOVES = {("pending", "approved"), ("pending", "changes_requested"), ("pending", "rejected"),
               ("changes_requested", "approved"), ("changes_requested", "rejected"), ("approved", "rejected")}
NEEDS_REASON = {"changes_requested", "rejected"}
DECISION_TEMPLATES = {"approved": "partner_approved", "changes_requested": "partner_changes",
                      "rejected": "partner_rejected"}

PIN_RE = re.compile(r"^[1-9]\d{5}$")
FIELDS = ("pin", "city", "district", "state", "firm_name", "referred_by")
_LIMITS = {"city": 80, "district": 80, "state": 60, "firm_name": 120, "referred_by": 120}


class DetailsError(ValueError):
    def __init__(self, message: str, code: str = "bad_partner_details"):
        super().__init__(message)
        self.code = code


class ReviewError(Exception):
    def __init__(self, message: str, status: int = 400, code: str = "partner_review"):
        super().__init__(message)
        self.status, self.code = status, code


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
    """The account is deleted: its details go; the decision records stay, without the notes (they may name the
    person)."""
    with transaction() as c:
        c.execute("DELETE FROM partner_profiles WHERE user_id=?", (user_id,))
        c.execute("UPDATE account_reviews SET note=NULL WHERE user_id=?", (user_id,))
    from app.services import teams
    teams.drop_request(user_id)                        # a team's seat request for them (decision D6)


# ------------------------------------------------------------------ the review (stage 3)
def _record(c, user_id: int, actor_id: Optional[int], frm: Optional[str], to: str, note: str = ""):
    c.execute("INSERT INTO account_reviews(user_id, ts, actor_id, from_status, to_status, note) VALUES (?,?,?,?,?,?)",
              (user_id, iso(now()), actor_id, frm, to, (note or "").strip()[:2000] or None))


def applied(user: dict, again: bool = False):
    """A Channel Partner's own sign-up (or, stage 4, a resubmission) put them in the queue: the history starts and the
    admins' browsers are alerted (never waits, never raises)."""
    with transaction() as c:
        _record(c, user["id"], user["id"], None if not again else user.get("review_status"), "pending")
    from app.services import accounts, admin_push
    accounts.log(user["id"], "partner_application_submitted", "again" if again else "sign-up")
    p = profile(user["id"]) or {}
    admin_push.notify("Channel Partner application" + (" resubmitted" if again else ""),
                      " · ".join(x for x in (user.get("name"), p.get("firm_name"), p.get("city")) if x),
                      "/#/admin/partners", f"cp-{user['id']}")


def _applicant(c, user_id: int):
    r = c.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    if r is None or r["account_type"] != "partner" or r["role"] != "user":
        raise ReviewError("Channel Partner application not found.", 404, "not_found")
    return r


def _days(ts: Optional[str]) -> Optional[int]:
    if not ts:
        return None
    try:
        from datetime import datetime
        return max(0, (now() - datetime.fromisoformat(ts)).days)
    except ValueError:
        return None


def _status(r) -> str:
    return r["review_status"] or "approved"                # no review status: an approved partner (decision D2)


def _summary(r, masked: bool = True) -> dict:
    """One applicant as the queue and the detail show them."""
    keys = r.keys()
    st = _status(r)
    return {"user_id": r["id"], "name": r["name"],
            "email": contacts.mask_email(r["email"]) if masked else r["email"],
            "mobile": (contacts.mask_mobile(r["mobile"]) if masked else r["mobile"]) if r["mobile"] else None,
            "status": st, "status_label": STATUSES[st], "active": bool(r["active"]), "applied": r["applied_ts"],
            "waiting_days": _days(r["applied_ts"]) if st == "pending" else None, "google": bool(r["google_sub"]),
            "firm_name": r["firm_name"] if "firm_name" in keys else None,
            "city": r["city"] if "city" in keys else None, "state": r["state"] if "state" in keys else None,
            "team": r["team_name"] if "team_name" in keys else None}     # decision D6: "wants to join team X"


# applied_ts: the latest time the applicant (re)entered the queue, so a General User who applies long after signing
# up, or an applicant sending again, shows the wait since that application, not since the account was made.
_QUEUE_SQL = """SELECT u.*, p.firm_name, p.city, p.state, p.district, p.pin, p.referred_by,
                COALESCE((SELECT MAX(a.ts) FROM account_reviews a WHERE a.user_id = u.id AND a.to_status = 'pending'),
                         u.created) AS applied_ts,
                (SELECT o.name FROM team_requests tr JOIN organisations o ON o.id = tr.org_id
                 WHERE tr.user_id = u.id) AS team_name FROM users u
                LEFT JOIN partner_profiles p ON p.user_id = u.id
                WHERE u.account_type='partner' AND u.role='user' AND u.review_status IS NOT NULL"""


def queue(status: Optional[str] = "pending", q: str = "", limit: int = 200) -> List[dict]:
    """The applicants: pending first (oldest first, the longest wait at the top), else newest first; contacts masked.
    q searches the name, email, mobile, firm and city."""
    sql, args = _QUEUE_SQL, []
    if status:
        sql += " AND u.review_status=?"
        args.append(status)
    q = (q or "").strip().lower()[:80]
    if q:
        digits = re.sub(r"\D", "", q)
        sql += (" AND (lower(u.name) LIKE ? OR lower(u.email) LIKE ? OR lower(COALESCE(p.firm_name,'')) LIKE ? "
                "OR lower(COALESCE(p.city,'')) LIKE ?" + (" OR u.mobile LIKE ?" if len(digits) >= 4 else "") + ")")
        args += [f"%{q}%"] * 4 + ([f"%{digits}%"] if len(digits) >= 4 else [])
    sql += " ORDER BY applied_ts " + ("ASC" if status == "pending" else "DESC") + " LIMIT ?"
    args.append(max(1, min(int(limit), 500)))
    with read() as c:
        return [_summary(r) for r in c.execute(sql, args).fetchall()]


def counts() -> dict:
    with read() as c:
        rows = c.execute("SELECT review_status, COUNT(*) AS n FROM users WHERE account_type='partner' AND role='user' "
                         "AND review_status IS NOT NULL GROUP BY review_status").fetchall()
    out = {k: 0 for k in STATUSES}
    out.update({r["review_status"]: r["n"] for r in rows if r["review_status"] in out})
    return out


def history(user_id: int) -> List[dict]:
    with read() as c:
        rows = c.execute("""SELECT r.*, a.name AS actor_name FROM account_reviews r LEFT JOIN users a ON a.id = r.actor_id
                            WHERE r.user_id=? ORDER BY r.id""", (user_id,)).fetchall()
    return [{"ts": r["ts"], "from": r["from_status"], "to": r["to_status"], "note": r["note"],
             "by": "Applicant" if r["actor_id"] == user_id else (r["actor_name"] or "Admin")} for r in rows]


def latest_note(user_id: int) -> Optional[str]:
    """The message or reason of the decision in force (what the applicant sees when sent back or rejected)."""
    with read() as c:
        r = c.execute("SELECT to_status, note FROM account_reviews WHERE user_id=? AND to_status IN "
                      "('changes_requested','rejected','approved','pending') ORDER BY id DESC LIMIT 1",
                      (user_id,)).fetchone()
    return r["note"] if r and r["to_status"] in NEEDS_REASON else None


def duplicates(user_id: int) -> List[dict]:
    """What the admin should know before deciding (never a reason by itself): another Channel Partner with the same
    firm name, or the same name in the same PIN code."""
    with read() as c:
        me = c.execute(_QUEUE_SQL.replace("AND u.review_status IS NOT NULL", "") + " AND u.id=?", (user_id,)).fetchone()
        if me is None:
            return []
        out = []
        if me["firm_name"]:
            for o in c.execute("""SELECT u.id, u.name, u.review_status FROM users u JOIN partner_profiles p ON p.user_id=u.id
                                  WHERE lower(p.firm_name)=? AND u.id<>?""", (me["firm_name"].lower(), user_id)):
                out.append({"kind": "firm", "user_id": o["id"],
                            "text": f"Same firm name as {o['name']} ({STATUSES[o['review_status'] or 'approved'].lower()})."})
        if me["pin"]:
            for o in c.execute("""SELECT u.id, u.review_status FROM users u JOIN partner_profiles p ON p.user_id=u.id
                                  WHERE p.pin=? AND lower(u.name)=? AND u.id<>?""", (me["pin"], me["name"].lower(), user_id)):
                out.append({"kind": "person", "user_id": o["id"],
                            "text": f"Same name and PIN code as another Channel Partner "
                                    f"({STATUSES[o['review_status'] or 'approved'].lower()})."})
    return out


def detail(user_id: int, as_admin: bool) -> dict:
    """One applicant: details (contacts in full for admins, masked for Support Managers), history, duplicate hints,
    and whether the email was checked (Google sign-ups only: decision D3)."""
    with read() as c:
        r = c.execute(_QUEUE_SQL.replace("AND u.review_status IS NOT NULL", "") + " AND u.id=?", (user_id,)).fetchone()
    if r is None:
        raise ReviewError("Channel Partner application not found.", 404, "not_found")
    d = _summary(r, masked=not as_admin)
    d.update(pin=r["pin"], district=r["district"], referred_by=r["referred_by"], email_verified=bool(r["google_sub"] or ("email_verified" in r.keys() and r["email_verified"])),
             note=latest_note(user_id))
    return {"application": d, "history": history(user_id), "duplicates": duplicates(user_id)}


def _tell(r, to: str, note: str) -> dict:
    """Email the applicant about a decision. A failure is reported to the admin and never undoes the decision."""
    from app.services import notify
    base = (get_settings().public_base_url or "").strip().rstrip("/")
    try:
        notify.send_email(r["email"], DECISION_TEMPLATES[to],
                          {"name": r["name"] or "", "reason": note, "link": f"\n\nSign in: {base}/" if base else ""})
        return {"email": "sent"}
    except notify.NotifyError as e:
        return {"email": str(e)}


def decide(user_id: int, to: str, admin: dict, note: str = "") -> dict:
    """An admin approves, asks for changes (message required) or rejects (reason required). The account follows at
    once (users.review_status is read on every request), the history and the activity log keep who, when and why,
    and the applicant is emailed. Returns {"application", "history", "duplicates", "notified"}."""
    from app.services import accounts
    if to not in DECISION_TEMPLATES:
        raise ReviewError("Choose approve, ask for changes or reject.", 422, "bad_decision")
    note = (note or "").strip()[:2000]
    if to in NEEDS_REASON and not note:
        raise ReviewError("Write the message the applicant will see." if to == "changes_requested"
                          else "Write the reason the applicant will see.", 422, "reason_needed")
    with transaction() as c:
        r = _applicant(c, user_id)
        frm = _status(r)
        if (frm, to) not in ADMIN_MOVES:
            raise ReviewError(f"An application that is {STATUSES[frm].lower()} cannot become {STATUSES[to].lower()}.",
                              409, "bad_move")
        c.execute("UPDATE users SET review_status=? WHERE id=?", (to, user_id))
        _record(c, user_id, admin["id"], frm, to, note)
    accounts.log(admin["id"], f"partner_application_{to}", f"user={user_id}")
    from app.services import teams                     # decision D6: a team's seat request follows the decision
    joined = teams.join_on_approval(user_id) if to == "approved" else None
    if to == "rejected":
        teams.drop_request(user_id)
    out = detail(user_id, as_admin=True)
    out["notified"] = _tell(r, to, note)
    out["joined_team"] = joined
    return out


def set_active(user_id: int, active: bool, admin: dict, note: str = "") -> dict:
    """Deactivate (sign-in stops and every session ends at once) or reactivate a Channel Partner account."""
    from app.services import accounts
    with read() as c:
        r = _applicant(c, user_id)
    if bool(r["active"]) == active:
        raise ReviewError("The account is already " + ("active." if active else "deactivated."), 409, "no_change")
    accounts.update_user(user_id, admin["id"], active=active)
    with transaction() as c:
        _record(c, user_id, admin["id"], _status(r), "reactivated" if active else "deactivated", note)
    accounts.log(admin["id"], "partner_reactivated" if active else "partner_deactivated", f"user={user_id}")
    return detail(user_id, as_admin=True)


# ------------------------------------------------------------------ the applicant's side (stage 4)
REAPPLY_DAYS = 30                                          # decision D8: a rejected applicant may apply again after


def _last(c, user_id: int, to: str):
    return c.execute("SELECT ts FROM account_reviews WHERE user_id=? AND to_status=? ORDER BY id DESC LIMIT 1",
                     (user_id, to)).fetchone()


def approved_at(user_id: int) -> Optional[str]:
    """When the partner was approved (the one-time "your account is active" notice keys on it), or None."""
    with read() as c:
        r = _last(c, user_id, "approved")
    return r["ts"] if r else None


def _reapply_on(c, user_id: int) -> Optional[str]:
    r = _last(c, user_id, "rejected")
    if not r:
        return None
    from datetime import datetime, timedelta
    try:
        return iso(datetime.fromisoformat(r["ts"]) + timedelta(days=REAPPLY_DAYS))
    except ValueError:
        return None


FROM_CUSTOMER = "partner_application_from_customer"       # activity-log action written by apply()


def _was_customer(c, user_id: int) -> bool:
    return c.execute("SELECT 1 FROM activity WHERE user_id=? AND action=? LIMIT 1", (user_id, FROM_CUSTOMER)).fetchone() is not None


def _expires_on(c, user_id: int) -> Optional[str]:
    """Decision D11: when a rejected application's account is deleted (or returned to General User), if the person
    does not apply again first."""
    r = _last(c, user_id, "rejected")
    if not r:
        return None
    from datetime import datetime, timedelta
    try:
        return iso(datetime.fromisoformat(r["ts"]) + timedelta(days=max(1, get_settings().partner_retention_days)))
    except ValueError:
        return None


def sweep() -> dict:
    """Decision D11, run at start-up after every table exists: a Channel Partner applicant rejected
    PARTNER_RETENTION_DAYS ago (90) who has not applied again since is deleted with everything the account holds
    (accounts.delete_user; the decision records stay, without their notes). An applicant who was a General User before
    applying keeps the account and becomes a General User again, so their own loan chats are not lost.
    Returns {"deleted": n, "general_user": n}."""
    from app.services import accounts
    now_iso = iso(now())
    done = {"deleted": 0, "general_user": 0}
    with read() as c:
        rows = c.execute("SELECT id FROM users WHERE account_type='partner' AND role='user' "
                         "AND review_status='rejected'").fetchall()
        due = []
        for r in rows:
            last = c.execute("SELECT to_status FROM account_reviews WHERE user_id=? ORDER BY id DESC LIMIT 1",
                             (r["id"],)).fetchone()
            expires = _expires_on(c, r["id"])
            if last and last["to_status"] == "rejected" and expires and expires <= now_iso:
                due.append((r["id"], _was_customer(c, r["id"])))
    for uid, was_customer in due:
        try:
            if was_customer:
                with transaction() as c:
                    c.execute("UPDATE users SET account_type='customer', review_status=NULL "
                              "WHERE id=? AND review_status='rejected'", (uid,))
                forget_user(uid)
                accounts.log(uid, "partner_application_expired", "back to General User")
                done["general_user"] += 1
            else:
                accounts.delete_user(uid, -1)
                accounts.log(None, "partner_application_expired", f"account {uid} deleted")
                done["deleted"] += 1
        except (LookupError, accounts.AccountError):
            pass
    return done


def _team(user_id: int) -> Optional[str]:
    from app.services import teams
    return teams.request_team(user_id)


def application_view(user_id: int) -> dict:
    """The applicant's own application: status, what happens next, the admin's message or reason, their details, and
    what they may do now (edit, send again, apply again from a date)."""
    with read() as c:
        r = _applicant(c, user_id)
        st = _status(r)
        applied_ts = _last(c, user_id, "pending")
        reapply = _reapply_on(c, user_id) if st == "rejected" else None
        expires = _expires_on(c, user_id) if st == "rejected" else None
        was_customer = _was_customer(c, user_id) if st == "rejected" else False
    can_reapply = bool(reapply) and reapply <= iso(now())
    return {"status": st, "status_label": STATUSES[st], "applied": applied_ts["ts"] if applied_ts else r["created"],
            "name": r["name"], "email": r["email"], "mobile": r["mobile"], "details": profile(user_id) or {},
            "note": latest_note(user_id), "can_edit": st in ("pending", "changes_requested") or can_reapply,
            "can_resubmit": st == "changes_requested" or can_reapply, "reapply_on": reapply,
            "can_reapply": can_reapply, "expires_on": expires, "back_to_general_user": was_customer,
            "team": _team(user_id)}


def _apply_details(user_id: int, data: dict, mobile_required: bool):
    """Check and keep the applicant's details and mobile (one account per mobile). Raises DetailsError."""
    from app.services import accounts
    details = clean(data)
    mobile = str(data.get("mobile") or "").strip()
    if mobile or mobile_required:
        if not mobile:
            raise DetailsError("Enter your mobile number.", "mobile_needed")
        try:
            accounts.set_mobile(user_id, mobile)
        except accounts.AccountError as e:
            raise DetailsError(str(e), "bad_mobile")
    save(user_id, details)


def update_details(user_id: int, data: dict) -> dict:
    """The applicant corrects their details while waiting or after being asked for changes (or before applying
    again)."""
    view = application_view(user_id)
    if not view["can_edit"]:
        raise ReviewError("Your application cannot be changed now.", 409, "not_editable")
    _apply_details(user_id, data, mobile_required=not view["mobile"])
    return application_view(user_id)


def resubmit(user_id: int) -> dict:
    """Send the application again: after changes were asked for, or REAPPLY_DAYS after a rejection."""
    from app.services import accounts
    view = application_view(user_id)
    if not view["can_resubmit"]:
        raise ReviewError("Your application cannot be sent again now." + (
            f" You can apply again from {view['reapply_on'][:10]}." if view["reapply_on"] else ""), 409, "not_now")
    if not (view["details"] or {}).get("pin"):
        raise DetailsError("Enter your PIN code first.", "bad_pin")
    frm = view["status"]
    with transaction() as c:
        c.execute("UPDATE users SET review_status='pending' WHERE id=? AND review_status=?", (user_id, frm))
    applied({**accounts.get_user(user_id), "review_status": frm}, again=True)
    return application_view(user_id)


def apply(user: dict, data: dict) -> dict:
    """A General User applies to be a Channel Partner (decision D8; PARTNER_APPROVAL=on): the account becomes a
    pending partner with the details given, and joins the queue. Nothing changes unless every detail is right."""
    from app.core import permissions
    from app.services import accounts
    if not permissions.partner_approval_on():
        raise ReviewError("Applying to be a Channel Partner is not open.", 404, "not_open")
    if user.get("account_type") != "customer" or user.get("role") != "user":
        raise ReviewError("Only a General User account can apply to be a Channel Partner.", 409, "not_customer")
    clean(data)                                            # every detail checked before anything changes
    _apply_details(user["id"], data, mobile_required=not user.get("mobile"))
    with transaction() as c:
        c.execute("UPDATE users SET account_type='partner', review_status='pending' WHERE id=? AND account_type='customer'",
                  (user["id"],))
    applied({**accounts.get_user(user["id"]), "review_status": None})
    accounts.log(user["id"], "partner_application_from_customer", "")
    return application_view(user["id"])
