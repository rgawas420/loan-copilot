"""Admin > Knowledge gaps: lender policy verification requests (KNOWLEDGE_GAPS_PROMPT.md phase 6, Stage 5).

    GET  /api/admin/kg/requests                  the list (?status=open|<STATUS>, lender, loan_type, mine), counts
    GET  /api/admin/kg/requests/meta             statuses, publish routes, staff who can own a request, loan types
    POST /api/admin/kg/requests                  create (lender, loan type, fields, context, gap ids)
    GET  /api/admin/kg/requests/{rid}            one request: gaps, evidence, history, the moves this account may make
    POST /api/admin/kg/requests/{rid}/assign     owner and the RM asked
    POST /api/admin/kg/requests/{rid}/response   the RM's reply, as recorded
    POST /api/admin/kg/requests/{rid}/files      evidence (PDF, Excel, Word)
    GET  /api/admin/kg/requests/{rid}/files/{fid}  an evidence file (each opening is in the activity log)
    POST /api/admin/kg/requests/{rid}/status     a status change; verify / publish / reject / expire: admins only
    GET  /api/admin/kg/regression                the rules suite's latest runs after policy changes (admins)
    GET  /api/admin/kg/summary                   the dashboard (?lender, loan_type, location, gap_type, status) (admins)
    GET  /api/admin/kg/gaps                      the gaps, filtered the same way (admins)
    GET  /api/admin/kg/gaps/{gid}                one gap: where it was met, what it was turned into (admins)
    POST /api/admin/kg/gaps/{gid}/status         resolve, dismiss (reason) or reopen (admins)
    POST /api/admin/kg/gaps/{gid}/convert        into a KB / policy task, facts CSV, retrieval test, golden case (admins)
    POST /api/admin/kg/gaps/{gid}/diagnose       why it is missing: ingestion / retrieval / genuinely missing (admins)

Admins and Support Managers work requests (decision 9); only admins decide. With KNOWLEDGE_GAPS=admin only admins
see any of it; every route 404s with it off.
"""
from typing import List, Optional

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.api.deps import admin_user, support_staff
from app.services import accounts
from app.services import verification_requests as vr

router = APIRouter(prefix="/api/admin/kg")


def _on(user: dict):
    from app.intelligence import lender_status
    if not lender_status.allowed(user):
        raise HTTPException(404, "Not found.")


def _err(e: vr.RequestError):
    return HTTPException(e.status, {"code": e.code, "message": str(e)})


class CreateIn(BaseModel):
    lender: str = Field(min_length=1, max_length=120)
    loan_type: str = Field(default="", max_length=60)
    fields: List[str] = Field(default_factory=list, max_length=vr.MAX_FIELDS)
    context: str = Field(default="", max_length=vr.MAX_TEXT)
    gap_ids: List[int] = Field(default_factory=list, max_length=200)
    owner_id: Optional[int] = None


class AssignIn(BaseModel):
    owner_id: Optional[int] = None
    rm_name: str = Field(default="", max_length=120)
    rm_contact: str = Field(default="", max_length=120)


class ResponseIn(BaseModel):
    response: str = Field(min_length=1, max_length=vr.MAX_TEXT)


class StatusIn(BaseModel):
    status: str
    note: str = Field(default="", max_length=vr.MAX_TEXT)
    via: str = Field(default="", max_length=20)
    ref: str = Field(default="", max_length=200)


@router.get("/requests")
def requests_list(status: str = "open", lender: str = "", loan_type: str = "", mine: bool = False,
                  staff=Depends(support_staff)):
    _on(staff)
    if status and status != "open" and status not in vr.STATUSES:
        raise HTTPException(422, "Unknown status.")
    return {"requests": vr.listing(status, lender, loan_type, staff["id"] if mine else None), "counts": vr.counts(),
            "can_decide": staff["role"] == "admin"}


@router.get("/requests/meta")
def requests_meta(staff=Depends(support_staff)):
    _on(staff)
    from app.services.db import read
    from app.intelligence.bank_compare import SETS
    with read() as c:
        people = [{"id": u["id"], "name": u["name"] or u["email"], "role": u["role"]} for u in c.execute(
            "SELECT id, name, email, role FROM users WHERE role IN ('admin', 'support_manager') AND active=1 "
            "ORDER BY name")]
    return {"statuses": vr.STATUSES, "publish_via": vr.PUBLISH_VIA, "staff": people, "loan_types": sorted(SETS),
            "can_decide": staff["role"] == "admin"}


@router.post("/requests")
def requests_create(body: CreateIn, staff=Depends(support_staff)):
    _on(staff)
    try:
        return vr.create(staff, body.lender, body.loan_type, body.fields, body.context, body.gap_ids,
                         owner_id=body.owner_id)
    except vr.RequestError as e:
        raise _err(e)


@router.get("/requests/{rid}")
def requests_get(rid: str, staff=Depends(support_staff)):
    _on(staff)
    try:
        return vr.get(rid, staff)
    except vr.RequestError as e:
        raise _err(e)


@router.post("/requests/{rid}/assign")
def requests_assign(rid: str, body: AssignIn, staff=Depends(support_staff)):
    _on(staff)
    try:
        return vr.assign(rid, staff, body.owner_id, body.rm_name, body.rm_contact)
    except vr.RequestError as e:
        raise _err(e)


@router.post("/requests/{rid}/response")
def requests_response(rid: str, body: ResponseIn, staff=Depends(support_staff)):
    _on(staff)
    try:
        return vr.record_response(rid, staff, body.response)
    except vr.RequestError as e:
        raise _err(e)


@router.post("/requests/{rid}/files")
def requests_file(rid: str, file: UploadFile = File(...), staff=Depends(support_staff)):
    _on(staff)
    try:
        return vr.add_file(rid, staff, file.filename or "", file.file)
    except vr.RequestError as e:
        raise _err(e)


@router.get("/requests/{rid}/files/{fid}")
def requests_file_get(rid: str, fid: str, staff=Depends(support_staff)):
    _on(staff)
    f = vr.file_path(rid, fid)
    if not f:
        raise HTTPException(404, "No file.")
    accounts.log(staff["id"], "kg_evidence_opened", f"request={rid}, file={fid}")
    path, name, mime = f
    return FileResponse(path, media_type=mime, filename=name, headers={"Cache-Control": "no-store",
                                                                        "X-Content-Type-Options": "nosniff"})


@router.post("/requests/{rid}/status")
def requests_status(rid: str, body: StatusIn, staff=Depends(support_staff)):
    _on(staff)
    try:
        return vr.move(rid, staff, body.status, body.note, body.via, body.ref)
    except vr.RequestError as e:
        raise _err(e)


@router.get("/regression")
def regression(admin=Depends(admin_user)):
    _on(admin)
    from app.services import rules_regression
    return {"runs": rules_regression.history(10)}


# ------------------------------------------------------------------ the dashboard and gaps (Stage 6, admins only)
def _filters(lender: str, loan_type: str, location: str, gap_type: str, status: str) -> dict:
    from app.services import knowledge_gaps as kg
    if gap_type and gap_type not in kg.GAP_TYPES:
        raise HTTPException(422, "Unknown gap type.")
    if status and status not in kg.STATUSES:
        raise HTTPException(422, "Unknown status.")
    return {"lender": lender.strip()[:120], "loan_type": loan_type.strip()[:60], "location": location.strip()[:80],
            "gap_type": gap_type, "status": status}


class GapStatusIn(BaseModel):
    status: str
    note: str = Field(default="", max_length=300)


class ConvertIn(BaseModel):
    kind: str


@router.get("/summary")
def summary(lender: str = "", loan_type: str = "", location: str = "", gap_type: str = "", status: str = "",
            admin=Depends(admin_user)):
    _on(admin)
    from app.services import kg_dashboard
    return kg_dashboard.summary(_filters(lender, loan_type, location, gap_type, status))


@router.get("/gaps")
def gaps(lender: str = "", loan_type: str = "", location: str = "", gap_type: str = "", status: str = "",
         admin=Depends(admin_user)):
    _on(admin)
    from app.services import kg_dashboard
    from app.services import knowledge_gaps as kg
    return {"gaps": kg_dashboard.gap_list(_filters(lender, loan_type, location, gap_type, status)),
            "types": kg.TYPE_LABELS, "statuses": kg.STATUSES, "conversions": kg_dashboard.CONVERSIONS}


@router.get("/gaps/{gid}")
def gap(gid: int, admin=Depends(admin_user)):
    _on(admin)
    from app.services import kg_dashboard
    try:
        return kg_dashboard.gap(gid)
    except kg_dashboard.ConvertError as e:
        raise HTTPException(e.status, str(e))


@router.post("/gaps/{gid}/status")
def gap_status(gid: int, body: GapStatusIn, admin=Depends(admin_user)):
    _on(admin)
    from app.services import kg_dashboard
    try:
        return kg_dashboard.set_status(gid, admin, body.status, body.note)
    except kg_dashboard.ConvertError as e:
        raise HTTPException(e.status, str(e))


@router.post("/gaps/{gid}/diagnose")
def gap_diagnose(gid: int, admin=Depends(admin_user)):
    """Why the policy is missing: ingestion, retrieval or genuinely missing (Stage 7). Runs the search, no model call."""
    _on(admin)
    from app.services import kg_diagnosis
    try:
        out = kg_diagnosis.diagnose(gid)
    except LookupError as e:
        raise HTTPException(404, str(e))
    accounts.log(admin["id"], "kg_gap_diagnosed", f"gap={gid}: {out['result']}")
    return out


@router.post("/gaps/{gid}/convert")
def gap_convert(gid: int, body: ConvertIn, admin=Depends(admin_user)):
    _on(admin)
    from app.services import answer_log, kg_dashboard
    try:
        return kg_dashboard.convert(gid, admin, body.kind)
    except kg_dashboard.ConvertError as e:
        raise HTTPException(e.status, str(e))
    except answer_log.QualityError as e:
        raise HTTPException(e.code, str(e))
