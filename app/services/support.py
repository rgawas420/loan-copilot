"""Help & Support: partners' conversations with the 9paisa support team (the admins), with files both ways.

Separate from the AI chat: nothing from an AI conversation reaches support unless the partner picks one answer
("Ask support about this answer"), and then only that answer's snapshot, built here from the partner's own saved
conversation (never from text the browser sends).

Every partner query filters by the conversation's owner, so another user's conversation is "not found". Internal
notes (and assignment / priority changes) are support-only: every partner query leaves out messages that are not
visible_to_user. Files are stored under SUPPORT_DIR with generated names, checked by content (a renamed executable,
archive or macro document is refused) and size-limited while copied; only the API serves them, to the
conversation's owner or an admin.

status: open -> in_progress -> waiting_user -> resolved -> closed. A partner's message reopens a conversation that
waits for them or was resolved; a closed one stays closed (the partner starts a new one). An admin's reply moves an
open or in-progress conversation to waiting_user. Unread counts come from each reader's last read message.
"""
import hashlib
import json
import logging
import re
import secrets
import shutil
import threading
import time
import zipfile
from datetime import date, timedelta
from pathlib import Path
from typing import BinaryIO, Iterable, List, Optional

from app.core.config import get_settings
from app.services.db import iso, now, read, transaction

log = logging.getLogger(__name__)

CATEGORIES = {
    "ai_answer": "AI answer clarification",
    "eligibility": "Loan eligibility",
    "lender": "Lender information",
    "documents": "Document analysis",
    "technical": "Technical issue",
    "login": "Login and account",
    "billing": "Billing and subscription",
    "other": "Other",
}
PRIORITIES = ("low", "normal", "high", "urgent")
STATUSES = {"open": "Open", "in_progress": "In progress", "waiting_user": "Waiting for you", "resolved": "Resolved",
            "closed": "Closed"}
ADMIN_STATUS_LABELS = {**STATUSES, "waiting_user": "Waiting for user"}
STATUS_EVENTS = {"open": "Reopened", "in_progress": "Support is working on this",
                 "waiting_user": "Support is waiting for your reply", "resolved": "Marked as resolved",
                 "closed": "Closed"}
DONE = ("resolved", "closed")
ACTIVE = ("open", "in_progress", "waiting_user")

# Only these can ever be sent; SUPPORT_FILE_TYPES picks among them. The type sent back is always ours, never the
# browser's.
MIME = {
    ".pdf": "application/pdf", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
    ".doc": "application/msword",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xls": "application/vnd.ms-excel",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".csv": "text/csv",
}
IMAGES = (".jpg", ".jpeg", ".png")
MAX_TEXT = 5000
MAX_SUBJECT = 120
MAX_FILES_PER_MESSAGE = 5
MAX_PENDING_FILES = 10           # uploaded but not sent yet, per person and conversation
MAX_ACTIVE_PER_USER = 20         # open conversations a partner can have at once
PENDING_KEEP_S = 86400           # an upload never sent is deleted after a day
SWEEP_EVERY_S = 3600

SCHEMA = """
CREATE TABLE IF NOT EXISTS support_conversations(id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, subject TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT 'other', priority TEXT NOT NULL DEFAULT 'normal',
    status TEXT NOT NULL DEFAULT 'open', assigned_admin_id INTEGER, ai_conversation_id TEXT, ai_message_id TEXT,
    ai_context TEXT, doc_session_id TEXT, last_sender TEXT, last_preview TEXT NOT NULL DEFAULT '',
    first_response_at TEXT, created TEXT NOT NULL, updated TEXT NOT NULL, last_message_at TEXT NOT NULL,
    resolved_at TEXT);
CREATE INDEX IF NOT EXISTS support_conv_user ON support_conversations(user_id, last_message_at);
CREATE INDEX IF NOT EXISTS support_conv_status ON support_conversations(status, assigned_admin_id, last_message_at);
CREATE TABLE IF NOT EXISTS support_messages(id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id INTEGER NOT NULL REFERENCES support_conversations(id) ON DELETE CASCADE,
    sender_id INTEGER, sender_role TEXT NOT NULL, kind TEXT NOT NULL, body TEXT NOT NULL DEFAULT '',
    visible_to_user INTEGER NOT NULL DEFAULT 1, created TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS support_msg_conv ON support_messages(conversation_id, id);
CREATE TABLE IF NOT EXISTS support_attachments(id TEXT PRIMARY KEY,
    conversation_id INTEGER NOT NULL REFERENCES support_conversations(id) ON DELETE CASCADE,
    message_id INTEGER, name TEXT NOT NULL, ext TEXT NOT NULL, mime TEXT NOT NULL, size INTEGER NOT NULL,
    sha256 TEXT NOT NULL, path TEXT NOT NULL, uploaded_by INTEGER NOT NULL, uploader_role TEXT NOT NULL,
    scan_status TEXT NOT NULL DEFAULT 'not_scanned', created TEXT NOT NULL, deleted TEXT);
CREATE INDEX IF NOT EXISTS support_att_msg ON support_attachments(conversation_id, message_id);
CREATE TABLE IF NOT EXISTS support_reads(conversation_id INTEGER NOT NULL
    REFERENCES support_conversations(id) ON DELETE CASCADE, user_id INTEGER NOT NULL,
    last_read_id INTEGER NOT NULL DEFAULT 0, updated TEXT, PRIMARY KEY(conversation_id, user_id));
"""


class SupportError(Exception):
    def __init__(self, message: str, code: int = 400):
        super().__init__(message)
        self.code = code


def init_db():
    with read() as c:
        c.executescript(SCHEMA)


def _now() -> str:
    return iso(now())


def number(cid: int) -> str:
    return f"SUP-{cid:06d}"


_NUMBER = re.compile(r"^\s*(?:SUP-?)?0*(\d{1,9})\s*$", re.I)
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _clean(text: Optional[str], limit: int) -> str:
    """Plain text: control characters dropped (new lines and tabs kept), trimmed and capped. The apps show it as
    text, never as HTML."""
    return _CONTROL.sub("", (text or "").replace("\r\n", "\n")).strip()[:limit]


def file_types() -> List[str]:
    wanted = {"." + t.strip().lower().lstrip(".") for t in get_settings().support_file_types.split(",") if t.strip()}
    return sorted(wanted & set(MIME))


# ------------------------------------------------------------------ access
def _own_row(c, cid: int, user_id: int):
    row = c.execute("SELECT * FROM support_conversations WHERE id=? AND user_id=?", (cid, user_id)).fetchone()
    if row is None:
        raise SupportError("Conversation not found.", 404)
    return row


def _any_row(c, cid: int):
    row = c.execute("SELECT * FROM support_conversations WHERE id=?", (cid,)).fetchone()
    if row is None:
        raise SupportError("Conversation not found.", 404)
    return row


def _row(c, cid: int, user_id: int, as_admin: bool):
    return _any_row(c, cid) if as_admin else _own_row(c, cid, user_id)


# ------------------------------------------------------------------ AI answer and Document Chat context
def _ai_context(user_id: int, ai_conversation_id: str, ai_message_id: str) -> dict:
    """The chosen answer and its question, from the partner's own saved conversation (the feedback snapshot)."""
    from app.services import accounts, feedback
    conv = accounts.get_conversation(user_id, ai_conversation_id)
    if conv is None:
        raise SupportError("That AI conversation was not found.", 404)
    msgs = (conv.get("data") or {}).get("messages") or []
    msg = next((m for m in msgs if str(m.get("id")) == ai_message_id), None)
    if msg is None or msg.get("role") != "assistant":
        raise SupportError("That AI answer was not found.", 404)
    snap = feedback._snapshot(user_id, conv, ai_message_id)
    return {"question": snap["question"], "answer": snap["answer"], "trace_id": snap["trace_id"],
            "conversation_title": conv.get("title") or "", "conversation_updated": conv.get("updated") or ""}


def _doc_context(user_id: int, doc_session_id: str) -> dict:
    """A reference to one of the partner's Document Chat chats: its title only, never its files or answers."""
    from app.services import doc_chat_store
    try:
        s = doc_chat_store.get_session(user_id, doc_session_id)
    except doc_chat_store.DocChatError:
        raise SupportError("That Document Chat was not found or has expired.", 404)
    return {"doc_session_title": s.get("title") or "Document Chat"}


def _context_view(raw: Optional[str], as_admin: bool) -> Optional[dict]:
    if not raw:
        return None
    ctx = json.loads(raw)
    return ctx if as_admin else {k: v for k, v in ctx.items() if k != "trace_id"}


# ------------------------------------------------------------------ conversations
def create(user: dict, category: str, text: str, subject: str = "", ai_conversation_id: str = "",
           ai_message_id: str = "", doc_session_id: str = "") -> dict:
    if category not in CATEGORIES:
        raise SupportError("Choose a category.")
    body = _clean(text, MAX_TEXT)
    if not body:
        raise SupportError("Write your question or describe the problem.")
    context: dict = {}
    if ai_conversation_id or ai_message_id:
        if not (ai_conversation_id and ai_message_id):
            raise SupportError("Pick the AI answer to ask about.")
        context.update(_ai_context(user["id"], ai_conversation_id, ai_message_id))
    if doc_session_id:
        context.update(_doc_context(user["id"], doc_session_id))
    subject = _clean(subject, MAX_SUBJECT).replace("\n", " ") or body.replace("\n", " ")[:80]
    t = _now()
    with transaction() as c:
        active = c.execute("SELECT COUNT(*) FROM support_conversations WHERE user_id=? AND status IN (?,?,?)",
                           (user["id"], *ACTIVE)).fetchone()[0]
        if active >= MAX_ACTIVE_PER_USER:
            raise SupportError(f"You have {active} open conversations. Continue one of them, or wait until support "
                               "resolves some.", 429)
        cid = c.execute("INSERT INTO support_conversations(user_id, subject, category, ai_conversation_id, "
                        "ai_message_id, ai_context, doc_session_id, last_sender, last_preview, created, updated, "
                        "last_message_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?) RETURNING id",
                        (user["id"], subject, category, ai_conversation_id or None, ai_message_id or None,
                         json.dumps(context) if context else None, doc_session_id or None, "user",
                         body.replace("\n", " ")[:140], t, t, t)).fetchone()[0]
        _insert_message(c, cid, user["id"], "user", "text", body, True, t)
    return get_for_user(user["id"], cid)


def _insert_message(c, cid: int, sender_id: Optional[int], role: str, kind: str, body: str, visible: bool,
                    t: str) -> int:
    mid = c.execute("INSERT INTO support_messages(conversation_id, sender_id, sender_role, kind, body, "
                    "visible_to_user, created) VALUES (?,?,?,?,?,?,?) RETURNING id",
                    (cid, sender_id, role, kind, body, 1 if visible else 0, t)).fetchone()[0]
    if sender_id is not None:                         # the sender has read everything up to their own message
        _set_read(c, cid, sender_id, mid, t)
    return mid


def _set_read(c, cid: int, user_id: int, upto: int, t: str):
    c.execute("INSERT INTO support_reads(conversation_id, user_id, last_read_id, updated) VALUES (?,?,?,?) "
              "ON CONFLICT(conversation_id, user_id) DO UPDATE SET "
              "last_read_id=CASE WHEN excluded.last_read_id > support_reads.last_read_id "
              "THEN excluded.last_read_id ELSE support_reads.last_read_id END, updated=excluded.updated",
              (cid, user_id, upto, t))


def send(cid: int, sender: dict, text: str = "", attachment_ids: Iterable[str] = (), as_admin: bool = False,
         internal: bool = False) -> dict:
    """A message (text, files or both) from the partner, or from an admin (a reply, or an internal note)."""
    body = _clean(text, MAX_TEXT)
    ids = list(dict.fromkeys(a for a in attachment_ids if a))
    if len(ids) > MAX_FILES_PER_MESSAGE:
        raise SupportError(f"Send up to {MAX_FILES_PER_MESSAGE} files in one message.")
    if not body and not ids:
        raise SupportError("Write a message or attach a file.")
    internal = bool(internal and as_admin)
    t = _now()
    with transaction() as c:
        row = _row(c, cid, sender["id"], as_admin)
        if row["status"] == "closed" and not as_admin:
            raise SupportError("This conversation is closed. Start a new one.", 409)
        files = []
        for aid in ids:
            a = c.execute("SELECT * FROM support_attachments WHERE id=? AND conversation_id=? AND uploaded_by=? "
                          "AND message_id IS NULL AND deleted IS NULL", (aid, cid, sender["id"])).fetchone()
            if a is None:
                raise SupportError("An attached file was not found; upload it again.", 404)
            files.append(a)
        role = "admin" if as_admin else "user"
        kind = "internal_note" if internal else ("text" if body else "file")
        mid = _insert_message(c, cid, sender["id"], role, kind, body, not internal, t)
        for a in files:
            c.execute("UPDATE support_attachments SET message_id=? WHERE id=?", (mid, a["id"]))
        if not internal:
            preview = body.replace("\n", " ")[:140] if body else "Attachment: " + ", ".join(a["name"] for a in files)
            status = row["status"]
            if as_admin and status in ("open", "in_progress"):
                status = "waiting_user"
            elif not as_admin and status in ("waiting_user", "resolved"):
                status = "open"
            c.execute("UPDATE support_conversations SET last_sender=?, last_preview=?, last_message_at=?, updated=?, "
                      "status=?, resolved_at=CASE WHEN ? IN ('resolved', 'closed') THEN resolved_at END, "
                      "first_response_at=CASE WHEN ? = 'admin' THEN COALESCE(first_response_at, ?) "
                      "ELSE first_response_at END WHERE id=?",
                      (role, preview, t, t, status, status, role, t, cid))
        else:
            c.execute("UPDATE support_conversations SET updated=? WHERE id=?", (t, cid))
    return message_view(cid, mid, as_admin)


def mark_read(cid: int, user_id: int, as_admin: bool = False) -> dict:
    with transaction() as c:
        _row(c, cid, user_id, as_admin)
        visible = "" if as_admin else " AND visible_to_user=1"
        last = c.execute(f"SELECT MAX(id) FROM support_messages WHERE conversation_id=?{visible}", (cid,)).fetchone()[0]
        if last:
            _set_read(c, cid, user_id, last, _now())
    return {"ok": True}


# ------------------------------------------------------------------ views
def _attachment_view(a) -> dict:
    return {"id": a["id"], "name": a["name"], "size": a["size"], "mime": a["mime"], "image": a["ext"] in IMAGES,
            "created": a["created"], "uploader_role": a["uploader_role"], "removed": bool(a["deleted"])}


def _messages(c, cid: int, as_admin: bool, mid: Optional[int] = None) -> List[dict]:
    where = "m.conversation_id=?" + ("" if as_admin else " AND m.visible_to_user=1 AND m.kind != 'internal_note'")
    args: list = [cid]
    if mid is not None:
        where += " AND m.id=?"
        args.append(mid)
    rows = c.execute(f"SELECT m.*, u.name AS sender_name FROM support_messages m LEFT JOIN users u ON u.id=m.sender_id "
                     f"WHERE {where} ORDER BY m.id", args).fetchall()
    ids = [r["id"] for r in rows]
    by_msg: dict = {}
    if ids:
        for a in c.execute("SELECT * FROM support_attachments WHERE conversation_id=? AND message_id IN (%s) "
                           "ORDER BY created, id" % ",".join("?" * len(ids)), (cid, *ids)):
            by_msg.setdefault(a["message_id"], []).append(_attachment_view(a))
    out = []
    for r in rows:
        name = r["sender_name"] or ""
        if r["sender_role"] == "admin" and not as_admin:
            name = f"{name.split(' ')[0]} (9paisa Support)" if name else "9paisa Support"
        out.append({"id": r["id"], "sender_role": r["sender_role"], "sender_name": name, "kind": r["kind"],
                    "text": r["body"], "created": r["created"], "internal": not r["visible_to_user"],
                    "attachments": by_msg.get(r["id"], [])})
    return out


def message_view(cid: int, mid: int, as_admin: bool) -> dict:
    with read() as c:
        return _messages(c, cid, as_admin, mid)[0]


def _summary(r, as_admin: bool) -> dict:
    out = {"id": r["id"], "number": number(r["id"]), "subject": r["subject"], "category": r["category"],
           "category_label": CATEGORIES.get(r["category"], r["category"]), "status": r["status"],
           "status_label": (ADMIN_STATUS_LABELS if as_admin else STATUSES).get(r["status"], r["status"]),
           "last_preview": r["last_preview"], "last_sender": r["last_sender"], "last_message_at": r["last_message_at"],
           "created": r["created"], "resolved_at": r["resolved_at"], "unread": r["unread"],
           "awaiting_support": r["status"] in ("open", "in_progress") and r["last_sender"] == "user",
           "replied": r["first_response_at"] is not None, "has_ai_context": bool(r["ai_context"])}
    if as_admin:
        out.update({"priority": r["priority"], "assigned_admin_id": r["assigned_admin_id"],
                    "assignee_name": r["assignee_name"], "user_id": r["user_id"], "user_name": r["user_name"],
                    "user_email": r["user_email"], "org_name": r["org_name"]})
    return out


_USER_UNREAD = ("(SELECT COUNT(*) FROM support_messages m WHERE m.conversation_id=s.id AND m.sender_role != 'user' "
                "AND m.visible_to_user=1 AND m.id > COALESCE((SELECT r.last_read_id FROM support_reads r "
                "WHERE r.conversation_id=s.id AND r.user_id=s.user_id), 0))")
_ADMIN_UNREAD = ("(SELECT COUNT(*) FROM support_messages m WHERE m.conversation_id=s.id AND m.sender_role='user' "
                 "AND m.id > COALESCE((SELECT r.last_read_id FROM support_reads r "
                 "WHERE r.conversation_id=s.id AND r.user_id=?), 0))")


def list_for_user(user_id: int, bucket: str = "all") -> List[dict]:
    where = {"all": "", "open": " AND s.status NOT IN ('resolved', 'closed')",
             "resolved": " AND s.status IN ('resolved', 'closed')", "unread": ""}.get(bucket)
    if where is None:
        raise SupportError("Unknown list.")
    with read() as c:
        rows = c.execute(f"SELECT s.*, {_USER_UNREAD} AS unread FROM support_conversations s WHERE s.user_id=?{where} "
                         "ORDER BY s.last_message_at DESC, s.id DESC LIMIT 200", (user_id,)).fetchall()
    out = [_summary(r, False) for r in rows]
    return [x for x in out if x["unread"]] if bucket == "unread" else out


def unread_for_user(user_id: int) -> int:
    with read() as c:
        return int(c.execute(f"SELECT COALESCE(SUM({_USER_UNREAD}), 0) FROM support_conversations s WHERE s.user_id=?",
                             (user_id,)).fetchone()[0])


def _detail(c, row, viewer_id: int, as_admin: bool) -> dict:
    unread = c.execute(f"SELECT {_ADMIN_UNREAD if as_admin else _USER_UNREAD} FROM support_conversations s "
                       "WHERE s.id=?", ((viewer_id, row["id"]) if as_admin else (row["id"],))).fetchone()[0]
    extra = {"unread": unread, "assignee_name": None, "user_name": None, "user_email": None, "org_name": None}
    if as_admin:
        extra.update(dict(c.execute(
            "SELECT u.name AS user_name, u.email AS user_email, a.name AS assignee_name, o.name AS org_name "
            "FROM users u LEFT JOIN users a ON a.id=? LEFT JOIN org_members om ON om.user_id=u.id AND "
            "om.status='active' LEFT JOIN organisations o ON o.id=om.org_id WHERE u.id=?",
            (row["assigned_admin_id"], row["user_id"])).fetchone() or {}))
    out = _summary({**dict(row), **extra}, as_admin)
    ctx = _context_view(row["ai_context"], as_admin)
    out.update({"context": ctx, "doc_session_id": row["doc_session_id"],
                "messages": _messages(c, row["id"], as_admin)})
    # Read receipts: how far the other side has read (never which admin read it)
    if as_admin:
        r = c.execute("SELECT last_read_id FROM support_reads WHERE conversation_id=? AND user_id=?",
                      (row["id"], row["user_id"])).fetchone()
        out["user_read_upto"] = r["last_read_id"] if r else 0
    else:
        out["support_read_upto"] = c.execute(
            "SELECT COALESCE(MAX(last_read_id), 0) FROM support_reads WHERE conversation_id=? AND user_id != ?",
            (row["id"], row["user_id"])).fetchone()[0]
    return out


def get_for_user(user_id: int, cid: int) -> dict:
    with read() as c:
        return _detail(c, _own_row(c, cid, user_id), user_id, False)


def get_for_admin(admin_id: int, cid: int) -> dict:
    with read() as c:
        return _detail(c, _any_row(c, cid), admin_id, True)


# ------------------------------------------------------------------ admin inbox
_PRIORITY_ORDER = "CASE s.priority WHEN 'urgent' THEN 0 WHEN 'high' THEN 1 WHEN 'normal' THEN 2 ELSE 3 END"
_BUCKETS = {
    "all": "",
    "new": " AND s.first_response_at IS NULL AND s.status IN ('open', 'in_progress')",
    "unassigned": " AND s.assigned_admin_id IS NULL AND s.status NOT IN ('resolved', 'closed')",
    "mine": " AND s.assigned_admin_id = ?",
    "waiting_admin": " AND s.status IN ('open', 'in_progress') AND s.last_sender = 'user'",
    "in_progress": " AND s.status = 'in_progress'",
    "waiting_user": " AND s.status = 'waiting_user'",
    "resolved": " AND s.status IN ('resolved', 'closed')",
    "unread": "",
}


def _day(s: str, field: str) -> date:
    try:
        return date.fromisoformat(s)
    except ValueError:
        raise SupportError(f"{field}: use a date like 2026-10-29.")


def list_for_admin(admin_id: int, bucket: str = "all", status: str = "", priority: str = "", category: str = "",
                   assignee: Optional[int] = None, q: str = "", date_from: str = "", date_to: str = "",
                   sort: str = "recent", offset: int = 0, limit: int = 50) -> dict:
    if bucket not in _BUCKETS:
        raise SupportError("Unknown list.")
    where = _BUCKETS[bucket]
    args: list = [admin_id] + ([admin_id] if bucket == "mine" else [])
    for col, value, allowed in (("status", status, STATUSES), ("priority", priority, PRIORITIES),
                                ("category", category, CATEGORIES)):
        if value:
            if value not in allowed:
                raise SupportError(f"Unknown {col}.")
            where += f" AND s.{col} = ?"
            args.append(value)
    if assignee is not None:
        where += " AND s.assigned_admin_id = ?" if assignee else " AND s.assigned_admin_id IS NULL"
        args += [assignee] if assignee else []
    if q.strip():
        m = _NUMBER.match(q)
        like = "%" + q.strip().lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        where += (" AND (s.id = ? OR LOWER(s.subject) LIKE ? ESCAPE '\\' OR LOWER(u.email) LIKE ? ESCAPE '\\' "
                  "OR LOWER(u.name) LIKE ? ESCAPE '\\' OR LOWER(COALESCE(o.name, '')) LIKE ? ESCAPE '\\')")
        args += [int(m.group(1)) if m else -1, like, like, like, like]
    if date_from:
        where += " AND s.created >= ?"
        args.append(_day(date_from, "From").isoformat())
    if date_to:
        where += " AND s.created < ?"
        args.append((_day(date_to, "To") + timedelta(days=1)).isoformat())
    order = {"recent": "x.last_message_at DESC", "oldest": "x.last_message_at ASC",
             "priority": "x.prio_rank, x.last_message_at ASC"}.get(sort)
    if order is None:
        raise SupportError("Unknown sort.")
    unread_only = " WHERE x.unread > 0" if bucket == "unread" else ""
    limit, offset = max(1, min(int(limit), 200)), max(0, int(offset))
    sql = (f"SELECT x.*, COUNT(*) OVER () AS total FROM (SELECT s.*, {_ADMIN_UNREAD} AS unread, u.name AS user_name, "
           "u.email AS user_email, a.name AS assignee_name, o.name AS org_name, "
           f"{_PRIORITY_ORDER} AS prio_rank FROM support_conversations s JOIN users u ON u.id=s.user_id "
           "LEFT JOIN users a ON a.id=s.assigned_admin_id LEFT JOIN org_members om ON om.user_id=s.user_id "
           f"AND om.status='active' LEFT JOIN organisations o ON o.id=om.org_id WHERE 1=1{where}) x{unread_only} "
           f"ORDER BY {order}, x.id DESC LIMIT ? OFFSET ?")
    with read() as c:
        rows = c.execute(sql, args + [limit, offset]).fetchall()
    return {"items": [_summary(r, True) for r in rows], "total": rows[0]["total"] if rows else 0,
            "offset": offset, "limit": limit}


def admin_summary(admin_id: int) -> dict:
    with read() as c:
        r = c.execute("SELECT COUNT(*) AS total, "
                      "SUM(CASE WHEN first_response_at IS NULL AND status IN ('open', 'in_progress') THEN 1 ELSE 0 END) AS new, "
                      "SUM(CASE WHEN assigned_admin_id IS NULL AND status NOT IN ('resolved', 'closed') THEN 1 ELSE 0 END) "
                      "AS unassigned, "
                      "SUM(CASE WHEN status IN ('open', 'in_progress') AND last_sender='user' THEN 1 ELSE 0 END) "
                      "AS waiting_admin, "
                      "SUM(CASE WHEN status='in_progress' THEN 1 ELSE 0 END) AS in_progress, "
                      "SUM(CASE WHEN status='waiting_user' THEN 1 ELSE 0 END) AS waiting_user, "
                      "SUM(CASE WHEN status IN ('resolved', 'closed') THEN 1 ELSE 0 END) AS resolved, "
                      "SUM(CASE WHEN assigned_admin_id=? AND status NOT IN ('resolved', 'closed') THEN 1 ELSE 0 END) "
                      "AS mine FROM support_conversations", (admin_id,)).fetchone()
        u = c.execute(f"SELECT COUNT(*) AS conversations, COALESCE(SUM(x.unread), 0) AS messages FROM "
                      f"(SELECT {_ADMIN_UNREAD} AS unread FROM support_conversations s) x WHERE x.unread > 0",
                      (admin_id,)).fetchone()
        admins = [dict(a) for a in c.execute("SELECT id, name, email FROM users WHERE role='admin' AND active=1 "
                                             "ORDER BY name")]
    counts = {k: int(r[k] or 0) for k in r.keys()}
    counts.update({"unread": int(u["conversations"]), "unread_messages": int(u["messages"])})
    return {"counts": counts, "admins": admins}


def update(cid: int, admin: dict, fields: dict) -> dict:
    """Status, priority, category or assignee (None unassigns). Each change is recorded in the conversation: a
    status change is shown to the partner, the others only to support."""
    t = _now()
    changes = []
    with transaction() as c:
        row = _any_row(c, cid)
        sets: dict = {}
        if "status" in fields and fields["status"] != row["status"]:
            if fields["status"] not in STATUSES:
                raise SupportError("Unknown status.")
            sets["status"] = fields["status"]
            sets["resolved_at"] = t if fields["status"] in DONE else None
            changes.append(("status", STATUS_EVENTS[fields["status"]], True))
        if "priority" in fields and fields["priority"] != row["priority"]:
            if fields["priority"] not in PRIORITIES:
                raise SupportError("Unknown priority.")
            sets["priority"] = fields["priority"]
            changes.append(("priority", f"Priority set to {fields['priority']}", False))
        if "category" in fields and fields["category"] != row["category"]:
            if fields["category"] not in CATEGORIES:
                raise SupportError("Unknown category.")
            sets["category"] = fields["category"]
            changes.append(("category", f"Category set to {CATEGORIES[fields['category']]}", False))
        if "assigned_admin_id" in fields and fields["assigned_admin_id"] != row["assigned_admin_id"]:
            aid = fields["assigned_admin_id"]
            if aid is None:
                changes.append(("assignee", "Unassigned", False))
            else:
                a = c.execute("SELECT name FROM users WHERE id=? AND role='admin' AND active=1", (aid,)).fetchone()
                if a is None:
                    raise SupportError("Assign the conversation to an active admin.")
                changes.append(("assignee", f"Assigned to {a['name']}", False))
            sets["assigned_admin_id"] = aid
        if sets:
            c.execute("UPDATE support_conversations SET %s, updated=? WHERE id=?" % ", ".join(f"{k}=?" for k in sets),
                      (*sets.values(), t, cid))
            for _, text, visible in changes:
                _insert_message(c, cid, None, "system", "system_event", f"{text} by {admin['name']}"
                                if not visible else text, visible, t)
    if changes:
        from app.services import accounts
        accounts.log(admin["id"], "support_update", f"{number(cid)} " + "; ".join(x[1] for x in changes))
    return get_for_admin(admin["id"], cid)


# ------------------------------------------------------------------ files
def _root() -> Path:
    return Path(get_settings().support_dir)


def _check_office(path: Path, ext: str, name: str):
    """A Word / Excel file must really be one, and without macros."""
    if ext not in (".docx", ".xlsx"):
        return
    need = "word/" if ext == ".docx" else "xl/"
    try:
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
    except zipfile.BadZipFile:
        raise SupportError(f"{name}: the content does not match a {ext} file.", 415)
    if "[Content_Types].xml" not in names or not any(n.startswith(need) for n in names):
        raise SupportError(f"{name}: the content does not match a {ext} file.", 415)
    if any(n.lower().endswith("vbaproject.bin") for n in names):
        raise SupportError(f"{name}: files with macros cannot be sent. Save it without macros and try again.", 415)


def upload(cid: int, uploader: dict, filename: str, stream: BinaryIO, as_admin: bool = False) -> dict:
    """Store a file for a message still to be sent: type checked by content, size limited while it is copied in
    pieces. It becomes part of the conversation when a message names it (send); unsent, it is deleted after a day."""
    from app.services.doc_chat_store import DocChatError, _check_content
    s = get_settings()
    name = Path((filename or "").replace("\\", "/")).name.strip()[:160] or "file"
    ext = Path(name).suffix.lower()
    if ext not in file_types():
        raise SupportError(f"{name}: this file type cannot be sent. Use " +
                           ", ".join(t.lstrip(".").upper() for t in file_types()) + ".", 415)
    with read() as c:
        row = _row(c, cid, uploader["id"], as_admin)
        if row["status"] == "closed" and not as_admin:
            raise SupportError("This conversation is closed. Start a new one.", 409)
        pending = c.execute("SELECT COUNT(*) FROM support_attachments WHERE conversation_id=? AND uploaded_by=? "
                            "AND message_id IS NULL AND deleted IS NULL", (cid, uploader["id"])).fetchone()[0]
        if pending >= MAX_PENDING_FILES:
            raise SupportError("Send or remove the files already attached first.", 409)
    aid = secrets.token_hex(12)
    folder = _root() / str(int(cid))
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{aid}{ext}"
    limit = s.support_max_file_mb * 1024 * 1024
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
                        raise SupportError(str(e), e.code)
                size += len(piece)
                if size > limit:
                    raise SupportError(f"{name}: larger than {s.support_max_file_mb} MB.", 413)
                digest.update(piece)
                out.write(piece)
        if size == 0:
            raise SupportError(f"{name}: the file is empty.")
        _check_office(target, ext, name)
    except BaseException:
        target.unlink(missing_ok=True)
        raise
    t = _now()
    with transaction() as c:
        c.execute("INSERT INTO support_attachments(id, conversation_id, name, ext, mime, size, sha256, path, "
                  "uploaded_by, uploader_role, created) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                  (aid, cid, name, ext, MIME[ext], size, digest.hexdigest(), target.relative_to(_root()).as_posix(),
                   uploader["id"], "admin" if as_admin else "user", t))
        a = c.execute("SELECT * FROM support_attachments WHERE id=?", (aid,)).fetchone()
    return _attachment_view(a)


def discard(aid: str, user_id: int) -> dict:
    """Remove an upload that was not sent (the uploader's own)."""
    with transaction() as c:
        a = c.execute("SELECT * FROM support_attachments WHERE id=? AND uploaded_by=? AND message_id IS NULL "
                      "AND deleted IS NULL", (aid, user_id)).fetchone()
        if a is None:
            raise SupportError("File not found.", 404)
        c.execute("DELETE FROM support_attachments WHERE id=?", (aid,))
    _unlink(a["path"])
    return {"ok": True}


def file_for(aid: str, user: dict) -> tuple:
    """(path, name, mime) of an attachment the user may download: an admin any sent file (and their own unsent
    ones); a partner the files of their own conversations' messages they can see, and their own unsent uploads."""
    as_admin = user["role"] == "admin"
    with read() as c:
        a = c.execute("SELECT a.*, s.user_id AS owner, m.visible_to_user FROM support_attachments a "
                      "JOIN support_conversations s ON s.id=a.conversation_id "
                      "LEFT JOIN support_messages m ON m.id=a.message_id WHERE a.id=? AND a.deleted IS NULL",
                      (aid,)).fetchone()
    if a is None:
        raise SupportError("File not found.", 404)
    if a["message_id"] is None:
        allowed = a["uploaded_by"] == user["id"]
    elif as_admin:
        allowed = True
    else:
        allowed = a["owner"] == user["id"] and bool(a["visible_to_user"])
    path = _root() / a["path"]
    if not allowed or not _inside(path) or not path.is_file():
        raise SupportError("File not found.", 404)
    return path, a["name"], a["mime"]


def _inside(path: Path) -> bool:
    try:
        path.resolve().relative_to(_root().resolve())
        return True
    except ValueError:
        return False


def _unlink(rel: str):
    p = _root() / rel
    if _inside(p):
        try:
            p.unlink(missing_ok=True)
        except OSError:
            log.warning("Could not delete support file %s", rel)


# ------------------------------------------------------------------ retention and account deletion
def sweep() -> dict:
    """Unsent uploads older than a day, and the files of conversations resolved or closed more than
    SUPPORT_RETENTION_DAYS ago (the messages stay; the file shows as removed)."""
    t = now()
    stale = iso(t - timedelta(seconds=PENDING_KEEP_S))
    cutoff = iso(t - timedelta(days=get_settings().support_retention_days))
    with transaction() as c:
        pending = c.execute("SELECT id, path FROM support_attachments WHERE message_id IS NULL AND created < ?",
                            (stale,)).fetchall()
        c.execute("DELETE FROM support_attachments WHERE message_id IS NULL AND created < ?", (stale,))
        old = c.execute("SELECT a.id, a.path FROM support_attachments a JOIN support_conversations s "
                        "ON s.id=a.conversation_id WHERE a.deleted IS NULL AND a.message_id IS NOT NULL "
                        "AND s.status IN ('resolved', 'closed') AND s.resolved_at < ?", (cutoff,)).fetchall()
        for a in old:
            c.execute("UPDATE support_attachments SET deleted=? WHERE id=?", (iso(t), a["id"]))
    for a in [*pending, *old]:
        _unlink(a["path"])
    return {"unsent_removed": len(pending), "expired_removed": len(old)}


def forget_user(user_id: int):
    """An account is deleted: its support conversations, messages and files go too (before the user row, whose
    deletion would otherwise leave the files on disk)."""
    with transaction() as c:
        cids = [r["id"] for r in c.execute("SELECT id FROM support_conversations WHERE user_id=?", (user_id,))]
        for cid in cids:
            c.execute("DELETE FROM support_attachments WHERE conversation_id=?", (cid,))
            c.execute("DELETE FROM support_reads WHERE conversation_id=?", (cid,))
            c.execute("DELETE FROM support_messages WHERE conversation_id=?", (cid,))
        c.execute("DELETE FROM support_conversations WHERE user_id=?", (user_id,))
        c.execute("DELETE FROM support_reads WHERE user_id=?", (user_id,))
        c.execute("UPDATE support_conversations SET assigned_admin_id=NULL WHERE assigned_admin_id=?", (user_id,))
    for cid in cids:
        folder = _root() / str(int(cid))
        if _inside(folder):
            shutil.rmtree(folder, ignore_errors=True)


_sweeper = None
_sweeper_lock = threading.Lock()


def ensure_sweeper():
    """Start the hourly cleanup once per process (from the app's start-up warm-up, app/main.py)."""
    global _sweeper
    with _sweeper_lock:
        if _sweeper is not None and _sweeper.is_alive():
            return

        def run():
            while True:
                try:
                    sweep()
                except Exception:
                    log.exception("Support file cleanup failed")
                time.sleep(SWEEP_EVERY_S)

        _sweeper = threading.Thread(target=run, name="support-cleanup", daemon=True)
        _sweeper.start()
