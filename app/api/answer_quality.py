"""Answer monitoring API (app/services/answer_log.py): the admins' Answer quality tab, and the partner notice.

Admin routes need a signed-in admin, never the shared ADMIN_API_KEY: opening an answer, exporting, reviewing and
changing settings are written to the activity log under that admin. Partners only read the notice and acknowledge
it; nothing is recorded for a partner before they have."""
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field

from app.api.deps import admin_user, current_user
from app.services import answer_log as al

router = APIRouter(prefix="/api")


def _call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except al.QualityError as e:
        raise HTTPException(e.code, str(e))


# ------------------------------------------------------------------ partner: the monitoring notice
class AckIn(BaseModel):
    version: int = Field(ge=1)


@router.get("/monitoring/notice")
def notice(user=Depends(current_user)):
    return al.notice_for(user["id"])


@router.post("/monitoring/notice/ack")
def acknowledge(body: AckIn, user=Depends(current_user)):
    return _call(al.acknowledge, user["id"], body.version)


# ------------------------------------------------------------------ admin: settings
class SettingsIn(BaseModel):
    enabled: Optional[bool] = None
    doc_chat: Optional[bool] = None
    retention_days: Optional[int] = None
    notice_text: Optional[str] = Field(default=None, max_length=3000)
    judge_enabled: Optional[bool] = None
    judge_sample_pct: Optional[int] = None
    judge_monthly_limit: Optional[int] = None
    judge_doc_chat: Optional[bool] = None
    judge_provider_ack: Optional[bool] = None


def _settings_view():
    from app.core.config import get_settings
    s = al.settings()
    return {**s, "active": al.active(s), "notice_approved": al.notice_approved(s),
            "judged_this_month": al.judged_this_month(), "judge_provider": get_settings().eval_judge_provider,
            "limits": al.LIMITS}


@router.get("/admin/quality/settings")
def get_settings_(user=Depends(admin_user)):
    return _settings_view()


@router.put("/admin/quality/settings")
def put_settings(body: SettingsIn, user=Depends(admin_user)):
    _call(al.update_settings, user, body.model_dump(exclude_none=True))
    return _settings_view()


@router.post("/admin/quality/import-saved")
def import_saved(user=Depends(admin_user)):
    """Partners' saved New Chat answers from before monitoring was on (redacted; within the retention period)."""
    return al.import_saved_chats(user)


# ------------------------------------------------------------------ admin: overview, list, detail
@router.get("/admin/quality/overview")
def overview(days: int = Query(default=30, ge=1, le=365), user=Depends(admin_user)):
    return {**al.overview(days), "active": al.active(), "labels": {"review": al.REVIEW, "sources": al.SOURCES,
                                                                   "tasks": al.TASK_KINDS}}


def _filters(date_from: str = "", date_to: str = "", source: str = "", kind: str = "", loan_type: str = "",
             lender: str = Query(default="", max_length=80), review_status: str = "", provider: str = "",
             language: str = "", answer_language: str = Query(default="", max_length=12), signal: str = "",
             user_id: Optional[int] = None, q: str = Query(default="", max_length=200)) -> dict:
    return {"date_from": date_from, "date_to": date_to, "source": source, "kind": kind, "loan_type": loan_type,
            "lender": lender, "review_status": review_status, "provider": provider, "language": language,
            "answer_language": answer_language, "signal": signal, "user_id": user_id, "q": q}


@router.get("/admin/quality/answers")
def answers(f: dict = Depends(_filters), offset: int = Query(default=0, ge=0), limit: int = Query(default=50, ge=1, le=200),
            user=Depends(admin_user)):
    return _call(al.answers, f, offset, limit)


@router.get("/admin/quality/answers.csv")
def export(f: dict = Depends(_filters), user=Depends(admin_user)):
    return Response(_call(al.export_csv, f, user), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="answer-log.csv"', "Cache-Control": "no-store"})


@router.get("/admin/quality/answers/{rid}")
def answer(rid: int, user=Depends(admin_user)):
    return _call(al.answer, rid, user)


# ------------------------------------------------------------------ admin: review and corrections
class ReviewIn(BaseModel):
    ids: List[int] = Field(min_length=1, max_length=500)
    status: Literal[tuple(al.REVIEW)]
    note: str = Field(default="", max_length=2000)
    corrected_answer: Optional[str] = Field(default=None, max_length=8000)


@router.post("/admin/quality/review")
def review(body: ReviewIn, user=Depends(admin_user)):
    return {"updated": _call(al.review, body.ids, user, body.status, body.note, body.corrected_answer)}


class GoldenIn(BaseModel):
    reference_answer: str = Field(default="", max_length=8000)
    expected_answer: str = Field(default="", max_length=500)
    expected_document: str = Field(default="", max_length=500)
    expected_page: Optional[int] = None
    category: str = Field(default="", max_length=60)
    loan_type: str = Field(default="", max_length=60)


@router.post("/admin/quality/answers/{rid}/golden")
def golden(rid: int, body: GoldenIn, user=Depends(admin_user)):
    try:
        return _call(al.to_golden, rid, user, body.model_dump())
    except ValueError as e:
        raise HTTPException(400, str(e))


class TaskIn(BaseModel):
    kind: Literal[tuple(al.TASK_KINDS)]
    title: str = Field(min_length=1, max_length=200)
    detail: str = Field(default="", max_length=4000)
    lender: str = Field(default="", max_length=80)
    loan_type: str = Field(default="", max_length=60)
    kb_path: str = Field(default="", max_length=500)
    answer_id: Optional[int] = None


@router.get("/admin/quality/tasks")
def tasks(status: str = "", kind: str = "", user=Depends(admin_user)):
    return {"tasks": al.tasks(status, kind)}


@router.post("/admin/quality/tasks")
def create_task(body: TaskIn, user=Depends(admin_user)):
    return _call(al.create_task, user, body.kind, body.title, body.detail, body.lender, body.loan_type, body.kb_path,
                 body.answer_id)


class TaskPatch(BaseModel):
    status: Literal["open", "done"]


@router.patch("/admin/quality/tasks/{tid}")
def set_task(tid: int, body: TaskPatch, user=Depends(admin_user)):
    return _call(al.set_task, tid, user, body.status)


# ------------------------------------------------------------------ admin: grouped questions
@router.get("/admin/quality/groups")
def groups(kind: str = "unanswered", days: int = Query(default=30, ge=1, le=365), show_fixed: bool = False,
           user=Depends(admin_user)):
    return {"groups": _call(al.groups, kind, days, 100, show_fixed)}


class FixedIn(BaseModel):
    group_key: str = Field(min_length=1, max_length=200)
    note: str = Field(default="", max_length=1000)
    kb_path: str = Field(default="", max_length=500)
    fixed: bool = True


@router.post("/admin/quality/groups/fixed")
def mark_fixed(body: FixedIn, user=Depends(admin_user)):
    return _call(al.mark_fixed, body.group_key, user, body.note, body.kb_path, body.fixed)
