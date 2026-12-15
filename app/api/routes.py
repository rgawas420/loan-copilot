import json
import logging
import re
import threading
import time
import urllib.request
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional

from fastapi import APIRouter, Cookie, Depends, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.api.deps import feature_caller, require_admin, require_feature

# New Chat routes that also served visitors: with ACCOUNT_TYPES=on they need a login (app/api/deps.py).
CHAT_CALLER = feature_caller("new_chat")
from app.core.config import get_settings
from app.core.ratelimit import rate_limited
from app.core.streaming import close_on_disconnect
from app.rag import detail_states, llm, metering, policies
from app.rag.providers import ByokError
from app.rag.questionnaire import LOAN_TYPES, NeedsConfirm, apply_answer, next_payload, prune_case
from app.services import accounts, audit, byok, multilingual, source_policy, usage
from app.services.ingestion import ALLOWED_EXTENSIONS, POLICY_EXTENSIONS, file_hash, load_and_chunk

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api")
MAX_CHAT_INPUT_CHARS = 20_000


class CaseIn(BaseModel):
    case: Dict[str, Any]
    case_id: Optional[str] = None
    use_plan: bool = False            # retry on the Urban Money plan after the user's own key failed (BYOK)
    language: Optional[str] = None    # MULTILINGUAL: the chat's language (hi, hi-latn, mr, mr-latn; en / empty = English)


class SaveIn(CaseIn):
    token: Optional[str] = None


class AnswerIn(BaseModel):
    case: Dict[str, Any]
    key: str
    value: Optional[str] = None
    skip: bool = False                # refused: every question is required (kept so old clients get a clear error)
    confirm: bool = False             # the partner checked an unusual answer and sent it again
    language: Optional[str] = None    # MULTILINGUAL: as CaseIn.language; an answer typed in Hindi / Marathi also sets it


class IntakeIn(BaseModel):
    case: Dict[str, Any] = Field(default_factory=dict)
    text: str = Field(min_length=3, max_length=MAX_CHAT_INPUT_CHARS)
    conversation_id: Optional[str] = Field(default=None, max_length=64)
    use_plan: bool = False


class ChatIn(BaseModel):
    case: Dict[str, Any]
    result: Dict[str, Any]
    question: str = Field(min_length=2, max_length=500)
    history: List[Dict[str, str]] = Field(default_factory=list)
    use_plan: bool = False


# ------------------------------------------------------------------ metering: quota, reservation, usage ledger
ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def _size(*parts) -> int:
    """Characters the user sends to the model (for the reservation estimate and the plan's context limit)."""
    return sum(len(p) if isinstance(p, str) else len(json.dumps(p, default=str)) for p in parts if p)


def _reserve(user, feature: str, chars: int, conversation_id=None, message_id=None, needs_rag=False,
             session: Optional[str] = None, use_plan: bool = False):
    """Check rate, concurrency and token quota atomically and reserve tokens for this request (HTTP error if
    refused). Ids from the browser are only labels: a conversation id is kept only if it is the user's own.

    Own API key (BYOK): when the user chose their key, the request runs on it (no plan tokens reserved; the
    reservation carries the credentials into the Meter). use_plan: the user asked to retry on their plan."""
    try:
        creds = byok.credentials_for(user, session, use_plan)
    except ByokError as e:
        raise _byok_http(e, user)
    if user is None or not (conversation_id and ID_RE.match(conversation_id)
                            and accounts.owns_conversation(user["id"], conversation_id)):
        conversation_id = None
    message_id = message_id if message_id and ID_RE.match(message_id) else None
    try:
        res = usage.reserve(user, feature, chars, conversation_id, message_id, byok=creds is not None)
    except usage.QuotaError as e:
        raise HTTPException(e.status, e.detail())
    res.credentials = creds
    if needs_rag and res.plan and not res.plan.get("rag_enabled", True) and get_settings().limits_on:
        usage.settle(res, "refused")
        raise HTTPException(403, {"code": "rag_not_in_plan", "plan": res.plan["name"],
                                  "message": f"Knowledge-base answers are not included in the {res.plan['name']} plan."})
    return res


def _can_use_plan(user) -> bool:
    return bool(user) and byok.plan_has_quota(user["id"])


def _byok_http(e: ByokError, user) -> HTTPException:
    """The user's own provider could not answer: name it and the reason, and offer the plan only if it can answer
    (the app's keys are never used without the user choosing them)."""
    return HTTPException(424, e.payload(_can_use_plan(user)))


@contextmanager
def _metered(res):
    """Run model calls under the reservation, then release it (only the recorded usage stays)."""
    status = "failed"
    try:
        with metering.metered(metering.Meter(res)):
            yield
        status = "completed"
    finally:
        usage.settle(res, status)


def _usage_event(res, request: dict) -> dict:
    show = res.user_id and get_settings().billing_enabled       # billing off: the app shows no usage
    return {"request": request, "usage": usage.current_usage(res.user_id) if show else None}


@router.get("/health")
def health():
    s = get_settings()
    from app.rag import failover
    from app.rag.vectorstore import backend
    return {"status": "ok", "vector_store": {"memory": "in-memory"}.get(backend(), backend()),
            "groq_configured": bool(s.groq_api_key), "tavily_configured": bool(s.tavily_api_key),
            "llm_provider": llm.provider(), "llm_configured": llm.configured(), "llm_fallback": failover.status(),
            "byok_enabled": s.byok_enabled, "loan_checklist": s.loan_checklist == "on",
            "report_patterns": (s.report_patterns or "off").strip().lower(),
            "new_loan_types": s.new_loan_types == "on",
            "new_questionnaire": (s.new_questionnaire or "off").strip().lower() == "on",
            "voice_assistant": (s.voice_assistant or "off").strip().lower() == "on",
            "multilingual": multilingual.mode(),
            "structured_programs": len(policies.load_programs())}


# ------------------------------------------------------------------ questionnaire
def _ui_language(user, requested: Optional[str], value: Optional[str] = None) -> Optional[str]:
    """The questionnaire's language (MULTILINGUAL=on, for an account the rollout includes): the chat's language the
    app sends, else the language of the answer typed. None = English (and always with the switch off)."""
    if multilingual.mode() != "on" or not multilingual.allowed(user):
        return None
    from app.rag import language, localise
    req = (requested or "").strip().lower()
    if req in localise.LANGS:
        return req
    if req == "en":
        return None
    return language.detect(value or "") if value else None


@router.post("/questionnaire/next")
def questionnaire_next(body: CaseIn, user=Depends(CHAT_CALLER)):
    from app.rag import localise
    case = prune_case(body.case)
    return {"case": case, **localise.ui_payload(next_payload(case), _ui_language(user, body.language))}


@router.post("/questionnaire/answer")
def questionnaire_answer(body: AnswerIn, user=Depends(CHAT_CALLER)):
    """Validate one answer and return the updated case and next question. An unusual answer (a Personal Loan of
    5 crore) is answered with 422 code "confirm_answer": the same answer sent again with confirm=true is stored.
    MULTILINGUAL=on: questions and messages in the chat's language; answers in any language map to the option."""
    from app.rag import localise
    lang = _ui_language(user, body.language, body.value)
    case, err = apply_answer(prune_case(body.case), body.key, body.value, body.skip, body.confirm)
    if isinstance(err, NeedsConfirm):
        raise HTTPException(422, {"code": "confirm_answer", "message": localise.ui(str(err), lang), "key": body.key,
                                  "value": body.value})
    if err:
        raise HTTPException(422, localise.ui(err, lang) if isinstance(err, str) else err)
    return {"case": case, **localise.ui_payload(next_payload(case), lang)}


@router.post("/checklist")
def loan_checklist(body: CaseIn, user=Depends(require_feature("checklist"))):
    """The 21-point checklist for the case sheet: checkpoints, each matched lender's results, details to ask.
    Worked out by code (no model call, no charge). 404 unless LOAN_CHECKLIST=on."""
    if get_settings().loan_checklist != "on":
        raise HTTPException(404, "The loan checklist is not switched on.")
    from app.rag import checklist
    return checklist.view(body.case)


@router.post("/intake", dependencies=[Depends(rate_limited)])
def intake(body: IntakeIn, user=Depends(CHAT_CALLER), um_session: str | None = Cookie(default=None)):
    """Fill the case from a free-text description; then the questionnaire asks only what is missing."""
    from app.rag.intake import extract
    res = _reserve(user, "intake", _size(body.text, body.case), body.conversation_id, session=um_session,
                   use_plan=body.use_plan)
    try:
        with _metered(res):
            case, filled, rejected = extract(body.text, prune_case(body.case))
    except ByokError as e:
        raise _byok_http(e, user)
    except RuntimeError as e:
        raise HTTPException(503, str(e))
    except Exception:
        log.exception("Intake extraction failed")
        raise HTTPException(502, "Could not read the description. Answer the questions instead.")
    _activity(user, "intake", f"{len(filled)} answers filled")
    return {"case": case, "filled": filled, "rejected": rejected, **next_payload(case)}


@router.get("/pin/{pin}")
def pin_lookup(pin: str):
    """Auto-fill City / District / State from a 6-digit PIN (India Post public API)."""
    if not re.fullmatch(r"\d{6}", pin):
        raise HTTPException(400, "PIN code must be 6 digits.")
    try:
        with urllib.request.urlopen(f"https://api.postalpincode.in/pincode/{pin}", timeout=4) as r:
            data = json.loads(r.read().decode())
        po = data[0]["PostOffice"][0]
        return {"city": po["Block"] if po.get("Block") not in (None, "NA") else po["Name"],
                "district": po["District"], "state": po["State"]}
    except Exception:
        raise HTTPException(404, "PIN code lookup unavailable. Enter the details manually.")


# ------------------------------------------------------------------ saved cases
@router.post("/case/save")
def case_save(body: SaveIn):
    try:
        case_id, token = audit.save_case(prune_case(body.case), body.case_id, body.token)
    except audit.CaseAccessError as e:
        raise HTTPException(403, str(e))
    return {"case_id": case_id, "token": token}


@router.get("/case/{case_id}")
def case_load(case_id: str, x_case_token: str | None = Header(default=None)):
    c = audit.load_case(case_id, x_case_token)
    if c is None:
        raise HTTPException(404, "Saved case not found, or the access link is incomplete.")
    return {"case_id": case_id, "case": c}


# ------------------------------------------------------------------ recommendation
def _audit(case_id, case, result, user=None):
    from app import intelligence
    audit.log_recommendation(case_id, case.get("loan_type"), result.get("status"),
                             result.get("evidence_source"), result.get("trace", []),
                             intelligence.for_recommendation(case_id, case, result))
    _activity(user, "recommendation", f"{case.get('loan_type')}: {result.get('status')}")


def _activity(user, action, detail=""):
    """Activity log for the admin console: only for logged-in users, and never with case details."""
    if user:
        try:
            accounts.log(user["id"], action, detail)
        except Exception:
            log.exception("Could not write the activity log")


@router.post("/recommend", dependencies=[Depends(rate_limited)])
def recommend(body: CaseIn, user=Depends(CHAT_CALLER), um_session: str | None = Cookie(default=None)):
    from app.rag.workflow import run_recommendation      # heavy imports only when needed
    case = prune_case(body.case)
    res = _reserve(user, "recommend", _size(case), body.case_id, session=um_session, use_plan=body.use_plan)
    from app.intelligence import lender_status           # the compact comparison only for accounts allowed it
    lender_status.set_viewer(user)
    detail_states.set_viewer(user)                   # NATURAL_ANSWERS=admins
    try:
        with _metered(res):
            result = run_recommendation(case)
    except ByokError as e:
        raise _byok_http(e, user)
    except Exception as e:
        log.exception("Recommendation failed")
        raise HTTPException(500, f"Recommendation failed: {type(e).__name__}. Check server logs.")
    _with_rms(result, case, user)
    _with_lead(result, case, user, body.case_id)
    _audit(body.case_id, case, result, user)
    _note_result_gaps(user, case, result)
    _with_next_action(user, case, result, _ui_language(user, body.language))
    return source_policy.result_for(user, result)


def _with_rms(result, case, user=None) -> None:
    """The suggested lender's (and the next suitable lenders') RMs for the case's city: app/rag/result_bankers.py."""
    if isinstance(result, dict) and result.get("top_lender"):
        from app.core import permissions
        if user is not None and permissions.effective_type(user) not in permissions.FEATURES["rm_contacts"]:
            return                    # a customer, banker or partner awaiting approval: no RM lookup at all
        from app.rag import result_bankers
        result["rm_contacts"] = result_bankers.for_result(result, case)
        from app.rag import decision_card               # PARTNER_CARD: the card above the result
        card = decision_card.for_result(result, user)
        if card:
            result["decision"] = card


def _with_lead(result, case, user, case_id=None) -> None:
    """A General User's "Find suitable banks" result: the case on their lead for the 9paisa team, and the lead for
    the result's "Yes, contact me" (LEADS_CRM, app/services/leads.py). Partners and staff never get one."""
    from app.services import leads
    if not leads.enabled() or not user or not isinstance(result, dict) or not result.get("top_lender"):
        return
    try:
        info = leads.case_summary_from_result(result, case)
        lead = leads.capture(user["id"], "find_banks", leads.result_case_key(user["id"], case_id, info), info, user=user)
    except Exception:
        log.exception("Lead from a result failed")
        return
    if lead:
        result["lead"] = lead


@router.post("/recommend/stream", dependencies=[Depends(rate_limited)])
def recommend_stream(body: CaseIn, user=Depends(CHAT_CALLER), um_session: str | None = Cookie(default=None)):
    """Server-sent events: 'step' for each agent step as it happens, then 'result' (or 'error')."""
    from app.rag.workflow import stream_recommendation
    case = prune_case(body.case)
    res = _reserve(user, "recommend", _size(case), body.case_id, session=um_session, use_plan=body.use_plan)

    def events():
        from app.intelligence import lender_status       # the compact comparison only for accounts allowed it
        lender_status.set_viewer(user)                   # (before bind, which copies the context)
        detail_states.set_viewer(user)                   # NATURAL_ANSWERS=admins
        gen, status = metering.bind(metering.Meter(res), stream_recommendation(case)), "stopped"
        result, t0 = None, time.monotonic()
        try:
            for kind, payload in gen:
                if kind == "result":
                    _with_rms(payload, case, user)
                    _with_lead(payload, case, user, body.case_id)
                    _audit(body.case_id, case, payload, user)
                    _with_next_action(user, case, payload, _ui_language(user, body.language))
                    status, result = "completed", payload
                    yield _sse("usage", _usage_event(res, usage.settle(res, status)))
                if kind == "result":
                    payload = source_policy.result_for(user, payload)
                yield f"event: {kind}\ndata: {json.dumps(payload, default=str)}\n\n"
        except ByokError as e:
            status = "failed"
            yield _sse("error", e.payload(_can_use_plan(user)))
        except Exception as e:
            status = "failed"
            log.exception("Recommendation failed")
            yield f"event: error\ndata: {json.dumps({'message': f'Recommendation failed: {type(e).__name__}.'})}\n\n"
        finally:
            gen.close()
            usage.settle(res, status)
            if status != "stopped":
                _monitor_result(user, body.case, result, res, t0)      # as sent: its personal fields are redacted
                _note_result_gaps(user, case, result)

    return StreamingResponse(close_on_disconnect(events()), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache"})


def _with_next_action(user, case: dict, result, lang: Optional[str] = None) -> None:
    """KNOWLEDGE_GAPS: the next-action card on a questionnaire result, for accounts allowed to see it. Never breaks
    the result."""
    from app.intelligence import lender_status, next_action
    if not isinstance(result, dict) or not lender_status.allowed(user):
        return
    try:
        card = next_action.for_result(case, result)
        if card:
            result["next_action"] = next_action.localised(card, lang)     # the questionnaire's language
    except Exception:
        log.exception("Next action failed for the recommendation; the result goes without it")


def _note_result_gaps(user, case: dict, result: Optional[dict]):
    """KNOWLEDGE_GAPS: the lenders a recommendation could not conclude on (from its comparison), or the whole loan
    type when no lender has rules for it. Never affects the result; never raises."""
    from app.services import knowledge_gaps
    gaps = knowledge_gaps.begin()
    if gaps is None or not result:
        return
    try:
        lt, where = case.get("loan_type") or "", str(case.get("location") or case.get("city") or "")
        if result.get("comparison"):
            knowledge_gaps.note_program_results(result["comparison"], lt, where, items=gaps)
        elif lt:
            knowledge_gaps._note(knowledge_gaps.LENDER_POLICY_MISSING, "", lt, knowledge_gaps.policy_fields_for(lt),
                                 f"No lender has verified {lt} rules in the app", (), where, items=gaps)
        knowledge_gaps.flush(user, gaps, "recommend")
    except Exception:
        log.exception("Could not note the recommendation's knowledge gaps")


def _monitor_result(user, case: dict, result: Optional[dict], res, t0: float):
    """Answer monitoring for a recommendation card (or its failure): what the card showed, never banker contacts."""
    from app.services import answer_log
    amount = case.get("loan_amount")
    question = "Lender recommendation" + (f": {case.get('loan_type')}" if case.get("loan_type") else "") + \
        (f", amount {amount}" if amount else "")
    text = ""
    if result:
        text = " | ".join(str(x) for x in (
            f"{result.get('top_lender')} - {result.get('program')}" if result.get("top_lender") else None,
            result.get("status"), result.get("indicative_eligibility"), result.get("message")) if x)
    answer_log.record(user, "chat", "result" if result else "error", question, text, mode="recommend", case=case,
                      lenders=[result["top_lender"]] if result and result.get("top_lender") else [],
                      provider=getattr(res, "billed_to", "plan"), latency_ms=int((time.monotonic() - t0) * 1000))


@router.post("/chat", dependencies=[Depends(rate_limited)])
def chat(body: ChatIn, user=Depends(CHAT_CALLER), um_session: str | None = Cookie(default=None)):
    from app.rag.chat import answer
    res = _reserve(user, "chat", _size(body.question, body.history, body.case, body.result), needs_rag=True,
                   session=um_session, use_plan=body.use_plan)
    try:
        with _metered(res):
            reply = {"answer": answer(body.question, prune_case(body.case), body.result, body.history)}
        _activity(user, "chat", "follow-up question")
        return reply
    except ByokError as e:
        raise _byok_http(e, user)
    except RuntimeError as e:
        raise HTTPException(503, str(e))
    except Exception:
        log.exception("Chat failed")
        raise HTTPException(502, "Could not answer right now. Try again.")


class ChatStreamIn(BaseModel):
    mode: Literal["ask", "kb"]
    question: str = Field(min_length=2, max_length=MAX_CHAT_INPUT_CHARS)
    history: List[Dict[str, str]] = Field(default_factory=list)
    case: Dict[str, Any] = Field(default_factory=dict)
    result: Dict[str, Any] = Field(default_factory=dict)
    loan_type: Optional[str] = None
    attachment_ids: List[str] = Field(default_factory=list, max_length=5)
    partial: str = Field(default="", max_length=20000)        # continue an answer that was cut off
    conversation_id: Optional[str] = Field(default=None, max_length=64)   # labels for the usage ledger only
    message_id: Optional[str] = Field(default=None, max_length=64)
    use_plan: bool = False            # retry on the Urban Money plan after the user's own key failed (BYOK)
    via: Literal["", "voice"] = ""    # "voice": the question was spoken (answer monitoring marks it); nothing else changes


def _sse(kind: str, payload) -> str:
    return f"event: {kind}\ndata: {json.dumps(payload, default=str, ensure_ascii=False)}\n\n"


def _customer_banker_handoff(user, question, history, loan_type=""):
    from app.core import permissions
    from app.rag import bankers
    if not permissions.general_style(permissions.effective_type(user)):     # General Users and Banking Partners
        return None
    prior = next((m.get("text", "") for m in reversed(history) if m.get("role") == "user"), "")
    if not bankers.contact_requested(question, prior):
        return None
    return bankers.HIDDEN, bankers.contact_products(question, loan_type or "", prior)


def _sponsored(user, body, answer: str, state: str = ""):
    """A sponsored card after a knowledge-base answer (see app/services/ads.py). Never after a follow-up about a
    recommendation, a continued answer, a "not found" reply or anything but an answer (a failed search, a
    clarifying question); an ad problem never affects the answer."""
    from app.rag.grounding import is_not_found
    from app.rag import smalltalk, states
    if body.mode != "kb" or body.partial or not answer.strip() or is_not_found(answer) or smalltalk.kind(body.question):
        return None
    if state and state not in (states.ANSWER_VERIFIED, states.ANSWER_PARTIALLY_VERIFIED, states.SOURCE_CONFLICT,
                               states.STALE_SOURCE, states.ALTERNATIVE_RESULTS_FOUND):
        return None
    try:
        from app.services import ads
        return ads.pick(user["id"], body.question, body.history)
    except Exception:
        log.exception("Could not choose an ad")
        return None


class QuestionEditIn(BaseModel):
    message_id: str = Field(max_length=64)                      # the question (a user message of this chat)
    text: str = Field(min_length=2, max_length=MAX_CHAT_INPUT_CHARS)
    title: str = Field(default="", max_length=200)              # the title the new text gives, and the one the old
    auto_title: str = Field(default="", max_length=200)         # text gave: a chat's title changes only if it is that


@router.post("/conversations/{cid}/edit", dependencies=[Depends(rate_limited)])
def question_edit(cid: str, body: QuestionEditIn, user=Depends(require_feature("new_chat")), um_session: str | None = Cookie(default=None)):
    """Edit a sent question (app/services/question_edit.py). Everything is checked first, the plan's limits included,
    so a refused edit changes nothing; the new answer is then asked for as usual, under a new message id."""
    from app.services import question_edit as qe
    try:
        conv, index = qe.locate(user["id"], cid, body.message_id, body.text)
    except qe.EditError as e:
        raise HTTPException(e.status, str(e))
    usage.settle(_reserve(user, "chat", _size(body.text), cid, None, needs_rag=True, session=um_session), "refused")
    try:
        out = qe.apply(user["id"], conv, index, body.text, body.title, body.auto_title)
    except accounts.AccountError as e:
        raise HTTPException(413, str(e))
    accounts.log(user["id"], "question_edited", cid)
    return out


@router.post("/chat/stream", dependencies=[Depends(rate_limited)])
def chat_stream(body: ChatStreamIn, user=Depends(require_feature("new_chat")), um_session: str | None = Cookie(default=None)):
    """Server-sent events for the chat UI: 'status' as each retrieval step starts, 'token' for each piece of
    text as the model writes it, 'replace' with the whole answer if it was rewritten after failing the source
    check, 'sources' (the passages the answer cites) when it is complete, 'verification' if a figure in the
    answer could not be found in those sources, then 'done' (or 'error')."""
    handoff = _customer_banker_handoff(user, body.question, body.history,
                                       body.loan_type or body.case.get("loan_type"))
    if handoff is not None:
        answer, products = handoff
        return StreamingResponse(iter([
            _sse("replace", answer),
            _sse("state", {"state": "BANKER_CONTACT_HANDOFF", "loan_products": products}),
            _sse("done", {}),
        ]), media_type="text/event-stream", headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})
    from app.rag.chat import attachment_chars, stream
    from app.services import attachments, chat_settings
    chat_settings.refresh()                          # the reservation below uses the attachment size in force
    files = attachments.load(user["id"], body.attachment_ids)
    case = prune_case(body.case)
    chars = _size(body.question, body.history, body.partial, case, body.result if body.mode == "ask" else None) + \
        sum(min(len(f[1]), attachment_chars()) for f in files)
    res = _reserve(user, "chat", chars, body.conversation_id, body.message_id, needs_rag=True, session=um_session,
                   use_plan=body.use_plan)

    def events():
        wrote, status, answer, state = False, "stopped", [], ""
        seen = {"sources": [], "unsupported": [], "confidence": None, "error_state": "", "t0": time.monotonic()}
        from app.services import rag_debug
        rag_debug.message_link.set((body.conversation_id, body.message_id))   # copied into the bound context below
        from app.rag import report_patterns
        # whether this account gets report blueprints (REPORT_PATTERNS_ONLY), and the one the answer followed
        pattern: dict = {"allow": report_patterns.allowed(user)}
        report_patterns.used.set(pattern)
        from app.services import knowledge_gaps          # KNOWLEDGE_GAPS: what the answer could not conclude
        gaps = knowledge_gaps.begin()                    # (before bind: the pipeline's context holds the list)
        from app.intelligence import lender_status       # the compact comparison only for accounts allowed it
        lender_status.set_viewer(user)
        detail_states.set_viewer(user)                   # NATURAL_ANSWERS=admins
        gen = metering.bind(metering.Meter(res), stream(
            body.mode, body.question, case, body.result, body.loan_type or case.get("loan_type"), body.history, files,
            body.partial, user_id=user["id"]))
        try:
            for kind, payload in gen:
                wrote = wrote or kind == "token"
                if kind == "token":
                    answer.append(payload)
                if kind == "replace":             # the answer was rewritten after the source check
                    answer[:] = [payload]
                if kind == "sources":             # admins only (source_policy); the log keeps them all
                    seen["sources"] = payload
                    payload = source_policy.sources_for(user, payload)
                if kind == "state":
                    state = payload.get("state", "")
                if kind == "verification":
                    seen["unsupported"] = payload.get("unsupported") or []
                if kind == "confidence":
                    seen["confidence"] = payload
                if kind == "next_action":                # KNOWLEDGE_GAPS: only accounts allowed to see it
                    from app.intelligence import lender_status
                    if not lender_status.allowed(user):
                        continue
                yield _sse(kind, payload)
            status = "completed"
            ad = _sponsored(user, body, "".join(answer), state)
            if ad:
                yield _sse("ad", ad)
            yield _sse("usage", _usage_event(res, usage.settle(res, status)))
            yield _sse("done", {})
            _activity(user, "chat" if body.mode == "ask" else "kb_question",
                      "streamed" + (f", {len(files)} attachment(s)" if files else ""))
        except ByokError as e:            # the user's own provider: named, never retried on the app's keys
            status = "failed"
            from app.rag import states
            seen["error_state"] = states.for_error(e)
            yield _sse("error", {**e.payload(_can_use_plan(user)), "partial": wrote, "state": states.for_error(e)})
        except RuntimeError as e:         # (also the month's AI budget reached: SpendCapReached, its own message)
            status = "failed"
            from app.rag import states
            from app.services.spend import SpendCapReached
            seen["error_state"] = states.for_error(e)
            code = {"code": SpendCapReached.code} if isinstance(e, SpendCapReached) else {}
            yield _sse("error", {"message": str(e), "partial": wrote, "state": states.for_error(e), **code})
        except Exception as e:
            status = "failed"
            from app.rag import states
            from app.rag.llm import rate_limit_message
            st = states.for_error(e)          # never reported as "not found"
            seen["error_state"] = st
            from app.rag.websearch import SearchFailed
            if isinstance(e, SearchFailed):           # the web search service, not the AI model
                log.warning("Chat stream: web search %s", e.status)
                yield _sse("error", {"message": str(e), "partial": wrote, "state": st,
                                     **({"code": "rate_limited"} if st == states.RATE_LIMITED else {})})
            elif st == states.RATE_LIMITED:
                log.warning("Chat stream stopped by the AI provider's rate limit: %s", str(e)[:300])
                yield _sse("error", {"message": rate_limit_message(e), "partial": wrote, "code": "rate_limited", "state": st})
            else:
                log.exception("Chat stream failed (%s)", st)
                yield _sse("error", {"message": states.ERROR_MESSAGES[st], "partial": wrote, "state": st})
        finally:
            gen.close()                       # a stopped answer records its (estimated) usage before release
            usage.settle(res, status)
            if status != "stopped":           # answer monitoring, when on (never affects the answer)
                from app.services import answer_log
                answer_log.record(user, "chat", "answer" if status == "completed" else "error", body.question,
                                  "".join(answer), mode=body.mode, case=body.case, loan_type=body.loan_type or "",
                                  conversation_id=body.conversation_id, message_id=body.message_id,
                                  sources=seen["sources"], unsupported=seen["unsupported"],
                                  confidence=seen["confidence"], state=state, error_state=seen["error_state"],
                                  provider=getattr(res, "billed_to", "plan"),
                                  latency_ms=int((time.monotonic() - seen["t0"]) * 1000),
                                  report_pattern=pattern.get("report_pattern", ""), via=body.via)
            if gaps is not None and status != "stopped":
                knowledge_gaps.note_answer_state(state or seen["error_state"], body.loan_type or case.get("loan_type") or "",
                                                 seen["unsupported"], items=gaps)
                knowledge_gaps.flush(user, gaps, "chat", conversation_id=body.conversation_id,
                                     message_id=body.message_id, sources=seen["sources"])

    return StreamingResponse(close_on_disconnect(events()), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


class MoreBankersIn(BaseModel):         # the answer state's more_bankers (app/rag/bankers.py Match.more)
    products: List[str] = Field(default_factory=list, max_length=6)
    city: str = Field(min_length=1, max_length=80)
    lenders: List[str] = Field(default_factory=list, max_length=20)
    exclude: List[str] = Field(default_factory=list, max_length=60)
    offset: int = Field(default=0, ge=0, le=10000)


@router.post("/bankers/more", dependencies=[Depends(rate_limited)])
def more_bankers(body: MoreBankersIn, user=Depends(require_feature("rm_contacts"))):
    """"Show more bankers" under a banker answer: the next page of the app's ranking, read from the RM lists.
    No model call, so no tokens are reserved; a plan without knowledge-base answers is refused as in the chat."""
    from app.rag import bankers
    from app.core import permissions
    if permissions.is_channel_partner(user):
        raise HTTPException(403, "Channel Partner answers show up to five ranked bankers.")
    plan = usage.plan_for(user["id"])
    if plan and not plan.get("rag_enabled", True) and get_settings().limits_on:
        raise HTTPException(403, {"code": "rag_not_in_plan", "plan": plan["name"],
                                  "message": f"Knowledge-base answers are not included in the {plan['name']} plan."})
    try:
        page = bankers.more_page(body.products, body.city, body.lenders, body.exclude, body.offset)
    except Exception:
        log.exception("More bankers failed")
        raise HTTPException(503, "Could not read the RM lists right now. Try again in a minute.")
    _activity(user, "more_bankers", f"{body.city}, offset {body.offset}")
    return page


# ------------------------------------------------------------------ admin: policies
def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")[:60] or "policy"


@router.post("/ingest", dependencies=[Depends(require_admin)])
async def ingest(file: UploadFile = File(...), lender: str = Form(default=""), loan_type: str = Form(default="")):
    """Upload a structured policy (.yaml) or a policy document (PDF, Word, text, spreadsheet, JSON, HTML, image)."""
    s = get_settings()
    filename = Path(file.filename or "").name
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS | POLICY_EXTENSIONS:
        raise HTTPException(400, f"Unsupported file type. Use: {', '.join(sorted(ALLOWED_EXTENSIONS | POLICY_EXTENSIONS))}")
    from app.rag.questionnaire import product_types
    if loan_type and loan_type not in product_types():
        raise HTTPException(400, "Unknown loan type.")
    data = await file.read()
    if len(data) > s.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, f"File is larger than {s.max_upload_mb} MB.")

    if ext in POLICY_EXTENSIONS:          # structured rules: validate, then store under a safe name
        try:
            pf = policies.parse_policy(data.decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as e:
            raise HTTPException(422, str(e)[:500])
        s.policy_dir.mkdir(parents=True, exist_ok=True)
        (s.policy_dir / f"{_slug(pf.lender)}.yaml").write_bytes(data)
        policies.reload()
        return {"filename": filename, "kind": "structured", "lender": pf.lender, "programs": len(pf.programs)}

    sha = file_hash(data)
    if audit.get_policy_doc(sha):
        raise HTTPException(409, "This exact file is already in the knowledge base.")
    s.upload_dir.mkdir(parents=True, exist_ok=True)
    stored = s.upload_dir / f"{sha}{ext}"            # never trust the uploaded name for paths
    stored.write_bytes(data)
    try:
        chunks = load_and_chunk(stored, source_name=filename, lender=lender.strip() or None, loan_type=loan_type or None)
    except Exception as e:
        stored.unlink(missing_ok=True)
        raise HTTPException(422, f"Could not read the file: {e}")
    from app.rag.vectorstore import add_documents, chunk_ids, flush
    n = add_documents(chunks, ids=chunk_ids(sha, len(chunks)))
    flush()
    audit.add_policy_doc(sha, filename, ext, lender.strip() or None, loan_type or None, n)
    return {"filename": filename, "kind": "document", "id": sha, "chunks_indexed": n}


@router.get("/policies", dependencies=[Depends(require_admin)])
def policy_list():
    stale_days, today = get_settings().policy_stale_days, date.today()
    programs = [{"id": p.id, "lender": p.lender, "program": p.name, "loan_type": p.loan_type, "sample": p.sample,
                 "policy_last_verified": str(p.policy_last_verified) if p.policy_last_verified else None,
                 "stale": p.policy_last_verified is None or (today - p.policy_last_verified).days > stale_days}
                for p in policies.load_programs()]
    return {"structured_programs": programs, "documents": audit.list_policy_docs()}


@router.delete("/policies/doc/{sha}", dependencies=[Depends(require_admin)])
def policy_delete(sha: str):
    row = audit.get_policy_doc(sha) if re.fullmatch(r"[0-9a-f]{64}", sha) else None
    if row is None:
        raise HTTPException(404, "Document not found.")
    from app.rag.vectorstore import chunk_ids, delete_documents, flush
    delete_documents(chunk_ids(sha, row["chunks"]))
    flush()
    (get_settings().upload_dir / f"{sha}{row['ext']}").unlink(missing_ok=True)
    audit.delete_policy_doc(sha)
    return {"deleted": row["filename"]}


# ------------------------------------------------------------------ Urban Money knowledge base
class AskIn(BaseModel):
    question: str = Field(min_length=2, max_length=500)
    loan_type: Optional[str] = None
    history: List[Dict[str, str]] = Field(default_factory=list)
    use_plan: bool = False


@router.post("/kb/ask", dependencies=[Depends(rate_limited)])
def kb_ask(body: AskIn, user=Depends(CHAT_CALLER), um_session: str | None = Cookie(default=None)):
    """Answer a question from the Urban Money knowledge base, with the source files used (admins only)."""
    handoff = _customer_banker_handoff(user, body.question, body.history, body.loan_type)
    if handoff is not None:
        return {"answer": handoff[0], "sources": [], "unsupported_figures": []}
    from app.rag.chat import ask_kb
    res = _reserve(user, "chat", _size(body.question, body.history), needs_rag=True, session=um_session,
                   use_plan=body.use_plan)
    try:
        with _metered(res):
            reply = ask_kb(body.question, body.loan_type, body.history)
        reply["sources"] = source_policy.sources_for(user, reply.get("sources"))
        _activity(user, "kb_question", body.loan_type or "")
        return reply
    except ByokError as e:
        raise _byok_http(e, user)
    except RuntimeError as e:
        raise HTTPException(503, str(e))
    except Exception:
        log.exception("KB question failed")
        raise HTTPException(502, "Could not answer right now. Try again.")


@router.post("/kb/sync", dependencies=[Depends(require_admin)])
def kb_sync(full: bool = False):
    """Re-scan the Urban Money folder in the background: index new / changed files, remove deleted ones."""
    from app.services import knowledge_base
    if knowledge_base.status["running"]:
        raise HTTPException(409, "A sync is already running.")

    def run():
        try:
            knowledge_base.sync(full=full)
        except Exception:
            log.exception("Knowledge-base sync failed")
    threading.Thread(target=run, daemon=True).start()
    return {"started": True, "full": full}


@router.get("/kb/status", dependencies=[Depends(require_admin)])
def kb_status():
    from app.services import knowledge_base
    root = knowledge_base.kb_root()
    return {"folder": str(root) if root else None, "sync": knowledge_base.status, "files": knowledge_base.files()}


@router.get("/audit", dependencies=[Depends(require_admin)])
def audit_list():
    return audit.recent()
