"""A loan case's documents: partners upload per document row; admins verify or reject (app/services/case_documents.py)."""
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

from app.api.deps import admin_user, current_user, require_feature
from app.services import accounts

# every route needs the case_documents permission (staff always have it; never a Banking Partner)
router = APIRouter(prefix="/api", dependencies=[Depends(require_feature("case_documents"))])


def _call(fn, *a, **k):
    from app.services.case_documents import DocumentError
    try:
        return fn(*a, **k)
    except DocumentError as e:
        raise HTTPException(e.code, str(e))


@router.post("/case-documents")
async def document_upload(file: UploadFile = File(...), case_ref: str = Form(...), doc_key: str = Form(...),
                          conversation_id: Optional[str] = Form(default=None), user=Depends(current_user)):
    from fastapi.concurrency import run_in_threadpool
    from app.services import case_documents
    out = await run_in_threadpool(_call, case_documents.upload, user, case_ref, doc_key, file.filename, file.file,
                                  conversation_id)
    accounts.log(user["id"], "case_document_uploaded", doc_key)
    return out


@router.get("/case-documents")
def documents_for_case(case_ref: str, user=Depends(current_user)):
    from app.services import case_documents
    return {"documents": case_documents.for_case(user["id"], case_ref[:64])}


@router.delete("/case-documents/{did}")
def document_remove(did: str, user=Depends(current_user)):
    from app.services import case_documents
    out = _call(case_documents.remove, user["id"], did)
    accounts.log(user["id"], "case_document_removed", did)
    return out


@router.get("/case-documents/{did}/file")
def document_file(did: str, user=Depends(current_user)):
    """The uploaded file, to the partner who uploaded it or an admin (an admin's view is logged)."""
    from fastapi.responses import FileResponse
    from app.services import case_documents
    path, mime, name = _call(case_documents.file_for, did, user)
    if user.get("role") == "admin":
        accounts.log(user["id"], "case_document_viewed", did)
    return FileResponse(path, media_type=mime, filename=name,
                        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
                        content_disposition_type="inline" if mime.startswith(("image/", "application/pdf")) else "attachment")


class ReviewIn(BaseModel):
    status: str = Field(pattern="^(verified|rejected|pending)$")
    reason: str = Field(default="", max_length=500)


@router.get("/admin/case-documents")
def documents_queue(status: str = "pending", _=Depends(admin_user)):
    from app.services import case_documents
    return {"documents": case_documents.queue(status), "counts": case_documents.counts()}


@router.post("/admin/case-documents/{did}/review")
def document_review(did: str, body: ReviewIn, admin=Depends(admin_user)):
    from app.services import case_documents
    out = _call(case_documents.review, did, admin, body.status, body.reason)
    accounts.log(admin["id"], "case_document_reviewed", f"{did} {body.status}")
    return out
