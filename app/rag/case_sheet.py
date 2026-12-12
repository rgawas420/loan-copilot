"""The chat's case sheet (the questionnaire, app/rag/questionnaire.py) and its loan cases (app/services/loan_cases.py)
kept in step, without either silently overwriting the other.

Case sheet -> loan case, automatic: the sheet's answers are typed by the partner and checked by the questionnaire,
so each one that changed since it was last copied is written to the case the sheet is linked to (the active case
the first time, or a new case when the active one is another loan type). A detail changed later in chat stays until
the sheet's own answer changes again.

Loan case -> case sheet, on request ("Copy to case sheet"): the case's details go through the questionnaire's own
checks (intake.merge_fields); an answer the sheet already has is kept, and a detail the questionnaire rejects is
reported, never forced in. The sheet is then linked to that case.
"""
import logging
from typing import Dict, List, Optional, Tuple

from app.rag.case_memory import inr
from app.services import loan_cases
from app.services.loan_cases import LoanCase

log = logging.getLogger(__name__)

_EMPLOYMENT = {"Salaried": "Salaried", "Self-Employed Professional": "Self-employed professional",
               "Self-Employed Business": "Self-employed"}
_PROFILE = {v: k for k, v in _EMPLOYMENT.items()}
_RESIDENTIAL = {"Flat", "Independent House", "Row House"}
# sheet key -> case field, for amounts
_MONEY = {"loan_amount": "loan_amount", "existing_emi": "existing_emi", "net_salary": "monthly_income",
          "turnover": "annual_turnover", "itr_income": "annual_income", "agreement_value": "property_value",
          "market_value": "property_value"}
_SECURED_VALUE = {"Home Loan": "agreement_value", "LAP": "market_value", "LRD": "market_value"}


def _num(v) -> Optional[float]:
    from app.rag.eligibility import num
    return num(str(v)) if v not in (None, "") else None


def from_sheet(sheet: Optional[dict]) -> Tuple[Dict[str, str], Dict[str, float]]:
    """The loan case details in a case sheet: (field -> value as a case shows it, field -> amount)."""
    s = {k: v for k, v in (sheet or {}).items() if isinstance(k, str) and not k.startswith("_") and v not in (None, "")}
    facts, amounts = {}, {}
    if s.get("loan_type"):
        facts["loan_type"] = str(s["loan_type"])
    if s.get("profile") in _EMPLOYMENT:
        facts["employment"] = _EMPLOYMENT[s["profile"]]
    for key, f in _MONEY.items():
        if f in facts:
            continue
        a = _num(s.get(key))
        if key == "net_salary" and a is None:
            a = _num(s.get("gross_salary"))
        if a is not None and a > 0:
            facts[f], amounts[f] = inr(a), a
    if (c := _num(s.get("cibil"))) is not None and 300 <= c <= 900:
        facts["cibil"], amounts["cibil"] = str(int(c)), c
    if (a := _num(s.get("age"))) is not None and 18 <= a <= 80:
        facts["age"], amounts["age"] = f"{int(a)} years", a
    if (y := _num(s.get("business_years"))) is not None and y >= 0:
        facts["business_vintage"] = f"{y:g} years"
    if s.get("prop_use") in ("Residential", "Commercial", "Industrial"):
        facts["property_type"] = s["prop_use"]
    elif s.get("prop_type") in _RESIDENTIAL:
        facts["property_type"] = "Residential"
    from app.rag import checklist_flow
    if checklist_flow.is_on():
        for key in CHECKLIST_FIELDS:
            if s.get(key) not in (None, ""):
                facts[key] = str(s[key])
        if (a := _num(s.get("card_dues"))) is not None:
            facts["card_dues"], amounts["card_dues"] = inr(a), a
    from app.rag import business_intake
    if business_intake.applies(s):
        for key in business_intake.DETAIL_FIELDS + ("constitution",):
            if s.get(key) not in (None, ""):
                facts[key] = str(s[key])
    return facts, amounts


# The checklist's details: the same name on a loan case and in the case sheet (LOAN_CHECKLIST=on)
CHECKLIST_FIELDS = ("salary_mode", "salary_credits", "constitution", "occupancy", "facility", "ownership_proof",
                    "overdue_6m", "max_dpd_6m", "enquiries_6m", "card_dues", "employer_category", "bt_app_loan",
                    "bt_credit_card")


def to_sheet(case: LoanCase, sheet: Optional[dict]) -> Tuple[Dict[str, str], List[str]]:
    """(questionnaire answers from the case's details, the sheet keys left as they are because the sheet already
    answers them)."""
    from app.rag.questionnaire import LOAN_TYPES, case_loan_types
    sheet = sheet or {}
    f = case.facts
    from app.rag import detail_states
    if detail_states.is_on():     # the sheet holds answers: a confirmed-none EMI is 0; an unknown is left for the sheet
        f = {k: ("0" if detail_states.amount(k, v) == 0.0 else v) for k, v in f.items()
             if detail_states.state(k, v) != detail_states.UNKNOWN_STATE}
    lt = f.get("loan_type", "")
    if lt and lt not in case_loan_types() + LOAN_TYPES:
        lt = ""
    lt_sheet = sheet.get("loan_type") or lt
    out: Dict[str, str] = {}
    if lt:
        out["loan_type"] = lt
    if f.get("employment") in _PROFILE:
        out["profile"] = _PROFILE[f["employment"]]
    profile = sheet.get("profile") or out.get("profile", "")
    for field, key in (("loan_amount", "loan_amount"), ("existing_emi", "existing_emi"),
                       ("annual_turnover", "turnover"), ("cibil", "cibil")):
        if f.get(field):
            out[key] = f[field]
    if f.get("age"):
        out["age"] = str(int(case.amounts.get("age") or _num(f["age"]) or 0) or "")
    if f.get("business_vintage"):
        out["business_years"] = f"{_num(f['business_vintage']):g}" if _num(f["business_vintage"]) is not None else ""
    if f.get("monthly_income") and profile == "Salaried":
        out["net_salary"] = f["monthly_income"]
    if f.get("annual_income") and profile.startswith("Self-Employed"):
        out["itr_income"] = f["annual_income"]
    if f.get("property_value") and lt_sheet in _SECURED_VALUE:
        out[_SECURED_VALUE[lt_sheet]] = f["property_value"]
    if f.get("property_type") in ("Residential", "Commercial", "Industrial") and lt_sheet == "LAP":
        out["prop_use"] = f["property_type"]
    from app.rag import car_intake, checklist_flow
    if checklist_flow.is_on():
        for key in CHECKLIST_FIELDS:
            if f.get(key):
                out[key] = f[key]
        if f.get("tenure") and (m := car_intake.months(f["tenure"])):
            out["tenure_months"] = str(m)
    from app.rag import business_intake
    if business_intake.applies({"loan_type": lt_sheet}):
        for key in business_intake.DETAIL_FIELDS + ("constitution",):
            if f.get(key):
                out[key] = f[key]
        if f.get("tenure") and lt_sheet in (business_intake.MACHINERY, business_intake.MEDICAL) and \
                (m := car_intake.months(f["tenure"])):
            out["tenure_months"] = str(m)
        if lt_sheet in business_intake.TYPES:     # the profile follows the loan type; "turnover" is not asked there
            out.pop("profile", None), out.pop("turnover", None), out.pop("itr_income", None)
    out = {k: v for k, v in out.items() if v}
    kept = [k for k in out if sheet.get(k) not in (None, "")]
    return {k: v for k, v in out.items() if k not in kept}, kept


def sync(user_id: Optional[int], conversation_id: Optional[str], sheet: Optional[dict]) -> List[loan_cases.Change]:
    """Copy the case sheet's changed answers into its linked case (see the module docstring). Returns what changed."""
    facts, amounts = from_sheet(sheet)
    if not facts or not user_id or not conversation_id:
        return []
    link = loan_cases.sheet_link(user_id, conversation_id)
    linked, snapshot = link if link else (None, {})
    changed = {k: v for k, v in facts.items() if snapshot.get(k) != v}
    if not changed:
        return []
    cases = loan_cases.cases(user_id, conversation_id)
    target = next((c for c in cases if c.id == linked), None)
    if target is None:
        active = next((c for c in cases if c.active), None)
        lt = facts.get("loan_type")
        if active is not None and (not lt or not active.get("loan_type") or active.get("loan_type") == lt):
            target = active
        else:
            target = loan_cases.create(user_id, conversation_id, "Case sheet")
        if target is None:
            return []
    got = loan_cases.record(user_id, conversation_id, target.id, changed, amounts, kind="case_sheet",
                            source="case sheet")
    loan_cases.link_sheet(user_id, conversation_id, target.id, facts)
    return got
