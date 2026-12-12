"""Document Chat API: the user's chats over their own uploaded documents (app/services/doc_chat_store.py).

Every route needs a signed-in user and acts only on that user's chats and files (the store filters by owner);
an unknown or someone else's id is "not found". The whole user API answers 404 when Document Chat is switched off
(DOC_CHAT_ENABLED, or the admin console's switch); the admin routes keep working, so cleanup and metrics do too."""
import time
from typing import Literal

from fastapi import APIRouter, Cookie, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field

from app.api.deps import admin_user, current_user, require_feature
from app.core.config import get_settings
from app.core.ratelimit import rate_limited
from app.rag import doc_chat_search
from app.services import doc_chat_process as process, doc_chat_store as store, source_policy
from app.services.spend import SpendCapReached

# every route needs the doc_chat permission (partners and customers; never a Banking Partner: app/core/permissions.py)
router = APIRouter(prefix="/api/doc-chat", dependencies=[Depends(require_feature("doc_chat"))])


def enabled():
    if not store.conf()["enabled"]:
        raise HTTPException(404, "Document Chat is not enabled.")
    store.ensure_sweeper()                                # switched on in the console after a start with it off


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
    s = store.conf()
    return {**{k: s[k] for k in ("retention_hours", "max_file_mb", "max_pages", "max_files", "retained_quota_mb",
                                 "save_enabled")}, "extensions": sorted(store.allowed_extensions())}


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


class VersionIn(BaseModel):
    other: str = Field(min_length=1, max_length=64)       # the older file


@router.post("/sessions/{sid}/files/{fid}/replaces", dependencies=[Depends(enabled)])
def replaces(sid: str, fid: str, body: VersionIn, user=Depends(current_user)):
    """This (newer) file replaces body.other: the older one is kept, marked superseded, and no longer used."""
    return _call(store.supersede, user["id"], sid, fid, body.other)


@router.post("/sessions/{sid}/files/{fid}/keep-both", dependencies=[Depends(enabled)])
def keep_both(sid: str, fid: str, body: VersionIn, user=Depends(current_user)):
    """This file adds to body.other (not a replacement): stop suggesting it."""
    return _call(store.keep_both, user["id"], sid, fid, body.other)


@router.post("/sessions/{sid}/files/{fid}/same-case", dependencies=[Depends(enabled)])
def same_case(sid: str, fid: str, body: VersionIn, user=Depends(current_user)):
    """This file is another person's (body.other's owner differs) but belongs to this case, e.g. a co-applicant's."""
    return _call(store.same_case, user["id"], sid, fid, body.other)


@router.post("/sessions/{sid}/files/{fid}/use-again", dependencies=[Depends(enabled)])
def use_again(sid: str, fid: str, user=Depends(current_user)):
    """A superseded file is used for answers again."""
    return _call(store.use_again, user["id"], sid, fid)


@router.post("/sessions/{sid}/saved/{fid}", dependencies=[Depends(enabled)])
def attach_saved(sid: str, fid: str, user=Depends(current_user)):
    return _call(store.attach_saved, user["id"], sid, fid)


class AskIn(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    use_plan: bool = False
    replace_last: bool = False                            # regenerate / edit: replaces the chat's last question
    via: Literal["", "voice"] = ""                        # "voice": spoken (answer monitoring marks it)


class RateIn(BaseModel):
    rating: Literal["up", "down"] | None = None


@router.get("/sessions/{sid}/messages", dependencies=[Depends(enabled)])
def messages(sid: str, user=Depends(current_user)):
    """The chat's messages, with the files each answer used (the user's own uploads) and the chat's customer case
    (its subject only, for the context indicator; restored when the chat is reopened)."""
    from app.services import loan_cases
    msgs = _call(store.messages, user["id"], sid)
    cases = loan_cases.cases(user["id"], loan_cases.doc_scope(sid))
    return {"messages": [{**{k: m[k] for k in ("id", "role", "text", "created")},
                          "sources": source_policy.sources_for(user, m["sources"]),      # admins only
                          # the files an answer used follow the sources rule: admins only
                          "files": (m["meta"].get("used_files") or []) if source_policy.is_admin(user) else [],
                          "feedback": m["meta"].get("feedback"), "unsupported": m["meta"].get("unsupported") or [],
                          **({"verification_status": m["meta"]["verification_status"]}
                             if m["meta"].get("verification_status") else {})}
                         for m in msgs],
            "case": cases[0].chip(1) if cases else None}


@router.post("/sessions/{sid}/messages/{mid}/feedback", dependencies=[Depends(enabled)])
def rate(sid: str, mid: int, body: RateIn, user=Depends(current_user)):
    out = _call(store.rate_message, user["id"], sid, mid, body.rating)
    from app.services import answer_log
    answer_log.rate(user["id"], body.rating, doc_session_id=sid, doc_message_id=mid)
    from app.services import feedback                    # the admins' review queue (never raises)
    feedback.save_doc(user["id"], sid, mid, body.rating)
    return out


def _case_at(owner: int, sid: str, created: float):
    """The chat's customer case as it was when an answer was written: [(label, value)], or None."""
    from datetime import datetime, timezone
    from app.services import loan_cases
    cases = loan_cases.cases(owner, loan_cases.doc_scope(sid))
    if not cases:
        return None
    facts = cases[0].as_of(datetime.fromtimestamp(created, timezone.utc))
    return [(loan_cases.label(k), v) for k, v in facts.items()] or None


@router.get("/sessions/{sid}/messages/{mid}/pdf", dependencies=[Depends(enabled)])
def answer_pdf(sid: str, mid: int, sources: bool = True, user=Depends(current_user)):
    """One answer as a branded PDF report: the question before it and the answer (app/services/doc_chat_report.py).
    Built from what is stored; no AI call. Its sources and document trail are for admins only (source_policy), and
    ?sources=false leaves them out for an admin too; for anyone else the parameter changes nothing."""
    from fastapi.responses import Response
    from app.services import doc_chat_report
    msgs = _call(store.messages, user["id"], sid)
    i = next((i for i, m in enumerate(msgs) if m["id"] == mid and m["role"] == "assistant"), None)
    if i is None:
        raise HTTPException(404, "That answer is not in this chat.")
    question = next((m["text"] for m in reversed(msgs[:i]) if m["role"] == "user"), "")
    pdf, name = doc_chat_report.build(question, msgs[i], _call(store.get_session, user["id"], sid), user,
                                      with_sources=sources and source_policy.is_admin(user),
                                      case=_case_at(user["id"], sid, msgs[i]["created"]))
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})


@router.get("/sessions/{sid}/files/{fid}/page", dependencies=[Depends(enabled)])
def page(sid: str, fid: str, order: int = Query(ge=0), user=Depends(current_user)):
    """The whole page around a cited passage, from a file still in this chat (the user's own)."""
    row = next((f for f in _call(store.session_files, user["id"], sid) if f["id"] == fid), None)
    if row is None:
        raise HTTPException(404, "This file is no longer in the chat.")
    try:
        return doc_chat_search.page(row, order)
    except IndexError:
        raise HTTPException(404, "That part of the file was not found; it may have been read again since.")


@router.post("/sessions/{sid}/ask", dependencies=[Depends(enabled), Depends(rate_limited)])
def ask(sid: str, body: AskIn, user=Depends(current_user), um_session: str | None = Cookie(default=None)):
    """Server-sent events like the main chat: 'status', 'token', 'replace', 'sources', 'verification', 'usage',
    then 'done' (or 'error'). The plan's token allowance and the user's own key apply as in the main chat."""
    from fastapi.responses import StreamingResponse
    from app.api.routes import _reserve, _sse, _usage_event
    from app.rag import metering
    from app.rag.doc_chat_answer import answer_stream
    from app.services import usage
    _call(store.get_session, user["id"], sid)             # the user's own live chat, before anything is reserved
    budget = store.conf()["context_chars"]
    sent = min(budget, doc_chat_search.text_chars(store.session_files(user["id"], sid, only_ready=True)))
    try:
        res = _reserve(user, "doc_chat", len(body.question) + sent, session=um_session, use_plan=body.use_plan)
    except HTTPException as e:                            # the plan cannot take the whole documents: the best passages
        code = e.detail.get("code") if isinstance(e.detail, dict) else None
        if code not in ("insufficient_quota", "request_too_large") or sent <= doc_chat_search.BUDGET_CHARS:
            raise
        budget = doc_chat_search.BUDGET_CHARS
        res = _reserve(user, "doc_chat", len(body.question) + budget, session=um_session, use_plan=body.use_plan)

    def events():
        status, wrote = "stopped", False
        seen = {"text": [], "sources": [], "unsupported": [], "mid": None, "t0": time.monotonic()}
        from app.services import knowledge_gaps          # KNOWLEDGE_GAPS: lenders the matching could not conclude on
        gaps = knowledge_gaps.begin()                    # (before bind: the pipeline's context holds the list)
        from app.rag import detail_states
        detail_states.set_viewer(user)                   # NATURAL_ANSWERS=admins (before bind, which copies it)
        gen = metering.bind(metering.Meter(res), answer_stream(user["id"], sid, body.question.strip(), budget=budget,
                                                                   replace_last=body.replace_last))
        try:
            for kind, payload in gen:
                wrote = wrote or kind == "token"
                if kind == "token":
                    seen["text"].append(payload)
                elif kind == "replace":
                    seen["text"][:] = [payload]
                elif kind == "sources":
                    seen["sources"] = payload                  # stored and logged in full; sent to admins only
                    payload = source_policy.sources_for(user, payload)
                elif kind == "verification":
                    seen["unsupported"] = payload.get("unsupported") or []
                elif kind == "message":
                    seen["mid"] = payload.get("id")
                    if not source_policy.is_admin(user):   # the files it used, like its sources: admins only
                        payload = {k: v for k, v in payload.items() if k != "files"}
                yield _sse(kind, payload)
            status = "completed"
            yield _sse("usage", _usage_event(res, usage.settle(res, status)))
            yield _sse("done", {})
        except store.DocChatError as e:
            status = "failed"
            yield _sse("error", {"message": str(e), "partial": wrote})
        except SpendCapReached as e:                     # the month's AI budget: no model was called
            status = "failed"
            yield _sse("error", {"message": str(e), "partial": wrote, "code": SpendCapReached.code})
        except Exception as e:
            status = "failed"
            import logging
            from app.rag import states
            from app.rag.llm import rate_limit_message
            st = states.for_error(e)                     # the main chat's reasons and wording
            if st == states.RATE_LIMITED:                # includes "the AI account has run out of credit"
                logging.getLogger(__name__).warning("Document Chat stopped by the AI provider: %s", str(e)[:300])
                yield _sse("error", {"message": rate_limit_message(e), "partial": wrote, "code": "rate_limited"})
            else:
                logging.getLogger(__name__).exception("Document Chat answer failed (%s)", st)
                yield _sse("error", {"message": states.ERROR_MESSAGES[st], "partial": wrote})
        finally:
            gen.close()
            usage.settle(res, status)
            if status != "stopped":           # answer monitoring, when on and Document Chat is included
                from app.services import answer_log
                answer_log.record(user, "doc", "answer" if status == "completed" else "error", body.question.strip(),
                                  "".join(seen["text"]), mode="doc", doc_session_id=sid, doc_message_id=seen["mid"],
                                  sources=seen["sources"], unsupported=seen["unsupported"],
                                  regenerated=body.replace_last, provider=getattr(res, "billed_to", "plan"),
                                  latency_ms=int((time.monotonic() - seen["t0"]) * 1000), via=body.via)
                # never the sources: in Document Chat they are the user's own files
                knowledge_gaps.flush(user, gaps, "doc", doc_session_id=sid)

    from app.core.streaming import close_on_disconnect             # Stop / a voice interruption ends it cleanly
    return StreamingResponse(close_on_disconnect(events()), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("/library", dependencies=[Depends(enabled)])
def library(user=Depends(current_user)):
    return store.library(user["id"])


@router.delete("/library/{fid}", dependencies=[Depends(enabled)])
def delete_saved(fid: str, user=Depends(current_user)):
    _call(store.delete_saved, user["id"], fid)
    return {"ok": True}


# ------------------------------------------------------------------ admin
class SettingsIn(BaseModel):
    enabled: bool | None = None
    save_enabled: bool | None = None
    retention_hours: int | None = None
    max_file_mb: int | None = None
    max_pages: int | None = None
    max_files: int | None = None
    retained_quota_mb: int | None = None
    small_chunks: int | None = None
    context_chars: int | None = None
    specific_chars: int | None = None


@router.get("/admin/settings")
def admin_settings(_=Depends(admin_user)):
    return {"settings": store.conf(), "defaults": store.defaults(),
            "limits": {k: {"min": lo, "max": hi} for k, (kind, lo, hi) in store.SETTINGS.items() if kind is int},
            "sweep_minutes": get_settings().doc_chat_sweep_minutes}


@router.put("/admin/settings")
def admin_settings_update(body: SettingsIn, admin=Depends(admin_user)):
    from app.services import accounts
    out = _call(store.update_conf, body.model_dump(exclude_none=True))
    if out["enabled"]:
        store.ensure_sweeper()
    accounts.log(admin["id"], "admin_doc_chat_settings")
    return {"settings": out}


@router.get("/admin/formulas")
def admin_formulas(_=Depends(admin_user)):
    """The formula library with each formula's source, method, test cases and verification status."""
    from app.rag import formulas
    return {"formulas": formulas.catalogue()}


class ApproveIn(BaseModel):
    version: str = Field(min_length=1, max_length=20)     # the version the admin reviewed: a newer one is refused
    note: str = Field(default="", max_length=500)


@router.post("/admin/formulas/{fid}/approve")
def admin_formula_approve(fid: str, body: ApproveIn, admin=Depends(admin_user)):
    """An admin's approval of one formula version: the formula must name its source and pass every test case."""
    from app.rag import formulas
    from app.services import accounts
    f = formulas.get(fid)
    if f is None:
        raise HTTPException(404, "No such formula.")
    if body.version != f.version:
        raise HTTPException(409, f"The formula is now version {f.version}; review it again before approving.")
    if formulas.failures(f) or not f.source:
        raise HTTPException(400, "This formula fails a test case or names no source, so it cannot be approved.")
    store.approve_formula(fid, f.version, admin.get("email") or str(admin["id"]), body.note)
    accounts.log(admin["id"], "admin_formula_approved", f"{fid} v{f.version}")
    return {"formula": next(x for x in formulas.catalogue() if x["id"] == fid)}


@router.delete("/admin/formulas/{fid}/approve")
def admin_formula_revoke(fid: str, admin=Depends(admin_user)):
    from app.rag import formulas
    from app.services import accounts
    if formulas.get(fid) is None:
        raise HTTPException(404, "No such formula.")
    store.revoke_formula(fid)
    accounts.log(admin["id"], "admin_formula_revoked", fid)
    return {"ok": True}


# ------------------------------------------------------------------ lender parameter sets (app/rag/lender_params.py)
@router.get("/admin/lender-params")
def admin_lender_params(_=Depends(admin_user)):
    """Every lender parameter set (FOIR, LTV, caps …) with its source and verification status."""
    from app.rag import lender_params as lp, products
    return {"sets": lp.all_sets(), "keys": lp.PARAM_KEYS,
            "products": {k: p.name for k, p in products.PROFILES.items()}}


class LenderParamsIn(BaseModel):
    lender: str = Field(min_length=1, max_length=120)
    product: str = Field(min_length=1, max_length=40)
    segment: str = Field(default="", max_length=120)
    collateral: str = Field(default="", max_length=120)
    params: dict = Field(default_factory=dict)
    source: str = Field(default="", max_length=500)
    notes: str = Field(default="", max_length=1000)
    effective: str = Field(default="", max_length=20)


@router.put("/admin/lender-params/{pid}")
def admin_lender_params_save(pid: str, body: LenderParamsIn, admin=Depends(admin_user)):
    """Add or edit a set: an edit is a new version and must be approved again."""
    from app.rag import lender_params as lp, products
    from app.services import accounts
    if not 1 <= len(pid) <= 80 or not all(ch.isalnum() or ch in "._-" for ch in pid):
        raise HTTPException(400, "Use letters, digits, dots, dashes or underscores for the id.")
    if body.product not in products.PROFILES:
        raise HTTPException(400, "Unknown product.")
    if problems := lp.validate(body.params):
        raise HTTPException(400, "; ".join(problems))
    if not body.source.strip():
        raise HTTPException(400, "Name the source (circular, sanction terms, product page, with date).")
    s = store.save_lender_params({"id": pid, **body.model_dump()}, admin.get("email") or str(admin["id"]))
    accounts.log(admin["id"], "admin_lender_params_saved", f"{pid} v{s['version']}")
    return {"set": s}


class VersionIn(BaseModel):
    version: int


@router.post("/admin/lender-params/{pid}/approve")
def admin_lender_params_approve(pid: str, body: VersionIn, admin=Depends(admin_user)):
    """An admin's approval of the exact version reviewed: only then do answers call it the lender's policy."""
    from app.services import accounts
    try:
        s = store.set_lender_params_status(pid, body.version, True, admin.get("email") or str(admin["id"]))
    except store.DocChatError as e:
        raise HTTPException(e.code, str(e))
    accounts.log(admin["id"], "admin_lender_params_verified", f"{pid} v{body.version}")
    return {"set": s}


@router.delete("/admin/lender-params/{pid}/approve")
def admin_lender_params_revoke(pid: str, version: int = Query(...), admin=Depends(admin_user)):
    from app.services import accounts
    try:
        s = store.set_lender_params_status(pid, version, False, admin.get("email") or str(admin["id"]))
    except store.DocChatError as e:
        raise HTTPException(e.code, str(e))
    accounts.log(admin["id"], "admin_lender_params_revoked", f"{pid} v{version}")
    return {"set": s}


@router.get("/admin/storage")
def admin_storage(_=Depends(admin_user)):
    return store.storage_report()


@router.get("/admin/metrics")
def admin_metrics(hours: int = Query(24, ge=1, le=24 * 90), _=Depends(admin_user)):
    return store.metrics(hours)


@router.get("/admin/cleanup-log")
def admin_cleanup_log(limit: int = Query(100, ge=1, le=500), _=Depends(admin_user)):
    return {"events": store.cleanup_log(limit)}


@router.post("/admin/cleanup")
def admin_cleanup(admin=Depends(admin_user)):
    import json
    from app.services import accounts
    report = store.sweep()
    store.record("cleanup_run", admin["id"], ok=not report["delete_failures"], nbytes=report["bytes"],
                 detail=json.dumps(report))
    accounts.log(admin["id"], "admin_doc_chat_cleanup")
    return report
