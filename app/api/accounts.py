"""Accounts, private conversations and the admin console API."""
from typing import Any, Dict, Literal, Optional

from fastapi import APIRouter, Cookie, Depends, File, HTTPException, Response, UploadFile
from pydantic import BaseModel, Field

from app.api.deps import SESSION_COOKIE, admin_user, current_user, require_feature
from app.core import permissions
from app.core.config import get_settings
from app.core.ratelimit import auth_rate_limited, rate_limited
from app.services import accounts, attachments, source_policy, usage

router = APIRouter(prefix="/api")
AccountType = Literal["partner", "customer"]       # app/core/permissions.py


class SignUpDetails(BaseModel):
    """What a sign-up asks besides the login (CHANNEL_PARTNER_APPROVAL_PROMPT.md): the mobile on every form, and a
    Channel Partner applicant's details (PARTNER_APPROVAL=on, decision D9; app/services/partner_review.py)."""
    mobile: Optional[str] = Field(default=None, max_length=20)
    pin: Optional[str] = Field(default=None, max_length=10)
    city: Optional[str] = Field(default=None, max_length=80)
    district: Optional[str] = Field(default=None, max_length=80)
    state: Optional[str] = Field(default=None, max_length=60)
    firm_name: Optional[str] = Field(default=None, max_length=120)
    referred_by: Optional[str] = Field(default=None, max_length=120)
    # OTP_AUTH=on (OTP_AUTH.md): the proofs from /api/auth/otp/verify that the email and the mobile were checked
    email_token: Optional[str] = Field(default=None, max_length=100)
    mobile_token: Optional[str] = Field(default=None, max_length=100)


class RegisterIn(SignUpDetails):
    email: str = Field(max_length=200)
    name: str = Field(max_length=80)
    password: str = Field(max_length=200)
    account_type: Optional[AccountType] = None      # chosen at sign-up (partner / customer); None = partner


class LoginIn(BaseModel):
    email: str = Field(max_length=200)
    password: str = Field(max_length=200)


class GoogleIn(SignUpDetails):
    credential: str = Field(min_length=20, max_length=4096)     # the ID token from Google's sign-in button
    account_type: Optional[AccountType] = None      # used only when this sign-in creates the account (so are the
                                                    # mobile and the partner details)


class PasswordIn(BaseModel):
    current: str = Field(max_length=200)
    new: str = Field(max_length=200)


class ConversationIn(BaseModel):
    title: str = Field(default="New chat", max_length=200)
    data: Dict[str, Any] = Field(default_factory=dict)


class ConversationPatch(BaseModel):
    title: Optional[str] = Field(default=None, max_length=200)
    data: Optional[Dict[str, Any]] = None
    pinned: Optional[bool] = None
    archived: Optional[bool] = None


class FeedbackIn(BaseModel):
    conversation_id: str = Field(max_length=64)
    message_id: str = Field(max_length=64)
    rating: Optional[Literal["up", "down"]] = None
    reason: Optional[str] = Field(default=None, max_length=40)       # for a dislike: see app/services/feedback.py
    comment: str = Field(default="", max_length=1000)


class UserPatch(BaseModel):
    role: Optional[str] = None
    account_type: Optional[AccountType] = None
    active: Optional[bool] = None
    password: Optional[str] = Field(default=None, max_length=200)


def _set_session(response: Response, user_id: int):
    s = get_settings()
    response.set_cookie(SESSION_COOKIE, accounts.create_session(user_id), max_age=s.session_days * 86400,
                        httponly=True, samesite="lax", secure=s.app_env == "production", path="/")


# ------------------------------------------------------------------ auth
UPDATE_APP = " Using the 9paisa app? Update it to the latest version."


def _applicant(kind: Optional[str]) -> bool:
    """This sign-up would make a Channel Partner who waits for an admin (PARTNER_APPROVAL=on)."""
    return permissions.partner_approval_on() and (kind or accounts.PARTNER) == accounts.PARTNER


def _partner_details(body: SignUpDetails, required: bool) -> Optional[dict]:
    """A Channel Partner applicant's details, checked (422 when wrong, or missing and required); None when this
    sign-up is not an applicant's or (Google, before the details step) none were sent."""
    from app.services import partner_review
    if not _applicant(getattr(body, "account_type", None)) or (not required and not partner_review.given(body.model_dump())):
        return None
    try:
        return partner_review.clean(body.model_dump())
    except partner_review.DetailsError as e:
        raise HTTPException(422, {"code": e.code, "message": str(e)})


def _check_otp(body: SignUpDetails, email: Optional[str], need_email: bool = True):
    """OTP_AUTH=on: a new account needs proofs that its mobile (and, unless Google proved it, its email) were
    checked with a code. 422 naming what to verify; an older app that sends none is told to update."""
    from app.services import otp_auth
    if not otp_auth.enabled():
        return
    try:
        otp_auth.check_proofs(body.mobile or "", body.mobile_token, email, body.email_token, need_email=need_email)
    except otp_auth.OtpError as e:
        msg = str(e) + (UPDATE_APP if not (body.mobile_token or body.email_token) else "")
        raise HTTPException(422, {"code": e.code, "message": msg})


def _otp_done(user: dict, body: SignUpDetails, email_too: bool = True) -> dict:
    """The account was made: its proofs are spent, and what they proved is marked verified (Google's email is
    verified by Google: public_user counts it)."""
    from app.services import otp_auth
    if otp_auth.enabled():
        otp_auth.use_proofs(body.email_token, body.mobile_token)
        accounts.mark_verified(user["id"], email=email_too and bool(body.email_token), mobile=bool(body.mobile_token))
        return accounts.get_user(user["id"])
    return user


def _keep_details(user: dict, details: Optional[dict]):
    """A Channel Partner applicant's sign-up: their details are kept, the review history starts and the admins are
    alerted. Nothing for anyone else (the first account and listed admin emails are never pending)."""
    if user.get("review_status") == "pending":
        from app.services import partner_review
        if details:
            partner_review.save(user["id"], details)
        partner_review.applied(user)


@router.post("/auth/register", dependencies=[Depends(auth_rate_limited)])
def register(body: RegisterIn, response: Response):
    if not get_settings().allow_registration:
        raise HTTPException(403, "Sign-up is closed. Ask an administrator for an account.")
    if permissions.enabled() and body.account_type is None:
        # CHANNEL_PARTNER_AUDIT.md item 3: with types on, no type used to make a full partner (old app versions and
        # scripts send none). The web form always sends one; an older app is told to update.
        raise HTTPException(422, {"code": "account_type_needed",
                                  "message": "Choose General User or Channel Partner to create your account." + UPDATE_APP})
    if not (body.mobile or "").strip():               # both forms ask for it; an older app does not send it
        raise HTTPException(422, {"code": "mobile_needed", "message": "Enter your mobile number." + UPDATE_APP})
    details = _partner_details(body, required=True)
    _check_otp(body, body.email)
    try:
        user = accounts.register(body.email, body.name, body.password, body.account_type, mobile=body.mobile,
                                 self_signup=True)
    except accounts.AccountError as e:
        raise HTTPException(422, str(e))
    user = _otp_done(user, body)
    _keep_details(user, details)
    _set_session(response, user["id"])
    accounts.log(user["id"], "register", f"role={user['role']}, type={user['account_type']}")
    return {"user": user}


@router.post("/auth/login", dependencies=[Depends(auth_rate_limited)])
def login(body: LoginIn, response: Response):
    try:
        user = accounts.authenticate(body.email, body.password)
    except accounts.AccountError as e:
        raise HTTPException(401, str(e))
    _set_session(response, user["id"])
    accounts.log(user["id"], "login")
    return {"user": user}


@router.post("/auth/google", dependencies=[Depends(auth_rate_limited)])
def google_login(body: GoogleIn, response: Response):
    """Sign in (or, when sign-up is open, register) with a Google account: the same users, sessions and roles as
    an email / password login (app/services/google_auth.py)."""
    from app.services import google_auth
    if not google_auth.enabled():
        raise HTTPException(404, "Google sign-in is not set up.")
    details = _partner_details(body, required=False)  # checked now; required only if this makes an account
    try:
        g = google_auth.verify(body.credential)
        if body.mobile and not accounts.google_known(g.sub, g.email):
            _check_otp(body, g.email, need_email=False)   # a new account's mobile (Google proves the email)
        user, created = accounts.google_login(g.sub, g.email, g.name, get_settings().allow_registration,
                                              body.account_type, ask_type=permissions.enabled(),
                                              mobile=body.mobile, ask_mobile=True, partner_details=details is not None)
    except google_auth.GoogleAuthError as e:
        raise HTTPException(401, str(e))
    except accounts.AccountTypeNeeded as e:          # new account, something missing: the screen asks, then resends
        raise HTTPException(409, {"code": e.code, "message": str(e)})
    except accounts.AccountError as e:
        raise HTTPException(403, str(e))
    if created:
        user = _otp_done(user, body, email_too=False)
        _keep_details(user, details)
    _set_session(response, user["id"])
    accounts.log(user["id"], "register" if created else "login", "google" + (f", role={user['role']}, type={user['account_type']}" if created else ""))
    return {"user": user, "created": created}


@router.post("/auth/logout")
def logout(response: Response, um_session: str | None = Cookie(default=None)):
    user = accounts.session_user(um_session)
    accounts.end_session(um_session)
    from app.services import byok
    byok.forget_session(um_session)                   # keys added for this session only
    response.delete_cookie(SESSION_COOKIE, path="/")
    if user:
        accounts.log(user["id"], "logout")
    return {"ok": True}


def _partner_bits(user: dict) -> dict:
    """Channel Partner approval (stage 4): a General User may apply (partner_apply), and an approved partner's
    approval time keys the one-time "your partner account is active" notice (approved_at)."""
    from app.services import partner_review
    kind = permissions.effective_type(user)
    out = {"partner_apply": permissions.partner_approval_on() and kind == permissions.CUSTOMER
                            and user.get("role") == "user"}
    if kind == permissions.PARTNER and user.get("review_status") == "approved":
        out["approved_at"] = partner_review.approved_at(user["id"])
    return out


@router.get("/auth/me")
def me(user=Depends(current_user)):
    """The account, and what it may use (app/core/permissions.py): the menus and dashboards are drawn from
    "features", never from a list of their own."""
    from app.services import design_skin
    return {"user": user, "allow_registration": get_settings().allow_registration,
            "account_types": permissions.enabled(), "features": permissions.features(user),
            "kind": permissions.effective_type(user),       # partner / customer / banker: the menus' label and home
            **_partner_bits(user),
            "design_skin": design_skin.allowed(user)}       # DESIGN_SKIN: the new look outside New Chat / Doc Chat


@router.get("/auth/config")
def auth_config():
    from app.services import design_skin, otp_auth
    s = get_settings()
    return {"allow_registration": s.allow_registration, "google_client_id": s.google_client_id or None,
            "design_skin": design_skin.for_everyone(),      # DESIGN_SKIN=on: the sign-in page has the new look too
            "account_types": permissions.enabled(),         # sign-up asks partner or customer only when on
            # PARTNER_APPROVAL=on: the Channel Partner form asks the PIN, firm and "referred by", and says it is checked
            "partner_approval": permissions.partner_approval_on(),
            "otp_auth": otp_auth.enabled(),                 # OTP_AUTH=on: sign-up verifies email + mobile; OTP sign-in
            # BANKING_PARTNER=on: screen 1 offers Banking Partner too (app/api/banker.py)
            "banking_partner": permissions.enabled() and permissions.banking_mode() == "on" and s.allow_registration}


@router.post("/auth/password")
def change_password(body: PasswordIn, user=Depends(current_user)):
    try:
        accounts.change_password(user["id"], body.current, body.new)
    except accounts.AccountError as e:
        raise HTTPException(422, str(e))
    accounts.log(user["id"], "password_changed")
    return {"ok": True}


# ------------------------------------------------------------------ conversations (owner only)
def _voice_history_on(user) -> bool:
    """VOICE_V2 stage 5: chats are marked with their voice sessions only when voice v2 is on for this account."""
    from app.services import voice
    return voice.allowed(user) and voice.v2_on()


@router.get("/conversations")
def conversation_list(q: str = "", archived: bool = False, voice: bool = False, user=Depends(current_user)):
    """The caller's chats. With voice history on, each voice chat carries "voice" (sessions, seconds, turns,
    language, loan type, last); voice=true lists only those."""
    convs = accounts.list_conversations(user["id"], q[:200], archived)
    if _voice_history_on(user):
        from app.services import voice_history
        marks = voice_history.summary(user["id"], [c["id"] for c in convs])
        convs = [{**c, "voice": marks.get(c["id"])} for c in convs if not voice or c["id"] in marks]
    return {"conversations": convs}


@router.post("/conversations")
def conversation_create(body: ConversationIn, user=Depends(current_user)):
    try:
        conv = accounts.create_conversation(user["id"], body.title, source_policy.conversation_for(user, body.data))
    except accounts.AccountError as e:
        raise HTTPException(413, str(e))
    accounts.log(user["id"], "conversation_created", conv["id"])
    return conv


@router.get("/conversations/{cid}")
def conversation_get(cid: str, user=Depends(current_user)):
    conv = accounts.get_conversation(user["id"], cid)
    if conv is None:
        raise HTTPException(404, "Conversation not found.")
    return {**conv, "data": source_policy.conversation_for(user, conv["data"])}   # also cleans chats saved earlier


@router.get("/conversations/{cid}/messages/{mid}/pdf", dependencies=[Depends(rate_limited)])
def conversation_answer_pdf(cid: str, mid: str, user=Depends(require_feature("new_chat"))):
    """One New Chat answer as a branded PDF report (app/services/chat_report.py), like Document Chat's: the question
    before it and the answer, from the saved chat (the browser saves first). No AI call; sources per source_policy."""
    from app.services import chat_report
    conv = accounts.get_conversation(user["id"], cid)
    if conv is None:
        raise HTTPException(404, "Conversation not found.")
    try:
        question, msg = chat_report.locate(source_policy.conversation_for(user, conv["data"]).get("messages"), mid)
    except chat_report.NotAnAnswer:
        raise HTTPException(404, "That answer is not in this chat.")
    pdf, name = chat_report.build(question, msg, conv.get("title") or "", user)
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})


@router.get("/conversations/{cid}/cases")
def conversation_cases(cid: str, user=Depends(current_user)):
    """The chat's loan cases (app/services/loan_cases.py): the active one's context chip, and every case's details
    with their history, for the chat's owner only."""
    if not accounts.owns_conversation(user["id"], cid):
        raise HTTPException(404, "Conversation not found.")
    from app.services import loan_cases
    cases = loan_cases.cases(user["id"], cid)
    act = next((c for c in cases if c.active), None)
    return {"active": act.chip(len(cases)) if act else None, "cases": [c.public() for c in cases]}


class CaseToSheetIn(BaseModel):
    case: Dict[str, Any] = Field(default_factory=dict)        # the chat's case sheet as it is now


@router.post("/conversations/{cid}/cases/{case_id}/to-sheet")
def conversation_case_to_sheet(cid: str, case_id: str, body: CaseToSheetIn, user=Depends(current_user)):
    """Copy a loan case's details into the chat's case sheet, through the questionnaire's checks (app/rag/case_sheet.py):
    answers the sheet already has are kept, rejected details are reported. The sheet is then linked to that case."""
    if not accounts.owns_conversation(user["id"], cid):
        raise HTTPException(404, "Conversation not found.")
    from app.rag import case_sheet
    from app.rag.intake import merge_fields
    from app.rag.questionnaire import next_payload, prune_case
    from app.services import loan_cases
    lc = next((c for c in loan_cases.cases(user["id"], cid) if c.id == case_id), None)
    if lc is None:
        raise HTTPException(404, "Case not found.")
    sheet = prune_case(body.case)
    fields, kept = case_sheet.to_sheet(lc, sheet)
    new, filled, rejected = merge_fields(sheet, fields)
    loan_cases.link_sheet(user["id"], cid, case_id, case_sheet.from_sheet(new)[0])
    return {"case": new, "filled": filled, "rejected": rejected, "kept": kept, **next_payload(new)}


@router.get("/conversations/{cid}/cases/{case_id}/checklist")
def conversation_case_checklist(cid: str, case_id: str, user=Depends(require_feature("checklist"))):
    """The 21-point checklist of a loan case typed in the chat (its details read through the questionnaire's checks,
    as "Copy to case sheet" does, without changing the sheet). Owner only; 404 unless LOAN_CHECKLIST=on."""
    from app.core.config import get_settings
    if get_settings().loan_checklist != "on":
        raise HTTPException(404, "The loan checklist is not switched on.")
    if not accounts.owns_conversation(user["id"], cid):
        raise HTTPException(404, "Conversation not found.")
    from app.rag import checklist
    from app.services import loan_cases
    lc = next((c for c in loan_cases.cases(user["id"], cid) if c.id == case_id), None)
    if lc is None:
        raise HTTPException(404, "Case not found.")
    return checklist.view(checklist.sheet_of(lc))


@router.patch("/conversations/{cid}")
def conversation_update(cid: str, body: ConversationPatch, user=Depends(current_user)):
    try:
        conv = accounts.update_conversation(user["id"], cid, body.title, source_policy.conversation_for(user, body.data),
                                            body.pinned, body.archived)
    except accounts.StaleConversation:
        raise HTTPException(409, "This chat changed in another tab. Reload it.")
    except accounts.AccountError as e:
        raise HTTPException(413, str(e))
    if conv is None:
        raise HTTPException(404, "Conversation not found.")
    if body.archived is not None:
        accounts.log(user["id"], "conversation_archived" if body.archived else "conversation_unarchived", cid)
    return conv


@router.delete("/conversations/{cid}")
def conversation_delete(cid: str, user=Depends(current_user)):
    if not accounts.delete_conversation(user["id"], cid):
        raise HTTPException(404, "Conversation not found.")
    accounts.log(user["id"], "conversation_deleted", cid)
    return {"deleted": cid}


@router.post("/feedback")
def feedback(body: FeedbackIn, user=Depends(current_user)):
    """Like / dislike (with a reason) on an AI answer. The rating shown is saved in the chat; this records it with
    the answer and its trace for the admins' review queue, and in the activity log."""
    from app.services import feedback as fb
    conv = accounts.get_conversation(user["id"], body.conversation_id)
    if conv is None:
        raise HTTPException(404, "Conversation not found.")
    try:
        fb.save(user["id"], conv, body.message_id, body.rating, body.reason, body.comment)
    except ValueError as e:
        raise HTTPException(400, str(e))
    from app.services import answer_log
    answer_log.rate(user["id"], body.rating, body.reason, conversation_id=body.conversation_id,
                    message_id=body.message_id)
    accounts.log(user["id"], "feedback", f"{body.rating or 'cleared'}{' ' + body.reason if body.reason else ''} "
                                         f"{body.conversation_id}/{body.message_id}")
    return {"ok": True}


# ------------------------------------------------------------------ chat attachments (owner only)
def _save_attachment(user: dict, token: Optional[str], filename: str, data: bytes) -> dict:
    """Read the file on a worker thread, with the partner's own key in context when they use one (BYOK: their
    provider reads images when it can). A key that cannot be used now means OCR only: never the app's model."""
    from app.rag import metering
    from app.services import byok
    try:
        creds = byok.credentials_for(user, token)
    except byok.ByokError:
        return attachments.save(user["id"], filename, data, use_vision=False)
    if creds is None:
        return attachments.save(user["id"], filename, data)
    with metering.metered(metering.Meter(None, creds)):
        return attachments.save(user["id"], filename, data)


@router.post("/attachments")
async def attachment_upload(file: UploadFile = File(...), user=Depends(require_feature("new_chat")),
                            um_session: str | None = Cookie(default=None)):
    """Read a file attached to a chat message; returns an id to send with the question."""
    from fastapi.concurrency import run_in_threadpool
    used, plan = await run_in_threadpool(usage.attachments_this_period, user["id"])
    if not get_settings().limits_on:              # plan limits switched off: only the server's file size
        plan = {**plan, "max_files_per_month": 0, "max_file_mb": 0}
    if plan["max_files_per_month"] and used >= plan["max_files_per_month"]:
        raise HTTPException(402, {"code": "file_limit", "plan": plan["name"],
                                  "message": f"The {plan['name']} plan allows {plan['max_files_per_month']} attached files "
                                             "per billing period, and you have used them all."})
    max_mb = min(get_settings().attachment_max_mb, plan["max_file_mb"] or get_settings().attachment_max_mb)
    data = await file.read(max_mb * 1024 * 1024 + 1)
    if len(data) > max_mb * 1024 * 1024:
        raise HTTPException(413, f"{file.filename}: larger than {max_mb} MB, the limit on the {plan['name']} plan.")
    try:
        info = await run_in_threadpool(_save_attachment, user, um_session, file.filename or "", data)
    except attachments.AttachmentError as e:
        raise HTTPException(e.code, str(e))
    accounts.log(user["id"], "attachment", info["name"])
    return info


@router.get("/attachments/{aid}/file")
def attachment_file(aid: str, user=Depends(current_user)):
    """The attached image itself, for the chat thumbnail (owner only)."""
    from fastapi.responses import FileResponse
    found = attachments.image_file(user["id"], aid)
    if found is None:
        raise HTTPException(404, "Image not found.")
    path, media = found
    return FileResponse(path, media_type=media, headers={"Cache-Control": "private, max-age=86400",
                                                         "X-Content-Type-Options": "nosniff"})


@router.delete("/attachments/{aid}")
def attachment_delete(aid: str, user=Depends(current_user)):
    if not attachments.delete(user["id"], aid):
        raise HTTPException(404, "Attachment not found.")
    return {"deleted": aid}


# ------------------------------------------------------------------ admin console
@router.get("/admin/stats")
def admin_stats(_=Depends(admin_user)):
    return accounts.stats()


@router.get("/admin/users")
def admin_users(_=Depends(admin_user)):
    return {"users": accounts.list_users()}


@router.post("/admin/users")
def admin_create_user(body: RegisterIn, admin=Depends(admin_user)):
    try:
        user = accounts.register(body.email, body.name, body.password, body.account_type, mobile=body.mobile)
    except accounts.AccountError as e:                # the mobile is optional here (decision D5)
        raise HTTPException(422, str(e))
    accounts.log(admin["id"], "admin_created_user", user["email"])
    return {"user": user}


@router.patch("/admin/users/{user_id}")
def admin_update_user(user_id: int, body: UserPatch, admin=Depends(admin_user)):
    try:
        user = accounts.update_user(user_id, admin["id"], body.role, body.active, body.password, body.account_type)
    except LookupError as e:
        raise HTTPException(404, str(e))
    except accounts.AccountError as e:
        raise HTTPException(422, str(e))
    changes = [f"role={body.role}" if body.role else "", f"type={body.account_type}" if body.account_type else "", f"active={body.active}" if body.active is not None else "",
               "password reset" if body.password else ""]
    accounts.log(admin["id"], "admin_updated_user", f"{user['email']}: {', '.join(c for c in changes if c)}")
    return {"user": user}


@router.delete("/admin/users/{user_id}")
def admin_delete_user(user_id: int, admin=Depends(admin_user)):
    try:
        user = accounts.delete_user(user_id, admin["id"])
    except LookupError as e:
        raise HTTPException(404, str(e))
    except accounts.AccountError as e:
        raise HTTPException(422, str(e))
    accounts.log(admin["id"], "admin_deleted_user", user["email"])
    return {"deleted": user["email"]}


@router.get("/admin/activity")
def admin_activity(limit: int = 100, user_id: Optional[int] = None, _=Depends(admin_user)):
    return {"activity": accounts.recent_activity(max(1, min(limit, 500)), user_id)}
