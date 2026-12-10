"""Knowledge gap records (KNOWLEDGE_GAPS_PROMPT.md phase 3; KNOWLEDGE_GAPS_AUDIT.md section 5, decision 10).

A gap is something the app could not conclude because knowledge was missing, never because the customer failed:

  LENDER_POLICY_MISSING         no rules for the lender and loan type, or its rules are silent on a condition the
                                case needs (a property type), or the knowledge base holds no policy for the product
  RETRIEVAL_FAILURE             a policy file could not be read, or the search failed (so "not found" is unknown)
  POLICY_OUTDATED               the lender's rules were verified too long ago to be treated as current
  POLICY_CONFLICT               two approved values for the same fact disagree
  SOURCE_VERIFICATION_REQUIRED  an answer gave figures that could not be matched to their sources
  CUSTOMER_DATA_MISSING         a customer detail the lenders' rules need was not given (per loan type)

kg_gaps holds one row per gap (deduplicated by type, lender, loan type and the policy fields), counted, with a
resolution status. kg_gap_hits holds each time it was met: when, where (city or district as typed, never an
address), which customer details were still needed (field names, never values), the sources the answer read
(titles; never the user's own attachments), the retrieval status and the conversation it came from (opened by its
owner only). No customer values, names, numbers or contact details are stored. Hits are deleted after the answer
monitoring retention period (answer_log.purge) and with the user's account; the gaps, which hold no personal data,
stay until resolved.

How it is collected: a request starts a collector (begin()); the pipeline notes what it finds (note_*), which
writes nothing; the route then saves it once (flush), after the reply is sent. Saving never raises and never
changes an answer. Nothing is collected with KNOWLEDGE_GAPS=off.
"""
import contextvars
import hashlib
import json
import logging
from datetime import timedelta
from typing import Dict, Iterable, List, Optional

from app.services.db import iso, now, read, transaction

log = logging.getLogger(__name__)

LENDER_POLICY_MISSING, RETRIEVAL_FAILURE, POLICY_OUTDATED = "LENDER_POLICY_MISSING", "RETRIEVAL_FAILURE", "POLICY_OUTDATED"
POLICY_CONFLICT, SOURCE_VERIFICATION_REQUIRED = "POLICY_CONFLICT", "SOURCE_VERIFICATION_REQUIRED"
CUSTOMER_DATA_MISSING = "CUSTOMER_DATA_MISSING"
GAP_TYPES = (CUSTOMER_DATA_MISSING, LENDER_POLICY_MISSING, RETRIEVAL_FAILURE, POLICY_OUTDATED, POLICY_CONFLICT,
             SOURCE_VERIFICATION_REQUIRED)
TYPE_LABELS = {CUSTOMER_DATA_MISSING: "Customer detail missing", LENDER_POLICY_MISSING: "Lender policy missing",
               RETRIEVAL_FAILURE: "Could not be read", POLICY_OUTDATED: "Policy outdated",
               POLICY_CONFLICT: "Policy conflict", SOURCE_VERIFICATION_REQUIRED: "Source verification required"}
OPEN, IN_PROGRESS, RESOLVED, DISMISSED = "open", "in_progress", "resolved", "dismissed"
STATUSES = {OPEN: "Open", IN_PROGRESS: "Verification requested", RESOLVED: "Resolved", DISMISSED: "Dismissed"}
SOURCES = ("chat", "recommend", "doc")
MAX_SOURCES, MAX_FIELDS, TEXT = 8, 30, 300

SCHEMA = """
CREATE TABLE IF NOT EXISTS kg_gaps(id INTEGER PRIMARY KEY AUTOINCREMENT, gap_key TEXT NOT NULL UNIQUE,
    gap_type TEXT NOT NULL, lender TEXT NOT NULL DEFAULT '', lender_key TEXT NOT NULL DEFAULT '',
    loan_type TEXT NOT NULL DEFAULT '', policy_fields TEXT NOT NULL DEFAULT '[]', reason TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'open', hits INTEGER NOT NULL DEFAULT 0, first_seen TEXT NOT NULL,
    last_seen TEXT NOT NULL, resolved_at TEXT, resolved_by TEXT, resolution_note TEXT, request_id TEXT);
CREATE INDEX IF NOT EXISTS kg_gaps_filter ON kg_gaps(status, gap_type, loan_type, last_seen);
CREATE INDEX IF NOT EXISTS kg_gaps_lender ON kg_gaps(lender_key, loan_type);
CREATE TABLE IF NOT EXISTS kg_gap_hits(id INTEGER PRIMARY KEY AUTOINCREMENT, gap_id INTEGER NOT NULL, ts TEXT NOT NULL,
    user_id INTEGER, source TEXT NOT NULL DEFAULT 'chat', location TEXT NOT NULL DEFAULT '',
    customer_fields TEXT NOT NULL DEFAULT '[]', sources TEXT NOT NULL DEFAULT '[]',
    retrieval_status TEXT NOT NULL DEFAULT '', conversation_id TEXT, message_id TEXT, doc_session_id TEXT);
CREATE INDEX IF NOT EXISTS kg_gap_hits_gap ON kg_gap_hits(gap_id, ts);
CREATE INDEX IF NOT EXISTS kg_gap_hits_ts ON kg_gap_hits(ts);
CREATE INDEX IF NOT EXISTS kg_gap_hits_user ON kg_gap_hits(user_id);
"""


def init_db():
    with read() as c:
        c.executescript(SCHEMA)
    from app.services import kg_dashboard, rules_regression, verification_requests
    verification_requests.init_db()      # the requests that answer gaps (Stage 5)
    rules_regression.init_db()           # the rules suite's runs after a policy change (decision 7)
    kg_dashboard.init_db()               # what each gap was turned into (Stage 6)
    from app.services import kg_diagnosis
    kg_diagnosis.init_db()               # why a lender's policy is missing (Stage 7): columns on kg_gaps


def on() -> bool:
    from app.intelligence import lender_status
    return lender_status.mode() != "off"


# ------------------------------------------------------------------ collecting (no writes)
_collected: contextvars.ContextVar[Optional[list]] = contextvars.ContextVar("knowledge_gaps", default=None)


def begin() -> Optional[list]:
    """Start collecting for this request (a list the route passes to flush), or None when switched off."""
    if not on():
        return None
    items: list = []
    _collected.set(items)
    return items


def _key(name: str) -> str:
    from app.intelligence.lender_status import _key as lender_key
    return lender_key(name) if name else ""


def _note(gap_type: str, lender: str = "", loan_type: str = "", policy_fields: Iterable[str] = (), reason: str = "",
          customer_fields: Iterable[str] = (), location: str = "", retrieval_status: str = "rules",
          items: Optional[list] = None):
    items = items if items is not None else _collected.get()
    if items is None:
        return
    items.append({"gap_type": gap_type, "lender": (lender or "").strip()[:120], "loan_type": (loan_type or "")[:80],
                  "policy_fields": sorted({str(f)[:60] for f in policy_fields if f})[:MAX_FIELDS],
                  "reason": (reason or "")[:TEXT],
                  "customer_fields": sorted({str(f)[:60] for f in customer_fields if f})[:MAX_FIELDS],
                  "location": (location or "").strip()[:60], "retrieval_status": retrieval_status})


def _criterion(s: str) -> str:
    return str(s).split(":", 1)[0].strip()


def policy_fields_for(loan_type: str) -> List[str]:
    """The policy details a lender's rules would need for this loan type (the comparison's columns)."""
    from app.intelligence.bank_compare import columns_for
    return columns_for(loan_type or "")


def note_lender_results(results: Iterable[dict], loan_type: str, location: str = "", items: Optional[list] = None):
    """Gaps from per-lender results (lender_eligibility.evaluate_lender): the lender's status code says what was
    missing; its unknown checks are the customer details still needed."""
    from app.intelligence import lender_status as ls
    items = items if items is not None else _collected.get()
    if items is None:
        return
    for r in results or []:
        code = r.get("status_code")
        lender, lt = r.get("lender", ""), r.get("loan_type") or loan_type
        customer = [_criterion(m) for m in r.get("missing") or []]
        _lender_gap(code, lender, lt, customer, location, r.get("conflict_fields") or [],
                    r.get("policy_silent") or [], r.get("policy_last_verified"), ls, items)


def note_program_results(matches: Iterable[dict], loan_type: str, location: str = "", items: Optional[list] = None):
    """Gaps from rules-engine program results (rules.match: the questionnaire), best program per lender."""
    from app.intelligence import lender_status as ls
    items = items if items is not None else _collected.get()
    if items is None:
        return
    by: Dict[str, List[dict]] = {}
    for m in matches or []:
        by.setdefault(_key(m.get("lender", "")), []).append(m)
    for progs in by.values():
        b = ls.best(progs)
        if not b:
            continue
        customer = [c["criterion"] for c in b.get("checks") or [] if c.get("result") == "unknown"]
        _lender_gap(b.get("status_code"), b.get("lender", ""), loan_type, customer, location,
                    b.get("conflict_fields") or [], b.get("policy_silent") or [], b.get("policy_last_verified"), ls, items)


def _lender_gap(code, lender, lt, customer, location, conflicts, silent, verified, ls, items):
    note = lambda *a, **kw: _note(*a, items=items, **kw)
    if code == ls.POLICY_NOT_AVAILABLE:
        note(LENDER_POLICY_MISSING, lender, lt, policy_fields_for(lt),
             f"No verified {lt or 'loan'} rules for this lender", customer, location)
    elif code == ls.RETRIEVAL_FAILURE:
        note(RETRIEVAL_FAILURE, lender, lt, [], "The lender's policy file could not be read", customer, location,
             "failed")
    elif code == ls.POLICY_CONFLICT:
        note(POLICY_CONFLICT, lender, lt, conflicts, "Approved policy facts disagree", customer, location)
    elif code == ls.POLICY_OUTDATED:
        note(POLICY_OUTDATED, lender, lt, [], f"Policy last verified {verified or 'on an unknown date'}", customer,
             location)
    elif silent:
        note(LENDER_POLICY_MISSING, lender, lt, ["property"], silent[0], customer, location)
    if customer and code == ls.MORE_INFORMATION_REQUIRED:
        note(CUSTOMER_DATA_MISSING, "", lt, [], "Customer details the lenders' rules need", customer, location)


def note_kb_gap(lender: str, product: str, location: str = ""):
    """New Chat: every search ran and the knowledge base holds no policy for this lender's product (policy_gap)."""
    _note(LENDER_POLICY_MISSING, lender, product, [], "The knowledge base holds no policy document for this product",
          (), location, "not_found")


def note_answer_state(state: str, loan_type: str = "", unsupported: Iterable = (), items: Optional[list] = None):
    """New Chat answer states that are knowledge gaps: a failed search (so "not found" is unknown), and figures that
    could not be matched to their sources (their count only: the figures may be the customer's)."""
    from app.rag import states
    if state == states.RETRIEVAL_FAILURE:
        _note(RETRIEVAL_FAILURE, "", loan_type, [], "The search failed, so the answer could not be looked up", (), "",
              "failed", items=items)
    n = len(list(unsupported or []))
    if n:
        _note(SOURCE_VERIFICATION_REQUIRED, "", loan_type, [],
              f"{n} figure{'s' if n != 1 else ''} in an answer could not be matched to the sources", (), "", "unverified",
              items=items)


# ------------------------------------------------------------------ saving
def gap_key(g: dict) -> str:
    raw = "|".join([g["gap_type"], _key(g.get("lender", "")), g.get("loan_type", ""), ",".join(g.get("policy_fields") or [])])
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


def _source_titles(sources: Optional[list]) -> List[str]:
    """What the answer read: knowledge-base document titles and public pages, never the user's own uploads."""
    out = []
    for s in sources or []:
        if not isinstance(s, dict) or s.get("attachment"):
            continue
        t = s.get("url") if s.get("web") else (s.get("source") or s.get("title"))
        if t:
            out.append(str(t)[:160])
    return list(dict.fromkeys(out))[:MAX_SOURCES]


def flush(user: Optional[dict], items: Optional[list], source: str = "chat", *, conversation_id=None, message_id=None,
          doc_session_id=None, sources: Optional[list] = None) -> int:
    """Save what one request collected; the number of gap hits written. Never raises."""
    if not items:
        return 0
    try:
        titles = json.dumps(_source_titles(sources), ensure_ascii=False)
        t, uid, n = iso(now()), (user or {}).get("id"), 0
        seen, conflicts = set(), []
        with transaction() as c:
            for g in items:
                k = gap_key(g)
                if k in seen:                       # the same gap twice in one answer counts once
                    continue
                seen.add(k)
                row = c.execute("SELECT id, status FROM kg_gaps WHERE gap_key=?", (k,)).fetchone()
                if row is None:
                    c.execute("INSERT INTO kg_gaps(gap_key, gap_type, lender, lender_key, loan_type, policy_fields, "
                              "reason, status, hits, first_seen, last_seen) VALUES (?,?,?,?,?,?,?,?,1,?,?)",
                              (k, g["gap_type"], g["lender"], _key(g["lender"]), g["loan_type"],
                               json.dumps(g["policy_fields"]), g["reason"], OPEN, t, t))
                    gid = c.execute("SELECT id FROM kg_gaps WHERE gap_key=?", (k,)).fetchone()[0]
                else:
                    gid = row[0]
                    # a resolved gap met again is open again: the fix did not reach this case
                    reopen = row[1] in (RESOLVED, DISMISSED)
                    c.execute("UPDATE kg_gaps SET hits=hits+1, last_seen=?, reason=?" +
                              (", status='open', resolved_at=NULL" if reopen else "") + " WHERE id=?",
                              (t, g["reason"], gid))
                if g["gap_type"] == POLICY_CONFLICT and (row is None or row[1] != IN_PROGRESS):
                    conflicts.append(gid)
                c.execute("INSERT INTO kg_gap_hits(gap_id, ts, user_id, source, location, customer_fields, sources, "
                          "retrieval_status, conversation_id, message_id, doc_session_id) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                          (gid, t, uid, source if source in SOURCES else "chat", g["location"],
                           json.dumps(g["customer_fields"]), titles, g["retrieval_status"], conversation_id, message_id,
                           doc_session_id))
                n += 1
        if conflicts:                         # decision 6: a conflict opens a verification request by itself
            from app.services import verification_requests
            verification_requests.open_for_gaps(conflicts)
        return n
    except Exception:
        log.exception("Could not save the knowledge gaps")
        return 0


# ------------------------------------------------------------------ retention and accounts
def purge(retention_days: int) -> int:
    """Hits older than the retention period are deleted; the gaps (no personal data) stay."""
    cutoff = iso(now() - timedelta(days=retention_days))
    with transaction() as c:
        n = c.execute("DELETE FROM kg_gap_hits WHERE ts < ?", (cutoff,)).rowcount
    try:                                  # requests nobody moved for a long time expire (their gaps reopen)
        from app.services import verification_requests
        verification_requests.expire_stale()
    except Exception:
        log.exception("Could not expire stale verification requests")
    return n


def forget_user(user_id: int):
    with transaction() as c:
        c.execute("DELETE FROM kg_gap_hits WHERE user_id=?", (user_id,))


# ------------------------------------------------------------------ reading (admin screens come in Stage 6)
def _view(r) -> dict:
    d = dict(r)
    d["policy_fields"] = json.loads(d.get("policy_fields") or "[]")
    d["type_label"] = TYPE_LABELS.get(d["gap_type"], d["gap_type"])
    d["status_label"] = STATUSES.get(d["status"], d["status"])
    d.pop("gap_key", None)
    return d


def gaps(gap_type: str = "", status: str = "", loan_type: str = "", lender: str = "", limit: int = 200) -> List[dict]:
    where, args = [], []
    for col, v in (("gap_type", gap_type), ("status", status), ("loan_type", loan_type)):
        if v:
            where.append(f"{col}=?")
            args.append(v)
    if lender:
        where.append("lender_key=?")
        args.append(_key(lender))
    sql = "SELECT * FROM kg_gaps" + (" WHERE " + " AND ".join(where) if where else "") + \
          " ORDER BY hits DESC, last_seen DESC LIMIT ?"
    with read() as c:
        return [_view(r) for r in c.execute(sql, (*args, max(1, min(int(limit), 1000))))]


def hits(gap_id: int, limit: int = 50) -> List[dict]:
    """A gap's recent hits, for admins: no customer values are stored, so nothing needs masking here."""
    with read() as c:
        rows = c.execute("SELECT * FROM kg_gap_hits WHERE gap_id=? ORDER BY ts DESC LIMIT ?", (gap_id, limit)).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["customer_fields"], d["sources"] = json.loads(d["customer_fields"]), json.loads(d["sources"])
        out.append(d)
    return out
