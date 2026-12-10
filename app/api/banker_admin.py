"""Admin > Banking Partners (BANKING_PARTNER_PROMPT.md stage 4): the review queue and the decisions.

    GET  /api/admin/bankers?status=           the queue (pending first), contacts masked, with counts
    GET  /api/admin/bankers/{app_id}          one application: details, history, duplicates, work email domain
    GET  /api/admin/bankers/{app_id}/file     the policy file (admins only; each opening is in the activity log)
    POST /api/admin/bankers/{app_id}/decision approve / reject (reason) / ask for changes (message): admins only
    POST /api/admin/bankers/{app_id}/kb       add the approved banker's policy to the Knowledge Base: admins only

Support Managers may look (decision 7), with the contacts masked and without the file; only admins decide. Every
route 404s while BANKING_PARTNER is off.
"""
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.api.deps import admin_user, support_staff
from app.core import permissions
from app.services import accounts
from app.services import banker_applications as ba
from app.services.db import read

router = APIRouter(prefix="/api/admin/bankers")


class DecisionIn(BaseModel):
    status: Literal["approved", "rejected", "changes_requested"]
    note: str = Field(default="", max_length=2000)


class KbIn(BaseModel):
    folder: str = Field(default="", max_length=200)


def _on():
    if not (permissions.enabled() and permissions.banking_mode() != "off"):
        raise HTTPException(404, "Not found.")


def _err(e: ba.ApplicationError):
    return HTTPException(e.status, {"code": e.code, "message": str(e)})


def _row(app_id: str):
    with read() as c:
        try:
            return ba._row(c, app_id)
        except ba.ApplicationError as e:
            raise _err(e)


@router.get("")
def queue(status: Optional[str] = "pending", staff=Depends(support_staff)):
    _on()
    if status and status not in ba.STATUSES:
        raise HTTPException(422, "Unknown status.")
    return {"applications": ba.queue(status or None), "counts": ba.counts(), "mode": permissions.banking_mode(),
            "can_decide": staff["role"] == "admin"}


@router.get("/{app_id}")
def detail(app_id: str, staff=Depends(support_staff)):
    _on()
    r = _row(app_id)
    if r["status"] == "draft":                       # a draft is the applicant's own until submitted
        raise HTTPException(404, "Application not found.")
    admin = staff["role"] == "admin"
    return {"application": ba.view(r, as_admin=True) if admin else ba.masked_view(r), "history": ba.history(app_id),
            "duplicates": ba.duplicates(app_id), "work_email": ba.work_email_check(r) if admin else None,
            "can_decide": admin}


@router.get("/{app_id}/file")
def file(app_id: str, admin=Depends(admin_user)):
    _on()
    r = _row(app_id)
    f = ba.file_path(app_id) if r["status"] != "draft" else None
    if not f:
        raise HTTPException(404, "No file.")
    accounts.log(admin["id"], "banker_policy_opened", f"application={app_id}")
    path, name, mime = f
    return FileResponse(path, media_type=mime, filename=name, headers={"Cache-Control": "no-store",
                                                                        "X-Content-Type-Options": "nosniff"})


@router.post("/{app_id}/decision")
def decision(app_id: str, body: DecisionIn, admin=Depends(admin_user)):
    _on()
    try:
        return ba.decide(app_id, body.status, admin, body.note)
    except ba.ApplicationError as e:
        raise _err(e)


@router.post("/{app_id}/kb")
def to_kb(app_id: str, body: KbIn, admin=Depends(admin_user)):
    _on()
    try:
        return ba.add_to_kb(app_id, admin, body.folder)
    except ba.ApplicationError as e:
        raise _err(e)


# ------------------------------------------------------------------ policy updates from approved bankers (stage 5)
updates_router = APIRouter(prefix="/api/admin/banker-updates")


class UpdateDecisionIn(BaseModel):
    status: Literal["approved", "rejected"]
    note: str = Field(default="", max_length=2000)


@updates_router.get("")
def updates(status: Optional[str] = "pending", staff=Depends(support_staff)):
    """Newer policies waiting for an admin (Support Managers may look, decision 7)."""
    from app.services import banker_portal as bp
    _on()
    if status and status not in bp.UPDATE_STATUSES:
        raise HTTPException(422, "Unknown status.")
    return {"updates": bp.queue(status or None), "counts": bp.counts(), "can_decide": staff["role"] == "admin"}


@updates_router.get("/{uid}/file")
def update_file(uid: str, admin=Depends(admin_user)):
    from app.services import banker_portal as bp
    _on()
    try:
        f = bp.update_file(uid)
    except ba.ApplicationError as e:
        raise _err(e)
    if not f:
        raise HTTPException(404, "No file.")
    accounts.log(admin["id"], "banker_policy_opened", f"update={uid}")
    path, name, mime = f
    return FileResponse(path, media_type=mime, filename=name, headers={"Cache-Control": "no-store",
                                                                        "X-Content-Type-Options": "nosniff"})


@updates_router.post("/{uid}/decision")
def update_decision(uid: str, body: UpdateDecisionIn, admin=Depends(admin_user)):
    from app.services import banker_portal as bp
    _on()
    try:
        return bp.decide(uid, body.status, admin, body.note)
    except ba.ApplicationError as e:
        raise _err(e)


@updates_router.post("/{uid}/kb")
def update_to_kb(uid: str, body: KbIn, admin=Depends(admin_user)):
    from app.services import banker_portal as bp
    _on()
    try:
        return bp.add_to_kb(uid, admin, body.folder)
    except ba.ApplicationError as e:
        raise _err(e)
