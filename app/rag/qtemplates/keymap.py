"""Saved chats started on the old questionnaire, continued with QUESTION_TEMPLATES=on (audit section 5.6).

Most keys are reused with their stored values, so an old answer simply counts. Where the template asks a different
question for the same fact, the old answer is carried to the new key here, never overwriting an answer the new key
already has, and nothing stored is deleted. The case is then asked only what is still missing.
"""
from typing import Callable, Dict

from app.rag.qtemplates import seed as S

_HL_BACK = {S.HL_NEW: "Builder Purchase", S.HL_RESALE: "Resale Purchase", S.HL_BT: "Balance Transfer",
            S.HL_SELF: "Self-construction", "BT + Top-up": "BT + Top-up", "Plot + Construction": "Self-construction"}
_LAP_BACK = {"Flat": "Flat", "House": "House", "Shop": "Shop", "Office": "Office",
             "Mixed-use building": "Mixed-use Building", "Factory": "Factory", "Warehouse": "Warehouse",
             "Open plot": "Open Plot"}
_OLD_CAR = {"New car purchase": S.CAR_NEW, "Used car purchase": S.CAR_USED, "Refinance / top-up": S.CAR_REFI}


def _yes_if_count(v):
    try:
        return "Yes" if float(str(v).replace(",", "")) > 0 else "No"
    except (TypeError, ValueError):
        return None


# new key -> how to read it from an old answer (None: no value)
MAP: Dict[str, Callable[[dict], object]] = {
    "hl_purpose_pick": lambda c: _HL_BACK.get(c.get("hl_purpose")),
    "lap_prop_type": lambda c: _LAP_BACK.get(c.get("prop_type")) if c.get("loan_type") == "LAP" else None,
    "car_txn": lambda c: _OLD_CAR.get(c.get("car_txn")) if c.get("car_txn") in _OLD_CAR else None,
    "dpd_6m_any": lambda c: _yes_if_count(c.get("overdue_6m")) if c.get("overdue_6m") not in (None, "") else None,
    "itr_turnover": lambda c: c.get("turnover") if c.get("turnover") and not c.get("turnover_2y") else None,
    "receipts_annual": lambda c: c.get("gross_receipts") if c.get("gross_receipts") and not c.get("receipts_2y") else None,
    "legal_structure": lambda c: c.get("constitution") if c.get("loan_type") == "LRD" else None,
}


def migrate(case: dict) -> dict:
    """A copy of the case with old answers carried to template keys (only where the new key is empty)."""
    out = dict(case)
    for new, read in MAP.items():
        if out.get(new) not in (None, ""):
            continue
        v = read(case)
        if v not in (None, ""):
            out[new] = v
    return out
