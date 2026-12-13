"""New Chat's "Fill the form" (CUSTOMER_TEMPLATES_PROMPT.md section 5, stage 5): the whole template as a form, next to
the question-by-question chat and free text. All three write the same case, through the same validation
(questionnaire.apply_answer), so a value typed in the form is checked, stored and kept exactly as a chat answer is.

The case lives in the partner's conversation, as before: a draft is the conversation's case (saved with the chat), so
it resumes when the chat is opened again. Only with QUESTION_TEMPLATES=on and a loan type that has a template.
"""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.deps import feature_caller

# "Fill the form" is for partners and Users (customers); with ACCOUNT_TYPES=on it also needs a login (app/api/deps.py).
FORM_CALLER = feature_caller("templates_form")

router = APIRouter(prefix="/api/questionnaire/form")
MAX_ANSWERS = 300


class FormIn(BaseModel):
    case: Dict[str, Any] = Field(default_factory=dict)
    language: Optional[str] = None


class FormSaveIn(BaseModel):
    case: Dict[str, Any] = Field(default_factory=dict)
    answers: Dict[str, Any] = Field(default_factory=dict)     # key -> value; "" or None clears; "Skip" skips
    confirm: List[str] = Field(default_factory=list, max_length=MAX_ANSWERS)   # keys whose unusual value is confirmed
    language: Optional[str] = None


def _form(case: dict) -> dict:
    from app.rag import questionnaire as qn
    from app.rag.qtemplates import flow as tflow
    qs = tflow._applicable(case)
    crit = set(qn.critical_keys(case))
    sk = tflow.skipped(case)
    orig = case.get("_original") or {}
    sections, order = [], {}
    for q in qs:
        k = q["key"]
        kind = qn.kind_of(next(x for x in qn.applicable(case) if x.key == k))
        v = case.get(k)
        item = {"key": k, "label": q["label"], "kind": kind, "required": q["required"], "doc": q["type"] == "doc",
                "needed_for_lenders": k in crit, "options": tflow._labels(q["options"]),
                "value": orig.get(k, v) if v not in (None, "") else None, "skipped": k in sk,
                "help": q.get("help"), "placeholder": qn.PLACEHOLDER.get(kind, "")}
        if q["section_title"] not in order:
            order[q["section_title"]] = len(sections)
            sections.append({"title": q["section_title"], "questions": []})
        sections[order[q["section_title"]]]["questions"].append(item)
    ready, msg = qn.intake_complete(case)
    missing_req = [{"key": k, "label": qn.label_of(k)} for k in tflow.unanswered_required(case)]
    t = tflow.template_for(case) or {}
    return {"sections": sections, "ready": ready, "message": msg, "missing_required": missing_req,
            "missing_for_lenders": [{"key": k, "label": qn.label_of(k)} for k in qn.missing_critical(case)],
            "answered": sum(1 for q in qs if case.get(q["key"]) not in (None, "")), "total": len(qs),
            "template": {"title": t.get("title"), "version": (case.get("_template") or {}).get("version")},
            "case_ref": (case.get("_template") or {}).get("ref")}     # the case's documents (stage 6)


def _localised(form: dict, lang: Optional[str]) -> dict:
    """The form in the partner's language (MULTILINGUAL): labels, help, section titles and the shown option words.
    Keys, option values and answers never change; option_labels sit beside the options, as in the chat."""
    if not lang:
        return form
    from app.rag import localise
    out = dict(form)
    out["sections"] = []
    for s in form["sections"]:
        qs = []
        for q in s["questions"]:
            q = {**q, "label": localise.ui(q["label"], lang), "help": localise.ui(q.get("help"), lang),
                 "placeholder": localise.ui(q.get("placeholder"), lang)}
            if q.get("options"):
                q["option_labels"] = [localise.ui(o, lang) for o in q["options"]]
            qs.append(q)
        out["sections"].append({**s, "title": localise.ui(s["title"], lang), "questions": qs})
    for k in ("missing_required", "missing_for_lenders"):
        out[k] = [{**m, "label": localise.ui(m["label"], lang)} for m in form[k]]
    out["message"] = localise.ui(form.get("message"), lang)
    out["language"] = lang
    return out


def _lang(user, requested: Optional[str]) -> Optional[str]:
    from app.api.routes import _ui_language
    return _ui_language(user, requested)


def _require_template(case: dict) -> dict:
    from app.rag import questionnaire as qn
    from app.rag.qtemplates import flow as tflow
    case = qn.prune_case(case)
    if not tflow.applies(case):
        raise HTTPException(409, "The form is available once a loan type with a template is chosen "
                                 "(QUESTION_TEMPLATES=on).")
    return case


@router.post("")
def form(body: FormIn, user=Depends(FORM_CALLER)):
    case = _require_template(body.case)
    return {"case": case, "form": _localised(_form(case), _lang(user, body.language))}


@router.post("/save")
def form_save(body: FormSaveIn, user=Depends(FORM_CALLER)):
    """Apply the form's answers in template order (an answer can show or hide later questions). Each is validated
    as a chat answer is; a refused one is reported by key and the rest are still saved."""
    from app.rag import questionnaire as qn
    from app.rag.qtemplates import flow as tflow
    if len(body.answers) > MAX_ANSWERS:
        raise HTTPException(400, f"Up to {MAX_ANSWERS} answers at once.")
    case = _require_template(body.case)
    pending = {k: v for k, v in body.answers.items() if k != "loan_type"}
    errors, confirm, done = {}, {}, []
    for _ in range(len(pending) + 1):                      # template order; later questions may appear meanwhile
        order = [q["key"] for q in tflow._applicable(case)]
        key = next((k for k in order if k in pending), None)
        if key is None:
            break
        value = pending.pop(key)
        if value is None or (isinstance(value, str) and not value.strip()):
            if case.get(key) not in (None, ""):
                old = case.pop(key)
                (case.get("_original") or {}).pop(key, None)
                case = qn.prune_case(case)
                tflow.record(case, key, old, None, source="form")
                done.append(key)
            continue
        if isinstance(value, list):
            value = ", ".join(map(str, value))
        new, err = qn.apply_answer(case, key, str(value), confirm=key in body.confirm)
        if isinstance(err, qn.NeedsConfirm):
            confirm[key] = str(err)
        elif err:
            errors[key] = err
        else:
            case = new
            done.append(key)
    for key in pending:                                     # no longer asked for this case (a branch changed)
        errors.setdefault(key, "This question does not apply to this case any more.")
    from app.rag import localise
    lang = _lang(user, body.language)
    payload = localise.ui_payload(qn.next_payload(case), lang)
    return {"case": case, "form": _localised(_form(case), lang), "saved": done,
            "errors": {k: localise.ui(v, lang) for k, v in errors.items()},
            "confirm": {k: localise.ui(v, lang) for k, v in confirm.items()},
            **{k: payload[k] for k in ("question", "answered", "total", "ready", "message", "summary")}}
