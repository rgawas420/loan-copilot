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
    return {"institutions": reg.listing(), "stats": reg.stats(), "options": {
        "types": reg.TYPES, "frequencies": reg.FREQUENCIES, "source_kinds": reg.SOURCE_KINDS,
        "source_classes": reg.SOURCE_CLASSES}}


@router.post("")
def create(body: InstitutionIn, user=Depends(admin_user)):
    out = _call(reg.create, _data(body), _who(user))
    accounts.log(user["id"], "institution_added", out["name"])
    return out


@router.get("/{iid}")
def detail(iid: str, user=Depends(admin_user)):
    return _call(reg.get, iid)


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
