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
        """)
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
    tries = [("user_id=?", user.get("id"))]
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
        c.execute("UPDATE leads SET mobile=?, hot=1, consent_version=?, consent_at=COALESCE(consent_at, ?), updated=? "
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
    """Web Push to admins: a Hot lead (loan type and city only, never the person's details)."""
    try:
        from app.services import admin_push
        what = ", ".join(x for x in ((case["loan_type"], case["city"]) if case else ()) if x) or "Loan request"
        admin_push.notify("Hot lead: asked to be contacted", f"{ref(lead_id)}: {what}", "/copilot#/admin/leads",
                          f"lead-{lead_id}")
    except Exception:
        log.exception("Hot lead alert failed")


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
    return out


def counts() -> Dict[str, int]:
    """Leads per stage, plus open, Hot (open), consent not asked (open), follow-ups due today and overdue, all."""
    today = date.today().isoformat()
    closed = ",".join("?" * len(CLOSED))
    with closing(_conn()) as c:
        rows = c.execute("SELECT stage, COUNT(*) AS n FROM leads GROUP BY stage").fetchall()

        def n(where: str, *args) -> int:
            return c.execute(f"SELECT COUNT(*) AS n FROM leads WHERE stage NOT IN ({closed}) AND {where}",
                             (*CLOSED, *args)).fetchone()["n"]
        extra = {"hot": n("hot=1"), "not_asked": n("consent_at IS NULL"),
                 "due": n("follow_up = ?", today), "overdue": n("follow_up IS NOT NULL AND follow_up < ?", today)}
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


def _row(r, case: Optional[dict]) -> Dict[str, object]:
    out = {k: r[k] for k in r.keys()}
    out.update(ref=ref(r["id"]), hot=bool(r["hot"]), consented=bool(r["consent_at"]), case=case,
               source_label=SOURCES.get(r["source"], r["source"]))
    return out


def list_(view: str = "open", q: str = "", stage: str = "", source: str = "", loan_type: str = "",
          limit: int = 200) -> Dict[str, object]:
    """Admin > Leads: Hot first, then the most recently active. view: open / hot / due (follow-up today) /
    overdue / not_asked (no consent yet) / all; stage, source and loan type narrow it; q finds LD-0001, a name,
    email, mobile, city or loan type. Returns {"leads", "loan_types"}."""
    where, args = [], []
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
        rows = c.execute(sql, (*args, max(1, min(int(limit), 500)))).fetchall()
        cases = _latest_cases(c, [r["id"] for r in rows])
        types = [r["loan_type"] for r in c.execute(
            "SELECT DISTINCT loan_type FROM lead_cases WHERE loan_type IS NOT NULL AND loan_type <> '' ORDER BY loan_type")]
    return {"leads": [_row(r, cases.get(r["id"])) for r in rows], "loan_types": types}


def _admin_get(lead_id: int) -> Dict[str, object]:
    out = get(lead_id)
    out["source_label"] = SOURCES.get(out["source"], out["source"])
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
    values = {"name": lead["name"] or "there", "ref": ref(lead_id), "reply": text, "link": ""}
    states = {"email": "off", "whatsapp": "off"}
    if send_email and lead["email"]:
        try:
            notify.send_email(lead["email"], "lead_reply", values)
            states["email"] = "sent"
        except notify.NotifyError as err:
            states["email"] = f"failed: {err}"
    if send_whatsapp and lead["mobile"]:
        try:
            notify.send_whatsapp(lead["mobile"], values)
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


def list_for_user(user_id: int) -> List[Dict[str, object]]:
    """The person's own leads (ids and consent only): the card uses it after a reload."""
    with closing(_conn()) as c:
        rows = c.execute("SELECT * FROM leads WHERE user_id=? ORDER BY id DESC", (user_id,)).fetchall()
    return [_public(r) for r in rows]


def forget_user(user_id: int, c=None) -> None:
    """Delete the account's leads, their cases and timelines (L10)."""
    own = c is None
    c = c or _conn()
    try:
        ids = [r["id"] for r in c.execute("SELECT id FROM leads WHERE user_id=?", (user_id,)).fetchall()]
        for lead_id in ids:
            c.execute("DELETE FROM lead_events WHERE lead_id=?", (lead_id,))
            c.execute("DELETE FROM lead_cases WHERE lead_id=?", (lead_id,))
        c.execute("DELETE FROM leads WHERE user_id=?", (user_id,))
        if own:
            c.commit()
    finally:
        if own:
            c.close()
