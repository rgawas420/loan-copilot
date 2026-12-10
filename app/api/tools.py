"""Tools (PARTNER_TOOLS_PROMPT.md): the Tools page's list, the calculators (Stage 1), the 9paisa Knowledge
Series (Stage 2, with its admin routes), the Company Category Check (Stage 3) and the Bank-wise PIN Code List
(Stage 4); the lender lists' admin routes are app/api/lender_lists.py.

TOOLS_PAGE=off: every /api/tools route is 404 and the menu is hidden. The switches are read through
app/services/tool_settings.py, so a value saved in Admin > Tools (app/api/tools_admin.py) replaces the .env one. Each tool also has its own switch
(TOOL_CALCULATORS, TOOL_KNOWLEDGE, TOOL_COMPANY_CATEGORY, TOOL_PINCODE) and an account-type permission (app/core/permissions.py). TOOL_KNOWLEDGE=admin
shows the lessons to admins only, so they can write and approve them before everyone sees them. Nothing here
calls a model or is charged to the plan."""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app.api.deps import admin_user, current_user, require_feature
from app.core import permissions
from app.core.ratelimit import rate_limited
from app.rag import tools_calc
from app.services import accounts, knowledge, lender_lists, tool_settings

router = APIRouter(prefix="/api/tools")
admin_router = APIRouter(prefix="/api/admin/knowledge")
MAX_BODY_KEYS = 40


def _on(value: str) -> bool:
    return (value or "off").strip().lower() == "on"


def page_on() -> bool:
    return _on(tool_settings.get("tools_page"))


def calculators_on() -> bool:
    return page_on() and _on(tool_settings.get("tool_calculators"))


def knowledge_visible(user) -> bool:
    """The Knowledge Series is open to this account: on for everyone (with the permission), admin for admins."""
    m = knowledge.mode()
    if not page_on() or m == "off" or not permissions.allowed(user, "tools_knowledge"):
        return False
    return m == "on" or user.get("role") == "admin"


def pincode_visible(user) -> bool:
    """The PIN Code List is open to this account (partners only; TOOL_PINCODE admin: admins)."""
    m = lender_lists.pin_mode()
    if not page_on() or m == "off" or not permissions.allowed(user, "tools_pincode"):
        return False
    return m == "on" or user.get("role") == "admin"


def company_visible(user) -> bool:
    """The Company Category Check is open to this account (partners only; TOOL_COMPANY_CATEGORY admin: admins)."""
    m = lender_lists.company_mode()
    if not page_on() or m == "off" or not permissions.allowed(user, "tools_company"):
        return False
    return m == "on" or user.get("role") == "admin"


COMPANY_TOOL = {"id": "company", "group": "personal", "title": "Company Category Check",
                "description": "Type an employer's name: its category with each lender and that lender's minimum salary"}
PINCODE_TOOL = {"id": "pincode", "group": "personal", "title": "Bank-wise PIN Code List",
                "description": "Type a PIN code: which lenders serve it, which mark it a negative area, which have no list"}
CIBIL_TOOL = {"id": "cibil", "group": "credit", "title": "CIBIL Check",
              "description": "Pull a credit report with the customer's OTP (Rs 100 + GST): score, late payments, "
                             "what lenders will notice"}
KNOWLEDGE_TOOL = {"id": "knowledge", "group": "learn", "title": "9paisa Knowledge Series",
                  "description": "Short lessons on loans: credit score, FOIR, LTV, loan types and documents"}


@router.get("")
def tools_list(user=Depends(current_user)):
    """The tools this account can open now ({"enabled": false} with TOOLS_PAGE off: the menu stays hidden)."""
    if not page_on():
        return {"enabled": False, "tools": []}
    tools = []
    if calculators_on() and permissions.allowed(user, "tools_calculators"):
        foir = round(tool_settings.foir_default() * 100, 2)          # the FOIR screen's "50 if blank" hint
        tools += [{"id": k, "group": "calculators", **v, **({"foir_default": foir} if k == "foir" else {})}
                  for k, v in tools_calc.TOOLS.items()]
    if knowledge_visible(user):
        tools.append({**KNOWLEDGE_TOOL, "preview": knowledge.mode() == "admin"})
    if company_visible(user):
        tools.append({**COMPANY_TOOL, "preview": lender_lists.company_mode() == "admin"})
    if pincode_visible(user):
        tools.append({**PINCODE_TOOL, "preview": lender_lists.pin_mode() == "admin"})
    from app.services import cibil_check
    if cibil_check.visible(user):
        tools.append({**CIBIL_TOOL, "preview": cibil_check.mode() == "admin"})
    return {"enabled": True, "tools": tools}


def _calculate(tool: str, data: Dict[str, Any]) -> dict:
    if not calculators_on():
        raise HTTPException(404, "The calculators are not switched on.")
    if tool not in tools_calc.CALCULATORS:
        raise HTTPException(404, "Unknown calculator.")
    if not isinstance(data, dict) or len(data) > MAX_BODY_KEYS:
        raise HTTPException(422, {"code": "tool_input", "problems": ["Check the inputs."], "message": "Check the inputs."})
    try:
        return tools_calc.run(tool, data)
    except tools_calc.ToolInputError as e:
        raise HTTPException(422, {"code": "tool_input", "problems": e.problems, "message": e.problems[0]})


@router.post("/calc/{tool}")
def calculate(tool: str, data: Dict[str, Any] = Body(...), user=Depends(require_feature("tools_calculators"))):
    return _calculate(tool, data)


@router.post("/calc/{tool}/pdf", dependencies=[Depends(rate_limited)])
def calculate_pdf(tool: str, data: Dict[str, Any] = Body(...), user=Depends(require_feature("tools_calculators"))):
    from app.services import tool_report
    pdf, name = tool_report.build(_calculate(tool, data))
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{name}"'})


# ------------------------------------------------------------------ Knowledge Series (Stage 2)
def _lang(lang: Optional[str]) -> Optional[str]:
    return lang if lang in knowledge.LANGS else None


def _reader(user=Depends(require_feature("tools_knowledge"))):
    if not knowledge_visible(user):
        raise HTTPException(404, "The Knowledge Series is not switched on.")
    return user


@router.get("/knowledge")
def knowledge_list(lang: Optional[str] = None, q: str = Query("", max_length=100), user=Depends(_reader)):
    """Published lessons in the reader's language (hi / mr when translated, else English), optionally searched."""
    return knowledge.public_list(_lang(lang), q)


@router.get("/knowledge/{slug}")
def knowledge_lesson(slug: str, lang: Optional[str] = None, user=Depends(_reader)):
    lesson = knowledge.public_get(slug, _lang(lang))
    if lesson is None:
        raise HTTPException(404, "Lesson not found.")
    return lesson


# ---- admins: write, translate, approve, order (TOOL_KNOWLEDGE admin / on)
class TextIn(BaseModel):
    title: str = Field("", max_length=200)
    summary: str = Field("", max_length=600)
    body: str = Field("", max_length=25000)


class LessonIn(BaseModel):
    topic: Optional[str] = None
    level: Optional[str] = None
    tools: Optional[List[str]] = None
    texts: Dict[str, Optional[TextIn]] = Field(default_factory=dict)   # en / hi / mr; null removes a translation


class OrderIn(BaseModel):
    ids: List[int] = Field(max_length=500)


def _editor(user=Depends(admin_user)):
    if knowledge.mode() == "off":
        raise HTTPException(404, "The Knowledge Series is not switched on.")
    return user


def _data(body: LessonIn) -> dict:
    d = body.model_dump(exclude_unset=True)
    d["texts"] = {k: (v.model_dump() if v is not None else None) for k, v in body.texts.items()}
    return d


def _done(result, what: str):
    if result is None:
        raise HTTPException(404, f"{what} not found.")
    return result


def _guard(fn):
    try:
        return fn()
    except knowledge.LessonError as e:
        raise HTTPException(422, {"code": "lesson_input", "problems": e.problems, "message": e.problems[0]})


@admin_router.get("/status")
def knowledge_status(user=Depends(admin_user)):
    """Whether the admin tab shows (off / admin / on)."""
    return {"mode": knowledge.mode(), "tools_page": page_on()}


@admin_router.get("")
def knowledge_admin_list(user=Depends(_editor)):
    from app.rag import knowledge_seed
    return {"lessons": knowledge.list_admin(), "topics": list(knowledge_seed.TOPICS), "levels": list(knowledge.LEVELS),
            "calculators": [{"id": k, "title": v["title"]} for k, v in tools_calc.TOOLS.items()],
            "languages": list(knowledge.LANGS), "mode": knowledge.mode()}


@admin_router.post("")
def knowledge_create(body: LessonIn, user=Depends(_editor)):
    lesson = _guard(lambda: knowledge.create(_data(body), user["email"]))
    accounts.log(user["id"], "knowledge_created", lesson["slug"])
    return lesson


@admin_router.put("/{lesson_id}")
def knowledge_update(lesson_id: int, body: LessonIn, user=Depends(_editor)):
    lesson = _done(_guard(lambda: knowledge.update(lesson_id, _data(body), user["email"])), "Lesson")
    accounts.log(user["id"], "knowledge_edited", lesson["slug"])
    return lesson


@admin_router.post("/{lesson_id}/approve")
def knowledge_approve(lesson_id: int, user=Depends(_editor)):
    lesson = _done(knowledge.approve(lesson_id, user["email"]), "Lesson")
    accounts.log(user["id"], "knowledge_approved", f"{lesson['slug']} v{lesson['version']}")
    return lesson


@admin_router.post("/{lesson_id}/hide")
def knowledge_hide(lesson_id: int, user=Depends(_editor)):
    lesson = _done(_guard(lambda: knowledge.set_visible(lesson_id, False, user["email"])), "Lesson")
    accounts.log(user["id"], "knowledge_hidden", lesson["slug"])
    return lesson


@admin_router.post("/{lesson_id}/show")
def knowledge_show(lesson_id: int, user=Depends(_editor)):
    lesson = _done(_guard(lambda: knowledge.set_visible(lesson_id, True, user["email"])), "Lesson")
    accounts.log(user["id"], "knowledge_shown", lesson["slug"])
    return lesson


@admin_router.delete("/{lesson_id}")
def knowledge_delete(lesson_id: int, user=Depends(_editor)):
    lesson = _done(knowledge.get_admin(lesson_id), "Lesson")
    _guard(lambda: knowledge.delete_draft(lesson_id))
    accounts.log(user["id"], "knowledge_deleted", lesson["slug"])
    return {"deleted": True}


@admin_router.post("/reorder")
def knowledge_reorder(body: OrderIn, user=Depends(_editor)):
    lessons = _guard(lambda: knowledge.reorder(body.ids, user["email"]))
    accounts.log(user["id"], "knowledge_reordered", f"{len(body.ids)} lessons")
    return {"lessons": lessons}


@admin_router.get("/{lesson_id}/versions")
def knowledge_versions(lesson_id: int, user=Depends(_editor)):
    _done(knowledge.get_admin(lesson_id), "Lesson")
    return {"versions": knowledge.versions(lesson_id)}


@admin_router.get("/{lesson_id}/preview")
def knowledge_preview(lesson_id: int, lang: Optional[str] = None, user=Depends(_editor)):
    """The working copy as a reader would see it (not yet approved)."""
    return _done(knowledge.preview(lesson_id, _lang(lang)), "Lesson")


# ------------------------------------------------------------------ Company Category Check (Stage 3)
class CompanyIn(BaseModel):
    company: str = Field(..., min_length=1, max_length=200)
    salary: Optional[str] = Field(None, max_length=30)       # monthly take-home, optional ("85,000", "85k")


def _company_user(user=Depends(require_feature("tools_company"))):
    if not company_visible(user):
        raise HTTPException(404, "The Company Category Check is not switched on.")
    return user


def expected_lenders(list_type: str = lender_lists.COMPANY, product: str = lender_lists.DEFAULT_PRODUCT) -> List[str]:
    """Lenders a partner would expect to see for this loan type, so a lender with no list shows as "List not
    loaded": the loaded programs for the loan type, the KB's files of this kind of list (tagged with that loan type
    or none) and lenders that have had such a list here."""
    from app.rag.policies import programs_for
    from app.services.banker_directory import canonical_lender
    names = {p.lender for p in programs_for(product) if p.lender}
    names |= {f["bank"] for f in lender_lists.kb_files(list_type)
              if f["bank"] and (f["product"] or lender_lists.DEFAULT_PRODUCT) == product}
    names |= {x["lender"] for x in lender_lists.lists(list_type) if x["product"] == product}
    return sorted({canonical_lender(n)[0] for n in names if n}, key=str.lower)


@router.post("/company")
def company_check(body: CompanyIn, user=Depends(_company_user)):
    """Each lender's active company list on this employer; code only, no charge. The salary is only compared with
    each lender's minimum here: it is not stored or logged."""
    salary = None
    if body.salary not in (None, ""):
        problems: List[str] = []
        salary = tools_calc._amount(body.salary, "Take-home salary", problems)
        if problems:
            raise HTTPException(422, {"code": "tool_input", "problems": problems, "message": problems[0]})
    try:
        return lender_lists.check_company(body.company, salary, lenders=expected_lenders())
    except lender_lists.ListError as e:
        raise HTTPException(422, {"code": "tool_input", "problems": e.problems, "message": e.problems[0]})


# ------------------------------------------------------------------ Bank-wise PIN Code List (Stage 4)
class PinIn(BaseModel):
    pin: str = Field(..., min_length=1, max_length=12)
    product: str = Field(lender_lists.DEFAULT_PRODUCT, max_length=80)


class PinLenderIn(BaseModel):
    lender: str = Field(..., min_length=1, max_length=120)
    product: str = Field(lender_lists.DEFAULT_PRODUCT, max_length=80)
    q: str = Field(..., max_length=60)


def _pincode_user(user=Depends(require_feature("tools_pincode"))):
    if not pincode_visible(user):
        raise HTTPException(404, "The PIN Code List is not switched on.")
    return user


def _list_error(e):
    return HTTPException(422, {"code": "tool_input", "problems": e.problems, "message": e.problems[0]})


@router.get("/pincode/options")
def pincode_options(product: str = Query(lender_lists.DEFAULT_PRODUCT, max_length=80), user=Depends(_pincode_user)):
    """The loan types with a PIN list loaded, and the lenders with one (for the "By lender" view)."""
    from app.services import pin_lists
    return {"products": pin_lists.products(), "lenders": pin_lists.active_lenders(product)}


@router.post("/pincode")
def pincode_check(body: PinIn, user=Depends(_pincode_user)):
    """Each lender's active PIN lists on this PIN, the place (India Post, cached), and lenders with no list loaded.
    Code only, no charge."""
    from app.services import pin_lists, places
    pin = pin_lists.clean_pin(body.pin)
    if not pin:
        raise _list_error(lender_lists.ListError(["Type a 6-digit PIN code."]))
    try:
        place = places.pin_place(pin)
    except Exception:                                # the place is a convenience: the lists answer without it
        place = None
    try:
        return pin_lists.check_pin(pin, body.product, lenders=expected_lenders(lender_lists.PIN, body.product),
                                   place=place)
    except lender_lists.ListError as e:
        raise _list_error(e)


@router.post("/pincode/lender")
def pincode_lender(body: PinLenderIn, user=Depends(_pincode_user)):
    """The reverse view: one lender's PIN codes for a city, district, state, branch or PIN prefix."""
    from app.services import pin_lists
    try:
        return pin_lists.lender_pins(body.lender, body.product, body.q)
    except lender_lists.ListError as e:
        raise _list_error(e)
