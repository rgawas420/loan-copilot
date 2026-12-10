"""Tools > CIBIL Check routes (PARTNER_TOOLS_PROMPT.md Stage 5; app/services/cibil_check.py). 404 unless TOOLS_PAGE=on
and TOOL_CIBIL is admin (admins) or on (partners and customers, permission tools_cibil). Only the account that
started a check opens it; admins open any from Admin > CIBIL checks (each view is in the activity log)."""
from typing import Any, Dict, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app.api.deps import admin_user, current_user
from app.core.config import get_settings
from app.core.ratelimit import rate_limited
from app.services import accounts, cibil_check, credit_bureau, payments

router = APIRouter(prefix="/api/tools/cibil")
admin_router = APIRouter(prefix="/api/admin/cibil")


def _user(user=Depends(current_user)):
    if not cibil_check.visible(user):
        raise HTTPException(404, "CIBIL Check is not switched on.")
    return user


def _guard(fn):
    try:
        return fn()
    except cibil_check.CibilError as e:
        raise HTTPException(e.status, {"code": e.code, "message": str(e),
                                       "problems": getattr(e, "problems", [str(e)])})
    except credit_bureau.BureauError as e:
        raise HTTPException(503, {"code": "bureau", "message": str(e)})
    except payments.SignatureError as e:
        raise HTTPException(400, {"code": "payment_signature", "message": str(e)})
    except payments.PaymentError as e:
        raise HTTPException(503, {"code": "payment", "message": str(e)})


class StartIn(BaseModel):
    name: str = Field(..., max_length=100)
    pan: str = Field(..., max_length=10)
    dob: str = Field(..., max_length=10)
    mobile: str = Field(..., max_length=15)
    gender: str = Field("", max_length=12)
    pin: str = Field("", max_length=6)
    for_self: bool = False


class ConsentIn(BaseModel):
    agree: bool


class OtpIn(BaseModel):
    code: str = Field(..., min_length=4, max_length=8)


class MockPayIn(BaseModel):
    outcome: Literal["success", "fail"] = "success"


@router.get("")
def overview(user=Depends(_user)):
    """The price, whether checks can be stored here, and this account's checks (masked)."""
    return {"price": cibil_check.price(), "history": cibil_check.history(user), "can_store": cibil_check.can_store(),
            "test_mode": get_settings().cibil_provider == "mock", "preview": cibil_check.mode() == "admin",
            "retention_days": get_settings().cibil_retention_days}


@router.post("", dependencies=[Depends(rate_limited)])
def start(body: StartIn, user=Depends(_user)):
    out = _guard(lambda: cibil_check.start(user, body.model_dump()))
    accounts.log(user["id"], "cibil_check_started", f"{out['pan_mask']}{' (reused)' if out.get('reused') else ''}")
    return out


@router.get("/{pid}")
def detail(pid: str, user=Depends(_user)):
    return _guard(lambda: cibil_check.get(user, pid))


@router.post("/{pid}/consent", dependencies=[Depends(rate_limited)])
def consent(pid: str, body: ConsentIn, user=Depends(_user)):
    """The consent is accepted and the OTP is sent (or sent again)."""
    return _guard(lambda: cibil_check.send_otp(user, pid, body.agree))


@router.post("/{pid}/otp", dependencies=[Depends(rate_limited)])
def otp(pid: str, body: OtpIn, request: Request, user=Depends(_user)):
    """The customer's OTP. The consent record keeps the IP it was typed in from (behind the proxy: the client's,
    as uvicorn's --forwarded-allow-ips reports it)."""
    ip = request.client.host if request.client else None
    return _guard(lambda: cibil_check.verify_otp(user, pid, body.code, ip=ip))


@router.post("/{pid}/pay/verify")
def pay_verify(pid: str, payload: Dict[str, Any], user=Depends(_user)):
    """The checkout reports a payment: verified with the provider before anything moves."""
    return _guard(lambda: cibil_check.verify_payment(user, pid, payload))


@router.post("/{pid}/pay/mock")
def pay_mock(pid: str, body: MockPayIn, user=Depends(_user)):
    """Development only: finish a test payment through a signed test webhook."""
    if get_settings().app_env == "production":
        raise HTTPException(404, "Not found.")
    return _guard(lambda: cibil_check.mock_pay(user, pid, body.outcome))


@router.get("/{pid}/pdf")
def report_pdf(pid: str, user=Depends(_user)):
    v = _guard(lambda: cibil_check.get(user, pid))
    if not v.get("summary"):
        raise HTTPException(404, "The report is not ready, or it was deleted after its retention period.")
    data, name = cibil_check.pdf(v)
    return Response(data, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{name}"'})


# ------------------------------------------------------------------ admin
def _admin(user=Depends(admin_user)):
    if cibil_check.mode() == "off":
        raise HTTPException(404, "CIBIL Check is not switched on.")
    return user


@admin_router.get("/status")
def admin_status(user=Depends(admin_user)):
    return {"mode": cibil_check.mode()}


@admin_router.get("")
def admin_list(limit: int = 200, user=Depends(_admin)):
    return cibil_check.admin_list(limit)


@admin_router.get("/{pid}")
def admin_detail(pid: str, user=Depends(_admin)):
    v = _guard(lambda: cibil_check.get(user, pid, admin=True))
    accounts.log(user["id"], "cibil_report_viewed", f"{v['pan_mask']} ({pid[:8]})")
    return v


@admin_router.post("/{pid}/refund")
def admin_refund(pid: str, user=Depends(_admin)):
    """Retry a refund that failed (or refund a failed / no-record check that was not refunded)."""
    v = _guard(lambda: cibil_check.get(user, pid, admin=True))
    if v["status"] not in ("no_hit", "failed") or v["refund_status"] == "refunded":
        raise HTTPException(422, {"code": "cibil", "message": "Only a failed or no-record check that is not refunded "
                                                             "can be refunded here."})
    state = cibil_check.refund(pid, retry=True)
    accounts.log(user["id"], "cibil_refund_retried", f"{v['pan_mask']}: {state}")
    return cibil_check.get(user, pid, admin=True)
