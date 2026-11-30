"""Admin Console > Loan management > Customer input templates (admins only). See app/services/qt_admin.py."""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.deps import admin_user
from app.services import accounts

router = APIRouter(prefix="/api/admin/templates")


def _who(admin) -> str:
    return admin.get("name") or admin["email"]


def _call(fn, *a, **k):
    from app.services.qt_admin import TemplateError
    try:
        return fn(*a, **k)
    except TemplateError as e:
        raise HTTPException(e.code, str(e))


class DraftIn(BaseModel):
    sections: List[Dict[str, Any]] = Field(min_length=1, max_length=60)
    title: Optional[str] = Field(default=None, max_length=120)
    note: str = Field(default="", max_length=500)


class PublishIn(BaseModel):
    note: str = Field(default="", max_length=500)


class StatusIn(BaseModel):
    status: str = Field(pattern="^(published|inactive)$")


class DuplicateIn(BaseModel):
    category: str = Field(min_length=2, max_length=60)
    title: str = Field(min_length=2, max_length=120)
    loan_type: str = Field(min_length=2, max_length=60)


class QuestionIn(BaseModel):
    key: str = Field(min_length=2, max_length=60)
    type: str = Field(max_length=20)
    label: str = Field(min_length=1, max_length=200)
    help: Optional[str] = Field(default=None, max_length=500)
    placeholder: Optional[str] = Field(default=None, max_length=120)
    options: Optional[List[Any]] = Field(default=None, max_length=60)
    validation: Optional[Dict[str, Any]] = None
    period: Optional[str] = Field(default=None, pattern="^(month|year)?$")
    personal: bool = False
    active: bool = True


class TranslationIn(BaseModel):
    lang: str = Field(pattern="^(hi|mr)$")
    label: str = Field(default="", max_length=200)
    help: str = Field(default="", max_length=500)
    option_labels: Optional[List[str]] = Field(default=None, max_length=60)


@router.get("")
def templates_list(_=Depends(admin_user)):
    from app.services import qt_admin, question_templates
    return {"templates": qt_admin.overview(), "switch": question_templates.is_on()}


@router.get("/library")
def library_list(q: str = "", _=Depends(admin_user)):
    from app.rag.qtemplates import seed
    from app.services import qt_admin
    return {"questions": qt_admin.library(q[:80]), "types": list(seed.TYPES)}


@router.post("/library")
def question_create(body: QuestionIn, admin=Depends(admin_user)):
    from app.services import qt_admin
    out = _call(qt_admin.save_question, body.model_dump(), _who(admin), True)
    accounts.log(admin["id"], "template_question_created", body.key)
    return out


@router.put("/library/{key}")
def question_update(key: str, body: QuestionIn, admin=Depends(admin_user)):
    from app.services import qt_admin
    if body.key != key:
        raise HTTPException(400, "A question's key cannot change.")
    out = _call(qt_admin.save_question, body.model_dump(), _who(admin), False)
    accounts.log(admin["id"], "template_question_updated", key)
    return out


@router.delete("/library/{key}")
def question_delete(key: str, admin=Depends(admin_user)):
    from app.services import qt_admin
    out = _call(qt_admin.delete_question, key)
    accounts.log(admin["id"], "template_question_deleted", key)
    return out


@router.put("/library/{key}/translation")
def question_translation(key: str, body: TranslationIn, admin=Depends(admin_user)):
    from app.services import qt_admin
    out = _call(qt_admin.save_translation, key, body.lang, body.label, body.help, body.option_labels, _who(admin))
    accounts.log(admin["id"], "template_translation_saved", f"{key} {body.lang}")
    return out


@router.get("/{category}")
def template_detail(category: str, _=Depends(admin_user)):
    from app.services import qt_admin
    return _call(qt_admin.template, category)


@router.put("/{category}/draft")
def template_draft(category: str, body: DraftIn, admin=Depends(admin_user)):
    from app.services import qt_admin
    out = _call(qt_admin.save_draft, category, body.sections, _who(admin), body.note, body.title)
    accounts.log(admin["id"], "template_draft_saved", f"{category} v{out['version']}")
    return out


@router.delete("/{category}/draft")
def template_draft_discard(category: str, admin=Depends(admin_user)):
    from app.services import qt_admin
    accounts.log(admin["id"], "template_draft_discarded", category)
    return {"discarded": qt_admin.discard_draft(category)}


@router.post("/{category}/publish")
def template_publish(category: str, body: PublishIn, admin=Depends(admin_user)):
    from app.services import qt_admin
    out = _call(qt_admin.publish, category, _who(admin), body.note)
    accounts.log(admin["id"], "template_published", f"{category} v{out['version']}")
    return out


@router.put("/{category}/status")
def template_status(category: str, body: StatusIn, admin=Depends(admin_user)):
    from app.services import qt_admin
    out = _call(qt_admin.set_status, category, body.status, _who(admin))
    accounts.log(admin["id"], "template_status", f"{category} {body.status}")
    return out


@router.post("/{category}/duplicate")
def template_duplicate(category: str, body: DuplicateIn, admin=Depends(admin_user)):
    from app.services import qt_admin
    out = _call(qt_admin.duplicate, category, body.category, body.title, body.loan_type, _who(admin))
    accounts.log(admin["id"], "template_duplicated", f"{category} -> {body.category}")
    return out


@router.delete("/{category}")
def template_delete(category: str, admin=Depends(admin_user)):
    from app.services import qt_admin
    out = _call(qt_admin.delete, category)
    accounts.log(admin["id"], "template_deleted", category)
    return out


@router.get("/{category}/check")
def template_check(category: str, version: Optional[int] = None, _=Depends(admin_user)):
    """The publish checks on the draft (or a given version): paths walked, problems, lengths."""
    import json
    from contextlib import closing
    from app.services import qt_checks, question_templates as qt
    with closing(qt._conn()) as c:
        if version is None:
            r = c.execute("SELECT snapshot FROM qt_template_versions WHERE category=? AND status='draft'",
                          (category,)).fetchone()
            if r is None:
                r = c.execute("SELECT v.snapshot FROM qt_template_versions v JOIN qt_templates t ON "
                              "t.category=v.category AND v.version=t.current_version WHERE v.category=?",
                              (category,)).fetchone()
        else:
            r = c.execute("SELECT snapshot FROM qt_template_versions WHERE category=? AND version=?",
                          (category, version)).fetchone()
    if r is None:
        raise HTTPException(404, "Template version not found.")
    from app.services import qt_preview
    snap, lib = json.loads(r["snapshot"]), qt.library()
    return {**qt_checks.report(snap, lib), "scenarios": qt_preview.run_scenarios(snap, lib)}


# ------------------------------------------------------------------ stage 4: preview, scenarios, compare, rollback
class PreviewIn(BaseModel):
    answers: Dict[str, Any] = Field(default_factory=dict)
    version: Optional[int] = None
    draft: bool = True


class ScenarioIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    answers: Dict[str, Any] = Field(default_factory=dict)
    must_ask: List[str] = Field(default_factory=list, max_length=200)
    must_hide: List[str] = Field(default_factory=list, max_length=200)


class RollbackIn(BaseModel):
    version: int = Field(ge=1)


@router.get("/{category}/scenario-choices")
def template_scenario_choices(category: str, draft: bool = True, _=Depends(admin_user)):
    """The branch questions a preview scenario picks (profile, requirement, subcategory, asset type ...)."""
    from app.services import qt_preview, question_templates as qt
    snap = _call(qt_preview.snapshot, category, None, draft)
    return {"choices": qt_preview.branch_choices(snap, qt.library()), "version": snap["version"]}


@router.post("/{category}/preview")
def template_preview(category: str, body: PreviewIn, _=Depends(admin_user)):
    from app.services import qt_preview, question_templates as qt
    snap = _call(qt_preview.snapshot, category, body.version, body.draft and body.version is None)
    return {"version": snap["version"], **qt_preview.preview(snap, qt.library(), body.answers)}


@router.get("/{category}/scenarios")
def template_scenarios(category: str, _=Depends(admin_user)):
    from app.services import qt_preview
    return {"scenarios": qt_preview.scenarios(category)}


@router.post("/{category}/scenarios")
def template_scenario_save(category: str, body: ScenarioIn, admin=Depends(admin_user)):
    from app.services import qt_preview
    out = _call(qt_preview.save_scenario, category, body.name, body.answers, body.must_ask, body.must_hide, _who(admin))
    accounts.log(admin["id"], "template_scenario_saved", f"{category}: {body.name}")
    return out


@router.delete("/{category}/scenarios/{sid}")
def template_scenario_delete(category: str, sid: int, admin=Depends(admin_user)):
    from app.services import qt_preview
    if not qt_preview.delete_scenario(category, sid):
        raise HTTPException(404, "Scenario not found.")
    accounts.log(admin["id"], "template_scenario_deleted", f"{category} #{sid}")
    return {"deleted": sid}


@router.get("/{category}/diff")
def template_diff(category: str, a: int, b: Optional[int] = None, _=Depends(admin_user)):
    """What changed from version a to version b (b omitted: to the draft, or the current version)."""
    from app.services import qt_preview
    old = _call(qt_preview.snapshot, category, a)
    new = _call(qt_preview.snapshot, category, b, b is None)
    return qt_preview.diff(old, new)


@router.post("/{category}/rollback")
def template_rollback(category: str, body: RollbackIn, admin=Depends(admin_user)):
    from app.services import qt_preview
    out = _call(qt_preview.rollback, category, body.version, _who(admin))
    accounts.log(admin["id"], "template_rolled_back", f"{category} v{body.version} -> v{out['version']}")
    return out
