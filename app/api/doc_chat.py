"""Document Chat API: the user's chats over their own uploaded documents (app/services/doc_chat_store.py).

Every route needs a signed-in user and acts only on that user's chats and files (the store filters by owner);
an unknown or someone else's id is "not found". The whole API answers 404 when DOC_CHAT_ENABLED is off."""
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field

from app.api.deps import admin_user, current_user
from app.core.config import get_settings
from app.services import doc_chat_process as process, doc_chat_store as store

router = APIRouter(prefix="/api/doc-chat")


def enabled():
    if not get_settings().doc_chat_enabled:
        raise HTTPException(404, "Document Chat is not enabled.")


def _call(fn, *args):
    try:
        return fn(*args)
    except store.DocChatError as e:
        raise HTTPException(e.code, str(e))


class SessionIn(BaseModel):
    title: str = Field(default="", max_length=120)


class RetainIn(BaseModel):
    retain: bool


@router.get("/config", dependencies=[Depends(enabled)])
def config(user=Depends(current_user)):
    s = get_settings()
    return {"retention_hours": s.doc_chat_retention_hours, "max_file_mb": s.doc_chat_max_file_mb,
            "max_pages": s.doc_chat_max_pages, "max_files": s.doc_chat_max_files,
            "retained_quota_mb": s.doc_chat_retained_quota_mb, "extensions": sorted(store.allowed_extensions())}


@router.get("/sessions", dependencies=[Depends(enabled)])
def sessions(user=Depends(current_user)):
    return {"sessions": store.list_sessions(user["id"])}


@router.post("/sessions", dependencies=[Depends(enabled)])
def create(body: SessionIn, user=Depends(current_user)):
    return store.create_session(user["id"], body.title)


@router.get("/sessions/{sid}", dependencies=[Depends(enabled)])
def session(sid: str, user=Depends(current_user)):
    return _call(store.get_session, user["id"], sid)


@router.patch("/sessions/{sid}", dependencies=[Depends(enabled)])
def rename(sid: str, body: SessionIn, user=Depends(current_user)):
    return _call(store.rename_session, user["id"], sid, body.title)


@router.delete("/sessions/{sid}", dependencies=[Depends(enabled)])
def delete(sid: str, user=Depends(current_user)):
    _call(store.delete_session, user["id"], sid)
    return {"ok": True}


@router.post("/sessions/{sid}/files", dependencies=[Depends(enabled)])
def upload(sid: str, file: UploadFile = File(...), user=Depends(current_user)):
    """The upload is copied to the chat's temporary folder in pieces (checked and size-limited as it goes), then
    read in the background: poll the chat for its status."""
    f = _call(store.add_file, user["id"], sid, file.filename or "", file.file)
    if f["status"] == "uploaded":
        process.enqueue(f["id"])
    return f


@router.post("/sessions/{sid}/files/{fid}/retry", dependencies=[Depends(enabled)])
def retry(sid: str, fid: str, user=Depends(current_user)):
    f = _call(store.retry_file, user["id"], sid, fid)
    if f["status"] == "uploaded":
        process.enqueue(f["id"])
    return f


@router.delete("/sessions/{sid}/files/{fid}", dependencies=[Depends(enabled)])
def remove(sid: str, fid: str, user=Depends(current_user)):
    _call(store.remove_file, user["id"], sid, fid)
    return {"ok": True}


@router.post("/sessions/{sid}/files/{fid}/retain", dependencies=[Depends(enabled)])
def retain(sid: str, fid: str, body: RetainIn, user=Depends(current_user)):
    return _call(store.set_retained, user["id"], sid, fid, body.retain)


@router.post("/sessions/{sid}/saved/{fid}", dependencies=[Depends(enabled)])
def attach_saved(sid: str, fid: str, user=Depends(current_user)):
    return _call(store.attach_saved, user["id"], sid, fid)


@router.get("/library", dependencies=[Depends(enabled)])
def library(user=Depends(current_user)):
    return store.library(user["id"])


@router.delete("/library/{fid}", dependencies=[Depends(enabled)])
def delete_saved(fid: str, user=Depends(current_user)):
    _call(store.delete_saved, user["id"], fid)
    return {"ok": True}


# ------------------------------------------------------------------ admin
@router.get("/admin/storage")
def admin_storage(_=Depends(admin_user)):
    return store.storage_report()


@router.post("/admin/cleanup")
def admin_cleanup(_=Depends(admin_user)):
    return store.sweep()
