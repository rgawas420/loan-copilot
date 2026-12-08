"""The three questions lender screening needs that no intake asked (LENDER_RULES_PROMPT.md Stage 2;
LENDER_RULES_AUDIT.md decision 3), and the reader for what partners already type about them.

    dpd_older  every loan type: any DPD on a loan or card before the last 6 months?   (has_dpd, rules 1, 4, 9)
    pl_od      Personal Loan: wanted as an overdraft (OD / flexi)?                    (rule PL_OD)
    hl_od      Home Loan: wanted as an overdraft (MaxGain-type)?                      (rule HL_OD)

Asked only while LENDER_RULES is not off: with the switch off the intake is exactly as before. Every one is required
(the intake skips nothing), with "Do Not Know" offered, as for the other credit questions. Each is placed after the
question it belongs with (the DPD question after the 6-month overdue questions; the OD questions after the purpose
or balance-transfer questions), and filed under its checkpoint when the 21-point checklist is on.

A published question template (QUESTION_TEMPLATES) keeps its own questions: an admin adds these keys to a template
(they are in app/rag/qtemplates/engine_keys.py) if it should ask them."""
import re
from typing import Dict, List

from app.rag.question_spec import Q, YND

DPD_OLDER = Q("dpd_older", "Apart from the last 6 months, was any loan EMI or credit card payment ever past due (DPD)?",
              YND)
PL_OD = Q("pl_od", "Does the customer want the Personal Loan as an overdraft (OD / flexi limit)?", YND,
          when=lambda c: c.get("loan_type") == "Personal Loan")
HL_OD = Q("hl_od", "Does the customer want the Home Loan as an overdraft (OD / MaxGain-type, surplus money parked "
                   "against the loan)?", YND,
          when=lambda c: c.get("loan_type") == "Home Loan")
QUESTIONS = [DPD_OLDER, PL_OD, HL_OD]
KEYS = {q.key for q in QUESTIONS}
LABELS = {"dpd_older": "DPD before the last 6 months", "pl_od": "Personal Loan as OD", "hl_od": "Home Loan as OD"}
CHECKPOINTS = {"dpd_older": 6, "pl_od": 3, "hl_od": 3}
# Placed after the last of these the flow has (else after the loan type, else at the end)
AFTER = {"dpd_older": ("overdue", "settled", "overdue_6m", "max_dpd_6m", "bounces_6m"),
         "pl_od": ("loan_amount", "bt_app_loan", "bt_app_amount", "bt_credit_card", "bt_card_amount"),
         "hl_od": ("loan_amount", "hl_purpose")}


def is_on() -> bool:
    from app.services import screening
    return screening.mode() != "off"


def add(case: dict, qs: List[Q]) -> List[Q]:
    """The flow with the screening questions that apply to this case put in place (unchanged when LENDER_RULES is
    off, or when the flow already asks one)."""
    if not is_on():
        return qs
    out = list(qs)
    for q in QUESTIONS:
        if any(x.key == q.key for x in out) or (q.when is not None and not q.when(case)):
            continue
        idx = [i for i, x in enumerate(out) if x.key in AFTER[q.key]]
        if not idx:
            idx = [i for i, x in enumerate(out) if x.key == "loan_type"]
        out.insert(idx[-1] + 1 if idx else len(out), q)
    return out


# ---------------------------------------------------------------------------------------------- typed words
# Devanagari vowel signs are not word characters, so the Hindi / Marathi words have no \b around them.
_NO = r"(?:no|never|not|nil|zero|without|koi)\b[^.,;!?\n]{0,15}?"
_NO_AFTER = r"\s*(?:nahi|nahin|nahi hai|nahiye|nil|none|नहीं|नही|नाही)"
_YEAR = r"(?:19|20)\d\d"
_OLD_DPD = re.compile(
    rf"\b(?:dpd|overdue|late payments?|delay(?:ed)?)\b[^.;\n]{{0,25}}?\b(?:in|of|during|since|from)\s+{_YEAR}\b|"
    rf"\b{_YEAR}\b[^.;\n]{{0,12}}?\b(?:dpd|overdue)\b|"
    r"\b(?:old|older|past|earlier|previous|historical|purana|purani|juna|juni)\s+(?:dpd|overdues?|late payments?)\b|"
    r"\b(?:dpd|overdue)\b[^.;\n]{0,20}?\b(?:\d+|one|two|three|a)\s+(?:years?|yrs?)\s+(?:ago|back|pehle|purvi)\b", re.I)
_NO_DPD_EVER = re.compile(rf"\b{_NO}\b(?:dpd|overdues?|late payments?)\s+(?:ever|at all|in (?:the )?(?:history|"
                          rf"past|record))\b|\b(?:never|kabhi nahi)\b[^.;\n]{{0,15}}?\b(?:dpd|overdue|late)\b|"
                          rf"\bclean (?:credit )?(?:history|track(?: record)?|record)\b|"
                          rf"\b{_NO}\b(?:dpd|overdues?)\b(?![^.;\n]{{0,25}}\b(?:6|six)\s*m)", re.I)
_PL = r"(?:personal loan|\bpl\b)"
_PL_OD = re.compile(rf"{_PL}[^.;\n]{{0,25}}?\b(?:od|overdraft|flexi|drop ?line)\b|"
                    rf"\b(?:od|overdraft|flexi|drop ?line)\b[^.;\n]{{0,12}}?{_PL}|\bflexi (?:loan|limit|pl)\b", re.I)
_HL = r"(?:home loan|housing loan|\bhl\b)"
_HL_OD = re.compile(rf"{_HL}[^.;\n]{{0,25}}?\b(?:od|overdraft|drop ?line|dlod)\b|"
                    rf"\b(?:od|overdraft|drop ?line|dlod)\b[^.;\n]{{0,12}}?{_HL}|"
                    r"\b(?:max ?gain|smart ?home|home saver|max[- ]saver|smart save)\b", re.I)
_NO_OD = re.compile(rf"\b{_NO}\b(?:od|overdraft|flexi)\b|\b(?:od|overdraft|flexi)\b{_NO_AFTER}|"
                    r"\b(?:term loan only|only (?:a )?term loan|normal term loan)\b", re.I)
_CARD_OVERDUE = re.compile(r"\b(?:cc|credit ?card|card)\b[^.;\n]{0,15}?\b(?:overdue|dpd|unpaid|pending dues?|"
                           r"dues? (?:pending|unpaid|outstanding past due))\b|"
                           r"\b(?:overdue|dpd)\b[^.;\n]{0,10}?\b(?:on|in)\s+(?:the\s+)?(?:cc|credit ?card|card)\b", re.I)
_NO_CARD_OVERDUE = re.compile(rf"\b{_NO}\b(?:cc|credit ?card|card)\s+(?:overdue|dpd)\b|"
                              rf"\b(?:cc|credit ?card|card)\s+(?:overdue|dpd)\b{_NO_AFTER}", re.I)


def read(text: str, loan_type: str = "") -> Dict[str, str]:
    """The answers a message states plainly, in the case's keys (Yes / No only: anything unclear is left for the
    question). "settled 2022" is read by the settled reader (app/intelligence/bank_case.py); this adds:
        "DPD in 2021", "old DPD", "overdue 2 years ago"           -> dpd_older Yes
        "no DPD ever", "clean track record", "never any DPD"      -> dpd_older No
        "PL in OD format", "flexi PL" (Personal Loan)             -> pl_od Yes;  "term loan only" -> No
        "MaxGain", "home loan OD" (Home Loan)                     -> hl_od Yes;  "term loan only" -> No
        "CC overdue 5k", "card dues pending"                      -> overdue Yes
    """
    t = " ".join((text or "").split())
    out: Dict[str, str] = {}
    if not t:
        return out
    if _NO_DPD_EVER.search(t):
        out["dpd_older"] = "No"
    elif _OLD_DPD.search(t):
        out["dpd_older"] = "Yes"
    lt = loan_type or ("Personal Loan" if re.search(_PL, t, re.I) else "Home Loan" if re.search(_HL, t, re.I) else "")
    if _NO_OD.search(t):
        if lt == "Personal Loan":
            out["pl_od"] = "No"
        elif lt == "Home Loan":
            out["hl_od"] = "No"
    else:
        if lt in ("Personal Loan", "") and _PL_OD.search(t):
            out["pl_od"] = "Yes"
        if lt in ("Home Loan", "") and _HL_OD.search(t):
            out["hl_od"] = "Yes"
    if _NO_CARD_OVERDUE.search(t):
        out["card_overdue"] = "No"
    elif _CARD_OVERDUE.search(t):
        out["overdue"] = "Yes"                       # the intake's one question covers loans and cards together
    return {k: v for k, v in out.items() if k != "card_overdue"}
