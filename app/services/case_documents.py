"""A loan case's documents (CUSTOMER_TEMPLATES_PROMPT.md section 5, stage 6; 9PAISA.pdf Part 3).

Each template's "Document availability" rows (doc_pan, doc_kyc, doc_bank_statement ...) are answered Available / Not
available / Not applicable. A partner may also upload the file for a row; an admin then verifies or rejects it
(decision 5: admins only). An upload is never treated as verified because it exists.

The files are the customer's KYC and financial papers, so:
- stored under CASE_DOCUMENTS_DIR with generated names, outside any public folder, served only by the API, to the
  partner who uploaded it and to admins (every admin view is in the activity log);
- the type is checked by content (a renamed executable, archive or macro document is refused) and the size is limited
  while the file is copied in (the Help & Support rules: SUPPORT_FILE_TYPES, SUPPORT_MAX_FILE_MB);
- never read by a model, never put in the knowledge base;
- deleted with the partner's account, and CASE_DOCUMENTS_RETENTION_DAYS after upload (sweep()).

Table qt_case_documents (main database). The case is the template case's reference (case["_template"]["ref"]).
"""
import hashlib
import secrets
import shutil
from datetime import timedelta
from pathlib import Path
from typing import BinaryIO, List, Optional

from app.core.config import get_settings
from app.services.db import iso, now, read, transaction

SCHEMA = """
CREATE TABLE IF NOT EXISTS qt_case_documents(id TEXT PRIMARY KEY, user_id INTEGER NOT NULL, case_ref TEXT NOT NULL,
    conversation_id TEXT, doc_key TEXT NOT NULL, doc_label TEXT, name TEXT NOT NULL, ext TEXT NOT NULL,
    mime TEXT NOT NULL, size INTEGER NOT NULL, sha256 TEXT NOT NULL, path TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending', reviewer TEXT, reviewed_at TEXT, rejection_reason TEXT,
    uploaded TEXT NOT NULL, deleted TEXT);
CREATE INDEX IF NOT EXISTS qt_case_documents_case ON qt_case_documents(user_id, case_ref, doc_key);
CREATE INDEX IF NOT EXISTS qt_case_documents_status ON qt_case_documents(status, uploaded);
"""
STATUSES = {"pending": "Waiting for verification", "verified": "Verified", "rejected": "Rejected"}
MAX_PER_ROW = 5
REF_LEN = 64


class DocumentError(Exception):
    def __init__(self, message: str, code: int = 400):
        super().__init__(message)
        self.code = code


def _root() -> Path:
    return Path(get_settings().case_documents_dir)


def init_db():
    with read() as c:
        c.executescript(SCHEMA)


def _view(r, as_admin: bool = False) -> dict:
    d = {k: r[k] for k in ("id", "case_ref", "doc_key", "doc_label", "name", "mime", "size", "status", "reviewer",
                           "reviewed_at", "rejection_reason", "uploaded")}
    d["status_label"] = STATUSES.get(d["status"], d["status"])
    if as_admin:
        d.update(user_id=r["user_id"], conversation_id=r["conversation_id"])
    return d


def upload(user: dict, case_ref: str, doc_key: str, filename: str, stream: BinaryIO,
           conversation_id: Optional[str] = None) -> dict:
    """Store one file for one document row of the partner's case."""
    from app.services import question_templates as qt
    from app.services.doc_chat_store import DocChatError, _check_content
    from app.services.support import MIME, SupportError, _check_office, file_types
    s = get_settings()
    case_ref = (case_ref or "").strip()
    if not case_ref or len(case_ref) > REF_LEN or not case_ref.isalnum():
        raise DocumentError("Choose the loan case first.")
    lib = qt.library()
    q = lib.get(doc_key)
    if not q or q.get("type") != "doc":
        raise DocumentError("That is not a document row.")
    name = Path((filename or "").replace("\\", "/")).name.strip()[:160] or "document"
    ext = Path(name).suffix.lower()
    if ext not in file_types():
        raise DocumentError(f"{name}: this file type cannot be uploaded. Use " +
                            ", ".join(t.lstrip(".").upper() for t in file_types()) + ".", 415)
    with read() as c:
        n = c.execute("SELECT COUNT(*) FROM qt_case_documents WHERE user_id=? AND case_ref=? AND doc_key=? AND "
                      "deleted IS NULL", (user["id"], case_ref, doc_key)).fetchone()[0]
    if n >= MAX_PER_ROW:
        raise DocumentError(f"Up to {MAX_PER_ROW} files per document. Remove one first.", 409)
    did = secrets.token_hex(12)
    folder = _root() / str(int(user["id"]))
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{did}{ext}"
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
                        raise DocumentError(str(e), e.code)
                size += len(piece)
                if size > limit:
                    raise DocumentError(f"{name}: larger than {s.support_max_file_mb} MB.", 413)
                digest.update(piece)
                out.write(piece)
        if size == 0:
            raise DocumentError(f"{name}: the file is empty.")
        try:
            _check_office(target, ext, name)
        except SupportError as e:
            raise DocumentError(str(e), e.code)
    except BaseException:
        target.unlink(missing_ok=True)
        raise
    with transaction() as c:
        c.execute("INSERT INTO qt_case_documents(id, user_id, case_ref, conversation_id, doc_key, doc_label, name, ext, "
                  "mime, size, sha256, path, status, uploaded) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (did, user["id"], case_ref, (conversation_id or None), doc_key, q["label"], name, ext, MIME[ext], size,
                   digest.hexdigest(), target.relative_to(_root()).as_posix(), "pending", iso(now())))
        r = c.execute("SELECT * FROM qt_case_documents WHERE id=?", (did,)).fetchone()
    return _view(r)


def for_case(user_id: int, case_ref: str) -> List[dict]:
    with read() as c:
        rows = c.execute("SELECT * FROM qt_case_documents WHERE user_id=? AND case_ref=? AND deleted IS NULL "
                         "ORDER BY uploaded", (user_id, case_ref)).fetchall()
    return [_view(r) for r in rows]


def remove(user_id: int, did: str) -> dict:
    """The partner removes an upload that is not verified yet (a verified one stays: it was checked)."""
    with transaction() as c:
        r = c.execute("SELECT * FROM qt_case_documents WHERE id=? AND user_id=? AND deleted IS NULL",
                      (did, user_id)).fetchone()
        if r is None:
            raise DocumentError("Document not found.", 404)
        if r["status"] == "verified":
            raise DocumentError("A verified document cannot be removed. Ask support if it must be replaced.", 409)
        c.execute("UPDATE qt_case_documents SET deleted=? WHERE id=?", (iso(now()), did))
    (_root() / r["path"]).unlink(missing_ok=True)
    return {"removed": did}


def file_for(did: str, user: dict) -> tuple:
    """(path, mime, name) for the partner who uploaded it, or an admin."""
    with read() as c:
        r = c.execute("SELECT * FROM qt_case_documents WHERE id=? AND deleted IS NULL", (did,)).fetchone()
    if r is None or (r["user_id"] != user["id"] and user.get("role") != "admin"):
        raise DocumentError("Document not found.", 404)
    p = _root() / r["path"]
    if not p.exists():
        raise DocumentError("The file is no longer stored.", 410)
    return p, r["mime"], r["name"]


# ------------------------------------------------------------------ admins: verification (decision 5)
def queue(status: str = "pending", limit: int = 200) -> List[dict]:
    from app.services import accounts
    status = status if status in STATUSES else ""
    with read() as c:
        rows = c.execute("SELECT d.*, u.email, u.name AS partner FROM qt_case_documents d LEFT JOIN users u "
                         "ON u.id=d.user_id WHERE d.deleted IS NULL" + (" AND d.status=?" if status else "") +
                         " ORDER BY d.uploaded DESC LIMIT ?", ((status, limit) if status else (limit,))).fetchall()
    out = []
    for r in rows:
        v = _view(r, as_admin=True)
        v.update(email=r["email"], partner=r["partner"])
        out.append(v)
    return out


def counts() -> dict:
    with read() as c:
        rows = c.execute("SELECT status, COUNT(*) n FROM qt_case_documents WHERE deleted IS NULL GROUP BY status")
        got = {r["status"]: r["n"] for r in rows}
    return {s: got.get(s, 0) for s in STATUSES}


def review(did: str, admin: dict, status: str, reason: str = "") -> dict:
    if status not in ("verified", "rejected", "pending"):
        raise DocumentError("Mark it verified or rejected (or back to waiting).")
    reason = (reason or "").strip()[:500]
    if status == "rejected" and not reason:
        raise DocumentError("Say why it is rejected: the partner sees the reason.")
    with transaction() as c:
        r = c.execute("SELECT * FROM qt_case_documents WHERE id=? AND deleted IS NULL", (did,)).fetchone()
        if r is None:
            raise DocumentError("Document not found.", 404)
        c.execute("UPDATE qt_case_documents SET status=?, reviewer=?, reviewed_at=?, rejection_reason=? WHERE id=?",
                  (status, None if status == "pending" else (admin.get("name") or admin["email"]),
                   None if status == "pending" else iso(now()), reason if status == "rejected" else None, did))
        r = c.execute("SELECT * FROM qt_case_documents WHERE id=?", (did,)).fetchone()
    return _view(r, as_admin=True)


# ------------------------------------------------------------------ retention
def forget_user(user_id: int):
    with transaction() as c:
        c.execute("DELETE FROM qt_case_documents WHERE user_id=?", (user_id,))
    shutil.rmtree(_root() / str(int(user_id)), ignore_errors=True)


def sweep() -> int:
    """Delete documents past CASE_DOCUMENTS_RETENTION_DAYS (and the files of removed ones). Returns how many."""
    cutoff = iso(now() - timedelta(days=max(1, get_settings().case_documents_retention_days)))
    with transaction() as c:
        old = c.execute("SELECT id, path FROM qt_case_documents WHERE uploaded<? OR deleted IS NOT NULL",
                        (cutoff,)).fetchall()
        for r in old:
            c.execute("DELETE FROM qt_case_documents WHERE id=?", (r["id"],))
    for r in old:
        (_root() / r["path"]).unlink(missing_ok=True)
    return len(old)
