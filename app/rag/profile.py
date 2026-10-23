"""Customer -> banker recommendations: "Salaried, ₹1,45,000 a month, wants a ₹98 lakh home loan for a flat in
Pune, CIBIL 845, no EMIs. Give banker list in Pune."

Extract -> Retrieve -> Calculate -> Match -> Present; never guess:

1. Extract: one fast LLM call turns the message into a profile (only what the user wrote; never a calculation).
2. Retrieve: the RM lists are read for that loan type in that city (app/rag/bankers.py), and the knowledge base
   is searched with a focused query for that product's policy, never with the whole paragraph.
3. Calculate: the eligibility (EMI capacity, EMI on the requested loan, indicative maximum, LTV) is computed
   here. The customer's own rate / tenure are used when given, otherwise the app's configured defaults, and
   every assumption is labelled as one. An existing EMI that was not given is not assumed to be zero. The
   answer shows it as scenarios: two EMI limits (the app's FOIR -/+ 5 points) by tenure, and for a home loan
   with a property value, the funding RBI's LTV limits allow and its EMI.
4. Match: bankers are filtered, de-duplicated and ranked by the app (bankers.py), at most 10; the answer's
   table shows the first TOP_SHOWN, with the Urban Money code of each lender when the question asks for codes.
5. Present: the app builds every table; the model copies them and writes only the opening, the case condition
   to clear and the closing request (PROFILE_RULES).
"""
import logging
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from pydantic import BaseModel, Field, field_validator

from app.rag import eligibility
from app.rag.rules import rupees

log = logging.getLogger(__name__)
MAX_TOKENS = 2500     # room for the tables and the model's reasoning; the answer itself stays short (PROFILE_RULES)
NOT_PROVIDED = "Not provided"
TOP_SHOWN = 5                                    # bankers in the answer's table; the rest of the top go to "Also check"
FOIR_SPREAD = 0.05                               # scenarios: the app's FOIR minus / plus this
SCENARIO_TENURES = {"Home Loan": (20, 25, 30), "LAP": (10, 15, 20), "LRD": (8, 10, 12)}   # else the default tenure
# Home loans: RBI's LTV limit by loan size (up to ₹30 lakh 90%, up to ₹75 lakh 80%, above 75%)
HOME_LTV = ((0.90, 30e5), (0.80, 75e5), (0.75, None))
_ASKS_CODE = re.compile(r"\bcodes?\b", re.I)
_CODE_ROW = re.compile(r"BANK NAME:\s*([^|]+?)\s*\|.*?\bCODE:\s*([^|]+?)\s*(?:\||$)", re.I)
_BOOK = re.compile(r"SOURCE TITLE:[^|]*?(\d+)\s*\.\w+\s*(?:\||$)", re.I)

# Asks which lenders / bankers to go to.
_ASK_WHO = re.compile(r"\b(bankers?|rms?|relationship managers?|lenders?|banks?|nbfcs?|hfcs?|financiers?|financers?)\b", re.I)
_ASK_LIST = re.compile(r"\b(list|which|suggest\w*|recommend\w*|approach|options?|best|suitable|give|share|send|where|"
                       r"who|contacts?)\b", re.I)
# Or asks whether this customer can get the loan ("is it possible?", "can he get 5 lakh?"): the same customer path,
# which calculates the indicative eligibility and asks for what is missing.
_ASK_FEASIBLE = re.compile(r"\b(possible|feasible|doable|eligible|eligibility|can (?:it|this|the loan|this loan) be "
                           r"(?:done|given|sanctioned|approved|processed)|can (?:he|she|they|the customer|customer|we|i)"
                           r" (?:get|avail|take|apply)|will (?:he|she|they|the customer|it) (?:get|be (?:approved|"
                           r"sanctioned)))\b", re.I)
# Describes a customer: at least two of these.
_SIGNALS = [
    re.compile(r"\b(salar\w*|income|in[- ]?hand|ctc|lpa|earn\w*|turnover|itr|net profit)\b", re.I),
    re.compile(r"\b(loan (?:of|amount|for|requirement)|looking for|requires?|required|requirements?|needs?|wants?)\b"
               r".{0,40}(₹|rs\.?|inr|\d)|(₹|rs\.?|inr)\s*\d[\d,.]*\s*(lakhs?|lacs?|crores?|cr|l)?\b.{0,30}\bloan\b", re.I),
    re.compile(r"\b(cibil|credit score|bureau score|credit history)\b", re.I),
    re.compile(r"\b(existing emis?|emis?|obligations?|outstanding dues|dues|overdue|dpd)\b|\b(already|existing|running|"
               r"ongoing|current)\b.{0,40}\bloans?\b|\bloans?\b.{0,30}\b(running|ongoing|outstanding)\b", re.I),
    re.compile(r"\b(salaried|self[- ]employed|business ?(?:man|owner)|proprietor|professional|doctor|ca\b)", re.I),
]


def detect(question: str) -> bool:
    """A question that describes a customer and asks which lenders / bankers to approach, or whether the customer
    can get the loan."""
    q = question or ""
    if len(q) < 40 or not ((_ASK_WHO.search(q) and _ASK_LIST.search(q)) or _ASK_FEASIBLE.search(q)):
        return False
    return sum(1 for s in _SIGNALS if s.search(q)) >= 2


class ExtractedProfile(BaseModel):
    customer_name: Optional[str] = None
    employment: Optional[str] = None
    monthly_income: Optional[str] = None
    annual_income: Optional[str] = None
    loan_amount: Optional[str] = None
    loan_type: Optional[str] = Field(default=None, description="One of the listed loan types")
    property_location: Optional[str] = None
    job_location: Optional[str] = None
    cibil: Optional[str] = None
    existing_emi: Optional[str] = None
    existing_loans: Optional[str] = None
    age: Optional[str] = None
    property_value: Optional[str] = None
    agreement_value: Optional[str] = None
    down_payment: Optional[str] = None
    tenure: Optional[str] = None
    interest_rate: Optional[str] = None
    co_applicant_income: Optional[str] = None
    business_details: Optional[str] = None
    outstanding_dues: Optional[str] = None
    credit_history: Optional[str] = None
    other: List[str] = Field(default_factory=list)

    @field_validator("other", mode="before")
    @classmethod
    def _listify(cls, v):                      # small models sometimes return one string
        if v in (None, ""):
            return []
        return [s.strip() for s in re.split(r"[;\n]", v) if s.strip()] if isinstance(v, str) else v

    @field_validator("*", mode="before")
    @classmethod
    def _text(cls, v):
        return str(v) if isinstance(v, (int, float)) else v


_SHAPE = "{" + ", ".join(f'"{k}": null' for k in ExtractedProfile.model_fields if k != "other") + ', "other": []}'

# Always shown (Not provided when missing), then any of the others the user gave.
CORE = [("loan_type", "Loan Type"), ("employment", "Employment"), ("monthly_income", "Monthly Income"),
        ("loan_amount", "Required Loan"), ("cibil", "CIBIL"), ("existing_emi", "Existing EMI"),
        ("location", "Property Location")]
EXTRA = [("customer_name", "Customer Name"), ("annual_income", "Annual Income"), ("job_location", "Job Location"),
         ("existing_loans", "Existing Loans"), ("age", "Age"), ("property_value", "Property Value"),
         ("agreement_value", "Agreement Value"), ("down_payment", "Down Payment"), ("tenure", "Tenure"),
         ("interest_rate", "Interest Rate / ROI"), ("co_applicant_income", "Co-applicant Income"),
         ("business_details", "Business Details"), ("outstanding_dues", "Outstanding Dues"),
         ("credit_history", "Credit History")]


def label(key: str) -> str:
    """The profile table's label for a field."""
    return dict(CORE + EXTRA, property_location="Property Location").get(key, key.replace("_", " ").title())


def _cell(s: str) -> str:
    return str(s).replace("|", "/").replace("\n", " ").strip()


@dataclass
class Profile:
    question: str
    fields: Dict[str, str]
    other: List[str] = field(default_factory=list)
    calc: Dict[str, object] = field(default_factory=dict)
    lenders: List[str] = field(default_factory=list)     # a follow-up asked about these lenders only
    # set by a follow-up (app/rag/followup.py):
    relation: str = ""                                    # how the message related to the conversation
    exclude: List[str] = field(default_factory=list)     # lenders already shown for this customer
    hypothetical: bool = False                            # a what-if scenario, not the customer's recorded details
    scenario: str = ""                                    # what the scenario changed
    explain: List[str] = field(default_factory=list)     # "why not <lender>?"
    shown_before: List[str] = field(default_factory=list)  # lenders of the previous answer's bankers table
    base_id: Optional[str] = None                         # the stored recommendation this one continues
    seen_before: List[str] = field(default_factory=list)  # lenders shown for this customer before this answer
    eligibility: List[dict] = field(default_factory=list)  # per-lender outcomes (app/rag/lender_eligibility.py)

    @property
    def loan_type(self) -> str:
        return self.fields.get("loan_type") or ""

    @property
    def city(self) -> str:
        """The most relevant location the user gave: the property's, else the job's."""
        return self.fields.get("property_location") or self.fields.get("job_location") or ""

    @property
    def search(self) -> str:
        """The focused knowledge-base query for the product's policy (bankers come from bankers.py)."""
        return " ".join(x for x in [*self.lenders, self.loan_type, self.city, "eligibility policy"] if x)

    def profile_table(self) -> str:
        vals = {**self.fields, "location": self.fields.get("property_location") or ""}
        rows = [(label, vals.get(k) or NOT_PROVIDED) for k, label in CORE]
        rows += [(label, self.fields[k]) for k, label in EXTRA if self.fields.get(k)]
        rows += [("Other", "; ".join(self.other))] if self.other else []
        return "\n".join(["| Field | Details |", "|---|---|"] + [f"| {a} | {_cell(b)} |" for a, b in rows])

    def missing_for_bankers(self) -> List[str]:
        """What must be known before bankers can be matched (they are listed per loan type and city)."""
        out = []
        if not self.loan_type:
            out.append("the loan type (for example Home Loan, LAP, Personal Loan, Business Loan)")
        if not self.city:
            out.append("the city where the property is or the loan is needed")
        return out

    def missing_for_eligibility(self) -> List[str]:
        """Details the eligibility snapshot needed but was not given (none of them is assumed)."""
        f, out = self.fields, []
        if not f.get("monthly_income") and not f.get("annual_income"):
            out.append("the customer's monthly net income")
        if not f.get("existing_emi"):
            out.append("the EMI of the existing loan(s), or 'none'" if f.get("existing_loans") else
                       "existing EMIs (or 'none')")
        if not f.get("cibil"):
            out.append("the CIBIL score")
        if not f.get("employment"):
            out.append("employment type (salaried / self-employed) and, if salaried, the employer category")
        return out

    def ask_answer(self) -> str:
        """The app's own reply when the bankers cannot be matched yet: what was understood, the eligibility it
        could calculate, and the missing details. Nothing is guessed and no model is asked."""
        calc = (f"{self.calc['assumptions']}\n\n{self.calc['scenario_table']}" if self.calc.get("scenario_table")
                else f"Eligibility was not calculated: {self.calc.get('reason', '')}.")
        verdict = (f"\n\nRequested loan: {self.calc['verdict']}." if self.calc.get("verdict") and
                   self.fields.get("loan_amount") else "")
        missing = "\n".join(f"- {m}" for m in self.missing_for_bankers())
        also = "\n".join(f"- {m}" for m in self.missing_for_eligibility())
        also = f"\n\n### Also needed for an accurate eligibility check\n{also}" if also else ""
        return (f"I can list the bankers to approach once I know a little more.\n\n### Customer Profile\n"
                f"{self.profile_table()}\n\n### Eligibility Snapshot\n{calc}{verdict}\n\n### Needed to list bankers\n"
                f"{missing}{also}\n\nReply with these details and I'll match the bankers from the latest RM lists. "
                "This is an indicative calculation, not a lender's approval.")

    def ranking_basis(self) -> str:
        from app.rag.policies import programs_for
        if self.loan_type and programs_for(self.loan_type):
            return "ranked by RM availability; check each lender's program status in a full recommendation"
        return ("ranked by RM availability in the knowledge base (newest list first), not by each lender's "
                "eligibility rules, which are not loaded for this loan type")

    def why(self, match=None) -> str:
        """"Why not <lender>?": the rules engine's outcome and where the lender stands in the RM lists. Only
        facts the app established; nothing guessed."""
        from app.rag import lender_eligibility
        out = []
        by = {r["lender"]: r for r in self.eligibility}
        top = [b.lender for b in match.top] if match is not None else []
        for name in self.explain:
            r = by.get(name) or lender_eligibility.evaluate_lender(self.fields, name)
            line = [lender_eligibility.explain(r, self.fields)]
            k = _lender_key(name)
            before = [i for i, l in enumerate(self.shown_before, 1) if _lender_key(l) == k]
            mine = [b for b in (match.top if match is not None else []) if _lender_key(b.lender) == k]
            lt, city = self.loan_type or "loan", self.city or "this city"
            if before:
                line.append(f"{name} is #{before[0]} in the bankers list above.")
            elif mine:
                n = match.total if len(self.explain) == 1 else len(mine)     # the table shows at most 10
                line.append(f"{name} has {n} {lt} RM(s) for {city} in the RM lists (below); it was not in the "
                            f"top 10 because that list is {self.ranking_basis()}.")
            elif match is not None and not match.error:
                line.append(f"No {lt} RM at {name} for {city} appears in the current RM lists.")
            out.append(" ".join(line))
        return "\n\n".join(out)

    def sections(self, match=None) -> List[Tuple[str, str]]:
        c, out = self.calc, []
        if c.get("scenario_table"):
            out += [("HEADLINE (indicative eligibility range, calculated by the app)", str(c["headline"])),
                    ("ASSUMPTIONS (copy exactly)", str(c["assumptions"])),
                    ("ELIGIBILITY CALCULATION TABLE (calculated by the app; copy exactly, do not recalculate)",
                     str(c["scenario_table"]))]
        else:
            out.append(("ELIGIBILITY", f"Eligibility was not calculated: {c.get('reason', '')}"))
        if c.get("funding"):
            out.append(("FUNDING ON THE PROPERTY (calculated by the app; copy exactly)", str(c["funding"])))
        if c.get("verdict") and self.fields.get("loan_amount"):
            out.append(("REQUESTED LOAN RESULT (calculated by the app)", str(c["verdict"])))
        elif c.get("warnings"):
            out.append(("CHECK (found by the app)", "; ".join(c["warnings"])))
        if self.other:
            out.append(("CASE NOTES (the customer's other details, as the user wrote them)", "; ".join(self.other)))
        if self.missing_for_eligibility():
            out.append(("NOT PROVIDED (ask for these in the closing line)", "; ".join(self.missing_for_eligibility())))
        if self.hypothetical:
            out.insert(0, ("HYPOTHETICAL SCENARIO (start the answer with exactly: \"**Hypothetical scenario:** "
                           f"{self.scenario or 'changed details'}. The customer's recorded details are unchanged.\")",
                           self.scenario or "changed details"))
        if self.exclude:
            out.append(("ALREADY SHOWN for this customer (excluded from this search; say the list below has "
                        "additional lenders beyond these)", ", ".join(self.exclude)))
        if match is not None:
            where = " ".join(x for x in [self.city] if x) + (f" at {', '.join(self.lenders)}" if self.lenders else "")
            codes = (um_codes(list(dict.fromkeys(b.lender for b in match.top[:TOP_SHOWN])), self.loan_type)
                     if match.top and _ASKS_CODE.search(self.question) else None)
            out.append((f"BANKERS TABLE for {where or 'the location'} (chosen and ranked by the app from the knowledge "
                        "base" + ("; 9paisa codes from the newest code book" if codes is not None else "") +
                        "; copy exactly)", bankers_table(match, codes)))
            out.append(("RANKING BASIS (state it in one short line under the bankers table)", self.ranking_basis()))
            out.append(("ALSO CHECK (more lenders in the knowledge base)", ", ".join(also_check(match)) or "(none)"))
        out.append(("CUSTOMER PROFILE TABLE (built by the app; copy exactly)", self.profile_table()))
        from app.rag import lender_eligibility
        elig = lender_eligibility.table(self.eligibility)
        if elig:
            out.append(("LENDER ELIGIBILITY TABLE (rules engine; copy exactly)", elig))
        if self.explain:
            out.append((f"WHY {', '.join(self.explain).upper()} (established by the app; copy exactly)", self.why(match)))
        return out

    def trace(self) -> dict:
        return {"fields": self.fields, "other": self.other, "location": self.city, "search": self.search,
                "lenders": self.lenders, "relation": self.relation, "exclude": self.exclude,
                "hypothetical": self.hypothetical, "scenario": self.scenario, "explain": self.explain,
                "base_id": self.base_id, "eligibility": self.eligibility,
                "eligibility": {k: v for k, v in self.calc.items() if k not in ("table", "verdict")}}


def bankers_table(match, codes: Optional[Dict[str, str]] = None) -> str:
    """The first TOP_SHOWN bankers of the app's match; with an Urban Money code column when codes are given. The
    leading # column is what followup.read_lenders reads back."""
    if not match.top:
        return match.table()
    head = "| # | Lender | Banker / RM | Contact |" + (" 9paisa code |" if codes is not None else "")
    out = [head, "|---" * head.count(" |") + "|"]
    for i, b in enumerate(match.top[:TOP_SHOWN], 1):
        note = f" ({', '.join(b.notes)})" if b.notes else ""
        row = f"| {i} | {b.lender} | {b.name} {b.ref}".rstrip() + f" | {b.phone}{note} |"
        out.append(row + (f" {codes.get(b.lender, 'Not in code book')} |" if codes is not None else ""))
    return "\n".join(out)


def also_check(match) -> List[str]:
    """Lenders of the top beyond the table, then the match's other lenders."""
    shown = {b.lender for b in match.top[:TOP_SHOWN]}
    return list(dict.fromkeys([b.lender for b in match.top[TOP_SHOWN:] if b.lender not in shown] + list(match.also)))


def um_codes(lenders: List[str], loan_type: str) -> Dict[str, str]:
    """Each lender's Urban Money code for this loan type from the newest code book that lists it ("Not in code
    book" when none does). Read from the code-book rows, never written by the model."""
    from app.rag import lookup
    out = {}
    for lender in lenders:
        try:
            found = lookup.find(f"{lender} {loan_type} code", [lender], [loan_type] if loan_type else [])
        except Exception:
            log.exception("Code lookup failed for %s", lender)
            found = None
        rows = ([r for f in found.files for r in f["rows"]]
                if found and (found.filters.get("product") or not loan_type) else [])
        codes = []
        for r in rows:
            m = _CODE_ROW.search(r)
            if m:
                book = _BOOK.search(r)
                codes.append((int(book.group(1)) if book else 0, m.group(1).strip(), m.group(2).strip()))
        if not codes:
            out[lender] = "Not in code book"
            continue
        newest = max(e for e, _, _ in codes)
        names: Dict[str, str] = {}                  # code -> the shortest bank name the book gives it
        for _, n, c in (x for x in codes if x[0] == newest):
            names[c] = min(names.get(c, n), n, key=len)
        names = {c: n for c, n in names.items() if not any(c != o and c in o for o in names)}   # "284594" in "284594/284594UM0160"
        out[lender] = (next(iter(names)) if len(names) == 1 else
                       "; ".join(f"{c} ({n})" for c, n in list(names.items())[:3]))
    return out


def lakh(v: float) -> str:
    """₹33.34 lakh / ₹1.25 crore (below a lakh: rupees)."""
    if v >= 1e7:
        return f"₹{v / 1e7:.2f} crore"
    return f"₹{v / 1e5:.2f} lakh" if v >= 1e5 else rupees(v)


def _span(lo: float, hi: float) -> str:
    if hi >= 1e7:
        return f"{lakh(lo)} to {lakh(hi)}"
    a, b = round(lo / 1e5), round(hi / 1e5)
    return f"₹{a} lakh" if a == b else f"₹{a}–{b} lakh"


def home_ltv_limit(value: float) -> float:
    """The largest home loan RBI's LTV limits allow on this property value."""
    best = 0.0
    for ltv, cap in HOME_LTV:
        best = max(best, min(value * ltv, cap) if cap else value * ltv)
    return best


def _scenarios(inc: float, existing: Optional[float], foir: float, roi: float, roi_src: str, years: float,
               yrs_src: str, loan_type: str) -> Dict[str, object]:
    """Eligibility at two EMI limits (the app's FOIR -/+ FOIR_SPREAD) by tenure: the table, its assumptions and the
    range it spans."""
    limits = (round(foir - FOIR_SPREAD, 2), round(foir + FOIR_SPREAD, 2))
    tenures = (years,) if yrs_src == "customer" else SCENARIO_TENURES.get(loan_type, (years,))
    known = existing is not None
    head = "| Calculation | " + " | ".join(f"{_pct(f)} EMI limit" for f in limits) + " |"
    rows = [head, "|---|" + "---:|" * len(limits),
            "| Maximum total monthly EMIs | " + " | ".join(rupees(inc * f) for f in limits) + " |",
            "| Less existing EMI | " + " | ".join(rupees(existing) if known else f"{NOT_PROVIDED} (not deducted)"
                                                for _ in limits) + " |",
            "| Available for the new loan's EMI | " + " | ".join(rupees(max(inc * f - (existing or 0), 0))
                                                              for f in limits) + " |"]
    values = []
    for t in tenures:
        cells = [eligibility.emi_to_principal(max(inc * f - (existing or 0), 0), roi, t) for f in limits]
        values += cells
        rows.append(f"| Eligibility: {t:g} years | " + " | ".join(lakh(v) for v in cells) + " |")
    emi_text = rupees(existing) if known else "not provided (none deducted)"
    assumptions = (f"Assumptions: {roi:g}% interest ({roi_src}), existing EMI {emi_text}, total EMIs limited to "
                   f"{_pct(limits[0])}-{_pct(limits[1])} of net monthly income"
                   + (f", tenure {years:g} years (customer)" if yrs_src == "customer" else "") +
                   ". These are scenarios, not a lender's offer.")
    positive = [v for v in values if v > 0]
    headline = (_span(min(positive), max(positive)) if positive else
                "nil: the existing EMIs already use the whole EMI limit")
    return {"scenario_table": "\n".join(rows), "assumptions": assumptions, "headline": headline,
            "tenures": tenures}


def _funding(inc: float, existing: Optional[float], roi: float, tenures, value: float, req: Optional[float]) -> str:
    """A home loan's funding on the property (RBI's LTV limits) and the EMI on that loan by tenure."""
    cap = home_ltv_limit(value)
    loan = min(cap, req) if req else cap
    text = (f"RBI's LTV limits allow up to {_pct(cap / value)} of a {lakh(value)} property: a loan of up to "
            f"{lakh(cap)}. Own contribution about {lakh(value - loan)}, plus stamp duty, registration and other "
            "charges.")
    if req and req > cap:
        text += f" The requested {lakh(req)} is above this limit."
    rows = [f"| Tenure | EMI on {lakh(loan)} | Total EMIs incl. existing | Share of income |", "|---|---:|---:|---:|"]
    for t in tenures:
        e = eligibility.emi(loan, roi, t)
        total = e + (existing or 0)
        rows.append(f"| {t:g} years | {rupees(e)} | {rupees(total) if existing is not None else NOT_PROVIDED} | "
                    f"{_pct(total / inc) if existing is not None else NOT_PROVIDED} |")
    return text + "\n\n" + "\n".join(rows)


# A property's area type / authority, which a location field sometimes gets instead of a city
# ("Minicipal corporation mai hai"): the bankers are listed per city, so it must not replace one.
_NOT_PLACE = re.compile(r"(?i)\b(m[iu]nicipal|corporation|council|limits?|gram ?panchayat|grampanchayat|"
                        r"r[- ]?zone|red zone|yellow zone|green zone|zone|gaothan|gavthan|gunthewari|na plot|"
                        r"non[- ]?agri\w*|outside|inside)\b")
_FILLER = re.compile(r"(?i)\b(mai|me|mein|madhe|madhye|hai|ahe|aahe|ki|ka|cha|chi|che|in|at|the|area|property)\b")


def split_place(value: str) -> Tuple[str, str]:
    """(the place name, the area-type detail) of a location value: "Pune Municipal Corporation" -> ("Pune",
    "Pune Municipal Corporation"); "Minicipal corporation mai hai" -> ("", that); "Pune" -> ("Pune", "")."""
    v = (value or "").strip()
    m = _NOT_PLACE.search(v)
    if not m:
        return v, ""
    place = " ".join(_FILLER.sub(" ", v[:m.start()]).split()).strip(" ,-")
    return (place if len(place) >= 3 else ""), v


def extract(question: str) -> Profile:
    from app.rag.llm import get_llm, structured
    from app.rag.metering import purpose
    from app.rag.questionnaire import LOAN_TYPES
    llm = get_llm("fast")
    if llm is None:
        raise RuntimeError("GROQ_API_KEY is not configured, so customer profiles cannot be read.")
    with purpose("intake"):
        out = structured(llm, ExtractedProfile, f"""Convert a loan partner's message into a structured customer profile.
Do not calculate eligibility and do not recommend banks: only extract.

RULES
- Only details the message states. Do not guess, infer or add anything. Leave a field null when it is not stated.
- Copy amounts and numbers as written (e.g. "₹1,45,000", "98 lakh", "845", "8.5%", "20 years").
- loan_type: exactly one of {", ".join(LOAN_TYPES)}, or null. "HL" is Home Loan, "LAP" loan against property,
  "PL" Personal Loan, "BL" Business Loan.
- monthly_income: monthly salary / income as written; annual_income only if the message gives a yearly figure.
- property_location: the city of the property / where the loan is needed (e.g. "Pune"); job_location: where the
  customer works, if stated separately. Only a place name: the property's area type or authority (municipal
  corporation, gram panchayat, R-zone, red zone, gunthewari, NA plot) goes in other.
- Fill the matching field for each detail: CIBIL / credit score in cibil, EMIs in existing_emi, the loan needed in
  loan_amount, dues in outstanding_dues. A detail stated as "none" or "no" is still stated: write "None".
- customer_name only if the message names the customer. Never extract phone numbers.
- other: a list of any remaining stated details as short phrases.

MESSAGE:
{question}

Return JSON only, with exactly these keys:
{_SHAPE}""")
    fields = {k: str(v).strip() for k, v in out.model_dump().items() if k != "other" and v not in (None, "")}
    if fields.get("loan_type") not in LOAN_TYPES:
        fields.pop("loan_type", None)
    other = [str(o).strip() for o in out.other if str(o).strip()]
    for k in ("property_location", "job_location"):
        if k in fields:
            place, detail = split_place(fields[k])
            if detail:
                other.insert(0, f"{label(k)}: {detail}")
                fields.pop(k) if not place else fields.__setitem__(k, place)
    prof = Profile(question=question, fields=fields, other=other[:8])
    prof.calc = compute(prof.fields)
    return prof


# ------------------------------------------------------------------ eligibility (application logic)
def _pct(x: float) -> str:
    return f"{x * 100:.1f}".rstrip("0").rstrip(".") + "%"


emi = eligibility.emi        # kept for callers of profile.emi


def _rate(s: Optional[str]) -> Optional[float]:
    m = re.search(r"(\d+(?:\.\d+)?)", s or "")
    v = float(m.group(1)) if m else None
    return v if v and 1 <= v <= 30 else None


def _years(s: Optional[str]) -> Optional[float]:
    m = re.search(r"(\d+(?:\.\d+)?)\s*(months?|m\b)?", s or "", re.I)
    if not m:
        return None
    v = float(m.group(1)) / (12 if m.group(2) else 1)
    return v if 1 <= v <= 40 else None


_NONE = re.compile(r"^\s*(nil|none|no|zero|0|no emis?|not any)\b", re.I)


def compute(fields: Dict[str, str]) -> Dict[str, object]:
    """Indicative eligibility: the customer's figures, the customer's rate / tenure when given (else the app's
    defaults for the loan type), and the app's FOIR policy. Nothing missing is assumed; every default is labelled."""
    a = eligibility.ASSUMPTIONS.get(fields.get("loan_type") or "", eligibility.ASSUMPTIONS["default"])
    foir = a["foir"]
    roi, roi_src = (_rate(fields.get("interest_rate")), "customer") if _rate(fields.get("interest_rate")) else (a["roi"], "app default")
    years, yrs_src = (_years(fields.get("tenure")), "customer") if _years(fields.get("tenure")) else (a["years"], "app default")
    # "18 LPA" / "12 lakh per annum" put in monthly_income is still a yearly figure: never read it as monthly.
    inc = eligibility._to_monthly(fields.get("monthly_income"), "monthly")
    if inc is None and eligibility.num(fields.get("annual_income")) is not None:
        inc = eligibility.num(fields.get("annual_income")) / 12
    raw_emi = fields.get("existing_emi")
    existing = 0.0 if raw_emi and _NONE.search(raw_emi) else eligibility.num(raw_emi)
    emi_known = existing is not None
    req = eligibility.num(fields.get("loan_amount"))
    value = eligibility.num(fields.get("property_value")) or eligibility.num(fields.get("agreement_value"))

    out: Dict[str, object] = {"computed": False, "foir": foir, "roi": roi, "roi_source": roi_src, "years": years,
                              "tenure_source": yrs_src, "existing_emi_known": emi_known}
    if inc is None:
        out["reason"] = "monthly income not provided"
        return out
    c = eligibility.calculate(inc, existing, req, foir, roi, years, value)    # the one shared calculation
    capacity, max_loan = c["emi_capacity"], c["max_loan"]
    yrs = f"{years:g} years"
    rows = [("Monthly Income", rupees(inc)),
            ("Existing EMI", rupees(existing) if emi_known else f"{NOT_PROVIDED} (not deducted)"),
            ("FOIR (app policy)", _pct(foir)),
            ("Interest Rate", f"{roi:g}% ({roi_src})"), ("Tenure", f"{yrs} ({yrs_src})"),
            ("EMI Capacity" + ("" if emi_known else " (before existing EMIs)"), rupees(capacity))]
    out.update(computed=True, income=c["income"], existing_emi=c["existing_emi"], emi_capacity=capacity,
               max_loan=max_loan, warnings=c["warnings"])
    sc = _scenarios(inc, existing, foir, roi, roi_src, years, yrs_src, fields.get("loan_type") or "")
    out.update(sc)
    if value and fields.get("loan_type") == "Home Loan":
        out["funding"] = _funding(inc, existing, roi, sc["tenures"], value, req)
    if req:
        rows += [("Requested Loan", rupees(req)), ("Requested Loan EMI", rupees(c["emi_requested"]))]
        out.update({k: c[k] for k in ("requested", "emi_requested", "covers", "foir_needed")})
    rows.append(("Indicative Maximum Loan", rupees(max_loan)))
    if "ltv" in c:
        out["ltv"] = c["ltv"]
        rows.append(("LTV (requested loan ÷ property value)", _pct(c["ltv"])))
    out["table"] = "\n".join(["| Metric | Value |", "|---|---:|"] + [f"| {k} | {v} |" for k, v in rows])
    if req:
        out["verdict"] = (f"within indicative eligibility (EMI {rupees(out['emi_requested'])} vs capacity {rupees(capacity)})"
                          if out["covers"] else
                          f"above indicative eligibility by {rupees(req - max_loan)} (EMI {rupees(out['emi_requested'])} "
                          f"vs capacity {rupees(capacity)})")
    else:
        out["verdict"] = f"loan amount not provided; indicative maximum loan {rupees(max_loan)}"
    if not emi_known and fields.get("existing_loans") and req:
        # a running loan whose EMI is unknown: "within eligibility" would only be true if that EMI were zero
        out["verdict"] = (f"not yet known: the customer has an existing loan whose EMI was not provided (EMI capacity "
                          f"before it {rupees(capacity)}; the requested loan's EMI {rupees(out['emi_requested'])}, so the "
                          f"existing EMI can be up to {rupees(max(capacity - out['emi_requested'], 0))})")
    elif not emi_known:
        out["verdict"] += "; existing EMIs were not provided, so none were deducted"
    for w in out["warnings"]:
        out["verdict"] += f"; check: {w}"
    return out


PROFILE_RULES = """Additional rules: the user described a customer and asks for eligibility and the lenders /
bankers to approach. These rules take precedence over rule 5. The app has already extracted the profile,
calculated the eligibility and chosen the bankers; you present them the way a senior loan advisor writes to a
colleague: the answer first, then the working. Markdown, in this order:

1. Opening (no heading, 1-2 sentences): start with "**Indicative eligibility: about <HEADLINE>**" (in bold, exactly
   so), then what it
   assumes (e.g. "assuming ₹1 lakh is the net monthly salary"). When FUNDING ON THE PROPERTY is given, add the
   loan it allows. Then the one thing to clear first: a condition in CASE NOTES lenders check before funding, a
   requested loan above eligibility (REQUESTED LOAN RESULT), or the most important NOT PROVIDED detail.
2. "### Eligibility calculation" then the ASSUMPTIONS line exactly, then the ELIGIBILITY CALCULATION TABLE
   exactly. When REQUESTED LOAN RESULT is given, one sentence after it: "The requested loan is <the result>."
   When CHECK is given, one sentence with it.
3. When FUNDING ON THE PROPERTY is given: "### Funding on the property" then its text and table exactly.
4. When CASE NOTES name a condition lenders check before funding (for example red zone, gaothan, unapproved
   layout, no OC, agricultural land, a dispute, bounced EMIs): "### <the condition> needs clarification" and 1-3
   sentences: lenders must confirm they accept it, no lender's acceptance has been verified here, and what to
   collect to check it (for example the exact locality, survey / CTS number, approved plan). State nothing about
   the place or its rules that you were not given. Leave this section out when there is no such condition.
5. "### <location> bankers" (add " and 9paisa codes" when the table has a 9paisa code column) then the BANKERS
   TABLE exactly: same rows, order, names, numbers, codes, notes and [S#]. Never add, drop, reorder or change a
   row, and never add a banker or a code. Under it, one short italic line with the RANKING BASIS. Then a line
   "**Also check:** " with the ALSO CHECK names, comma-separated; leave it out when it says (none).
6. "### Customer Profile" then the CUSTOMER PROFILE TABLE exactly.
7. Closing (no heading, one sentence) starting "Please share": the NOT PROVIDED details and what item 4 needs.
   Leave it out when nothing is needed.

When these sections are given, also:
- HYPOTHETICAL SCENARIO: start with the exact line it gives, before item 1.
- ALREADY SHOWN: in item 1 say these are additional lenders beyond those already listed; never list an
  already-shown lender again.
- LENDER ELIGIBILITY TABLE: after item 5, "### Lender Eligibility" and the table exactly as given.
- WHY <LENDER>: right after item 1, "### Why <lender>" and the text exactly as given. Never add another reason.

Use only figures from the tables and the profile; do not calculate anything. Never say approval is guaranteed.
The calculations, tables and profile are the app's own: put no [S#] on them, and never after a table row (it
breaks the table); [S#] appear only where the BANKERS TABLE already has them.
Do not explain loans in general. Keep the whole answer short (about 400-800 tokens). No sources section."""


def _lender_key(name: str) -> str:
    from app.services.banker_directory import canonical_lender, key
    return key(canonical_lender(name)[0])
