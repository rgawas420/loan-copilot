"""Admin console: RAG quality. Answer traces, the test bench with stage-by-stage diagnosis, golden tests and
the configuration every answer is produced with."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.deps import admin_user, support_staff
from app.services import accounts, rag_debug

router = APIRouter(prefix="/api/admin/rag")


class TestIn(BaseModel):
    question: str = Field(min_length=2, max_length=2000)
    loan_type: Optional[str] = None
    expected_answer: str = Field(default="", max_length=500)
    expected_document: str = Field(default="", max_length=300)
    expected_page: Optional[int] = Field(default=None, ge=1)


class GoldenIn(BaseModel):
    question: str = Field(min_length=2, max_length=2000)
    expected_answer: str = Field(default="", max_length=500)
    expected_document: str = Field(default="", max_length=300)
    expected_page: Optional[int] = Field(default=None, ge=1)
    loan_type: Optional[str] = Field(default=None, max_length=60)
    notes: str = Field(default="", max_length=1000)
    active: bool = True
    category: str = Field(default="", max_length=60)
    reference_answer: str = Field(default="", max_length=5000)
    history: str = Field(default="", max_length=4000)        # earlier user questions, one per line
    approved_by: str = Field(default="", max_length=120)


@router.get("/config")
def rag_config(_=Depends(admin_user)):
    cfg = rag_debug.config()
    g = rag_debug.gate_current()
    return {"config": cfg, "hash": rag_debug.config_hash(cfg), "last_run_hash": rag_debug.last_config_hash(),
            "gate": {k: g.get(k) for k in ("verdict", "reasons", "run_id", "baseline_id")}}


@router.get("/traces")
def rag_traces(q: str = "", only: str = "", limit: int = 100, _=Depends(admin_user)):
    return {"traces": rag_debug.traces(min(max(limit, 1), 500), q.strip(), only)}


@router.get("/traces/{tid}")
def rag_trace(tid: str, expected_answer: str = "", expected_document: str = "", expected_page: Optional[int] = None,
              _=Depends(admin_user)):
    t = rag_debug.trace(tid)
    if t is None:
        raise HTTPException(404, "Trace not found.")
    t["diagnosis"] = rag_debug.diagnose(t["data"], expected_answer, expected_document, expected_page)
    return t


@router.post("/test")
def rag_test(body: TestIn, admin=Depends(admin_user)):
    """Run a question through the full pipeline (not saved to any chat) and compare it with the expectation."""
    from app.rag import chat
    try:
        res = chat.run("kb", body.question, loan_type=body.loan_type or None, user_id=admin["id"], origin="test",
                       require_llm=False)
    except Exception as e:
        raise HTTPException(502, f"The pipeline failed: {type(e).__name__}: {e}"[:300])
    ev = rag_debug.evaluate(res, body.expected_answer, body.expected_document, body.expected_page)
    return {"answer": res["answer"], "sources": res["sources"], "unsupported_figures": res["unsupported_figures"],
            "not_found": res["not_found"], "llm_skipped": res["llm_skipped"], "evaluation": ev,
            "trace_id": res["trace_id"], "trace": res["trace"],
            "diagnosis": rag_debug.diagnose(res["trace"], body.expected_answer, body.expected_document, body.expected_page)}


@router.get("/golden")
def golden_list(_=Depends(admin_user)):
    return {"tests": rag_debug.golden_list(), "runs": rag_debug.runs(), "state": rag_debug.state}


@router.post("/golden")
def golden_create(body: GoldenIn, admin=Depends(admin_user)):
    item = rag_debug.golden_save({**body.model_dump(), "active": int(body.active)})
    accounts.log(admin["id"], "rag_golden_saved", body.question[:200])
    return item


@router.put("/golden/{gid}")
def golden_update(gid: int, body: GoldenIn, admin=Depends(admin_user)):
    try:
        item = rag_debug.golden_save({**body.model_dump(), "active": int(body.active)}, gid)
    except LookupError as e:
        raise HTTPException(404, str(e))
    accounts.log(admin["id"], "rag_golden_saved", body.question[:200])
    return item


@router.delete("/golden/{gid}")
def golden_delete(gid: int, admin=Depends(admin_user)):
    if not rag_debug.golden_delete(gid):
        raise HTTPException(404, "Test not found.")
    accounts.log(admin["id"], "rag_golden_deleted", str(gid))
    return {"deleted": gid}


@router.post("/golden/run")
def golden_run(admin=Depends(admin_user)):
    if rag_debug.state["running"]:
        raise HTTPException(409, "A golden-test run is already in progress.")
    if not rag_debug.run_golden_async("manual"):
        raise HTTPException(400, "Add at least one active golden test first.")
    accounts.log(admin["id"], "rag_golden_run", "manual")
    return {"started": True}


# ------------------------------------------------------------------ answer feedback review (FEEDBACK_REVIEW.md)
# Admins do everything; Support Managers (support_staff) can read the queue, write notes, ask the partner and tell
# them it is fixed, but not change a status, triage, re-run or add golden tests.
class FeedbackReview(BaseModel):
    status: str = Field(pattern="^(new|confirmed|dismissed)$")
    note: str = Field(default="", max_length=2000)


class FeedbackStatusIn(BaseModel):
    status: str = Field(max_length=30)
    note: str = Field(default="", max_length=2000)
    dismiss_reason: str = Field(default="", max_length=40)
    duplicate_of: Optional[int] = None
    root_cause: str = Field(default="", max_length=40)
    fix_type: str = Field(default="", max_length=40)


class FeedbackTriageIn(BaseModel):
    assignee: Optional[int] = None
    priority: Optional[str] = Field(default=None, max_length=10)
    root_cause: Optional[str] = Field(default=None, max_length=40)
    fix_type: Optional[str] = Field(default=None, max_length=40)
    lender: Optional[str] = Field(default=None, max_length=120)


class FeedbackTextIn(BaseModel):
    text: str = Field(default="", max_length=5000)


class FeedbackBulkIn(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=500)
    action: str = Field(pattern="^(assign|priority|dismiss|duplicate)$")
    value: Optional[str] = Field(default=None, max_length=40)
    note: str = Field(default="", max_length=2000)


def _fb_call(fn, *args, **kwargs):
    from app.services import feedback as fb
    try:
        return fn(*args, **kwargs)
    except fb.FeedbackError as e:
        raise HTTPException(e.code, str(e))


def _fb_filters(status, rating, reason, root_cause, assignee, priority, lender, source, since, until, q, overdue) -> dict:
    return {"status": status, "rating": rating, "reason": reason, "root_cause": root_cause, "assignee": assignee,
            "priority": priority, "lender": lender.strip(), "source": source, "since": since, "until": until,
            "q": q.strip()[:200], "overdue": overdue}


@router.get("/feedback")
def feedback_list(status: str = "", rating: str = "", reason: str = "", root_cause: str = "", assignee: str = "",
                  priority: str = "", lender: str = "", source: str = "", since: str = "", until: str = "", q: str = "",
                  overdue: bool = False, limit: int = 200, offset: int = 0, user=Depends(support_staff)):
    from app.services import feedback as fb
    p = fb.page(limit=limit, offset=offset, viewer_id=user["id"],
                **_fb_filters(status, rating, reason, root_cause, assignee, priority, lender, source, since, until, q, overdue))
    return {**p, "counts": fb.counts(), "summary": fb.summary(), "reasons": fb.REASONS}


@router.get("/feedback/meta")
def feedback_meta(user=Depends(support_staff)):
    from app.services import feedback as fb
    from app.services.db import read
    with read() as c:
        admins = [{"id": r["id"], "label": r["name"] or r["email"]}
                  for r in c.execute("SELECT id, name, email FROM users WHERE role='admin' ORDER BY name, email")]
    return {**fb.meta(), "admins": admins, "lenders": fb.lenders(), "me": user["id"],
            "can_review": user["role"] == "admin"}


@router.get("/feedback/summary")
def feedback_summary(_=Depends(support_staff)):
    from app.services import feedback as fb
    return {**fb.summary(), "badge": fb.badge()}


@router.get("/feedback/export.csv")
def feedback_export(status: str = "", rating: str = "", reason: str = "", root_cause: str = "", assignee: str = "",
                    priority: str = "", lender: str = "", source: str = "", since: str = "", until: str = "", q: str = "",
                    overdue: bool = False, user=Depends(support_staff)):
    from fastapi.responses import Response
    from app.services import feedback as fb
    text = fb.export_csv(viewer_id=user["id"], **_fb_filters(status, rating, reason, root_cause, assignee, priority,
                                                              lender, source, since, until, q, overdue))
    accounts.log(user["id"], "feedback_exported", "csv")
    return Response("﻿" + text, media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="answer-feedback.csv"'})


@router.get("/feedback/insights")
def feedback_insights(weeks: int = 12, _=Depends(support_staff)):
    from app.services import feedback as fb
    return fb.insights(min(max(weeks, 1), 52))


@router.post("/feedback/bulk")
def feedback_bulk(body: FeedbackBulkIn, admin=Depends(admin_user)):
    from app.services import feedback as fb
    value = body.value
    if body.action == "assign":
        value = int(value) if value and value.isdigit() else None
    out = fb.bulk(body.ids, admin, body.action, value, body.note)
    accounts.log(admin["id"], "feedback_bulk", f"{body.action} {len(out['done'])} done, {len(out['errors'])} refused")
    return out


@router.get("/feedback/{fid}")
def feedback_detail(fid: int, user=Depends(support_staff)):
    from app.services import feedback as fb
    return _fb_call(fb.detail, fid)


@router.put("/feedback/{fid}")
def feedback_review(fid: int, body: FeedbackReview, admin=Depends(admin_user)):
    """The first review endpoint (new / confirmed / dismissed); the review screen uses /status."""
    from app.services import feedback as fb
    try:
        item = fb.review(fid, body.status, admin, body.note)
    except LookupError as e:
        raise HTTPException(404, str(e))
    except ValueError as e:
        raise HTTPException(409, str(e))
    accounts.log(admin["id"], "feedback_reviewed", f"{fid} {body.status}")
    return item


@router.post("/feedback/{fid}/status")
def feedback_status(fid: int, body: FeedbackStatusIn, admin=Depends(admin_user)):
    from app.services import feedback as fb
    item = _fb_call(fb.transition, fid, body.status, admin, body.note, dismiss_reason=body.dismiss_reason,
                    duplicate_of=body.duplicate_of, root_cause=body.root_cause, fix_type=body.fix_type)
    accounts.log(admin["id"], "feedback_reviewed", f"{fid} {body.status}")
    return item


@router.post("/feedback/{fid}/triage")
def feedback_triage(fid: int, body: FeedbackTriageIn, admin=Depends(admin_user)):
    from app.services import feedback as fb
    return _fb_call(fb.triage, fid, admin, body.model_dump(exclude_unset=True))


@router.post("/feedback/{fid}/note")
def feedback_note(fid: int, body: FeedbackTextIn, user=Depends(support_staff)):
    from app.services import feedback as fb
    return _fb_call(fb.add_note, fid, user, body.text)


@router.post("/feedback/{fid}/rerun")
def feedback_rerun(fid: int, admin=Depends(admin_user)):
    from app.services import feedback as fb
    out = _fb_call(fb.rerun, fid, admin)
    accounts.log(admin["id"], "feedback_rerun", str(fid))
    return out


@router.get("/feedback/{fid}/notify-text")
def feedback_notify_text(fid: int, _=Depends(support_staff)):
    from app.services import feedback as fb
    return {"text": _fb_call(fb.fixed_message, fid), "enabled": fb.notify_enabled()}


@router.post("/feedback/{fid}/ask")
def feedback_ask(fid: int, body: FeedbackTextIn, user=Depends(support_staff)):
    from app.services import feedback as fb
    out = _fb_call(fb.ask_partner, fid, user, body.text)
    accounts.log(user["id"], "feedback_asked_partner", str(fid))
    return out


@router.post("/feedback/{fid}/notify")
def feedback_notify(fid: int, body: FeedbackTextIn, user=Depends(support_staff)):
    from app.services import feedback as fb
    out = _fb_call(fb.notify_partner, fid, user, body.text)
    accounts.log(user["id"], "feedback_notified_partner", str(fid))
    return out


@router.post("/feedback/{fid}/golden")
def feedback_golden(fid: int, body: GoldenIn, admin=Depends(admin_user)):
    """Turn a confirmed mistake into a golden test (with the correct reference answer)."""
    from app.services import feedback as fb
    try:
        g = fb.to_golden(fid, {**body.model_dump(), "active": int(body.active)}, admin)
    except LookupError as e:
        raise HTTPException(404, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))
    accounts.log(admin["id"], "rag_golden_saved", f"from feedback {fid}: {g['question'][:150]}")
    return g


@router.post("/golden/runs/{rid}/baseline")
def golden_baseline(rid: int, admin=Depends(admin_user)):
    """Approve a run as the release gate's baseline."""
    try:
        out = rag_debug.set_baseline(rid)
    except LookupError as e:
        raise HTTPException(404, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))
    accounts.log(admin["id"], "rag_baseline_set", str(rid))
    return out


@router.post("/golden/runs/{rid}/resume")
def golden_resume(rid: int, admin=Depends(admin_user)):
    """Continue a run stopped by the AI provider's limit: its finished cases are kept, the rest run."""
    if rag_debug.state["running"]:
        raise HTTPException(409, "A golden-test run is already in progress.")
    try:
        if not rag_debug.run_golden_async(f"resumed run {rid}", resume=rid):
            raise HTTPException(400, "Add at least one active golden test first.")
    except LookupError as e:
        raise HTTPException(404, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))
    accounts.log(admin["id"], "rag_golden_run", f"resume {rid}")
    return {"started": True}


@router.get("/golden/runs/{rid}")
def golden_run_detail(rid: int, _=Depends(admin_user)):
    r = rag_debug.run_detail(rid)
    if r is None:
        raise HTTPException(404, "Run not found.")
    return r


@router.get("/checklist-coverage")
def checklist_coverage(format: str = "json", _=Depends(admin_user)):
    """The 21-point checklist against the loaded lender rules: per program, which checkpoints a rule covers, with the
    source and its date. format=csv gives the matrix as a file for the data team."""
    from fastapi.responses import Response
    from app.rag import checklist
    data = checklist.coverage()
    if format == "csv":
        return Response("﻿" + checklist.coverage_csv(data), media_type="text/csv",
                        headers={"Content-Disposition": 'attachment; filename="checklist-coverage.csv"'})
    return data


@router.get("/policy-coverage")
def policy_coverage(min_rms: int = 1, all_products: bool = False, _=Depends(admin_user)):
    """Lenders in the RM lists without structured eligibility rules (or with sample / overdue ones): what the
    credit team needs to add before the app can say why a lender does or does not suit a customer."""
    from app.rag import lender_eligibility
    from app.services import fact_programs
    out = lender_eligibility.coverage(max(1, min_rms), all_products)
    try:                     # what the approved policy facts build, and why some do not (cautious rules)
        out["from_facts"] = fact_programs.rebuild(write=False)
    except Exception as e:
        out["from_facts"] = {"programs": 0, "lenders": 0, "report": [f"could not read the facts: {e}"], "built": []}
    return out
