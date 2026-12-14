"""Leads CRM (app/services/leads.py, LEADS_CRM_PLAN.md): a General User's "Yes, contact me" on their case card.
Admin > Leads (Stage 2) adds the admin routes here."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.deps import current_user
from app.core import ratelimit
from app.services import leads

router = APIRouter()

PER_MINUTE = 5


class ContactIn(BaseModel):
    mobile: str = Field(default="", max_length=40)
    consent: bool = False


@router.get("/api/leads/consent")
def consent_text(user=Depends(current_user)):
    return {"consent": leads.CONSENT_TEXT, "on": leads.enabled()}


@router.get("/api/leads/mine")
def mine(user=Depends(current_user)):
    """The account's own loan requests (reference and consent only): the card after a reload."""
    if not leads.enabled():
        return {"leads": []}
    return {"leads": leads.list_for_user(user["id"])}


@router.post("/api/leads/{lead_id}/contact")
def contact(lead_id: int, body: ContactIn, user=Depends(current_user)):
    if not leads.enabled():
        raise HTTPException(404, "Not available.")
    ratelimit._hit(f"lead-contact:{user['id']}", PER_MINUTE, message="Too many tries. Wait a minute and try again.")
    try:
        return leads.contact_me(lead_id, user, body.mobile, body.consent)
    except leads.NotFound as e:
        raise HTTPException(404, str(e))
    except leads.LeadError as e:
        raise HTTPException(400, str(e))
