"""The partner's own AI provider keys (BYOK): add, test, change models, remove, and choose between "Use my key"
and "Use Urban Money plan". A key goes from the browser to the server once, when it is added; no response ever
contains it (only the provider, its last 4 characters, the dates and the status). See app/services/byok.py."""
from typing import Literal, Optional

from fastapi import APIRouter, Cookie, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.deps import require_feature
from app.core.ratelimit import key_test_limited
from app.rag.providers import REGISTRY
from app.services import byok

router = APIRouter(prefix="/api/byok")
Provider = Literal[tuple(REGISTRY)]


class KeyIn(BaseModel):
    provider: Provider
    api_key: str                              # checked by the service: a validation error would echo the input
    fast_model: str = Field(default="", max_length=120)
    answer_model: str = Field(default="", max_length=120)
    base_url: Optional[str] = Field(default=None, max_length=300)
    session_only: bool = False

    def __repr__(self):                       # never print the key (FastAPI validation errors, debugging)
        return f"KeyIn(provider={self.provider!r}, session_only={self.session_only})"

    __str__ = __repr__


class ModelsIn(BaseModel):
    fast_model: str = Field(max_length=120)
    answer_model: str = Field(max_length=120)


class PrefsIn(BaseModel):
    mode: Literal["plan", "user_key"]
    active_provider: Optional[Provider] = None
    own_failover: Optional[bool] = None


def _guard(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except byok.ByokKeyError as e:
        raise HTTPException(e.status, {"code": e.reason, "message": str(e)})


def _enabled():
    from app.core.config import get_settings
    if not get_settings().byok_enabled:
        raise HTTPException(404, "Own API keys are not available.")


@router.get("")
def overview(user=Depends(require_feature("byok")), um_session: str | None = Cookie(default=None)):
    return byok.overview(user, um_session)


@router.post("/keys", dependencies=[Depends(key_test_limited)])
def add_key(body: KeyIn, user=Depends(require_feature("byok")), um_session: str | None = Cookie(default=None)):
    """Check the key with a minimal call on the chosen models; stored (or kept for this session) only if it works."""
    _enabled()
    key = _guard(byok.save_key, user, um_session, body.provider, body.api_key, body.fast_model, body.answer_model,
                 body.base_url, body.session_only)
    return {"key": key, "prefs": byok.get_prefs(user["id"])}


@router.post("/keys/{provider}/test", dependencies=[Depends(key_test_limited)])
def test_key(provider: Provider, user=Depends(require_feature("byok")), um_session: str | None = Cookie(default=None)):
    _enabled()
    return _guard(byok.test_saved, user, um_session, provider)


@router.patch("/keys/{provider}", dependencies=[Depends(key_test_limited)])
def change_models(provider: Provider, body: ModelsIn, user=Depends(require_feature("byok")),
                  um_session: str | None = Cookie(default=None)):
    _enabled()
    return {"key": _guard(byok.update_models, user, um_session, provider, body.fast_model, body.answer_model)}


@router.delete("/keys/{provider}")
def remove_key(provider: Provider, user=Depends(require_feature("byok")), um_session: str | None = Cookie(default=None)):
    if not byok.delete_key(user, um_session, provider):
        raise HTTPException(404, "No key saved for this provider.")
    return {"deleted": provider, "prefs": byok.get_prefs(user["id"])}


@router.put("/prefs")
def set_prefs(body: PrefsIn, user=Depends(require_feature("byok")), um_session: str | None = Cookie(default=None)):
    return {"prefs": _guard(byok.set_prefs, user, um_session, body.mode, body.active_provider, body.own_failover)}
