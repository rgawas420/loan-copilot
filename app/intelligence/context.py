"""What one turn was about, in the same shape for every chat: its type, intent, product, case, the rules applied, the
calculations used and each lender's outcome.

Read from what the flows already worked out, so it costs no model call. It holds ids, names, versions and outcomes:
no document text, and no input values (those stay in the flow's own trace, which it points to). It is admin-side
only: never sent to partners. Nothing here may break an answer, so every builder logs a failure and carries on."""
import logging
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import asdict, dataclass, field
from typing import Dict, List, Optional

from app.core.config import get_settings

log = logging.getLogger(__name__)

OFF, SHADOW, ON = "off", "shadow", "on"
NOT_ASSESSED = "not_assessed"           # the verification status arrives with answer validation

# The fixed intent catalogue: what Response Instructions match on. Each comes from the app's own routing.
SMALLTALK = "smalltalk"
CLARIFY = "clarification"
CASE_UPDATE = "case_update"
CUSTOMER_CASE = "customer_case"
CALCULATION = "calculation"
BANKER_LOOKUP = "banker_lookup"
TABLE_LOOKUP = "table_lookup"
STATEMENT = "statement_analysis"
FINANCIALS = "financial_analysis"
GST = "gst_analysis"
INCOME_DOCS = "income_documents"
CROSS_CHECK = "document_cross_check"
POLICY_CHECK = "policy_check"
LENDER_MATCH = "lender_recommendation"
WEB = "web_search"
DOCUMENT_QUESTION = "document_question"
POLICY_QUESTION = "policy_question"
CHECKLIST = "loan_checklist"          # "what is still pending?" for a case: written by the app from the checklist

NEW_CHAT, FOLLOW_UP, DOCUMENT_CHAT, RECOMMENDATION = "new_chat", "recommendation_follow_up", "document_chat", "recommendation"
_CHAT_TYPES = {"kb": NEW_CHAT, "ask": FOLLOW_UP}


_preview: ContextVar[Optional[dict]] = ContextVar("ai_preview", default=None)


@contextmanager
def previewing(rules: Dict[str, List[dict]]):
    """The AI Playground: inside this block the engine is on, and exactly these rules are in force."""
    token = _preview.set(rules)
    try:
        yield
    finally:
        _preview.reset(token)


def preview_rules(kind: str) -> Optional[List[dict]]:
    p = _preview.get()
    return None if p is None else p.get(kind, [])


def mode() -> str:
    if _preview.get() is not None:
        return ON
    m = (get_settings().ai_engine or "").strip().lower()
    return m if m in (SHADOW, ON) else OFF


def active() -> bool:
    return mode() != OFF


@dataclass
class TurnContext:
    chat_type: str
    intent: str
    product: str = ""
    case_id: Optional[str] = None
    case_version: str = ""
    state: str = ""                                     # the answer's state (app/rag/states.py)
    verification: str = NOT_ASSESSED
    rule_versions: Dict[str, int] = field(default_factory=dict)
    calculations: List[dict] = field(default_factory=list)
    lenders: List[dict] = field(default_factory=list)
    resolutions: List[str] = field(default_factory=list)   # conflicts between rules, and which one won

    def to_dict(self) -> dict:
        return {"engine": mode(), **asdict(self)}


def _lenders(rows) -> List[dict]:
    return [{"lender": r.get("lender"), "outcome": r.get("outcome"), **({"band": r["band"]} if r.get("band") else {})}
            for r in rows or [] if isinstance(r, dict)]


def _versions(*rules: Optional[dict]) -> Dict[str, int]:
    return {k: v for r in rules for k, v in ((r or {}).get("rule_versions") or {}).items()}


def _calcs(calculation: Optional[dict]) -> List[dict]:
    """New Chat's calculation trace: the typed formula library's, or the calculators'."""
    if not calculation:
        return []
    out = [{"formula": c.get("formula"), "inputs": sorted(c.get("inputs") or {}), "result": c.get("result"),
            "status": c.get("status"), "missing": c.get("missing") or []} for c in calculation.get("calcs") or []]
    if calculation.get("calculator"):
        out.append({"formula": calculation["calculator"], "inputs": sorted(calculation.get("inputs") or {}),
                    "result": None, "status": "computed", "missing": []})
    return out


def chat_intent(data: dict) -> str:
    route = str(data.get("route") or "") if not isinstance(data.get("route"), dict) else ""
    if route.startswith("direct"):
        return SMALLTALK
    if route.endswith("web") or route == "web":
        return WEB
    if data.get("calculation"):
        return CALCULATION
    if data.get("profile"):
        return CUSTOMER_CASE
    if data.get("bankers") or data.get("rm_cities"):
        return BANKER_LOOKUP
    if data.get("lookup") or data.get("survey"):
        return TABLE_LOOKUP
    if data.get("statement"):
        return STATEMENT
    if data.get("financials"):
        return FINANCIALS
    return POLICY_QUESTION


def _with_scores(lenders: List[dict], comparison: Optional[dict]) -> List[dict]:
    """BANK_COMPARE=on: each lender's Bank Fit Score, band and rank as the answer showed them (no input values)."""
    if not comparison:
        return lenders
    rows = {r["lender"]: r for r in comparison.get("rows") or []}
    out = [{**l, **({"fit_score": rows[l["lender"]]["score"], "fit_rank": rows[l["lender"]]["rank"]}
                    if l.get("lender") in rows else {})} for l in lenders]
    have = {l.get("lender") for l in out}
    out += [{"lender": n, "band": r["band"], "fit_score": r["score"], "fit_rank": r["rank"]}
            for n, r in rows.items() if n not in have]
    return out


def _from_chat(data: dict) -> TurnContext:
    case, plan = data.get("case_memory") or {}, ((data.get("retrieval") or {}).get("plan") or {})
    fields = (data.get("profile") or {}).get("fields") or {}
    products, rule = plan.get("products") or [], data.get("response_rule") or {}
    return TurnContext(chat_type=_CHAT_TYPES.get(data.get("mode"), str(data.get("mode") or "")),
                       intent=chat_intent(data),
                       product=fields.get("loan_type") or plan.get("loan_type") or (products[0] if products else ""),
                       case_id=case.get("case"), state=(data.get("state") or {}).get("state") or "",
                       verification=((data.get("state") or {}).get("verification") or {}).get("status") or NOT_ASSESSED,
                       calculations=_calcs(data.get("calculation")),
                       lenders=_with_scores(_lenders(data.get("lender_outcomes")), data.get("bank_comparison")),
                       rule_versions=_versions(rule, data.get("lender_rule")), resolutions=rule.get("resolutions") or [])


def traced(data: dict) -> dict:
    """A New Chat trace with its turn context, for saving. The dict passed in is not changed."""
    if not active():
        return data
    try:
        return {**data, "intelligence": _from_chat(data).to_dict()}
    except Exception:
        log.exception("Turn context failed (New Chat)")
        return data


def document_intent(meta: dict) -> str:
    if meta.get("lenders"):
        return LENDER_MATCH
    if meta.get("policy"):
        return POLICY_CHECK
    if meta.get("calc"):
        return CALCULATION
    if meta.get("gst"):
        return GST
    if meta.get("financials"):
        return FINANCIALS
    if meta.get("income"):
        return INCOME_DOCS
    if meta.get("cross_check"):
        return CROSS_CHECK
    if meta.get("analysis"):
        return STATEMENT
    return DOCUMENT_QUESTION


def for_document_answer(meta: dict, product: str = "", rule: Optional[dict] = None,
                        lender_rule: Optional[dict] = None) -> dict:
    """{"intelligence": ...} to add to a Document Chat answer's saved meta; {} when off."""
    if not active():
        return {}
    try:
        calcs = [{"formula": c.get("formula_id"), "version": c.get("version"), "inputs": sorted(c.get("inputs") or {}),
                  "result": (c.get("result") or {}).get("value"), "status": (c.get("result") or {}).get("status"),
                  "hypothetical": bool(c.get("hypothetical"))} for c in meta.get("calc") or []]
        lend = meta.get("lenders") or {}
        turn = TurnContext(chat_type=DOCUMENT_CHAT, intent=document_intent(meta),
                           product=product or lend.get("loan_type") or "",
                           case_id=(meta.get("case_memory") or {}).get("case"), case_version=meta.get("case") or "",
                           verification=(meta.get("verification_status") or {}).get("status") or NOT_ASSESSED,
                           calculations=calcs, lenders=_lenders(lend.get("outcomes")),
                           rule_versions=_versions(rule, lender_rule),
                           resolutions=(rule or {}).get("resolutions") or [])
        return {"intelligence": turn.to_dict()}
    except Exception:
        log.exception("Turn context failed (Document Chat)")
        return {}


def for_recommendation(case_id: Optional[str], case: dict, result: dict) -> Optional[dict]:
    """The turn context of a full recommendation, for the audit log; None when off."""
    if not active():
        return None
    try:
        from app.intelligence import preference
        lenders = [{"lender": r.get("lender"), "outcome": r.get("status")} for r in result.get("comparison") or []]
        plan = preference.plan_for(case) if lenders else None
        return TurnContext(chat_type=RECOMMENDATION, intent=LENDER_MATCH, product=case.get("loan_type") or "",
                           case_id=case_id, lenders=lenders,
                           rule_versions=_versions(plan.trace() if plan else None)).to_dict()
    except Exception:
        log.exception("Turn context failed (recommendation)")
        return None
