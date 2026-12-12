"""OTP sign-up and sign-in routes (OTP_AUTH.md; app/services/otp_auth.py). All 404 while OTP_AUTH is off.

    POST /api/auth/otp/send    {channel: email|sms, target, purpose: signup|login}  -> {sent, expires_in, sends_left}
    POST /api/auth/otp/verify  {channel, target, code}            sign-up: a proof token for the email or mobile
    POST /api/auth/otp/login   {channel, target, code}            sign in with a code (sets the session cookie)

Sign-up itself stays POST /api/auth/register (and /api/auth/google for a new Google account), which then require the
proofs (email_token, mobile_token).
"""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from app.api.accounts import _set_session
from app.core.ratelimit import _ip, auth_rate_limited
from app.services import accounts, otp_auth

router = APIRouter(prefix="/api/auth/otp")
Channel = Literal["email", "sms"]


class SendIn(BaseModel):
    channel: Channel
    target: str = Field(min_length=3, max_length=254)
    purpose: Literal["signup", "login"]


class CodeIn(BaseModel):
    channel: Channel
    target: str = Field(min_length=3, max_length=254)
    code: str = Field(min_length=4, max_length=10)


def _on():
    if not otp_auth.enabled():
        raise HTTPException(404, "Sign-in with a one-time code is not switched on.")


def _run(fn):
    try:
        return fn()
    except otp_auth.OtpError as e:
        raise HTTPException(e.status, {"code": e.code, "message": str(e)})


@router.post("/send", dependencies=[Depends(_on), Depends(auth_rate_limited)])
def send(body: SendIn, request: Request):
    return _run(lambda: otp_auth.send(body.channel, body.target, body.purpose, _ip(request)))


@router.post("/verify", dependencies=[Depends(_on), Depends(auth_rate_limited)])
def verify(body: CodeIn):
    return _run(lambda: otp_auth.verify(body.channel, body.target, body.code))


@router.post("/login", dependencies=[Depends(_on), Depends(auth_rate_limited)])
def login(body: CodeIn, response: Response):
    user = _run(lambda: otp_auth.login(body.channel, body.target, body.code))
    _set_session(response, user["id"])
    accounts.log(user["id"], "login", "otp " + body.channel)
    return {"user": user}
