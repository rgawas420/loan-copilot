"""Financial institution registry: the banks, NBFCs and HFCs whose official information the copilot uses, and the
official pages to monitor for each (Admin > Institutions). Phase 1 of the institution intelligence plan: the registry
only; scanning, extraction and change detection come later and read it.

An institution is one lender: its type and regulatory category, the spellings partners use (aliases), whether its
pages are monitored and how often. Its official DOMAINS are not stored here: they are the app's one list of official
sites (app/rag/sources.lender_domains: the built-in list, OFFICIAL_DOMAINS_EXTRA and the admin's official sites).
Adding or removing a domain here goes through app/services/official_sites.py, which requires a note saying how the
domain was verified, so web answers, policy research and the registry always agree on what is official.

A SOURCE is one page or document to monitor: a product page, a rates page, a policy PDF, a sitemap. Each has a
source class:
  official_website / official_pdf / official_document   on the institution's own official domain (checked)
  regulator                                             on a regulator's domain (RBI, NHB ...)
  authorized_feed                                       a data feed an agreement allows (URL on any public host)
  third_party                                           anything else: kept as a reference, never a lender's policy
A page that is not on the institution's official domains can only be added as third_party or authorized_feed.

The first time the registry is read it is seeded from the built-in list of lenders (types inferred from the names,
marked "check"); after that it is the admin's. Every change is recorded with who made it.
"""
import json
import logging
import re
import uuid
from contextlib import closing
from datetime import datetime, timezone
from typing import Dict, List, Optional

from app.services import accounts

log = logging.getLogger(__name__)
_ready = False

TYPES = ("Public Bank", "Private Bank", "Foreign Bank", "Small Finance Bank", "Cooperative Bank", "NBFC", "HFC",
         "Financial Institution", "Unclassified")
CATEGORIES = {"Public Bank": "Bank", "Private Bank": "Bank", "Foreign Bank": "Bank", "Small Finance Bank": "Bank",
              "Cooperative Bank": "Bank", "NBFC": "NBFC", "HFC": "HFC", "Financial Institution": "Financial Institution",
              "Unclassified": ""}
FREQUENCIES = ("daily", "weekly", "monthly", "manual")
MONITORING = ("active", "paused")
SOURCE_KINDS = ("website", "product_page", "rates_page", "policy_pdf", "documents_page", "sitemap", "other")
SOURCE_CLASSES = ("official_website", "official_pdf", "official_document", "regulator", "authorized_feed",
                  "third_party")
OFFICIAL_CLASSES = ("official_website", "official_pdf", "official_document")
_PUBLIC = {"State Bank of India", "Bank of Baroda", "Punjab National Bank", "Canara Bank", "Union Bank of India",
           "Bank of India", "Bank of Maharashtra", "Indian Bank", "Central Bank of India", "Indian Overseas Bank",
           "UCO Bank", "Punjab & Sind Bank"}


class RegistryError(ValueError):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def init_db():
    global _ready
    with closing(accounts._conn()) as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS institutions(id TEXT PRIMARY KEY, name TEXT NOT NULL, type TEXT NOT NULL,
            type_checked INTEGER NOT NULL DEFAULT 1, regulatory_category TEXT NOT NULL DEFAULT '',
            country TEXT NOT NULL DEFAULT 'India', aliases TEXT NOT NULL DEFAULT '[]',
            monitoring TEXT NOT NULL DEFAULT 'paused', frequency TEXT NOT NULL DEFAULT 'weekly',
            notes TEXT NOT NULL DEFAULT '', last_scanned_at TEXT, next_scan_at TEXT,
            created TEXT NOT NULL, created_by TEXT NOT NULL, updated TEXT NOT NULL, updated_by TEXT NOT NULL);
        CREATE UNIQUE INDEX IF NOT EXISTS institutions_name ON institutions(name);
        CREATE TABLE IF NOT EXISTS institution_sources(id TEXT PRIMARY KEY, institution_id TEXT NOT NULL,
            url TEXT NOT NULL, kind TEXT NOT NULL, source_class TEXT NOT NULL, product TEXT NOT NULL DEFAULT '',
            frequency TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'active', notes TEXT NOT NULL DEFAULT '',
            last_scanned_at TEXT, last_status TEXT NOT NULL DEFAULT '', content_hash TEXT NOT NULL DEFAULT '',
            created TEXT NOT NULL, created_by TEXT NOT NULL, updated TEXT NOT NULL, updated_by TEXT NOT NULL);
        CREATE UNIQUE INDEX IF NOT EXISTS institution_sources_url ON institution_sources(institution_id, url);
        CREATE TABLE IF NOT EXISTS institution_events(id TEXT PRIMARY KEY, at TEXT NOT NULL,
            institution_id TEXT NOT NULL, source_id TEXT, action TEXT NOT NULL, by TEXT NOT NULL,
            detail TEXT NOT NULL DEFAULT '');
        CREATE INDEX IF NOT EXISTS institution_events_inst ON institution_events(institution_id, at);
        """)
        c.commit()
    _ready = True


def _ensure():
    if not _ready:
        init_db()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def _clean(s, n: int) -> str:
    return " ".join(str(s or "").split())[:n]


def _event(c, inst: str, action: str, by: str, detail: str = "", source: Optional[str] = None):
    c.execute("INSERT INTO institution_events(id, at, institution_id, source_id, action, by, detail) "
              "VALUES (?,?,?,?,?,?,?)", (uuid.uuid4().hex, _now(), inst, source, action, by or "admin", detail[:500]))


# ------------------------------------------------------------------ seeding
def infer_type(name: str) -> str:
    n = name.lower()
    if name in _PUBLIC:
        return "Public Bank"
    if "small finance bank" in n:
        return "Small Finance Bank"
    if re.search(r"housing finance|home finance|homes\b|\bhfc\b|aavas|home first", n):
        return "HFC"
    if re.search(r"\bbank\b", n):
        return "Private Bank"
    return "Unclassified"


def seed(by: str = "built-in list") -> int:
    """Add the built-in lenders when the registry is empty (the first run); returns how many were added. After that
    the registry is the admin's: a deleted institution is not brought back."""
    from app.rag import sources
    _ensure()
    with closing(accounts._conn()) as c:
        if c.execute("SELECT COUNT(*) AS n FROM institutions").fetchone()["n"]:
            return 0
        now, n = _now(), 0
        for name in sorted(sources.lender_domains()):
            if name == "Urban Money":                      # the DSA itself, not a lender
                continue
            t = infer_type(name)
            iid = uuid.uuid4().hex
            c.execute("INSERT INTO institutions(id, name, type, type_checked, regulatory_category, created, created_by, "
                      "updated, updated_by) VALUES (?,?,?,?,?,?,?,?,?)",
                      (iid, name, t, 0, CATEGORIES[t], now, by, now, by))
            _event(c, iid, "created", by, "seeded from the built-in list of official lender sites")
            n += 1
        c.commit()
    return n


def _ready_registry():
    _ensure()
    seed()


# ------------------------------------------------------------------ reading
def _domains() -> Dict[str, List[str]]:
    from app.rag import sources
    return sources.lender_domains()


def _view(r, counts: Dict[str, int], domains: Dict[str, List[str]]) -> dict:
    return {"id": r["id"], "name": r["name"], "type": r["type"], "type_checked": bool(r["type_checked"]),
            "regulatory_category": r["regulatory_category"], "country": r["country"],
            "aliases": json.loads(r["aliases"] or "[]"), "monitoring": r["monitoring"], "frequency": r["frequency"],
            "notes": r["notes"], "domains": domains.get(r["name"], []), "sources": counts.get(r["id"], 0),
            "last_scanned_at": r["last_scanned_at"], "next_scan_at": r["next_scan_at"],
            "created": r["created"], "created_by": r["created_by"], "updated": r["updated"], "updated_by": r["updated_by"]}


def listing() -> List[dict]:
    _ready_registry()
    with closing(accounts._conn()) as c:
        rows = c.execute("SELECT * FROM institutions ORDER BY name").fetchall()
        counts = {r["institution_id"]: r["n"] for r in c.execute(
            "SELECT institution_id, COUNT(*) AS n FROM institution_sources GROUP BY institution_id").fetchall()}
    domains = _domains()
    return [_view(r, counts, domains) for r in rows]


def _row(c, iid: str):
    r = c.execute("SELECT * FROM institutions WHERE id=?", (iid,)).fetchone()
    if r is None:
        raise RegistryError("Institution not found.", 404)
    return r


def _source_view(r) -> dict:
    return {k: r[k] for k in ("id", "institution_id", "url", "kind", "source_class", "product", "frequency", "status",
                              "notes", "last_scanned_at", "last_status", "created", "created_by", "updated",
                              "updated_by")}


def get(iid: str) -> dict:
    """One institution with its sources and its change history (newest first)."""
    _ready_registry()
    with closing(accounts._conn()) as c:
        r = _row(c, iid)
        srcs = [_source_view(s) for s in c.execute(
            "SELECT * FROM institution_sources WHERE institution_id=? ORDER BY kind, url", (iid,)).fetchall()]
        events = [dict(e) for e in c.execute(
            "SELECT at, action, by, detail, source_id FROM institution_events WHERE institution_id=? "
            "ORDER BY at DESC LIMIT 100", (iid,)).fetchall()]
    out = _view(r, {iid: len(srcs)}, _domains())
    out.update(source_list=srcs, events=events)
    return out


def stats() -> dict:
    """The registry's numbers for the dashboard."""
    items = listing()
    with closing(accounts._conn()) as c:
        n_src = c.execute("SELECT COUNT(*) AS n FROM institution_sources").fetchone()["n"]
        active_src = c.execute("SELECT COUNT(*) AS n FROM institution_sources s JOIN institutions i "
                               "ON i.id = s.institution_id WHERE s.status='active' AND i.monitoring='active'"
                               ).fetchone()["n"]
    by_type: Dict[str, int] = {}
    for i in items:
        by_type[i["type"]] = by_type.get(i["type"], 0) + 1
    return {"institutions": len(items), "monitored": sum(i["monitoring"] == "active" for i in items),
            "sources": n_src, "monitored_sources": active_src, "by_type": by_type,
            "unchecked_types": sum(not i["type_checked"] for i in items),
            "without_domain": sum(not i["domains"] for i in items)}


# ------------------------------------------------------------------ changing institutions
def _fields(data: dict, current: Optional[dict] = None) -> dict:
    cur = current or {}
    t = data.get("type", cur.get("type", "Unclassified"))
    if t not in TYPES:
        raise RegistryError(f"Type must be one of: {', '.join(TYPES)}.")
    freq = data.get("frequency", cur.get("frequency", "weekly"))
    if freq not in FREQUENCIES:
        raise RegistryError(f"Scan frequency must be one of: {', '.join(FREQUENCIES)}.")
    mon = data.get("monitoring", cur.get("monitoring", "paused"))
    if mon not in MONITORING:
        raise RegistryError("Monitoring must be active or paused.")
    aliases = data.get("aliases", cur.get("aliases", []))
    if isinstance(aliases, str):
        aliases = [a for a in re.split(r"[,;\n]", aliases)]
    aliases = list(dict.fromkeys(_clean(a, 80) for a in aliases if _clean(a, 80)))[:20]
    return {"type": t, "regulatory_category": _clean(data.get("regulatory_category", cur.get(
                "regulatory_category") or CATEGORIES[t]), 60) or CATEGORIES[t],
            "country": _clean(data.get("country", cur.get("country", "India")), 40) or "India",
            "aliases": aliases, "monitoring": mon, "frequency": freq,
            "notes": _clean(data.get("notes", cur.get("notes", "")), 500)}


def create(data: dict, by: str) -> dict:
    _ready_registry()
    name = _clean(data.get("name"), 80)
    if len(name) < 2:
        raise RegistryError("Enter the institution's name.")
    f = _fields(data)
    now, iid = _now(), uuid.uuid4().hex
    with closing(accounts._conn()) as c:
        if c.execute("SELECT 1 FROM institutions WHERE lower(name)=lower(?)", (name,)).fetchone():
            raise RegistryError(f"{name} is already in the registry.", 409)
        c.execute("INSERT INTO institutions(id, name, type, type_checked, regulatory_category, country, aliases, "
                  "monitoring, frequency, notes, created, created_by, updated, updated_by) "
                  "VALUES (?,?,?,1,?,?,?,?,?,?,?,?,?,?)",
                  (iid, name, f["type"], f["regulatory_category"], f["country"], json.dumps(f["aliases"]),
                   f["monitoring"], f["frequency"], f["notes"], now, by, now, by))
        _event(c, iid, "created", by, f"{f['type']}")
        c.commit()
    return get(iid)


def update(iid: str, data: dict, by: str) -> dict:
    """Change an institution's details. The name stays: it is how its official domains are filed (to rename, add the
    new name and delete the old one)."""
    _ready_registry()
    with closing(accounts._conn()) as c:
        r = _row(c, iid)
        cur = _view(r, {}, {})
        f = _fields(data, cur)
        changed = [k for k in f if f[k] != cur.get(k)]
        checked = 1 if ("type" in data or r["type_checked"]) else 0
        c.execute("UPDATE institutions SET type=?, type_checked=?, regulatory_category=?, country=?, aliases=?, "
                  "monitoring=?, frequency=?, notes=?, updated=?, updated_by=? WHERE id=?",
                  (f["type"], checked, f["regulatory_category"], f["country"], json.dumps(f["aliases"]), f["monitoring"],
                   f["frequency"], f["notes"], _now(), by, iid))
        if changed or checked != r["type_checked"]:
            _event(c, iid, "updated", by, ", ".join(f"{k}: {cur.get(k)} -> {f[k]}" for k in changed)
                   or "type confirmed")
        c.commit()
    return get(iid)


def delete(iid: str, by: str) -> dict:
    """Remove an institution and its sources from the registry. Its official domains stay official (remove them
    first if they are wrong); its history is kept."""
    _ready_registry()
    with closing(accounts._conn()) as c:
        r = _row(c, iid)
        n = c.execute("DELETE FROM institution_sources WHERE institution_id=?", (iid,)).rowcount
        c.execute("DELETE FROM institutions WHERE id=?", (iid,))
        _event(c, iid, "deleted", by, f"{r['name']} ({n} source(s))")
        c.commit()
    return {"deleted": iid, "name": r["name"]}


# ------------------------------------------------------------------ official domains (through official_sites)
def add_domain(iid: str, domain: str, note: str, by: str) -> dict:
    from app.services import official_sites
    _ready_registry()
    with closing(accounts._conn()) as c:
        r = _row(c, iid)
    try:
        got = official_sites.add(r["name"], domain, note, by)
    except ValueError as e:
        raise RegistryError(str(e))
    with closing(accounts._conn()) as c:
        _event(c, iid, "domain_added", by, f"{got['domain']}: {note}")
        c.commit()
    return get(iid)


def remove_domain(iid: str, domain: str, note: str, by: str) -> dict:
    """Stop treating one of the institution's domains as official (an admin-added one is removed, a built-in one
    blocked); the note says why."""
    from app.services import official_sites
    _ready_registry()
    with closing(accounts._conn()) as c:
        r = _row(c, iid)
    d = official_sites.clean_domain(domain)
    if d not in _domains().get(r["name"], []):
        raise RegistryError(f"{domain} is not one of {r['name']}'s official domains.", 404)
    try:
        official_sites.block(d, note, by)
    except ValueError as e:
        raise RegistryError(str(e))
    with closing(accounts._conn()) as c:
        _event(c, iid, "domain_removed", by, f"{d}: {note}")
        c.commit()
    return get(iid)


# ------------------------------------------------------------------ sources
def _check_url(url: str, cls: str, name: str) -> str:
    from app.rag import sources
    u = (url or "").strip()
    if len(u) > 1000 or not re.match(r"^https://", u, re.I) or not sources.public_url(u):
        raise RegistryError("Enter a public https:// address (no IP address, port or login).")
    h = sources.host(u)
    if cls in OFFICIAL_CLASSES:
        doms = _domains().get(name, [])
        if not any(sources._matches(h, d) for d in doms):
            raise RegistryError(f"{h} is not one of {name}'s official domains ({', '.join(doms) or 'none yet'}). Add "
                                "the domain first (with how it was verified), or add the page as a third-party "
                                "reference.")
    elif cls == "regulator":
        if not any(sources._matches(h, d) for d in sources.REGULATOR_DOMAINS):
            raise RegistryError(f"{h} is not a regulator's domain.")
    elif cls == "third_party" and sources.lookalike(u):
        raise RegistryError(f"{h} imitates an official site; it is not added.")
    return u


def _source_fields(data: dict, cur: Optional[dict] = None) -> dict:
    cur = cur or {}
    kind = data.get("kind", cur.get("kind", "product_page"))
    cls = data.get("source_class", cur.get("source_class", "official_website"))
    freq = data.get("frequency", cur.get("frequency", "")) or ""
    status = data.get("status", cur.get("status", "active"))
    if kind not in SOURCE_KINDS:
        raise RegistryError(f"Kind must be one of: {', '.join(SOURCE_KINDS)}.")
    if cls not in SOURCE_CLASSES:
        raise RegistryError(f"Source class must be one of: {', '.join(SOURCE_CLASSES)}.")
    if freq and freq not in FREQUENCIES:
        raise RegistryError(f"Scan frequency must be one of: {', '.join(FREQUENCIES)}, or empty for the institution's.")
    if status not in MONITORING:
        raise RegistryError("Status must be active or paused.")
    return {"kind": kind, "source_class": cls, "frequency": freq, "status": status,
            "product": _clean(data.get("product", cur.get("product", "")), 60),
            "notes": _clean(data.get("notes", cur.get("notes", "")), 500)}


def add_source(iid: str, data: dict, by: str) -> dict:
    _ready_registry()
    f = _source_fields(data)
    with closing(accounts._conn()) as c:
        r = _row(c, iid)
        url = _check_url(data.get("url"), f["source_class"], r["name"])
        if c.execute("SELECT 1 FROM institution_sources WHERE institution_id=? AND url=?", (iid, url)).fetchone():
            raise RegistryError("This address is already a source of this institution.", 409)
        sid, now = uuid.uuid4().hex, _now()
        c.execute("INSERT INTO institution_sources(id, institution_id, url, kind, source_class, product, frequency, "
                  "status, notes, created, created_by, updated, updated_by) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (sid, iid, url, f["kind"], f["source_class"], f["product"], f["frequency"], f["status"], f["notes"],
                   now, by, now, by))
        _event(c, iid, "source_added", by, f"{f['kind']} ({f['source_class']}): {url}", sid)
        c.commit()
    return get(iid)


def update_source(sid: str, data: dict, by: str) -> dict:
    _ready_registry()
    with closing(accounts._conn()) as c:
        s = c.execute("SELECT * FROM institution_sources WHERE id=?", (sid,)).fetchone()
        if s is None:
            raise RegistryError("Source not found.", 404)
        r = _row(c, s["institution_id"])
        cur = _source_view(s)
        f = _source_fields(data, cur)
        url = _check_url(data["url"], f["source_class"], r["name"]) if "url" in data else \
            _check_url(s["url"], f["source_class"], r["name"])          # a class change is checked against the URL
        changed = [k for k in f if f[k] != cur.get(k)] + (["url"] if url != s["url"] else [])
        c.execute("UPDATE institution_sources SET url=?, kind=?, source_class=?, product=?, frequency=?, status=?, "
                  "notes=?, updated=?, updated_by=? WHERE id=?",
                  (url, f["kind"], f["source_class"], f["product"], f["frequency"], f["status"], f["notes"], _now(),
                   by, sid))
        if changed:
            _event(c, s["institution_id"], "source_updated", by, f"{url}: " + ", ".join(changed), sid)
        c.commit()
    return get(s["institution_id"])


def delete_source(sid: str, by: str) -> dict:
    _ready_registry()
    with closing(accounts._conn()) as c:
        s = c.execute("SELECT * FROM institution_sources WHERE id=?", (sid,)).fetchone()
        if s is None:
            raise RegistryError("Source not found.", 404)
        c.execute("DELETE FROM institution_sources WHERE id=?", (sid,))
        _event(c, s["institution_id"], "source_removed", by, s["url"], sid)
        c.commit()
    return get(s["institution_id"])
