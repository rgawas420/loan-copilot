"""Partner feedback on answers, and the admins' review-and-resolution queue (see FEEDBACK_REVIEW.md).

A like / dislike (with a reason for a dislike) is stored with a snapshot of the question and answer and the id of
the answer's trace, so a reviewer sees exactly what the partner saw and how it was produced (Admin > RAG quality >
Feedback). New Chat feedback comes from POST /api/feedback, Document Chat feedback from the Doc Chat rating
(source='doc_chat', conversation_id 'doc:<session id>').

Lifecycle (TRANSITIONS is the only source of truth; every change is a feedback_events row = the item's timeline):

    new (To review) -> in_review -> confirmed -> fix_in_progress -> resolved -> verified
                    +-> dismissed (dismiss_reason required)    resolved needs root_cause + fix_type (+ a note unless
                    +-> duplicate (duplicate_of)                the fix is a golden test); verified needs a re-run
                    +-> needs_info (asked the partner)          after the resolve
    resolved / verified / dismissed / duplicate can be reopened (-> new or in_review).

Rows from before the workflow: 'golden' became 'resolved' with fix_type 'golden_added' (one 'imported' event each).
"""
import csv
import io
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from typing import Iterable, List, Optional

from app.core.config import get_settings
from app.services import db

REASONS = {
    "wrong_figure": "Wrong figure (rate, payout, amount, code)",
    "wrong_contact": "Wrong contact or phone number",
    "outdated": "Outdated information",
    "wrong_lender": "Wrong lender or product",
    "not_found_but_exists": "Said not found, but the information exists",
    "incomplete": "Incomplete or missing details",
    "other": "Something else",
}
STATUSES = {
    "new": "To review", "in_review": "In review", "needs_info": "Asked the partner", "confirmed": "Mistake confirmed",
    "fix_in_progress": "Fix in progress", "resolved": "Resolved", "verified": "Verified", "dismissed": "Dismissed",
    "duplicate": "Duplicate",
}
OPEN = ("new", "in_review", "needs_info", "confirmed", "fix_in_progress")     # still needs work (SLA applies)
REOPEN = ("new", "in_review")
TRANSITIONS = {
    "new": ("in_review", "needs_info", "confirmed", "dismissed", "duplicate"),
    "in_review": ("new", "needs_info", "confirmed", "dismissed", "duplicate"),
    "needs_info": ("in_review", "confirmed", "dismissed", "duplicate"),
    "confirmed": ("in_review", "fix_in_progress", "resolved", "dismissed"),
    "fix_in_progress": ("confirmed", "resolved"),
    "resolved": ("verified",) + REOPEN,
    "verified": REOPEN,
    "dismissed": ("confirmed",) + REOPEN,
    "duplicate": REOPEN,
}
DISMISS_REASONS = {
    "answer_correct": "The answer was right", "partner_misread": "Partner misread the answer",
    "out_of_scope": "Out of scope", "cannot_reproduce": "Cannot reproduce", "other": "Other",
}
ROOT_CAUSES = {
    "retrieval_miss": "Retrieval missed the right passage", "wrong_chunk_used": "Wrong passage used",
    "kb_outdated": "Knowledge base outdated", "kb_missing": "Knowledge base missing the information",
    "kb_wrong": "Knowledge base wrong", "rules_engine": "Rules engine", "prompt_or_format": "Prompt or format",
    "calculation": "Calculation", "language_translation": "Language / translation", "intake_misread": "Intake misread",
    "model_error": "Model error", "other": "Other",
}
FIX_TYPES = {
    "kb_updated": "Knowledge base updated", "kb_added": "Knowledge base document added", "rule_changed": "Rule changed",
    "prompt_changed": "Prompt changed", "code_fixed": "Code fixed", "golden_added": "Golden test added",
    "none": "No change needed",
}
PRIORITIES = ("low", "normal", "high", "urgent")
SOURCES = {"new_chat": "New Chat", "doc_chat": "Document Chat"}
HIGH_REASONS = ("wrong_figure", "wrong_contact")
DOC_PREFIX = "doc:"

# Added after the first release (additive; init_db adds the missing ones).
_ADDED_COLUMNS = {
    "source": "TEXT NOT NULL DEFAULT 'new_chat'", "assignee": "INTEGER", "priority": "TEXT NOT NULL DEFAULT 'normal'",
    "root_cause": "TEXT", "fix_type": "TEXT", "lender": "TEXT", "duplicate_of": "INTEGER", "dismiss_reason": "TEXT",
    "language": "TEXT", "files": "TEXT", "resolved_at": "TEXT", "verified_at": "TEXT", "partner_notified_at": "TEXT",
    "support_conversation_id": "INTEGER", "purged": "INTEGER NOT NULL DEFAULT 0",
}


class FeedbackError(Exception):
    def __init__(self, message: str, code: int = 400):
        super().__init__(message)
        self.code = code


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _conn():
    pg = db.postgres()                           # DATABASE_URL set
    if pg is not None:
        return pg
    c = sqlite3.connect(get_settings().audit_db, timeout=db.BUSY_TIMEOUT_S)
    c.row_factory = sqlite3.Row
    return db.tune(c)


def init_db():
    get_settings().audit_db.parent.mkdir(parents=True, exist_ok=True)
    with closing(_conn()) as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS answer_feedback(id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
            conversation_id TEXT NOT NULL, message_id TEXT NOT NULL, rating TEXT NOT NULL, reason TEXT, comment TEXT,
            question TEXT, answer TEXT, history TEXT, trace_id TEXT, status TEXT NOT NULL DEFAULT 'new',
            reviewer TEXT, review_note TEXT, golden_id INTEGER, created TEXT, updated TEXT,
            UNIQUE(user_id, conversation_id, message_id));
        CREATE INDEX IF NOT EXISTS answer_feedback_status ON answer_feedback(status, rating, updated);
        CREATE TABLE IF NOT EXISTS feedback_events(id INTEGER PRIMARY KEY AUTOINCREMENT, feedback_id INTEGER NOT NULL,
            at TEXT NOT NULL, actor_id INTEGER, actor TEXT, kind TEXT NOT NULL, from_status TEXT, to_status TEXT,
            note TEXT, data TEXT);
        CREATE INDEX IF NOT EXISTS feedback_events_item ON feedback_events(feedback_id, id);
        """)
        cols = {r["name"] for r in c.execute("PRAGMA table_info(answer_feedback)")}
        for col, sql in _ADDED_COLUMNS.items():
            if col not in cols:
                c.execute(f"ALTER TABLE answer_feedback ADD COLUMN {col} {sql}")
        c.executescript("""
        CREATE INDEX IF NOT EXISTS answer_feedback_assignee ON answer_feedback(assignee, status);
        CREATE INDEX IF NOT EXISTS answer_feedback_support ON answer_feedback(support_conversation_id);
        """)
        # Rows from before the workflow: 'golden' -> resolved (the golden test was the fix); one 'imported' event each.
        c.execute("UPDATE answer_feedback SET status='resolved', fix_type=COALESCE(fix_type, 'golden_added'), "
                  "resolved_at=COALESCE(resolved_at, updated) WHERE status='golden'")
        c.execute("UPDATE answer_feedback SET priority='high' WHERE priority='normal' AND rating='down' AND reason IN "
                  "('wrong_figure', 'wrong_contact') AND id NOT IN (SELECT feedback_id FROM feedback_events)")
        c.execute("INSERT INTO feedback_events(feedback_id, at, actor, kind, to_status, note) "
                  "SELECT id, COALESCE(updated, created, ?), 'system', 'imported', status, review_note FROM answer_feedback "
                  "WHERE id NOT IN (SELECT feedback_id FROM feedback_events)", (_now(),))
        c.commit()


def _event(c, fid: int, kind: str, actor: Optional[dict] = None, from_status: Optional[str] = None,
           to_status: Optional[str] = None, note: str = "", data: Optional[dict] = None):
    c.execute("INSERT INTO feedback_events(feedback_id, at, actor_id, actor, kind, from_status, to_status, note, data) "
              "VALUES (?,?,?,?,?,?,?,?,?)",
              (fid, _now(), (actor or {}).get("id"), _who(actor) if actor else "partner", kind, from_status, to_status,
               (note or "").strip()[:2000] or None, json.dumps(data, ensure_ascii=False) if data else None))


def _who(actor: Optional[dict]) -> str:
    return (actor or {}).get("name") or (actor or {}).get("email") or "system"


def _default_priority(rating: str, reason: Optional[str]) -> str:
    if rating != "down":
        return "low"
    return "high" if reason in HIGH_REASONS else "normal"


def _answer_log_meta(user_id: int, conversation_id: str = "", message_id: str = "", doc_session_id: str = "",
                     doc_message_id: Optional[int] = None) -> dict:
    """Lender(s) and language of the answer, from the answer monitoring log when it has the answer. Never raises."""
    try:
        with db.read() as c:
            if doc_session_id:
                r = c.execute("SELECT lenders, language FROM answer_log WHERE user_id=? AND doc_session_id=? AND "
                              "doc_message_id=? ORDER BY id DESC LIMIT 1", (user_id, doc_session_id, doc_message_id)).fetchone()
            else:
                r = c.execute("SELECT lenders, language FROM answer_log WHERE user_id=? AND conversation_id=? AND "
                              "message_id=? ORDER BY id DESC LIMIT 1", (user_id, conversation_id, message_id)).fetchone()
        if r is None:
            return {}
        lenders = [x.strip() for x in (r["lenders"] or "").replace(";", ",").split(",") if x.strip()]
        return {"lender": lenders[0][:120] if len(lenders) == 1 else None, "language": (r["language"] or None)}
    except Exception:
        return {}


# ------------------------------------------------------------------ partners rate answers
def _snapshot(user_id: int, conversation: dict, message_id: str) -> dict:
    """The question, answer and earlier user questions of the rated message, and its trace."""
    from app.services import rag_debug
    msgs = (conversation.get("data") or {}).get("messages") or []
    idx = next((i for i, m in enumerate(msgs) if str(m.get("id")) == message_id), None)
    answer = str(msgs[idx].get("text") or "") if idx is not None else ""
    users = [str(m.get("text") or "") for m in (msgs[:idx] if idx is not None else []) if m.get("role") == "user"]
    t = rag_debug.trace_for_message(user_id, conversation["id"], message_id)
    question = (t or {}).get("question") or (users[-1] if users else "")
    earlier = users[:-1] if users and users[-1] == question else users
    return {"question": question[:2000], "answer": (answer or ((t or {}).get("data") or {}).get("answer") or "")[:20000],
            "history": "\n".join(q.replace("\n", " ")[:500] for q in earlier[-4:]), "trace_id": (t or {}).get("id")}


def _upsert(c, user_id: int, cid: str, message_id: str, rating: str, reason: Optional[str], comment: str, snap: dict,
            source: str, meta: dict):
    reason = reason if rating == "down" else None
    t = _now()
    existing = c.execute("SELECT id FROM answer_feedback WHERE user_id=? AND conversation_id=? AND message_id=?",
                         (user_id, cid, message_id)).fetchone()
    c.execute("""INSERT INTO answer_feedback(user_id, conversation_id, message_id, rating, reason, comment, question,
                     answer, history, trace_id, created, updated, source, priority, lender, language, files)
                 VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                 ON CONFLICT(user_id, conversation_id, message_id) DO UPDATE SET rating=excluded.rating,
                     reason=CASE WHEN excluded.rating='down' THEN COALESCE(excluded.reason, answer_feedback.reason) END,
                     comment=CASE WHEN excluded.rating='down'
                                  THEN COALESCE(NULLIF(excluded.comment, ''), answer_feedback.comment) ELSE '' END,
                     question=excluded.question, answer=excluded.answer, history=excluded.history,
                     trace_id=excluded.trace_id, updated=excluded.updated,
                     priority=CASE WHEN answer_feedback.status='new' THEN excluded.priority ELSE answer_feedback.priority END,
                     lender=COALESCE(answer_feedback.lender, excluded.lender),
                     language=COALESCE(excluded.language, answer_feedback.language), files=excluded.files""",
              (user_id, cid, message_id, rating, reason, (comment or "").strip()[:1000], snap["question"], snap["answer"],
               snap["history"], snap["trace_id"], t, t, source, _default_priority(rating, reason), meta.get("lender"),
               meta.get("language"), snap.get("files")))
    row = c.execute("SELECT * FROM answer_feedback WHERE user_id=? AND conversation_id=? AND message_id=?",
                    (user_id, cid, message_id)).fetchone()
    _event(c, row["id"], "rated" if existing is None else "re_rated", None, None, None if existing else row["status"],
           (comment or "").strip()[:1000] if rating == "down" else "", {"rating": rating, "reason": reason})
    return dict(row)


def save(user_id: int, conversation: dict, message_id: str, rating: Optional[str], reason: Optional[str] = None,
         comment: str = "") -> Optional[dict]:
    """Record (or update, or with rating None remove) a partner's rating of one New Chat answer."""
    if reason and reason not in REASONS:
        raise ValueError("Unknown reason.")
    cid = conversation["id"]
    with closing(_conn()) as c:
        if rating is None:
            _remove_unreviewed(c, user_id, cid, message_id)
            c.commit()
            return None
        snap = _snapshot(user_id, conversation, message_id)
        meta = _answer_log_meta(user_id, conversation_id=cid, message_id=message_id)
        out = _upsert(c, user_id, cid, message_id, rating, reason, comment, snap, "new_chat", meta)
        c.commit()
        return out


def _remove_unreviewed(c, user_id: int, cid: str, message_id: str):
    ids = [r["id"] for r in c.execute("SELECT id FROM answer_feedback WHERE user_id=? AND conversation_id=? AND "
                                      "message_id=? AND status='new' AND assignee IS NULL", (user_id, cid, message_id))]
    for fid in ids:
        c.execute("DELETE FROM feedback_events WHERE feedback_id=?", (fid,))
        c.execute("DELETE FROM answer_feedback WHERE id=?", (fid,))


def save_doc(user_id: int, sid: str, mid: int, rating: Optional[str]) -> Optional[dict]:
    """A Document Chat 👍 / 👎 into the same queue: the question and answer text and the names of the files the
    answer used (never the files themselves). Never raises: the partner's rating is already saved."""
    from app.services import doc_chat_store
    cid = DOC_PREFIX + sid
    try:
        with closing(_conn()) as c:
            if rating is None:
                _remove_unreviewed(c, user_id, cid, str(mid))
                c.commit()
                return None
            msgs = doc_chat_store.messages(user_id, sid)
            i = next((i for i, m in enumerate(msgs) if m["id"] == mid and m["role"] == "assistant"), None)
            if i is None:
                return None
            users = [m["text"] for m in msgs[:i] if m["role"] == "user"]
            files = [str(f.get("name") if isinstance(f, dict) else f) for f in (msgs[i]["meta"].get("used_files") or [])]
            snap = {"question": (users[-1] if users else "")[:2000], "answer": (msgs[i]["text"] or "")[:20000],
                    "history": "\n".join(q.replace("\n", " ")[:500] for q in users[:-1][-4:]), "trace_id": None,
                    "files": json.dumps(files[:20], ensure_ascii=False) if files else None}
            meta = _answer_log_meta(user_id, doc_session_id=sid, doc_message_id=mid)
            out = _upsert(c, user_id, cid, str(mid), rating, None, "", snap, "doc_chat", meta)
            c.commit()
            return out
    except Exception:
        import logging
        logging.getLogger(__name__).exception("Document Chat feedback was not queued")
        return None


def purge_doc_session(sid: str):
    """A Document Chat was deleted or expired: its answers quote the documents, so the snapshots go too (the row,
    its status and the review stay). Never raises."""
    try:
        with closing(_conn()) as c:
            c.execute("UPDATE answer_feedback SET question='', answer='', history='', files=NULL, purged=1 "
                      "WHERE conversation_id=? AND purged=0", (DOC_PREFIX + sid,))
            c.commit()
    except Exception:
        pass


# ------------------------------------------------------------------ the queue
def _sla_hours() -> dict:
    out = {"urgent": 4, "high": 24, "normal": 72, "low": 168}
    for part in (get_settings().feedback_sla_hours or "").split(","):
        k, _, v = part.partition(":")
        try:
            if k.strip() in out:
                out[k.strip()] = max(1, int(float(v)))
        except ValueError:
            pass
    return out


def _overdue_sql() -> tuple:
    """(sql, args): an open item older than its priority's SLA."""
    now = datetime.now(timezone.utc)
    parts, args = [], []
    for p, h in _sla_hours().items():
        parts.append("(f.priority=? AND f.created<?)")
        args += [p, (now - timedelta(hours=h)).isoformat(timespec="seconds")]
    return (f"(f.status IN ({','.join('?' * len(OPEN))}) AND ({' OR '.join(parts)}))", [*OPEN, *args])


def _where(status: str = "", rating: str = "", reason: str = "", root_cause: str = "", assignee: str = "",
           priority: str = "", lender: str = "", source: str = "", since: str = "", until: str = "", q: str = "",
           overdue: bool = False, viewer_id: Optional[int] = None) -> tuple:
    sql, args = " WHERE 1=1", []

    def multi(col, value):
        nonlocal sql
        vals = [v for v in (value or "").split(",") if v.strip()]
        if vals:
            sql += f" AND {col} IN ({','.join('?' * len(vals))})"
            args.extend(v.strip() for v in vals)
    if status == "golden":                       # the old filter value
        status = "resolved"
    if status == "open":
        status = ",".join(OPEN)
    multi("f.status", status)
    multi("f.rating", rating)
    multi("f.reason", reason)
    multi("f.root_cause", root_cause)
    multi("f.priority", priority)
    multi("f.source", source)
    if assignee == "me" and viewer_id is not None:
        sql += " AND f.assignee=?"
        args.append(viewer_id)
    elif assignee == "none":
        sql += " AND f.assignee IS NULL"
    elif assignee.isdigit():
        sql += " AND f.assignee=?"
        args.append(int(assignee))
    if lender:
        sql += " AND LOWER(COALESCE(f.lender, '')) LIKE ?"
        args.append(f"%{lender.lower()}%")
    if since:
        sql += " AND f.created>=?"
        args.append(since)
    if until:
        sql += " AND f.created<?"
        args.append(until + ("T23:59:59+00:00" if len(until) == 10 else ""))
    if q:
        sql += (" AND (LOWER(COALESCE(f.question, '')) LIKE ? OR LOWER(COALESCE(f.answer, '')) LIKE ? OR "
                "LOWER(COALESCE(f.comment, '')) LIKE ? OR LOWER(COALESCE(f.review_note, '')) LIKE ?)")
        args.extend([f"%{q.lower()}%"] * 4)
    if overdue:
        o_sql, o_args = _overdue_sql()
        sql += " AND " + o_sql
        args.extend(o_args)
    return sql, args


_SELECT = ("SELECT f.*, u.email, u.name AS partner_name, a.name AS assignee_name, a.email AS assignee_email "
           "FROM answer_feedback f LEFT JOIN users u ON u.id = f.user_id LEFT JOIN users a ON a.id = f.assignee")


def _decorate(r: dict, sla: Optional[dict] = None) -> dict:
    sla = sla or _sla_hours()
    r["reason_label"] = REASONS.get(r.get("reason") or "", "")
    r["status_label"] = STATUSES.get(r.get("status"), r.get("status"))
    r["source"] = r.get("source") or "new_chat"
    r["priority"] = r.get("priority") or "normal"
    due = None
    if r.get("created"):
        try:
            due = datetime.fromisoformat(r["created"]) + timedelta(hours=sla.get(r["priority"], 72))
        except ValueError:
            pass
    r["due"] = due.isoformat(timespec="seconds") if due else None
    r["overdue"] = bool(due and r.get("status") in OPEN and due < datetime.now(timezone.utc))
    try:
        r["files"] = json.loads(r["files"]) if r.get("files") else []
    except (TypeError, ValueError):
        r["files"] = []
    r["assignee_label"] = r.get("assignee_name") or r.get("assignee_email") or ""
    return r


def items(status: str = "", rating: str = "", limit: int = 200, offset: int = 0, viewer_id: Optional[int] = None,
          **filters) -> List[dict]:
    return page(status, rating, limit, offset, viewer_id, **filters)["items"]


def page(status: str = "", rating: str = "", limit: int = 50, offset: int = 0, viewer_id: Optional[int] = None,
         **filters) -> dict:
    where, args = _where(status, rating, viewer_id=viewer_id, **filters)
    limit = min(max(int(limit or 50), 1), 5000)
    with closing(_conn()) as c:
        total = c.execute("SELECT COUNT(*) FROM answer_feedback f" + where, args).fetchone()[0]
        rows = [dict(r) for r in c.execute(_SELECT + where + " ORDER BY f.updated DESC, f.id DESC LIMIT ? OFFSET ?",
                                           [*args, limit, max(0, int(offset or 0))])]
    sla = _sla_hours()
    return {"items": [_decorate(r, sla) for r in rows], "total": total, "limit": limit, "offset": offset}


def counts() -> dict:
    with closing(_conn()) as c:
        rows = c.execute("SELECT status, rating, COUNT(*) n FROM answer_feedback GROUP BY status, rating").fetchall()
    out = {s: {"up": 0, "down": 0} for s in STATUSES}
    for r in rows:
        out.setdefault(r["status"], {"up": 0, "down": 0})[r["rating"]] = r["n"]
    return out


def summary() -> dict:
    """The queue header: disliked answers per status, overdue and unassigned open ones."""
    c_ = counts()
    o_sql, o_args = _overdue_sql()
    with closing(_conn()) as c:
        overdue = c.execute("SELECT COUNT(*) FROM answer_feedback f WHERE f.rating='down' AND " + o_sql, o_args).fetchone()[0]
        unassigned = c.execute(f"SELECT COUNT(*) FROM answer_feedback WHERE rating='down' AND assignee IS NULL AND "
                               f"status IN ({','.join('?' * len(OPEN))})", OPEN).fetchone()[0]
    return {"by_status": {s: v["down"] for s, v in c_.items()}, "overdue": overdue, "unassigned": unassigned,
            "to_review": c_.get("new", {}).get("down", 0)}


def badge() -> int:
    """For the Admin console sidebar: disliked answers still to review plus overdue ones (counted once)."""
    o_sql, o_args = _overdue_sql()
    with closing(_conn()) as c:
        return c.execute("SELECT COUNT(*) FROM answer_feedback f WHERE f.rating='down' AND (f.status='new' OR " + o_sql
                         + ")", o_args).fetchone()[0]


def lenders() -> List[str]:
    with closing(_conn()) as c:
        return [r["lender"] for r in c.execute("SELECT DISTINCT lender FROM answer_feedback WHERE lender IS NOT NULL "
                                               "AND lender<>'' ORDER BY lender")]


CSV_COLUMNS = ("id", "created", "updated", "source", "rating", "reason", "comment", "status", "priority", "assignee_label",
               "root_cause", "fix_type", "lender", "dismiss_reason", "duplicate_of", "golden_id", "email", "question",
               "review_note", "resolved_at", "verified_at")


def export_csv(viewer_id: Optional[int] = None, **filters) -> str:
    rows = page(limit=5000, viewer_id=viewer_id, **filters)["items"]
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(CSV_COLUMNS)
    for r in rows:
        w.writerow([_csv_safe(r.get(k)) for k in CSV_COLUMNS])
    return out.getvalue()


def _csv_safe(v) -> str:
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@") else s          # no formulas when opened in Excel


def get(fid: int) -> Optional[dict]:
    with closing(_conn()) as c:
        r = c.execute(_SELECT + " WHERE f.id=?", (fid,)).fetchone()
    return _decorate(dict(r)) if r else None


def events(fid: int) -> List[dict]:
    with closing(_conn()) as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM feedback_events WHERE feedback_id=? ORDER BY id", (fid,))]
    for r in rows:
        try:
            r["data"] = json.loads(r["data"]) if r.get("data") else None
        except (TypeError, ValueError):
            r["data"] = None
    return rows


def detail(fid: int, internal: bool = True) -> dict:
    f = get(fid)
    if f is None:
        raise FeedbackError("Feedback not found.", 404)
    evs = events(fid)
    with closing(_conn()) as c:
        dups = [dict(r) for r in c.execute("SELECT id, status, question FROM answer_feedback WHERE duplicate_of=?", (fid,))]
    f["events"] = evs if internal else [e for e in evs if e["kind"] != "note"]
    f["duplicates"] = dups
    reruns = [e for e in evs if e["kind"] == "rerun"]
    f["last_rerun"] = reruns[-1] if reruns else None
    f["can_rerun"] = f["source"] == "new_chat" and bool(f.get("question"))
    f["support"] = _support_summary(f.get("support_conversation_id"))
    return f


def _support_summary(cid: Optional[int]) -> Optional[dict]:
    if not cid:
        return None
    try:
        from app.services import support
        with db.read() as c:
            r = c.execute("SELECT id, status, last_sender, last_preview, last_message_at FROM support_conversations "
                          "WHERE id=?", (cid,)).fetchone()
        return {**dict(r), "number": support.number(r["id"])} if r else None
    except Exception:
        return None


# ------------------------------------------------------------------ review actions
def _row(c, fid: int) -> dict:
    r = c.execute("SELECT * FROM answer_feedback WHERE id=?", (fid,)).fetchone()
    if r is None:
        raise FeedbackError("Feedback not found.", 404)
    return dict(r)


def transition(fid: int, to: str, actor: dict, note: str = "", *, dismiss_reason: str = "", duplicate_of=None,
               root_cause: str = "", fix_type: str = "", force: bool = False) -> dict:
    """Move an item to another status, with the checks the lifecycle needs. force: the old review endpoint's
    looser moves (still only to known statuses)."""
    if to not in STATUSES:
        raise FeedbackError("Unknown status.")
    with closing(_conn()) as c:
        f = _row(c, fid)
        cur = f["status"]
        if to == cur:
            raise FeedbackError(f"It is already {STATUSES[cur].lower()}.", 409)
        if not force and to not in TRANSITIONS.get(cur, ()):
            raise FeedbackError(f"Cannot go from {STATUSES.get(cur, cur)} to {STATUSES[to]}.", 409)
        sets = {"status": to, "reviewer": _who(actor), "updated": _now()}
        note = (note or "").strip()
        if to == "dismissed":
            if dismiss_reason not in DISMISS_REASONS:
                raise FeedbackError("Choose why it is dismissed.")
            sets["dismiss_reason"] = dismiss_reason
        if to == "duplicate":
            try:
                dup = int(duplicate_of)
            except (TypeError, ValueError):
                raise FeedbackError("Give the number of the feedback this duplicates.")
            if dup == fid:
                raise FeedbackError("An item cannot duplicate itself.")
            if c.execute("SELECT 1 FROM answer_feedback WHERE id=?", (dup,)).fetchone() is None:
                raise FeedbackError(f"Feedback #{dup} not found.", 404)
            sets["duplicate_of"] = dup
        if to == "resolved":
            rc = root_cause or f.get("root_cause") or ""
            ft = fix_type or f.get("fix_type") or ""
            if rc not in ROOT_CAUSES or ft not in FIX_TYPES:
                raise FeedbackError("Set the root cause and the fix before resolving.")
            if ft != "golden_added" and not (note or f.get("review_note")):
                raise FeedbackError("Write what was fixed (a note) before resolving.")
            sets.update(root_cause=rc, fix_type=ft, resolved_at=_now(), verified_at=None)
        if to == "verified":
            since = f.get("resolved_at") or ""
            rerun = c.execute("SELECT 1 FROM feedback_events WHERE feedback_id=? AND kind='rerun' AND at>=?",
                              (fid, since)).fetchone()
            if rerun is None:
                raise FeedbackError("Re-run the question after the fix, and check the new answer, before verifying.")
            sets["verified_at"] = _now()
        if to in REOPEN and cur in ("resolved", "verified", "dismissed", "duplicate"):
            sets.update(verified_at=None, duplicate_of=None if cur == "duplicate" else f.get("duplicate_of"))
        if to == "in_review" and f.get("assignee") is None:
            sets["assignee"] = actor.get("id")
        if note:
            sets["review_note"] = note[:2000]
        c.execute(f"UPDATE answer_feedback SET {', '.join(k + '=?' for k in sets)} WHERE id=?", [*sets.values(), fid])
        data = {k: v for k, v in (("dismiss_reason", sets.get("dismiss_reason")), ("duplicate_of", sets.get("duplicate_of")),
                                  ("root_cause", sets.get("root_cause")), ("fix_type", sets.get("fix_type"))) if v}
        kind = "reopened" if to in REOPEN and cur in ("resolved", "verified", "dismissed", "duplicate") else "status"
        _event(c, fid, kind, actor, cur, to, note, data or None)
        c.commit()
    return get(fid)


def review(fid: int, status: str, reviewer, note: str = "", golden_id: Optional[int] = None) -> dict:
    """The old review endpoint (new / confirmed / dismissed): kept for the mobile app and older pages."""
    actor = reviewer if isinstance(reviewer, dict) else {"name": reviewer}
    try:
        return transition(fid, status, actor, note, dismiss_reason="answer_correct", force=True)
    except FeedbackError as e:
        if e.code == 404:
            raise LookupError(str(e))
        if e.code == 409 and "already" in str(e):            # the old endpoint was idempotent
            if note:
                add_note(fid, actor, note, internal_only=False)
            return get(fid)
        raise ValueError(str(e))


def triage(fid: int, actor: dict, fields: dict) -> dict:
    """Assignee, priority, root cause, fix type, lender: each change is a timeline event."""
    allowed = {"assignee", "priority", "root_cause", "fix_type", "lender"}
    fields = {k: v for k, v in fields.items() if k in allowed}
    if "priority" in fields and fields["priority"] not in PRIORITIES:
        raise FeedbackError("Unknown priority.")
    if fields.get("root_cause") and fields["root_cause"] not in ROOT_CAUSES:
        raise FeedbackError("Unknown root cause.")
    if fields.get("fix_type") and fields["fix_type"] not in FIX_TYPES:
        raise FeedbackError("Unknown fix type.")
    if "assignee" in fields and fields["assignee"] not in (None, ""):
        with db.read() as c:
            u = c.execute("SELECT role FROM users WHERE id=?", (int(fields["assignee"]),)).fetchone()
        if u is None or u["role"] != "admin":
            raise FeedbackError("Assign it to an admin.")
        fields["assignee"] = int(fields["assignee"])
    for k in ("root_cause", "fix_type", "lender", "assignee"):
        if k in fields and fields[k] in ("",):
            fields[k] = None
    if "lender" in fields and fields["lender"]:
        fields["lender"] = str(fields["lender"]).strip()[:120]
    with closing(_conn()) as c:
        f = _row(c, fid)
        changed = {k: v for k, v in fields.items() if f.get(k) != v}
        if changed:
            c.execute(f"UPDATE answer_feedback SET {', '.join(k + '=?' for k in changed)}, updated=? WHERE id=?",
                      [*changed.values(), _now(), fid])
            for k, v in changed.items():
                _event(c, fid, "assigned" if k == "assignee" else k, actor, data={"from": f.get(k), "to": v})
            c.commit()
    return get(fid)


def add_note(fid: int, actor: dict, note: str, internal_only: bool = True) -> dict:
    note = (note or "").strip()
    if not note:
        raise FeedbackError("Write a note.")
    with closing(_conn()) as c:
        _row(c, fid)
        _event(c, fid, "note", actor, note=note)
        if not internal_only:
            c.execute("UPDATE answer_feedback SET review_note=?, updated=? WHERE id=?", (note[:2000], _now(), fid))
        c.commit()
    return get(fid)


def bulk(ids: Iterable[int], actor: dict, action: str, value=None, note: str = "") -> dict:
    """assign / priority / dismiss (value = dismiss reason) / duplicate (value = the original's id)."""
    done, errors = [], {}
    for fid in list(dict.fromkeys(int(i) for i in ids))[:500]:
        try:
            if action == "assign":
                triage(fid, actor, {"assignee": value})
            elif action == "priority":
                triage(fid, actor, {"priority": value})
            elif action == "dismiss":
                transition(fid, "dismissed", actor, note, dismiss_reason=str(value or ""))
            elif action == "duplicate":
                transition(fid, "duplicate", actor, note, duplicate_of=value)
            else:
                raise FeedbackError("Unknown action.")
            done.append(fid)
        except FeedbackError as e:
            errors[fid] = str(e)
    return {"done": done, "errors": errors}


def to_golden(fid: int, item: dict, reviewer) -> dict:
    """Add the rated question as a golden test (the reviewer supplies the correct reference answer). Creating one
    confirms the mistake when it was not confirmed yet; resolving it is a separate step (the fix)."""
    from app.services import rag_debug
    actor = reviewer if isinstance(reviewer, dict) else {"name": reviewer}
    f = get(fid)
    if f is None:
        raise LookupError("Feedback not found.")
    g = rag_debug.golden_save({"question": f["question"], "history": f.get("history") or "", "approved_by": _who(actor),
                               **{k: v for k, v in item.items() if v not in (None, "")},
                               "notes": "; ".join(x for x in (f"from feedback #{fid}", item.get("notes") or "") if x)})
    with closing(_conn()) as c:
        cur = _row(c, fid)["status"]
        to = "confirmed" if cur in ("new", "in_review", "needs_info", "dismissed") else cur
        c.execute("UPDATE answer_feedback SET golden_id=?, status=?, reviewer=?, fix_type=COALESCE(fix_type, "
                  "'golden_added'), updated=? WHERE id=?", (g["id"], to, _who(actor), _now(), fid))
        _event(c, fid, "golden", actor, cur, to if to != cur else None, data={"golden_id": g["id"]})
        c.commit()
    return g


def rerun(fid: int, actor: dict) -> dict:
    """Ask the same question (with the earlier questions) through today's pipeline as the admin, and keep the answer
    in the timeline. New Chat only: a Document Chat answer needs the partner's files. Counts as the admin's usage."""
    from app.rag import chat
    f = get(fid)
    if f is None:
        raise FeedbackError("Feedback not found.", 404)
    if f["source"] != "new_chat" or not f.get("question"):
        raise FeedbackError("Only New Chat answers can be re-run (Document Chat needs the partner's files).")
    history = [{"role": "user", "text": line.strip()} for line in (f.get("history") or "").splitlines() if line.strip()]
    try:
        res = chat.run("kb", f["question"], history=history or None, user_id=actor.get("id"), origin="test",
                       require_llm=False)
    except Exception as e:
        raise FeedbackError(f"The pipeline failed: {type(e).__name__}: {e}"[:300], 502)
    data = {"answer": (res.get("answer") or "")[:20000], "trace_id": res.get("trace_id"),
            "not_found": bool(res.get("not_found")), "llm_skipped": bool(res.get("llm_skipped")),
            "sources": [str(s.get("title") or s.get("document") or s.get("source") or "")[:200]
                        for s in (res.get("sources") or [])[:10] if isinstance(s, dict)]}
    with closing(_conn()) as c:
        _row(c, fid)
        _event(c, fid, "rerun", actor, data=data)
        c.execute("UPDATE answer_feedback SET updated=? WHERE id=?", (_now(), fid))
        c.commit()
    return data


# ------------------------------------------------------------------ the partner (FEEDBACK_NOTIFY)
_TEXTS = {
    "fixed": {
        "en": "Thank you for flagging an answer{about}. We checked it and have corrected it, so the same question now "
              "gets the right answer.",
        "hi": "एक उत्तर{about} के बारे में बताने के लिए धन्यवाद। हमने उसे जाँचकर ठीक कर दिया है, अब इसी सवाल पर सही उत्तर मिलेगा।",
        "mr": "एका उत्तराबद्दल{about} कळवल्याबद्दल धन्यवाद. आम्ही ते तपासून दुरुस्त केले आहे, आता याच प्रश्नाला योग्य उत्तर मिळेल.",
    },
    "subject": {"en": "About the answer you flagged", "hi": "आपके बताए गए उत्तर के बारे में",
                "mr": "तुम्ही कळवलेल्या उत्तराबद्दल"},
}


def notify_enabled() -> bool:
    return str(get_settings().feedback_notify).strip().lower() in ("on", "true", "1", "yes")


def _language(f: dict) -> str:
    try:
        from app.services import multilingual
        lang = multilingual.preference(f["user_id"])
    except Exception:
        lang = ""
    lang = (lang or f.get("language") or "en").lower()[:2]
    return lang if lang in ("en", "hi", "mr") else "en"


def _support_message(fid: int, actor: dict, text: str, kind: str) -> dict:
    """Send text to the partner in their Help & Support inbox (one conversation per feedback item, reused)."""
    from app.services import support
    f = get(fid)
    if f is None:
        raise FeedbackError("Feedback not found.", 404)
    text = (text or "").strip()
    if not text:
        raise FeedbackError("Write the message for the partner.")
    lang = _language(f)
    cid = f.get("support_conversation_id")
    try:
        if cid:
            support.send(int(cid), actor, text, as_admin=True)
        else:
            ai_conv = f["conversation_id"] if f["source"] == "new_chat" else ""
            cid = support.start_for_partner(actor, f["user_id"], _TEXTS["subject"][lang], text,
                                            ai_conversation_id=ai_conv, ai_message_id=f["message_id"] if ai_conv else "")
    except support.SupportError as e:
        raise FeedbackError(str(e), e.code)
    with closing(_conn()) as c:
        c.execute("UPDATE answer_feedback SET support_conversation_id=?, updated=? WHERE id=?", (cid, _now(), fid))
        if kind == "notify":
            c.execute("UPDATE answer_feedback SET partner_notified_at=? WHERE id=?", (_now(), fid))
        _event(c, fid, kind, actor, note=text, data={"support_conversation_id": cid})
        c.commit()
    return get(fid)


def ask_partner(fid: int, actor: dict, text: str) -> dict:
    if not notify_enabled():
        raise FeedbackError("Messages to partners are off (FEEDBACK_NOTIFY).", 403)
    f = get(fid)
    if f is None:
        raise FeedbackError("Feedback not found.", 404)
    out = _support_message(fid, actor, text, "asked_partner")
    if f["status"] in TRANSITIONS and "needs_info" in TRANSITIONS[f["status"]]:
        out = transition(fid, "needs_info", actor)
    return out


def fixed_message(fid: int) -> str:
    f = get(fid)
    if f is None:
        raise FeedbackError("Feedback not found.", 404)
    lang = _language(f)
    about = f" ({f['lender']})" if f.get("lender") else ""
    return _TEXTS["fixed"][lang].format(about=about)


def notify_partner(fid: int, actor: dict, text: str = "") -> dict:
    if not notify_enabled():
        raise FeedbackError("Messages to partners are off (FEEDBACK_NOTIFY).", 403)
    return _support_message(fid, actor, text or fixed_message(fid), "notify")


def on_partner_reply(conversation_id: int, text: str):
    """support.send() calls this when a partner writes: a reply to a question we asked goes in the item's timeline,
    and an item waiting for the partner goes back to review. Never raises."""
    try:
        with closing(_conn()) as c:
            rows = c.execute("SELECT id, status FROM answer_feedback WHERE support_conversation_id=?",
                             (conversation_id,)).fetchall()
            for r in rows:
                to = "in_review" if r["status"] == "needs_info" else None
                if to:
                    c.execute("UPDATE answer_feedback SET status=?, updated=? WHERE id=?", (to, _now(), r["id"]))
                _event(c, r["id"], "partner_reply", None, r["status"] if to else None, to, (text or "")[:2000])
            c.commit()
    except Exception:
        pass


# ------------------------------------------------------------------ insights
def _week(iso: str) -> str:
    d = datetime.fromisoformat(iso[:10]).date()
    return (d - timedelta(days=d.weekday())).isoformat()


def insights(weeks: int = 12) -> dict:
    since = (datetime.now(timezone.utc) - timedelta(weeks=weeks)).date()
    since = (since - timedelta(days=since.weekday())).isoformat()
    with closing(_conn()) as c:
        rows = [dict(r) for r in c.execute("SELECT id, created, rating, source, reason, root_cause, lender, status, "
                                           "resolved_at, verified_at FROM answer_feedback WHERE created>=?", (since,))]
        reopened = c.execute("SELECT COUNT(DISTINCT feedback_id) FROM feedback_events WHERE kind='reopened' AND at>=?",
                             (since,)).fetchone()[0]
    answers: dict = {}
    try:                                        # every answer given (answer monitoring), for the dislike rate
        with db.read() as c:
            for r in c.execute("SELECT day, source, SUM(answers) n FROM answer_daily WHERE day>=? GROUP BY day, source",
                               (since,)):
                src = "doc_chat" if "doc" in (r["source"] or "") else "new_chat"
                key = (_week(r["day"]), src)
                answers[key] = answers.get(key, 0) + (r["n"] or 0)
    except Exception:
        pass
    weekly: dict = {}
    for r in rows:
        if not r.get("created"):
            continue
        w = weekly.setdefault(_week(r["created"]), {s: {"up": 0, "down": 0} for s in SOURCES})
        w.setdefault(r.get("source") or "new_chat", {"up": 0, "down": 0})[r["rating"]] += 1
    out_weeks = []
    for w in sorted(weekly):
        row = {"week": w}
        for s in SOURCES:
            d = weekly[w].get(s, {"up": 0, "down": 0})
            n = answers.get((w, s))
            row[s] = {**d, "answers": n,
                      "rate_rated": round(100 * d["down"] / (d["up"] + d["down"]), 1) if d["up"] + d["down"] else None,
                      "rate_all": round(100 * d["down"] / n, 2) if n else None}
        out_weeks.append(row)

    def top(key, labels=None, only=None):
        n: dict = {}
        for r in rows:
            if r["rating"] != "down" or not r.get(key) or (only and r["status"] not in only):
                continue
            n[r[key]] = n.get(r[key], 0) + 1
        return [{"key": k, "label": (labels or {}).get(k, k), "count": v}
                for k, v in sorted(n.items(), key=lambda x: -x[1])[:10]]
    real = ("confirmed", "fix_in_progress", "resolved", "verified")
    hours = []
    for r in rows:
        if r.get("resolved_at") and r.get("created"):
            try:
                hours.append((datetime.fromisoformat(r["resolved_at"]) - datetime.fromisoformat(r["created"])).total_seconds() / 3600)
            except ValueError:
                pass
    resolved = [r for r in rows if r["status"] in ("resolved", "verified")]
    return {"since": since, "weeks": out_weeks, "reasons": top("reason", REASONS), "root_causes": top("root_cause", ROOT_CAUSES),
            "lenders": top("lender", only=real), "avg_hours_to_resolve": round(sum(hours) / len(hours), 1) if hours else None,
            "resolved": len(resolved), "verified_pct": round(100 * sum(r["status"] == "verified" for r in resolved) /
                                                             len(resolved)) if resolved else None,
            "reopened": reopened, "disliked": sum(r["rating"] == "down" for r in rows)}


def meta() -> dict:
    """Labels and choices for the review screen."""
    return {"reasons": REASONS, "statuses": STATUSES, "transitions": TRANSITIONS, "open": OPEN,
            "dismiss_reasons": DISMISS_REASONS, "root_causes": ROOT_CAUSES, "fix_types": FIX_TYPES,
            "priorities": PRIORITIES, "sources": SOURCES, "sla_hours": _sla_hours(), "notify": notify_enabled()}
