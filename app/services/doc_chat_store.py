"""Document Chat storage and lifecycle: sessions, their files, and the cleanup that deletes what has expired.

Three kinds of documents are kept strictly apart:
  - temporary (the default): belongs to one session and is deleted with it, DOC_CHAT_RETENTION_HOURS after the
    session's last activity (or at once when the user deletes the session);
  - retained: kept only when the user chooses "Save for future chats"; reusable in the owner's later sessions,
    counted against DOC_CHAT_RETAINED_QUOTA_MB, deleted when the owner deletes it;
  - the shared knowledge base: never stored, read or deleted here.

Files live under DOC_CHAT_DIR (outside any public folder), records in a separate database (DOC_CHAT_DB). Folder names
are made from generated ids only, never from a file name, and every path is checked to lie in its owner's folder
before anything is deleted. Every query filters by owner, so one user can never see, use or delete another's.

The lifecycle is kept in the database, not in a timer: sweep() (every DOC_CHAT_SWEEP_MINUTES, and at startup)
marks expired sessions, deletes their temporary files, removed files and orphaned folders, retries what failed
and records each deletion in doc_events, so a restart in the middle of a cleanup only delays it."""
import hashlib
import json
import logging
import secrets
import shutil
import threading
import time
from contextlib import closing
from pathlib import Path
from typing import BinaryIO, Dict, List, Optional

from app.core.config import get_settings
from app.rag import doc_memory
from app.services import sqldb

log = logging.getLogger(__name__)

ID_LEN = 24
STALE_PROCESSING_S = 3600        # a file still "processing" after an hour lost its job (restart): failed, retryable
EVENTS_KEEP_DAYS = 90
MAX_DELETE_ATTEMPTS = 10

TEMPORARY, RETAINED = "temporary", "retained"
# file status: uploaded -> processing -> ready | failed; deleting -> deleted
LIVE = ("uploaded", "processing", "ready", "failed")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS doc_sessions (
    id TEXT PRIMARY KEY, owner INTEGER NOT NULL, title TEXT NOT NULL DEFAULT '', created REAL NOT NULL,
    last_activity REAL NOT NULL, expires_at REAL NOT NULL, status TEXT NOT NULL DEFAULT 'active');
CREATE INDEX IF NOT EXISTS doc_sessions_owner ON doc_sessions(owner, status);
CREATE TABLE IF NOT EXISTS doc_files (
    id TEXT PRIMARY KEY, owner INTEGER NOT NULL, name TEXT NOT NULL, ext TEXT NOT NULL, size INTEGER NOT NULL,
    sha256 TEXT NOT NULL, mode TEXT NOT NULL, status TEXT NOT NULL, error TEXT NOT NULL DEFAULT '',
    origin_session TEXT NOT NULL DEFAULT '', path TEXT NOT NULL, extractor_version TEXT NOT NULL DEFAULT '',
    pages INTEGER, chars INTEGER, created REAL NOT NULL, updated REAL NOT NULL, delete_attempts INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS doc_files_owner ON doc_files(owner, mode, status);
CREATE INDEX IF NOT EXISTS doc_files_sha ON doc_files(owner, sha256);
CREATE TABLE IF NOT EXISTS doc_session_files (
    session_id TEXT NOT NULL, file_id TEXT NOT NULL, added REAL NOT NULL, removed REAL,
    PRIMARY KEY (session_id, file_id));
CREATE TABLE IF NOT EXISTS doc_file_versions (
    session_id TEXT NOT NULL, file_id TEXT NOT NULL, superseded_by TEXT, superseded_at REAL, kept_with TEXT,
    PRIMARY KEY (session_id, file_id));
CREATE TABLE IF NOT EXISTS doc_file_people (
    session_id TEXT NOT NULL, file_id TEXT NOT NULL, other_id TEXT NOT NULL, decided REAL NOT NULL,
    PRIMARY KEY (session_id, file_id, other_id));
CREATE TABLE IF NOT EXISTS doc_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT NOT NULL, owner INTEGER NOT NULL, role TEXT NOT NULL,
    text TEXT NOT NULL, sources TEXT NOT NULL DEFAULT '[]', meta TEXT NOT NULL DEFAULT '{}', created REAL NOT NULL);
CREATE INDEX IF NOT EXISTS doc_messages_session ON doc_messages(session_id, id);
CREATE TABLE IF NOT EXISTS doc_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT, at REAL NOT NULL, kind TEXT NOT NULL, owner INTEGER, session_id TEXT,
    file_id TEXT, ok INTEGER NOT NULL DEFAULT 1, bytes INTEGER NOT NULL DEFAULT 0, detail TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS doc_events_at ON doc_events(at);
CREATE TABLE IF NOT EXISTS doc_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS formula_approvals (
    formula_id TEXT PRIMARY KEY, version TEXT NOT NULL, approved_by TEXT NOT NULL, approved_at REAL NOT NULL,
    note TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS lender_params (
    id TEXT PRIMARY KEY, lender TEXT NOT NULL, product TEXT NOT NULL, segment TEXT NOT NULL DEFAULT '',
    collateral TEXT NOT NULL DEFAULT '', params TEXT NOT NULL DEFAULT '{}', status TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT '', notes TEXT NOT NULL DEFAULT '', effective TEXT NOT NULL DEFAULT '',
    version INTEGER NOT NULL DEFAULT 1, approved_by TEXT, approved_at REAL, updated REAL NOT NULL);
"""


class DocChatError(Exception):
    def __init__(self, message: str, code: int = 400):
        super().__init__(message)
        self.code = code


# ------------------------------------------------------------------ database
_init_lock = threading.Lock()
_ready: set = set()


def _db_path() -> Path:
    return get_settings().doc_chat_db


def _db_url() -> str:
    """Postgres when DOC_CHAT_DATABASE_URL is set (several servers share it), else the SQLite file DOC_CHAT_DB."""
    return (get_settings().doc_chat_database_url or "").strip()


def _db_key() -> str:
    return _db_url() or str(_db_path())


def _conn():
    """A connection with sqlite3's interface, to Postgres or SQLite (app/services/sqldb.py)."""
    url = _db_url()
    if sqldb.is_postgres(url):
        return sqldb.connect_postgres(url, _SCHEMA, get_settings().db_pool_size)
    return sqldb.connect_sqlite(_db_path(), _SCHEMA, _ready, _init_lock)


def _now() -> float:
    return time.time()


def _new_id() -> str:
    return secrets.token_hex(ID_LEN // 2)


def _valid_id(x: Optional[str]) -> bool:
    return bool(x) and len(x) == ID_LEN and all(ch in "0123456789abcdef" for ch in x)


def _event(c, kind: str, owner=None, session_id=None, file_id=None, ok=True, nbytes=0, detail=""):
    c.execute("INSERT INTO doc_events(at, kind, owner, session_id, file_id, ok, bytes, detail) VALUES (?,?,?,?,?,?,?,?)",
              (_now(), kind, owner, session_id, file_id, 1 if ok else 0, int(nbytes), detail[:300]))


# ------------------------------------------------------------------ settings
# What an admin can change in the console (stored in doc_settings); the DOC_CHAT_* values in .env are the defaults.
# key: (type, lowest, highest)
SETTINGS = {"enabled": (bool, None, None), "save_enabled": (bool, None, None), "retention_hours": (int, 1, 720),
            "max_file_mb": (int, 1, 200), "max_pages": (int, 1, 5000), "max_files": (int, 1, 50),
            "retained_quota_mb": (int, 0, 10000), "small_chunks": (int, 0, 100000),
            "context_chars": (int, 4000, 1000000), "specific_chars": (int, 4000, 1000000)}


def defaults() -> dict:
    s = get_settings()
    return {"enabled": s.doc_chat_enabled, "save_enabled": True, "retention_hours": s.doc_chat_retention_hours,
            "max_file_mb": s.doc_chat_max_file_mb, "max_pages": s.doc_chat_max_pages, "max_files": s.doc_chat_max_files,
            "retained_quota_mb": s.doc_chat_retained_quota_mb, "small_chunks": s.doc_chat_small_chunks,
            "context_chars": s.doc_chat_context_chars, "specific_chars": s.doc_chat_specific_chars}


# Every request reads the settings, several times: the admin's stored values are kept for CONF_TTL_S (a change made
# in this process applies at once; one made by another process within CONF_TTL_S).
CONF_TTL_S = 5.0
_stored_conf: Dict[str, tuple] = {}      # database (path or URL) -> (read at, stored values)


def conf() -> dict:
    """The settings in force: the admin's values over the .env defaults."""
    import json
    path = _db_key()
    hit = _stored_conf.get(path)
    if hit is None or time.monotonic() - hit[0] > CONF_TTL_S:
        with closing(_conn()) as c:
            stored = {r["key"]: json.loads(r["value"]) for r in c.execute("SELECT key, value FROM doc_settings")}
        hit = _stored_conf[path] = (time.monotonic(), stored)
    return {**defaults(), **{k: v for k, v in hit[1].items() if k in SETTINGS}}


def update_conf(values: dict) -> dict:
    """Validate and store an admin's changes; a value equal to the .env default is stored too (it stays fixed if
    .env changes later). A new retention applies to each chat from its next activity."""
    import json
    clean = {}
    for k, v in values.items():
        if k not in SETTINGS or v is None:
            continue
        kind, lo, hi = SETTINGS[k]
        if kind is bool:
            if not isinstance(v, bool):
                raise DocChatError(f"{k} must be true or false.")
        else:
            try:
                v = int(v)
            except (TypeError, ValueError):
                raise DocChatError(f"{k} must be a whole number.")
            if not lo <= v <= hi:
                raise DocChatError(f"{k} must be between {lo} and {hi}.")
        clean[k] = v
    with closing(_conn()) as c:
        for k, v in clean.items():
            c.execute("INSERT INTO doc_settings(key, value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                      (k, json.dumps(v)))
        if clean:
            _event(c, "settings_changed", detail=json.dumps(clean))
        c.commit()
    _stored_conf.pop(_db_key(), None)
    return conf()


def _retention_s() -> float:
    return max(1, conf()["retention_hours"]) * 3600


# ------------------------------------------------------------------ paths
def _root() -> Path:
    return get_settings().doc_chat_dir


def _owner_dir(kind: str, owner: int) -> Path:
    return _root() / ("tmp" if kind == TEMPORARY else "retained") / str(int(owner))


def file_dir(row) -> Path:
    """The folder of a file's original, extracted text and index, checked to lie inside its owner's folder."""
    base = _owner_dir(row["mode"], row["owner"]).resolve()
    p = (_root() / row["path"]).resolve()
    if base not in p.parents:
        raise DocChatError("Invalid storage path.", 500)
    return p


def _dir_bytes(p: Path) -> int:
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) if p.exists() else 0


# ------------------------------------------------------------------ sessions
def _session_view(c, row) -> dict:
    files = c.execute(
        "SELECT f.* FROM doc_files f JOIN doc_session_files l ON l.file_id = f.id "
        "WHERE l.session_id = ? AND l.removed IS NULL AND f.owner = ? AND f.status IN (%s) ORDER BY l.added"
        % ",".join("?" * len(LIVE)), (row["id"], row["owner"], *LIVE)).fetchall()
    decided = {r["file_id"]: dict(r) for r in
               c.execute("SELECT * FROM doc_file_versions WHERE session_id=?", (row["id"],)).fetchall()}
    live = {f["id"] for f in files}
    views = []
    for f in files:
        v = file_view(f, row["expires_at"])
        by = (decided.get(f["id"]) or {}).get("superseded_by")
        v["superseded_by"] = by if by in live else None          # replaced by a newer copy still in the chat
        views.append(v)
    return {"id": row["id"], "title": row["title"], "created": row["created"], "last_activity": row["last_activity"],
            "expires_at": row["expires_at"], "retention_hours": conf()["retention_hours"],
            "files": views, "suggestions": _suggestions([dict(f) for f in files], views, decided),
            "people": _people(c, row["id"], [dict(f) for f in files], views)}


def _people(c, sid: str, files: List[dict], views: List[dict]) -> List[dict]:
    """Documents for a different person than an earlier one of the same kind, not yet confirmed as the same case."""
    from app.rag import doc_versions
    out = {v["id"] for v in views if v["superseded_by"]}
    done = {(r["file_id"], r["other_id"]) for r in
            c.execute("SELECT file_id, other_id FROM doc_file_people WHERE session_id=?", (sid,)).fetchall()}
    try:
        return [p.view() for p in doc_versions.people([f for f in files if f["id"] not in out])
                if (p.new["id"], p.old["id"]) not in done]
    except Exception:
        log.exception("Could not compare whose the chat's files are")
        return []


def _suggestions(files: List[dict], views: List[dict], decided: Dict[str, dict]) -> List[dict]:
    """Newer copies of files already in the chat, for the partner to confirm (app/rag/doc_versions.py)."""
    from app.rag import doc_versions
    out = {v["id"] for v in views if v["superseded_by"]}
    try:
        return [s.view() for s in doc_versions.suggestions([f for f in files if f["id"] not in out], decided)]
    except Exception:
        log.exception("Could not compare the chat's files")
        return []


def file_view(f, session_expires: Optional[float] = None) -> dict:
    return {"id": f["id"], "name": f["name"], "size": f["size"], "mode": f["mode"], "status": f["status"],
            "error": f["error"], "pages": f["pages"], "chars": f["chars"],
            "expires_at": session_expires if f["mode"] == TEMPORARY else None}


def create_session(owner: int, title: str = "") -> dict:
    now = _now()
    sid = _new_id()
    with closing(_conn()) as c:
        c.execute("INSERT INTO doc_sessions(id, owner, title, created, last_activity, expires_at) VALUES (?,?,?,?,?,?)",
                  (sid, owner, title.strip()[:120], now, now, now + _retention_s()))
        _event(c, "session_created", owner, sid)
        c.commit()
        return _session_view(c, c.execute("SELECT * FROM doc_sessions WHERE id=?", (sid,)).fetchone())


def _session_row(c, owner: int, sid: str):
    if not _valid_id(sid):
        raise DocChatError("Chat not found.", 404)
    row = c.execute("SELECT * FROM doc_sessions WHERE id=? AND owner=? AND status='active'", (sid, owner)).fetchone()
    if row is None or row["expires_at"] <= _now():
        raise DocChatError("Chat not found or expired.", 404)
    return row


def get_session(owner: int, sid: str) -> dict:
    with closing(_conn()) as c:
        return _session_view(c, _session_row(c, owner, sid))


def list_sessions(owner: int) -> List[dict]:
    with closing(_conn()) as c:
        rows = c.execute("SELECT * FROM doc_sessions WHERE owner=? AND status='active' AND expires_at > ? "
                         "ORDER BY last_activity DESC", (owner, _now())).fetchall()
        return [{"id": r["id"], "title": r["title"], "last_activity": r["last_activity"], "expires_at": r["expires_at"]}
                for r in rows]


def touch(owner: int, sid: str, title: Optional[str] = None):
    """Activity in a session: its expiry moves to DOC_CHAT_RETENTION_HOURS from now."""
    now = _now()
    with closing(_conn()) as c:
        _session_row(c, owner, sid)
        c.execute("UPDATE doc_sessions SET last_activity=?, expires_at=?" + (", title=?" if title is not None else "")
                  + " WHERE id=? AND owner=?",
                  (now, now + _retention_s(), *((title.strip()[:120],) if title is not None else ()), sid, owner))
        c.commit()


def rename_session(owner: int, sid: str, title: str) -> dict:
    touch(owner, sid, title)
    return get_session(owner, sid)


def delete_session(owner: int, sid: str) -> dict:
    """The user deletes a chat: it disappears at once and its temporary files are deleted now (retried by the
    cleanup if a deletion fails). Retained files stay in the owner's library."""
    with closing(_conn()) as c:
        _session_row(c, owner, sid)
        c.execute("UPDATE doc_sessions SET status='deleting', title='' WHERE id=? AND owner=?", (sid, owner))
        _event(c, "session_deleted_by_user", owner, sid)
        c.commit()
    return _finish_session(sid)


# ------------------------------------------------------------------ files
_SIGNATURES = {
    ".pdf": [b"%PDF-"], ".docx": [b"PK\x03\x04"], ".xlsx": [b"PK\x03\x04"], ".xlsm": [b"PK\x03\x04"],
    ".doc": [b"\xd0\xcf\x11\xe0"], ".xls": [b"\xd0\xcf\x11\xe0", b"PK\x03\x04"],
    ".png": [b"\x89PNG"], ".jpg": [b"\xff\xd8\xff"], ".jpeg": [b"\xff\xd8\xff"], ".gif": [b"GIF8"],
    ".webp": [b"RIFF"], ".bmp": [b"BM"], ".tif": [b"II*\x00", b"MM\x00*"], ".tiff": [b"II*\x00", b"MM\x00*"],
}
_TEXT_TYPES = {".txt", ".text", ".csv", ".json", ".md", ".html", ".htm", ".vcf", ".tsv"}


def allowed_extensions() -> set:
    from app.services.ingestion import ALLOWED_EXTENSIONS
    return set(ALLOWED_EXTENSIONS) & (set(_SIGNATURES) | _TEXT_TYPES)


def _check_content(ext: str, head: bytes, name: str):
    """The file's bytes must match its extension (a renamed executable or archive is refused)."""
    if ext in _SIGNATURES:
        if not any(head.startswith(sig) for sig in _SIGNATURES[ext]):
            raise DocChatError(f"{name}: the content does not match a {ext} file.", 415)
    elif ext in _TEXT_TYPES:
        if b"\x00" in head:
            raise DocChatError(f"{name}: this does not look like a text file.", 415)
        try:
            head.decode("utf-8")
        except UnicodeDecodeError as e:
            if e.start < len(head) - 4:                      # not just a character cut at the end of the sample
                try:
                    head.decode("cp1252")
                except UnicodeDecodeError:
                    raise DocChatError(f"{name}: this does not look like a text file.", 415)
    else:
        raise DocChatError(f"{name}: this file type cannot be read here.", 415)


def add_file(owner: int, sid: str, filename: str, stream: BinaryIO) -> dict:
    """Store an upload for a session: type checked by content, size limited while it is copied in pieces (never
    read whole into memory), hashed. An identical file already in the owner's library, or already in this chat,
    is reused instead of stored again."""
    s = conf()
    name = Path((filename or "").replace("\\", "/")).name.strip()[:160] or "document"
    ext = Path(name).suffix.lower()
    if ext not in allowed_extensions():
        raise DocChatError(f"{name}: this file type cannot be read. Use PDF, Word, Excel, CSV, text, JSON or an image.",
                           415)
    with closing(_conn()) as c:
        _session_row(c, owner, sid)
        active = c.execute("SELECT COUNT(*) FROM doc_session_files l JOIN doc_files f ON f.id = l.file_id "
                           "WHERE l.session_id=? AND l.removed IS NULL AND f.status IN (%s)" % ",".join("?" * len(LIVE)),
                           (sid, *LIVE)).fetchone()[0]
        if active >= s["max_files"]:
            raise DocChatError(f"A chat can hold {s['max_files']} files; remove one first.", 409)
    fid = _new_id()
    folder = _owner_dir(TEMPORARY, owner) / sid / fid
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"original{ext}"
    limit = s["max_file_mb"] * 1024 * 1024
    digest, size, head = hashlib.sha256(), 0, b""
    try:
        with open(target, "wb") as out:
            while True:
                piece = stream.read(1024 * 1024)
                if not piece:
                    break
                if not head:
                    head = piece[:8192]
                    _check_content(ext, head, name)
                size += len(piece)
                if size > limit:
                    raise DocChatError(f"{name}: larger than {s['max_file_mb']} MB.", 413)
                digest.update(piece)
                out.write(piece)
        if size == 0:
            raise DocChatError(f"{name}: the file is empty.")
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    sha = digest.hexdigest()
    now = _now()
    from app.services.doc_chat_process import version
    with closing(_conn()) as c:
        _session_row(c, owner, sid)
        # The same content already here: reuse its reading, but only one made by the current reader (or one still
        # being read): a file read by an older extractor is read again (e.g. PDFs read by PyMuPDF 2.0).
        same = c.execute("SELECT f.* FROM doc_files f LEFT JOIN doc_session_files l ON l.file_id = f.id AND "
                         "l.session_id = ? WHERE f.owner = ? AND f.sha256 = ? AND f.status IN (%s) AND "
                         "(f.mode = ? OR (l.session_id IS NOT NULL AND l.removed IS NULL)) AND "
                         "(f.extractor_version = ? OR f.status IN ('uploaded', 'processing')) LIMIT 1"
                         % ",".join("?" * len(LIVE)), (sid, owner, sha, *LIVE, RETAINED, version(ext))).fetchone()
        if same is not None:                                  # nothing new to store: link the existing copy
            shutil.rmtree(folder, ignore_errors=True)
            c.execute("INSERT INTO doc_session_files(session_id, file_id, added, removed) VALUES (?,?,?,NULL) "
                      "ON CONFLICT(session_id, file_id) DO UPDATE SET removed=NULL", (sid, same["id"], now))
            _event(c, "file_reused", owner, sid, same["id"], nbytes=size)
            c.commit()
            return file_view(same, c.execute("SELECT expires_at FROM doc_sessions WHERE id=?", (sid,)).fetchone()[0])
        rel = folder.relative_to(_root()).as_posix()
        c.execute("INSERT INTO doc_files(id, owner, name, ext, size, sha256, mode, status, origin_session, path, created, "
                  "updated) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                  (fid, owner, name, ext, size, sha, TEMPORARY, "uploaded", sid, rel, now, now))
        c.execute("INSERT INTO doc_session_files(session_id, file_id, added) VALUES (?,?,?)", (sid, fid, now))
        _event(c, "file_uploaded", owner, sid, fid, nbytes=size)
        c.commit()
    touch(owner, sid)
    with closing(_conn()) as c:
        row = c.execute("SELECT * FROM doc_files WHERE id=?", (fid,)).fetchone()
        return file_view(row, c.execute("SELECT expires_at FROM doc_sessions WHERE id=?", (sid,)).fetchone()[0])


def _file_row(c, owner: int, fid: str):
    if not _valid_id(fid):
        raise DocChatError("File not found.", 404)
    row = c.execute("SELECT * FROM doc_files WHERE id=? AND owner=? AND status IN (%s)" % ",".join("?" * len(LIVE)),
                    (fid, owner, *LIVE)).fetchone()
    if row is None:
        raise DocChatError("File not found.", 404)
    return row


# A file the partner marked as replaced by a newer copy that is still in the chat (app/rag/doc_versions.py).
_SUPERSEDED = ("EXISTS (SELECT 1 FROM doc_file_versions v JOIN doc_session_files l2 ON l2.session_id = v.session_id "
               "AND l2.file_id = v.superseded_by AND l2.removed IS NULL WHERE v.session_id = l.session_id "
               "AND v.file_id = f.id AND v.superseded_by IS NOT NULL)")


def session_files(owner: int, sid: str, only_ready: bool = True, superseded: bool = False) -> List[dict]:
    """The files a question in this session may use: owned by the user, linked to the session, not removed, and not
    replaced by a newer copy (superseded=True: those too, marked "superseded")."""
    with closing(_conn()) as c:
        _session_row(c, owner, sid)
        rows = c.execute(f"SELECT f.*, {_SUPERSEDED} AS superseded FROM doc_files f "
                         "JOIN doc_session_files l ON l.file_id = f.id "
                         "WHERE l.session_id=? AND l.removed IS NULL AND f.owner=? AND f.status IN (%s) "
                         "ORDER BY l.added, f.id"           # upload order: passages and [D#] stay put between questions
                         % ",".join("?" * len(LIVE)), (sid, owner, *LIVE)).fetchall()
        return [{**dict(r), "superseded": bool(r["superseded"])} for r in rows
                if (not only_ready or r["status"] == "ready") and (superseded or not r["superseded"])]


def versions(owner: int, sid: str) -> Dict[str, dict]:
    """The partner's choices about newer copies: file id -> {"superseded_by", "kept_with"}."""
    with closing(_conn()) as c:
        _session_row(c, owner, sid)
        rows = c.execute("SELECT * FROM doc_file_versions WHERE session_id=?", (sid,)).fetchall()
    return {r["file_id"]: {"superseded_by": r["superseded_by"], "kept_with": r["kept_with"]} for r in rows}


def _linked(c, owner: int, sid: str, fid: str):
    if c.execute("SELECT 1 FROM doc_session_files l JOIN doc_files f ON f.id = l.file_id WHERE l.session_id=? "
                 "AND l.file_id=? AND l.removed IS NULL AND f.owner=?", (sid, fid, owner)).fetchone() is None:
        raise DocChatError("File not found.", 404)


def _set_version(c, sid: str, fid: str, **values):
    cur = c.execute("SELECT * FROM doc_file_versions WHERE session_id=? AND file_id=?", (sid, fid)).fetchone()
    row = {"superseded_by": None, "superseded_at": None, "kept_with": None, **(dict(cur) if cur else {}), **values}
    c.execute("DELETE FROM doc_file_versions WHERE session_id=? AND file_id=?", (sid, fid))
    c.execute("INSERT INTO doc_file_versions(session_id, file_id, superseded_by, superseded_at, kept_with) "
              "VALUES (?,?,?,?,?)", (sid, fid, row["superseded_by"], row["superseded_at"], row["kept_with"]))


def supersede(owner: int, sid: str, new: str, old: str) -> dict:
    """The partner says the newer file replaces the older one: the older stays in the chat, marked superseded and no
    longer used for answers (never deleted; use_again() brings it back). Earlier answers are unchanged."""
    if new == old:
        raise DocChatError("A file cannot replace itself.", 400)
    with closing(_conn()) as c:
        _session_row(c, owner, sid)
        _linked(c, owner, sid, new)
        _linked(c, owner, sid, old)
        _set_version(c, sid, old, superseded_by=new, superseded_at=_now())
        _event(c, "file_superseded", owner, sid, old, detail=f"by {new}")
        c.commit()
        return _session_view(c, _session_row(c, owner, sid))


def use_again(owner: int, sid: str, fid: str) -> dict:
    """A superseded file is used for answers again (the newer copy stays too)."""
    with closing(_conn()) as c:
        _session_row(c, owner, sid)
        _linked(c, owner, sid, fid)
        _set_version(c, sid, fid, superseded_by=None, superseded_at=None)
        _event(c, "file_used_again", owner, sid, fid)
        c.commit()
        return _session_view(c, _session_row(c, owner, sid))


def same_case(owner: int, sid: str, fid: str, other: str) -> dict:
    """The partner says a document for another person belongs to this case (a co-applicant's): no more warning."""
    with closing(_conn()) as c:
        _session_row(c, owner, sid)
        _linked(c, owner, sid, fid)
        _linked(c, owner, sid, other)
        c.execute("DELETE FROM doc_file_people WHERE session_id=? AND file_id=? AND other_id=?", (sid, fid, other))
        c.execute("INSERT INTO doc_file_people(session_id, file_id, other_id, decided) VALUES (?,?,?,?)",
                  (sid, fid, other, _now()))
        _event(c, "file_same_case", owner, sid, fid)
        c.commit()
        return _session_view(c, _session_row(c, owner, sid))


def same_case_pairs(owner: int, sid: str) -> set:
    """(file, other) pairs the partner said belong to this case."""
    with closing(_conn()) as c:
        _session_row(c, owner, sid)
        return {(r["file_id"], r["other_id"]) for r in
                c.execute("SELECT file_id, other_id FROM doc_file_people WHERE session_id=?", (sid,)).fetchall()}


def keep_both(owner: int, sid: str, new: str, old: str) -> dict:
    """The newer file adds to the older one (not a replacement): the chat stops suggesting it."""
    with closing(_conn()) as c:
        _session_row(c, owner, sid)
        _linked(c, owner, sid, new)
        _linked(c, owner, sid, old)
        _set_version(c, sid, new, kept_with=old)
        c.commit()
        return _session_view(c, _session_row(c, owner, sid))


def remove_file(owner: int, sid: str, fid: str):
    """Take a file out of a chat: unavailable to the chat at once; a temporary file is then deleted by the next
    cleanup (a retained one stays in the library)."""
    now = _now()
    with closing(_conn()) as c:
        _session_row(c, owner, sid)
        row = _file_row(c, owner, fid)
        n = c.execute("UPDATE doc_session_files SET removed=? WHERE session_id=? AND file_id=? AND removed IS NULL",
                      (now, sid, fid)).rowcount
        if not n:
            raise DocChatError("File not found.", 404)
        if row["mode"] == TEMPORARY:
            c.execute("UPDATE doc_files SET status='deleting', updated=? WHERE id=? AND owner=?", (now, fid, owner))
        _event(c, "file_removed", owner, sid, fid)
        c.commit()
    if row["mode"] == TEMPORARY:                         # its folder goes with the next cleanup; its figures now
        doc_memory.forget([fid])


def set_retained(owner: int, sid: str, fid: str, retain: bool) -> dict:
    """Save a temporary file for future chats (moved to the owner's library, within the quota), or turn a saved
    file back into a temporary one of this chat."""
    s = conf()
    with closing(_conn()) as c:
        srow = _session_row(c, owner, sid)
        row = _file_row(c, owner, fid)
        if not c.execute("SELECT 1 FROM doc_session_files WHERE session_id=? AND file_id=? AND removed IS NULL",
                         (sid, fid)).fetchone():
            raise DocChatError("File not found.", 404)
        if retain == (row["mode"] == RETAINED):
            return file_view(row, srow["expires_at"])
        if retain:
            if not s["save_enabled"]:
                raise DocChatError("Saving documents for future chats is switched off.", 403)
            used = c.execute("SELECT COALESCE(SUM(size), 0) FROM doc_files WHERE owner=? AND mode=? AND status IN (%s)"
                             % ",".join("?" * len(LIVE)), (owner, RETAINED, *LIVE)).fetchone()[0]
            if used + row["size"] > s["retained_quota_mb"] * 1024 * 1024:
                raise DocChatError(f"Saving this file would exceed your {s['retained_quota_mb']} MB of saved "
                                   "documents; delete a saved document first.", 409)
            new_mode, new_dir = RETAINED, _owner_dir(RETAINED, owner) / fid
        else:
            others = c.execute("SELECT COUNT(*) FROM doc_session_files l JOIN doc_sessions s ON s.id = l.session_id "
                               "WHERE l.file_id=? AND l.removed IS NULL AND l.session_id<>? AND s.status='active'",
                               (fid, sid)).fetchone()[0]
            if others:
                raise DocChatError("This saved document is used in other chats; delete it from the library instead.", 409)
            new_mode, new_dir = TEMPORARY, _owner_dir(TEMPORARY, owner) / sid / fid
        old_dir = file_dir(row)
        new_dir.parent.mkdir(parents=True, exist_ok=True)
        if old_dir.exists():
            shutil.move(str(old_dir), str(new_dir))
        else:
            new_dir.mkdir(parents=True, exist_ok=True)
        c.execute("UPDATE doc_files SET mode=?, path=?, origin_session=?, updated=? WHERE id=? AND owner=?",
                  (new_mode, new_dir.relative_to(_root()).as_posix(), "" if retain else sid, _now(), fid, owner))
        _event(c, "file_retained" if retain else "file_unretained", owner, sid, fid, nbytes=row["size"])
        c.commit()
        return file_view(c.execute("SELECT * FROM doc_files WHERE id=?", (fid,)).fetchone(), srow["expires_at"])


def library(owner: int) -> dict:
    s = conf()
    with closing(_conn()) as c:
        rows = c.execute("SELECT * FROM doc_files WHERE owner=? AND mode=? AND status IN (%s) ORDER BY created DESC"
                         % ",".join("?" * len(LIVE)), (owner, RETAINED, *LIVE)).fetchall()
    return {"files": [file_view(r) for r in rows], "used_bytes": sum(r["size"] for r in rows),
            "quota_bytes": s["retained_quota_mb"] * 1024 * 1024}


def attach_saved(owner: int, sid: str, fid: str) -> dict:
    """Use a saved document in a chat (no copy, no reprocessing)."""
    with closing(_conn()) as c:
        srow = _session_row(c, owner, sid)
        row = _file_row(c, owner, fid)
        if row["mode"] != RETAINED:
            raise DocChatError("File not found.", 404)
        c.execute("INSERT INTO doc_session_files(session_id, file_id, added, removed) VALUES (?,?,?,NULL) "
                  "ON CONFLICT(session_id, file_id) DO UPDATE SET removed=NULL", (sid, fid, _now()))
        c.commit()
        return file_view(row, srow["expires_at"])


def delete_saved(owner: int, fid: str):
    """The owner deletes a saved document: gone from every chat at once, deleted from disk now (retried later)."""
    with closing(_conn()) as c:
        row = _file_row(c, owner, fid)
        if row["mode"] != RETAINED:
            raise DocChatError("File not found.", 404)
        now = _now()
        c.execute("UPDATE doc_session_files SET removed=? WHERE file_id=? AND removed IS NULL", (now, fid))
        c.execute("UPDATE doc_files SET status='deleting', updated=? WHERE id=? AND owner=?", (now, fid, owner))
        _event(c, "saved_deleted_by_user", owner, None, fid)
        c.commit()
    _delete_files("id=?", (fid,))


def file_by_id(fid: str) -> Optional[dict]:
    """A file's record for the processing job (internal: never reached from a request without an owner check)."""
    with closing(_conn()) as c:
        row = c.execute("SELECT * FROM doc_files WHERE id=?", (fid,)).fetchone()
        return dict(row) if row else None


def pending_ids() -> List[str]:
    """Files waiting to be processed (e.g. after a restart)."""
    with closing(_conn()) as c:
        return [r["id"] for r in c.execute("SELECT id FROM doc_files WHERE status='uploaded' ORDER BY created")]


def claim_next(min_wait_s: float = 0) -> Optional[dict]:
    """The next waiting file, marked 'processing' for the caller, or None. Safe from any number of threads and
    processes: a file is claimed by exactly one (the update succeeds only while it is still 'uploaded').
    Fair: a user whose file is being read waits behind users with none, so one user's batch of large files does not
    hold up everyone else's; otherwise oldest first. min_wait_s: only files waiting at least this long (the web
    process's fallback behind external workers)."""
    # Postgres: rows another process is claiming are skipped, not raced for (SQLite runs one writer at a time)
    skip = " FOR UPDATE OF f SKIP LOCKED" if sqldb.is_postgres(_db_url()) else ""
    with closing(_conn()) as c:
        for _ in range(5):                                # lost a race: the next candidate
            row = c.execute(
                "SELECT f.id FROM doc_files f WHERE f.status='uploaded' AND f.updated <= ? ORDER BY "
                "(SELECT COUNT(*) FROM doc_files p WHERE p.owner=f.owner AND p.status='processing'), f.created LIMIT 1"
                + skip, (_now() - min_wait_s,)).fetchone()
            if row is None:
                return None
            if c.execute("UPDATE doc_files SET status='processing', updated=? WHERE id=? AND status='uploaded'",
                         (_now(), row["id"])).rowcount:
                c.commit()
                return dict(c.execute("SELECT * FROM doc_files WHERE id=?", (row["id"],)).fetchone())
            c.commit()
    return None


def requeue(fid: str):
    """A file whose reading was cut short on purpose (a worker shutting down): waiting again, for the next worker."""
    with closing(_conn()) as c:
        c.execute("UPDATE doc_files SET status='uploaded', updated=? WHERE id=? AND status='processing'", (_now(), fid))
        c.commit()


def queue_report() -> dict:
    """Uploads waiting and being read, and how long the oldest has waited: a growing queue means no worker is
    running or they are all busy."""
    with closing(_conn()) as c:
        r = c.execute("SELECT SUM(CASE WHEN status='uploaded' THEN 1 ELSE 0 END) AS waiting, "
                      "SUM(CASE WHEN status='processing' THEN 1 ELSE 0 END) AS processing, "
                      "MIN(CASE WHEN status='uploaded' THEN updated END) AS oldest FROM doc_files "
                      "WHERE status IN ('uploaded', 'processing')").fetchone()
    return {"waiting": r["waiting"] or 0, "processing": r["processing"] or 0,
            "oldest_wait_s": round(_now() - r["oldest"], 1) if r["oldest"] else None}


def retry_file(owner: int, sid: str, fid: str) -> dict:
    """A failed file is queued again (its original is still there: temporary originals are deleted only once
    processing succeeded)."""
    with closing(_conn()) as c:
        srow = _session_row(c, owner, sid)
        row = _file_row(c, owner, fid)
        if not c.execute("SELECT 1 FROM doc_session_files WHERE session_id=? AND file_id=? AND removed IS NULL",
                         (sid, fid)).fetchone():
            raise DocChatError("File not found.", 404)
        if row["status"] != "failed":
            return file_view(row, srow["expires_at"])
        c.execute("UPDATE doc_files SET status='uploaded', error='', updated=? WHERE id=? AND owner=?", (_now(), fid, owner))
        _event(c, "file_retry", owner, sid, fid)
        c.commit()
        return file_view(c.execute("SELECT * FROM doc_files WHERE id=?", (fid,)).fetchone(), srow["expires_at"])


def add_message(owner: int, sid: str, role: str, text: str, sources: Optional[list] = None,
                meta: Optional[dict] = None) -> int:
    """A question or answer of the chat (deleted with the chat: answers quote the documents)."""
    import json
    with closing(_conn()) as c:
        _session_row(c, owner, sid)
        mid = c.execute("INSERT INTO doc_messages(session_id, owner, role, text, sources, meta, created) "
                        "VALUES (?,?,?,?,?,?,?) RETURNING id", (sid, owner, role, text,
                                                                json.dumps(sources or [], ensure_ascii=False),
                                                                json.dumps(meta or {}, ensure_ascii=False), _now())).fetchone()[0]
        if role == "user" and not c.execute("SELECT title FROM doc_sessions WHERE id=?", (sid,)).fetchone()[0]:
            c.execute("UPDATE doc_sessions SET title=? WHERE id=?", (text.strip().splitlines()[0][:80], sid))
        c.commit()
    touch(owner, sid)
    return mid


def messages(owner: int, sid: str, limit: int = 200) -> List[dict]:
    import json
    with closing(_conn()) as c:
        _session_row(c, owner, sid)
        rows = c.execute("SELECT * FROM doc_messages WHERE session_id=? AND owner=? ORDER BY id DESC LIMIT ?",
                         (sid, owner, limit)).fetchall()
    return [{"id": r["id"], "role": r["role"], "text": r["text"], "sources": json.loads(r["sources"]),
             "meta": json.loads(r["meta"]), "created": r["created"]} for r in reversed(rows)]


def last_question_at(owner: int, sid: str) -> Optional[str]:
    """When the chat's last question was asked (UTC, the format loan_cases stores its times in), None without one."""
    from datetime import datetime, timezone
    with closing(_conn()) as c:
        _session_row(c, owner, sid)
        r = c.execute("SELECT created FROM doc_messages WHERE session_id=? AND owner=? AND role='user' ORDER BY id DESC "
                      "LIMIT 1", (sid, owner)).fetchone()
    return datetime.fromtimestamp(r["created"], timezone.utc).isoformat(timespec="microseconds") if r else None


def drop_last_exchange(owner: int, sid: str) -> int:
    """Regenerate or edit the last question: that question and everything after it are deleted, so the new answer
    takes their place (in the chat and in the history later questions see). Returns how many messages went."""
    with closing(_conn()) as c:
        _session_row(c, owner, sid)
        last = c.execute("SELECT MAX(id) FROM doc_messages WHERE session_id=? AND owner=? AND role='user'",
                         (sid, owner)).fetchone()[0]
        if last is None:
            return 0
        n = c.execute("DELETE FROM doc_messages WHERE session_id=? AND owner=? AND id>=?", (sid, owner, last)).rowcount
        c.commit()
    return n


def rate_message(owner: int, sid: str, mid: int, rating: Optional[str]) -> dict:
    """A user's 👍 / 👎 on an answer (None takes it back): kept in the answer's meta, and counted in doc_events
    (the message id and rating only) for the admin metrics."""
    import json
    if rating not in ("up", "down", None):
        raise DocChatError("The rating must be up, down or empty.")
    with closing(_conn()) as c:
        _session_row(c, owner, sid)
        row = c.execute("SELECT meta FROM doc_messages WHERE id=? AND session_id=? AND owner=? AND role='assistant'",
                        (mid, sid, owner)).fetchone()
        if row is None:
            raise DocChatError("Answer not found.", 404)
        meta = {k: v for k, v in json.loads(row["meta"]).items() if k != "feedback"}
        if rating:
            meta["feedback"] = rating
        c.execute("UPDATE doc_messages SET meta=? WHERE id=?", (json.dumps(meta, ensure_ascii=False), mid))
        _event(c, "answer_feedback", owner, sid, ok=rating != "down", detail=f"{mid}:{rating or ''}")
        c.commit()
    return {"id": mid, "feedback": rating}


def formula_approvals() -> Dict[str, dict]:
    """{formula id: {"version", "approved_by", "approved_at", "note"}}: which formula versions an admin approved
    (app/rag/formulas.py decides what that makes them)."""
    with closing(_conn()) as c:
        return {r["formula_id"]: {k: r[k] for k in ("version", "approved_by", "approved_at", "note")}
                for r in c.execute("SELECT * FROM formula_approvals")}


def approve_formula(fid: str, version: str, by: str, note: str = ""):
    with closing(_conn()) as c:
        c.execute("INSERT INTO formula_approvals(formula_id, version, approved_by, approved_at, note) "
                  "VALUES (?,?,?,?,?) ON CONFLICT(formula_id) DO UPDATE SET version=excluded.version, "
                  "approved_by=excluded.approved_by, approved_at=excluded.approved_at, note=excluded.note",
                  (fid, version, by, _now(), note[:500]))
        _event(c, "formula_approved", detail=f"{fid} v{version}")
        c.commit()


def revoke_formula(fid: str):
    with closing(_conn()) as c:
        c.execute("DELETE FROM formula_approvals WHERE formula_id=?", (fid,))
        _event(c, "formula_revoked", detail=fid)
        c.commit()


# ------------------------------------------------------------------ lender parameter sets (app/rag/lender_params.py)
_LP_COLS = ("id", "lender", "product", "segment", "collateral", "params", "status", "source", "notes", "effective",
            "version", "approved_by", "approved_at", "updated")
_seeded: set = set()


def _lp_row(r) -> dict:
    d = {k: r[k] for k in _LP_COLS}
    d["params"] = json.loads(d["params"] or "{}")
    return d


def lender_param_sets(seed: List[dict]) -> List[dict]:
    """Every lender parameter set; the seed's sets are added once (an admin's edits are never overwritten)."""
    with closing(_conn()) as c:
        if _db_key() not in _seeded:
            for s in seed:
                c.execute("INSERT INTO lender_params(id, lender, product, segment, collateral, params, status, source, "
                          "notes, effective, version, updated) VALUES (?,?,?,?,?,?,?,?,?,?,1,?) ON CONFLICT(id) DO NOTHING",
                          (s["id"], s["lender"], s["product"], s.get("segment", ""), s.get("collateral", ""),
                           json.dumps(s["params"]), s["status"], s.get("source", ""), s.get("notes", ""),
                           s.get("effective", ""), _now()))
            c.commit()
            _seeded.add(_db_key())
        return [_lp_row(r) for r in c.execute("SELECT * FROM lender_params ORDER BY product, lender, id")]


def save_lender_params(s: dict, by: str) -> dict:
    """Add a set, or edit one: an edit is a new version and goes back to PENDING (an ILLUSTRATIVE set stays so)."""
    with closing(_conn()) as c:
        old = c.execute("SELECT * FROM lender_params WHERE id=?", (s["id"],)).fetchone()
        status = "ILLUSTRATIVE" if old is not None and old["status"] == "ILLUSTRATIVE" else "PENDING"
        version = (old["version"] + 1) if old is not None else 1
        c.execute("INSERT INTO lender_params(id, lender, product, segment, collateral, params, status, source, notes, "
                  "effective, version, approved_by, approved_at, updated) VALUES (?,?,?,?,?,?,?,?,?,?,?,NULL,NULL,?) "
                  "ON CONFLICT(id) DO UPDATE SET lender=excluded.lender, product=excluded.product, "
                  "segment=excluded.segment, collateral=excluded.collateral, params=excluded.params, "
                  "status=excluded.status, source=excluded.source, notes=excluded.notes, effective=excluded.effective, "
                  "version=excluded.version, approved_by=NULL, approved_at=NULL, updated=excluded.updated",
                  (s["id"], s["lender"], s["product"], s.get("segment", ""), s.get("collateral", ""),
                   json.dumps(s.get("params") or {}), status, s.get("source", ""), s.get("notes", ""),
                   s.get("effective", ""), version, _now()))
        _event(c, "lender_params_saved", detail=f"{s['id']} v{version} by {by}")
        c.commit()
        return _lp_row(c.execute("SELECT * FROM lender_params WHERE id=?", (s["id"],)).fetchone())


def set_lender_params_status(pid: str, version: int, verified: bool, by: str) -> dict:
    """Approve (VERIFIED) the exact version an admin reviewed, or revoke it back to PENDING."""
    with closing(_conn()) as c:
        row = c.execute("SELECT * FROM lender_params WHERE id=?", (pid,)).fetchone()
        if row is None:
            raise DocChatError("No such parameter set.", 404)
        if row["version"] != version:
            raise DocChatError(f"The set is now version {row['version']}; review it again.", 409)
        if row["status"] == "ILLUSTRATIVE":
            raise DocChatError("An illustrative example cannot be verified; add the lender's own set instead.", 400)
        if verified:
            c.execute("UPDATE lender_params SET status='VERIFIED', approved_by=?, approved_at=? WHERE id=?",
                      (by, _now(), pid))
        else:
            c.execute("UPDATE lender_params SET status='PENDING', approved_by=NULL, approved_at=NULL WHERE id=?", (pid,))
        _event(c, "lender_params_verified" if verified else "lender_params_revoked", detail=f"{pid} v{version} by {by}")
        c.commit()
        return _lp_row(c.execute("SELECT * FROM lender_params WHERE id=?", (pid,)).fetchone())


def record(kind: str, owner=None, session_id=None, file_id=None, ok=True, nbytes=0, detail=""):
    with closing(_conn()) as c:
        _event(c, kind, owner, session_id, file_id, ok, nbytes, detail)
        c.commit()


def set_status(fid: str, status: str, error: str = "", **fields):
    """Processing progress (used by the processing job). Only live files change."""
    cols = {k: v for k, v in fields.items() if k in ("pages", "chars", "extractor_version")}
    with closing(_conn()) as c:
        c.execute("UPDATE doc_files SET status=?, error=?, updated=?" + "".join(f", {k}=?" for k in cols)
                  + " WHERE id=? AND status IN (%s)" % ",".join("?" * len(LIVE)),
                  (status, error[:300], _now(), *cols.values(), fid, *LIVE))
        c.commit()


# ------------------------------------------------------------------ cleanup
def _delete_files(where: str, args: tuple) -> dict:
    """Delete the folders of the files marked 'deleting' that match; record each result."""
    done = {"deleted": 0, "failed": 0, "bytes": 0}
    with closing(_conn()) as c:
        rows = c.execute(f"SELECT * FROM doc_files WHERE status='deleting' AND {where}", args).fetchall()
    doc_memory.forget(r["id"] for r in rows)            # figures read from them, held in this process
    for row in rows:
        try:
            d = file_dir(row)
            nbytes = _dir_bytes(d)
            shutil.rmtree(d, ignore_errors=False) if d.exists() else None
            with closing(_conn()) as c:
                c.execute("UPDATE doc_files SET status='deleted', name='', updated=? WHERE id=?", (_now(), row["id"]))
                _event(c, "file_deleted", row["owner"], row["origin_session"] or None, row["id"], nbytes=nbytes)
                c.commit()
            done["deleted"] += 1
            done["bytes"] += nbytes
        except Exception as e:
            with closing(_conn()) as c:
                c.execute("UPDATE doc_files SET delete_attempts=delete_attempts+1, updated=? WHERE id=?", (_now(), row["id"]))
                _event(c, "file_delete_failed", row["owner"], row["origin_session"] or None, row["id"], ok=False,
                       detail=type(e).__name__)
                c.commit()
            done["failed"] += 1
    return done


def _finish_session(sid: str) -> dict:
    """Delete a 'deleting' session's temporary files and folder; the session is 'deleted' once all are gone."""
    with closing(_conn()) as c:
        srow = c.execute("SELECT * FROM doc_sessions WHERE id=? AND status='deleting'", (sid,)).fetchone()
        if srow is None:
            return {"deleted": 0, "failed": 0, "bytes": 0}
        c.execute("UPDATE doc_files SET status='deleting', updated=? WHERE mode=? AND origin_session=? AND status IN (%s)"
                  % ",".join("?" * len(LIVE)), (_now(), TEMPORARY, sid, *LIVE))
        c.execute("UPDATE doc_session_files SET removed=COALESCE(removed, ?) WHERE session_id=?", (_now(), sid))
        c.commit()
    done = _delete_files("mode=? AND origin_session=?", (TEMPORARY, sid))
    if not done["failed"]:
        shutil.rmtree(_owner_dir(TEMPORARY, srow["owner"]) / sid, ignore_errors=True)
        with closing(_conn()) as c:
            c.execute("DELETE FROM doc_messages WHERE session_id=?", (sid,))     # answers quote the documents
            c.execute("DELETE FROM doc_file_versions WHERE session_id=?", (sid,))
            c.execute("DELETE FROM doc_file_people WHERE session_id=?", (sid,))
            c.execute("UPDATE doc_sessions SET status='deleted' WHERE id=?", (sid,))
            _event(c, "session_deleted", srow["owner"], sid, nbytes=done["bytes"])
            c.commit()
        from app.services import feedback                # rated answers in the review queue quote them too
        feedback.purge_doc_session(sid)
        try:                                             # the chat's case memory (the main database)
            from app.services import loan_cases
            loan_cases.forget(srow["owner"], loan_cases.doc_scope(sid))
            from app.services import multilingual
            multilingual.forget(srow["owner"], loan_cases.doc_scope(sid))      # the session's language
        except Exception:
            log.exception("Could not delete the Document Chat case memory of %s", sid)
    return done


def sweep(now: Optional[float] = None) -> dict:
    """One cleanup pass (safe to run again at any time, from any process)."""
    now = now or _now()
    report = {"sessions_expired": 0, "files_deleted": 0, "delete_failures": 0, "bytes": 0, "orphans": 0,
              "stale_processing": 0}
    with closing(_conn()) as c:
        expired = [r["id"] for r in c.execute("SELECT id FROM doc_sessions WHERE status='active' AND expires_at<=?", (now,))]
        if expired:
            c.executemany("UPDATE doc_sessions SET status='deleting', title='' WHERE id=?", [(x,) for x in expired])
            for x in expired:
                _event(c, "session_expired", None, x)
        report["stale_processing"] = c.execute(
            "UPDATE doc_files SET status='failed', error='Processing was interrupted; retry.', updated=? "
            "WHERE status IN ('uploaded', 'processing') AND updated < ?", (now, now - STALE_PROCESSING_S)).rowcount
        c.commit()
        report["sessions_expired"] = len(expired)
        deleting = [r["id"] for r in c.execute("SELECT id FROM doc_sessions WHERE status='deleting'")]
    for sid in deleting:                                 # this pass's expired ones and earlier failures
        d = _finish_session(sid)
        report["files_deleted"] += d["deleted"]
        report["delete_failures"] += d["failed"]
        report["bytes"] += d["bytes"]
    d = _delete_files("delete_attempts < ?", (MAX_DELETE_ATTEMPTS,))    # removed files and earlier failures
    report["files_deleted"] += d["deleted"]
    report["delete_failures"] += d["failed"]
    report["bytes"] += d["bytes"]
    report["orphans"] = _orphans()
    with closing(_conn()) as c:
        c.execute("DELETE FROM doc_events WHERE at < ?", (now - EVENTS_KEEP_DAYS * 86400,))
        if any(report.values()):
            _event(c, "sweep", detail=str(report), ok=not report["delete_failures"])
        c.commit()
    if any(report.values()):
        log.info("Document Chat cleanup: %s", report)
    return report


def _orphans() -> int:
    """Folders under tmp/ and retained/ that no live file or active session owns (an interrupted upload or
    deletion). Only id-named folders are touched."""
    n = 0
    with closing(_conn()) as c:
        live_files = {r["id"] for r in c.execute("SELECT id FROM doc_files WHERE status IN (%s) OR status='deleting'"
                                                 % ",".join("?" * len(LIVE)), LIVE)}
        live_sessions = {r["id"] for r in c.execute("SELECT id FROM doc_sessions WHERE status IN ('active', 'deleting')")}
    cutoff = _now() - 3600                               # an upload being written right now is never an orphan
    for owner_dir in (_root() / "tmp").glob("*") if (_root() / "tmp").exists() else []:
        for sdir in owner_dir.iterdir():
            if not (sdir.is_dir() and _valid_id(sdir.name)):
                continue
            for fdir in [p for p in sdir.iterdir() if p.is_dir() and _valid_id(p.name)]:
                if fdir.name not in live_files and fdir.stat().st_mtime < cutoff:
                    shutil.rmtree(fdir, ignore_errors=True)
                    n += 1
            if sdir.name not in live_sessions and sdir.stat().st_mtime < cutoff and not any(sdir.iterdir()):
                sdir.rmdir()
                n += 1
    for owner_dir in (_root() / "retained").glob("*") if (_root() / "retained").exists() else []:
        for fdir in owner_dir.iterdir():
            if fdir.is_dir() and _valid_id(fdir.name) and fdir.name not in live_files and fdir.stat().st_mtime < cutoff:
                shutil.rmtree(fdir, ignore_errors=True)
                n += 1
    return n


def storage_report() -> dict:
    """Bytes on disk by kind (for the admin metrics)."""
    with closing(_conn()) as c:
        rows = c.execute("SELECT mode, COUNT(*) n, COALESCE(SUM(size), 0) b FROM doc_files WHERE status IN (%s) "
                         "GROUP BY mode" % ",".join("?" * len(LIVE)), LIVE).fetchall()
        sessions = c.execute("SELECT COUNT(*) FROM doc_sessions WHERE status='active'").fetchone()[0]
    out = {"active_sessions": sessions, "temporary_files": 0, "temporary_upload_bytes": 0, "retained_files": 0,
           "retained_upload_bytes": 0}
    for r in rows:
        out[f"{r['mode']}_files"], out[f"{r['mode']}_upload_bytes"] = r["n"], r["b"]
    out["disk_bytes"] = {"tmp": _dir_bytes(_root() / "tmp"), "retained": _dir_bytes(_root() / "retained")}
    return out


def _pct(xs: List[float], p: float) -> Optional[float]:
    if not xs:
        return None
    xs = sorted(xs)
    return round(xs[min(len(xs) - 1, int(round(p / 100 * (len(xs) - 1))))], 3)


def metrics(hours: int = 24) -> dict:
    """The admin dashboard over the last `hours`, from doc_events (counts, sizes and timings only: events never
    hold document text or file names)."""
    import json
    since = _now() - hours * 3600
    with closing(_conn()) as c:
        rows = c.execute("SELECT kind, ok, bytes, detail FROM doc_events WHERE at >= ? ORDER BY id", (since,)).fetchall()
    n = {}
    nbytes = {}
    details = {}
    ratings = {}                                          # answer id -> its latest rating
    for r in rows:
        n[r["kind"]] = n.get(r["kind"], 0) + 1
        nbytes[r["kind"]] = nbytes.get(r["kind"], 0) + r["bytes"]
        if r["kind"] == "answer_feedback":
            mid, _, rating = r["detail"].partition(":")
            ratings[mid] = rating
        if r["kind"] in ("file_processed", "answer") and r["detail"].startswith("{"):
            try:
                details.setdefault(r["kind"], []).append(json.loads(r["detail"]))
            except ValueError:
                pass
    proc = details.get("file_processed", [])
    ans = details.get("answer", [])
    seconds = lambda ds, k: [d[k] for d in ds if isinstance(d.get(k), (int, float))]
    total_proc = [d.get("extract_s", 0) + d.get("index_s", 0) for d in proc]
    answered, cached = n.get("answer", 0), n.get("answer_cached", 0)
    out = {
        "hours": hours,
        "sessions": {"created": n.get("session_created", 0), "expired": n.get("session_expired", 0),
                     "deleted_by_user": n.get("session_deleted_by_user", 0)},
        "uploads": {"files": n.get("file_uploaded", 0), "bytes": nbytes.get("file_uploaded", 0),
                    "reused": n.get("file_reused", 0), "saved": n.get("file_retained", 0)},
        "processing": {"ready": len(proc), "failed": n.get("file_failed", 0),
                       "seconds_p50": _pct(total_proc, 50), "seconds_p95": _pct(total_proc, 95),
                       "extract_s_p50": _pct(seconds(proc, "extract_s"), 50),
                       "index_s_p50": _pct(seconds(proc, "index_s"), 50),
                       "embedded": sum(1 for d in proc if d.get("embedded")),
                       "ocr_pages": sum(d.get("ocr_pages") or 0 for d in proc),
                       "index_bytes": nbytes.get("file_processed", 0),
                       "rss_peak_mb": max(seconds(proc, "rss_peak_mb") or [0]) or None,
                       "cpu_s_p50": _pct(seconds(proc, "cpu_s"), 50),
                       "worker": get_settings().doc_chat_worker, "queue": queue_report()},
        "answers": {"answered": answered, "cached": cached,
                    "cache_hit_rate": round(cached / (answered + cached), 3) if answered + cached else None,
                    "not_found": sum(1 for d in ans if d.get("not_found")),
                    "with_unsupported_figures": sum(1 for d in ans if d.get("unsupported")),
                    "rated_up": sum(1 for v in ratings.values() if v == "up"),
                    "rated_down": sum(1 for v in ratings.values() if v == "down"),
                    "regenerated": n.get("answer_regenerated", 0),
                    "seconds_p50": _pct(seconds(ans, "seconds"), 50), "seconds_p95": _pct(seconds(ans, "seconds"), 95),
                    "first_token_s_p50": _pct(seconds(ans, "first_token_s"), 50),
                    "search_s_p50": _pct(seconds(ans, "search_s"), 50), "search_s_p95": _pct(seconds(ans, "search_s"), 95),
                    # the answers' input served from the AI provider's prompt cache (OpenAI): cheaper and faster
                    "input_tokens_p50": _pct(seconds(ans, "input_tokens"), 50),
                    "provider_cached_share": round(sum(seconds(ans, "cached_tokens")) / sum(seconds(ans, "input_tokens")), 3)
                    if sum(seconds(ans, "input_tokens")) else None},
        "cleanup": {"runs": n.get("sweep", 0), "files_deleted": n.get("file_deleted", 0),
                    "bytes_freed": nbytes.get("file_deleted", 0), "failures": n.get("file_delete_failed", 0)},
        "storage": storage_report(),
    }
    try:
        from app.services import usage
        out["usage"] = usage.feature_summary("doc_chat", since)
        q = answered or None
        out["usage"]["tokens_per_answer"] = round(out["usage"]["total_tokens"] / q) if q else None
        out["usage"]["cost_per_answer"] = round(out["usage"]["cost"] / q, 6) if q else None
    except Exception:
        log.exception("Document Chat usage summary failed")
        out["usage"] = None
    return out


CLEANUP_KINDS = ("sweep", "session_expired", "session_deleted", "session_deleted_by_user", "saved_deleted_by_user",
                 "file_deleted", "file_delete_failed", "cleanup_run")


def cleanup_log(limit: int = 100) -> List[dict]:
    """Recent deletions and cleanup runs, newest first (ids and sizes only)."""
    with closing(_conn()) as c:
        rows = c.execute("SELECT * FROM doc_events WHERE kind IN (%s) ORDER BY id DESC LIMIT ?"
                         % ",".join("?" * len(CLEANUP_KINDS)), (*CLEANUP_KINDS, max(1, min(limit, 500)))).fetchall()
    return [{"id": r["id"], "at": r["at"], "kind": r["kind"], "owner": r["owner"], "session_id": r["session_id"],
             "file_id": r["file_id"], "ok": bool(r["ok"]), "bytes": r["bytes"], "detail": r["detail"]} for r in rows]


_sweeper: Optional[threading.Thread] = None
_sweeper_lock = threading.Lock()


def ensure_sweeper():
    """Start the periodic cleanup once per process (from the app's start-up warm-up, app/main.py)."""
    global _sweeper
    with _sweeper_lock:
        if _sweeper is not None and _sweeper.is_alive():
            return

        def run():
            while True:
                try:
                    sweep()
                except Exception:
                    log.exception("Document Chat cleanup failed")
                time.sleep(max(1, get_settings().doc_chat_sweep_minutes) * 60)

        _sweeper = threading.Thread(target=run, name="doc-chat-cleanup", daemon=True)
        _sweeper.start()
