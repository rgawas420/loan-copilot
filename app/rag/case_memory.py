"""Loan-case memory for New Chat: which loan case a message is about, the details it gives, and the case context
the search and the answer get, so a partner never has to repeat the loan type, customer or figures.

    "Which bank gives LAP to a self-employed customer in Pune?"     opens case 1: LAP, Self-employed, Pune
    "What is the minimum CIBIL?"                                    follow-up: searched as LAP / self-employed
    "Customer monthly income is 2 lakh."                            stored on case 1 (the app notes it; no search)
    "Sorry, actual income is 2.5 lakh"                              replaces it; the old value stays in the history
    "What if the property is commercial?"                           a scenario for this answer: nothing stored
    "Undo the last case update"                                     takes the latest update back
    "Now a salaried customer in Mumbai wants a home loan"           opens case 2 (another product, a customer)
    "HDFC home loan ROI?"                                           a general question: no case opened, the
                                                                    active case paused until the customer is
                                                                    mentioned again or a detail is given
    "What is the max LTV for the first customer?"                   back to case 1
    "Explain mutual funds"                                          not a loan question: no case is applied

Each answer is tagged with its case, so a later answer or calculation for one case leaves the other cases' turns out.
Details the patterns miss ("he draws 2 lakh every month") come from the follow-up router's existing call, and are
used only when their number or words are in the partner's message (router_details). The chat's case sheet and its
cases are kept in step by app/rag/case_sheet.py.

Everything here is deterministic (patterns and the app's own vocabulary, no model call), so the same message is
always read the same way. Only details the partner typed are stored; a figure is never inferred. A detail in a
question ("which banks accept commercial property?") is what the question asks about, not a fact about the
customer, unless it opens the case or is stated as one ("the property is commercial"). The case's details reach
the answer as a labelled section and, for calculations, as the partner's figures (app/rag/typed_calc.py), which
the formula library computes. The store is app/services/loan_cases.py.
"""
import logging
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from app.rag import entities, indic_numbers, spelling
from app.services import loan_cases
from app.services.loan_cases import LoanCase, label

log = logging.getLogger(__name__)

# ------------------------------------------------------------------ reading a message
_UNIT = r"(crores?|cr|lakhs?|lacs?|lac|lpa|l|k|thousand)"
_AMT = rf"(?:₹|rs\.?|inr)?\s*(\d[\d,]*(?:\.\d+)?)\s*{_UNIT}?(?![\w%])"
_MULT = {"cr": 1e7, "crore": 1e7, "crores": 1e7, "lakh": 1e5, "lakhs": 1e5, "lac": 1e5, "lacs": 1e5, "l": 1e5,
         "lpa": 1e5, "k": 1e3, "thousand": 1e3}


def _figure(words: str) -> re.Pattern:
    return re.compile(rf"\b(?:{words})\b[^\d₹\n?]{{0,25}}?{_AMT}", re.I)


# field -> pattern; first match wins, in this order (co-applicant income before income, EMI before income ...)
_FIGURES: List[Tuple[str, re.Pattern]] = [
    ("co_applicant_income", _figure(r"co[- ]?applicant(?:'s)? (?:income|salary)")),
    ("existing_emi", _figure(r"existing emis?|current emis?|running emis?|emi obligations?|obligations?|"
                             r"(?:monthly )?instal+ments?|emis?(?= *(?:is|of|are|=|:)? *(?:₹|rs|inr)? *\d)")),
    ("annual_turnover", _figure(r"turn ?over|annual sales|gross receipts")),
    ("annual_income", re.compile(r"(?:₹|rs\.?|inr)?\s*(\d[\d,]*(?:\.\d+)?)\s*(lpa)\b", re.I)),          # "12 lpa"
    ("monthly_income", _figure(r"monthly income|monthly salary|net salary|take[- ]home|in[- ]?hand|income|salary|earns?|earning")),
    # "85k in hand", "2 lakh monthly income"
    ("monthly_income", re.compile(rf"{_AMT}\s*(?:per month |a month |monthly |pm )?(?:in[- ]?hand|net salary|salary|income)\b",
                                  re.I)),
    ("loan_amount", re.compile(rf"\b(?:home loan|loan against property|lap|personal loan|business loan|loan)\s*"
                               rf"(?:of|for|amount|requirement)?\s*(?:is\s*)?{_AMT}", re.I)),     # "home loan 60 lakh"
    ("property_value", _figure(r"property (?:value|valuation|worth|cost|price)|market value|valuation|value of (?:the )?property|"
                               r"property is worth|agreement value")),
    ("loan_amount", _figure(r"loan amount|loan requirement|required loan|loan required|requirement|needs?|wants?|"
                            r"requires?|looking for|loan of|balance transfer(?: of)?")),   # "balance transfer of 40 lakh"
    # the amount before the loan: "45 lakh home loan", "50 lakh LAP", "8 lakh ka car loan", "45 lakh का home loan"
    # (a unit is required: "2 home loans" is a count)
    ("loan_amount", re.compile(r"(?:₹|rs\.?|inr)?\s*(?<![\d.])(\d[\d,]*(?:\.\d+)?)\s*(crores?|cr|lakhs?|lacs?|lac|l|k|thousand)"
                               r"\s+(?:(?:ka|ki|ke|cha|chi|che|का|की|के|चा|ची|चे)\s+)?"
                               r"(?:(?:home|personal|business|car|vehicle|two[- ]wheeler|education|gold|mortgage|"
                               r"machinery|project|msme|medical equipment|equipment)\s+)?"
                               r"(?:loan against property|loan|lap)\b", re.I)),
    ("existing_outstanding", _figure(r"outstanding|pos|principal outstanding")),
]
_ANNUAL = re.compile(r"\b(per annum|p\.?a\.?|annual(?:ly)?|yearly|a year|per year|lpa)\b", re.I)
_CIBIL = re.compile(r"\b(?:cibil|credit score|bureau score|cibil score)\b\D{0,15}?(\d{3})\b", re.I)
_AGE = re.compile(r"\bage(?:d)?\b\D{0,8}(\d{2})\b|\b(\d{2})\s*(?:years?|yrs?)\s*old\b", re.I)
_TENURE = re.compile(r"\btenure\b\D{0,15}?(\d{1,2})\s*(years?|yrs?|months?)\b", re.I)
_ROI = re.compile(r"\b(?:roi|interest rate|rate of interest)\b\D{0,12}?(\d{1,2}(?:\.\d+)?)\s*%", re.I)
_VINTAGE = re.compile(r"\b(?:vintage|in business (?:for|since)|business (?:of|for|since))\D{0,10}?(\d{1,2})\s*(?:\+\s*)?"
                      r"(?:years?|yrs?)|\b(\d{1,2})\s*(?:\+\s*)?(?:years?|yrs?)\s*(?:of\s+)?(?:business|vintage)\b", re.I)

_EMPLOYMENT = [
    ("Self-employed professional", re.compile(r"\b(self[- ]?employed professionals?|sep|doctors?|chartered accountants?|"
                                              r"architects?)\b", re.I)),
    ("Self-employed", re.compile(r"\b(self[- ]?employed|senp|businessm[ae]n|business ?owners?|proprietor\w*|"
                                 r"own business|traders?|shop ?keepers?)\b", re.I)),
    ("Salaried", re.compile(r"\b(salaried|salary person|service class|employed with|working (?:in|with|at) (?:a |an )?"
                            r"(?:company|mnc|firm|bank)|job holder)\b", re.I)),
]
_PROPERTY = re.compile(r"\b(residential|commercial|industrial|mixed[- ]use)\b", re.I)
_CITIES = ["Mumbai", "Navi Mumbai", "Thane", "Pune", "Nashik", "Nagpur", "Aurangabad", "Kolhapur", "Solapur", "Satara",
           "Sangli", "Delhi", "New Delhi", "Noida", "Gurugram", "Gurgaon", "Faridabad", "Ghaziabad", "Bengaluru",
           "Bangalore", "Hyderabad", "Chennai", "Kolkata", "Ahmedabad", "Surat", "Vadodara", "Rajkot", "Jaipur",
           "Lucknow", "Kanpur", "Indore", "Bhopal", "Chandigarh", "Ludhiana", "Coimbatore", "Kochi", "Goa", "Patna",
           "Bhubaneswar", "Visakhapatnam", "Mysuru", "Mysore", "Raipur", "Ranchi", "Dehradun", "Vijayawada", "Madurai"]
_CITY_ALIAS = {"Bangalore": "Bengaluru", "Gurgaon": "Gurugram", "Mysore": "Mysuru", "New Delhi": "Delhi"}
_NOT_LOAN_TYPES = {"Balance Transfer", "CGTMSE", "Bank Guarantee / LC", "Invoice Discounting"}

_HYPOTHETICAL = re.compile(r"\b(what if|what about if|if (?:the |his |her |their |it |its )?(?:customer|client|property|"
                           r"income|salary|cibil|loan|it|he|she|they)\b|suppose|supposing|assum\w*|hypothetical\w*|"
                           r"in case|agar|maan lo|would (?:he|she|they|it|the customer) (?:get|be))", re.I)
_CORRECTION = re.compile(r"\b(sorry|actually|correction|correct(?:ed)? (?:value|figure|amount|income)|instead of|typo|"
                         r"mistake|wrong(?:ly)?|my bad|revised|not .{1,25} but|update(?:d)? (?:it |the )?(?:to|as)|"
                         r"change(?:d)? (?:it |that )?to|read (?:it )?as)\b", re.I)
_QUESTION_START = re.compile(r"^\s*(which|what|whats|who|whom|where|when|why|how|is|are|can|could|does|do|did|will|"
                             r"would|should|shall|may|tell|show|list|give|share|send|find|suggest|recommend|explain|"
                             r"compare|calculate|check)\b", re.I)
_ASKS = re.compile(r"\b(calculat\w*|compute|work out|eligib\w*|which|what|tell me|show|list|find|give|share|send|"
                   r"suggest\w*|recommend\w*|explain|compare|check|how much|how many|can (?:he|she|they|we|i|the customer)|"
                   r"is (?:he|she|it|the customer) eligible|possible|kitna|kitni)\b", re.I)
_REQUEST = re.compile(r"\b(need|want|looking for|bankers?|rms?|lenders?|banks?|nbfcs?|options?|contacts?)\b", re.I)
_ASSERTS = re.compile(r"\b(customer|client|applicant|borrower|he|she|they|it|property|the property|business)\s+"
                      r"(?:is|are|was|has|have|being)\b", re.I)
_LOAN_WORDS = re.compile(r"\b(loans?|emis?|cibil|credit score|ltv|foir|tenure|roi|interest|rates?|documents?|kyc|banks?|"
                         r"lenders?|nbfcs?|hfcs?|eligib\w*|propert\w*|income|salary|turnover|itr|sanction\w*|"
                         r"disburs\w*|processing fee|foreclos\w*|prepay\w*|codes?|payouts?|rms?|bankers?|"
                         r"mortgage|collateral|co[- ]?applicant|guarantor|top[- ]?up|balance transfer|bt)\b", re.I)

# which case a message points at
_ORDINALS = {"first": 1, "1st": 1, "second": 2, "2nd": 2, "third": 3, "3rd": 3, "fourth": 4, "4th": 4, "fifth": 5,
             "5th": 5}
_WHO = r"(?:customer|client|case|applicant|borrower|profile|one|party)"
_ORDINAL = re.compile(rf"\b({'|'.join(_ORDINALS)})\s+{_WHO}\b|\b(?:customer|client|case)\s*(?:#|no\.?|number)?\s*(\d{{1,2}})\b",
                      re.I)
_OTHER = re.compile(rf"\b(?:the|that)\s+other\s+{_WHO}\b|\b(?:previous|earlier|last|old|original)\s+{_WHO}\b", re.I)
_NEW = re.compile(rf"\b(?:another|new|different|next|one more|separate)\s+{_WHO}\b|\bnew case\b|"
                  r"\bstart (?:a )?(?:new|fresh)\b|\bfresh case\b", re.I)
_SAME = re.compile(rf"\b(?:same|this|that|above|my|our)\s+{_WHO}\b|\bfor (?:him|her|them)\b|\bthe customer\b|"
                   r"\b(?:he|she)\b", re.I)

# a new case copies these from the same customer's other case ("same customer, now home loan"); never property details
_CUSTOMER_FIELDS = ("employment", "property_location", "monthly_income", "annual_income", "annual_turnover",
                    "business_vintage", "cibil", "existing_emi", "age", "co_applicant_income")
_SUBJECT = loan_cases.CHIP              # what a case is about (stored only when opening it or stated as a fact)
_FIGURE_FIELDS = ("monthly_income", "annual_income", "annual_turnover", "property_value", "loan_amount", "existing_emi",
                  "existing_outstanding", "co_applicant_income")


def _kept(mapped: Dict[str, str]) -> Dict[str, str]:
    """The details to store from a reader's fields. Off: "none", "nil", "no" and "not provided" are dropped alike, as
    before. NATURAL_ANSWERS=on: a confirmed none is kept as "None" and an unknown as "Unknown" (detail_states.py), so a
    later turn neither asks again nor counts an unknown as zero."""
    from app.rag import detail_states
    if not detail_states.is_on():
        return {k: v for k, v in mapped.items() if v and v.lower() not in ("none", "not provided", "nil", "no")}
    return {k: n for k, v in mapped.items() if (n := detail_states.normalise(k, v)) is not None}


def _amount(key: str, value: str) -> Optional[float]:
    """The amount of a stored detail: the figure in it, or 0 for a confirmed none of an EMI or due (NATURAL_ANSWERS=on)."""
    from app.rag import detail_states
    if detail_states.is_on() and (a := detail_states.amount(key, value)) is not None:
        return a
    return amount_of(value) if key in _FIGURE_FIELDS else None


# details that describe a customer (with the employment): a message naming another product with one of them is
# another customer's case; without, a general question about that product
_DETAIL_FIELDS = _FIGURE_FIELDS + ("cibil", "age", "business_vintage")
UNDO_TEXT = "Undo the last case update"
_UNDO = re.compile(r"^\s*undo\b(?:\s+(?:the|my|that))?(?:\s+last)?(?:\s+(?:case\s+)?(?:update|change))?\s*[.!]?\s*$", re.I)


_UNITS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen "
                                     "fourteen fifteen sixteen seventeen eighteen nineteen".split())}
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
_NUMWORD = re.compile(rf"\b({'|'.join(_TENS)})(?:[\s-]+({'|'.join(list(_UNITS)[1:10])}))?\b|\b({'|'.join(_UNITS)})\b",
                      re.I)


def numwords(text: str) -> str:
    """"three lakh" -> "3 lakh", "twenty five thousand" -> "25 thousand" (whole numbers below 100)."""
    def one(m):
        if m.group(1):
            return str(_TENS[m.group(1).lower()] + (_UNITS[m.group(2).lower()] if m.group(2) else 0))
        return str(_UNITS[m.group(3).lower()])
    return _NUMWORD.sub(one, text or "")


def inr(x: float) -> str:
    """₹2,00,000 (Indian grouping)."""
    s = str(int(round(x)))
    if len(s) <= 3:
        return f"₹{s}"
    head, tail = s[:-3], s[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return "₹" + ",".join(([head] if head else []) + groups + [tail])


def rupees(num: str, unit: Optional[str]) -> Optional[float]:
    try:
        n = float(num.replace(",", ""))
    except ValueError:
        return None
    return n * _MULT.get((unit or "").lower().rstrip("."), 1)


def amount_of(text: str) -> Optional[float]:
    """The first amount in a value as written ("₹1,45,000", "98 lakh"), or None."""
    m = re.search(_AMT, indic_numbers.normalise(str(text or "")), re.I)
    return rupees(m.group(1), m.group(2)) if m else None


def _city(text: str) -> str:
    """A city the message names as a word (the banker directory's cities and aliases, else the main cities). The
    directory's spelling-tolerant match is not used: a stored location must be one the partner wrote."""
    low = " " + re.sub(r"[^a-z]+", " ", text.lower()) + " "
    try:
        from app.services import banker_directory
        c = banker_directory.known_city(text)
        names = [c] + [a for a, v in {**banker_directory.CITY_ALIASES, **banker_directory.ADMIN_CITY_ALIASES}.items()
                       if v == c] if c else []
        if any(f" {re.sub(r'[^a-z]+', ' ', n.lower()).strip()} " in low for n in names):
            return c
    except Exception:
        pass
    hits = [c for c in _CITIES if f" {c.lower()} " in low]
    if not hits:
        return ""
    c = max(hits, key=len)
    return _CITY_ALIAS.get(c, c)


# "Location: Mohol", "-Location: Royal Hotel and location : Mohol", "City - Baramati": a place the partner labelled.
# The last labelled value on the line is the place; one to three words of letters, as written.
_PLACE_LABEL = re.compile(r"\b(?:property\s+)?(?:location|city|town|village|place)\s*[:\-–]\s*", re.I)
_NOT_PLACE = re.compile(r"^(?:na|n/a|nil|none|not (?:known|given|provided)|same|urban|rural|metro|tier|near|opp\w*|"
                        r"behind|next|beside|on|at|in|the|main|any|other|various|multiple)\b", re.I)


def _labelled_place(text: str) -> str:
    """A place the partner wrote under a label, when it is not a city the app knows (a town such as Mohol). Kept as
    written; the banker search resolves it (its district city) and says so."""
    for line in text.splitlines():
        labels = list(_PLACE_LABEL.finditer(line))
        if not labels:
            continue
        after = line[labels[-1].end():]                       # the value after the line's last label
        m = re.match(r"[A-Za-z][A-Za-z .]{1,40}", after)
        if not m:
            continue
        v = re.split(r"\s+(?:and|near|dist|district|tal|taluka)\b|[.,;]", m.group(0), maxsplit=1, flags=re.I)[0]
        v = v.strip(" .")
        if v and len(v.split()) <= 3 and not _NOT_PLACE.match(v):
            return _city(v) or v.title()
    return ""


def _loan_type(text: str) -> str:
    from app.rag import business_intake
    products = business_intake.route_products(text, entities.find_products(text))     # NEW_LOAN_TYPES=on only
    products = [p for p in products if p not in _NOT_LOAN_TYPES]
    return products[0] if len(products) == 1 else ""


def _employment(text: str) -> str:
    found = [name for name, rx in _EMPLOYMENT if rx.search(text)]
    if "Self-employed professional" in found:
        found = [f for f in found if f != "Self-employed"]
    return found[0] if len(found) == 1 else ""            # "salaried or self-employed?": neither


def read(text: str, case_loan_type: str = "") -> Tuple[Dict[str, str], Dict[str, float]]:
    """The loan and customer details a message names: (field -> value as shown, field -> amount). case_loan_type: the
    active case's loan type, for a detail a message states without naming the loan ("it's a refurbished unit")."""
    t = numwords(spelling.fix(indic_numbers.normalise(text or "")))   # "85 hazar", "40 lakhacha", "२५ लाख"
    facts, amounts = {}, {}
    if lt := _loan_type(t):
        facts["loan_type"] = lt
    if emp := _employment(t):
        facts["employment"] = emp
    if city := _city(t) or _labelled_place(text or ""):
        facts["property_location"] = city
    kinds = {m.group(1).lower().replace(" ", "-") for m in _PROPERTY.finditer(t)}
    if len(kinds) == 1:
        facts["property_type"] = kinds.pop().capitalize()
    taken: List[Tuple[int, int]] = []
    for key, rx in _FIGURES:
        for m in rx.finditer(t):
            if any(a < m.end() and m.start() < b for a, b in taken):
                continue
            value = rupees(m.group(1), m.group(2))
            if value is None or value <= 0:
                continue
            k = key
            if key == "monthly_income" and (_ANNUAL.search(m.group(0)) or _ANNUAL.search(t[m.end():m.end() + 20])
                                            or (m.group(2) or "").lower() == "lpa"):
                k = "annual_income"
            if k in facts:
                continue
            if not m.group(2) and value < 1000 and k != "existing_emi":     # "income 2" is no amount
                continue
            facts[k], amounts[k] = inr(value), value
            taken.append((m.start(), m.end()))
            break
    if m := _CIBIL.search(t):
        score = int(m.group(1))
        if 300 <= score <= 900:
            facts["cibil"], amounts["cibil"] = str(score), float(score)
    if m := _AGE.search(t):
        age = int(m.group(1) or m.group(2))
        if 18 <= age <= 80:
            facts["age"], amounts["age"] = f"{age} years", float(age)
    if m := _TENURE.search(t):
        facts["tenure"] = f"{m.group(1)} {m.group(2).lower()}"
    if m := _ROI.search(t):
        facts["interest_rate"] = f"{m.group(1)}%"
    if m := _VINTAGE.search(t):
        facts["business_vintage"] = f"{m.group(1) or m.group(2)} years"
    from app.rag import checklist_flow
    if checklist_flow.is_on():
        _checklist_details(t, facts, amounts)
    from app.rag import business_intake
    if business_intake.is_on():          # the four business loans' details (business_intake.read_details)
        lt = facts.get("loan_type") or case_loan_type
        facts.update(business_intake.read_details(t, lt))
        if lt in business_intake.TYPES and "constitution" not in facts:
            _, rx, value = next(c for c in _CL_CHOICES if c[0] == "constitution")
            found = {value(m.group(1)) for m in rx.finditer(t)}
            if len(found) == 1:
                facts["constitution"] = found.pop()
    from app.rag import detail_states
    if detail_states.is_on() and not is_question(text or ""):     # "no existing EMI", "CIBIL not known"
        for k, v in detail_states.read(t, facts).items():
            facts[k] = v
            if (a := detail_states.amount(k, v)) is not None:
                amounts[k] = a
    return facts, amounts


# ---- the 21-point checklist's details, typed in chat (LOAN_CHECKLIST=on). Values are the questionnaire's options.
_SIX_MONTHS = re.compile(r"\b(?:6|six|chhe|che)\s*(?:months?|mahin[ea]|mahino|mahine)\b", re.I)
_CL_CHOICES = [
    ("salary_mode", re.compile(r"\bsalary\b[^.?!\n]{0,30}?\b(cash|cheque|check|neft|imps|rtgs|bank transfer|"
                               r"(?:bank )?account)\b", re.I),
     lambda w: {"cash": "Cash", "cheque": "Cheque", "check": "Cheque"}.get(w.lower(), "Bank Transfer")),
    ("constitution", re.compile(r"\b(sole proprietorship|proprietorship|proprietor firm|partnership(?: firm)?|llp|"
                                r"pvt\.? ?ltd\.?|private limited|public limited)\b", re.I),
     lambda w: "Proprietorship" if w.lower().startswith(("sole", "propr")) else "Partnership" if w.lower().startswith(
         "partner") else "LLP" if w.lower() == "llp" else "Public Limited" if w.lower().startswith("public")
     else "Private Limited"),
    ("occupancy", re.compile(r"\b(?:property|flat|house|shop|office|premises|building|ghar)\b[^.?!\n]{0,25}?"
                             r"\b(rented|let out|on rent|rent pe|kiraye pe|vacant|khali|self[- ]?occupied)\b", re.I),
     lambda w: "Vacant" if w.lower() in ("vacant", "khali") else "Self-occupied" if w.lower().startswith("self")
     else "Rented"),
    ("facility", re.compile(r"\b(overdraft|od (?:limit|facility)|cash credit|cc (?:limit|facility)|term loan)\b", re.I),
     lambda w: "Overdraft (OD)" if w.lower().startswith(("overdraft", "od")) else "Cash credit (CC)"
     if w.lower().startswith(("cash", "cc")) else "Term loan (TL)"),
    ("employer_category", re.compile(r"\b(unlisted|listed|mnc|multinational|government|govt\.?|psu|sarkari)\s+"
                                     # "salaried": "sarkari naukri" after the glossary (spelling.fix)
                                     r"(?:company|firm|employer|job|naukri|salaried|sector|organisation|organization)\b",
                                     re.I),
     lambda w: {"unlisted": "Unlisted company", "listed": "Listed company", "mnc": "MNC", "multinational": "MNC"}
     .get(w.lower(), "Government / PSU")),
]
_NO_OWNERSHIP = re.compile(r"\bno (?:ownership|property) (?:proof|papers|documents?)\b|\bownership (?:proof|papers) "
                           r"(?:is |are )?not available\b", re.I)
_CARD_BT = re.compile(r"\bcredit card (?:balance |dues |outstanding |emis? )?(?:transfer|bt|take ?over)\b|"
                      r"\btransfer (?:the |his |her |their )?credit card\b|\bcard balance transfer\b", re.I)
_APP_BT = re.compile(r"\b(?:lending[- ]app|loan app|app loan|instant (?:app )?loan|digital loan)\b[^.?!\n]{0,30}"
                     r"\b(?:transfer|bt|take ?over|close)|\b(?:transfer|bt|take ?over)\b[^.?!\n]{0,30}\b"
                     r"(?:app loan|lending[- ]app|loan app)\b", re.I)
_SALARY_CREDITS = re.compile(r"\b(\d{1,2})\s*months?\s*(?:of\s*)?salary\s*credits?\b|\bsalary\s*credits?\s*(?:for|of)?"
                             r"\s*(\d{1,2})\s*months?\b", re.I)
_ENQUIRIES = re.compile(r"\b(\d{1,2})\s*(?:loan\s*|credit\s*|cibil\s*)?enquir(?:y|ies)\b", re.I)
_OVERDUES = re.compile(r"\b(\d{1,2}|no)\s*(?:emi\s*|nach\s*|cheque\s*)?(?:bounces?|overdues?|missed (?:emis?|payments?))\b",
                       re.I)
_DPD = re.compile(r"\bdpd\s*(?:of\s*)?(\d{1,3})\b|\b(\d{1,3})\s*(?:days?\s*)?dpd\b|\b(\d{1,3})\s*days past due\b", re.I)
_CARD_DUES = re.compile(rf"\bcredit card\s*(?:payments?|dues|emis?|bills?)\s*(?:of|is|are|:|=)?\s*{_AMT}", re.I)


def _checklist_details(t: str, facts: Dict[str, str], amounts: Dict[str, float]):
    """Checklist details a message states. Counts about the credit report are read only with "6 months" in the same
    message, because the checklist asks for 6 months and a figure for another period would be wrong there."""
    for key, rx, value in _CL_CHOICES:
        found = {value(m.group(1)) for m in rx.finditer(t)}
        if len(found) == 1:                                  # "rented or vacant?": neither
            facts[key] = found.pop()
    if _NO_OWNERSHIP.search(t):
        facts["ownership_proof"] = "None"
    if _CARD_BT.search(t):
        facts["bt_credit_card"] = "Yes"
    if _APP_BT.search(t):
        facts["bt_app_loan"] = "Yes"
    if m := _SALARY_CREDITS.search(t):
        facts["salary_credits"] = m.group(1) or m.group(2)
    if m := _CARD_DUES.search(t):
        if (a := rupees(m.group(1), m.group(2))) is not None:
            facts["card_dues"], amounts["card_dues"] = inr(a), a
    if _SIX_MONTHS.search(t):
        if m := _ENQUIRIES.search(t):
            facts["enquiries_6m"] = m.group(1)
        if m := _OVERDUES.search(t):
            facts["overdue_6m"] = "0" if m.group(1).lower() == "no" else m.group(1)
        if m := _DPD.search(t):
            facts["max_dpd_6m"] = next(g for g in m.groups() if g)


def checklist_details(text: str) -> Dict[str, str]:
    """The checklist details a message states (salary mode, constitution, enquiries / overdues / DPD in 6 months
    ...), whatever LOAN_CHECKLIST is: for the bank recommendation's rules case (app/intelligence/bank_case.py)."""
    t = numwords(spelling.fix(indic_numbers.normalise(text or "")))
    facts: Dict[str, str] = {}
    _checklist_details(t, facts, {})
    return facts


def _normalise(key: str, raw: str) -> Optional[Tuple[str, Optional[float]]]:
    """(value as the case shows it, amount) for a detail the router read, or None when it is not a valid one."""
    from app.rag.questionnaire import LOAN_TYPES, case_loan_types
    v = numwords(raw).strip()
    if key == "loan_type":
        lt = _loan_type(v) or next((t for t in LOAN_TYPES + case_loan_types() if t.lower() == v.lower()), "")
        return (lt, None) if lt else None
    if key == "employment":
        e = _employment(v)
        return (e, None) if e else None
    if key == "property_location":
        c = _city(v) or (v.title() if re.fullmatch(r"[A-Za-z][A-Za-z .-]{2,30}", v) else "")
        return (c, None) if c else None
    if key == "property_type":
        m = _PROPERTY.search(v)
        return (m.group(1).lower().replace(" ", "-").capitalize(), None) if m else None
    n = re.search(r"\d+(?:\.\d+)?", v.replace(",", ""))
    if not n:
        return None
    x = float(n.group())
    if key == "cibil":
        return (str(int(x)), x) if 300 <= x <= 900 else None
    if key == "age":
        return (f"{int(x)} years", x) if 18 <= x <= 80 else None
    if key in ("tenure", "business_vintage"):
        unit = "months" if key == "tenure" and re.search(r"month", v, re.I) else "years"
        return (f"{n.group()} {unit}", x) if 0 < x <= 40 * (12 if unit == "months" else 1) else None
    if key == "interest_rate":
        return (f"{n.group()}%", x) if 0 < x < 40 else None
    if key in _FIGURE_FIELDS:
        a = amount_of(v)
        if a is None or a <= 0 or (a < 1000 and not re.search(_UNIT, v, re.I)):
            return None
        return inr(a), a
    return None


def _in_words(raw: str, words: str) -> bool:
    """The value is in the partner's message: its numbers, or else its words (never one the model made up)."""
    nums = re.findall(r"\d+(?:\.\d+)?", raw.replace(",", ""))
    plain = re.sub(r"(?<=\d),(?=\d)", "", words)
    if nums:
        return all(re.search(rf"(?<![\d.]){re.escape(x)}(?![\d])", plain) for x in nums)
    toks = [t for t in re.findall(r"[a-z]{3,}", raw.lower().replace("-", " ")) if t not in ("the", "and", "customer")]
    flat = words.replace("-", " ")
    return bool(toks) and all(t in flat for t in toks)


def is_question(text: str) -> bool:
    return "?" in text or bool(_QUESTION_START.search(text))


_MONEY = re.compile(r"₹|\b(?:rs\.?|inr)\s*\d|\d[\d,.]*\s*(?:crores?|cr|lakhs?|lacs?|lac|lpa|thousand)\b|\d\s*k\b", re.I)


def loan_related(text: str, facts: Dict[str, str]) -> bool:
    """A loan message: details, loan words, a lender or a rupee amount ("he draws 2 lakh a month")."""
    return bool(facts or _LOAN_WORDS.search(text) or _MONEY.search(numwords(text)) or entities.find_banks(text)
                or entities.find_metrics(text))


# ------------------------------------------------------------------ resolution
@dataclass
class Resolution:
    """How a message relates to the conversation's loan cases, and what it changes.

    relation:  followup   about the active case (or the case it names: switched)
               new        opens a new case
               general    not about the case: not a loan question, a general question about another product (the
                          case is paused until the partner comes back to the customer), or the case is paused
               undo       takes back the case's latest update (direct)
               clarify    names a case that cannot be told apart: one short question back (direct)
               none       nothing to apply (no case yet, nothing that opens one)

    Nothing is stored until commit(), which the chat calls once the follow-up router has had its say: a message
    the router reads as a what-if (suppose()) stores nothing.
    """
    question: str
    relation: str = "none"
    case: Optional[LoanCase] = None                 # the case this message is about (after commit: as stored)
    cases: List[LoanCase] = field(default_factory=list)
    switched: bool = False                          # the message named another case of the chat
    stated: Dict[str, str] = field(default_factory=dict)        # details to store on the case
    amounts: Dict[str, float] = field(default_factory=dict)
    asked: Dict[str, str] = field(default_factory=dict)         # details the question asks about (not stored)
    hypothetical: Dict[str, str] = field(default_factory=dict)  # what-if values (never stored)
    carried: Dict[str, str] = field(default_factory=dict)       # copied from the same customer's other case
    correction: bool = False
    changes: List[loan_cases.Change] = field(default_factory=list)
    direct: str = ""
    options: List[str] = field(default_factory=list)
    reason: str = ""
    user_id: Optional[int] = None
    conversation_id: Optional[str] = None
    committed: bool = False
    explicit_new: bool = False                      # "another customer", "case 3": a new case even without details
    hypo: bool = False                              # worded as a what-if
    asserted: bool = False                          # states facts ("the property is commercial"), not only asks
    from_router: List[str] = field(default_factory=list)       # details only the follow-up router found
    pause_case: bool = False                        # commit sets the active case aside
    resume_case: bool = False                       # commit takes the paused case up again
    paused: Optional[LoanCase] = None               # the case set aside (for the chat's indicator)
    doc: bool = False                               # a Document Chat session's case (resolve(single=True))
    # the partner's own words when this message was read from a translation (MULTILINGUAL Stage 2): a figure the
    # translation has that these words do not is not stored, and the partner is asked for it again
    original: str = ""
    untraced: List[str] = field(default_factory=list)

    def _traced(self, stated: Dict[str, str], amounts: Dict[str, float]) -> Tuple[Dict[str, str], Dict[str, float]]:
        """stated / amounts without the details whose figure is not in the partner's own words."""
        if not self.original:
            return stated, amounts
        from app.rag.indic_numbers import traceable
        keep_s, keep_a = {}, {}
        for k, v in stated.items():
            figure = amounts.get(k, amount_of(v) if re.search(r"\d", str(v)) else None)
            if figure is not None and not traceable(figure, self.original):
                if k not in self.untraced:
                    self.untraced.append(k)
                continue
            keep_s[k] = v
            if k in amounts:
                keep_a[k] = amounts[k]
        return keep_s, keep_a

    # -------------------------------------------------------------- what the answer gets
    @property
    def applies(self) -> bool:
        """The case is used for this message (search, answer, calculation). Before commit a new case has no row yet."""
        return self.relation in ("followup", "new") and (self.case is not None or
                                                         (self.relation == "new" and not self.committed))

    @property
    def facts_only(self) -> bool:
        """The message only gives details ("Customer monthly income is 2 lakh."): the app notes them, nothing is
        searched."""
        q = self.question
        return (self.applies and bool(self.stated) and not self.hypothetical and not is_question(q)
                and not _ASKS.search(q) and not entities.find_banks(q))

    def details(self) -> Dict[str, str]:
        """The case's current details; before commit with this message's on top (what they will be)."""
        out = dict(self.case.facts) if self.case else {}
        if not self.committed:
            out.update(self.carried)
            out.update(self.stated)
        return out

    def history_for_case(self, history: Optional[list]) -> list:
        """The conversation without the turns about another case of this chat (an answer the server tagged with a
        different case, and the question before it), so the answer and the calculation see only this customer.
        Untagged turns (general questions, chats from before cases) stay."""
        history = list(history or [])
        if not self.applies:
            return history
        tags = loan_cases.message_cases(self.user_id, self.conversation_id)
        if not tags:
            return history
        mine = self.case.id if self.case and self.case.id else None
        out: list = []
        for m in history:
            tagged = tags.get(str(m.get("id") or ""))
            if m.get("role") != "user" and tagged and tagged != mine:
                if out and out[-1].get("role") == "user":
                    out.pop()
                continue
            out.append(m)
        return out

    def search_context(self) -> Dict[str, str]:
        """What the knowledge-base search adds to a follow-up: the case's subject, with what this message asks about
        (or supposes) in its place. Never a figure."""
        if not self.applies:
            return {}
        out = {k: v for k, v in self.details().items() if k in _SUBJECT}
        for k, v in {**self.asked, **self.hypothetical}.items():
            if k in _SUBJECT:
                out[k] = v
        return out

    def loan_type(self) -> str:
        from app.rag.questionnaire import product_types
        lt = self.search_context().get("loan_type", "")
        return lt if lt in product_types() else ""

    def figures_line(self) -> str:
        """The partner's figures for this case, as they stated them ("Loan type: LAP; Monthly Income: ₹2,00,000")."""
        d = self.details()
        d.update({k: v for k, v in self.hypothetical.items()})
        parts = [f"{label(k)}: {d[k]}" for k, _ in loan_cases.FIELDS if d.get(k)]
        return "; ".join(parts)

    def calc_question(self, question: str) -> str:
        """A calculation request with the case's figures the partner gave earlier ("Calculate eligibility" ->
        "... (case details given earlier in this chat: Loan Type: LAP; Monthly Income: ₹2,00,000 ...)")."""
        line = self.figures_line()
        has_figure = any(self.details().get(k) for k in _FIGURE_FIELDS + ("cibil",))
        return f"{question}\n(Case details given earlier in this chat: {line})" if self.applies and has_figure else question

    def section(self) -> Optional[Tuple[str, str]]:
        if not self.applies:
            return None
        case, d = self.case, self.details()
        total = max(len(self.cases), case.ordinal)
        lines = [f"Case {case.ordinal}" + (f" of {total}" if total > 1 else "") + f": {case.label()}"]
        if case.original_question and case.original_question.strip() != self.question.strip():
            lines.append(f"Original question: {case.original_question[:400]}")
        from app.rag import detail_states
        states = detail_states.is_on()
        for k, _ in loan_cases.FIELDS:
            if d.get(k):
                note = " (carried from the same customer's other case)" if k in self.carried else ""
                s = detail_states.state(k, d[k]) if states else ""
                if s == detail_states.NONE_STATE:
                    note += " (confirmed none by the partner; counted as zero; do not ask again)"
                elif s == detail_states.UNKNOWN_STATE:
                    note += " (unknown to the partner; never assume it or count it as zero; do not ask again)"
                lines.append(f"- {label(k)}: {d[k]}{note}")
        if case.missing():
            lines.append(f"- Not given yet (never assume them): {', '.join(case.missing())}")
        if self.changes:
            upd = [c.text() for c in self.changes if c.old is not None]
            if upd:
                lines.append("Updated by this message (the earlier value is no longer used): " + "; ".join(upd)
                             + ". Mention this update in one short line at the start of the answer.")
        if self.asked:
            lines.append("This message asks about: " + "; ".join(
                f"{label(k)} {v}" + (f" (the case's recorded {label(k).lower()} is {d[k]})" if d.get(k) and d[k] != v else "")
                for k, v in self.asked.items()) + ". Answer for what it asks; the case's details are unchanged.")
        if self.hypothetical:
            lines.append("HYPOTHETICAL in this message (not the customer's recorded details; label the answer as a "
                         "scenario): " + "; ".join(f"{label(k)} {v}" + (f" instead of {d[k]}" if d.get(k) else "")
                                                   for k, v in self.hypothetical.items()))
        if self.doc:
            lines.append("These are details the partner TYPED in this chat about the customer whose documents are "
                         "attached; they are not evidence from the documents. Figures the documents state come only "
                         "from the passages and the app's sections. Where a typed figure and a document figure differ, "
                         "show both and say which is which; never choose one silently.")
            return ("CUSTOMER CASE (typed by the partner earlier in this chat; they do not need to repeat it)",
                    "\n".join(lines))
        lines.append("Answer the new message for this case. Use only these case details for the customer; details of "
                     "other customers or cases in the conversation do not apply. Lender conditions come only from the "
                     "knowledge-base passages, separately for each lender.")
        return "ACTIVE LOAN CASE (from this conversation; the partner does not need to repeat it)", "\n".join(lines)

    def text(self) -> str:
        s = self.section()
        return s[1] if s else ""

    def noted_reply(self) -> str:
        """The app's reply to a message that only gives details."""
        case = self.case
        total = max(len(self.cases), case.ordinal)
        head = f"Noted for Case {case.ordinal}" + (f" of {total}" if total > 1 else "") + f" ({case.label()}):"
        new = [c for c in self.changes if c.old is None]
        upd = [c for c in self.changes if c.old is not None]
        lines = [head] + [f"- {label(c.field)}: {c.value}" for c in new]
        lines += [f"- {label(c.field)} updated: {c.old} → {c.value} (the earlier value is kept in the case history "
                  "and no longer used)" for c in upd]
        if not self.changes and (self.stated or not self.untraced):
            lines.append("- No change: " + "; ".join(f"{label(k)} {v}" for k, v in self.stated.items())
                         + " (already recorded).")
        if self.untraced:
            lines.append("- Not noted, please type again with the figure: " + ", ".join(label(k) for k in self.untraced)
                         + " (the figure could not be matched to your message).")
        missing = case.missing()
        if self.doc:
            nxt = ("\n\nThese are used with the attached documents' own figures in later calculations (a typed figure "
                   "that differs from a document is shown beside it). Type \"undo\" to take this back.")
        else:
            nxt = ("\n\nAsk me to calculate eligibility, or any lender question for this case."
                   + (f" Still not given: {', '.join(missing)}." if missing else ""))
        return "\n".join(lines) + nxt

    def undo_action(self) -> Optional[dict]:
        """A chip that takes back what this message stored (one tap if a what-if was stored as a real change)."""
        if not (self.committed and self.case and self.case.id and self.changes):
            return None
        c = self.changes[0]
        what = (f"{label(c.field)} back to {c.old}" if c.old is not None else f"remove {label(c.field)}")
        more = f" (+{len(self.changes) - 1})" if len(self.changes) > 1 else ""
        return {"label": f"Undo: {what}{more}"[:60], "text": UNDO_TEXT, "send": True}

    def undo_reply(self) -> str:
        case = self.case
        if not self.changes:
            return f"Nothing to undo for Case {case.ordinal} ({case.label()}): it has no update to take back."
        lines = [f"Undone for Case {case.ordinal} ({case.label()}):"]
        for c in self.changes:
            lines.append(f"- {label(c.field)}: back to {c.value} (removed {c.old})" if c.value
                         else f"- {label(c.field)}: removed ({c.old})")
        return "\n".join(lines)

    def event(self) -> Optional[dict]:
        """The chat's context indicator (subject only; no customer figures): the case answered for, or the case set
        aside while the chat asks general questions. Only for a stored case (a saved chat)."""
        if self.applies and self.case is not None and self.case.id:
            total = max(len(self.cases), self.case.ordinal)
            out = self.case.chip(total)
            out["updated"] = [label(c.field) for c in self.changes]
            out["new"] = self.relation == "new"
            out["switched"] = self.switched
            return out
        if self.paused is not None and self.paused.id:
            out = self.paused.chip(len(self.cases))
            out.update(paused=True, updated=[], new=False, switched=False)
            return out
        return None

    def trace(self) -> dict:
        return {"relation": self.relation, "reason": self.reason, "case": self.case.id if self.case else None,
                "ordinal": self.case.ordinal if self.case else None, "switched": self.switched,
                "stated": sorted(self.stated), "asked": self.asked, "hypothetical": sorted(self.hypothetical),
                "carried": sorted(self.carried), "correction": self.correction, "from_router": self.from_router,
                "changes": [{"field": c.field, "replaced": c.old is not None, "kind": c.kind} for c in self.changes],
                "search_context": self.search_context()}

    # -------------------------------------------------------------- adjustments before commit
    def place(self, facts: Dict[str, str], amounts: Dict[str, float], only_new: bool = False):
        """Each detail is a scenario (what-if), what the question asks about (the case's subject in a question), or
        a fact to store. only_new: details already placed (the patterns read them) keep their place."""
        for k, v in facts.items():
            if only_new and (k in self.stated or k in self.asked or k in self.hypothetical):
                continue
            if self.hypo:
                self.hypothetical[k] = v
                continue
            opening = self.relation == "new" or (self.case is not None and not self.case.facts)
            if k in _SUBJECT and not opening and not self.asserted:
                if not self.case or self.case.get(k) != v:
                    self.asked[k] = v             # "which banks accept commercial property?"
            else:
                self.stated[k] = v
                if k in amounts:
                    self.amounts[k] = amounts[k]

    def router_details(self, details: Dict[str, str]):
        """Details the follow-up router read from the message that the patterns missed ("customer earns about three
        lakh a month"). Each must be in the partner's own words (its number, or its words) and is normalised like a
        pattern's reading; anything else is dropped. The patterns' readings always win."""
        if self.committed or self.relation not in ("followup", "new", "none") or not details:
            return
        facts, amounts = {}, {}
        words = numwords(spelling.fix(self.question)).lower()
        for k, raw in details.items():
            got = _normalise(k, str(raw))
            if got is None or not _in_words(numwords(str(raw)), words):
                continue
            facts[k] = got[0]
            if got[1] is not None:
                amounts[k] = got[1]
        facts = {k: v for k, v in facts.items() if k not in self.stated and k not in self.asked
                 and k not in self.hypothetical}
        if not facts:
            return
        if self.relation == "none":
            if not any(k in facts for k in _DETAIL_FIELDS + ("loan_type",)):
                return
            self.relation, self.reason = "new", "opens the first case (details the router read)"
        self.from_router = sorted(facts)
        self.place(facts, amounts, only_new=True)

    def suppose(self, why: str = "the follow-up router read it as a what-if"):
        """The message is a what-if after all: its details are a scenario for this answer, never stored. A case it
        would have opened only for those details is not opened."""
        if self.committed or self.relation not in ("followup", "new"):
            return
        for k, v in self.stated.items():
            self.hypothetical.setdefault(k, v)
        self.stated, self.amounts, self.carried = {}, {}, {}
        self.reason = why
        if self.relation == "new" and not self.explicit_new:
            active = next((c for c in self.cases if c.active), None)
            self.relation, self.case = ("followup", active) if active else ("none", None)

    def absorb(self, fields: Dict[str, str], new_customer: bool = False):
        """Details the customer-profile reader extracted (a better reading than the patterns for a whole profile).
        new_customer: the message describes a customer; if it contradicts the active case's details it is a new case
        (a partner describes the next customer without saying "another")."""
        if self.committed or self.relation in ("general", "clarify"):
            return
        mapped = {("property_location" if k == "location" else k): str(v).strip() for k, v in (fields or {}).items()
                  if k in loan_cases.LABELS or k == "location"}
        mapped = _kept(mapped)
        if not mapped:
            return
        if new_customer and self.relation == "followup" and self.case and not self.correction and not _SAME.search(self.question):
            cur = self.case.facts
            clash = [k for k, v in mapped.items() if cur.get(k) and loan_cases._norm(cur[k]) != loan_cases._norm(v)
                     and not (k in self.amounts and self.case.amounts.get(k) == amount_of(v))]
            if clash:
                self.relation, self.case, self.switched = "new", None, False
                self.reason = "a customer profile that differs from the active case: " + ", ".join(clash)
                self.stated, self.amounts, self.asked = {}, {}, {}
        for k, v in mapped.items():
            if k not in self.stated or new_customer:
                self.stated[k] = v
                a = _amount(k, v)
                if a is not None:
                    self.amounts[k] = a
            self.asked.pop(k, None)
        if self.relation == "none":
            self.relation, self.reason = "new", "a customer profile"

    def detachable(self) -> bool:
        """A follow-up that adds nothing to the case and names no case: the router may still read it as a separate
        question ("explain FOIR"), and then the case is not applied."""
        return self.relation == "followup" and not self.switched and not self.changes and not self.stated

    def detach(self, why: str):
        self.relation, self.reason = "general", why

    def add(self, fields: Dict[str, str]):
        """After commit: details read later in the answer (the customer-profile reader, the follow-up router's
        updated customer) are stored on the case too."""
        if not (self.committed and self.applies and self.case and self.case.id):
            return
        mapped = _kept({("property_location" if k == "location" else k): str(v).strip()
                        for k, v in (fields or {}).items() if k in loan_cases.LABELS or k == "location"})
        mapped = {k: v for k, v in mapped.items() if not (k in self.case.facts and k in self.stated)}
        amounts = {k: a for k, v in mapped.items() if (a := _amount(k, v)) is not None}
        mapped, amounts = self._traced(mapped, amounts)
        got = loan_cases.record(self.user_id, self.conversation_id, self.case.id, mapped, amounts,
                                kind="correction" if self.correction else "stated", source=self.question)
        if got:
            self.changes += got
            fresh = loan_cases.cases(self.user_id, self.conversation_id)
            self.cases = fresh or self.cases
            self.case = next((c for c in fresh if c.id == self.case.id), self.case)

    # -------------------------------------------------------------- storing
    def commit(self) -> "Resolution":
        """Store what the message changes (a new case, a switched case, the stated details) and reload the case.
        Without a stored conversation the case lives for this message only."""
        if self.committed:
            return self
        self.committed = True
        uid, cid = self.user_id, self.conversation_id
        if self.relation == "undo":
            self.changes = loan_cases.undo(uid, cid, self.case.id) if self.case and self.case.id else []
            fresh = loan_cases.cases(uid, cid)
            self.case = next((c for c in fresh if self.case and c.id == self.case.id), self.case)
            return self
        if self.pause_case and self.paused is not None and self.paused.id:
            loan_cases.pause(uid, cid, self.paused.id, True)
            self.paused.paused = True
        if self.resume_case and self.case is not None and self.case.id:
            loan_cases.pause(uid, cid, self.case.id, False)
            self.case.paused = False
        if self.relation == "new":
            created = loan_cases.create(uid, cid, self.question)
            base = self.case
            self.case = created or LoanCase(id="", ordinal=len(self.cases) + 1, original_question=self.question,
                                            active=True)
            if created:
                self.cases = self.cases + [created]
            if self.carried and created:
                loan_cases.record(uid, cid, created.id, self.carried, kind="carried",
                                  source=f"same customer as case {base.ordinal}" if base else "")
        elif self.relation == "followup" and self.switched and self.case and self.case.id:
            loan_cases.activate(uid, cid, self.case.id)
        self.stated, self.amounts = self._traced(self.stated, self.amounts)
        if self.relation in ("followup", "new") and self.case is not None:
            if self.case.id:
                self.changes = loan_cases.record(uid, cid, self.case.id, self.stated, self.amounts,
                                                 kind="correction" if self.correction else "stated",
                                                 source=self.question)
                fresh = loan_cases.cases(uid, cid)
                self.cases = fresh or self.cases
                self.case = next((c for c in fresh if c.id == self.case.id), self.case)
            else:                                   # not stored (no conversation): this message's details only
                self.case.facts.update({**self.carried, **self.stated})
                self.changes = [loan_cases.Change(field=k, value=v) for k, v in self.stated.items()]
        return self


def _pick(cases: List[LoanCase], active: Optional[LoanCase], question: str) -> Tuple[str, Optional[LoanCase], str]:
    """(relation, case, why) for a message that points at a case by number, "the other one" or "another customer"."""
    m = _ORDINAL.search(question)
    if m:
        n = _ORDINALS.get((m.group(1) or "").lower()) or int(m.group(2))
        if 1 <= n <= len(cases):
            return "followup", cases[n - 1], f"names case {n}"
        if n == len(cases) + 1:
            return "new", None, f"names case {n}, a new one"
        return "clarify", None, f"names case {n}; the chat has {len(cases)}"
    if _OTHER.search(question) and cases:
        others = [c for c in cases if active is None or c.id != active.id]
        if len(others) == 1:
            return "followup", others[0], "the other case"
        return "clarify", None, "'the other / earlier customer' with several cases"
    if _NEW.search(question):
        return "new", None, "a new customer or case"
    return "", None, ""


def _clarify_text(cases: List[LoanCase]) -> Tuple[str, List[str]]:
    listed = "; ".join(f"Case {c.ordinal}: {c.label()}" for c in cases)
    return (f"Which customer do you mean? This chat has {len(cases)} cases: {listed}.",
            [f"Case {c.ordinal}: {c.label()}"[:40] for c in cases[:3]])


OTHER_CUSTOMER_REPLY = ("This Document Chat is for one customer, so their documents and figures never mix with "
                        "another's. For another customer, start a new Document Chat and attach their documents there.")


def resolve(question: str, user_id: Optional[int] = None, conversation_id: Optional[str] = None,
            single: bool = False) -> Resolution:
    """Place a message against the conversation's loan cases (nothing is stored until commit()).
    single: Document Chat, one customer per session: "another customer" is answered with OTHER_CUSTOMER_REPLY
    (relation "other_customer"), another product is this customer's loan type changing, and nothing is paused."""
    cases = loan_cases.cases(user_id, conversation_id)
    active = next((c for c in cases if c.active), cases[-1] if cases else None)
    res = Resolution(question=question, cases=cases, case=active, user_id=user_id, conversation_id=conversation_id)
    q = spelling.fix(question or "")
    facts, amounts = read(q, (active.get("loan_type") or "") if active else "")
    hypo = bool(_HYPOTHETICAL.search(q))
    res.correction = bool(_CORRECTION.search(q)) and not hypo
    if _UNDO.search(q):
        res.relation, res.reason = ("undo", "takes back the latest update") if active else ("none", "no case to undo")
        return res
    if single:
        res.doc = True
        return _resolve_single(res, q, facts, amounts, hypo, active)

    rel, target, why = _pick(cases, active, q)
    if rel == "clarify":
        res.relation, res.case, res.reason = "clarify", None, why
        res.direct, res.options = _clarify_text(cases)
        return res
    if rel == "followup":
        res.relation, res.case, res.reason = "followup", target, why
        res.switched = active is None or target.id != active.id
        res.resume_case = target.paused
    elif rel == "new":
        res.relation, res.case, res.reason, res.explicit_new = "new", None, why, True
    elif not loan_related(q, facts):
        res.relation, res.reason = ("general" if cases else "none"), "not a loan question"
        return res
    elif active is None:
        opens = facts.get("loan_type") or any(k in facts for k in _FIGURE_FIELDS + ("cibil",)) or \
            (facts.get("employment") and facts.get("property_location"))
        res.relation, res.reason = ("new", "opens the first case") if opens else ("none", "nothing that opens a case")
        if not opens:
            return res
    else:
        lt, cur = facts.get("loan_type"), active.get("loan_type")
        same = bool(_SAME.search(q))
        customer = bool(facts.get("employment") or any(k in facts for k in _DETAIL_FIELDS))
        if lt and cur and lt != cur and not hypo and not same and not customer:
            # "HDFC home loan ROI?", "now tell me about home loan": a general question about another product. No case
            # is opened (no customer was described) and this customer's details stay out of it; the case is set
            # aside until the partner comes back to the customer.
            res.relation, res.case, res.reason = "general", None, f"a general {lt} question (the case is {cur})"
            res.paused, res.pause_case = active, not active.paused
            return res
        if lt and cur and lt != cur and not hypo and not same:
            res.relation, res.case, res.reason = "new", None, f"another customer for {lt} (the case is {cur})"
        elif lt and cur and lt != cur and not hypo:
            res.relation, res.case, res.reason = "new", None, f"the same customer for {lt}"
            res.carried = {k: v for k, v in active.facts.items() if k in _CUSTOMER_FIELDS}
        elif active.paused and not (same or customer or res.correction):
            # still general questions ("and the minimum CIBIL?" after a home loan question): not this customer's
            res.relation, res.case, res.reason = "general", None, "the case is paused"
            res.paused = active
            return res
        else:
            res.relation, res.reason = "followup", "about the active case"
            res.resume_case = active.paused

    res.hypo = hypo
    # "the property is commercial" states a fact; "which banks accept commercial property?" or "need bankers in
    # Mumbai" asks about one
    res.asserted = bool(_ASSERTS.search(q)) or not (is_question(q) or _ASKS.search(q) or _REQUEST.search(q))
    res.place(facts, amounts)
    if res.relation == "new" and res.carried:
        res.carried = {k: v for k, v in res.carried.items() if k not in res.stated}
    return res


def _resolve_single(res: Resolution, q: str, facts, amounts, hypo: bool, active: Optional[LoanCase]) -> Resolution:
    """Document Chat: the session's one customer (see resolve)."""
    if _NEW.search(q) and active is not None and not hypo:
        res.relation, res.case, res.reason = "other_customer", None, "another customer in a one-customer chat"
        res.direct = OTHER_CUSTOMER_REPLY
        return res
    if active is None:
        if not facts or (not loan_related(q, facts)):
            res.relation, res.reason = "none", "nothing that opens the case"
            return res
        res.relation, res.reason = "new", "opens the chat's case"
    else:
        res.relation, res.reason = "followup", "the chat's customer"
    res.hypo = hypo
    res.asserted = bool(_ASSERTS.search(q)) or not (is_question(q) or _ASKS.search(q) or _REQUEST.search(q))
    # the documents are this customer's: a loan product named ("LAP eligibility from these") is the loan the partner
    # is now looking at for them, never another customer
    if facts.get("loan_type") and not hypo:
        res.stated["loan_type"] = facts.pop("loan_type")
    res.place(facts, amounts)
    return res
