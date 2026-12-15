"""Loan Health enquiries (app/services/enquiries.py): the public "Talk to a loan expert" form, the visitor's private
status link, and Admin > Enquiries (list, follow-up, notes, replies)."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from app.api.deps import admin_user, optional_user
from app.core import ratelimit
from app.services import admin_push, enquiries

router = APIRouter()

PER_MINUTE, PER_DAY = 3, 10              # per client IP: a person rarely sends more than one or two


class EnquiryIn(BaseModel):
    name: str = Field(default="", max_length=200)
    email: str = Field(default="", max_length=200)
    mobile: str = Field(default="", max_length=40)
    topic: str = Field(default="", max_length=40)
    message: str = Field(default="", max_length=4000)
    company: str = Field(default="", max_length=200)
    page: str = Field(default="", max_length=400)
    consent: bool = False
    client_name: str = Field(default="", max_length=200)      # Channel Partners: the client asked about
    loan_amount: str = Field(default="", max_length=20)
    website: str = Field(default="", max_length=200)          # hidden field: only bots fill it


class UpdateIn(BaseModel):
    status: Optional[str] = None
    follow_up: Optional[str] = Field(default="-", max_length=20)


class TextIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    send_email: bool = True
    send_whatsapp: bool = True


@router.get("/api/enquiries/topics")
def topics():
    return {"topics": [{"key": k, "label": v} for k, v in enquiries.TOPICS.items()], "consent": enquiries.CONSENT_TEXT}


@router.get("/api/enquiries/me")
def me(user=Depends(optional_user)):
    """Which form to show: a signed-in Channel Partner's (replies in Help & Support) or the general one, with the
    signed-in account's name and email to fill in."""
    kind = enquiries.kind_of(user)
    return {"kind": kind, "name": (user or {}).get("name") or "", "email": (user or {}).get("email") or ""}


@router.post("/api/enquiries")
def create(body: EnquiryIn, request: Request, user=Depends(optional_user)):
    ip = request.client.host if request.client else "unknown"
    ratelimit._hit(f"enquiry:{ip}", PER_MINUTE, message="Too many enquiries. Wait a minute and try again.")
    ratelimit._hit(f"enquiry-day:{ip}", PER_DAY, window=86400,
                   message="You have sent several enquiries today. Our team will contact you soon.")
    if body.website:                                           # a bot: answer as if saved, keep nothing
        return {"ref": "EQ-0000", "token": ""}
    try:
        saved = enquiries.create(body.model_dump(), user)
    except enquiries.EnquiryError as e:
        raise HTTPException(400, str(e))
    who = "Channel Partner enquiry" if saved["kind"] == "partner" else "New Credit Health enquiry"
    admin_push.notify(who, f"{saved['ref']}: {saved['topic']}", "/copilot#/admin/enquiries",
                      f"enq-{saved['id']}")
    return {"ref": saved["ref"], "token": saved["token"], "kind": saved["kind"]}


@router.get("/api/enquiries/{token}")
def view(token: str):
    try:
        return enquiries.public_view(token)
    except enquiries.NotFound as e:
        raise HTTPException(404, str(e))


@router.get("/api/admin/enquiries")
def admin_list(status: str = "open", q: str = "", kind: str = "", _=Depends(admin_user)):
    return {"enquiries": enquiries.list_(status, q, kind=kind), "counts": enquiries.counts(),
            "statuses": list(enquiries.STATUSES), "topics": enquiries.TOPICS}


def _call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except enquiries.NotFound as e:
        raise HTTPException(404, str(e))
    except enquiries.EnquiryError as e:
        raise HTTPException(400, str(e))


@router.get("/api/admin/enquiries/{enquiry_id}")
def admin_get(enquiry_id: int, _=Depends(admin_user)):
    return _call(enquiries.get, enquiry_id)


@router.patch("/api/admin/enquiries/{enquiry_id}")
def admin_update(enquiry_id: int, body: UpdateIn, admin=Depends(admin_user)):
    return _call(enquiries.update, enquiry_id, admin, status=body.status, follow_up=body.follow_up)


@router.post("/api/admin/enquiries/{enquiry_id}/notes")
def admin_note(enquiry_id: int, body: TextIn, admin=Depends(admin_user)):
    return _call(enquiries.add_note, enquiry_id, admin, body.text)


@router.post("/api/admin/enquiries/{enquiry_id}/replies")
def admin_reply(enquiry_id: int, body: TextIn, admin=Depends(admin_user)):
    return _call(enquiries.reply, enquiry_id, admin, body.text, body.send_email, body.send_whatsapp)
