"""Eligibility bands: where a lender stands for a case, before any admin preference.

  Eligible       every loaded rule passes
  Conditional    no rule fails, but a deviation needs approval or the customer's detail is missing
  Not verified   the app has no rules for this lender, or its rules are silent on the customer's property type
  Not eligible   a rule fails

The rules engine decides (app/rag/rules.py, app/rag/lender_eligibility.py); this only sorts its results. A lender with
unknown rules is never treated as a pass or a rejection, and order inside a band stays as given until a preference rule
(a later stage) applies. Bands are always shown in the order of BANDS."""
from dataclasses import asdict, dataclass, field
from typing import Dict, List, Optional

from app.rag import lender_eligibility as le
from app.rag.rules import DEV, FAIL, PROPERTY_CHECK, UNKNOWN, property_text

ELIGIBLE, CONDITIONAL, NOT_VERIFIED, NOT_ELIGIBLE = "Eligible", "Conditional", "Not verified", "Not eligible"
BANDS = (ELIGIBLE, CONDITIONAL, NOT_VERIFIED, NOT_ELIGIBLE)

_FROM_OUTCOME = {le.ELIGIBLE: ELIGIBLE, le.CREDIT_CHECK: CONDITIONAL, le.MISSING: CONDITIONAL,
                 le.NO_POLICY: NOT_VERIFIED, le.NOT_ELIGIBLE: NOT_ELIGIBLE}
_FROM_STATUS = {"Strong Match": ELIGIBLE, "Possible - Credit Check Required": CONDITIONAL, "Not Suitable": NOT_ELIGIBLE}


@dataclass
class LenderBand:
    lender: str
    band: str
    reasons: List[str] = field(default_factory=list)
    program: str = ""
    policy_date: str = "Unknown"
    notes: List[str] = field(default_factory=list)        # warnings that do not change the band (a stale policy)
    status_code: str = ""                                  # lender_status code (KNOWLEDGE_GAPS), never above the band

    def to_dict(self) -> dict:
        return asdict(self)


def _silent(band: str, property_given: str, checked: List[str]) -> Optional[str]:
    """A property the customer has and the lender's rules do not mention: passing them says nothing about it."""
    if property_given and PROPERTY_CHECK not in checked:
        return f"This lender's rules do not cover {property_given} property; confirm it is accepted"
    return None


def _settle(band: str, reasons: List[str], silent: Optional[str]) -> tuple:
    if silent and band == ELIGIBLE:
        return NOT_VERIFIED, [silent]
    return band, reasons + ([silent] if silent and band == CONDITIONAL else [])


def of_result(r: dict, fields: Dict[str, str]) -> LenderBand:
    """One lender's outcome (lender_eligibility.evaluate_lender) for a chat customer's details."""
    lender, band = r["lender"], _FROM_OUTCOME[r["outcome"]]
    if band == NOT_VERIFIED:
        return LenderBand(lender, band, [f"{lender}'s {r.get('loan_type') or 'loan'} rules are not loaded"],
                          status_code=r.get("status_code", ""))
    reasons = r.get("failed") or ((r.get("deviations") or []) + (r.get("missing") or []))
    silent = _silent(band, property_text(le.case_from_profile(fields)), r.get("checked") or [])
    band, reasons = _settle(band, reasons, silent)
    return LenderBand(lender, band, reasons, r.get("program") or "", r.get("policy_last_verified") or "Unknown",
                      r.get("warnings") or [], _code(r, band))


def _code(r: dict, band: str) -> str:
    from app.intelligence import lender_status
    return lender_status.no_better_than(r.get("status_code", ""), band) if r.get("status_code") else ""


def for_lender(fields: Dict[str, str], lender: str) -> LenderBand:
    return of_result(le.evaluate_lender(fields, lender), fields)


def _checklist_open(result: dict, case: dict) -> List[str]:
    """LOAN_CHECKLIST=on: the program's checkpoints still open in the 21-point checklist (a detail to ask, or a
    deviation), as what to do. Empty when off, or when the program cannot be found."""
    from app.core.config import get_settings
    if get_settings().loan_checklist != "on" or not result.get("program_id"):
        return []
    from app.rag import checklist
    from app.rag.policies import programs_for
    program = next((p for p in programs_for(case.get("loan_type")) if p.id == result["program_id"]), None)
    if program is None:
        return []
    out = []
    for r in checklist.evaluate_checklist(case, program, result):
        if r.result == checklist.NEEDS_DETAIL:
            out.append(f"{r.name}: detail needed ({r.ask})" if r.ask else f"{r.name}: detail needed")
        elif r.result == checklist.DEVIATION:
            out.append(f"{r.name}: needs credit approval")
    return out


def for_program(result: dict, case: dict) -> LenderBand:
    """One rules-engine result (rules.evaluate) for a full case. With LOAN_CHECKLIST=on a lender with a checkpoint
    still open in the checklist (a detail to ask on a rule it has, or a deviation) is Conditional, never Eligible, and
    the open checkpoints are its reasons."""
    band = _FROM_STATUS[result["status"]]
    checks = result["checks"]
    wanted = {FAIL} if band == NOT_ELIGIBLE else {DEV, UNKNOWN}
    reasons = [f"{c['criterion']}: {c['detail']}" for c in checks if c["result"] in wanted]
    if band != NOT_ELIGIBLE:
        try:
            open_points = _checklist_open(result, case)
        except Exception:                               # the checklist never breaks a recommendation
            import logging
            logging.getLogger(__name__).exception("Checklist for the band failed; the rules engine's band stands")
            open_points = []
        if open_points:
            band, reasons = CONDITIONAL, list(dict.fromkeys(reasons + open_points))
    band, reasons = _settle(band, reasons, _silent(band, property_text(case), [c["criterion"] for c in checks]))
    return LenderBand(result["lender"], band, reasons, result["program"], result["policy_last_verified"],
                      [c["detail"] for c in checks if c["result"] == "warn"], _code(result, band))


def in_order(items: List[LenderBand]) -> List[LenderBand]:
    """By band; the order given stays inside each band."""
    return sorted(items, key=lambda x: BANDS.index(x.band))


def for_lenders(fields: Dict[str, str], lenders: List[str]) -> List[LenderBand]:
    return in_order([for_lender(fields, name) for name in dict.fromkeys(lenders)])
