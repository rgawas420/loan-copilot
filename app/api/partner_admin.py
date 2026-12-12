"""Admin > Customers > Channel Partners (CHANNEL_PARTNER_APPROVAL_PROMPT.md stage 3): the applicants and decisions.

    GET  /api/admin/partners?status=&q=          the queue (pending first, longest wait at the top), contacts masked
    GET  /api/admin/partners/{user_id}           one applicant: details, history, duplicate hints
    POST /api/admin/partners/{user_id}/decision  approve / ask for changes (message) / reject (reason): admins only
    POST /api/admin/partners/{user_id}/active    deactivate or reactivate the account: admins only

Support Managers may look, with the contacts masked, and never decide (decision D7). The routes work whatever
PARTNER_APPROVAL says: applicants already waiting stay restricted until an admin decides (decision D13).
"""
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.deps import admin_user, support_staff
from app.core import permissions
from app.services import partner_review as pr

router = APIRouter(prefix="/api/admin/partners")


class DecisionIn(BaseModel):
    status: Literal["approved", "changes_requested", "rejected"]
    note: str = Field(default="", max_length=2000)


class ActiveIn(BaseModel):
    active: bool
    note: str = Field(default="", max_length=2000)


def _err(e: pr.ReviewError):
    return HTTPException(e.status, {"code": e.code, "message": str(e)})


@router.get("")
def queue(status: Optional[str] = "pending", q: str = "", staff=Depends(support_staff)):
    if status and status not in pr.STATUSES:
        raise HTTPException(422, "Unknown status.")
    return {"applications": pr.queue(status or None, q), "counts": pr.counts(),
            "approval_on": permissions.partner_approval_on(), "can_decide": staff["role"] == "admin"}


@router.get("/{user_id}")
def detail(user_id: int, staff=Depends(support_staff)):
    admin = staff["role"] == "admin"
    try:
        out = pr.detail(user_id, as_admin=admin)
    except pr.ReviewError as e:
        raise _err(e)
    return {**out, "can_decide": admin}


@router.post("/{user_id}/decision")
def decision(user_id: int, body: DecisionIn, admin=Depends(admin_user)):
    try:
        return pr.decide(user_id, body.status, admin, body.note)
    except pr.ReviewError as e:
        raise _err(e)


@router.post("/{user_id}/active")
def active(user_id: int, body: ActiveIn, admin=Depends(admin_user)):
    try:
        return pr.set_active(user_id, body.active, admin, body.note)
    except pr.ReviewError as e:
        raise _err(e)
