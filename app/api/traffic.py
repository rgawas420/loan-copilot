"""Admin > Traffic (app/services/traffic.py, TRAFFIC.md): the page-view beacon every page sends, and the admin
reports: totals, daily visitors, pages, sources, devices, the signed-in accounts that visited, one account's visits,
and the Google Analytics measurement ID."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from app.api.deps import admin_user, optional_user
from app.services import traffic

router = APIRouter()


class HitIn(BaseModel):
    path: str = Field(min_length=1, max_length=400)
    referrer: str = Field(default="", max_length=1000)
    utm_source: str = Field(default="", max_length=200)
    utm_campaign: str = Field(default="", max_length=200)
    tz: str = Field(default="", max_length=80)
    lang: str = Field(default="", max_length=40)
    width: Optional[int] = Field(default=None, ge=0, le=20000)


class SettingsIn(BaseModel):
    ga_id: str = Field(default="", max_length=2000)                # an ID, or a pasted snippet holding one


@router.post("/api/traffic/hit")
def hit(body: HitIn, request: Request, user=Depends(optional_user)):
    """Count one page view. Always answers with the Google Analytics ID (empty while none is saved), which the page
    loads only after the visitor accepts cookies."""
    try:
        traffic.record(path=body.path, referrer=body.referrer, utm_source=body.utm_source, utm_campaign=body.utm_campaign,
                       tz=body.tz, lang=body.lang, width=body.width, user_agent=request.headers.get("user-agent", ""),
                       ip=request.client.host if request.client else "", host=request.headers.get("host", ""), user=user)
    except Exception:          # counting must never break a page
        pass
    return {"ga": traffic.settings()["ga_id"]}


@router.get("/api/admin/traffic/summary")
def summary(days: int = 30, admins: bool = False, _=Depends(admin_user)):
    return traffic.summary(days, admins)


@router.get("/api/admin/traffic/accounts")
def accounts(days: int = 30, admins: bool = False, _=Depends(admin_user)):
    return {"accounts": traffic.accounts(days, admins)}


@router.get("/api/admin/traffic/accounts/{user_id}")
def account(user_id: int, _=Depends(admin_user)):
    try:
        return traffic.account_visits(user_id)
    except traffic.TrafficError as e:
        raise HTTPException(404, str(e))


@router.get("/api/admin/traffic/settings")
def get_settings_(_=Depends(admin_user)):
    return {**traffic.settings(), "enabled": traffic.enabled()}


@router.put("/api/admin/traffic/settings")
def put_settings(body: SettingsIn, admin=Depends(admin_user)):
    try:
        return {**traffic.save_settings(body.model_dump(), admin["id"]), "enabled": traffic.enabled()}
    except traffic.TrafficError as e:
        raise HTTPException(400, str(e))
