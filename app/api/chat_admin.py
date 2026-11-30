"""Admin > New Chat: the answer and input-size settings over .env, and New Chat's token / cost / quality metrics."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from app.api.deps import admin_user
from app.services import chat_settings

router = APIRouter(prefix="/api/chat-admin")


class SettingsIn(BaseModel):
    rag_max_tokens: Optional[int] = None
    openai_max_output_tokens: Optional[int] = None
    rag_temperature: Optional[float] = None
    rag_reasoning_effort: Optional[str] = None
    openai_reasoning_effort: Optional[str] = None
    rag_top_k: Optional[int] = None
    rag_candidates: Optional[int] = None
    rag_min_relevance: Optional[float] = None
    chat_history_turns: Optional[int] = None
    chat_history_chars: Optional[int] = None
    chat_attachment_chars: Optional[int] = None
    live_check: Optional[bool] = None
    rag_query_rewrite: Optional[bool] = None
    chat_followup_router: Optional[bool] = None


def _payload() -> dict:
    return {"settings": chat_settings.conf(), "defaults": chat_settings.defaults(), "limits": chat_settings.limits()}


@router.get("/settings")
def get_settings_(_=Depends(admin_user)):
    return _payload()


@router.put("/settings")
def save_settings(body: SettingsIn, admin=Depends(admin_user)):
    from app.services import accounts
    values = body.model_dump(exclude_unset=True)
    # rag_reasoning_effort may be "" (model default); every other value must be given to change it
    values = {k: v for k, v in values.items() if v is not None or k == "rag_reasoning_effort"}
    try:
        chat_settings.update(values)
    except chat_settings.ChatSettingsError as e:
        raise HTTPException(400, str(e))
    accounts.log(admin["id"], "admin_chat_settings")
    return _payload()


@router.delete("/settings")
def reset_settings(admin=Depends(admin_user)):
    from app.services import accounts
    chat_settings.reset()
    accounts.log(admin["id"], "admin_chat_settings_reset")
    return _payload()


@router.get("/metrics")
def metrics(hours: int = Query(24, ge=1, le=24 * 90), _=Depends(admin_user)):
    return chat_settings.metrics(hours)
