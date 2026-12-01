"""Admin > AI Intelligence > Voice (VOICE_V2_PLAN.md stage 6): settings over .env, providers and their health, usage
and cost, and the voice audit (app/services/voice_admin.py). Admins only; every change is in the audit and in Activity."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, StrictBool

from app.api.deps import admin_user
from app.services import accounts, voice_admin

router = APIRouter(prefix="/api/voice-admin")


class SettingsIn(BaseModel):
    voice_assistant: Optional[str] = None
    voice_assistant_only: Optional[str] = None
    voice_v2: Optional[str] = None
    voice_stt_provider: Optional[str] = None
    voice_stt_fallback: Optional[str] = None
    voice_tts_provider: Optional[str] = None
    voice_tts_speakers: Optional[str] = None
    voice_max_seconds: Optional[int] = None
    voice_max_session_min: Optional[int] = None
    voice_default_hands_free: Optional[StrictBool] = None      # true / false only: never "yes"
    voice_hands_free_allowed: Optional[StrictBool] = None


def _payload() -> dict:
    conf = voice_admin.conf()
    return {"settings": conf, "defaults": voice_admin.defaults(), "limits": voice_admin.limits(),
            "warnings": voice_admin.warnings(conf)}


@router.get("/settings")
def get_settings_(_=Depends(admin_user)):
    return _payload()


@router.put("/settings")
def save_settings(body: SettingsIn, admin=Depends(admin_user)):
    values = body.model_dump(exclude_unset=True)
    # "" is a real value for the rollout list (everyone) and the fallback (none); others must be given to change
    values = {k: v for k, v in values.items() if v is not None or k in ("voice_assistant_only", "voice_stt_fallback")}
    try:
        voice_admin.update(values, admin["id"])
    except voice_admin.VoiceAdminError as e:
        raise HTTPException(400, str(e))
    accounts.log(admin["id"], "admin_voice_settings")
    return _payload()


@router.delete("/settings")
def reset_settings(admin=Depends(admin_user)):
    voice_admin.reset(admin["id"])
    accounts.log(admin["id"], "admin_voice_settings_reset")
    return _payload()


@router.get("/providers")
def providers(hours: int = Query(24, ge=1, le=24 * 90), _=Depends(admin_user)):
    return {"providers": voice_admin.providers(hours)}


@router.get("/usage")
def usage(hours: int = Query(24, ge=1, le=24 * 90), _=Depends(admin_user)):
    return voice_admin.usage(hours)


@router.get("/audit")
def audit(kind: str = Query("", max_length=40), limit: int = Query(200, ge=1, le=1000),
          hours: Optional[int] = Query(None, ge=1, le=24 * 90), _=Depends(admin_user)):
    if kind and kind not in voice_admin.KINDS:
        raise HTTPException(422, "Unknown event kind.")
    return {"events": voice_admin.audit(kind, limit, hours), "kinds": voice_admin.LABELS}
