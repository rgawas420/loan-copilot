"""Loan cases of a New Chat conversation or a Document Chat session ("doc:<id>", one customer per session): the
structured memory of each customer / loan the partner discusses, kept apart from the chat messages themselves (which
the conversation keeps, unchanged). Figures read from documents are never stored here: Document Chat reads them
from the files each time (app/rag/doc_calc.py), so they cannot outlive the files.

A case is a set of facts (loan type, employment, city, income, property value ...), each with the message it came
from and when. A changed value never overwrites the old one: the old row is marked superseded by the new one, so
the case's history shows every value it had. What-if values are never stored (app/rag/case_memory.py decides).
One case per conversation is active: the one the latest loan question was about.

Each fact and case remembers the answer message it came with, so editing a sent question can take back exactly what the
removed messages wrote (rewind). Rows from before that have only their source text, which is matched instead.

Cases belong to one user and one conversation: every read and write filters by both, and nothing is written for a
conversation the user does not own. Deleting the conversation (or the user) deletes its cases. Without a
conversation id (API, golden tests) nothing is stored.
"""
import json
import logging
import re
import uuid
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple

from app.services import accounts, sqldb

log = logging.getLogger(__name__)
_ready = False
MAX_CASES = 20                      # per conversation; the oldest stay readable, a new one is still added

# field -> label, in the order a case is shown
FIELDS = [("loan_type", "Loan Type"), ("employment", "Employment"), ("property_location", "Location"),
          ("monthly_income", "Monthly Income"), ("annual_income", "Annual Income"),
          ("annual_turnover", "Annual Turnover"), ("business_vintage", "Business Vintage"),
          ("property_type", "Property Type"), ("property_value", "Property Value"),
          ("loan_amount", "Required Loan"), ("cibil", "CIBIL"), ("existing_emi", "Existing EMI"),
          ("existing_outstanding", "Existing Loan Outstanding"), ("tenure", "Tenure"),
          ("interest_rate", "Interest Rate / ROI"), ("age", "Age"), ("co_applicant_income", "Co-applicant Income"),
          # the 21-point checklist's details (read only when LOAN_CHECKLIST=on: app/rag/case_memory.py)
          ("salary_mode", "Salary Mode"), ("salary_credits", "Salary Credits (months)"), ("constitution", "Constitution"),
          ("occupancy", "Occupancy"), ("facility", "Facility"), ("ownership_proof", "Ownership Proof"),
          ("overdue_6m", "Overdues in 6 Months"), ("max_dpd_6m", "Highest DPD in 6 Months"),
          ("enquiries_6m", "Enquiries in 6 Months"), ("card_dues", "Credit Card Payments"),
          ("employer_category", "Employer Category"), ("bt_app_loan", "Lending-app Loan to Transfer"),
          ("bt_credit_card", "Credit Card Balance to Transfer"),
          # the four business loans' details (read only when NEW_LOAN_TYPES=on: app/rag/business_intake.py)
          ("mach_request", "Machine Request"), ("med_cond", "Equipment Condition"), ("med_borrower", "Medical Borrower"),
          ("msme_facility", "MSME Facility"), ("request_kind", "Fresh / Enhancement / Takeover"),
          ("udyam_class", "Udyam Class"), ("site_tenure", "Project Site"), ("pf_stage", "Project Stage"),
          ("collateral_free", "Without Collateral")]
LABELS = dict(FIELDS)
# shown in the chat's context chip: what the case is about, never a customer's figures
CHIP = ("loan_type", "employment", "property_location", "property_type")
# not yet given: asked about when an answer needs them (an eligibility calculation, a lender's criteria)
WANTED = ("monthly_income", "cibil", "existing_emi", "loan_amount", "property_value", "property_type")


def init_db():
    global _ready
    with closing(accounts._conn()) as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS loan_cases(id TEXT PRIMARY KEY, user_id INTEGER NOT NULL,
            conversation_id TEXT NOT NULL, ordinal INTEGER NOT NULL, original_question TEXT,
            active INTEGER NOT NULL DEFAULT 0, created TEXT NOT NULL, updated TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS loan_cases_conv ON loan_cases(user_id, conversation_id, ordinal);
        CREATE TABLE IF NOT EXISTS loan_case_facts(id TEXT PRIMARY KEY, case_id TEXT NOT NULL, user_id INTEGER NOT NULL,
            field TEXT NOT NULL, value TEXT NOT NULL, amount REAL, kind TEXT NOT NULL, source TEXT,
            created TEXT NOT NULL, superseded_by TEXT, superseded_at TEXT);
        CREATE INDEX IF NOT EXISTS loan_case_facts_case ON loan_case_facts(case_id, created);
        CREATE TABLE IF NOT EXISTS loan_case_messages(user_id INTEGER NOT NULL, conversation_id TEXT NOT NULL,
            message_id TEXT NOT NULL, case_id TEXT NOT NULL, created TEXT NOT NULL,
            PRIMARY KEY (user_id, conversation_id, message_id));
        CREATE TABLE IF NOT EXISTS loan_case_sheet(user_id INTEGER NOT NULL, conversation_id TEXT NOT NULL,
            case_id TEXT NOT NULL, snapshot TEXT NOT NULL, updated TEXT NOT NULL,
            PRIMARY KEY (user_id, conversation_id));
        """)
        if "paused" not in {r["name"] for r in c.execute("PRAGMA table_info(loan_cases)")}:   # added after the first build
            c.execute("ALTER TABLE loan_cases ADD COLUMN paused INTEGER NOT NULL DEFAULT 0")
        for table in ("loan_cases", "loan_case_facts"):                # added for editing a sent question
            if "message_id" not in {r["name"] for r in c.execute(f"PRAGMA table_info({table})")}:
                c.execute(f"ALTER TABLE {table} ADD COLUMN message_id TEXT")
        c.commit()
    _ready = True


def _ensure():
    if not _ready:
        init_db()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def _message_id() -> Optional[str]:
    """The chat answer this request is producing (app/api/routes.py sets it), None outside one."""
    from app.services import rag_debug
    return rag_debug.message_link.get()[1]


def label(key: str) -> str:
    return LABELS.get(key, key.replace("_", " ").title())


@dataclass
class Change:
    """One fact written by a message: new (old is None) or a replaced value."""
    field: str
    value: str
    old: Optional[str] = None
    kind: str = "stated"            # stated | correction | carried (copied from another case of this customer)

    def text(self) -> str:
        return (f"{label(self.field)} {self.old} → {self.value}" if self.old is not None
                else f"{label(self.field)} {self.value}")


@dataclass
class LoanCase:
    id: str
    ordinal: int
    original_question: str = ""
    active: bool = False
    paused: bool = False            # set aside while the chat asks general questions about another product
    created: str = ""
    updated: str = ""
    facts: Dict[str, str] = field(default_factory=dict)          # field -> current value
    amounts: Dict[str, float] = field(default_factory=dict)      # field -> current value in rupees / number
    history: List[dict] = field(default_factory=list)            # every fact row, oldest first

    def get(self, key: str) -> str:
        return self.facts.get(key, "")

    def label(self) -> str:
        """"LAP · Self-employed · Pune": what the case is about (no figures)."""
        return " · ".join(self.facts[k] for k in CHIP if self.facts.get(k)) or f"Case {self.ordinal}"

    def figures(self) -> Dict[str, str]:
        return {k: v for k, v in self.facts.items() if k not in CHIP}

    def missing(self) -> List[str]:
        return [label(k) for k in WANTED if not self.facts.get(k)]

    def as_of(self, when: datetime) -> Dict[str, str]:
        """The case's details as they were at a moment (an answer's time): each field's value written by then and
        not yet replaced, so a report of an older answer shows what that answer was given, not later corrections."""
        out: Dict[str, str] = {}
        for h in self.history:                        # oldest first: a later value of a field replaces an earlier one
            made = datetime.fromisoformat(h["created"])
            gone = datetime.fromisoformat(h["superseded_at"]) if h["superseded_at"] else None
            if made <= when and (gone is None or gone > when):
                out[h["field"]] = h["value"]
        return {k: out[k] for k, _ in FIELDS if k in out}

    def replaced(self) -> List[dict]:
        """Earlier values that a later one replaced (field, value, when, by)."""
        return [h for h in self.history if h["superseded_by"]]

    def public(self) -> dict:
        """For the case's owner (API): the facts, their sources and what was replaced."""
        return {"id": self.id, "ordinal": self.ordinal, "label": self.label(), "active": self.active,
                "original_question": self.original_question, "created": self.created, "updated": self.updated,
                "facts": [{"field": k, "label": label(k), "value": self.facts[k]} for k, _ in FIELDS if k in self.facts],
                "history": [{"field": h["field"], "label": label(h["field"]), "value": h["value"], "kind": h["kind"],
                             "source": h["source"], "created": h["created"],
                             "superseded": bool(h["superseded_by"]), "superseded_at": h["superseded_at"]}
                            for h in self.history]}

    def chip(self, total: int) -> dict:
        """The chat's context indicator: the case's subject only, never income or other figures."""
        return {"id": self.id, "ordinal": self.ordinal, "total": total, "label": self.label(), "paused": self.paused,
                "items": [{"label": label(k), "value": self.facts[k]} for k in CHIP if self.facts.get(k)]}


DOC_PREFIX = "doc:"                 # a Document Chat session's cases: "doc:<session id>"


def doc_scope(session_id: str) -> str:
    return DOC_PREFIX + session_id


def _owned(user_id: Optional[int], conversation_id: Optional[str]) -> bool:
    """The user's own New Chat conversation, or their own live Document Chat session."""
    if not (user_id and conversation_id):
        return False
    if conversation_id.startswith(DOC_PREFIX):
        from app.services import doc_chat_store
        try:
            doc_chat_store.get_session(user_id, conversation_id[len(DOC_PREFIX):])
            return True
        except Exception:
            return False
    return accounts.owns_conversation(user_id, conversation_id)


def _load(c, rows) -> List[LoanCase]:
    cases = {r["id"]: LoanCase(id=r["id"], ordinal=r["ordinal"], original_question=r["original_question"] or "",
                               active=bool(r["active"]), paused=bool(r["paused"]), created=r["created"],
                               updated=r["updated"]) for r in rows}
    if not cases:
        return []
    marks = ",".join("?" * len(cases))
    for f in c.execute(f"SELECT * FROM loan_case_facts WHERE case_id IN ({marks}) ORDER BY created",
                       list(cases)).fetchall():
        case = cases[f["case_id"]]
        case.history.append({k: f[k] for k in ("id", "field", "value", "amount", "kind", "source", "created",
                                                "superseded_by", "superseded_at")})
        if not f["superseded_by"]:
            case.facts[f["field"]] = f["value"]
            if f["amount"] is not None:
                case.amounts[f["field"]] = f["amount"]
            else:
                case.amounts.pop(f["field"], None)
    return sorted(cases.values(), key=lambda x: x.ordinal)


def cases(user_id: Optional[int], conversation_id: Optional[str]) -> List[LoanCase]:
    """The conversation's cases, first one first (this user's only)."""
    if not user_id or not conversation_id:
        return []
    try:
        _ensure()
        with closing(accounts._conn()) as c:
            rows = c.execute("SELECT * FROM loan_cases WHERE user_id=? AND conversation_id=? ORDER BY ordinal",
                             (user_id, conversation_id)).fetchall()
            return _load(c, rows)
    except Exception:
        log.exception("Could not read the loan cases")
        return []


def create(user_id: Optional[int], conversation_id: Optional[str], question: str) -> Optional[LoanCase]:
    """A new case, made the active one; None without an owned conversation (or when storing failed: storing never
    breaks an answer)."""
    if not _owned(user_id, conversation_id):
        return None
    try:
        _ensure()
        now = _now()
        with closing(accounts._conn()) as c:
            n = c.execute("SELECT COALESCE(MAX(ordinal), 0) AS n FROM loan_cases WHERE user_id=? AND conversation_id=?",
                          (user_id, conversation_id)).fetchone()["n"]
            c.execute("UPDATE loan_cases SET active=0 WHERE user_id=? AND conversation_id=?", (user_id, conversation_id))
            cid = uuid.uuid4().hex
            c.execute("INSERT INTO loan_cases(id, user_id, conversation_id, ordinal, original_question, active, created, "
                      "updated, message_id) VALUES (?,?,?,?,?,1,?,?,?)",
                      (cid, user_id, conversation_id, n + 1, question[:2000], now, now, _message_id()))
            c.commit()
        return LoanCase(id=cid, ordinal=n + 1, original_question=question[:2000], active=True, created=now, updated=now)
    except Exception:
        log.exception("Could not create the loan case")
        return None


def activate(user_id: Optional[int], conversation_id: Optional[str], case_id: str) -> bool:
    if not _owned(user_id, conversation_id):
        return False
    try:
        _ensure()
        with closing(accounts._conn()) as c:
            if c.execute("SELECT 1 FROM loan_cases WHERE id=? AND user_id=? AND conversation_id=?",
                         (case_id, user_id, conversation_id)).fetchone() is None:
                return False
            c.execute("UPDATE loan_cases SET active=CASE WHEN id=? THEN 1 ELSE 0 END, paused=0 "
                      "WHERE user_id=? AND conversation_id=?", (case_id, user_id, conversation_id))
            c.commit()
        return True
    except Exception:
        log.exception("Could not switch the active loan case")
        return False


def pause(user_id: Optional[int], conversation_id: Optional[str], case_id: str, paused: bool = True) -> bool:
    """Set the active case aside (general questions about another product follow) or take it up again."""
    if not _owned(user_id, conversation_id):
        return False
    try:
        _ensure()
        with closing(accounts._conn()) as c:
            n = c.execute("UPDATE loan_cases SET paused=? WHERE id=? AND user_id=? AND conversation_id=?",
                          (int(paused), case_id, user_id, conversation_id)).rowcount
            c.commit()
        return n > 0
    except Exception:
        log.exception("Could not pause the loan case")
        return False


def tag(user_id: Optional[int], conversation_id: Optional[str], message_id: Optional[str], case_id: str):
    """Remember which case an answer was about, so later turns about another case can leave it out."""
    if not (message_id and case_id) or not _owned(user_id, conversation_id):
        return
    try:
        _ensure()
        with closing(accounts._conn()) as c:
            c.execute("DELETE FROM loan_case_messages WHERE user_id=? AND conversation_id=? AND message_id=?",
                      (user_id, conversation_id, message_id))
            c.execute("INSERT INTO loan_case_messages(user_id, conversation_id, message_id, case_id, created) "
                      "VALUES (?,?,?,?,?)", (user_id, conversation_id, message_id[:64], case_id, _now()))
            c.commit()
    except Exception:
        log.exception("Could not tag the answer with its loan case")


def message_cases(user_id: Optional[int], conversation_id: Optional[str]) -> Dict[str, str]:
    """answer message id -> the case it was about."""
    if not user_id or not conversation_id:
        return {}
    try:
        _ensure()
        with closing(accounts._conn()) as c:
            rows = c.execute("SELECT message_id, case_id FROM loan_case_messages WHERE user_id=? AND conversation_id=?",
                             (user_id, conversation_id)).fetchall()
        return {r["message_id"]: r["case_id"] for r in rows}
    except Exception:
        log.exception("Could not read the answers' loan cases")
        return {}


def undo(user_id: Optional[int], conversation_id: Optional[str], case_id: str) -> List[Change]:
    """Take back the case's latest update (every value one message wrote): a replaced value is current again, a
    new one is removed. Returns what was taken back (value: the restored one, old: the removed one)."""
    if not _owned(user_id, conversation_id):
        return []
    out: List[Change] = []
    try:
        _ensure()
        with closing(accounts._conn()) as c:
            if c.execute("SELECT 1 FROM loan_cases WHERE id=? AND user_id=? AND conversation_id=?",
                         (case_id, user_id, conversation_id)).fetchone() is None:
                return []
            last = c.execute("SELECT MAX(created) AS t FROM loan_case_facts WHERE case_id=? AND kind != 'carried' "
                             "AND superseded_by IS NULL", (case_id,)).fetchone()["t"]
            if not last:
                return []
            rows = c.execute("SELECT * FROM loan_case_facts WHERE case_id=? AND created=? AND superseded_by IS NULL",
                             (case_id, last)).fetchall()
            for r in rows:
                prev = c.execute("SELECT * FROM loan_case_facts WHERE superseded_by=?", (r["id"],)).fetchone()
                c.execute("DELETE FROM loan_case_facts WHERE id=?", (r["id"],))
                if prev is not None:
                    c.execute("UPDATE loan_case_facts SET superseded_by=NULL, superseded_at=NULL WHERE id=?",
                              (prev["id"],))
                out.append(Change(field=r["field"], value=prev["value"] if prev is not None else "",
                                  old=r["value"], kind="undo"))
            c.execute("UPDATE loan_cases SET updated=? WHERE id=?", (_now(), case_id))
            c.commit()
    except Exception:
        log.exception("Could not undo the loan case update")
        return []
    return out


def rewind(user_id: int, conversation_id: str, removed_ids: List[str] = (), removed_questions: List[str] = (),
           kept_questions: List[str] = (), since: Optional[str] = None):
    """A sent question was edited: forget what its messages and the removed ones wrote. A value they replaced is current
    again, a case they created goes, and the case of the latest remaining answer is the active one. Case sheet values
    stay: the sheet is not rewound, and would not write them again. Raises on failure: an edit must not go ahead with
    the old facts still in place. since: also everything written from this moment on (Document Chat replaces only its
    last exchange, so a time is exact there, whatever language the question was typed in)."""
    if not _owned(user_id, conversation_id):
        return
    _ensure()
    ids = set(removed_ids)
    kept = set(kept_questions)
    old = {q for q in removed_questions if q and q not in kept}        # rows from before facts knew their message
    old_sources = {q[:500] for q in old}
    old_cases = {q[:2000] for q in old}
    with closing(accounts._conn()) as c:
        rows = c.execute("SELECT * FROM loan_cases WHERE user_id=? AND conversation_id=? ORDER BY ordinal",
                         (user_id, conversation_id)).fetchall()
        if rows:
            marks = ",".join("?" * len(rows))
            facts = c.execute(f"SELECT * FROM loan_case_facts WHERE case_id IN ({marks}) ORDER BY created DESC",
                              [r["id"] for r in rows]).fetchall()
            for f in facts:                                            # newest first, so a chain unwinds in order
                written_by_removed = (f["message_id"] in ids if f["message_id"] else f["source"] in old_sources)                     or bool(since and f["created"] >= since)
                if f["kind"] == "case_sheet" or not written_by_removed:
                    continue
                now = c.execute("SELECT superseded_by, superseded_at FROM loan_case_facts WHERE id=?", (f["id"],)).fetchone()
                c.execute("UPDATE loan_case_facts SET superseded_by=?, superseded_at=? WHERE superseded_by=?",
                          (now["superseded_by"], now["superseded_at"], f["id"]))
                c.execute("DELETE FROM loan_case_facts WHERE id=?", (f["id"],))
            linked = c.execute("SELECT case_id FROM loan_case_sheet WHERE user_id=? AND conversation_id=?",
                               (user_id, conversation_id)).fetchone()
            left = []
            for r in rows:
                made_by_removed = (r["message_id"] in ids if r["message_id"] else r["original_question"] in old_cases)                     or bool(since and r["created"] >= since)
                empty = c.execute("SELECT 1 FROM loan_case_facts WHERE case_id=? LIMIT 1", (r["id"],)).fetchone() is None
                if made_by_removed and empty and not (linked and linked["case_id"] == r["id"]):
                    c.execute("DELETE FROM loan_cases WHERE id=?", (r["id"],))
                    c.execute("DELETE FROM loan_case_messages WHERE case_id=?", (r["id"],))
                else:
                    left.append(r)
        else:
            left = []
        if ids:
            c.execute(f"DELETE FROM loan_case_messages WHERE user_id=? AND conversation_id=? AND message_id IN "
                      f"({','.join('?' * len(ids))})", (user_id, conversation_id, *ids))
        if left:
            last = c.execute("SELECT case_id FROM loan_case_messages WHERE user_id=? AND conversation_id=? "
                             "ORDER BY created DESC LIMIT 1", (user_id, conversation_id)).fetchone()
            names = {r["id"] for r in left}
            target = last["case_id"] if last and last["case_id"] in names else \
                next((r["id"] for r in left if r["active"]), left[-1]["id"])
            c.execute("UPDATE loan_cases SET active=CASE WHEN id=? THEN 1 ELSE 0 END, paused=0, updated=? "
                      "WHERE user_id=? AND conversation_id=?", (target, _now(), user_id, conversation_id))
        c.commit()


def sheet_link(user_id: Optional[int], conversation_id: Optional[str]) -> Optional[Tuple[str, Dict[str, str]]]:
    """(the case the chat's case sheet is linked to, the sheet details last copied into it), or None."""
    if not user_id or not conversation_id:
        return None
    try:
        _ensure()
        with closing(accounts._conn()) as c:
            r = c.execute("SELECT case_id, snapshot FROM loan_case_sheet WHERE user_id=? AND conversation_id=?",
                          (user_id, conversation_id)).fetchone()
        return (r["case_id"], json.loads(r["snapshot"] or "{}")) if r else None
    except Exception:
        log.exception("Could not read the case sheet link")
        return None


def link_sheet(user_id: Optional[int], conversation_id: Optional[str], case_id: str, snapshot: Dict[str, str]):
    """Link the chat's case sheet to a case, remembering the sheet details it now matches."""
    if not _owned(user_id, conversation_id):
        return
    try:
        _ensure()
        with closing(accounts._conn()) as c:
            c.execute("DELETE FROM loan_case_sheet WHERE user_id=? AND conversation_id=?", (user_id, conversation_id))
            c.execute("INSERT INTO loan_case_sheet(user_id, conversation_id, case_id, snapshot, updated) VALUES (?,?,?,?,?)",
                      (user_id, conversation_id, case_id, json.dumps(snapshot, ensure_ascii=False), _now()))
            c.commit()
    except Exception:
        log.exception("Could not link the case sheet")


def _norm(v: str) -> str:
    return re.sub(r"[\s,₹.\-_/]+", "", str(v).lower()).replace("rs", "")


def record(user_id: Optional[int], conversation_id: Optional[str], case_id: str, facts: Dict[str, str],
           amounts: Optional[Dict[str, float]] = None, kind: str = "stated", source: str = "") -> List[Change]:
    """Write facts to a case. A value equal to the current one changes nothing; a different one supersedes it
    (kept in the history). Returns what changed."""
    if not facts or not _owned(user_id, conversation_id):
        return []
    amounts = amounts or {}
    out: List[Change] = []
    try:
        _ensure()
        now = _now()
        with closing(accounts._conn()) as c:
            if c.execute("SELECT 1 FROM loan_cases WHERE id=? AND user_id=? AND conversation_id=?",
                         (case_id, user_id, conversation_id)).fetchone() is None:
                return []
            for key, value in facts.items():
                value = str(value).strip()[:200]
                if not value:
                    continue
                cur = c.execute("SELECT id, value, amount FROM loan_case_facts WHERE case_id=? AND field=? AND "
                                "superseded_by IS NULL", (case_id, key)).fetchone()
                amount = amounts.get(key)
                if cur is not None and (_norm(cur["value"]) == _norm(value) or
                                        (amount is not None and cur["amount"] is not None and
                                         abs(cur["amount"] - amount) < 0.5)):
                    continue
                fid = uuid.uuid4().hex
                c.execute("INSERT INTO loan_case_facts(id, case_id, user_id, field, value, amount, kind, source, created, "
                          "message_id) VALUES (?,?,?,?,?,?,?,?,?,?)", (fid, case_id, user_id, key, value, amount, kind,
                                                                       source[:500], now, _message_id()))
                if cur is not None:
                    c.execute("UPDATE loan_case_facts SET superseded_by=?, superseded_at=? WHERE id=?",
                              (fid, now, cur["id"]))
                out.append(Change(field=key, value=value, old=cur["value"] if cur is not None else None, kind=kind))
            if out:
                c.execute("UPDATE loan_cases SET updated=? WHERE id=?", (now, case_id))
            c.commit()
    except Exception:
        log.exception("Could not store the loan case details")
        return []
    return out


def forget(user_id: int, conversation_id: str, c=None):
    """Delete a conversation's cases (when the conversation is deleted). c: the caller's open connection."""
    def run(conn):
        if not sqldb.table_exists(conn, "loan_cases"):
            return
        ids = [r["id"] for r in conn.execute("SELECT id FROM loan_cases WHERE user_id=? AND conversation_id=?",
                                             (user_id, conversation_id)).fetchall()]
        if ids:
            conn.execute(f"DELETE FROM loan_case_facts WHERE case_id IN ({','.join('?' * len(ids))})", ids)
        conn.execute("DELETE FROM loan_cases WHERE user_id=? AND conversation_id=?", (user_id, conversation_id))
        for table in ("loan_case_messages", "loan_case_sheet"):
            if sqldb.table_exists(conn, table):
                conn.execute(f"DELETE FROM {table} WHERE user_id=? AND conversation_id=?", (user_id, conversation_id))
    if c is not None:
        run(c)
        return
    with closing(accounts._conn()) as conn:
        run(conn)
        conn.commit()


def forget_user(user_id: int, c=None):
    """Delete every case of a user (when the account is deleted)."""
    def run(conn):
        if not sqldb.table_exists(conn, "loan_cases"):
            return
        conn.execute("DELETE FROM loan_case_facts WHERE user_id=?", (user_id,))
        conn.execute("DELETE FROM loan_cases WHERE user_id=?", (user_id,))
        for table in ("loan_case_messages", "loan_case_sheet"):
            if sqldb.table_exists(conn, table):
                conn.execute(f"DELETE FROM {table} WHERE user_id=?", (user_id,))
    if c is not None:
        run(c)
        return
    with closing(accounts._conn()) as conn:
        run(conn)
        conn.commit()
