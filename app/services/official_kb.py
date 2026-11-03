"""Official pages and documents in the Knowledge Base (Phase 5 of institution intelligence): an admin adds a stored
version of a monitored official page (app/services/site_monitor.py) to the knowledge base, where chat retrieves it
like any other document, with its address and the date it was read.

Nothing enters the knowledge base by itself: an admin adds one version they can read first (Admin > Institutions >
a page's Versions). A PDF / Word / Excel document goes in as the original file; a web page as its main-content text
(the monitor's reading, without menus and footers) under a header naming the institution, the address and the read
date. Each page has one file, "Official Sites/<institution>/<page>-<id>.<ext>": adding a newer version rewrites it,
and the knowledge base keeps the earlier one as a version (its own history and rollback). When the monitor stores a
newer version than the one in the knowledge base, the page shows its copy as out of date until an admin updates it.
Only an official source (the institution's own site / document, or a regulator's) can be added: a third-party
reference never becomes a knowledge-base document here.
"""
import re
import shutil
from contextlib import closing
from datetime import datetime, timezone
from typing import Optional
from urllib.parse import urlparse

from app.services import accounts, institutions as reg

FOLDER = "Official Sites"
ADDABLE = ("official_website", "official_pdf", "official_document", "regulator")
_ready = False


def init_db():
    global _ready
    with closing(accounts._conn()) as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS institution_kb(source_id TEXT PRIMARY KEY, institution_id TEXT NOT NULL,
            kb_path TEXT NOT NULL, snapshot_id TEXT NOT NULL, content_hash TEXT NOT NULL DEFAULT '',
            added_by TEXT NOT NULL, added_at TEXT NOT NULL);
        """)
        c.commit()
    _ready = True


def _ensure():
    if not _ready:
        init_db()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _slug(url: str) -> str:
    """A readable file name from the address: its last path segment (without extension), else the host."""
    u = urlparse(url)
    seg = next((s for s in reversed(u.path.split("/")) if s), "") or u.hostname or "page"
    seg = re.sub(r"\.[A-Za-z0-9]{1,5}$", "", seg)
    return re.sub(r"[^A-Za-z0-9]+", "-", seg).strip("-").lower()[:60] or "page"


def _stored(c, snap_id: str):
    """The stored version holding this version's content (an unchanged scan points at the one it matched)."""
    snap = c.execute("SELECT * FROM institution_snapshots WHERE id=?", (snap_id,)).fetchone()
    if snap is None:
        raise reg.RegistryError("Version not found.", 404)
    if not snap["text_file"] and snap["content_hash"]:
        snap = c.execute("SELECT * FROM institution_snapshots WHERE source_id=? AND content_hash=? AND text_file != '' "
                         "ORDER BY fetched_at DESC LIMIT 1", (snap["source_id"], snap["content_hash"])).fetchone() or snap
    if not snap["text_file"]:
        raise reg.RegistryError("This scan stored no content (it failed or was refused): add a version that was read.")
    return snap


def add(source_id: str, snap_id: Optional[str], by: str) -> dict:
    """Write this stored version (default: the page's latest) into the knowledge base and queue its indexing.
    Returns {kb_path, snapshot_id}."""
    from app.services import kb_admin, site_monitor
    _ensure()
    site_monitor._ensure()
    with closing(accounts._conn()) as c:
        source = c.execute("SELECT * FROM institution_sources WHERE id=?", (source_id,)).fetchone()
        if source is None:
            raise reg.RegistryError("Source not found.", 404)
        if source["source_class"] not in ADDABLE:
            raise reg.RegistryError("Only an official page or document (the institution's own, or a regulator's) can "
                                    "be added to the knowledge base.")
        if not snap_id:
            last = c.execute("SELECT id FROM institution_snapshots WHERE source_id=? AND text_file != '' "
                             "ORDER BY fetched_at DESC LIMIT 1", (source_id,)).fetchone()
            if last is None:
                raise reg.RegistryError("The page has no stored version yet: scan it first.")
            snap_id = last["id"]
        snap = _stored(c, snap_id)
        if snap["source_id"] != source_id:
            raise reg.RegistryError("That version belongs to another page.")
        inst = c.execute("SELECT * FROM institutions WHERE id=?", (source["institution_id"],)).fetchone()
        had = c.execute("SELECT kb_path FROM institution_kb WHERE source_id=?", (source_id,)).fetchone()
    pages = site_monitor._pages_dir().resolve()
    original = (pages / snap["original_file"]).resolve() if snap["original_file"] else None
    if original is not None and (pages not in original.parents or not original.exists()):
        original = None
    ext = original.suffix.lower() if original is not None else ".md"
    rel = had["kb_path"] if had and had["kb_path"].endswith(ext) else \
        f"{FOLDER}/{kb_admin.clean_folder(inst['name'])}/{_slug(source['url'])}-{source_id[:6]}{ext}"
    target = kb_admin.resolve(rel)
    target.parent.mkdir(parents=True, exist_ok=True)
    url = snap["final_url"] or source["url"]
    if original is not None:
        shutil.copyfile(original, target)
    else:
        text = site_monitor.snapshot_text(snap["id"], max_chars=10 ** 7)["text"]
        head = (f"# {snap['title'] or url}\n\n"
                f"Official website of {inst['name']}" + (f" · {source['product']}" if source["product"] else "") +
                f"\nSource: {url}\nRead from the website on {snap['fetched_at'][:10]} (the page may have changed "
                "since: check the source).\n\n")
        target.write_text(head + text, encoding="utf-8")
    kb_admin.enqueue("files", [rel], full=True, by=by)
    with closing(accounts._conn()) as c:
        c.execute("INSERT INTO institution_kb(source_id, institution_id, kb_path, snapshot_id, content_hash, "
                  "added_by, added_at) VALUES (?,?,?,?,?,?,?) ON CONFLICT(source_id) DO UPDATE SET "
                  "kb_path=excluded.kb_path, snapshot_id=excluded.snapshot_id, content_hash=excluded.content_hash, "
                  "added_by=excluded.added_by, added_at=excluded.added_at",
                  (source_id, source["institution_id"], rel, snap["id"], snap["content_hash"], by, _now()))
        reg._event(c, source["institution_id"], "kb_updated" if had else "kb_added", by,
                   f"{url} (version read {snap['fetched_at'][:10]}) -> knowledge base: {rel}", source_id)
        c.commit()
    return {"kb_path": rel, "snapshot_id": snap["id"]}


def status(source_id: str) -> Optional[dict]:
    """The page's knowledge-base copy: {kb_path, snapshot_id, added_by, added_at, outdated, latest_snapshot_id},
    or None when it is not in the knowledge base. outdated: the monitor has stored different content since."""
    _ensure()
    with closing(accounts._conn()) as c:
        row = c.execute("SELECT * FROM institution_kb WHERE source_id=?", (source_id,)).fetchone()
        if row is None:
            return None
        last = c.execute("SELECT id, content_hash FROM institution_snapshots WHERE source_id=? AND text_file != '' "
                         "ORDER BY fetched_at DESC LIMIT 1", (source_id,)).fetchone()
    out = {k: row[k] for k in ("kb_path", "snapshot_id", "added_by", "added_at")}
    return {**out, "outdated": bool(last and last["content_hash"] != row["content_hash"]),
            "latest_snapshot_id": last["id"] if last else None}


def in_kb(institution_id: str) -> dict:
    """source id -> its knowledge-base status, for an institution's page list."""
    _ensure()
    with closing(accounts._conn()) as c:
        ids = [r["source_id"] for r in c.execute("SELECT source_id FROM institution_kb WHERE institution_id=?",
                                                 (institution_id,))]
    return {sid: status(sid) for sid in ids}
