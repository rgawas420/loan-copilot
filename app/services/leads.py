"""Leads (LEADS_CRM_PLAN.md): a General User's (customer account's) loan request, for the 9paisa team to follow up.

Stage 1, capture:
  - a General User's case answer in New Chat (the General User decision card, CUSTOMER_CASE_ANSWERS) and a General
    User's "Find suitable banks" result each record the case on a lead;
  - one lead case per chat case: a follow-up in the same chat updates it (L6); a new case from the same person
    within 30 days is added to their open lead, not a new lead;
  - "Yes, contact me" on the card records consent (L1), the mobile when the account has none (L5, kept on the lead
    only, never on the account), marks the lead Hot and alerts the admins.

Partners, bankers and staff never create leads (L3). LEADS_CRM: off (nothing recorded), admins (recorded; only admins
see Admin > Leads) or on. Capture never affects an answer: any failure is logged without personal data and skipped.
Nothing here logs a name, email, mobile or message (L10). Deleting the account deletes its leads (forget_user).
"""
import json
import logging
import re
import sqlite3
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from typing import Dict, List, Optional

from app.core.config import get_settings
from app.services import db

log = logging.getLogger(__name__)

STAGES = ("new", "contacted", "documents", "logged_in", "sanctioned", "disbursed", "lost")
CLOSED = ("disbursed", "lost")
SOURCES = {"new_chat": "New Chat", "find_banks": "Find suitable banks", "enquiry": "Enquiry"}
SAME_PERSON_DAYS = 30                      # a new case within this many days joins the person's open lead (L6)
CONSENT_VERSION = 1
CONSENT_TEXT = ("I agree that the 9paisa team may contact me about this loan request by call, WhatsApp or email. "
                "I can withdraw this consent at any time.")
NAME_MAX, EMAIL_MAX, TEXT_MAX = 80, 120, 400


class LeadError(Exception):
    pass


class NotFound(LeadError):
    pass


def mode() -> str:
    v = (get_settings().leads_crm or "off").strip().lower()
    return v if v in ("off", "admins", "on") else "off"


def enabled() -> bool:
    """Leads are recorded (admins and on); off records nothing."""
    return mode() != "off"


def _iso(t: Optional[datetime] = None) -> str:
    return (t or datetime.now(timezone.utc)).isoformat(timespec="seconds")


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
        CREATE TABLE IF NOT EXISTS leads(id INTEGER PRIMARY KEY AUTOINCREMENT, created TEXT NOT NULL,
            updated TEXT NOT NULL, source TEXT NOT NULL, user_id INTEGER, name TEXT NOT NULL DEFAULT '',
            email TEXT NOT NULL DEFAULT '', mobile TEXT NOT NULL DEFAULT '', stage TEXT NOT NULL DEFAULT 'new',
            owner_id INTEGER, hot INTEGER NOT NULL DEFAULT 0, consent_version INTEGER, consent_at TEXT,
            follow_up TEXT, lost_reason TEXT);
        CREATE INDEX IF NOT EXISTS leads_stage ON leads(stage, updated);
        CREATE INDEX IF NOT EXISTS leads_user ON leads(user_id);
        CREATE TABLE IF NOT EXISTS lead_cases(id INTEGER PRIMARY KEY AUTOINCREMENT, lead_id INTEGER NOT NULL,
            created TEXT NOT NULL, updated TEXT NOT NULL, source TEXT NOT NULL, case_key TEXT NOT NULL UNIQUE,
            conversation_id TEXT, loan_type TEXT, city TEXT, amount_asked TEXT, monthly_income TEXT,
            employment TEXT, summary TEXT NOT NULL DEFAULT '{}');
        CREATE INDEX IF NOT EXISTS lead_cases_lead ON lead_cases(lead_id, id);
        CREATE TABLE IF NOT EXISTS lead_events(id INTEGER PRIMARY KEY AUTOINCREMENT, lead_id INTEGER NOT NULL,
            ts TEXT NOT NULL, kind TEXT NOT NULL, text TEXT NOT NULL DEFAULT '', by_user INTEGER, by_name TEXT);
        CREATE INDEX IF NOT EXISTS lead_events_lead ON lead_events(lead_id, id);
        CREATE TABLE IF NOT EXISTS lead_lenders(id INTEGER PRIMARY KEY AUTOINCREMENT, lead_id INTEGER NOT NULL,
            lender TEXT NOT NULL, created TEXT NOT NULL, updated TEXT NOT NULL, login_date TEXT,
            status TEXT NOT NULL DEFAULT 'pending', amount_sanctioned INTEGER, note TEXT);
        CREATE INDEX IF NOT EXISTS lead_lenders_lead ON lead_lenders(lead_id, id);
        CREATE INDEX IF NOT EXISTS lead_cases_source ON lead_cases(source, case_key);
        CREATE TABLE IF NOT EXISTS lead_reminders(day TEXT PRIMARY KEY, sent TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS lead_documents(lead_id INTEGER NOT NULL, item TEXT NOT NULL, received INTEGER NOT NULL,
            ts TEXT NOT NULL, by_name TEXT, PRIMARY KEY(lead_id, item));
        """)
        cols = {r["name"] for r in c.execute("PRAGMA table_info(leads)")}
        if "consent_source" not in cols:              # Stage 5: "card" (Yes, contact me) or "enquiry" (the form)
            c.execute("ALTER TABLE leads ADD COLUMN consent_source TEXT")
        c.commit()


def ref(lead_id: int) -> str:
    return f"LD-{lead_id:04d}"


def _clean(text, limit: int) -> str:
    return " ".join(str(text or "").split())[:limit]


def _event(c, lead_id: int, kind: str, text: str = "", by: Optional[dict] = None):
    c.execute("INSERT INTO lead_events(lead_id, ts, kind, text, by_user, by_name) VALUES (?,?,?,?,?,?)",
              (lead_id, _iso(), kind, _clean(text, TEXT_MAX), (by or {}).get("id"),
               _clean((by or {}).get("name") or (by or {}).get("email"), NAME_MAX) or None))


def _insert_id(c, sql: str, args: tuple, table: str, key_col: str, key) -> int:
    cur = c.execute(sql, args)
    new_id = cur.lastrowid
    if new_id is None:                                   # Postgres: no lastrowid
        new_id = c.execute(f"SELECT id FROM {table} WHERE {key_col}=? ORDER BY id DESC", (key,)).fetchone()["id"]
    return int(new_id)


def _public(row) -> Dict[str, object]:
    """What the card needs: the reference, whether the person already agreed to be contacted, and whether the
    lead has a mobile to call (else "Yes, contact me" asks for one)."""
    return {"id": row["id"], "ref": ref(row["id"]), "consented": bool(row["consent_at"]),
            "has_mobile": bool(row["mobile"])}


# ------------------------------------------------------------------ capture
def case_summary_from_card(card: dict, fields: Optional[Dict[str, str]] = None) -> Dict[str, object]:
    """The lead case from a General User decision card (app/rag/decision_card.py) and the profile's fields."""
    f = fields or {}
    amount = card.get("amount") or {}
    return {"loan_type": card.get("loan_type") or f.get("loan_type") or "", "city": card.get("city") or "",
            "amount_asked": str(amount.get("requested") or f.get("loan_amount") or ""),
            "monthly_income": str(f.get("monthly_income") or ""), "employment": str(f.get("employment") or ""),
            "summary": {"eligible": amount.get("headline") or "", "amount_status": amount.get("status") or "",
                        "amount_text": amount.get("text") or "",
                        "income_unverified": bool(amount.get("income_unverified")),
                        "lenders": [str(x.get("lender")) for x in (card.get("lenders") or []) if x.get("lender")],
                        "clear_first": card.get("clear_first") or "", "missing": list(card.get("missing") or [])}}


def case_summary_from_result(result: dict, case: dict) -> Dict[str, object]:
    """The lead case from a "Find suitable banks" result and the case form."""
    e = result.get("eligibility_calc") or {}
    from app.rag.profile import lakh
    max_loan = e.get("indicative_max_loan")
    city = ""
    try:
        from app.rag import result_bankers
        city = result_bankers._city(case)[0] or ""
    except Exception:
        city = ""
    lenders = [result["top_lender"]] if result.get("top_lender") else []
    lenders += [str(x.get("lender")) for x in (result.get("alternative_lenders") or []) if x.get("lender")]
    return {"loan_type": str(case.get("loan_type") or ""), "city": city,
            "amount_asked": str(case.get("loan_amount") or case.get("requested_loan") or ""),
            "monthly_income": str(case.get("monthly_income") or case.get("net_monthly_income") or ""),
            "employment": str(case.get("employment") or case.get("employment_type") or ""),
            "summary": {"eligible": lakh(float(max_loan)) if isinstance(max_loan, (int, float)) else "",
                        "status": str(result.get("status") or ""),
                        "lenders": list(dict.fromkeys(lenders))[:5],
                        "clear_first": str((result.get("red_flags") or [""])[0] or ""),
                        "missing": [str(m).replace("_", " ") for m in (result.get("missing_fields") or [])][:3]}}


def _account(user_id: int) -> Optional[dict]:
    from app.services import accounts
    return accounts.get_user(user_id)


def _is_customer(user: Optional[dict]) -> bool:
    from app.core import permissions
    return bool(user) and permissions.effective_type(user) == permissions.CUSTOMER


def capture(user_id: Optional[int], source: str, case_key: str, info: Dict[str, object],
            user: Optional[dict] = None, record: bool = True) -> Optional[Dict[str, object]]:
    """Record this case on the person's lead; returns the lead for the card ({"id", "ref", "consented",
    "has_mobile"}) or None (switch off, not a General User, no case key, or an error). record=False (a what-if)
    stores nothing and only returns the lead the case already has."""
    if not enabled() or not user_id or not case_key or source not in SOURCES:
        return None
    try:
        user = user or _account(user_id)
        if not _is_customer(user):                       # partners, bankers and staff are never leads (L3)
            return None
        if not record:
            return _existing(user["id"], case_key)
        return _capture(user, source, case_key, info)
    except Exception:
        log.exception("Lead capture failed")              # no personal data in the log
        return None


def _existing(user_id: int, case_key: str) -> Optional[Dict[str, object]]:
    with closing(_conn()) as c:
        row = c.execute("SELECT l.* FROM leads l JOIN lead_cases k ON k.lead_id = l.id WHERE k.case_key=? AND "
                        "l.user_id=?", (case_key, user_id)).fetchone()
    return _public(row) if row is not None else None


def _capture(user: dict, source: str, case_key: str, info: Dict[str, object]) -> Dict[str, object]:
    now = _iso()
    cols = {k: _clean(info.get(k), TEXT_MAX) for k in ("loan_type", "city", "amount_asked", "monthly_income",
                                                       "employment")}
    summary = json.dumps(info.get("summary") or {}, ensure_ascii=False, default=str)
    with closing(_conn()) as c:
        existing = c.execute("SELECT * FROM lead_cases WHERE case_key=?", (case_key,)).fetchone()
        if existing is not None:                         # the same chat case: a follow-up updates it
            changed = any((existing[k] or "") != v for k, v in cols.items()) or existing["summary"] != summary
            if changed:
                c.execute("UPDATE lead_cases SET updated=?, loan_type=?, city=?, amount_asked=?, monthly_income=?, "
                          "employment=?, summary=? WHERE id=?", (now, *cols.values(), summary, existing["id"]))
                c.execute("UPDATE leads SET updated=? WHERE id=?", (now, existing["lead_id"]))
                _event(c, existing["lead_id"], "case_updated", cols["loan_type"])
            c.commit()
            row = c.execute("SELECT * FROM leads WHERE id=?", (existing["lead_id"],)).fetchone()
            return _public(row)
        lead = _open_lead(c, user)
        if lead is None:
            lead_id = _insert_id(
                c, "INSERT INTO leads(created, updated, source, user_id, name, email, mobile) VALUES (?,?,?,?,?,?,?)",
                (now, now, source, user["id"], _clean(user.get("name"), NAME_MAX),
                 _clean(user.get("email"), EMAIL_MAX).lower(), _mobile(user.get("mobile")) or ""),
                "leads", "user_id", user["id"])
            _event(c, lead_id, "created", SOURCES[source])
        else:
            lead_id = lead["id"]
            c.execute("UPDATE leads SET updated=? WHERE id=?", (now, lead_id))
            _event(c, lead_id, "case_added", SOURCES[source])
        _insert_id(c, "INSERT INTO lead_cases(lead_id, created, updated, source, case_key, conversation_id, loan_type, "
                      "city, amount_asked, monthly_income, employment, summary) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                   (lead_id, now, now, source, case_key, str(info.get("conversation_id") or "") or None,
                    *cols.values(), summary), "lead_cases", "case_key", case_key)
        c.commit()
        return _public(c.execute("SELECT * FROM leads WHERE id=?", (lead_id,)).fetchone())


def _mobile(text) -> Optional[str]:
    from app.services.enquiries import mobile_of
    return mobile_of(text)


def _open_lead(c, user: dict):
    """The person's open lead active in the last 30 days (L6): same account, else same mobile, else same email."""
    since = _iso(datetime.now(timezone.utc) - timedelta(days=SAME_PERSON_DAYS))
    closed = ",".join("?" * len(CLOSED))
    base = f"SELECT * FROM leads WHERE stage NOT IN ({closed}) AND updated >= ? AND "
    tries = [("user_id=?", user.get("id"))] if user.get("id") else []        # a visitor's enquiry: no account
    mobile = _mobile(user.get("mobile"))
    if mobile:
        tries.append(("mobile=?", mobile))
    email = _clean(user.get("email"), EMAIL_MAX).lower()
    if email:
        tries.append(("email=?", email))
    for where, value in tries:
        row = c.execute(base + where + " ORDER BY updated DESC", (*CLOSED, since, value)).fetchone()
        if row is not None:
            return row
    return None


def chat_case_key(conversation_id: Optional[str], case_id: Optional[str]) -> str:
    """One lead case per chat case; a chat without case memory counts as one case. No conversation: no key."""
    return f"new_chat:{conversation_id}:{case_id or '-'}" if conversation_id else ""


def result_case_key(user_id: int, case_id: Optional[str], info: Dict[str, object]) -> str:
    """One lead case per "Find suitable banks" case (the case form's id), else per loan type and city."""
    if case_id:
        return f"find_banks:{user_id}:{case_id}"
    return f"find_banks:{user_id}:{info.get('loan_type') or '-'}:{info.get('city') or '-'}"


# ------------------------------------------------------------------ "Yes, contact me"
def contact_me(lead_id: int, user: dict, mobile: str = "", consent: bool = False) -> Dict[str, object]:
    """The person agrees to be contacted (L1). Only the lead's own account. The mobile is asked for when the lead
    has none (L5) and kept on the lead only. Marks the lead Hot; the first consent alerts the admins."""
    if not consent:
        raise LeadError("Tick the box so the 9paisa team can contact you.")
    with closing(_conn()) as c:
        row = c.execute("SELECT * FROM leads WHERE id=? AND user_id=?", (lead_id, user["id"])).fetchone()
        if row is None:
            raise NotFound("Loan request not found.")
        number = row["mobile"] or _mobile(user.get("mobile")) or _mobile(mobile)
        if not number:
            raise LeadError("Enter a valid 10-digit mobile number.")
        first = not row["consent_at"]
        now = _iso()
        c.execute("UPDATE leads SET mobile=?, hot=1, consent_version=COALESCE(consent_version, ?), "
                  "consent_source=COALESCE(consent_source, 'card'), consent_at=COALESCE(consent_at, ?), updated=? "
                  "WHERE id=?", (number, CONSENT_VERSION, now, now, lead_id))
        if first:
            _event(c, lead_id, "consent", "Asked to be contacted", user)
        c.commit()
        out = _public(c.execute("SELECT * FROM leads WHERE id=?", (lead_id,)).fetchone())
        case = c.execute("SELECT loan_type, city FROM lead_cases WHERE lead_id=? ORDER BY updated DESC",
                         (lead_id,)).fetchone()
    if first:
        _alert_hot(lead_id, case)
    return out


def _alert_hot(lead_id: int, case) -> None:
    """Web Push: a Hot lead (loan type and city only, never the person's details), to its owner when it has one,
    else to the people who see Leads (admins; Support Managers too with LEADS_CRM=on)."""
    try:
        from app.services import admin_push
        what = ", ".join(x for x in ((case["loan_type"], case["city"]) if case else ()) if x) or "Loan request"
        with closing(_conn()) as c:
            owner = c.execute("SELECT owner_id FROM leads WHERE id=?", (lead_id,)).fetchone()["owner_id"]
        to = [owner] if owner else [s["id"] for s in staff() if s["role"] == "admin" or mode() == "on"]
        admin_push.notify("Hot lead: asked to be contacted", f"{ref(lead_id)}: {what}", _lead_url(lead_id),
                          f"lead-{lead_id}", user_ids=to)
    except Exception:
        log.exception("Hot lead alert failed")


def _lead_url(lead_id: Optional[int] = None) -> str:
    return "/copilot#/admin/leads"


# ------------------------------------------------------------------ who sees which leads (Stage 4)
STAFF_ROLES = ("admin", "support_manager")


def can_use(user: Optional[dict]) -> bool:
    """Admins while LEADS_CRM is admins or on; Support Managers only with on (their own and unassigned leads)."""
    if not user or not enabled():
        return False
    return user.get("role") == "admin" or (user.get("role") == "support_manager" and mode() == "on")


def _scope(viewer: Optional[dict]):
    """SQL limiting leads to what the viewer may see: everything for admins (and internal calls with no viewer),
    a Support Manager's own leads plus unassigned ones."""
    if viewer is None or viewer.get("role") == "admin":
        return "", ()
    return "(owner_id=? OR owner_id IS NULL)", (viewer.get("id"),)


def check_access(lead_id: int, viewer: Optional[dict]) -> None:
    """NotFound (never "forbidden": it does not say the lead exists) when the viewer may not open this lead."""
    sql, args = _scope(viewer)
    with closing(_conn()) as c:
        row = c.execute("SELECT id FROM leads WHERE id=?" + (f" AND {sql}" if sql else ""), (lead_id, *args)).fetchone()
    if row is None:
        raise NotFound("Lead not found.")


def staff() -> List[Dict[str, object]]:
    """Active admins and Support Managers: who a lead can be assigned to."""
    with closing(_conn()) as c:
        rows = c.execute("SELECT id, name, email, role FROM users WHERE role IN ('admin', 'support_manager') AND active=1 "
                         "ORDER BY role, name").fetchall()
    return [{"id": r["id"], "name": r["name"] or r["email"], "role": r["role"]} for r in rows]


def assign(lead_id: int, actor: dict, owner_id: Optional[int]) -> Dict[str, object]:
    """Give the lead to an admin or Support Manager (None: unassigned). An admin assigns anyone; a Support Manager
    can only take an unassigned lead for themselves or hand their own back."""
    check_access(lead_id, actor)
    lead = get(lead_id)
    team = {s["id"]: s for s in staff()}
    if owner_id is not None and owner_id not in team:
        raise LeadError("Choose an admin or a Support Manager.")
    if actor.get("role") != "admin":
        mine, me = lead["owner_id"], actor.get("id")
        if not ((mine is None and owner_id == me) or (mine == me and owner_id is None)):
            raise LeadError("Only an admin can give a lead to someone else.")
    if owner_id == lead["owner_id"]:
        return _admin_get(lead_id)
    with closing(_conn()) as c:
        c.execute("UPDATE leads SET owner_id=?, updated=? WHERE id=?", (owner_id, _iso(), lead_id))
        _event(c, lead_id, "assigned", str(team[owner_id]["name"]) if owner_id else "", actor)
        c.commit()
    if owner_id and owner_id != actor.get("id"):
        try:
            from app.services import admin_push
            case = (lead.get("cases") or [{}])[-1]
            what = ", ".join(x for x in (case.get("loan_type"), case.get("city")) if x) or "Loan request"
            admin_push.notify("A lead was assigned to you", f"{ref(lead_id)}: {what}", _lead_url(lead_id),
                              f"lead-{lead_id}", user_ids=[owner_id])
        except Exception:
            log.exception("Lead assignment alert failed")
    return _admin_get(lead_id)


# ------------------------------------------------------------------ daily follow-up reminders (Stage 4)
REMINDER_HOUR = 9                     # India time: the morning list of follow-ups due today and overdue
IST = timezone(timedelta(hours=5, minutes=30))
_reminder_thread = None


def reminders(today: Optional[str] = None) -> Dict[Optional[int], Dict[str, int]]:
    """Open leads with a follow-up due today or overdue, per owner (None: unassigned)."""
    today = today or datetime.now(IST).date().isoformat()
    closed = ",".join("?" * len(CLOSED))
    with closing(_conn()) as c:
        rows = c.execute(f"SELECT owner_id, follow_up FROM leads WHERE stage NOT IN ({closed}) AND follow_up IS NOT NULL "
                         "AND follow_up <= ?", (*CLOSED, today)).fetchall()
    out: Dict[Optional[int], Dict[str, int]] = {}
    for r in rows:
        k = out.setdefault(r["owner_id"], {"due": 0, "overdue": 0})
        k["due" if r["follow_up"] == today else "overdue"] += 1
    return out


def send_reminders(today: Optional[str] = None) -> int:
    """Once a day (the first process to claim the day sends; the others skip): each owner gets their count;
    unassigned leads go to the admins. Returns the number of alerts started."""
    today = today or datetime.now(IST).date().isoformat()
    with closing(_conn()) as c:
        try:
            c.execute("INSERT INTO lead_reminders(day, sent) VALUES (?, ?)", (today, _iso()))
            c.commit()
        except Exception:                      # already claimed today (another process, or a restart)
            return 0
    from app.services import admin_push
    sent = 0
    team = staff()
    admins = [s["id"] for s in team if s["role"] == "admin"]
    active = {s["id"] for s in team}
    for owner, n in reminders(today).items():
        to = [owner] if owner in active else admins
        if not to:
            continue
        who = "Unassigned leads" if owner not in active else "Your leads"
        parts = [f"{n['due']} due today" if n["due"] else "", f"{n['overdue']} overdue" if n["overdue"] else ""]
        admin_push.notify(f"{who}: follow-ups", " and ".join(p for p in parts if p), _lead_url(), f"lead-due-{owner}",
                          user_ids=to)
        sent += 1
    return sent


def ensure_reminders() -> None:
    """Start the daily reminder check once per process (app start-up; never in tests)."""
    global _reminder_thread
    if _reminder_thread is not None and _reminder_thread.is_alive():
        return

    def run():
        import time
        while True:
            try:
                if enabled() and datetime.now(IST).hour >= REMINDER_HOUR:
                    send_reminders()
            except Exception:
                log.exception("Lead reminders failed")
            time.sleep(600)

    import threading
    _reminder_thread = threading.Thread(target=run, name="lead-reminders", daemon=True)
    _reminder_thread.start()


# ------------------------------------------------------------------ reading (admin screens build on these)
def get(lead_id: int) -> Dict[str, object]:
    with closing(_conn()) as c:
        row = c.execute("SELECT * FROM leads WHERE id=?", (lead_id,)).fetchone()
        if row is None:
            raise NotFound("Lead not found.")
        cases = c.execute("SELECT * FROM lead_cases WHERE lead_id=? ORDER BY id", (lead_id,)).fetchall()
        events = c.execute("SELECT * FROM lead_events WHERE lead_id=? ORDER BY id", (lead_id,)).fetchall()
    out = {k: row[k] for k in row.keys()}
    out.update(ref=ref(lead_id), hot=bool(row["hot"]), consented=bool(row["consent_at"]),
               cases=[{**{k: x[k] for k in x.keys() if k != "summary"}, "summary": json.loads(x["summary"] or "{}")}
                      for x in cases],
               events=[{k: e[k] for k in e.keys()} for e in events])
    enquiry_ids = [int(x["case_key"].split(":")[1]) for x in cases if x["source"] == "enquiry"]
    if enquiry_ids:                                   # the enquiries' replies, notes and statuses, as they are now
        out["events"] = sorted(out["events"] + _enquiry_events(enquiry_ids), key=lambda e: (e["ts"], str(e["id"])))
    return out


def counts(viewer: Optional[dict] = None) -> Dict[str, int]:
    """Leads per stage, plus open, Hot (open), consent not asked (open), follow-ups due today and overdue, all;
    and the viewer's own open leads ("mine") and the open unassigned ones. Only what the viewer may see."""
    today = date.today().isoformat()
    closed = ",".join("?" * len(CLOSED))
    sql, sargs = _scope(viewer)
    scope = f" AND {sql}" if sql else ""
    with closing(_conn()) as c:
        rows = c.execute("SELECT stage, COUNT(*) AS n FROM leads WHERE 1=1" + scope + " GROUP BY stage", sargs).fetchall()

        def n(where: str, *args) -> int:
            return c.execute(f"SELECT COUNT(*) AS n FROM leads WHERE stage NOT IN ({closed}) AND {where}{scope}",
                             (*CLOSED, *args, *sargs)).fetchone()["n"]
        extra = {"hot": n("hot=1"), "not_asked": n("consent_at IS NULL"),
                 "due": n("follow_up = ?", today), "overdue": n("follow_up IS NOT NULL AND follow_up < ?", today),
                 "mine": n("owner_id = ?", (viewer or {}).get("id") or 0), "unassigned": n("owner_id IS NULL")}
    out = {s: 0 for s in STAGES}
    out.update({r["stage"]: r["n"] for r in rows})
    out["all"] = sum(out[s] for s in STAGES)
    out["open"] = out["all"] - sum(out[s] for s in CLOSED)
    out.update(extra)
    return out


# ------------------------------------------------------------------ Admin > Leads (Stage 2)
VIEWS = ("open", "hot", "due", "overdue", "not_asked", "all")
LOST_REASONS = {"not_reachable": "Not reachable", "not_eligible": "Not eligible", "went_elsewhere": "Went elsewhere",
                "not_interested": "Not interested", "duplicate": "Duplicate", "other": "Other"}
CALL_OUTCOMES = {"answered": "Answered", "no_answer": "No answer", "busy": "Busy / call back",
                 "switched_off": "Switched off", "wrong_number": "Wrong number"}
NOTE_MAX = 4000


def _latest_cases(c, ids: List[int]) -> Dict[int, dict]:
    """Each lead's most recently updated case (what the list shows) and how many cases it has."""
    if not ids:
        return {}
    rows = c.execute(f"SELECT * FROM lead_cases WHERE lead_id IN ({','.join('?' * len(ids))}) ORDER BY updated, id",
                     ids).fetchall()
    out: Dict[int, dict] = {}
    for r in rows:
        n = out.get(r["lead_id"], {}).get("n", 0) + 1
        out[r["lead_id"]] = {**{k: r[k] for k in r.keys() if k != "summary"},
                             "summary": json.loads(r["summary"] or "{}"), "n": n}
    return out


def _row(r, case: Optional[dict], names: Optional[Dict[int, str]] = None) -> Dict[str, object]:
    out = {k: r[k] for k in r.keys()}
    out.update(ref=ref(r["id"]), hot=bool(r["hot"]), consented=bool(r["consent_at"]), case=case,
               source_label=SOURCES.get(r["source"], r["source"]),
               owner_name=(names or {}).get(r["owner_id"]) if r["owner_id"] else None)
    return out


def list_(view: str = "open", q: str = "", stage: str = "", source: str = "", loan_type: str = "",
          limit: int = 200, viewer: Optional[dict] = None, owner: str = "") -> Dict[str, object]:
    """Admin > Leads: Hot first, then the most recently active. view: open / hot / due (follow-up today) /
    overdue / not_asked (no consent yet) / all; stage, source and loan type narrow it; q finds LD-0001, a name,
    email, mobile, city or loan type; owner: "me", "none" (unassigned) or a staff id. Only the leads the viewer
    may see (_scope). Returns {"leads", "loan_types"}."""
    where, args = [], []
    sql, sargs = _scope(viewer)
    if sql:
        where.append(sql); args += sargs
    if owner == "me":
        where.append("owner_id=?"); args.append((viewer or {}).get("id") or 0)
    elif owner == "none":
        where.append("owner_id IS NULL")
    elif owner.isdigit():
        where.append("owner_id=?"); args.append(int(owner))
    closed = f"stage NOT IN ({','.join('?' * len(CLOSED))})"
    today = date.today().isoformat()
    if view == "open":
        where.append(closed); args += CLOSED
    elif view == "hot":
        where += [closed, "hot=1"]; args += CLOSED
    elif view == "due":
        where += [closed, "follow_up = ?"]; args += [*CLOSED, today]
    elif view == "overdue":
        where += [closed, "follow_up IS NOT NULL AND follow_up < ?"]; args += [*CLOSED, today]
    elif view == "not_asked":
        where += [closed, "consent_at IS NULL"]; args += CLOSED
    if stage in STAGES:
        where.append("stage=?"); args.append(stage)
    if source in SOURCES:
        where.append("source=?"); args.append(source)
    if loan_type:
        where.append("id IN (SELECT lead_id FROM lead_cases WHERE loan_type=?)"); args.append(loan_type)
    q = (q or "").strip()
    if q:
        m = re.fullmatch(r"(?i)ld-?0*(\d+)", q)
        if m:
            where.append("id=?"); args.append(int(m.group(1)))
        else:
            like = f"%{q.lower()}%"
            where.append("(LOWER(name) LIKE ? OR LOWER(email) LIKE ? OR mobile LIKE ? OR id IN (SELECT lead_id FROM "
                         "lead_cases WHERE LOWER(COALESCE(city,'')) LIKE ? OR LOWER(COALESCE(loan_type,'')) LIKE ?))")
            args += [like] * 5
    sql = ("SELECT * FROM leads" + (" WHERE " + " AND ".join(where) if where else "")
           + " ORDER BY hot DESC, updated DESC LIMIT ?")
    with closing(_conn()) as c:
        rows = c.execute(sql, (*args, max(1, min(int(limit), EXPORT_MAX)))).fetchall()
        cases = _latest_cases(c, [r["id"] for r in rows])
        types = [r["loan_type"] for r in c.execute(
            "SELECT DISTINCT loan_type FROM lead_cases WHERE loan_type IS NOT NULL AND loan_type <> '' ORDER BY loan_type")]
    names = {s["id"]: s["name"] for s in staff()}
    return {"leads": [_row(r, cases.get(r["id"]), names) for r in rows], "loan_types": types}


def _admin_get(lead_id: int) -> Dict[str, object]:
    out = get(lead_id)
    out["source_label"] = SOURCES.get(out["source"], out["source"])
    out["lenders"] = lenders(lead_id)
    out["documents"] = documents(out)
    out["suggested_stage"] = suggested_stage(out)
    names = {s["id"]: s["name"] for s in staff()}
    out["owner_name"] = names.get(out["owner_id"]) if out["owner_id"] else None
    return out


def update(lead_id: int, admin: dict, stage: Optional[str] = None, lost_reason: Optional[str] = None,
           follow_up: Optional[str] = "-", hot: Optional[bool] = None) -> Dict[str, object]:
    """Change the stage (Lost needs a reason), the follow-up date (YYYY-MM-DD, "" clears, "-" leaves it) or Hot."""
    cur = get(lead_id)
    sets, args, events = [], [], []
    if stage is not None and stage != cur["stage"]:
        if stage not in STAGES:
            raise LeadError("Unknown stage.")
        if stage == "lost" and lost_reason not in LOST_REASONS:
            raise LeadError("Choose why the lead was lost.")
        sets += ["stage=?", "lost_reason=?"]
        args += [stage, lost_reason if stage == "lost" else None]
        events.append(("stage", stage + (f":{lost_reason}" if stage == "lost" else "")))
    if follow_up != "-" and (follow_up or None) != cur["follow_up"]:
        if follow_up:
            try:
                date.fromisoformat(follow_up)
            except ValueError:
                raise LeadError("The follow-up date must be a date.")
        sets.append("follow_up=?")
        args.append(follow_up or None)
        events.append(("follow_up", follow_up or ""))
    if hot is not None and bool(hot) != cur["hot"]:
        sets.append("hot=?")
        args.append(int(bool(hot)))
        events.append(("hot", "on" if hot else "off"))
    if sets:
        with closing(_conn()) as c:
            c.execute(f"UPDATE leads SET {', '.join(sets)}, updated=? WHERE id=?", (*args, _iso(), lead_id))
            for kind, text in events:
                _event(c, lead_id, kind, text, admin)
            c.commit()
    return _admin_get(lead_id)


def add_note(lead_id: int, admin: dict, text: str) -> Dict[str, object]:
    text = (text or "").strip()[:NOTE_MAX]
    if not text:
        raise LeadError("Write the note first.")
    get(lead_id)
    with closing(_conn()) as c:
        c.execute("INSERT INTO lead_events(lead_id, ts, kind, text, by_user, by_name) VALUES (?,?,?,?,?,?)",
                  (lead_id, _iso(), "note", text, admin.get("id"), _clean(admin.get("name") or admin.get("email"), NAME_MAX)))
        c.execute("UPDATE leads SET updated=? WHERE id=?", (_iso(), lead_id))
        c.commit()
    return _admin_get(lead_id)


def _contacted(c, lead: dict, admin: dict) -> None:
    """A New lead becomes Contacted once the team reaches the person."""
    if lead["stage"] == "new":
        c.execute("UPDATE leads SET stage='contacted' WHERE id=?", (lead["id"],))
        _event(c, lead["id"], "stage", "contacted", admin)


def log_call(lead_id: int, admin: dict, outcome: str, note: str = "") -> Dict[str, object]:
    """A call made to the person (only with consent): its outcome and a short note. An answered call moves a New
    lead to Contacted."""
    lead = get(lead_id)
    if not lead["consented"]:
        raise LeadError("This person has not agreed to be contacted yet.")
    if outcome not in CALL_OUTCOMES:
        raise LeadError("Choose how the call went.")
    text = CALL_OUTCOMES[outcome] + (f": {note.strip()[:NOTE_MAX]}" if (note or "").strip() else "")
    with closing(_conn()) as c:
        c.execute("INSERT INTO lead_events(lead_id, ts, kind, text, by_user, by_name) VALUES (?,?,?,?,?,?)",
                  (lead_id, _iso(), "call", text, admin.get("id"), _clean(admin.get("name") or admin.get("email"), NAME_MAX)))
        c.execute("UPDATE leads SET updated=? WHERE id=?", (_iso(), lead_id))
        if outcome == "answered":
            _contacted(c, lead, admin)
        c.commit()
    return _admin_get(lead_id)


def reply(lead_id: int, admin: dict, text: str, send_email: bool = True, send_whatsapp: bool = True) -> Dict[str, object]:
    """A message to the person by email and / or WhatsApp (only with consent, L1). Returns the lead plus
    "delivery": {"email": "sent" | "off" | "failed: ...", "whatsapp": "sent" | "manual" | "off" | "failed: ..."}.
    A New lead becomes Contacted."""
    from app.services import notify
    text = (text or "").strip()[:NOTE_MAX]
    if not text:
        raise LeadError("Write the message first.")
    lead = get(lead_id)
    if not lead["consented"]:
        raise LeadError("This person has not agreed to be contacted yet.")
    link = _reply_link(lead)
    values = {"name": lead["name"] or "there", "ref": ref(lead_id), "reply": text,
              "link": f"\n\nSee your request: {link}" if link else ""}
    states = {"email": "off", "whatsapp": "off"}
    if send_email and lead["email"]:
        try:
            notify.send_email(lead["email"], "lead_reply", values)
            states["email"] = "sent"
        except notify.NotifyError as err:
            states["email"] = f"failed: {err}"
    if send_whatsapp and lead["mobile"]:
        try:
            notify.send_whatsapp(lead["mobile"], {**values, "link": link})
            states["whatsapp"] = "sent"
        except notify.WhatsAppManual:
            states["whatsapp"] = "manual"
        except notify.NotifyError as err:
            states["whatsapp"] = f"failed: {err}"
    with closing(_conn()) as c:
        c.execute("INSERT INTO lead_events(lead_id, ts, kind, text, by_user, by_name) VALUES (?,?,?,?,?,?)",
                  (lead_id, _iso(), "reply", text, admin.get("id"), _clean(admin.get("name") or admin.get("email"), NAME_MAX)))
        c.execute("UPDATE leads SET updated=? WHERE id=?", (_iso(), lead_id))
        _contacted(c, lead, admin)
        c.commit()
    return {**_admin_get(lead_id), "delivery": states}


# ------------------------------------------------------------------ lender log and documents (Stage 3)
LENDER_STATUSES = {"pending": "Pending", "query": "Query raised", "sanctioned": "Sanctioned", "rejected": "Rejected",
                   "disbursed": "Disbursed", "withdrawn": "Withdrawn"}
LENDER_MAX, AMOUNT_MAX = 80, 10_000_000_000
STAGE_ORDER = {s: i for i, s in enumerate(STAGES)}


def lenders(lead_id: int) -> List[Dict[str, object]]:
    with closing(_conn()) as c:
        rows = c.execute("SELECT * FROM lead_lenders WHERE lead_id=? ORDER BY id", (lead_id,)).fetchall()
    return [{**{k: r[k] for k in r.keys()}, "status_label": LENDER_STATUSES.get(r["status"], r["status"])} for r in rows]


def _rupees(n) -> str:
    from app.rag.profile import lakh
    return lakh(float(n))


def _date_or_none(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)).isoformat()
    except ValueError:
        raise LeadError("The login date must be a date.")


def add_lender(lead_id: int, admin: dict, lender: str, login_date: Optional[str] = None, note: str = "") -> Dict[str, object]:
    """The case was logged in with this lender (one row per lender)."""
    name = _clean(lender, LENDER_MAX)
    if len(name) < 2:
        raise LeadError("Enter the lender's name.")
    get(lead_id)
    when_ = _date_or_none(login_date) or date.today().isoformat()
    now = _iso()
    with closing(_conn()) as c:
        if c.execute("SELECT 1 FROM lead_lenders WHERE lead_id=? AND LOWER(lender)=?", (lead_id, name.lower())).fetchone():
            raise LeadError(f"{name} is already in this lead's lender log.")
        c.execute("INSERT INTO lead_lenders(lead_id, lender, created, updated, login_date, status, note) "
                  "VALUES (?,?,?,?,?,?,?)", (lead_id, name, now, now, when_, "pending", _clean(note, TEXT_MAX) or None))
        _event(c, lead_id, "lender_added", name, admin)
        c.execute("UPDATE leads SET updated=? WHERE id=?", (now, lead_id))
        c.commit()
    return _admin_get(lead_id)


def update_lender(lead_id: int, row_id: int, admin: dict, status: Optional[str] = None, amount: Optional[int] = None,
                  login_date: Optional[str] = "-", note: Optional[str] = None) -> Dict[str, object]:
    """A lender's status (sanctioned and disbursed keep the amount), login date or note."""
    with closing(_conn()) as c:
        row = c.execute("SELECT * FROM lead_lenders WHERE id=? AND lead_id=?", (row_id, lead_id)).fetchone()
    if row is None:
        raise NotFound("Lender not found on this lead.")
    sets, args = [], []
    status = status if status is not None else row["status"]
    if status not in LENDER_STATUSES:
        raise LeadError("Unknown lender status.")
    if amount is not None:
        try:
            amount = int(amount)
        except (TypeError, ValueError):
            raise LeadError("Enter the amount in rupees.")
        if not 0 < amount <= AMOUNT_MAX:
            raise LeadError("Enter the amount in rupees.")
    elif status in ("sanctioned", "disbursed") and row["amount_sanctioned"] is None:
        raise LeadError("Enter the sanctioned amount.")
    sets += ["status=?"]
    args += [status]
    if amount is not None:
        sets.append("amount_sanctioned=?")
        args.append(amount)
    if login_date != "-":
        sets.append("login_date=?")
        args.append(_date_or_none(login_date))
    if note is not None:
        sets.append("note=?")
        args.append(_clean(note, TEXT_MAX) or None)
    now = _iso()
    with closing(_conn()) as c:
        c.execute(f"UPDATE lead_lenders SET {', '.join(sets)}, updated=? WHERE id=?", (*args, now, row_id))
        if status != row["status"] or (amount is not None and amount != row["amount_sanctioned"]):
            shown = amount if amount is not None else row["amount_sanctioned"]
            text = f"{row['lender']}: {LENDER_STATUSES[status]}" + (
                f" {_rupees(shown)}" if status in ("sanctioned", "disbursed") and shown else "")
            _event(c, lead_id, "lender_status", text, admin)
        c.execute("UPDATE leads SET updated=? WHERE id=?", (now, lead_id))
        c.commit()
    return _admin_get(lead_id)


def remove_lender(lead_id: int, row_id: int, admin: dict) -> Dict[str, object]:
    with closing(_conn()) as c:
        row = c.execute("SELECT * FROM lead_lenders WHERE id=? AND lead_id=?", (row_id, lead_id)).fetchone()
        if row is None:
            raise NotFound("Lender not found on this lead.")
        c.execute("DELETE FROM lead_lenders WHERE id=?", (row_id,))
        _event(c, lead_id, "lender_removed", row["lender"], admin)
        c.commit()
    return _admin_get(lead_id)


def _profile_of(employment: str) -> Optional[str]:
    """The checklist's applicant profile (app/services/doc_checklist.py) from the case's employment words."""
    e = (employment or "").lower()
    if "salar" in e:
        return "Salaried"
    if "professional" in e or any(w in e for w in ("doctor", "ca ", "chartered", "architect", "lawyer")):
        return "Self-Employed Professional"
    if "self" in e or "business" in e:
        return "Self-Employed Business"
    return None


def documents(lead: Dict[str, object]) -> Dict[str, object]:
    """The standard document checklist for the lead's latest case (Admin's document checklist templates), with what
    the team has ticked as received: {"groups": [{"group", "items": [{"item", "received", "ts", "by_name"}]}],
    "received", "total"}. Ticks of items no longer on the list are kept (shown under "Other")."""
    cases = lead.get("cases") or []
    latest = max(cases, key=lambda x: (x.get("updated") or "", x.get("id") or 0)) if cases else {}
    groups: Dict[str, List[str]] = {}
    if latest:
        try:
            from app.services import doc_checklist
            groups = doc_checklist.for_case({"loan_type": latest.get("loan_type"),
                                             "profile": _profile_of(str(latest.get("employment") or ""))})
        except Exception:
            log.exception("Lead document checklist unavailable")
    with closing(_conn()) as c:
        ticks = {r["item"]: r for r in c.execute("SELECT * FROM lead_documents WHERE lead_id=?", (lead["id"],))}
    listed = {i for items in groups.values() for i in items}
    other = [i for i in ticks if i not in listed]
    if other:
        groups = {**groups, "Other": other}
    out, received, total = [], 0, 0
    for g, items in groups.items():
        rows = []
        for i in items:
            t = ticks.get(i)
            got = bool(t and t["received"])
            received += got
            total += 1
            rows.append({"item": i, "received": got, "ts": t["ts"] if t else None, "by_name": t["by_name"] if t else None})
        out.append({"group": g, "items": rows})
    return {"groups": out, "received": received, "total": total}


def tick_document(lead_id: int, admin: dict, item: str, received: bool) -> Dict[str, object]:
    item = _clean(item, TEXT_MAX)
    if not item:
        raise LeadError("Which document?")
    get(lead_id)
    now = _iso()
    by = _clean(admin.get("name") or admin.get("email"), NAME_MAX)
    with closing(_conn()) as c:
        c.execute("INSERT INTO lead_documents(lead_id, item, received, ts, by_name) VALUES (?,?,?,?,?) "
                  "ON CONFLICT(lead_id, item) DO UPDATE SET received=excluded.received, ts=excluded.ts, "
                  "by_name=excluded.by_name", (lead_id, item, int(bool(received)), now, by))
        _event(c, lead_id, "document", ("Received: " if received else "Not received: ") + item, admin)
        c.execute("UPDATE leads SET updated=? WHERE id=?", (now, lead_id))
        c.commit()
    return _admin_get(lead_id)


def suggested_stage(lead: Dict[str, object]) -> Optional[str]:
    """The stage the lender log and documents point to, when it is further on than the lead's stage: a lender
    disbursed -> Disbursed; sanctioned -> Sanctioned; any lender logged in -> Logged in; every document received ->
    Documents collected. Never for a Lost or Disbursed lead (the team decides those)."""
    stage = str(lead.get("stage") or "new")
    if stage in CLOSED:
        return None
    statuses = {x["status"] for x in lead.get("lenders") or []}
    docs = lead.get("documents") or {}
    if "disbursed" in statuses:
        want = "disbursed"
    elif "sanctioned" in statuses:
        want = "sanctioned"
    elif statuses - {"withdrawn"}:
        want = "logged_in"
    elif docs.get("total") and docs.get("received") == docs.get("total"):
        want = "documents"
    else:
        return None
    return want if STAGE_ORDER[want] > STAGE_ORDER.get(stage, 0) else None


# ------------------------------------------------------------------ Loan Health enquiries (Stage 5, L2)
def _enquiry_events(ids: List[int]) -> List[Dict[str, object]]:
    from app.services import enquiries
    with closing(_conn()) as c:
        rows = c.execute(f"SELECT * FROM enquiry_events WHERE enquiry_id IN ({','.join('?' * len(ids))}) ORDER BY id",
                         ids).fetchall()
    return [{"id": f"eq{r['id']}", "lead_id": None, "ts": r["ts"], "kind": f"enquiry_{r['kind']}", "text": r["text"],
             "by_user": r["by_user"], "by_name": r["by_name"], "enquiry": enquiries.ref(r["enquiry_id"])} for r in rows]


def from_enquiry(enquiry_id: int) -> Optional[Dict[str, object]]:
    """A General User's or a visitor's Loan Health enquiry on their lead (source "enquiry"). The enquiry form's
    consent counts (recorded as such), and asking for help makes the lead Hot. Channel Partners' enquiries and staff
    tests are not leads. The enquiry keeps its own replies, notes and private link (Admin > Enquiries); the lead page
    shows them. None when LEADS_CRM is off, for a partner or staff enquiry, or on an error."""
    if not enabled():
        return None
    try:
        from app.services import enquiries
        with closing(_conn()) as c:
            e = c.execute("SELECT * FROM enquiries WHERE id=?", (enquiry_id,)).fetchone()
        if e is None or (e["kind"] or "general") != "general":
            return None
        account = _account(e["user_id"]) if e["user_id"] else None
        if account is not None and not _is_customer(account):     # staff testing the form, or a partner
            return None
        person = {"id": e["user_id"] if account else None, "name": e["name"], "email": e["email"], "mobile": e["mobile"]}
        topic = enquiries.TOPICS.get(e["topic"], e["topic"])
        info = {"loan_type": "", "city": "", "amount_asked": "", "monthly_income": "", "employment": "",
                "summary": {"topic": topic, "message": (e["message"] or "")[:600], "enquiry_ref": enquiries.ref(e["id"]),
                            "company": e["company"] or ""}}
        out = _capture(person, "enquiry", f"enquiry:{e['id']}", info)
        with closing(_conn()) as c:
            row = c.execute("SELECT * FROM leads WHERE id=?", (out["id"],)).fetchone()
            if not row["consent_at"]:
                c.execute("UPDATE leads SET consent_at=?, consent_version=?, consent_source='enquiry', hot=1, "
                          "mobile=CASE WHEN mobile='' THEN ? ELSE mobile END WHERE id=?",
                          (e["consent_at"], e["consent_version"], e["mobile"] or "", out["id"]))
                _event(c, out["id"], "consent", f"Consent on the enquiry form ({enquiries.ref(e['id'])})")
            c.commit()
            return _public(c.execute("SELECT * FROM leads WHERE id=?", (out["id"],)).fetchone())
    except Exception:
        log.exception("Lead from an enquiry failed")
        return None


def backfill_enquiries() -> int:
    """Once LEADS_CRM is on: every General User's or visitor's enquiry not yet on a lead (oldest first, so the
    30-day rule groups them as they came). Runs at start-up; safe to repeat. Returns how many were added."""
    if not enabled():
        return 0
    with closing(_conn()) as c:
        done = {r["case_key"] for r in c.execute("SELECT case_key FROM lead_cases WHERE source='enquiry'")}
        ids = [r["id"] for r in c.execute("SELECT id FROM enquiries WHERE COALESCE(kind, 'general')='general' ORDER BY id")]
    added = 0
    for i in ids:
        if f"enquiry:{i}" not in done and from_enquiry(i):
            added += 1
    return added


def _reply_link(lead: Dict[str, object]) -> str:
    """Where the person sees their request: "My loan requests" for an account, else their enquiry's private link."""
    base = (get_settings().public_base_url or "").rstrip("/")
    if lead.get("user_id"):
        return f"{base}/copilot#/requests" if base else ""
    keys = [x["case_key"] for x in lead.get("cases") or [] if x.get("source") == "enquiry"]
    if keys:
        from app.services import enquiries
        try:
            return enquiries.status_link(enquiries._token(int(keys[-1].split(":")[1])))
        except Exception:
            return ""
    return ""


# ------------------------------------------------------------------ "My loan requests" (Stage 5, L9)
PUBLIC_STAGE = {"new": "Received", "contacted": "In touch with you", "documents": "Collecting documents",
                "logged_in": "With lenders", "sanctioned": "Sanctioned", "disbursed": "Disbursed", "lost": "Closed"}
PUBLIC_LENDER = {"pending": "Under review", "query": "Lender has a question", "sanctioned": "Sanctioned",
                 "rejected": "Not approved", "disbursed": "Disbursed"}           # withdrawn: not shown


def for_user(user_id: int) -> List[Dict[str, object]]:
    """The account's own loan requests as the person sees them: reference, a simple stage, each case and the
    lenders with a simple status. Never the owner, internal notes, call log, lost reason or Hot."""
    with closing(_conn()) as c:
        ids = [r["id"] for r in c.execute("SELECT id FROM leads WHERE user_id=? ORDER BY id DESC", (user_id,))]
    out = []
    for i in ids:
        lead = get(i)
        cases = [{"loan_type": x["loan_type"] or (x["summary"] or {}).get("topic") or "Loan", "city": x["city"] or "",
                  "amount_asked": x["amount_asked"] or "", "date": x["created"],
                  "source": SOURCES.get(x["source"], x["source"])} for x in reversed(lead["cases"])]
        logged = [{"lender": x["lender"], "status": PUBLIC_LENDER[x["status"]],
                    "amount": _rupees(x["amount_sanctioned"]) if x["status"] in ("sanctioned", "disbursed")
                    and x["amount_sanctioned"] else ""}
                  for x in lenders(i) if x["status"] in PUBLIC_LENDER]
        out.append({"id": i, "ref": ref(i), "created": lead["created"], "updated": lead["updated"],
                    "stage": lead["stage"], "stage_label": PUBLIC_STAGE.get(lead["stage"], lead["stage"]),
                    "consented": lead["consented"], "has_mobile": bool(lead["mobile"]), "cases": cases, "lenders": logged})
    return out


def list_for_user(user_id: int) -> List[Dict[str, object]]:
    """The person's own leads (ids and consent only): the card uses it after a reload."""
    with closing(_conn()) as c:
        rows = c.execute("SELECT * FROM leads WHERE user_id=? ORDER BY id DESC", (user_id,)).fetchall()
    return [_public(r) for r in rows]


def forget_user(user_id: int, c=None) -> None:
    """Delete the account's leads, their cases, lender log, documents and timelines (L10)."""
    own = c is None
    c = c or _conn()
    try:
        ids = [r["id"] for r in c.execute("SELECT id FROM leads WHERE user_id=?", (user_id,)).fetchall()]
        for lead_id in ids:
            c.execute("DELETE FROM lead_events WHERE lead_id=?", (lead_id,))
            c.execute("DELETE FROM lead_cases WHERE lead_id=?", (lead_id,))
            c.execute("DELETE FROM lead_lenders WHERE lead_id=?", (lead_id,))
            c.execute("DELETE FROM lead_documents WHERE lead_id=?", (lead_id,))
        c.execute("DELETE FROM leads WHERE user_id=?", (user_id,))
        if own:
            c.commit()
    finally:
        if own:
            c.close()


# ------------------------------------------------------------------ reports and CSV export (Stage 6)
PERIODS = {"30": 30, "90": 90, "365": 365, "all": 0}
EXPORT_MAX = 5000


def _since(period: str) -> Optional[str]:
    days = PERIODS.get(str(period), 90)
    return (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(timespec="seconds") if days else None


def _hours(a: str, b: str) -> Optional[float]:
    try:
        return (datetime.fromisoformat(b) - datetime.fromisoformat(a)).total_seconds() / 3600
    except (TypeError, ValueError):
        return None


def _median(xs: List[float]) -> Optional[float]:
    xs = sorted(xs)
    if not xs:
        return None
    m = len(xs) // 2
    return xs[m] if len(xs) % 2 else (xs[m - 1] + xs[m]) / 2


def _ranked(counter: Dict[str, int], labels: Optional[Dict[str, str]] = None) -> List[Dict[str, object]]:
    return [{"key": k, "label": (labels or {}).get(k, k), "n": n}
            for k, n in sorted(counter.items(), key=lambda kv: (-kv[1], kv[0]))]


def report(viewer: Optional[dict] = None, period: str = "90") -> Dict[str, object]:
    """Admin > Leads > Reports, over the leads created in the period that the viewer may see:
    funnel (how many reached each stage, so a lead that was sanctioned and then lost still counts as sanctioned),
    conversion (disbursed / all), leads by source, loan type and city, time from consent to the first call or
    message, open follow-ups due and overdue per owner, lost reasons, and logins / sanctions / disbursals by lender."""
    since = _since(period)
    where, args = [], []
    sql, sargs = _scope(viewer)
    if sql:
        where.append(sql); args += list(sargs)
    if since:
        where.append("created >= ?"); args.append(since)
    with closing(_conn()) as c:
        rows = c.execute("SELECT * FROM leads" + (" WHERE " + " AND ".join(where) if where else ""), args).fetchall()
        ids = [r["id"] for r in rows]
        cases = _latest_cases(c, ids)
        events: Dict[int, list] = {}
        banks: list = []
        for i in range(0, len(ids), 500):           # SQLite caps the number of ? in one query
            part = ids[i:i + 500]
            marks = ",".join("?" * len(part))
            for e in c.execute(f"SELECT lead_id, ts, kind, text FROM lead_events WHERE lead_id IN ({marks}) "
                               "AND kind IN ('stage', 'call', 'reply') ORDER BY id", part).fetchall():
                events.setdefault(e["lead_id"], []).append(e)
            banks += c.execute(f"SELECT lender, status, amount_sanctioned FROM lead_lenders WHERE lead_id IN ({marks})",
                               part).fetchall()
    today = date.today().isoformat()
    names = {s["id"]: s["name"] for s in staff()}
    reached = [0] * (len(STAGES) - 1)                # new .. disbursed
    by_source: Dict[str, int] = {}
    by_type: Dict[str, int] = {}
    by_city: Dict[str, int] = {}
    lost: Dict[str, int] = {}
    owners: Dict[str, Dict[str, object]] = {}
    waits: List[float] = []
    waiting = 0
    for r in rows:
        evs = events.get(r["id"], [])
        went = [r["stage"]] + [e["text"].split(":")[0] for e in evs if e["kind"] == "stage"]
        top = max(STAGE_ORDER[s] for s in went if s in STAGE_ORDER and s != "lost") if any(
            s in STAGE_ORDER and s != "lost" for s in went) else 0
        for i in range(top + 1):
            reached[i] += 1
        by_source[r["source"]] = by_source.get(r["source"], 0) + 1
        case = cases.get(r["id"]) or {}
        lt = (case.get("loan_type") or "").strip() or "Not given"
        city = (case.get("city") or "").strip() or "Not given"
        by_type[lt] = by_type.get(lt, 0) + 1
        by_city[city] = by_city.get(city, 0) + 1
        if r["stage"] == "lost":
            lost[r["lost_reason"] or "other"] = lost.get(r["lost_reason"] or "other", 0) + 1
        if r["consent_at"]:
            first = next((e["ts"] for e in evs if e["kind"] in ("call", "reply") and e["ts"] >= r["consent_at"]), None)
            if first:
                h = _hours(r["consent_at"], first)
                if h is not None:
                    waits.append(max(h, 0.0))
            elif r["stage"] not in CLOSED:
                waiting += 1
        if r["stage"] not in CLOSED and r["follow_up"] and r["follow_up"] <= today:
            key = str(r["owner_id"] or "")
            o = owners.setdefault(key, {"owner_id": r["owner_id"], "label": names.get(r["owner_id"]) or "Unassigned",
                                        "due": 0, "overdue": 0})
            o["due" if r["follow_up"] == today else "overdue"] += 1
    lenders_out: Dict[str, Dict[str, object]] = {}
    for b in banks:
        name = (b["lender"] or "").strip()
        k = lenders_out.setdefault(name.lower(), {"lender": name, "logins": 0, "sanctioned": 0, "sanctioned_amount": 0,
                                                  "disbursed": 0, "disbursed_amount": 0})
        k["logins"] += 1
        amount = int(b["amount_sanctioned"] or 0)
        if b["status"] in ("sanctioned", "disbursed"):
            k["sanctioned"] += 1
            k["sanctioned_amount"] += amount
        if b["status"] == "disbursed":
            k["disbursed"] += 1
            k["disbursed_amount"] += amount
    total = len(rows)
    disbursed = reached[STAGE_ORDER["disbursed"]]
    return {
        "period": str(period) if str(period) in PERIODS else "90",
        "periods": list(PERIODS),
        "scope": "own" if sql else "all",
        "total": total,
        "funnel": [{"stage": s, "n": reached[i]} for i, s in enumerate(STAGES[:-1])],
        "conversion": round(100 * disbursed / total, 1) if total else None,
        "lost_total": sum(lost.values()),
        "by_source": _ranked(by_source, SOURCES),
        "by_loan_type": _ranked(by_type)[:12],
        "by_city": _ranked(by_city)[:12],
        "first_contact": {"median_hours": round(_median(waits), 1) if waits else None, "contacted": len(waits),
                          "waiting": waiting, "within_day": sum(1 for w in waits if w <= 24)},
        "follow_ups": sorted(owners.values(), key=lambda o: (-(o["overdue"] + o["due"]), str(o["label"]))),
        "lost_reasons": _ranked(lost, LOST_REASONS),
        "lenders": sorted(lenders_out.values(), key=lambda x: (-x["disbursed_amount"], -x["sanctioned_amount"],
                                                               -x["logins"], x["lender"].lower())),
    }


EXPORT_COLUMNS = ("Lead", "Created", "Updated", "Source", "Name", "Email", "Mobile", "Stage", "Lost reason", "Owner",
                  "Hot", "Consent", "Follow-up", "Loan type", "City", "Amount asked", "Monthly income", "Employment",
                  "Lenders")


def _cell(v) -> str:
    """Text a spreadsheet will not run as a formula."""
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


def export_csv(admin: dict, view: str = "all", q: str = "", stage: str = "", source: str = "", loan_type: str = "",
               owner: str = "") -> str:
    """The leads the list shows with these filters, as CSV (admins only: it holds names and phone numbers). Each
    exported lead gets an "exported" event, so its history shows who took its details out and when."""
    import csv
    import io
    if (admin or {}).get("role") != "admin":
        raise LeadError("Only an admin can export leads.")
    rows = list_(view, q, stage, source, loan_type, limit=EXPORT_MAX, viewer=admin, owner=owner)["leads"]
    ids = [r["id"] for r in rows]
    logs: Dict[int, List[str]] = {}
    with closing(_conn()) as c:
        for i in range(0, len(ids), 500):
            part = ids[i:i + 500]
            for b in c.execute(f"SELECT lead_id, lender, status FROM lead_lenders WHERE lead_id IN "
                               f"({','.join('?' * len(part))}) ORDER BY id", part).fetchall():
                logs.setdefault(b["lead_id"], []).append(f"{b['lender']} ({LENDER_STATUSES.get(b['status'], b['status'])})")
        now = _iso()
        by_name = _clean(admin.get("name") or admin.get("email"), NAME_MAX)
        for lead_id in ids:
            c.execute("INSERT INTO lead_events(lead_id, ts, kind, text, by_user, by_name) VALUES (?,?,?,?,?,?)",
                      (lead_id, now, "exported", "CSV export", admin.get("id"), by_name))
        c.commit()
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(EXPORT_COLUMNS)
    for r in rows:
        case = r.get("case") or {}
        w.writerow([_cell(x) for x in (
            r["ref"], r["created"], r["updated"], r["source_label"], r["name"], r["email"], r["mobile"], r["stage"],
            LOST_REASONS.get(r["lost_reason"], r["lost_reason"] or ""), r.get("owner_name") or "",
            "yes" if r["hot"] else "", r["consent_at"] or "", r["follow_up"] or "", case.get("loan_type"),
            case.get("city"), case.get("amount_asked"), case.get("monthly_income"), case.get("employment"),
            "; ".join(logs.get(r["id"], [])))])
    return out.getvalue()
