"""The Channel Partner applicant's own routes (CHANNEL_PARTNER_APPROVAL_PROMPT.md stage 4), and the account's mobile.

    GET  /api/partner/application          the applicant's status page (feature partner_application: applicants only)
    PUT  /api/partner/application          correct the details while waiting, after changes were asked, or to reapply
    POST /api/partner/application/submit   send it again (after changes were asked, or 30 days after a rejection)
    POST /api/partner/apply                a General User applies to be a Channel Partner (PARTNER_APPROVAL=on)
    PUT  /api/account/mobile               any account sets its own mobile (decision D5: older accounts have none)
"""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.deps import current_user, require_feature
from app.core.ratelimit import rate_limited
from app.services import accounts
from app.services import partner_review as pr

router = APIRouter(prefix="/api")


class DetailsIn(BaseModel):
    mobile: Optional[str] = Field(default=None, max_length=20)
    pin: Optional[str] = Field(default=None, max_length=10)
    city: Optional[str] = Field(default=None, max_length=80)
    district: Optional[str] = Field(default=None, max_length=80)
    state: Optional[str] = Field(default=None, max_length=60)
    firm_name: Optional[str] = Field(default=None, max_length=120)
    referred_by: Optional[str] = Field(default=None, max_length=120)


class MobileIn(BaseModel):
    mobile: str = Field(max_length=20)


def _run(fn):
    try:
        return fn()
    except pr.ReviewError as e:
        raise HTTPException(e.status, {"code": e.code, "message": str(e)})
    except pr.DetailsError as e:
        raise HTTPException(422, {"code": e.code, "message": str(e)})


@router.get("/partner/application")
def application(user=Depends(require_feature("partner_application"))):
    return _run(lambda: pr.application_view(user["id"]))


@router.put("/partner/application", dependencies=[Depends(rate_limited)])
def update(body: DetailsIn, user=Depends(require_feature("partner_application"))):
    return _run(lambda: pr.update_details(user["id"], body.model_dump()))


@router.post("/partner/application/submit", dependencies=[Depends(rate_limited)])
def submit(user=Depends(require_feature("partner_application"))):
    return _run(lambda: pr.resubmit(user["id"]))


@router.post("/partner/apply", dependencies=[Depends(rate_limited)])
def apply(body: DetailsIn, user=Depends(current_user)):
    return _run(lambda: pr.apply(user, body.model_dump()))


@router.put("/account/mobile", dependencies=[Depends(rate_limited)])
def set_mobile(body: MobileIn, user=Depends(current_user)):
    if not body.mobile.strip():                       # never clears a mobile on record
        raise HTTPException(422, "Enter your 10-digit mobile number.")
    try:
        u = accounts.set_mobile(user["id"], body.mobile)
    except accounts.AccountError as e:
        raise HTTPException(422, str(e))
    accounts.log(user["id"], "mobile_set", "")
    return {"user": u}
