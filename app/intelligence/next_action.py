"""The next useful action when lenders cannot be concluded on (KNOWLEDGE_GAPS_PROMPT.md phase 4; audit decision 11).

Built by code from the lender results (lender_status codes, the rules engine's checks), never by the model, and
sent to the page as data (a card under the answer). It says:

  knows      the customer details the case holds (names only)
  verified   lenders checked on a current verified policy, by result (strong / possible / more information /
             does not match)
  unverified lenders the app cannot conclude on, grouped by why (no policy, outdated, conflict, could not be read):
             one readable line per group, never "Not in policy data" per column
  why        why no lender can be recommended yet (only when none is a strong or possible match)
  question   the single most important missing customer detail: the one most lenders' rules still need. Never one
             the case already holds, and never one the customer said they do not know
  others     the other details that would help, folded on the page
  action     one clear next step

Nothing here decides eligibility: it only reads what the rules engine decided. Missing policy is never presented
as a rejection.
"""
import re
from typing import Dict, Iterable, List, Optional

from app.intelligence import lender_status as ls

# a missing check -> the question that closes it, and the case fields that answer it
QUESTIONS: Dict[str, tuple] = {
    "Repayment capacity (FOIR)": ("What is the customer's monthly net income, and how much do they pay in existing "
                                  "EMIs each month?", ("monthly_income", "net_salary", "existing_emi")),
    "Monthly income": ("What is the customer's monthly net salary or income?", ("monthly_income", "net_salary")),
    "CIBIL": ("What is the customer's CIBIL score?", ("cibil",)),
    "Age": ("How old is the customer?", ("age",)),
    "Age at maturity": ("How old is the customer, and what loan tenure do they want?", ("age", "tenure")),
    "Years in current job": ("How long has the customer been in their current job?", ("current_job_years",)),
    "Salary for employer category": ("What is the employer category (for example Government, MNC, listed company, "
                                     "private limited)?", ("employer_category",)),
    "Approved company": ("Which company does the customer work for?", ("employer", "company_name")),
    "Salary mode": ("How is the salary paid: bank transfer, cheque or cash?", ("salary_mode",)),
    "LTV": ("What is the property's market or agreement value?", ("property_value", "agreement_value", "market_value")),
    "Loan amount": ("How much loan does the customer need?", ("loan_amount",)),
    "Tenure": ("What loan tenure does the customer want?", ("tenure", "tenure_months")),
    "Turnover": ("What is the business's annual turnover?", ("annual_turnover", "turnover")),
    "Legal category": ("What is the property's legal category (for example NA, Gram Panchayat, Municipal)?",
                       ("legal_cat",)),
    "PIN code": ("What is the property's PIN code?", ("pin", "prop_pin")),
    "Credit card payments": ("How much does the customer pay on credit cards each month?", ("card_dues",)),
    "Enquiries in 3 months": ("How many credit enquiries has the customer had in the last 3 months?",
                              ("enquiries_3m",)),
    "Unsecured loans running": ("How many unsecured loans (personal or app loans) are running?",
                                ("unsecured_loans",)),
    "Ownership proof": ("Does the customer have ownership proof of a house (own or family)?", ("ownership_proof",)),
}
# asked first when two details are needed by the same number of lenders: what decides most rules
PRIORITY = ("Repayment capacity (FOIR)", "Monthly income", "CIBIL", "Loan amount", "LTV", "Age", "Age at maturity",
            "Years in current job", "Salary for employer category")
NOT_ASKED = {"Income check", "Policy freshness", "Sample data"}       # not a customer detail to ask
UNVERIFIED_GROUPS = ((ls.POLICY_NOT_AVAILABLE, "No verified policy in the app"),
                     (ls.POLICY_OUTDATED, "Policy not verified recently"),
                     (ls.POLICY_CONFLICT, "Policy values disagree"),
                     (ls.RETRIEVAL_FAILURE, "Policy could not be read"))
VERIFIED_GROUPS = ((ls.STRONG_MATCH, "Meets every condition"), (ls.POSSIBLE_MATCH, "Possible with a deviation"),
                   (ls.MORE_INFORMATION_REQUIRED, "A detail is needed"), (ls.DOES_NOT_MATCH, "A condition is not met"))
_DONT_KNOW = re.compile(r"^\s*(do not know|don'?t know|not known|unknown|pata nahi|n/?a)\s*$", re.I)


def _criterion(s: str) -> str:
    return str(s).split(":", 1)[0].strip()


def _held(case: dict, fields: Iterable[str]) -> Optional[str]:
    """'yes' when the case has a value for one of the fields, 'unknown' when the customer said they do not know."""
    vals = [str(case.get(f) or "").strip() for f in fields]
    if any(v and _DONT_KNOW.match(v) for v in vals):
        return "unknown"
    return "yes" if any(v for v in vals) else None


def _labels() -> Dict[str, str]:
    from app.rag import profile
    from app.rag.doc_lenders import LABELS as DOC
    return {**DOC, **dict(profile.CORE + profile.EXTRA)}


def _knows(case: dict) -> List[str]:
    """The names of the details the case holds (chat profile or questionnaire keys), never their values."""
    labels = _labels()
    try:
        from app.rag.questionnaire import label_of
    except Exception:                                      # pragma: no cover
        label_of = None
    out = []
    for k, v in case.items():
        if v in (None, "", [], {}) or _DONT_KNOW.match(str(v)) or k.startswith("_"):
            continue
        name = labels.get(k)
        if name is None and label_of is not None:
            try:
                name = label_of(k)
            except Exception:
                name = None
            if name and name.lower() == k.replace("_", " ").lower():  # the fallback only tidied the key up
                name = None
        if name:
            out.append(name)
    return list(dict.fromkeys(out))


def _missing(r: dict) -> List[str]:
    if r.get("missing") is not None:                       # lender_eligibility result
        return [_criterion(m) for m in r.get("missing") or []]
    return [c["criterion"] for c in r.get("checks") or [] if c.get("result") == "unknown"]


def build(results: Iterable[dict], case: dict, loan_type: str = "", city: str = "") -> Optional[dict]:
    """The next action for one case's lender results (lender_eligibility results or rules program results, one per
    lender), or None when there is nothing to say (every lender is concluded and nothing is missing)."""
    results = [r for r in results or [] if r.get("status_code")]
    if not results:
        return None
    case = case or {}
    by: Dict[str, List[str]] = {}
    for r in results:
        by.setdefault(r["status_code"], [])
        if r.get("lender") and r["lender"] not in by[r["status_code"]]:
            by[r["status_code"]].append(r["lender"])
    # the details still needed, by how many lenders' rules need them (only lenders the rules could check)
    need: Dict[str, int] = {}
    for r in results:
        if r["status_code"] in (ls.MORE_INFORMATION_REQUIRED, ls.POSSIBLE_MATCH, ls.STRONG_MATCH):
            for c in dict.fromkeys(_missing(r)):
                if c not in NOT_ASKED:
                    need[c] = need.get(c, 0) + 1
    from app.intelligence.bank_compare import ASK
    asks = []
    for c, n in need.items():
        text, fields = QUESTIONS.get(c, (f"Please share: {c}.", ()))
        if fields and _held(case, fields):                  # held already, or the customer does not know
            continue
        asks.append({"criterion": c, "question": text, "lenders": n, "prefill": f"{ASK.get(c, c)}: "})
    asks.sort(key=lambda a: (-a["lenders"], PRIORITY.index(a["criterion"]) if a["criterion"] in PRIORITY
                             else len(PRIORITY), a["criterion"]))
    knows = _knows(case)
    verified = [{"code": code, "label": label, "lenders": by[code]} for code, label in VERIFIED_GROUPS if by.get(code)]
    unverified = [{"code": code, "label": label, "lenders": by[code], "meaning": ls.MEANING[code]}
                  for code, label in UNVERIFIED_GROUPS if by.get(code)]
    good = by.get(ls.STRONG_MATCH) or by.get(ls.POSSIBLE_MATCH)
    if good and not asks:
        return None
    why = "" if good else _why(by, loan_type)
    question = asks[0] if asks else None
    return {"knows": knows, "verified": verified, "unverified": unverified, "why": why,
            "question": question, "others": [a["question"] for a in asks[1:6]],
            "action": _action(question, by, loan_type, city), "loan_type": loan_type}


def for_result(case: dict, result: dict) -> Optional[dict]:
    """The card for a questionnaire result: its comparison (rules program results), best program per lender; when no
    lender has rules for the loan type, what that means and what to do."""
    lt, city = (case or {}).get("loan_type") or "", str((case or {}).get("location") or (case or {}).get("city") or "")
    comparison = (result or {}).get("comparison") or []
    if not comparison:
        if not lt:
            return None
        return {"knows": [], "verified": [], "unverified": [], "question": None, "others": [], "loan_type": lt,
                "why": f"No lender has a verified, current {lt} policy in the app yet, so no lender can be checked "
                       "against this case. This is not a rejection.",
                "action": f"Confirm the {lt} criteria with the RM of the lender you plan to approach; the case is "
                          "kept, so it can be checked again when the policy is added."}
    by: Dict[str, List[dict]] = {}
    for r in comparison:
        by.setdefault(r.get("lender") or "", []).append(r)
    best = [b for b in (ls.best(progs) for progs in by.values()) if b]
    return build(best, case, lt, city)


def localised(card: Optional[dict], lang: Optional[str]) -> Optional[dict]:
    """The card's sentences in the partner's language (app/assets/language/strings.json through app/rag/localise.py):
    why, the question, the other questions, the next step and each group's meaning; the detail names through the
    questionnaire's labels. Lender names, codes, the prefill (read back in English) and the group labels (the page
    translates those) never change. English, or a language the catalogue does not have, returns the card as is."""
    from app.rag import localise
    if not card or lang not in localise.LANGS:
        return card
    say = lambda t: localise.localise(t, lang) if t else t
    out = dict(card)
    out["why"], out["action"] = say(card.get("why")), say(card.get("action"))
    out["others"] = [say(x) for x in card.get("others") or []]
    out["knows"] = [localise.ui(x, lang) for x in card.get("knows") or []]
    if card.get("question"):
        out["question"] = {**card["question"], "question": say(card["question"].get("question"))}
    out["unverified"] = [{**g, "meaning": say(g.get("meaning"))} for g in card.get("unverified") or []]
    return out


def _names(xs: List[str], n: int = 3) -> str:
    return ", ".join(xs[:n]) + (f" and {len(xs) - n} more" if len(xs) > n else "")


def _why(by: Dict[str, List[str]], loan_type: str) -> str:
    lt = loan_type or "this loan"
    unverified = sum(len(by.get(c, [])) for c, _ in UNVERIFIED_GROUPS)
    more, fails = by.get(ls.MORE_INFORMATION_REQUIRED, []), by.get(ls.DOES_NOT_MATCH, [])
    parts = []
    if more:
        parts.append(f"{len(more)} lender{'s' if len(more) != 1 else ''} can only be checked once more details are known")
    if fails:
        parts.append(f"{len(fails)} do{'es' if len(fails) == 1 else ''} not meet a condition in a verified policy")
    if unverified:
        parts.append(f"{unverified} ha{'s' if unverified == 1 else 've'} no verified, current {lt} policy in the app, so "
                     "nothing is concluded about them (this is not a rejection)")
    return ("No lender can be recommended yet: " + "; ".join(parts) + ".") if parts else ""


def _action(question: Optional[dict], by: Dict[str, List[str]], loan_type: str, city: str) -> str:
    lt = loan_type or "loan"
    if question:
        return "Answer the question above: the lenders are checked again on the same case, nothing needs re-entering."
    if by.get(ls.DOES_NOT_MATCH) and not any(by.get(c) for c, _ in UNVERIFIED_GROUPS):
        return "Review the conditions not met (a lower amount, a co-applicant or a different lender may fit)."
    unverified = [l for c, _ in UNVERIFIED_GROUPS for l in by.get(c, [])]
    if unverified:
        return (f"Confirm {_names(unverified)}'s {lt} criteria with their RM" + (f" in {city}" if city else "") +
                " before login; the app does not guess them.")
    return ""
