"""Admin > Content > Lender lists (PARTNER_TOOLS_PROMPT.md Stages 3 and 4): import a lender's company list or PIN
list from an upload or a knowledge-base file, check it, approve it as the lender's active version, restore or
withdraw a version. All admin-only; company lists are 404 while TOOL_COMPANY_CATEGORY is off, PIN lists while
TOOL_PINCODE is off. Every change is in the activity log."""
from typing import Dict, Literal, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field

from app.api.deps import admin_user
from app.core.config import get_settings
from app.services import accounts, lender_lists, pin_lists

ListType = Literal["company", "pin"]

router = APIRouter(prefix="/api/admin/lender-lists")


def _editor(user=Depends(admin_user)):
    if lender_lists.company_mode() == "off" and lender_lists.pin_mode() == "off":
        raise HTTPException(404, "Lender lists are not switched on.")
    return user


def _type_on(list_type: str):
    if lender_lists.mode_for(list_type) == "off":
        what = "PIN lists" if list_type == lender_lists.PIN else "Company lists"
        raise HTTPException(404, f"{what} are not switched on.")


def _typed(list_id: int, sample: int = 0) -> dict:
    """The list, when its type is switched on (404 otherwise, as for a list that does not exist)."""
    lst = _done(lender_lists.get_list(list_id, sample=sample))
    _type_on(lst["list_type"])
    if lst["list_type"] == lender_lists.PIN:
        lst["summary"] = pin_lists.summary(lst)
    return lst


def _guard(fn):
    try:
        return fn()
    except lender_lists.ListError as e:
        raise HTTPException(422, {"code": "list_input", "problems": e.problems, "message": e.problems[0]})


def _done(result):
    if result is None:
        raise HTTPException(404, "List not found.")
    return result


class PreviewIn(BaseModel):
    list_type: ListType = "company"
    token: str = Field("", max_length=40)
    kb_path: str = Field("", max_length=600)
    sheet: str = Field("", max_length=200)
    header_row: Optional[int] = Field(None, ge=-1, le=40)      # -1: no header row (PIN lists)


class ImportIn(PreviewIn):
    header_row: int = Field(0, ge=-1, le=40)
    mapping: Dict[str, Optional[int]]
    lender: str = Field(..., max_length=120)
    product: str = Field(lender_lists.DEFAULT_PRODUCT, max_length=80)
    kind: str = Field("", max_length=20)
    list_date: Optional[str] = Field(None, max_length=10)
    min_salary: Dict[str, Optional[str]] = Field(default_factory=dict)
    note: str = Field("", max_length=500)


class DraftIn(BaseModel):
    lender: Optional[str] = Field(None, max_length=120)
    product: Optional[str] = Field(None, max_length=80)
    kind: Optional[str] = Field(None, max_length=20)
    list_date: Optional[str] = Field(None, max_length=10)
    min_salary: Optional[Dict[str, Optional[str]]] = None
    note: Optional[str] = Field(None, max_length=500)


@router.get("/status")
def status(user=Depends(admin_user)):
    """Whether the admin tab shows (off / admin / on), and each list type's switch."""
    company, pin = lender_lists.company_mode(), lender_lists.pin_mode()
    return {"mode": "on" if "on" in (company, pin) else "admin" if "admin" in (company, pin) else "off",
            "company": company, "pin": pin}


@router.get("")
def listing(list_type: ListType = Query("company"), user=Depends(_editor)):
    _type_on(list_type)
    return {"list_type": list_type, "lists": lender_lists.lists(list_type), "kb_files": lender_lists.kb_files(list_type),
            "kinds": list(lender_lists.PIN_KINDS if list_type == "pin" else lender_lists.KINDS),
            "mode": lender_lists.mode_for(list_type), "company": lender_lists.company_mode(),
            "pin": lender_lists.pin_mode(), "max_mb": get_settings().kb_upload_max_mb}


@router.post("/upload")
async def upload(file: UploadFile = File(...), list_type: ListType = Query("company"), user=Depends(_editor)):
    _type_on(list_type)
    limit = get_settings().kb_upload_max_mb * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, f"The file is larger than {get_settings().kb_upload_max_mb} MB.")
    token = _guard(lambda: lender_lists.stage_upload(file.filename or "", data))
    return _guard(lambda: lender_lists.preview(token=token, list_type=list_type))


@router.post("/preview")
def preview(body: PreviewIn, user=Depends(_editor)):
    _type_on(body.list_type)
    return _guard(lambda: lender_lists.preview(body.token, body.kb_path, body.sheet, body.header_row, body.list_type))


@router.post("/import")
def import_list(body: ImportIn, user=Depends(_editor)):
    _type_on(body.list_type)
    common = dict(token=body.token, kb_path=body.kb_path, sheet=body.sheet, header_row=body.header_row,
                  mapping=body.mapping, lender=body.lender, product=body.product, kind=body.kind,
                  list_date=body.list_date, note=body.note, by=user["email"])
    if body.list_type == "pin":
        lst = _guard(lambda: pin_lists.import_pin_list(**common))
    else:
        if body.header_row < 0:
            raise HTTPException(422, {"code": "list_input", "problems": ["Choose the header row."],
                                      "message": "Choose the header row."})
        lst = _guard(lambda: lender_lists.import_company_list(**common, min_salary=body.min_salary))
    accounts.log(user["id"], "lender_list_imported",
                 f"{body.list_type} {lst['lender']} {lst['product']}: {lst['rows']} rows (draft)")
    return _typed(lst["id"], sample=20)


@router.get("/{list_id}")
def detail(list_id: int, user=Depends(_editor)):
    return _typed(list_id, sample=20)


@router.put("/{list_id}")
def update(list_id: int, body: DraftIn, user=Depends(_editor)):
    _typed(list_id)
    data = body.model_dump(exclude_none=True)
    lst = _done(_guard(lambda: lender_lists.update_draft(list_id, data, user["email"])))
    accounts.log(user["id"], "lender_list_edited", f"{lst['lender']} {lst['product']} draft")
    return lst


def _act(list_id: int, user, fn, action: str):
    _typed(list_id)
    lst = _done(_guard(lambda: fn(list_id, user["email"])))
    accounts.log(user["id"], f"lender_list_{action}", f"{lst['lender']} {lst['product']} v{lst['version']}")
    return lst


@router.post("/{list_id}/approve")
def approve(list_id: int, user=Depends(_editor)):
    return _act(list_id, user, lender_lists.approve, "approved")


@router.post("/{list_id}/reject")
def reject(list_id: int, user=Depends(_editor)):
    return _act(list_id, user, lender_lists.reject, "rejected")


@router.post("/{list_id}/restore")
def restore(list_id: int, user=Depends(_editor)):
    return _act(list_id, user, lender_lists.restore, "restored")


@router.post("/{list_id}/withdraw")
def withdraw(list_id: int, user=Depends(_editor)):
    return _act(list_id, user, lender_lists.withdraw, "withdrawn")


@router.post("/{list_id}/copy")
def copy(list_id: int, user=Depends(_editor)):
    return _act(list_id, user, lender_lists.copy_as_draft, "copied")
