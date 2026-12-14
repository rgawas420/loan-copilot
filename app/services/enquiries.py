"""Loan Health enquiries: the "Talk to a loan expert" form on the public Marketplace (frontend/src/marketplace/
EnquiryModal.jsx) and Admin > Enquiries (frontend/src/components/EnquiriesAdmin.jsx).

A visitor sends their name, email, mobile, topic and problem, with consent to be contacted. Each enquiry gets a
reference (EQ-0001) and a secret token: the visitor's private link (/marketplace/loan-health?enquiry=<token>) shows
its status and the team's replies, never the internal notes. Admins follow up: status, follow-up date, internal notes
and replies. A reply is emailed too when email sending is set up (notify.py, template "enquiry_reply"); otherwise it
is only on the private link, and the admin can also answer by phone or WhatsApp from the admin screen.

Two kinds of sender, two ways of replying:
  general  a visitor, or a signed-in User (customer) account: the reply goes by email and WhatsApp (sent through the
           WhatsApp Business API when set up, else from the admin's own WhatsApp in one click) and stays on the
           private link.
  partner  a signed-in Channel Partner (decided by the session only, never by the email or mobile typed in): name,
           email and mobile come from the account, the form adds the client's name and loan amount, and the reply
           goes into the partner's Help & Support inbox as a conversation they can answer.

Nothing here logs a name, email, mobile or message.
"""
import re
import secrets
import sqlite3
from contextlib import closing
from datetime import date, datetime, timezone
from typing import Dict, List, Optional

from app.core.config import get_settings
from app.services import db

STATUSES = ("new", "contacted", "follow_up", "resolved", "closed")
OPEN = ("new", "contacted", "follow_up")
TOPICS = {
    "readiness": "Am I ready for a loan?",
    "rejection": "My loan was rejected",
    "emi_burden": "Too many EMIs or a missed EMI",
    "closure": "Loan closure, NOC or settlement",
    "credit_score": "Improve my credit score",
    "business": "Business credit or a business loan",
    "employer": "Credit wellness for my employees",
    "other": "Something else",
}
KINDS = ("general", "partner")
CONSENT_VERSION = 1
CONSENT_TEXT = ("I agree that 9paisa may use these details to contact me about this enquiry by call, WhatsApp or "
                "email. I can withdraw this consent at any time.")
NAME_MAX, EMAIL_MAX, MESSAGE_MAX, COMPANY_MAX, NOTE_MAX = 80, 120, 2000, 120, 4000
EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[A-Za-z]{2,}$")


class EnquiryError(Exception):
    pass


class NotFound(EnquiryError):
    pass


def _iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _conn():
    pg = db.postgres()
    if pg is not None:
        return pg
    c = sqlite3.connect(get_settings().audit_db, timeout=db.BUSY_TIMEOUT_S)
    c.row_factory = sqlite3.Row
    return db.tune(c)


def init_db():
    with closing(_conn()) as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS enquiries(id INTEGER PRIMARY KEY AUTOINCREMENT, token TEXT NOT NULL UNIQUE,
            created TEXT NOT NULL, updated TEXT NOT NULL, name TEXT NOT NULL, email TEXT NOT NULL, mobile TEXT NOT NULL,
            topic TEXT NOT NULL, message TEXT NOT NULL, company TEXT, page TEXT, user_id INTEGER,
            consent_version INTEGER NOT NULL, consent_at TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'new',
            follow_up TEXT, last_reply TEXT);
        CREATE INDEX IF NOT EXISTS enquiries_status ON enquiries(status, created);
        CREATE TABLE IF NOT EXISTS enquiry_events(id INTEGER PRIMARY KEY AUTOINCREMENT, enquiry_id INTEGER NOT NULL,
            ts TEXT NOT NULL, kind TEXT NOT NULL, text TEXT NOT NULL, by_user INTEGER, by_name TEXT, emailed INTEGER);
        CREATE INDEX IF NOT EXISTS enquiry_events_enquiry ON enquiry_events(enquiry_id, id);
        """)
        cols = {r["name"] for r in c.execute("PRAGMA table_info(enquiries)")}
        for col, sql in (("kind", "kind TEXT NOT NULL DEFAULT 'general'"), ("client_name", "client_name TEXT"),
                         ("loan_amount", "loan_amount INTEGER"), ("support_id", "support_id INTEGER")):
            if col not in cols:                      # added after the first version
                c.execute(f"ALTER TABLE enquiries ADD COLUMN {sql}")
        c.commit()


def ref(enquiry_id: int) -> str:
    return f"EQ-{enquiry_id:04d}"


def _clean(text, limit: int) -> str:
    return re.sub(r"[ \t]+", " ", str(text or "")).strip()[:limit]


def mobile_of(text: str) -> Optional[str]:
    """A 10-digit Indian mobile from what was typed (+91, spaces and dashes allowed), or None."""
    digits = re.sub(r"\D", "", str(text or ""))
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    return digits if re.fullmatch(r"[6-9]\d{9}", digits) else None


# ------------------------------------------------------------------ the public form
def kind_of(user: Optional[dict]) -> str:
    """partner for a signed-in Channel Partner (approved or still under review: both have Help & Support), else
    general. Staff count as general (they test the form)."""
    from app.core import permissions
    if not user or user.get("role") in permissions.STAFF_ROLES or (user.get("account_type") or "partner") != "partner":
        return "general"
    return "partner" if permissions.effective_type(user) in (permissions.PARTNER, permissions.PARTNER_PENDING) else "general"


def create(data: dict, user: Optional[dict] = None) -> dict:
    """Save one enquiry from the public form. Returns {"ref", "token", "kind"}."""
    kind = kind_of(user)
    topic = str(data.get("topic") or "")
    message = _clean(data.get("message"), MESSAGE_MAX)
    client, amount = "", None
    if kind == "partner":                        # the account's own details; the form adds the client
        name = _clean(user.get("name") or user.get("email"), NAME_MAX)
        email = _clean(user.get("email"), EMAIL_MAX).lower()
        mobile = mobile_of(user.get("mobile") or data.get("mobile")) or ""
        client = _clean(data.get("client_name"), NAME_MAX)
        if len(client) < 2:
            raise EnquiryError("Enter your client's name.")
        try:
            amount = int(float(str(data.get("loan_amount") or "0").replace(",", ""))) or None
        except ValueError:
            raise EnquiryError("Enter the loan amount in rupees.")
        if amount is not None and not 1000 <= amount <= 10_000_000_000:
            raise EnquiryError("Enter the loan amount in rupees.")
    else:
        name = _clean(data.get("name"), NAME_MAX)
        email = _clean(data.get("email"), EMAIL_MAX).lower()
        mobile = mobile_of(data.get("mobile"))
        if len(name) < 2:
            raise EnquiryError("Enter your full name.")
        if not EMAIL.match(email):
            raise EnquiryError("Enter a valid email address.")
        if not mobile:
            raise EnquiryError("Enter a valid 10-digit mobile number.")
    if topic not in TOPICS:
        raise EnquiryError("Choose what you need help with.")
    if len(message) < 10:
        raise EnquiryError("Tell us a little about your problem (at least 10 characters).")
    if not data.get("consent"):
        raise EnquiryError("Tick the consent box so we can contact you.")
    now, token = _iso(), secrets.token_urlsafe(18)
    page = str(data.get("page") or "")[:200]
    page = page if page.startswith("/marketplace") else ""
    with closing(_conn()) as c:
        cur = c.execute("""INSERT INTO enquiries(token, created, updated, name, email, mobile, topic, message, company, page,
                           user_id, consent_version, consent_at, kind, client_name, loan_amount)
                           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (token, now, now, name, email, mobile, topic, message, _clean(data.get("company"), COMPANY_MAX),
                         page, user["id"] if user else None, CONSENT_VERSION, now, kind, client or None, amount))
        new_id = cur.lastrowid
        if new_id is None:                                       # Postgres: no lastrowid
            new_id = c.execute("SELECT id FROM enquiries WHERE token=?", (token,)).fetchone()["id"]
        c.commit()
    if kind == "general":                       # Leads CRM (LEADS_CRM): the enquiry on the person's lead
        from app.services import leads
        leads.from_enquiry(new_id)
    return {"ref": ref(new_id), "token": token, "id": new_id, "topic": TOPICS[topic], "kind": kind}


def status_link(token: str) -> str:
    base = (get_settings().public_base_url or "").rstrip("/")
    return f"{base}/marketplace/loan-health?enquiry={token}" if base else ""


def public_view(token: str) -> dict:
    """What the visitor's private link shows: the enquiry, its status and the team's replies (never the notes)."""
    if not token or len(token) > 64:
        raise NotFound("This enquiry link is not valid.")
    with closing(_conn()) as c:
        row = c.execute("SELECT * FROM enquiries WHERE token=?", (token,)).fetchone()
        if not row:
            raise NotFound("This enquiry link is not valid.")
        replies = [dict(r) for r in c.execute("SELECT ts, text FROM enquiry_events WHERE enquiry_id=? AND kind='reply' "
                                              "ORDER BY id", (row["id"],)).fetchall()]
    return {"ref": ref(row["id"]), "created": row["created"], "status": row["status"], "name": row["name"],
            "topic": TOPICS.get(row["topic"], row["topic"]), "message": row["message"], "replies": replies}


# ------------------------------------------------------------------ admin
def _summary(row) -> dict:
    d = dict(row)
    d.pop("token", None)
    d["ref"] = ref(d["id"])
    d["topic_label"] = TOPICS.get(d["topic"], d["topic"])
    return d


def counts() -> Dict[str, int]:
    today = date.today().isoformat()
    with closing(_conn()) as c:
        rows = c.execute("SELECT status, COUNT(*) AS n FROM enquiries GROUP BY status").fetchall()
        due = c.execute(f"SELECT COUNT(*) AS n FROM enquiries WHERE follow_up IS NOT NULL AND follow_up <= ? "
                        f"AND status IN ({','.join('?' * len(OPEN))})", (today, *OPEN)).fetchone()["n"]
    out = {s: 0 for s in STATUSES}
    out.update({r["status"]: r["n"] for r in rows})
    out["open"] = sum(out[s] for s in OPEN)
    with closing(_conn()) as c:
        kinds = {r["kind"]: r["n"] for r in c.execute(
            f"SELECT kind, COUNT(*) AS n FROM enquiries WHERE status IN ({','.join('?' * len(OPEN))}) GROUP BY kind",
            OPEN).fetchall()}
    out["open_general"], out["open_partner"] = kinds.get("general", 0), kinds.get("partner", 0)
    out["due"] = due
    out["all"] = sum(out[s] for s in STATUSES)
    return out


def list_(status: str = "open", q: str = "", limit: int = 200, kind: str = "") -> List[dict]:
    """Newest first. status: open (new + contacted + follow-up), due (follow-up date today or earlier), all, or one.
    kind: general / partner, or "" for both."""
    where, args = [], []
    if kind in KINDS:
        where.append("kind=?")
        args.append(kind)
    if status == "open":
        where.append(f"status IN ({','.join('?' * len(OPEN))})")
        args += OPEN
    elif status == "due":
        where.append(f"follow_up IS NOT NULL AND follow_up <= ? AND status IN ({','.join('?' * len(OPEN))})")
        args += [date.today().isoformat(), *OPEN]
    elif status in STATUSES:
        where.append("status=?")
        args.append(status)
    q = (q or "").strip()
    if q:
        m = re.fullmatch(r"(?i)eq-?0*(\d+)", q)
        if m:
            where.append("id=?")
            args.append(int(m.group(1)))
        else:
            like = f"%{q.lower()}%"
            where.append("(LOWER(name) LIKE ? OR LOWER(email) LIKE ? OR mobile LIKE ? OR LOWER(message) LIKE ? "
                         "OR LOWER(COALESCE(company,'')) LIKE ? OR LOWER(COALESCE(client_name,'')) LIKE ?)")
            args += [like] * 6
    sql = "SELECT * FROM enquiries" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY id DESC LIMIT ?"
    with closing(_conn()) as c:
        rows = c.execute(sql, (*args, max(1, min(int(limit), 500)))).fetchall()
    return [_summary(r) for r in rows]


def get(enquiry_id: int) -> dict:
    with closing(_conn()) as c:
        row = c.execute("SELECT * FROM enquiries WHERE id=?", (enquiry_id,)).fetchone()
        if not row:
            raise NotFound("Enquiry not found.")
        events = [dict(r) for r in c.execute("SELECT * FROM enquiry_events WHERE enquiry_id=? ORDER BY id",
                                             (enquiry_id,)).fetchall()]
    out = _summary(row)
    out["events"] = events
    out["link"] = status_link(row["token"])
    return out


def _event(c, enquiry_id: int, kind: str, text: str, admin: dict, emailed: Optional[bool] = None):
    c.execute("INSERT INTO enquiry_events(enquiry_id, ts, kind, text, by_user, by_name, emailed) VALUES (?,?,?,?,?,?,?)",
              (enquiry_id, _iso(), kind, text, admin.get("id"), admin.get("name") or admin.get("email") or "",
               None if emailed is None else int(emailed)))


def update(enquiry_id: int, admin: dict, status: Optional[str] = None, follow_up: Optional[str] = "-") -> dict:
    """Change the status and / or the follow-up date (YYYY-MM-DD, or "" to clear; "-" leaves it)."""
    current = get(enquiry_id)
    sets, args = [], []
    if status is not None and status != current["status"]:
        if status not in STATUSES:
            raise EnquiryError("Unknown status.")
        sets.append("status=?")
        args.append(status)
    if follow_up != "-" and (follow_up or None) != current["follow_up"]:
        if follow_up:
            try:
                date.fromisoformat(follow_up)
            except ValueError:
                raise EnquiryError("Follow-up date must be a date.")
        sets.append("follow_up=?")
        args.append(follow_up or None)
    if not sets:
        return current
    with closing(_conn()) as c:
        c.execute(f"UPDATE enquiries SET {', '.join(sets)}, updated=? WHERE id=?", (*args, _iso(), enquiry_id))
        if status is not None and status != current["status"]:
            _event(c, enquiry_id, "status", status, admin)
        if follow_up != "-" and (follow_up or None) != current["follow_up"]:
            _event(c, enquiry_id, "follow_up", follow_up or "", admin)
        c.commit()
    return get(enquiry_id)


def add_note(enquiry_id: int, admin: dict, text: str) -> dict:
    text = (text or "").strip()[:NOTE_MAX]
    if not text:
        raise EnquiryError("Write the note first.")
    get(enquiry_id)
    with closing(_conn()) as c:
        _event(c, enquiry_id, "note", text, admin)
        c.execute("UPDATE enquiries SET updated=? WHERE id=?", (_iso(), enquiry_id))
        c.commit()
    return get(enquiry_id)


def reply(enquiry_id: int, admin: dict, text: str, send_email: bool = True, send_whatsapp: bool = True) -> dict:
    """Reply to the enquiry. A partner's reply goes into their Help & Support inbox (the first reply opens the
    conversation, later ones add to it). A general enquirer's reply stays on their private link and goes by email
    and WhatsApp when asked. A new enquiry becomes "contacted". Returns the enquiry plus where the reply went,
    "delivery": {"email": "sent" | "off" | "failed: ...", "whatsapp": "sent" | "manual" | "off" | "failed: ...",
     "support": "sent" | "failed: ..." (partners)}."""
    from app.services import notify, support
    text = (text or "").strip()[:NOTE_MAX]
    if not text:
        raise EnquiryError("Write the reply first.")
    e = get(enquiry_id)
    states: dict = {}
    mailed = False
    if e["kind"] == "partner" and e["user_id"]:
        try:
            if e["support_id"]:
                support.send(e["support_id"], admin, text, as_admin=True)
                sid = e["support_id"]
            else:
                about = f"{e['ref']}: {e['topic_label']}" + (f" for {e['client_name']}" if e["client_name"] else "")
                sid = support.start_for_partner(admin, e["user_id"], about, text, category="other")
            states["support"] = "sent"
        except support.SupportError as err:
            raise EnquiryError(f"The reply could not reach the partner's Help & Support inbox: {err}")
    else:
        sid = None
        link = status_link(_token(enquiry_id))
        values = {"name": e["name"], "ref": e["ref"], "reply": text, "link": link}
        states["email"] = states["whatsapp"] = "off"
        if send_email:
            try:
                notify.send_email(e["email"], "enquiry_reply", {**values, "link": f"\n\nSee your enquiry and our replies: {link}" if link else ""})
                mailed, states["email"] = True, "sent"
            except notify.NotifyError as err:
                states["email"] = f"failed: {err}"
        if send_whatsapp and e["mobile"]:
            try:
                notify.send_whatsapp(e["mobile"], values)
                states["whatsapp"] = "sent"
            except notify.WhatsAppManual:
                states["whatsapp"] = "manual"
            except notify.NotifyError as err:
                states["whatsapp"] = f"failed: {err}"
    with closing(_conn()) as c:
        _event(c, enquiry_id, "reply", text, admin, emailed=mailed)
        status = "contacted" if e["status"] == "new" else e["status"]
        c.execute("UPDATE enquiries SET updated=?, last_reply=?, status=?, support_id=COALESCE(support_id, ?) WHERE id=?",
                  (_iso(), _iso(), status, sid, enquiry_id))
        if status != e["status"]:
            _event(c, enquiry_id, "status", status, admin)
        c.commit()
    return {**get(enquiry_id), "delivery": states}


def _token(enquiry_id: int) -> str:
    with closing(_conn()) as c:
        return c.execute("SELECT token FROM enquiries WHERE id=?", (enquiry_id,)).fetchone()["token"]
