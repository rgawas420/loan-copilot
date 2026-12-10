"""Banking Partner registration (BANKING_PARTNER_PROMPT.md stage 3): screens 2 to 7 of the design.

Who reaches what:
    BANKING_PARTNER=off (or ACCOUNT_TYPES off)  every route 404s
    admin   admins can try the wizard (signed in); nobody else
    on      anyone may register while sign-up is open (ALLOW_REGISTRATION)
A draft belongs to whoever holds its draft cookie (httpOnly, path /api/banker; only its hash is stored): nothing about
the draft is ever in the URL. After submitting, the application belongs to the banker's account: a pending banker
signs in and sees its status; one sent back for changes edits it here and submits again.

Every field is checked here (app/services/banker_applications.py); the screens only mirror the checks. Personal
details never reach the logs or a model.
"""
from typing import List, Literal, Optional

from fastapi import APIRouter, Cookie, Depends, File, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.api.deps import optional_user
from app.core import permissions
from app.core.config import get_settings
from app.core.ratelimit import _ip, auth_rate_limited, rate_limited
from app.services import accounts, notify
from app.services import banker_applications as ba

router = APIRouter(prefix="/api/banker")
DRAFT_COOKIE = "um_ba_draft"


class StartIn(BaseModel):
    credential: Optional[str] = Field(default=None, min_length=20, max_length=4096)     # Google's ID token


class ContactsIn(BaseModel):
    full_name: str = Field(max_length=120)
    mobile: str = Field(max_length=20)
    personal_email: str = Field(max_length=254)
    work_email: str = Field(default="", max_length=254)
    password: Optional[str] = Field(default=None, max_length=200)


class CodeIn(BaseModel):
    channel: Literal["sms", "email"]


class VerifyIn(BaseModel):
    channel: Literal["sms", "email"]
    code: str = Field(max_length=12)


class ProfessionalIn(BaseModel):
    lender: str = Field(max_length=120)
    lender_other: str = Field(default="", max_length=120)
    designation: str = Field(max_length=80)
    designation_other: str = Field(default="", max_length=120)
    loan_category: str = Field(max_length=80)
    branch_pin: str = Field(default="", max_length=10)
    state: str = Field(max_length=80)
    district: str = Field(default="", max_length=80)
    city: str = Field(max_length=80)
    branch: str = Field(max_length=160)


class ProductsIn(BaseModel):
    products: List[str] = Field(max_length=40)
    benefits: str = Field(default="", max_length=ba.MAX_BENEFITS + 100)


class SubmitIn(BaseModel):
    authorised: bool = False


def _err(e: ba.ApplicationError):
    return HTTPException(e.status, {"code": e.code, "message": str(e)})


def _on() -> bool:
    return permissions.enabled() and permissions.banking_mode() != "off"


def _is_banker(user) -> bool:
    return bool(user) and user.get("account_type") == accounts.BANKER


def _can_start(user) -> bool:
    """Whether this caller may begin a new registration."""
    if not _on() or _is_banker(user):
        return False
    if permissions.banking_mode() == "admin":
        return bool(user) and user.get("role") == "admin"
    return get_settings().allow_registration


def _app_id(user, draft: Optional[str]) -> Optional[str]:
    """The application this caller may see: a banker's own, else the draft whose cookie they hold."""
    if not _on():
        return None
    if _is_banker(user):
        return ba.own_id(user["id"]) if permissions.allowed(user, "application_status") else None
    r = ba.by_draft_token(draft) if draft else None
    return r["id"] if r and r["status"] == "draft" else None


def _need(user, draft) -> str:
    if not _on():
        raise HTTPException(404, "Not found.")
    app_id = _app_id(user, draft)
    if not app_id:
        raise HTTPException(404, {"code": "no_application", "message": "Start your registration first."})
    return app_id


def _set_draft(response: Response, token: str):
    s = get_settings()
    response.set_cookie(DRAFT_COOKIE, token, max_age=max(1, s.banker_retention_days) * 86400, httponly=True,
                        samesite="lax", secure=s.app_env == "production", path="/api/banker")


def _out(view: dict) -> dict:
    view = dict(view)
    view["missing"] = {str(k): v for k, v in (view.get("missing") or {}).items()}
    return {"application": view}


# ------------------------------------------------------------------ config and the application
@router.get("/config")
def config(user=Depends(optional_user), um_ba_draft: Optional[str] = Cookie(default=None)):
    if not _on():
        raise HTTPException(404, "Not found.")
    can_start, has = _can_start(user), bool(_app_id(user, um_ba_draft))
    out = {"mode": permissions.banking_mode(), "can_start": can_start, "has_application": has}
    if can_start or has:
        from app.services import google_auth, verification
        out.update(options=ba.options(), notify=notify.ready(),
                   google_client_id=get_settings().google_client_id if google_auth.enabled() else None,
                   code_minutes=verification.CODE_TTL_S // 60)
    return out


@router.get("/application")
def application(user=Depends(optional_user), um_ba_draft: Optional[str] = Cookie(default=None)):
    app_id = _need(user, um_ba_draft)
    return _out(ba.get(app_id, as_admin=False))


@router.post("/start", dependencies=[Depends(auth_rate_limited)])
def start(body: StartIn, response: Response, user=Depends(optional_user),
          um_ba_draft: Optional[str] = Cookie(default=None)):
    """Screen 1 → 2: a new draft, or the one this browser already has. With a Google token (decision 2) the account
    will sign in with Google and the Google email needs no code."""
    if not _can_start(user):
        raise HTTPException(404 if not _on() else 403, {"code": "not_available",
                                                       "message": "Banking Partner registration is not open."})
    google = None
    if body.credential:
        from app.services import google_auth
        if not google_auth.enabled():
            raise HTTPException(404, "Google sign-in is not set up.")
        try:
            g = google_auth.verify(body.credential)
        except google_auth.GoogleAuthError as e:
            raise HTTPException(401, str(e))
        if accounts.email_exists(g.email) or accounts.google_sub_exists(g.sub):
            raise HTTPException(409, {"code": "already_registered",
                                      "message": "This Google account already has an account here. Sign in instead."})
        google = {"sub": g.sub, "email": g.email, "name": g.name}
    else:
        r = ba.by_draft_token(um_ba_draft) if um_ba_draft else None
        if r and r["status"] == "draft":
            return _out(ba.get(r["id"], as_admin=False))                # carry on where they left off
    app_id, token = ba.new_draft(google)
    _set_draft(response, token)
    return _out(ba.get(app_id, as_admin=False))


@router.post("/discard")
def discard(response: Response, user=Depends(optional_user), um_ba_draft: Optional[str] = Cookie(default=None)):
    """Start again: this browser forgets its draft (an unsubmitted draft is deleted by the retention sweep)."""
    response.delete_cookie(DRAFT_COOKIE, path="/api/banker")
    return {"ok": True}


# ------------------------------------------------------------------ screens 2 to 5
@router.put("/contacts", dependencies=[Depends(rate_limited)])
def contacts(body: ContactsIn, user=Depends(optional_user), um_ba_draft: Optional[str] = Cookie(default=None)):
    app_id = _need(user, um_ba_draft)
    try:
        return _out(ba.set_contacts(app_id, body.full_name, body.mobile, body.personal_email, body.work_email,
                                    body.password or None))
    except ba.ApplicationError as e:
        raise _err(e)


@router.post("/code", dependencies=[Depends(auth_rate_limited)])
def send_code(body: CodeIn, request: Request, user=Depends(optional_user),
              um_ba_draft: Optional[str] = Cookie(default=None)):
    app_id = _need(user, um_ba_draft)
    try:
        return ba.send_contact_code(app_id, body.channel, _ip(request))
    except ba.ApplicationError as e:
        raise _err(e)


@router.post("/verify", dependencies=[Depends(auth_rate_limited)])
def verify(body: VerifyIn, user=Depends(optional_user), um_ba_draft: Optional[str] = Cookie(default=None)):
    app_id = _need(user, um_ba_draft)
    try:
        return _out(ba.verify_contact(app_id, body.channel, body.code))
    except ba.ApplicationError as e:
        raise _err(e)


@router.get("/pin/{pin}", dependencies=[Depends(rate_limited)])
def pin(pin: str, user=Depends(optional_user), um_ba_draft: Optional[str] = Cookie(default=None)):
    """City, district and state for a branch PIN (India Post), for the screen to fill in."""
    _need(user, um_ba_draft)
    from app.services import places
    if not ba.PIN_RE.match(pin or ""):
        raise HTTPException(422, {"code": "bad_pin", "message": "The branch PIN code has 6 digits."})
    place = places.pin_place(pin) or {}
    state = next((s for s in ba.STATES if s.lower() == (place.get("state") or "").strip().lower()), "")
    return {"found": bool(place), "city": place.get("city") or "", "district": place.get("district") or "",
            "state": state}


@router.put("/professional", dependencies=[Depends(rate_limited)])
def professional(body: ProfessionalIn, user=Depends(optional_user), um_ba_draft: Optional[str] = Cookie(default=None)):
    app_id = _need(user, um_ba_draft)
    try:
        return _out(ba.set_professional(app_id, body.lender, body.designation, body.loan_category, body.state,
                                        body.city, body.branch, body.branch_pin, body.district, body.lender_other,
                                        body.designation_other))
    except ba.ApplicationError as e:
        raise _err(e)


@router.put("/products", dependencies=[Depends(rate_limited)])
def products(body: ProductsIn, user=Depends(optional_user), um_ba_draft: Optional[str] = Cookie(default=None)):
    app_id = _need(user, um_ba_draft)
    try:
        return _out(ba.set_products(app_id, body.products, body.benefits))
    except ba.ApplicationError as e:
        raise _err(e)


@router.post("/file", dependencies=[Depends(rate_limited)])
def upload(file: UploadFile = File(...), user=Depends(optional_user),
           um_ba_draft: Optional[str] = Cookie(default=None)):
    app_id = _need(user, um_ba_draft)
    try:
        return _out(ba.attach_file(app_id, file.filename or "", file.file))
    except ba.ApplicationError as e:
        raise _err(e)


@router.delete("/file")
def remove(user=Depends(optional_user), um_ba_draft: Optional[str] = Cookie(default=None)):
    app_id = _need(user, um_ba_draft)
    try:
        return _out(ba.remove_file(app_id))
    except ba.ApplicationError as e:
        raise _err(e)


@router.get("/file")
def download(user=Depends(optional_user), um_ba_draft: Optional[str] = Cookie(default=None)):
    """The applicant's own policy file (admins fetch it from the review queue, stage 4)."""
    app_id = _need(user, um_ba_draft)
    f = ba.file_path(app_id)
    if not f:
        raise HTTPException(404, "No file.")
    path, name, mime = f
    return FileResponse(path, media_type=mime, filename=name, headers={"Cache-Control": "no-store",
                                                                        "X-Content-Type-Options": "nosniff"})


# ------------------------------------------------------------------ screen 6 → 7
@router.post("/submit", dependencies=[Depends(auth_rate_limited)])
def submit(body: SubmitIn, request: Request, response: Response, user=Depends(optional_user),
           um_ba_draft: Optional[str] = Cookie(default=None)):
    """Submit (or submit again after changes). A new applicant is signed in to the new account, which shows only
    the application status until an admin approves it. An admin trying the wizard stays signed in as the admin."""
    app_id = _need(user, um_ba_draft)
    try:
        view, created = ba.submit(app_id, body.authorised, _ip(request), user if _is_banker(user) else None)
    except ba.ApplicationError as e:
        raise _err(e)
    response.delete_cookie(DRAFT_COOKIE, path="/api/banker")
    if created and not user:
        from app.api.accounts import _set_session
        _set_session(response, created["id"])
    return _out(view)
