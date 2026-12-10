"""Lender policy verification requests (KNOWLEDGE_GAPS_PROMPT.md phase 6; KNOWLEDGE_GAPS_AUDIT.md section 6,
decisions 6, 8a, 9).

A request asks for one lender's policy for one loan type: the policy fields missing, the case context (field names,
city and loan type only: never a customer value), an owner on the 9paisa team, the RM asked (a contact record from
the RM lists, or typed), the RM's reply and the evidence. It moves through:

  PENDING -> UNDER_REVIEW -> EVIDENCE_RECEIVED -> ADMIN_VERIFICATION -> VERIFIED -> PUBLISHED
  and REJECTED, NEEDS_MORE_INFORMATION, EXPIRED

Who: admins and Support Managers create, assign, record replies and evidence and send a request for verification;
only admins decide (verify, publish, reject, expire, and anything once a request waits for verification).

An RM's reply is never policy by itself. VERIFIED says an admin checked the evidence. PUBLISHED is not a store of its
own: it records the existing approval that put the policy in the app, and is refused unless that approval exists:
  policy_facts  approved policy facts for this lender (Admin > Knowledge > Policy facts), which also rebuild the rules
  kb            a Knowledge Base upload this lender's policy went through, published (Admin > Knowledge, approval)
Publishing resolves the request's gaps and starts the rules regression suite (decision 7, rules_regression.py).

A conflict gap (two approved values disagree) opens a request by itself (decision 6). Every change is an event
(kg_request_events) and in the activity log.
"""
import hashlib
import json
import logging
import secrets
from datetime import timedelta
from pathlib import Path
from typing import Iterable, List, Optional

from app.services.db import iso, now, read, transaction

log = logging.getLogger(__name__)

PENDING, UNDER_REVIEW, EVIDENCE_RECEIVED = "PENDING", "UNDER_REVIEW", "EVIDENCE_RECEIVED"
ADMIN_VERIFICATION, VERIFIED, PUBLISHED = "ADMIN_VERIFICATION", "VERIFIED", "PUBLISHED"
REJECTED, NEEDS_MORE_INFORMATION, EXPIRED = "REJECTED", "NEEDS_MORE_INFORMATION", "EXPIRED"
STATUSES = {PENDING: "Pending", UNDER_REVIEW: "Under review", EVIDENCE_RECEIVED: "Evidence received",
            ADMIN_VERIFICATION: "Waiting for admin verification", VERIFIED: "Verified", PUBLISHED: "Published",
            REJECTED: "Rejected", NEEDS_MORE_INFORMATION: "Needs more information", EXPIRED: "Expired"}
CLOSED = (PUBLISHED, REJECTED, EXPIRED)
# to -> the states it may come from
MOVES = {UNDER_REVIEW: (PENDING, NEEDS_MORE_INFORMATION),
         EVIDENCE_RECEIVED: (PENDING, UNDER_REVIEW, NEEDS_MORE_INFORMATION),
         ADMIN_VERIFICATION: (EVIDENCE_RECEIVED,),
         NEEDS_MORE_INFORMATION: (UNDER_REVIEW, EVIDENCE_RECEIVED, ADMIN_VERIFICATION),
         VERIFIED: (ADMIN_VERIFICATION,),
         PUBLISHED: (VERIFIED,),
         REJECTED: (PENDING, UNDER_REVIEW, EVIDENCE_RECEIVED, ADMIN_VERIFICATION, NEEDS_MORE_INFORMATION, VERIFIED),
         EXPIRED: (PENDING, UNDER_REVIEW, EVIDENCE_RECEIVED, NEEDS_MORE_INFORMATION)}
ADMIN_ONLY = (VERIFIED, PUBLISHED, REJECTED, EXPIRED)
PUBLISH_VIA = {"policy_facts": "Approved policy facts", "kb": "Knowledge Base upload (approved)"}
STALE_DAYS = 60                      # a request nobody moved for this long expires (sweep with the gap hits)
MAX_TEXT, MAX_FIELDS = 4000, 30

SCHEMA = """
CREATE TABLE IF NOT EXISTS kg_requests(id TEXT PRIMARY KEY, number TEXT NOT NULL, lender TEXT NOT NULL,
    lender_key TEXT NOT NULL, loan_type TEXT NOT NULL DEFAULT '', fields TEXT NOT NULL DEFAULT '[]',
    context TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'PENDING', origin TEXT NOT NULL DEFAULT 'manual',
    owner_id INTEGER, rm_name TEXT, rm_contact TEXT, response TEXT, response_at TEXT, response_by INTEGER,
    verified_by INTEGER, verified_at TEXT, published_via TEXT, published_ref TEXT, published_by INTEGER,
    published_at TEXT, reason TEXT, created_by INTEGER, created TEXT NOT NULL, updated TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS kg_requests_status ON kg_requests(status, updated);
CREATE INDEX IF NOT EXISTS kg_requests_lender ON kg_requests(lender_key, loan_type);
CREATE TABLE IF NOT EXISTS kg_request_events(id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL,
    ts TEXT NOT NULL, actor_id INTEGER, action TEXT NOT NULL, from_status TEXT, to_status TEXT, note TEXT);
CREATE INDEX IF NOT EXISTS kg_request_events_req ON kg_request_events(request_id, ts);
CREATE TABLE IF NOT EXISTS kg_request_files(id TEXT PRIMARY KEY, request_id TEXT NOT NULL, file_name TEXT,
    file_ext TEXT, file_mime TEXT, file_size INTEGER, file_sha256 TEXT, file_path TEXT, uploaded_by INTEGER,
    created TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS kg_request_files_req ON kg_request_files(request_id, created);
"""


class RequestError(Exception):
    def __init__(self, message: str, status: int = 422, code: str = "bad_request"):
        super().__init__(message)
        self.status, self.code = status, code


def init_db():
    with read() as c:
        c.executescript(SCHEMA)


def _key(name: str) -> str:
    from app.intelligence.lender_status import _key
    return _key(name)


def _is_admin(user: dict) -> bool:
    return (user or {}).get("role") == "admin"


def _event(c, rid: str, actor: Optional[dict], action: str, frm: Optional[str] = None, to: Optional[str] = None,
           note: str = ""):
    c.execute("INSERT INTO kg_request_events(request_id, ts, actor_id, action, from_status, to_status, note) "
              "VALUES (?,?,?,?,?,?,?)", (rid, iso(now()), (actor or {}).get("id"), action, frm, to, note[:MAX_TEXT] or None))


def _log(actor: Optional[dict], action: str, detail: str):
    if not actor or not actor.get("id"):
        return
    try:
        from app.services import accounts
        accounts.log(actor["id"], action, detail[:300])
    except Exception:
        log.exception("Could not write the activity log")


def _row(c, rid: str):
    r = c.execute("SELECT * FROM kg_requests WHERE id=?", (rid,)).fetchone()
    if r is None:
        raise RequestError("Request not found.", 404, "not_found")
    return r


def _fields(fields: Iterable[str]) -> List[str]:
    out = [str(f).strip()[:80] for f in fields or [] if str(f).strip()]
    return list(dict.fromkeys(out))[:MAX_FIELDS]


# ------------------------------------------------------------------ views
def view(r, staff: dict) -> dict:
    """A request for the staff screen. Support Managers do not see the conversations its gaps came from (admins open
    them through the gap's hits); both see the RM contact (staff only: never a partner or a customer)."""
    d = dict(r)
    d["fields"] = json.loads(d.get("fields") or "[]")
    d["status_label"] = STATUSES.get(d["status"], d["status"])
    d["published_via_label"] = PUBLISH_VIA.get(d.get("published_via") or "", "")
    with read() as c:
        d["gaps"] = [{"id": g["id"], "gap_type": g["gap_type"], "hits": g["hits"], "status": g["status"]}
                     for g in c.execute("SELECT id, gap_type, hits, status FROM kg_gaps WHERE request_id=?", (d["id"],))]
        d["files"] = [{k: f[k] for k in ("id", "file_name", "file_size", "created", "uploaded_by")}
                      for f in c.execute("SELECT * FROM kg_request_files WHERE request_id=? ORDER BY created",
                                         (d["id"],))]
        d["events"] = [dict(e) for e in c.execute("SELECT ts, actor_id, action, from_status, to_status, note FROM "
                                                 "kg_request_events WHERE request_id=? ORDER BY id", (d["id"],))]
    d["can_decide"] = _is_admin(staff)
    d["moves"] = [to for to, froms in MOVES.items() if d["status"] in froms and (_is_admin(staff) or (
        to not in ADMIN_ONLY and d["status"] != ADMIN_VERIFICATION))]
    return d


def listing(status: str = "", lender: str = "", loan_type: str = "", owner_id: Optional[int] = None,
            limit: int = 200) -> List[dict]:
    where, args = [], []
    if status == "open":
        where.append(f"status NOT IN ({','.join('?' * len(CLOSED))})")
        args += list(CLOSED)
    elif status:
        where.append("status=?")
        args.append(status)
    if lender:
        where.append("lender_key=?")
        args.append(_key(lender))
    if loan_type:
        where.append("loan_type=?")
        args.append(loan_type)
    if owner_id:
        where.append("owner_id=?")
        args.append(owner_id)
    sql = ("SELECT * FROM kg_requests" + (" WHERE " + " AND ".join(where) if where else "") +
           " ORDER BY updated DESC LIMIT ?")
    with read() as c:
        rows = c.execute(sql, (*args, max(1, min(int(limit), 500)))).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["fields"] = json.loads(d.get("fields") or "[]")
        d["status_label"] = STATUSES.get(d["status"], d["status"])
        out.append({k: d[k] for k in ("id", "number", "lender", "loan_type", "fields", "status", "status_label",
                                      "origin", "owner_id", "rm_name", "created", "updated")})
    return out


def counts() -> dict:
    with read() as c:
        return {r["status"]: r["n"] for r in c.execute("SELECT status, COUNT(*) AS n FROM kg_requests GROUP BY status")}


def get(rid: str, staff: dict) -> dict:
    with read() as c:
        r = _row(c, rid)
    return view(r, staff)


# ------------------------------------------------------------------ create
def _number(c) -> str:
    n = c.execute("SELECT COUNT(*) FROM kg_requests").fetchone()[0] + 1
    return f"PVR-{n:05d}"


def create(staff: dict, lender: str, loan_type: str, fields: Iterable[str] = (), context: str = "",
           gap_ids: Iterable[int] = (), origin: str = "manual", owner_id: Optional[int] = None) -> dict:
    """A request for one lender and loan type. gap_ids: the gaps it answers (their status becomes "verification
    requested"). context is staff-written: it must not hold customer values (the screen says so)."""
    lender, loan_type = (lender or "").strip()[:120], (loan_type or "").strip()[:60]
    if not lender:
        raise RequestError("Choose the lender.", 422, "no_lender")
    rid, t = secrets.token_hex(10), iso(now())
    with transaction() as c:
        c.execute("INSERT INTO kg_requests(id, number, lender, lender_key, loan_type, fields, context, status, origin, "
                  "owner_id, created_by, created, updated) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (rid, _number(c), lender, _key(lender), loan_type, json.dumps(_fields(fields)),
                   (context or "").strip()[:MAX_TEXT], PENDING, origin, owner_id, (staff or {}).get("id"), t, t))
        for g in gap_ids or []:
            c.execute("UPDATE kg_gaps SET request_id=?, status='in_progress' WHERE id=? AND status IN ('open', "
                      "'in_progress')", (rid, int(g)))
        _event(c, rid, staff, "created", None, PENDING, f"origin={origin}")
        r = _row(c, rid)
    _log(staff, "kg_request_created", f"request={r['number']}, lender={lender}, loan_type={loan_type}")
    return view(r, staff or {"role": "admin"})


def open_for_gaps(gap_ids: Iterable[int]) -> List[str]:
    """Decision 6: each conflict gap without an open request gets one (origin "conflict"), naming its fields.
    Never raises (called after gap records are saved)."""
    made = []
    try:
        for gid in gap_ids or []:
            with read() as c:
                g = c.execute("SELECT * FROM kg_gaps WHERE id=?", (gid,)).fetchone()
                if g is None or g["gap_type"] != "POLICY_CONFLICT":
                    continue
                busy = c.execute(f"SELECT id FROM kg_requests WHERE lender_key=? AND loan_type=? AND status NOT IN "
                                 f"({','.join('?' * len(CLOSED))})", (g["lender_key"], g["loan_type"], *CLOSED)).fetchone()
            if busy:
                with transaction() as c:
                    c.execute("UPDATE kg_gaps SET request_id=?, status='in_progress' WHERE id=?", (busy["id"], gid))
                continue
            fields = json.loads(g["policy_fields"] or "[]")
            made.append(create(None, g["lender"], g["loan_type"], fields,
                               "Two approved values in this lender's policy disagree: confirm the correct one.",
                               [gid], origin="conflict")["id"])
    except Exception:
        log.exception("Could not open a verification request for a conflict")
    return made


# ------------------------------------------------------------------ work on a request
def assign(rid: str, staff: dict, owner_id: Optional[int] = None, rm_name: str = "", rm_contact: str = "") -> dict:
    """The internal owner (a staff account) and the RM asked. Assigning a pending request puts it under review."""
    if owner_id is not None:
        with read() as c:
            o = c.execute("SELECT role, active FROM users WHERE id=?", (owner_id,)).fetchone()
        if o is None or o["role"] not in ("admin", "support_manager") or not o["active"]:
            raise RequestError("The owner must be an admin or a Support Manager.", 422, "bad_owner")
    with transaction() as c:
        r = _row(c, rid)
        if r["status"] in CLOSED:
            raise RequestError("This request is closed.", 409, "closed")
        if r["status"] == ADMIN_VERIFICATION and not _is_admin(staff):
            raise RequestError("This request is waiting for an admin.", 403, "admin_only")
        to = UNDER_REVIEW if r["status"] == PENDING else r["status"]
        c.execute("UPDATE kg_requests SET owner_id=COALESCE(?, owner_id), rm_name=COALESCE(?, rm_name), "
                  "rm_contact=COALESCE(?, rm_contact), status=?, updated=? WHERE id=?",
                  (owner_id, (rm_name or "").strip()[:120] or None, (rm_contact or "").strip()[:120] or None, to,
                   iso(now()), rid))
        _event(c, rid, staff, "assigned", r["status"], to,
               f"owner={owner_id or r['owner_id'] or ''}; rm={rm_name or r['rm_name'] or ''}")
        r = _row(c, rid)
    _log(staff, "kg_request_assigned", f"request={r['number']}")
    return view(r, staff)


def record_response(rid: str, staff: dict, response: str) -> dict:
    """The RM's reply, as staff recorded it. It is evidence for an admin, never policy by itself."""
    response = (response or "").strip()[:MAX_TEXT]
    if not response:
        raise RequestError("Write the RM's reply.", 422, "empty")
    with transaction() as c:
        r = _row(c, rid)
        if r["status"] in CLOSED or r["status"] in (VERIFIED,):
            raise RequestError("This request no longer takes replies.", 409, "closed")
        if r["status"] == ADMIN_VERIFICATION and not _is_admin(staff):
            raise RequestError("This request is waiting for an admin.", 403, "admin_only")
        to = EVIDENCE_RECEIVED if r["status"] in MOVES[EVIDENCE_RECEIVED] else r["status"]
        c.execute("UPDATE kg_requests SET response=?, response_at=?, response_by=?, status=?, updated=? WHERE id=?",
                  (response, iso(now()), staff["id"], to, iso(now()), rid))
        _event(c, rid, staff, "response_recorded", r["status"], to, response)
        r = _row(c, rid)
    _log(staff, "kg_request_response", f"request={r['number']}")
    return view(r, staff)


def _evidence_root() -> Path:
    from app.core.config import get_settings
    return Path(get_settings().case_documents_dir).parent / "kg_evidence"


def add_file(rid: str, staff: dict, filename: str, stream) -> dict:
    """Evidence (the RM's email, the lender's circular): checked like a Banking Partner's policy file."""
    from app.services import banker_applications as ba
    from app.services.doc_chat_store import DocChatError, _check_content
    from app.services.support import SupportError, _check_office
    with read() as c:
        r = _row(c, rid)
    if r["status"] in CLOSED or r["status"] == VERIFIED:
        raise RequestError("This request no longer takes evidence.", 409, "closed")
    if r["status"] == ADMIN_VERIFICATION and not _is_admin(staff):
        raise RequestError("This request is waiting for an admin.", 403, "admin_only")
    name = Path((filename or "").replace("\\", "/")).name.strip()[:160] or "evidence"
    ext = Path(name).suffix.lower()
    if ext not in ba.UPLOAD_TYPES:
        raise RequestError(f"{name}: upload a PDF, Excel or Word file.", 415, "bad_type")
    folder = _evidence_root() / rid
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"e-{secrets.token_hex(12)}{ext}"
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
                        raise RequestError(str(e), 415, "bad_type")
                size += len(piece)
                if size > limit:
                    raise RequestError(f"{name}: larger than {ba.MAX_UPLOAD_MB} MB.", 413, "too_large")
                digest.update(piece)
                out.write(piece)
        if size == 0:
            raise RequestError(f"{name}: the file is empty.", 422, "empty")
        try:
            _check_office(target, ext, name)
        except SupportError as e:
            raise RequestError(str(e), 415, "bad_type")
    except BaseException:
        target.unlink(missing_ok=True)
        raise
    fid, t = secrets.token_hex(10), iso(now())
    with transaction() as c:
        r = _row(c, rid)
        to = EVIDENCE_RECEIVED if r["status"] in MOVES[EVIDENCE_RECEIVED] else r["status"]
        c.execute("INSERT INTO kg_request_files(id, request_id, file_name, file_ext, file_mime, file_size, file_sha256, "
                  "file_path, uploaded_by, created) VALUES (?,?,?,?,?,?,?,?,?,?)",
                  (fid, rid, name, ext, ba._MIME[ext], size, digest.hexdigest(),
                   target.relative_to(_evidence_root()).as_posix(), staff["id"], t))
        c.execute("UPDATE kg_requests SET status=?, updated=? WHERE id=?", (to, t, rid))
        _event(c, rid, staff, "evidence_added", r["status"], to, name)
        r = _row(c, rid)
    _log(staff, "kg_request_evidence", f"request={r['number']}, file={name}")
    return view(r, staff)


def file_path(rid: str, fid: str) -> Optional[tuple]:
    with read() as c:
        f = c.execute("SELECT * FROM kg_request_files WHERE id=? AND request_id=?", (fid, rid)).fetchone()
    if f is None or not f["file_path"]:
        return None
    p = _evidence_root() / f["file_path"]
    return (p, f["file_name"], f["file_mime"]) if p.is_file() else None


def _published_ok(r, via: str, ref: str) -> str:
    """The approval the request names exists, and is for this lender; returns a note for the event, or raises."""
    if via == "policy_facts":
        from contextlib import closing
        from app.services import policy_facts
        ids = [int(x) for x in str(ref).replace(" ", "").split(",") if x.isdigit()]
        if not ids:
            raise RequestError("Give the approved policy fact numbers.", 422, "no_ref")
        with closing(policy_facts._db()) as db:
            rows = db.execute(f"SELECT fact_id, lender, status FROM policy_facts WHERE fact_id IN "
                              f"({','.join('?' * len(ids))})", ids).fetchall()
        found = {x["fact_id"]: x for x in rows}
        bad = [i for i in ids if i not in found or found[i]["status"] != policy_facts.APPROVED]
        if bad:
            raise RequestError(f"Not approved yet (approve them first): facts {', '.join(map(str, bad))}.", 409,
                               "not_approved")
        other = [i for i in ids if _key(found[i]["lender"]) != r["lender_key"]]
        if other:
            raise RequestError(f"Facts {', '.join(map(str, other))} are for another lender.", 422, "other_lender")
        return f"approved facts {', '.join(map(str, ids))}"
    if via == "kb":
        from app.services import kb_staging
        row = kb_staging._get(str(ref).strip())
        if row is None:
            raise RequestError("Knowledge Base upload not found.", 404, "no_ref")
        if row["status"] not in (kb_staging.PUBLISHED, kb_staging.ACTIVATED, kb_staging.SEPARATE):
            raise RequestError("That Knowledge Base upload is not approved yet.", 409, "not_approved")
        return f"knowledge base upload {row['name']}"
    raise RequestError("Choose how it was published.", 422, "bad_via")


def move(rid: str, staff: dict, to: str, note: str = "", via: str = "", ref: str = "") -> dict:
    """A status change. Verify needs a reply or evidence; publish needs the existing approval (via + ref); reject
    and send-back need a note."""
    if to not in MOVES:
        raise RequestError("Unknown status.", 422, "bad_status")
    note = (note or "").strip()[:MAX_TEXT]
    with read() as c:
        r = _row(c, rid)
        has_files = c.execute("SELECT 1 FROM kg_request_files WHERE request_id=?", (rid,)).fetchone() is not None
    if r["status"] not in MOVES[to]:
        raise RequestError(f"A request that is {STATUSES[r['status']].lower()} cannot become {STATUSES[to].lower()}.",
                           409, "bad_move")
    if (to in ADMIN_ONLY or r["status"] == ADMIN_VERIFICATION) and not _is_admin(staff):
        raise RequestError("Only an admin can do this.", 403, "admin_only")
    if to in (ADMIN_VERIFICATION, VERIFIED) and not (r["response"] or has_files):
        raise RequestError("Record the RM's reply or add evidence first.", 409, "no_evidence")
    if to in (REJECTED, NEEDS_MORE_INFORMATION) and not note:
        raise RequestError("Write what is wrong or what is still needed.", 422, "note_needed")
    extra, args = "", []
    if to == VERIFIED:
        extra, args = ", verified_by=?, verified_at=?", [staff["id"], iso(now())]
    if to == PUBLISHED:
        note = (note + "; " if note else "") + _published_ok(r, via, ref)
        extra, args = ", published_via=?, published_ref=?, published_by=?, published_at=?", \
            [via, str(ref)[:200], staff["id"], iso(now())]
    if to in (REJECTED, EXPIRED):
        extra, args = ", reason=?", [note or None]
    t = iso(now())
    with transaction() as c:
        cur = _row(c, rid)
        if cur["status"] != r["status"]:                      # someone moved it meanwhile
            raise RequestError("This request changed meanwhile: reload it.", 409, "changed")
        c.execute(f"UPDATE kg_requests SET status=?, updated=?{extra} WHERE id=?", (to, t, *args, rid))
        _event(c, rid, staff, "status", r["status"], to, note)
        if to == PUBLISHED:                                   # the gaps it answered are resolved
            c.execute("UPDATE kg_gaps SET status='resolved', resolved_at=?, resolved_by=?, resolution_note=? "
                      "WHERE request_id=? AND status IN ('open', 'in_progress')",
                      (t, staff.get("email") or str(staff["id"]), f"{r['number']}: {note}"[:300], rid))
        elif to in (REJECTED, EXPIRED):                       # nothing was learnt: the gaps are open again
            c.execute("UPDATE kg_gaps SET status='open' WHERE request_id=? AND status='in_progress'", (rid,))
        r = _row(c, rid)
    _log(staff, f"kg_request_{to.lower()}", f"request={r['number']}")
    if to == PUBLISHED:
        from app.services import rules_regression
        rules_regression.start(f"request {r['number']} published")
    return view(r, staff)


# ------------------------------------------------------------------ upkeep
def expire_stale(days: int = STALE_DAYS) -> int:
    """Requests nobody moved for `days` (never one waiting for an admin or verified) expire; their gaps reopen."""
    cutoff, t = iso(now() - timedelta(days=days)), iso(now())
    with transaction() as c:
        rows = c.execute(f"SELECT id, status FROM kg_requests WHERE updated < ? AND status IN "
                         f"({','.join('?' * len(MOVES[EXPIRED]))})", (cutoff, *MOVES[EXPIRED])).fetchall()
        for r in rows:
            c.execute("UPDATE kg_requests SET status=?, reason=?, updated=? WHERE id=?",
                      (EXPIRED, f"No change in {days} days", t, r["id"]))
            _event(c, r["id"], None, "status", r["status"], EXPIRED, f"No change in {days} days")
            c.execute("UPDATE kg_gaps SET status='open' WHERE request_id=? AND status='in_progress'", (r["id"],))
    return len(rows)
