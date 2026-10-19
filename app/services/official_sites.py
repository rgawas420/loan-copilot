"""Official websites admins maintain (Admin > Data quality > Official sites), on top of the built-in list in
app/rag/sources.py and OFFICIAL_DOMAINS_EXTRA.

A web result on an official site is labelled Official, preferred in answers and searched first for its
institution; a site imitating one is dropped (app/rag/sources.lookalike). So every added domain records who
verified it, when and how ("from the bank's annual report", "from rbi.org.in's list of banks"). An admin can also
block a built-in domain that turns out to be wrong; it then stops being Official everywhere.

Rows: action 'add' (institution + domain) or 'block' (a domain, whatever institution lists it).
"""
import re
from contextlib import closing
from datetime import datetime, timezone
from typing import Dict, List, Set, Tuple

SCHEMA = """
CREATE TABLE IF NOT EXISTS kb_official_sites(domain TEXT NOT NULL, institution TEXT NOT NULL DEFAULT '',
    action TEXT NOT NULL CHECK(action IN ('add', 'block')), note TEXT NOT NULL DEFAULT '', verified_by TEXT,
    verified_on TEXT, PRIMARY KEY(domain, institution, action));
"""
_DOMAIN = re.compile(r"^(?=.{4,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}$")


def _db():
    from app.services.knowledge_base import _db
    db = _db()
    db.executescript(SCHEMA)
    return db


def clean_domain(raw: str) -> str:
    """'https://www.HDFCbank.com/personal' -> 'hdfcbank.com'; '' when it is not a plain public host name."""
    d = (raw or "").strip().lower()
    d = re.sub(r"^[a-z]+://", "", d).split("/")[0].split("?")[0].split("#")[0].rstrip(".").removeprefix("www.")
    if "@" in d or ":" in d or not _DOMAIN.match(d) or re.fullmatch(r"[\d.]+", d):
        return ""
    return d


def rows() -> List[dict]:
    with closing(_db()) as db:
        return [dict(r) for r in db.execute("SELECT * FROM kb_official_sites ORDER BY institution, domain")]


def current() -> Tuple[Dict[str, List[str]], Set[str]]:
    """({institution: [added domains]}, {blocked domains}) for app/rag/sources.py."""
    added: Dict[str, List[str]] = {}
    blocked: Set[str] = set()
    for r in rows():
        if r["action"] == "add":
            added.setdefault(r["institution"], []).append(r["domain"])
        else:
            blocked.add(r["domain"])
    return added, blocked


def listing() -> List[dict]:
    """Every official domain with where it comes from: built-in, environment (OFFICIAL_DOMAINS_EXTRA) or admin,
    and the blocked ones."""
    import os
    from app.rag import sources
    admin = rows()
    blocked = {r["domain"]: r for r in admin if r["action"] == "block"}
    env = {d.strip().lower() for part in os.environ.get("OFFICIAL_DOMAINS_EXTRA", "").split(",")
           for d in [part.partition("=")[2]] if d.strip()}
    out = []
    for inst, doms in sorted(sources.LENDER_DOMAINS.items()):
        out += [{"institution": inst, "domain": d, "origin": "built-in"} for d in doms]
    out += [{"institution": "Regulator", "domain": d, "origin": "built-in"} for d in sources.REGULATOR_DOMAINS]
    for part in os.environ.get("OFFICIAL_DOMAINS_EXTRA", "").split(","):
        name, _, d = part.partition("=")
        if d.strip():
            out.append({"institution": name.strip(), "domain": d.strip().lower(), "origin": "environment"})
    out += [{"institution": r["institution"], "domain": r["domain"], "origin": "admin", "note": r["note"],
             "verified_by": r["verified_by"], "verified_on": r["verified_on"]} for r in admin if r["action"] == "add"]
    for x in out:
        if x["domain"] in blocked:
            b = blocked[x["domain"]]
            x.update(blocked=True, note=b["note"], verified_by=b["verified_by"], verified_on=b["verified_on"])
    return [x for x in out if x["origin"] != "environment" or x["domain"] in env]


def _changed():
    from app.rag import sources
    sources.reload_admin_sites()


def add(institution: str, domain: str, note: str, by: str = "") -> dict:
    """Make domain an official site of institution. The note says how it was verified (required)."""
    from app.rag import sources
    institution, note = " ".join((institution or "").split()), " ".join((note or "").split())
    d = clean_domain(domain)
    if not d or "." not in d:
        raise ValueError("Enter a plain domain such as hdfcbank.com (no IP address, port or login).")
    if not institution or len(institution) > 80:
        raise ValueError("Enter the institution the site belongs to (at most 80 characters).")
    if len(note) < 5 or len(note) > 300:
        raise ValueError("Say how the domain was verified (e.g. 'from the bank's annual report').")
    imitated = sources.lookalike(f"https://{d}")
    if imitated and not sources._matches(d, imitated):
        raise ValueError(f"{d} looks like an imitation of {imitated}; check it on the institution's own site.")
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with closing(_db()) as db:
        db.execute("DELETE FROM kb_official_sites WHERE domain=? AND action='block'", (d,))
        db.execute("INSERT OR REPLACE INTO kb_official_sites VALUES (?,?,?,?,?,?)",
                   (d, institution, "add", note, by or "system", now))
        db.commit()
    _changed()
    return {"institution": institution, "domain": d}


def block(domain: str, note: str, by: str = "") -> dict:
    """Stop treating domain as official (a wrong built-in entry); an admin-added one is simply removed."""
    d = clean_domain(domain)
    note = " ".join((note or "").split())
    if not d:
        raise ValueError("Enter a plain domain.")
    if len(note) < 5 or len(note) > 300:
        raise ValueError("Say why the domain is wrong.")
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with closing(_db()) as db:
        removed = db.execute("DELETE FROM kb_official_sites WHERE domain=? AND action='add'", (d,)).rowcount
        if not removed:
            db.execute("INSERT OR REPLACE INTO kb_official_sites VALUES (?,?,?,?,?,?)",
                       (d, "", "block", note, by or "system", now))
        db.commit()
    _changed()
    return {"domain": d, "removed" if removed else "blocked": True}


def unblock(domain: str) -> bool:
    with closing(_db()) as db:
        n = db.execute("DELETE FROM kb_official_sites WHERE domain=? AND action='block'", (clean_domain(domain),)).rowcount
        db.commit()
    _changed()
    return bool(n)
