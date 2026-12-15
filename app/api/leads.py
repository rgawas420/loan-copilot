"""Leads CRM (app/services/leads.py, LEADS_CRM_PLAN.md): a General User's "Yes, contact me" on their case card, and
Admin > Leads (list, lead page, stage, follow-up, notes, calls, messages). Admin routes answer 404 while LEADS_CRM is
off. Admins always; Support Managers with LEADS_CRM=on, and then only their own and unassigned leads (another's lead
answers 404)."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Response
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
    """The account's own loan requests ("My loan requests"): a simple stage, each case and the lenders' simple
    status. Never the owner, notes, call log or lost reason."""
    if not leads.enabled():
        return {"leads": [], "on": False}
    return {"leads": leads.for_user(user["id"]), "on": True}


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


# ------------------------------------------------------------------ Admin > Leads
class UpdateIn(BaseModel):
    stage: Optional[str] = Field(default=None, max_length=20)
    lost_reason: Optional[str] = Field(default=None, max_length=30)
    follow_up: Optional[str] = Field(default="-", max_length=20)
    hot: Optional[bool] = None


class NoteIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


class CallIn(BaseModel):
    outcome: str = Field(max_length=30)
    note: str = Field(default="", max_length=4000)


class ReplyIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    send_email: bool = True
    send_whatsapp: bool = True


def _on():
    if not leads.enabled():
        raise HTTPException(404, "Leads are switched off (LEADS_CRM).")


def lead_staff(user=Depends(current_user)):
    """Who works leads: admins; Support Managers with LEADS_CRM=on. Anyone else: 403, whatever the switch;
    the team: 404 while the switch is off."""
    if user.get("role") not in leads.STAFF_ROLES:
        raise HTTPException(403, "Leads are for the 9paisa team only.")
    _on()
    if not leads.can_use(user):
        raise HTTPException(403, "Leads are for the 9paisa team only.")
    return user


def _call(fn, *args, **kwargs):
    _on()
    try:
        return fn(*args, **kwargs)
    except leads.NotFound as e:
        raise HTTPException(404, str(e))
    except leads.LeadError as e:
        raise HTTPException(400, str(e))


@router.get("/api/admin/leads")
def admin_list(view: str = "open", q: str = "", stage: str = "", source: str = "", loan_type: str = "",
               owner: str = "", admin=Depends(lead_staff)):
    out = leads.list_(view, q, stage, source, loan_type, viewer=admin, owner=owner)
    is_admin = admin.get("role") == "admin"
    return {**out, "counts": leads.counts(admin), "stages": list(leads.STAGES), "sources": leads.SOURCES,
            "lost_reasons": leads.LOST_REASONS, "call_outcomes": leads.CALL_OUTCOMES, "mode": leads.mode(),
            "me": {"id": admin["id"], "admin": is_admin},
            "staff": leads.staff() if is_admin else [{"id": admin["id"], "name": admin.get("name") or admin.get("email"),
                                                     "role": admin.get("role")}]}


@router.get("/api/admin/leads/report")
def admin_report(period: str = "90", admin=Depends(lead_staff)):
    """Reports over the leads the viewer may see (a Support Manager: their own and unassigned)."""
    return leads.report(admin, period)


@router.get("/api/admin/leads/export.csv")
def admin_export(view: str = "all", q: str = "", stage: str = "", source: str = "", loan_type: str = "",
                 owner: str = "", admin=Depends(lead_staff)):
    """Admins only: the list with these filters as CSV. Each exported lead's history records the export."""
    if admin.get("role") != "admin":
        raise HTTPException(403, "Only an admin can export leads.")
    body = leads.export_csv(admin, view, q, stage, source, loan_type, owner)
    name = f"9paisa-leads-{leads.date.today().isoformat()}.csv"
    return Response("﻿" + body, media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})


@router.get("/api/admin/leads/{lead_id}")
def admin_get(lead_id: int, admin=Depends(lead_staff)):
    _call(leads.check_access, lead_id, admin)
    return _call(leads._admin_get, lead_id)


@router.patch("/api/admin/leads/{lead_id}")
def admin_update(lead_id: int, body: UpdateIn, admin=Depends(lead_staff)):
    _call(leads.check_access, lead_id, admin)
    return _call(leads.update, lead_id, admin, stage=body.stage, lost_reason=body.lost_reason,
                 follow_up=body.follow_up, hot=body.hot)


@router.post("/api/admin/leads/{lead_id}/notes")
def admin_note(lead_id: int, body: NoteIn, admin=Depends(lead_staff)):
    _call(leads.check_access, lead_id, admin)
    return _call(leads.add_note, lead_id, admin, body.text)


@router.post("/api/admin/leads/{lead_id}/calls")
def admin_call(lead_id: int, body: CallIn, admin=Depends(lead_staff)):
    _call(leads.check_access, lead_id, admin)
    return _call(leads.log_call, lead_id, admin, body.outcome, body.note)


@router.post("/api/admin/leads/{lead_id}/replies")
def admin_reply(lead_id: int, body: ReplyIn, admin=Depends(lead_staff)):
    _call(leads.check_access, lead_id, admin)
    return _call(leads.reply, lead_id, admin, body.text, body.send_email, body.send_whatsapp)


# ------------------------------------------------------------------ lender log and documents (Stage 3)
class LenderIn(BaseModel):
    lender: str = Field(min_length=1, max_length=120)
    login_date: Optional[str] = Field(default=None, max_length=20)
    note: str = Field(default="", max_length=400)


class LenderUpdateIn(BaseModel):
    status: Optional[str] = Field(default=None, max_length=20)
    amount: Optional[int] = None
    login_date: Optional[str] = Field(default="-", max_length=20)
    note: Optional[str] = Field(default=None, max_length=400)


class DocumentIn(BaseModel):
    item: str = Field(min_length=1, max_length=400)
    received: bool = True


@router.post("/api/admin/leads/{lead_id}/lenders")
def admin_add_lender(lead_id: int, body: LenderIn, admin=Depends(lead_staff)):
    _call(leads.check_access, lead_id, admin)
    return _call(leads.add_lender, lead_id, admin, body.lender, body.login_date, body.note)


@router.patch("/api/admin/leads/{lead_id}/lenders/{row_id}")
def admin_update_lender(lead_id: int, row_id: int, body: LenderUpdateIn, admin=Depends(lead_staff)):
    _call(leads.check_access, lead_id, admin)
    return _call(leads.update_lender, lead_id, row_id, admin, status=body.status, amount=body.amount,
                 login_date=body.login_date, note=body.note)


@router.delete("/api/admin/leads/{lead_id}/lenders/{row_id}")
def admin_remove_lender(lead_id: int, row_id: int, admin=Depends(lead_staff)):
    _call(leads.check_access, lead_id, admin)
    return _call(leads.remove_lender, lead_id, row_id, admin)


@router.put("/api/admin/leads/{lead_id}/documents")
def admin_tick_document(lead_id: int, body: DocumentIn, admin=Depends(lead_staff)):
    _call(leads.check_access, lead_id, admin)
    return _call(leads.tick_document, lead_id, admin, body.item, body.received)


# ------------------------------------------------------------------ assignment (Stage 4)
class AssignIn(BaseModel):
    owner_id: Optional[int] = None


@router.put("/api/admin/leads/{lead_id}/owner")
def admin_assign(lead_id: int, body: AssignIn, admin=Depends(lead_staff)):
    return _call(leads.assign, lead_id, admin, body.owner_id)
