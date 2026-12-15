"""Help & Support API: a partner's conversations with the support team, and the admins' support inbox
(app/services/support.py).

Partner routes act only on the caller's own conversations (another user's id is "not found"); admin routes need a
signed-in admin, never the shared ADMIN_API_KEY, so every reply, note and change is someone's. Messages and uploads
are rate limited per user."""
import re
from typing import Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.api.deps import admin_user, current_user, require_feature, support_staff
from app.core.config import get_settings
from app.core import permissions
from app.core.ratelimit import _hit
from app.rag import bankers, entities, questionnaire
from app.services import accounts, admin_push, support

# every route needs the support permission: everyone but a Banking Partner under review (staff always)
router = APIRouter(prefix="/api", dependencies=[Depends(require_feature("support"))])


def _call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except support.SupportError as e:
        raise HTTPException(e.code, str(e))


def _limited(user: dict):
    _hit(f"support:{user['id']}", get_settings().support_messages_per_min,
         message="You are sending messages too quickly. Wait a minute and try again.")


class ConversationIn(BaseModel):
    category: str = Field(max_length=40)
    text: str = Field(min_length=1, max_length=support.MAX_TEXT)
    subject: str = Field(default="", max_length=support.MAX_SUBJECT)
    ai_conversation_id: str = Field(default="", max_length=80)       # "Ask support about this answer"
    ai_message_id: str = Field(default="", max_length=80)
    include_case: bool = False                                       # the chat's case details (no personal data)
    include_history: bool = False                                    # the messages before the answer (details hidden)
    doc_session_id: str = Field(default="", max_length=40)           # Document Chat: "Ask support about this answer"
    doc_message_id: Optional[int] = Field(default=None, ge=1)
    doc_file_ids: List[str] = Field(default_factory=list, max_length=support.MAX_DOC_FILES)   # explicit opt-in


class MessageIn(BaseModel):
    text: str = Field(default="", max_length=support.MAX_TEXT)
    attachment_ids: List[str] = Field(default_factory=list, max_length=support.MAX_FILES_PER_MESSAGE)


class PushSubscriptionIn(BaseModel):
    endpoint: str = Field(max_length=1000)
    keys: Dict[str, str] = Field(default_factory=dict)


class PushEndpointIn(BaseModel):
    endpoint: str = Field(max_length=1000)


class AdminMessageIn(MessageIn):
    internal: bool = False                                           # a note only support staff see


class ConversationPatch(BaseModel):
    status: Optional[Literal[tuple(support.STATUSES)]] = None
    priority: Optional[Literal[support.PRIORITIES]] = None
    category: Optional[Literal[tuple(support.CATEGORIES)]] = None
    assigned_admin_id: Optional[int] = None                         # sent as null: unassign


# ------------------------------------------------------------------ partner
CUSTOMER_CARE = "customer_care"


def _contact_products() -> list:
    return [product for product in dict.fromkeys([*questionnaire.product_types(), *entities.PRODUCTS])
            if product != "Other"]


class ContactNumbersIn(BaseModel):
    numbers: Dict[str, str] = Field(max_length=60)


class LoanContactIn(BaseModel):
    question: str = Field(default="", max_length=20000)
    products: List[str] = Field(default_factory=list, max_length=20)
    banker_handoff: bool = False


@router.get("/admin/customer-contacts")
def customer_contact_settings(_=Depends(admin_user)):
    return {"products": _contact_products(), "numbers": support.contact_numbers()}


@router.put("/admin/customer-contacts")
def save_customer_contact_settings(body: ContactNumbersIn, admin=Depends(admin_user)):
    products = _contact_products()
    numbers = {}
    for product, raw in body.numbers.items():
        if product != CUSTOMER_CARE and product not in products:
            raise HTTPException(400, "Unknown loan type.")
        phone = re.sub(r"[ ().-]", "", raw.strip())
        if raw.strip() and not re.fullmatch(r"\+?[0-9]{7,15}", phone):
            raise HTTPException(400, "Enter a valid phone number with 7–15 digits, or leave it blank.")
        numbers[product] = phone
    support.save_contact_numbers(numbers)
    accounts.log(admin["id"], "admin_customer_contact_numbers")
    return customer_contact_settings(admin)


@router.post("/support/loan-contact")
def loan_contact(body: LoanContactIn, user=Depends(current_user)):
    if not permissions.general_style(permissions.effective_type(user)):     # General Users and Banking Partners
        raise HTTPException(403, "General User and Banking Partner accounts only.")
    products = body.products or bankers.contact_products(body.question)
    known = _contact_products()
    products = list(dict.fromkeys(product for product in products if product in known))
    banker_request = body.banker_handoff or bankers.contact_requested(body.question)
    if not products and not banker_request and not re.search(
        r"\b(?:loans?|borrow(?:ing)?|lenders?|emis?)\b|लोन|कर्ज|ऋण", body.question, re.I
    ):
        return None
    product = products[0] if len(products) == 1 else None
    numbers = support.contact_numbers()
    phone = numbers.get(product)
    if not phone and product in ("New Car", "Used Car"):
        phone = numbers.get("Car Loan")
    return {"product": product, "partner_phone": phone, "customer_care": numbers.get(CUSTOMER_CARE)}


@router.get("/support/config")
def config(user=Depends(current_user)):
    s = get_settings()
    return {"categories": support.CATEGORIES, "statuses": support.STATUSES, "max_file_mb": s.support_max_file_mb,
            "file_types": support.file_types(), "max_files_per_message": support.MAX_FILES_PER_MESSAGE}


@router.get("/support/conversations")
def conversations(bucket: str = "all", user=Depends(current_user)):
    return {"conversations": _call(support.list_for_user, user["id"], bucket)}


@router.get("/support/unread")
def unread(user=Depends(current_user)):
    """For the badge: unread replies from support (polled; nothing about their content)."""
    return {"unread": support.unread_for_user(user["id"])}


@router.post("/support/conversations")
def create(body: ConversationIn, user=Depends(current_user)):
    _limited(user)
    _hit(f"support-new:{user['id']}", 5, message="You have started several conversations just now. Wait a minute.")
    conv = _call(support.create, user, body.category, body.text, body.subject, body.ai_conversation_id,
                 body.ai_message_id, body.doc_session_id, body.doc_message_id, body.include_case, body.doc_file_ids,
                 body.include_history)
    about = (f" about chat {body.ai_conversation_id}/{body.ai_message_id}" if body.ai_message_id else
             f" about doc {body.doc_session_id}/{body.doc_message_id}" if body.doc_message_id else "")
    files = f" +{len(body.doc_file_ids)} doc files" if body.doc_file_ids else ""
    accounts.log(user["id"], "support_new", f"{conv['number']} {body.category}{about}{files}"
                                            f"{' (added to open conversation)' if conv['existing'] else ''}")
    return conv


@router.get("/support/links")
def links(conversation_id: str = Query(default="", max_length=80), doc_session_id: str = Query(default="", max_length=40),
          user=Depends(current_user)):
    """For one chat: the caller's support conversations by message id ("Sent to support · SUP-…")."""
    return {"links": _call(support.links, user["id"], conversation_id, doc_session_id)}


@router.get("/support/case-preview")
def case_preview(conversation_id: str = Query(max_length=80), user=Depends(current_user)):
    """The case fields "Include the case details" would share from this chat (personal data never included)."""
    return {"fields": _call(support.case_preview, user["id"], conversation_id)}


@router.get("/support/history-preview")
def history_preview(conversation_id: str = Query(default="", max_length=80), message_id: str = Query(default="", max_length=80),
                    doc_session_id: str = Query(default="", max_length=40), doc_message_id: Optional[int] = Query(default=None, ge=1),
                    user=Depends(current_user)):
    """The earlier messages "Include the earlier messages" would share, as they would be saved."""
    return {"messages": _call(support.history_preview, user["id"], conversation_id, message_id, doc_session_id, doc_message_id)}


@router.get("/support/conversations/{cid}")
def conversation(cid: int, user=Depends(current_user)):
    return _call(support.get_for_user, user["id"], cid)


@router.post("/support/conversations/{cid}/messages")
def send(cid: int, body: MessageIn, user=Depends(current_user)):
    _limited(user)
    return _call(support.send, cid, user, body.text, body.attachment_ids)


@router.post("/support/conversations/{cid}/attachments")
def upload(cid: int, file: UploadFile = File(...), user=Depends(current_user)):
    """A file for the next message: checked and stored now, part of the conversation once a message names it."""
    _limited(user)
    return _call(support.upload, cid, user, file.filename or "", file.file)


@router.post("/support/conversations/{cid}/read")
def read(cid: int, user=Depends(current_user)):
    return _call(support.mark_read, cid, user["id"])


@router.delete("/support/attachments/{aid}")
def discard(aid: str, user=Depends(current_user)):
    """Remove an attached file before the message is sent."""
    return _call(support.discard, aid, user["id"])


@router.get("/support/attachments/{aid}/download")
def download(aid: str, inline: bool = False, user=Depends(current_user)):
    """The file, to its conversation's owner or an admin. Images may be shown inline (the chat preview); everything
    else is always a download, and never interpreted by the browser."""
    path, name, mime = _call(support.file_for, aid, user)
    show = inline and mime.startswith("image/")
    return FileResponse(path, media_type=mime, filename=name, content_disposition_type="inline" if show else "attachment",
                        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff",
                                 "Content-Security-Policy": "default-src 'none'; sandbox"})


# ------------------------------------------------------------------ admin inbox
@router.get("/admin/support/push")
def push_key(user=Depends(support_staff)):
    """The key this browser subscribes to instant alerts with."""
    return {"public_key": _call(admin_push.public_key)}


@router.post("/admin/support/push/subscribe")
def push_subscribe(body: PushSubscriptionIn, user=Depends(support_staff)):
    _call(admin_push.subscribe, user["id"], body.endpoint, body.keys.get("p256dh", ""), body.keys.get("auth", ""))
    return {"ok": True}


@router.post("/admin/support/push/unsubscribe")
def push_unsubscribe(body: PushEndpointIn, user=Depends(support_staff)):
    _call(admin_push.unsubscribe, user["id"], body.endpoint)
    return {"ok": True}


@router.post("/admin/support/push/test")
def push_test(user=Depends(support_staff)):
    _hit(f"support-push-test:{user['id']}", 5, message="Wait a minute before sending another test.")
    return _call(admin_push.test, user["id"])


@router.get("/admin/support/summary")
def admin_summary(user=Depends(support_staff)):
    return {**support.admin_summary(user["id"]), "categories": support.CATEGORIES,
            "statuses": support.ADMIN_STATUS_LABELS, "priorities": support.PRIORITIES, "sources": support.SOURCES}


@router.get("/admin/support/conversations")
def admin_conversations(bucket: str = "all", status: str = "", priority: str = "", category: str = "",
                        assignee: Optional[int] = Query(default=None, description="admin id; 0 = unassigned"),
                        q: str = Query(default="", max_length=200), date_from: str = "", date_to: str = "",
                        sort: str = "recent", offset: int = Query(default=0, ge=0),
                        limit: int = Query(default=50, ge=1, le=200),
                        source: str = Query(default="", description="chat, doc or none"), user=Depends(support_staff)):
    return _call(support.list_for_admin, user["id"], bucket, status, priority, category, assignee, q, date_from,
                 date_to, sort, offset, limit, source)


@router.get("/admin/support/conversations/{cid}")
def admin_conversation(cid: int, user=Depends(support_staff)):
    return _call(support.get_for_admin, user["id"], cid)


@router.post("/admin/support/conversations/{cid}/messages")
def admin_send(cid: int, body: AdminMessageIn, user=Depends(support_staff)):
    m = _call(support.send, cid, user, body.text, body.attachment_ids, as_admin=True, internal=body.internal)
    accounts.log(user["id"], "support_note" if body.internal else "support_reply", support.number(cid))
    return m


@router.post("/admin/support/conversations/{cid}/attachments")
def admin_upload(cid: int, file: UploadFile = File(...), user=Depends(support_staff)):
    return _call(support.upload, cid, user, file.filename or "", file.file, as_admin=True)


@router.patch("/admin/support/conversations/{cid}")
def admin_update(cid: int, body: ConversationPatch, user=Depends(support_staff)):
    return _call(support.update, cid, user, body.model_dump(include=body.model_fields_set))


@router.post("/admin/support/conversations/{cid}/read")
def admin_read(cid: int, user=Depends(support_staff)):
    return _call(support.mark_read, cid, user["id"], as_admin=True)
