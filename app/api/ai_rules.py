"""Admin API for AI rules (app/intelligence/rule_store.py). Signed-in admins only, never ADMIN_API_KEY: every change
names the person who made it, in the rule's history and in the activity log."""
import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.deps import admin_user
from app.core.ratelimit import rate_limited
from app.intelligence import instructions, playground, rule_store as store
from app.services import accounts
from app.services.spend import SpendCapReached

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/admin/ai-rules")


def _call(fn, *a, **k):
    try:
        return fn(*a, **k)
    except store.RuleError as e:
        raise HTTPException(e.status, {"message": str(e), "errors": e.errors})


def _who(user) -> str:
    return user.get("email") or str(user.get("id"))


class RuleIn(BaseModel):
    kind: str
    name: str = Field(max_length=120)
    spec: dict
    note: str = Field(default="", max_length=500)


class CheckIn(BaseModel):
    kind: str
    spec: dict
    rule_id: Optional[str] = None


class DraftIn(BaseModel):
    spec: dict
    note: str = Field(default="", max_length=500)
    revision: Optional[int] = None
    name: Optional[str] = Field(default=None, max_length=120)


class PublishIn(BaseModel):
    version: int
    revision: int


class RollbackIn(BaseModel):
    version: int
    note: str = Field(default="", max_length=500)


class TargetIn(BaseModel):
    rule_id: str
    version: int


class PlaygroundIn(BaseModel):
    question: str = Field(min_length=3, max_length=2000)
    details: dict = Field(default_factory=dict)
    target: Optional[TargetIn] = None
    use_ai: bool = False
    accepted_cost: bool = False


@router.get("")
def listing(kind: Optional[str] = None, _=Depends(admin_user)):
    return {"rules": store.listing(kind)}


@router.get("/catalogue")
def catalogue(_=Depends(admin_user)):
    return {**store.catalogue(), "fixed_by_app": list(instructions.FIXED_BY_APP),
            "built_in_layouts": instructions.built_in_layouts()}


@router.get("/stats")
def stats(_=Depends(admin_user)):
    return playground.stats()


@router.get("/playground/estimate")
def estimate(_=Depends(admin_user)):
    return playground.estimate()


@router.post("/playground", dependencies=[Depends(rate_limited)])
def try_it(body: PlaygroundIn, user=Depends(admin_user)):
    """A made-up case under the published rules and a draft. Stores nothing about the case."""
    try:
        out = playground.run(body.question, body.details, body.target.model_dump() if body.target else None, body.use_ai,
                             body.accepted_cost)
    except playground.PlaygroundError as e:
        raise HTTPException(e.status, str(e))
    except SpendCapReached as e:
        raise HTTPException(409, str(e))
    except Exception as e:
        log.exception("Playground run failed")
        raise HTTPException(502, f"The run failed: {type(e).__name__}. Nothing was changed.")
    if body.use_ai:
        accounts.log(user["id"], "ai_playground_run", "with AI")
    return out


@router.post("/seed")
def seed(user=Depends(admin_user)):
    """Drafts that restate today's layouts, as a starting point. Those already there are left alone."""
    made = []
    for s in instructions.seeds():
        try:
            made.append(store.create(store.RESPONSE, s["name"], s["spec"], _who(user), "Restates the app's built-in layout"))
        except store.RuleError as e:
            if e.status != 409:
                raise HTTPException(e.status, {"message": str(e), "errors": e.errors})
    if made:
        accounts.log(user["id"], "ai_rule_created", f"{len(made)} layout drafts")
    return {"created": [r["name"] for r in made]}


@router.post("/check")
def check(body: CheckIn, _=Depends(admin_user)):
    return store.validate(body.kind, body.spec, body.rule_id)


@router.post("")
def create(body: RuleIn, user=Depends(admin_user)):
    r = _call(store.create, body.kind, body.name, body.spec, _who(user), body.note)
    accounts.log(user["id"], "ai_rule_created", f"{r['kind']}: {r['name']}")
    return r


@router.get("/{rid}")
def get(rid: str, _=Depends(admin_user)):
    return _call(store.get, rid)


@router.get("/{rid}/history")
def history(rid: str, _=Depends(admin_user)):
    return {"events": _call(store.history, rid)}


@router.put("/{rid}/draft")
def save_draft(rid: str, body: DraftIn, user=Depends(admin_user)):
    r = _call(store.save_draft, rid, body.spec, _who(user), body.note, body.revision, body.name)
    accounts.log(user["id"], "ai_rule_draft_saved", f"{r['kind']}: {r['name']}")
    return r


@router.delete("/{rid}/draft")
def discard_draft(rid: str, user=Depends(admin_user)):
    r = _call(store.discard_draft, rid, _who(user))
    accounts.log(user["id"], "ai_rule_draft_discarded", rid[:12])
    return {"rule": r}


@router.post("/{rid}/publish")
def publish(rid: str, body: PublishIn, user=Depends(admin_user)):
    r = _call(store.publish, rid, body.version, body.revision, _who(user))
    if r["changed"]:
        accounts.log(user["id"], "ai_rule_published", f"{r['kind']}: {r['name']} v{body.version}")
    return r


@router.post("/{rid}/deactivate")
def deactivate(rid: str, user=Depends(admin_user)):
    r = _call(store.deactivate, rid, _who(user))
    if r["changed"]:
        accounts.log(user["id"], "ai_rule_deactivated", f"{r['kind']}: {r['name']}")
    return r


@router.post("/{rid}/rollback")
def rollback(rid: str, body: RollbackIn, user=Depends(admin_user)):
    r = _call(store.rollback, rid, body.version, _who(user), body.note)
    accounts.log(user["id"], "ai_rule_rolled_back", f"{r['kind']}: {r['name']} to v{body.version} as v{r['live_version']}")
    return r
