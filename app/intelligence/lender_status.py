"""One lender status model (KNOWLEDGE_GAPS_PROMPT.md phase 2; KNOWLEDGE_GAPS_AUDIT.md decisions 2-6).

Every lender result gets two separate answers and one code:

  coverage     what the app knows about the lender's policy
                 verified      a current rule set (hand-written with a recent verification date, or approved facts
                               in force)
                 outdated      verified more than POLICY_STALE_DAYS ago, or a hand-written file with no date
                 conflict      two approved values for the same fact disagree, so that rule is left out
                 sample        a fictitious sample lender (tests and demos): never a real policy
                 not_available no rules for this lender and loan type
                 read_failed   the lender's policy file could not be read
  evaluation   what the checks that exist say about this customer
                 match / possible (a deviation needs approval) / more_info (a customer detail is missing) /
                 no_match (a check fails) / not_evaluated

  status_code  one of CODES, from both:
                 RETRIEVAL_FAILURE          coverage read_failed
                 POLICY_NOT_AVAILABLE       coverage not_available or sample
                 DOES_NOT_MATCH             a check fails on a verified rule set (every FAIL is a hard rule, decision 5)
                 POLICY_OUTDATED            outdated: never a match, and a failure on it is only "to confirm"
                 POLICY_CONFLICT            conflict: never a match (the missing rule could decide it)
                 MORE_INFORMATION_REQUIRED  verified, nothing fails, a customer detail is missing (or the rules are
                                            silent on a condition the case needs, such as its property type)
                 POSSIBLE_MATCH             verified, nothing fails or is missing, a deviation needs approval
                 STRONG_MATCH               verified and every check passes

Missing policy is never a failed rule, and a missing customer detail is never a deviation. The rules engine
(app/rag/rules.py) still decides every check; this only names the result. Today's fields (status, outcome, band) are
unchanged: the code is added beside them, and shown only with KNOWLEDGE_GAPS on (allowed()).
"""
from contextvars import ContextVar
from typing import Dict, Iterable, List, Optional

from app.core.config import get_settings

STRONG_MATCH, POSSIBLE_MATCH, MORE_INFORMATION_REQUIRED = "STRONG_MATCH", "POSSIBLE_MATCH", "MORE_INFORMATION_REQUIRED"
POLICY_NOT_AVAILABLE, RETRIEVAL_FAILURE = "POLICY_NOT_AVAILABLE", "RETRIEVAL_FAILURE"
POLICY_OUTDATED, POLICY_CONFLICT, DOES_NOT_MATCH = "POLICY_OUTDATED", "POLICY_CONFLICT", "DOES_NOT_MATCH"
# best first: a lender with several programs takes its best program's code
CODES = (STRONG_MATCH, POSSIBLE_MATCH, MORE_INFORMATION_REQUIRED, POLICY_OUTDATED, POLICY_CONFLICT,
         POLICY_NOT_AVAILABLE, RETRIEVAL_FAILURE, DOES_NOT_MATCH)

VERIFIED, OUTDATED, CONFLICT, SAMPLE, NOT_AVAILABLE, READ_FAILED = (
    "verified", "outdated", "conflict", "sample", "not_available", "read_failed")
MATCH, POSSIBLE, MORE_INFO, NO_MATCH, NOT_EVALUATED = "match", "possible", "more_info", "no_match", "not_evaluated"

LABELS = {STRONG_MATCH: "Strong match", POSSIBLE_MATCH: "Possible match",
          MORE_INFORMATION_REQUIRED: "More information required", POLICY_NOT_AVAILABLE: "Policy not available",
          RETRIEVAL_FAILURE: "Policy could not be read", POLICY_OUTDATED: "Policy outdated",
          POLICY_CONFLICT: "Policy conflict", DOES_NOT_MATCH: "Does not match"}
MEANING = {
    STRONG_MATCH: "Every condition in this lender's current verified policy is met. Not a sanction.",
    POSSIBLE_MATCH: "No condition fails, but one needs the lender's approval as a deviation.",
    MORE_INFORMATION_REQUIRED: "No condition fails so far, but a customer detail (or a lender condition the policy "
                               "does not state) is needed to check the rest.",
    POLICY_NOT_AVAILABLE: "The app has no verified policy for this lender and loan type, so nothing is concluded: "
                          "this is not a rejection.",
    RETRIEVAL_FAILURE: "This lender's policy is in the app but could not be read, so nothing is concluded.",
    POLICY_OUTDATED: "This lender's policy has not been verified recently, so it is not treated as current: confirm "
                     "it with the RM.",
    POLICY_CONFLICT: "Two verified values in this lender's policy disagree, so it needs verification before a "
                     "conclusion.",
    DOES_NOT_MATCH: "A condition in this lender's current verified policy is not met.",
}
_FROM_FACTS = "Approved policy facts"            # source of programs built by app/services/fact_programs.py


# ------------------------------------------------------------------ switch
def mode() -> str:
    m = (get_settings().knowledge_gaps or "off").strip().lower()
    return m if m in ("off", "admin", "on") else "off"


def allowed(user: Optional[dict]) -> bool:
    """The new statuses and screens are shown to this account: on = everyone; admin = admins only."""
    m = mode()
    return m == "on" or (m == "admin" and bool(user) and user.get("role") == "admin")


# the account an answer is being prepared for: the chat pipeline does not know the user, so the route sets it
# (before metering.bind, which copies the context) and code deep in the answer asks shown()
_viewer: ContextVar[Optional[dict]] = ContextVar("lender_status_viewer", default=None)


def set_viewer(user: Optional[dict]) -> None:
    _viewer.set(user)


def shown() -> bool:
    """The new statuses are shown in the answer being prepared (its account is allowed())."""
    return allowed(_viewer.get())


# ------------------------------------------------------------------ helpers
def _key(name: str) -> str:
    from app.services.banker_directory import canonical_lender, key
    return key(canonical_lender(name or "")[0])


def conflict_fields(lender: str, loan_type: str) -> List[str]:
    """The fields left out of this lender's rules because approved facts disagree (fact_programs.conflicts)."""
    try:
        from app.services import fact_programs
        rows = fact_programs.conflicts()
    except Exception:                             # facts are optional here
        return []
    k = _key(lender)
    return sorted({f for r in rows if r.get("loan_type") == loan_type and _key(r.get("lender", "")) == k
                   for f in r.get("fields") or []})


def read_failed(lender: str, loan_type: str) -> bool:
    """A policy file naming this lender (and this loan type, or no readable loan type) could not be read."""
    try:
        from app.rag.policies import load_errors
        errors = load_errors()
    except Exception:
        return False
    k = _key(lender)
    return any(k in {_key(x) for x in e.get("lenders") or []}
               and (not e.get("loan_types") or loan_type in e["loan_types"]) for e in errors)


def evaluation_of(checks: Iterable[dict]) -> str:
    results = {c.get("result") for c in checks}
    if "fail" in results:
        return NO_MATCH
    if "unknown" in results:
        return MORE_INFO
    if "deviation" in results:
        return POSSIBLE
    return MATCH


def coverage_of(program_result: dict, today=None, conflicts: Iterable[str] = ()) -> str:
    """The coverage of one rules-engine program result (rules.evaluate)."""
    from datetime import date
    if program_result.get("sample"):
        return SAMPLE
    if list(conflicts):
        return CONFLICT
    verified = program_result.get("policy_last_verified")
    from_facts = str(program_result.get("source") or "").startswith(_FROM_FACTS)
    if not verified or verified == "Unknown":
        return VERIFIED if from_facts else OUTDATED   # approved facts in force are current by their own dates
    try:
        when = date.fromisoformat(str(verified)[:10])
    except ValueError:
        return OUTDATED
    return OUTDATED if ((today or date.today()) - when).days > get_settings().policy_stale_days else VERIFIED


def code_of(coverage: str, evaluation: str) -> str:
    if coverage == READ_FAILED:
        return RETRIEVAL_FAILURE
    if coverage in (NOT_AVAILABLE, SAMPLE):
        return POLICY_NOT_AVAILABLE
    if evaluation == NO_MATCH and coverage in (VERIFIED, CONFLICT):
        return DOES_NOT_MATCH                       # a verified rule fails; the conflicting one was not used
    if coverage == OUTDATED:
        return POLICY_OUTDATED
    if coverage == CONFLICT:
        return POLICY_CONFLICT
    return {MORE_INFO: MORE_INFORMATION_REQUIRED, POSSIBLE: POSSIBLE_MATCH, MATCH: STRONG_MATCH}.get(
        evaluation, POLICY_NOT_AVAILABLE)


def for_program(program_result: dict, loan_type: str = "", today=None, policy_silent: Iterable[str] = ()
                ) -> Dict[str, object]:
    """{coverage, evaluation, status_code, conflict_fields, policy_silent} for one rules.evaluate() result.
    policy_silent: conditions this case needs that the lender's rules do not state (a property type they never
    mention): a lender condition to confirm, so the result is at best MORE_INFORMATION_REQUIRED, never a match."""
    fields = conflict_fields(program_result.get("lender", ""), loan_type) if loan_type else []
    coverage = coverage_of(program_result, today, fields)
    evaluation = evaluation_of(program_result.get("checks") or [])
    silent = list(policy_silent)
    if silent and evaluation in (MATCH, POSSIBLE):
        evaluation = MORE_INFO
    return {"coverage": coverage, "evaluation": evaluation, "status_code": code_of(coverage, evaluation),
            "conflict_fields": fields, "policy_silent": silent}


def no_better_than(code: str, band_says: str) -> str:
    """A code never more positive than the band shown beside it (bands.py: the checklist's open points, a silent
    property): Eligible allows any code; Conditional / Not verified at best MORE_INFORMATION_REQUIRED."""
    if band_says in ("Conditional", "Not verified") and code == STRONG_MATCH:
        return MORE_INFORMATION_REQUIRED
    return code


def without_program(lender: str, loan_type: str) -> Dict[str, object]:
    """The status of a lender with no rules for the loan type: could not be read, conflicting facts (so no program
    could be built), or simply not available. Never a rejection."""
    if read_failed(lender, loan_type):
        coverage = READ_FAILED
    else:
        fields = conflict_fields(lender, loan_type)
        if fields:
            return {"coverage": CONFLICT, "evaluation": NOT_EVALUATED, "status_code": POLICY_CONFLICT,
                    "conflict_fields": fields, "policy_silent": []}
        coverage = NOT_AVAILABLE
    return {"coverage": coverage, "evaluation": NOT_EVALUATED, "status_code": code_of(coverage, NOT_EVALUATED),
            "conflict_fields": [], "policy_silent": []}


def best(statuses: Iterable[dict]) -> Optional[dict]:
    """The best of several programs' statuses (CODES order): a lender fails only when every program fails."""
    items = [s for s in statuses if s and s.get("status_code") in CODES]
    return min(items, key=lambda s: CODES.index(s["status_code"])) if items else None


def label(code: str) -> str:
    return LABELS.get(code, code)
