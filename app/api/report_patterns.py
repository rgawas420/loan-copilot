"""Admin API for report patterns (REPORT_PATTERNS_PROMPT.md, Stage 6): the blueprints with their versions, approval,
deactivation, rollback and history; a preview of a blueprint on a made-up case (filled by code, no model call); and
the report assumptions table. Signed-in admins only: every change names the person who made it."""
import logging
from typing import Dict, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.deps import admin_user
from app.services import accounts
from app.services import report_assumptions as ra
from app.services import report_blueprints as rb

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/admin/report-patterns")

# the made-up case fields a preview takes (the New Chat profile's own keys)
PREVIEW_FIELDS = ("employment", "monthly_income", "loan_amount", "existing_emi", "cibil", "age", "property_value",
                  "agreement_value", "tenure", "interest_rate", "co_applicant_income", "card_dues", "card_limit",
                  "existing_outstanding", "remaining_tenure", "loan_purpose", "property_type")


def _who(user) -> str:
    return user.get("email") or str(user.get("id"))


def _call(fn, *a, **k):
    try:
        return fn(*a, **k)
    except KeyError as e:
        raise HTTPException(404, str(e).strip("'\""))
    except ValueError as e:
        raise HTTPException(400, str(e))


class VersionIn(BaseModel):
    version: int = Field(ge=1)


class PreviewIn(BaseModel):
    blueprint: str = Field(min_length=2, max_length=60)
    version: Optional[int] = None                # a stored version (draft or approved); default: the one in force
    loan_type: str = Field(min_length=2, max_length=60)
    fields: Dict[str, str] = Field(default_factory=dict)
    notes: str = Field(default="", max_length=1500)


class AssumptionIn(BaseModel):
    value: object


@router.get("")
def listing(_=Depends(admin_user)):
    from app.rag import report_patterns as rp
    return {**rb.listing(), "mode": rp.mode(), "only": rp._only(), "budget_tokens": rp.BLOCK_TOKENS,
            "shadow": list(reversed(rp._SHADOW_LOG[-20:]))}


@router.post("/sync")
def sync(user=Depends(admin_user)):
    """Store the blueprint files' new versions as drafts (nothing is used until approved)."""
    added = _call(rb.sync, _who(user))
    if added:
        accounts.log(user["id"], "report_pattern_synced", ", ".join(f"{a['id']} v{a['version']}" for a in added)[:200])
    return {"added": added}


@router.get("/assumptions")
def assumptions(_=Depends(admin_user)):
    return {"families": {f: ra.table(f) for f in ra.FAMILIES},
            "keys": {k: {"kind": v[0], "low": v[1], "high": v[2], "max_items": v[3], "label": v[4]}
                     for k, v in ra.KEYS.items()},
            "history": list(reversed(ra.history()))[:50]}


@router.put("/assumptions/{family}/{key}")
def save_assumption(family: str, key: str, body: AssumptionIn, user=Depends(admin_user)):
    out = _call(ra.save, family, key, body.value, _who(user))
    accounts.log(user["id"], "report_assumption_saved", f"{family}.{key}")
    return out


@router.delete("/assumptions/{family}/{key}")
def reset_assumption(family: str, key: str, user=Depends(admin_user)):
    if key not in ra.KEYS or family not in ra.FAMILIES:
        raise HTTPException(404, "Unknown family or assumption.")
    out = _call(ra.reset, family, key, _who(user))
    accounts.log(user["id"], "report_assumption_reset", f"{family}.{key}")
    return out


@router.post("/preview")
def preview(body: PreviewIn, _=Depends(admin_user)):
    """The blueprint on a made-up case: the guidance and the figures exactly as an answer would get them, worked out
    by code. No model is asked and nothing about the case is stored."""
    from app.rag import profile as profiles, report_patterns as rp
    spec = rb.stored(body.blueprint, body.version) if body.version else rb.in_force(body.blueprint)
    if spec is None:
        raise HTTPException(404, "That version is not stored." if body.version else
                            "No version of this blueprint is in force: pick a stored version to preview.")
    if spec.get("kind") != rb.PRODUCT:
        raise HTTPException(400, "Preview a product blueprint; issue modules are added to it when a case shows them.")
    fields = {k: str(v)[:120] for k, v in body.fields.items() if k in PREVIEW_FIELDS and str(v).strip()}
    fields["loan_type"] = body.loan_type
    text = " ".join([body.notes, *fields.values()])
    calc = profiles.compute(fields)
    rep = rp.build(body.loan_type, fields, calc, text=text, blueprint=spec)
    return {"blueprint": spec["id"], "version": spec.get("_version"), "guidance": rep.rules,
            "figures_title": rep.section[0], "figures": rep.section[1], "tokens": rep.tokens,
            "budget_tokens": rp.BLOCK_TOKENS, "dropped": rep.dropped,
            "modules": [{"id": m["id"], "title": m["title"], "version": m.get("_version")} for m in rep.modules],
            "calculations": [{"id": f.id, "name": f.name, "known": f.known, "status": f.status, "needs": f.needs}
                             for f in rep.filled],
            "eligibility_table": calc.get("table") or "", "eligibility_reason": calc.get("reason") or ""}


@router.get("/{bid}")
def detail(bid: str, _=Depends(admin_user)):
    versions = rb.status(bid)["versions"]
    if not versions:
        raise HTTPException(404, "This blueprint has no stored version: sync the files first.")
    return {"id": bid, "versions": versions, "specs": {v["version"]: rb.stored(bid, v["version"]) for v in versions},
            "history": list(reversed(rb.history(bid)))}


@router.post("/{bid}/approve")
def approve(bid: str, body: VersionIn, user=Depends(admin_user)):
    out = _call(rb.approve, bid, body.version, _who(user))
    accounts.log(user["id"], "report_pattern_approved", f"{bid} v{body.version}")
    return out


@router.post("/{bid}/deactivate")
def deactivate(bid: str, user=Depends(admin_user)):
    out = _call(rb.withdraw, bid, _who(user))
    accounts.log(user["id"], "report_pattern_deactivated", bid)
    return out


@router.post("/{bid}/rollback")
def rollback(bid: str, body: VersionIn, user=Depends(admin_user)):
    out = _call(rb.rollback, bid, body.version, _who(user))
    accounts.log(user["id"], "report_pattern_rolled_back", f"{bid} to v{body.version}")
    return out
