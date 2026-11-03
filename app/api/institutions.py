"""Admin API for the financial institution registry (app/services/institutions.py). Admins only; every change is
recorded with the admin's email and in the activity log."""
from typing import List, Optional, Union

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.deps import admin_user
from app.services import accounts, institutions as reg

router = APIRouter(prefix="/api/admin/institutions")


def _call(fn, *a):
    try:
        return fn(*a)
    except reg.RegistryError as e:
        raise HTTPException(e.status, str(e))


def _who(user) -> str:
    return user.get("email") or str(user.get("id"))


class InstitutionIn(BaseModel):
    name: Optional[str] = Field(default=None, max_length=80)
    type: Optional[str] = None
    regulatory_category: Optional[str] = Field(default=None, max_length=60)
    country: Optional[str] = Field(default=None, max_length=40)
    aliases: Optional[Union[List[str], str]] = None
    monitoring: Optional[str] = None
    frequency: Optional[str] = None
    notes: Optional[str] = Field(default=None, max_length=500)


class DomainIn(BaseModel):
    domain: str = Field(min_length=3, max_length=253)
    note: str = Field(min_length=5, max_length=300)       # how it was verified / why it is wrong


class SourceIn(BaseModel):
    url: Optional[str] = Field(default=None, max_length=1000)
    kind: Optional[str] = None
    source_class: Optional[str] = None
    product: Optional[str] = Field(default=None, max_length=60)
    frequency: Optional[str] = None
    status: Optional[str] = None
    notes: Optional[str] = Field(default=None, max_length=500)


def _data(body: BaseModel) -> dict:
    return body.model_dump(exclude_none=True)


@router.get("")
def listing(user=Depends(admin_user)):
    from app.services import page_extraction, site_monitor
    return {"institutions": reg.listing(), "stats": reg.stats(),
            "monitor": {**site_monitor.stats(), "budget": page_extraction.budget(),
                        "waiting": len(page_extraction.waiting()), "failing": site_monitor.failing_pages()},
            "options": {
        "types": reg.TYPES, "frequencies": reg.FREQUENCIES, "source_kinds": reg.SOURCE_KINDS,
        "source_classes": reg.SOURCE_CLASSES}}


@router.get("/jobs")
def jobs(institution_id: Optional[str] = None, status: Optional[str] = None, user=Depends(admin_user)):
    """Scan and discovery jobs, newest first (scan history, failures and retries)."""
    from app.services import site_monitor
    return {"jobs": site_monitor.jobs(institution_id, status), "stats": site_monitor.stats()}


@router.get("/sources/{sid}/versions")
def versions(sid: str, user=Depends(admin_user)):
    """A page's scans, newest first: changed / unchanged / errors, with the stored versions."""
    from app.services import official_kb, page_extraction, site_monitor
    read = page_extraction.extractions(sid)
    return {"versions": [{**v, "extraction": read.get(v["id"])} for v in site_monitor.snapshots(sid)],
            "kb": official_kb.status(sid)}


class KbIn(BaseModel):
    snapshot_id: Optional[str] = Field(default=None, max_length=64)


@router.post("/sources/{sid}/kb")
def add_to_kb(sid: str, body: KbIn, user=Depends(admin_user)):
    """Add a stored version of an official page (default: its latest) to the knowledge base, or update the copy
    there. Indexed in the background like any knowledge-base file."""
    from app.services import kb_admin, kb_audit, official_kb
    try:
        r = _call(official_kb.add, sid, body.snapshot_id, _who(user))
    except kb_admin.KBError as e:
        raise HTTPException(getattr(e, "status", 400), str(e))
    kb_audit.record("add", _who(user), r["kb_path"], detail="official page added from Admin > Institutions")
    accounts.log(user["id"], "institution_kb", r["kb_path"][:300])
    return r


@router.post("/sources/{sid}/extract")
def extract(sid: str, user=Depends(admin_user)):
    """Queue reading the page's latest version into pending policy facts (again, e.g. after setting its product).
    Within the monthly monitoring budget; nothing is used until an admin approves the facts."""
    from app.services import site_monitor
    jid = site_monitor.enqueue("extract", _call(_source_institution, sid), sid, _who(user))
    return {"queued": 1 if jid else 0}


@router.get("/versions/{snap_id}/text")
def version_text(snap_id: str, user=Depends(admin_user)):
    """A stored version's text (shown as plain text: page content is untrusted)."""
    from app.services import site_monitor
    return _call(site_monitor.snapshot_text, snap_id)


@router.post("/sources/{sid}/scan")
def scan_source(sid: str, user=Depends(admin_user)):
    """Queue a scan of one page now (run by the background worker)."""
    from app.services import site_monitor
    jid = site_monitor.enqueue("scan", _call(_source_institution, sid), sid, _who(user))
    return {"queued": 1 if jid else 0}


def _source_institution(sid: str) -> str:
    from contextlib import closing
    with closing(accounts._conn()) as c:
        r = c.execute("SELECT institution_id FROM institution_sources WHERE id=?", (sid,)).fetchone()
    if r is None:
        raise reg.RegistryError("Source not found.", 404)
    return r["institution_id"]


@router.post("/candidates/{cid}/add")
def add_candidate(cid: str, body: SourceIn, user=Depends(admin_user)):
    from app.services import site_monitor
    data = {k: v for k, v in _data(body).items() if k != "url"}
    return _call(site_monitor.decide_candidate, cid, True, _who(user), data)


@router.post("/candidates/{cid}/ignore")
def ignore_candidate(cid: str, user=Depends(admin_user)):
    from app.services import site_monitor
    return _call(site_monitor.decide_candidate, cid, False, _who(user))


@router.post("")
def create(body: InstitutionIn, user=Depends(admin_user)):
    out = _call(reg.create, _data(body), _who(user))
    accounts.log(user["id"], "institution_added", out["name"])
    return out


@router.get("/{iid}")
def detail(iid: str, user=Depends(admin_user)):
    from app.services import official_kb
    d = _call(reg.get, iid)
    kb = official_kb.in_kb(iid)
    return {**d, "source_list": [{**s, "kb": kb.get(s["id"])} for s in d.get("source_list", [])]}


@router.put("/{iid}")
def update(iid: str, body: InstitutionIn, user=Depends(admin_user)):
    data = _data(body)
    data.pop("name", None)                                 # the name stays (see institutions.update)
    out = _call(reg.update, iid, data, _who(user))
    accounts.log(user["id"], "institution_updated", out["name"])
    return out


@router.delete("/{iid}")
def delete(iid: str, user=Depends(admin_user)):
    out = _call(reg.delete, iid, _who(user))
    accounts.log(user["id"], "institution_deleted", out["name"])
    return out


@router.post("/{iid}/scan")
def scan(iid: str, user=Depends(admin_user)):
    """Queue a scan of every active page of the institution ("Scan now")."""
    from app.services import site_monitor
    n = _call(site_monitor.scan_institution, iid, _who(user))
    accounts.log(user["id"], "institution_scan", f"{iid}: {n} page(s)")
    return {"queued": n}


@router.post("/{iid}/discover")
def discover(iid: str, user=Depends(admin_user)):
    """Queue a search of the institution's sitemaps and pages for loan pages ("Find pages")."""
    from app.services import site_monitor
    _call(reg.get, iid)
    jid = site_monitor.enqueue("discover", iid, None, _who(user))
    return {"queued": 1 if jid else 0}


@router.get("/{iid}/candidates")
def candidates(iid: str, user=Depends(admin_user)):
    from app.services import site_monitor
    return {"candidates": site_monitor.candidates(iid)}


@router.post("/{iid}/domains")
def add_domain(iid: str, body: DomainIn, user=Depends(admin_user)):
    out = _call(reg.add_domain, iid, body.domain, body.note, _who(user))
    accounts.log(user["id"], "institution_domain_added", f"{out['name']}: {body.domain}")
    return out


@router.post("/{iid}/domains/remove")
def remove_domain(iid: str, body: DomainIn, user=Depends(admin_user)):
    out = _call(reg.remove_domain, iid, body.domain, body.note, _who(user))
    accounts.log(user["id"], "institution_domain_removed", f"{out['name']}: {body.domain}")
    return out


@router.post("/{iid}/sources")
def add_source(iid: str, body: SourceIn, user=Depends(admin_user)):
    if not body.url:
        raise HTTPException(422, "Enter the page's address.")
    out = _call(reg.add_source, iid, _data(body), _who(user))
    accounts.log(user["id"], "institution_source_added", f"{out['name']}: {body.url}")
    return out


@router.put("/sources/{sid}")
def update_source(sid: str, body: SourceIn, user=Depends(admin_user)):
    return _call(reg.update_source, sid, _data(body), _who(user))


@router.delete("/sources/{sid}")
def delete_source(sid: str, user=Depends(admin_user)):
    out = _call(reg.delete_source, sid, _who(user))
    accounts.log(user["id"], "institution_source_removed", out["name"])
    return out
