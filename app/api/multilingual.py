"""The account's language preference and a conversation's language (app/services/multilingual.py).

GET  /api/language                      -> {mode, available, preference, options, conversation}
     ?conversation_id=...               conversation: the chat's language, when one is stored
PUT  /api/language {"language": "auto|en|hi|mr"}
With MULTILINGUAL off, or for an account MULTILINGUAL_ONLY leaves out, GET says available=false and PUT is 404."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.api.deps import current_user
from app.services import multilingual

router = APIRouter(prefix="/api/language", tags=["language"])


class LanguageIn(BaseModel):
    language: str


@router.get("")
def get_language(conversation_id: Optional[str] = None, user=Depends(current_user)):
    available = multilingual.allowed(user)
    return {"mode": multilingual.mode() if available else "off", "available": available,
            "preference": multilingual.preference(user["id"]) if available else "auto",
            "options": [{"value": v, "label": multilingual.LABELS[v]} for v in multilingual.PREFERENCES],
            "conversation": (multilingual.conversation_language(user["id"], conversation_id)
                             if available and conversation_id else None)}


@router.put("")
def put_language(body: LanguageIn, user=Depends(current_user)):
    if not multilingual.allowed(user):
        raise HTTPException(404, "Not Found")
    try:
        return {"preference": multilingual.set_preference(user["id"], body.language)}
    except ValueError as e:
        raise HTTPException(422, {"code": "bad_language", "message": str(e)})
