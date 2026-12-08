"""The bank recommendation's case and lender list (BANK_RECOMMENDATION_PROMPT.md, Stage 1).

One rules case for every lender, from what the partner gave, with where each detail came from:
  - a typed case: the profile the chat already extracted (app/rag/profile.py, no new model call), in the rules
    engine's keys, plus the details read from the message's words by code (credit behaviour, constitution ...);
  - a questionnaire case: its answers, already in those keys.
The loan's subcategory (purchase, resale, balance transfer, top-up, takeover ...) is read from the answers or the
words; nothing is assumed when neither says.

The lender universe: every lender that may fund this loan, under one name each: lenders with loaded rules, the RM
lists' lenders for the city, lenders with approved policy facts for the product and the knowledge base's fitting
lenders. Its order is not a ranking (app/intelligence/fit_score.py ranks).

Only BANK_COMPARE=on with AI_ENGINE=on changes anything: with it off, lender_eligibility.case_from_profile and
fact_programs work exactly as before."""
import re
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Tuple

from app.core.config import get_settings
from app.intelligence import context

MESSAGE = "stated in the message"          # the chat's profile extraction
WORDS = "read from the message's words"    # deterministic patterns
WORKED_OUT = "worked out from the details"
QUESTIONNAIRE = "questionnaire answer"


def is_on() -> bool:
    """Bank compare is a partner feature: a customer's (User's) request never gets it (app/core/permissions.py)."""
    from app.rag import metering
    return ((get_settings().bank_compare or "").strip().lower() == "on" and context.mode() == context.ON
            and metering.shows("bank_compare"))


# ------------------------------------------------------------------ reading details
def _months(text: str) -> Optional[float]:
    """"20 years" -> 240, "36 months" -> 36, "15 yrs" -> 180; None when no unit says which."""
    m = re.search(r"(\d+(?:\.\d+)?)\s*(years?|yrs?|y\b|months?|mths?|mon\b)", text or "", re.I)
    if not m:
        return None
    n = float(m.group(1))
    return n if m.group(2).lower().startswith(("month", "mth", "mon")) else n * 12


def _years(text: str) -> Optional[float]:
    m = re.search(r"(\d+(?:\.\d+)?)\s*(years?|yrs?|y\b|months?)?", text or "", re.I)
    if not m:
        return None
    n = float(m.group(1))
    years = round(n / 12, 2) if (m.group(2) or "").lower().startswith("month") else n
    return years if years <= 60 else None          # "since 2015" is a year, not a vintage


# Devanagari vowel signs are not word characters, so the Hindi / Marathi words have no \b around them.
_NEG = r"(?:no|never|not|nil|zero|without|koi|kuch)\b[^.,;!?\n]{0,15}?"
_NEG_AFTER = r"\s*(?:nahi|nahin|nahi hai|nahiye|nil|none|नहीं|नही|नाही)"
_SETTLED = re.compile(r"\b(?:settled|settlement|written[- ]?off|write[- ]?off)\b|सेटल", re.I)
_NO_SETTLED = re.compile(rf"\b{_NEG}\b(?:settled|settlement|written[- ]?off|write[- ]?off)\b|"
                         rf"\b(?:settled|settlement|written[- ]?off)\b{_NEG_AFTER}|सेटल\S*{_NEG_AFTER}", re.I)
_CURRENT_OVERDUE = re.compile(r"\b(?:current|running|existing|abhi)\s+(?:overdues?|dpd)\b|\bin overdue\b", re.I)
_NO_OVERDUE = re.compile(rf"\b{_NEG}\b(?:current |running )?(?:overdues?|dpd)\b|\b(?:overdues?|dpd)\b{_NEG_AFTER}|"
                         rf"ओवरड्यू{_NEG_AFTER}", re.I)
_BOUNCED = re.compile(r"\b(?:\d+|one|two|three|some|few)\s+(?:emi\s+|cheque\s+|nach\s+|ecs\s+)?bounces?\b|\bbounced\b",
                      re.I)
_NO_BOUNCE = re.compile(rf"\b{_NEG}\b(?:emi |cheque |nach |ecs )?bounc(?:e|es|ed)\b|\bbounces?\b{_NEG_AFTER}|"
                        rf"(?:बाउंस|बाऊन्स){_NEG_AFTER}|\bclean (?:repayment )?track\b", re.I)


def credit_details(text: str) -> Dict[str, str]:
    """Credit behaviour a message states, in the rules engine's keys. Counts for 6 months come from the checklist
    reader (app/rag/case_memory.py, read only when the message says "6 months"); the yes / no keys here are read
    only when the message is plain about them, so "no bounces" is No and "2 bounces" is Yes."""
    from app.rag import case_memory
    t = text or ""
    out = {k: v for k, v in case_memory.checklist_details(t).items()
           if k in ("enquiries_6m", "overdue_6m", "max_dpd_6m", "salary_mode", "constitution", "occupancy",
                    "facility", "employer_category", "salary_credits", "bt_credit_card", "bt_app_loan")}
    if _NO_SETTLED.search(t):
        out["settled"] = "No"
    elif _SETTLED.search(t):
        out["settled"] = "Yes"
    if _NO_OVERDUE.search(t):
        out["overdue"] = "No"
    elif _CURRENT_OVERDUE.search(t):
        out["overdue"] = "Yes"
    if _NO_BOUNCE.search(t):
        out["bounce_overdue"] = "No"
    elif _BOUNCED.search(t):
        out["bounce_overdue"] = "Yes"
    from app.rag import screening_questions        # DPD before 6 months, PL / HL as OD, card overdues
    for k, v in screening_questions.read(t).items():
        out.setdefault(k, v)
    return out


def _constitution(raw: str) -> str:
    """The questionnaire's option for a constitution as written ("Pvt Ltd company" -> "Private Limited"); other
    borrowers (trust, society, HUF) as written."""
    from app.rag import case_memory
    found = case_memory.checklist_details(raw or "").get("constitution")
    return found or " ".join((raw or "").split())


# ------------------------------------------------------------------ the case
@dataclass
class BankCase:
    case: Dict[str, object]
    sources: Dict[str, str] = field(default_factory=dict)
    subcategory: str = ""
    subcategory_source: str = ""
    not_used: Dict[str, str] = field(default_factory=dict)   # given, but no lender rule reads it, and why

    @property
    def loan_type(self) -> str:
        return str(self.case.get("loan_type") or "")


def from_profile(fields: Dict[str, str], text: str = "") -> BankCase:
    """A typed customer case (the chat's extracted profile) as one rules case. Only what the partner gave."""
    from app.rag import lender_eligibility as le
    from app.rag.eligibility import num
    case = le.base_case(fields)
    sources = {k: MESSAGE for k in case}
    for k in ("profile", "itr_income"):              # from the employment words; ITR income from the monthly figure
        if k in case:
            sources[k] = WORKED_OUT

    def put(key, value, source=MESSAGE):
        if value not in (None, "") and key not in case:
            case[key], sources[key] = value, source

    if m := _months(fields.get("tenure", "")):
        put("tenure_months", m, WORKED_OUT)
    if (y := _years(fields.get("business_vintage", ""))) is not None:
        put("business_years", y, WORKED_OUT)
    put("turnover", num(fields.get("annual_turnover")), WORKED_OUT)
    if fields.get("borrower_constitution"):
        put("constitution", _constitution(fields["borrower_constitution"]))
    value = num(fields.get("property_value"))
    if value:                                     # the value LTV is worked on when there is no agreement value
        put("market_value", value, WORKED_OUT)
    put("valuation", num(fields.get("asset_valuation")), WORKED_OUT)
    for k, v in credit_details(" ".join([fields.get("credit_history", ""), text or ""])).items():
        put(k, v, WORDS)
    not_used = {}
    if fields.get("co_applicant_income"):
        not_used["co_applicant_income"] = ("the rules engine does not add a co-applicant's income; each lender "
                                           "decides whether to club it")
    bc = BankCase(case=case, sources=sources, not_used=not_used)
    bc.subcategory, bc.subcategory_source = subcategory(bc.loan_type, case,
                                                        " ".join([fields.get("loan_purpose", ""), text or ""]))
    return bc


def from_questionnaire(case: Dict[str, object]) -> BankCase:
    """A questionnaire case: its answers are already the rules engine's keys."""
    c = {k: v for k, v in case.items() if v not in (None, "")}
    bc = BankCase(case=c, sources={k: QUESTIONNAIRE for k in c})
    bc.subcategory, bc.subcategory_source = subcategory(bc.loan_type, c, "")
    return bc


# ------------------------------------------------------------------ subcategory
_ANSWERS = {                      # questionnaire key -> {answer: subcategory}; an answer not listed is kept as given
    "hl_purpose": {},
    "bt_kind": {"Transfer": "Balance Transfer", "Top-up": "Top-up", "Both": "BT + Top-up"},
    "lap_bt": {},
    "lrd_kind": {"Fresh": "Fresh", "Balance transfer": "Balance Transfer", "Top-up": "Top-up"},
    "request_kind": {},
    "mach_request": {"New machine": "New machine", "Used machine": "Used machine",
                     "Refinance of owned machine": "Refinance", "Takeover of machinery loan": "Takeover"},
    "other_kind": {"Balance Transfer + Top-up": "BT + Top-up"},
}
_BT = r"(?:\b(?:bt|bal(?:ance)?\.? ?transfer|take ?over|takeover)\b|बैलेंस ट्रांसफर|बॅलन्स ट्रान्सफर|टेकओवर)"
_TOPUP = r"(?:\btop[- ]?up\b|टॉप ?अप)"
_W = [   # (subcategory, words), first match wins: the combined ones first
    ("BT + Top-up", rf"(?=.*{_BT})(?=.*{_TOPUP})"),
    ("Top-up", _TOPUP),
    ("Refinance", r"\brefinanc\w*|\bre-?finance\b"),
    ("Takeover", r"^(?=.*\b(?:machine|machinery|cc|od|limit|msme|business)\b).*\b(?:take ?over|takeover)\b"),
    ("Balance Transfer", rf"{_BT}|\bshift (?:the |his |her )?loan\b"),
    ("Enhancement", r"\benhance\w*\b"),
    ("Plot + Construction", r"\bplot\b.*\bconstruct\w*|\bconstruct\w*.*\bplot\b"),
    ("Self Construction", r"\bself[- ]?construct\w*|\bconstruct\w* (?:of )?(?:own |a |his |her |their )?(?:house|home|bungalow)\b|"
                          r"\bghar ban\w*|\bbandhkam\b|बांधकाम|घर बनाना"),
    ("Resale", r"\bresale\b|\bre-sale\b|\bsecond[- ]?hand (?:flat|house)\b|रीसेल|रिसेल"),
    ("New Purchase", r"\b(?:builder|under[- ]?construction|new (?:flat|house|home|booking)|booking)\b"),
    ("Used vehicle", r"\b(?:used|second[- ]?hand|pre[- ]?owned) (?:car|vehicle|truck|machine)\b"),
    ("Working capital limit", r"\b(?:cash credit|cc limit|od limit|overdraft)\b"),
]


def subcategory(loan_type: str, case: Dict[str, object], text: str) -> Tuple[str, str]:
    """(subcategory, where it came from): the questionnaire's answer first, then the message's words; ("", "")
    when neither says (a fresh loan is not assumed)."""
    for key, names in _ANSWERS.items():
        v = str(case.get(key) or "").strip()
        if v and v.lower() not in ("other", "something else"):
            return names.get(v, v), QUESTIONNAIRE
    t = " ".join((text or "").split())
    for name, rx in _W:
        if re.search(rx, t, re.I):
            return name, WORDS
    return "", ""


# ------------------------------------------------------------------ lender universe
RULES, RM_LIST, FACTS, KB = "rules loaded", "RM list", "approved facts", "knowledge base"
SCREENING = "screening rule"                     # LENDER_RULES=on: a screening rule's lender list


@dataclass
class Lender:
    name: str
    key: str
    found_in: List[str] = field(default_factory=list)
    type: str = ""                               # only an admin-confirmed type (institutions registry)

    @property
    def has_rules(self) -> bool:
        return RULES in self.found_in


def lender_key(name: str) -> str:
    from app.intelligence.preference import _key
    return _key(name)


def universe(loan_type: str, rm_lenders: Iterable[str] = (), fit_lenders: Iterable[str] = (),
             with_facts: bool = True, screened: Iterable[str] = ()) -> List[Lender]:
    """Every lender that may fund this loan, one entry each (canonical name, every list it was found in). Order:
    lenders with rules, then the RM lists' order, then lenders known only from facts, then the knowledge base."""
    from app.rag.policies import programs_for
    from app.services.banker_directory import canonical_lender
    from app.intelligence.preference import confirmed_types
    out: Dict[str, Lender] = {}

    def add(names, where):
        for n in names:
            if not n:
                continue
            k = lender_key(n)
            if k not in out:
                out[k] = Lender(canonical_lender(n)[0], k)
            if where not in out[k].found_in:
                out[k].found_in.append(where)

    add([p.lender for p in programs_for(loan_type)] if loan_type else [], RULES)
    add(rm_lenders, RM_LIST)
    if with_facts and loan_type:
        from app.services import policy_facts
        add(policy_facts.lenders_for(loan_type), FACTS)
    add(fit_lenders, KB)
    add(screened, SCREENING)
    try:
        types = confirmed_types()
    except Exception:                            # the registry is optional: unknown types stay unknown
        types = {}
    for l in out.values():
        l.type = types.get(l.key, "")
    return list(out.values())
