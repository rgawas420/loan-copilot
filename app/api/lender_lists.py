"""Admin > Content > Lender lists (PARTNER_TOOLS_PROMPT.md Stage 3): import a lender's company list from an upload
or a knowledge-base file, check it, approve it as the lender's active version, restore or withdraw a version.
All admin-only, and 404 while TOOL_COMPANY_CATEGORY is off. Every change is in the activity log."""
from typing import Dict, Optional

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field

from app.api.deps import admin_user
from app.core.config import get_settings
from app.services import accounts, lender_lists

router = APIRouter(prefix="/api/admin/lender-lists")


def _editor(user=Depends(admin_user)):
    if lender_lists.company_mode() == "off":
        raise HTTPException(404, "Lender lists are not switched on.")
    return user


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
    token: str = Field("", max_length=40)
    kb_path: str = Field("", max_length=600)
    sheet: str = Field("", max_length=200)
    header_row: Optional[int] = Field(None, ge=0, le=40)


class ImportIn(PreviewIn):
    header_row: int = Field(0, ge=0, le=40)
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
    """Whether the admin tab shows (off / admin / on)."""
    return {"mode": lender_lists.company_mode()}


@router.get("")
def listing(user=Depends(_editor)):
    return {"lists": lender_lists.lists(), "kb_files": lender_lists.kb_files(), "kinds": list(lender_lists.KINDS),
            "mode": lender_lists.company_mode(), "max_mb": get_settings().kb_upload_max_mb}


@router.post("/upload")
async def upload(file: UploadFile = File(...), user=Depends(_editor)):
    limit = get_settings().kb_upload_max_mb * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, f"The file is larger than {get_settings().kb_upload_max_mb} MB.")
    token = _guard(lambda: lender_lists.stage_upload(file.filename or "", data))
    return _guard(lambda: lender_lists.preview(token=token))


@router.post("/preview")
def preview(body: PreviewIn, user=Depends(_editor)):
    return _guard(lambda: lender_lists.preview(body.token, body.kb_path, body.sheet, body.header_row))


@router.post("/import")
def import_list(body: ImportIn, user=Depends(_editor)):
    lst = _guard(lambda: lender_lists.import_company_list(
        token=body.token, kb_path=body.kb_path, sheet=body.sheet, header_row=body.header_row, mapping=body.mapping,
        lender=body.lender, product=body.product, kind=body.kind, list_date=body.list_date,
        min_salary=body.min_salary, note=body.note, by=user["email"]))
    accounts.log(user["id"], "lender_list_imported", f"{lst['lender']} {lst['product']}: {lst['rows']} rows (draft)")
    return lender_lists.get_list(lst["id"], sample=20)


@router.get("/{list_id}")
def detail(list_id: int, user=Depends(_editor)):
    return _done(lender_lists.get_list(list_id, sample=20))


@router.put("/{list_id}")
def update(list_id: int, body: DraftIn, user=Depends(_editor)):
    data = body.model_dump(exclude_none=True)
    lst = _done(_guard(lambda: lender_lists.update_draft(list_id, data, user["email"])))
    accounts.log(user["id"], "lender_list_edited", f"{lst['lender']} {lst['product']} draft")
    return lst


def _act(list_id: int, user, fn, action: str):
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
