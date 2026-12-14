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

from app.rag import detail_states, eligibility, spelling
from app.rag.rules import rupees

log = logging.getLogger(__name__)
MAX_TOKENS = 3000     # room for the tables and the model's reasoning; the answer itself stays short (PROFILE_RULES)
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
    # Employer, payroll and residence details partners give for a salaried case ("company is not listed, own house,
    # pf is deducted").
    re.compile(r"\b((?:company|employer|firm)\b.{0,20}\b(?:listed|unlisted|categor\w*|cat [abcd])|(?:not|non|un)[- ]?"
               r"listed|listed (?:company|employer)|mnc|pvt\.? ltd|government (?:employee|job)|govt\.? (?:employee|job)|"
               r"own(?:ed|s)? (?:house|home|flat|property)|rent(?:ed)? (?:house|home|flat)|stays? on rent|"
               r"pf|epf|pt|professional tax|salary slips?|job (?:vintage|experience|stability))\b", re.I),
]


def detect(question: str) -> bool:
    """A question that describes a customer and asks which lenders / bankers to approach, or whether the customer
    can get the loan."""
    q = spelling.fix(question or "")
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
    annual_turnover: Optional[str] = None
    profit_margin: Optional[str] = None
    property_type: Optional[str] = None
    loan_purpose: Optional[str] = None
    outstanding_dues: Optional[str] = None
    credit_history: Optional[str] = None
    existing_outstanding: Optional[str] = None
    remaining_tenure: Optional[str] = None
    borrower_constitution: Optional[str] = None
    property_owner: Optional[str] = None
    # equipment / vehicle cases (app/rag/equipment.py)
    asset_make_model: Optional[str] = None
    manufacture_year: Optional[str] = None
    asset_valuation: Optional[str] = None
    funding_required: Optional[str] = None
    existing_fleet: Optional[str] = None
    business_vintage: Optional[str] = None
    last_loan_date: Optional[str] = None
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
# the details whose state (not provided / confirmed none / unknown) the answer is told (detail_states.py)
DETAIL_STATE_KEYS = [("monthly_income", "Monthly Income"), ("existing_emi", "Existing EMI"), ("cibil", "CIBIL"),
                     ("loan_amount", "Required Loan"), ("property_value", "Property Value")]
EXTRA = [("customer_name", "Customer Name"), ("annual_income", "Annual Income"), ("job_location", "Job Location"),
         ("existing_loans", "Existing Loans"), ("age", "Age"), ("property_value", "Property Value"),
         ("agreement_value", "Agreement Value"), ("down_payment", "Down Payment"), ("tenure", "Tenure"),
         ("interest_rate", "Interest Rate / ROI"), ("co_applicant_income", "Co-applicant Income"),
         ("business_details", "Business Details"), ("annual_turnover", "Annual Turnover"),
         ("profit_margin", "Profit Margin"), ("property_type", "Property Type"), ("loan_purpose", "Loan Purpose"),
         ("outstanding_dues", "Outstanding Dues"), ("credit_history", "Credit History"),
         ("existing_outstanding", "Existing Loan Outstanding"), ("remaining_tenure", "Remaining Tenure"),
         ("borrower_constitution", "Borrower"), ("property_owner", "Property Owner"),
         ("asset_make_model", "Make and Model"), ("manufacture_year", "Manufacture Year"),
         ("asset_valuation", "Machine Valuation"), ("funding_required", "Funding Required"),
         ("asset_emi", "Machine's Current EMI"), ("existing_fleet", "Existing Fleet"),
         ("business_vintage", "Business Vintage"), ("vintage_proofs", "Vintage Proofs"),
         ("own_property", "Own Property"), ("property_ownership_proof", "Ownership Proof"),
         ("work_order", "Work Order / Agreement"), ("last_loan_date", "Last CV / CE Loan Date")]

# A case lenders fund only under a special program: each lender's best passage naming it is the lender fit
# (survey.best_by_lender). Topic -> its spellings in the knowledge base.
CASE_TOPICS: Dict[str, List[str]] = {
    "School / educational institution": ["school", "schools", "college", "educational institution",
                                         "education institute", "institution finance"],
    "Hospital": ["hospital", "nursing home"],
    "Hotel / resort": ["hotel", "resort"],
    "Industrial property": ["industrial property", "industrial zone"],
    "Agricultural land": ["agricultural", "agri land", "farm land", "farmhouse"],
    "Construction equipment": ["construction equipment", "backhoe", "excavator", "equipment refinance",
                               "earthmoving"],
}
_CASE_WORDS = {"School / educational institution": r"school|college|educational|institut|coaching|academy",
               "Hospital": r"hospital|nursing home|clinic",
               "Hotel / resort": r"hotel|resort|lodge",
               "Industrial property": r"industrial|factory|midc",
               "Agricultural land": r"agri\w*|farm\w*|sheti|shet jamin|7/12 land"}
FIT_LENDERS = 6                                  # lenders whose material fits the case, at most
_TRANSFER = re.compile(r"(?i)\b(bal(?:ance)?\.? ?transfer|tra?n?sfer\w*|take ?over|takeover|bt)\b")
_SECURED = re.compile(r"(?i)\b(property|mortgage|lap|collateral|security)\b")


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
    compare: List[str] = field(default_factory=list)     # "compare both" (NATURAL_ANSWERS=on, followup.COMPARE)
    shown_before: List[str] = field(default_factory=list)  # lenders of the previous answer's bankers table
    base_id: Optional[str] = None                         # the stored recommendation this one continues
    seen_before: List[str] = field(default_factory=list)  # lenders shown for this customer before this answer
    eligibility: List[dict] = field(default_factory=list)  # per-lender outcomes (app/rag/lender_eligibility.py)
    order_note: str = ""                                   # why the lenders are in this order, when a rule decided it
    fit: Dict[str, object] = field(default_factory=dict)  # lender -> its passage naming the case's program (find_fit)
    bank: Optional[object] = None                          # BANK_COMPARE=on: app/intelligence/bank_recommend.Advice

    @property
    def loan_type(self) -> str:
        return self.fields.get("loan_type") or ""

    @property
    def city(self) -> str:
        """The most relevant location the user gave: the property's, else the job's."""
        return self.fields.get("property_location") or self.fields.get("job_location") or ""

    @property
    def case_text(self) -> str:
        """Everything the partner said about the case: the message, the profile and the other details."""
        return " ".join([self.question, *self.fields.values(), *self.other])

    @property
    def balance_transfer(self) -> bool:
        """The existing loan is to be moved to another lender (balance transfer / takeover)."""
        return bool(_TRANSFER.search(self.case_text)) and bool(self.fields.get("existing_loans") or
                                                                re.search(r"(?i)\bloan\b", self.case_text))

    def case_topics(self) -> List[str]:
        """The special programs the case needs (CASE_TOPICS), from what the partner said."""
        if self.equipment:          # the machine is the case; "own site" or a fleet is not a special segment
            return ["Construction equipment"]
        t = self.case_text.lower()
        return [k for k, words in _CASE_WORDS.items() if re.search(rf"\b(?:{words})", t)]

    @property
    def equipment(self) -> bool:
        """A construction equipment case (app/rag/equipment.py answers it as a credit report)."""
        from app.rag import equipment
        return equipment.applies(self.loan_type, self.question)

    def case_type(self) -> str:
        parts = (["balance transfer (takeover) of the existing loan"] if self.balance_transfer else []) + \
                [f"special segment: {t}" for t in self.case_topics()]
        return "; ".join(parts)

    def find_fit(self) -> List[str]:
        """The lenders whose knowledge-base material mentions the case's special program, the best passage of each
        in self.fit (lenders matching more of the case's topics first). [] when the case has no special topic."""
        from app.rag import survey
        found: Dict[str, Tuple[int, int, object]] = {}
        for n, topic in enumerate(self.case_topics()):
            match = " OR ".join(f'"{s}"' for s in CASE_TOPICS[topic])
            best, _ = survey.best_by_lender(match, limit=FIT_LENDERS + 2)
            for lender, doc in best.items():
                hits, first, d = found.get(lender, (0, n, doc))
                found[lender] = (hits + 1, first, d)
        ranked = sorted(found.items(), key=lambda kv: (-kv[1][0], kv[1][1]))[:FIT_LENDERS]
        self.fit = {lender: d for lender, (_, _, d) in ranked}
        return list(self.fit)

    @property
    def search(self) -> str:
        """The focused knowledge-base query for the product's policy (bankers come from bankers.py)."""
        if self.equipment:          # CE policy, refinance, payout and TAT passages
            return " ".join(x for x in [*self.lenders, "construction equipment loan used equipment refinance payout TAT",
                                        self.fields.get("asset_make_model") or "", self.city] if x)
        extra = (["balance transfer takeover"] if self.balance_transfer else []) + \
                [CASE_TOPICS[t][0] for t in self.case_topics()] + [self.fields.get("property_type") or ""]
        return " ".join(x for x in [*self.lenders, self.loan_type, *extra, self.city, "eligibility policy"] if x)

    def figures_table(self) -> str:
        """The case's own figures as the partner stated them (none is verified yet), "" when fewer than two. A
        surplus implied by a stated margin is shown as such, never as income."""
        f, c, rows = self.fields, self.calc, []
        if c.get("turnover"):
            rows.append(("Annual turnover", lakh(c["turnover"])))
        if c.get("margin"):
            rows.append(("Stated margin", _pct(c["margin"])))
        if c.get("income_basis") == "margin":
            rows += [("Surplus the stated margin implies (a year)", lakh(c["implied_income"] * 12)),
                     ("Surplus the stated margin implies (a month)", lakh(c["implied_income"]))]
        elif c.get("income"):
            rows.append(("Monthly income", rupees(c["income"])))
        for k, name in (("existing_outstanding", "Existing loan outstanding"),
                        ("interest_rate", "Existing interest rate" if self.balance_transfer else "Interest rate"),
                        ("existing_emi", "Existing EMI"), ("remaining_tenure", "Remaining tenure"),
                        ("property_value", "Property value (collateral, not the loan)"),
                        ("loan_amount", "Requested loan")):
            if f.get(k):
                v = eligibility.num(f[k])
                rows.append((name, lakh(v) if k in ("existing_outstanding", "existing_emi", "property_value",
                                                     "loan_amount") and v else
                             f"{_rate(f[k]):g}%" if k == "interest_rate" and _rate(f[k]) else _cell(f[k])))
        if len(rows) < 2:
            return ""
        return "\n".join(["| Particular | As stated (not yet verified) |", "|---|---:|"] +
                         [f"| {a} | {b} |" for a, b in rows])

    def transfer_check(self) -> str:
        """A balance transfer's saving at the SAME remaining tenure, for rates 1 and 2 points below the current one
        (illustrations, not lender offers), before the cost of moving; or the inputs it needs. "" when not a BT."""
        if not self.balance_transfer:
            return ""
        f = self.fields
        out, roi, years = eligibility.num(f.get("existing_outstanding")), _rate(f.get("interest_rate")), \
            _years(f.get("remaining_tenure"))
        costs = ("Before calling it a saving, subtract the cost of moving: foreclosure charges on the existing loan "
                 "(as per its sanction letter; nil only on floating-rate loans to individuals), processing fee, legal, "
                 "technical / valuation, stamp duty and mortgage registration. A lower EMI that comes from a longer "
                 "tenure is not a saving.")
        need = [n for n, v in (("the outstanding amount", out), ("the current interest rate", roi),
                               ("the remaining tenure", years)) if not v]
        if need:
            return ("Saving = (current EMI − new EMI) × remaining months − cost of moving, at the same remaining tenure. "
                    f"Not calculated yet: needs {', '.join(need)} of the existing loan.\n\n" + costs)
        n = round(years * 12)
        old = eligibility.emi(out, roi, years)
        rows = [f"| Rate after transfer | EMI | Monthly saving | Saving over {years:g} years (before costs) |",
                "|---|---:|---:|---:|", f"| {roi:g}% (current) | {rupees(old)} | – | – |"]
        for cut in (1, 2):
            if roi - cut <= 0:
                continue
            new = eligibility.emi(out, roi - cut, years)
            rows.append(f"| {roi - cut:g}% | {rupees(new)} | {rupees(old - new)} | {lakh((old - new) * n)} |")
        return (f"On {lakh(out)} outstanding over the remaining {years:g} years, same tenure (illustrative rates, not "
                "a lender's offer):\n\n" + "\n".join(rows) + "\n\n" + costs)

    def case_checks(self) -> List[str]:
        """What lenders check for this kind of case before anything else, from what is (not) known."""
        f, out = self.fields, []
        if "School / educational institution" in self.case_topics():
            if not f.get("borrower_constitution"):
                out.append("Who borrows: a trust, society, Section 8 company, company or proprietor. Many lenders fund "
                           "only some of these; check each lender's policy.")
            if not f.get("property_owner"):
                out.append("Whose name the property is in (the institution, the promoter or a family member), and "
                           "who will be co-borrower or guarantor.")
            out.append("If the property belongs to a public trust in Maharashtra, whether the Charity Commissioner's "
                       "permission to mortgage it is needed and available.")
            out.append("Recognition / affiliation, years of operation, student strength, and whether fees are "
                       "collected through the bank.")
        if self.calc.get("income_basis") == "margin":
            out.append("Repayment income: the net profit in the last 2-3 years' audited accounts / ITR (the stated "
                       "margin is not verified income).")
        return out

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
        if not self.city and not self.equipment:      # a CE report asks the location in its own last section
            out.append("the city where the property is or the loan is needed")
        return out

    def missing_for_eligibility(self) -> List[str]:
        """Details the eligibility snapshot needed but was not given (none of them is assumed)."""
        f, out = self.fields, []
        if self.balance_transfer:
            need = [n for k, n in (("existing_outstanding", "outstanding amount"), ("existing_emi", "current EMI"),
                                   ("remaining_tenure", "remaining tenure")) if not f.get(k)]
            if need:
                out.append(f"the existing loan's {', '.join(need)}")
        if "School / educational institution" in self.case_topics():
            for k, n in (("borrower_constitution", "who borrows (trust / society / company / proprietor)"),
                         ("property_owner", "whose name the property is in")):
                if not f.get(k):
                    out.append(n)
        if not f.get("monthly_income") and not f.get("annual_income"):
            out.append("the business's net profit (ITR / audited accounts)" if f.get("annual_turnover") else
                       "the customer's monthly net income")
        if not f.get("existing_emi") and not self.balance_transfer:      # a BT asks it with the loan's details
            out.append("the EMI of the existing loan(s), or 'none'" if _given(f, "existing_loans") else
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
        if self.order_note:                     # ordered by eligibility band and any preference rule (AI_ENGINE=on)
            return self.order_note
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
            r = by.get(name) or lender_eligibility.evaluate_lender(self.fields, name, self.question)
            line = [lender_eligibility.explain(r, self.fields)]
            k = _lender_key(name)
            before = [i for i, l in enumerate(self.shown_before, 1) if _lender_key(l) == k]
            mine = [b for b in (match.top if match is not None else []) if _lender_key(b.lender) == k]
            lt, city = self.loan_type or "loan", self.city or "this city"
            if before:
                line.append(f"{name} is #{before[0]} in the bankers list above.")
            elif mine:
                n = match.total if len(self.explain) == 1 else len(mine)
                line.append(f"{name} has {n} {lt} RM(s) for {city} in the RM lists (below); it was not in the "
                            f"shortlist because that list is {self.ranking_basis()}.")
            elif match is not None and not match.error:
                line.append(f"No {lt} RM at {name} for {city} appears in the current RM lists.")
            if self.bank is not None and self.bank.why_text(name):       # BANK_COMPARE=on: its score and place
                line.append(self.bank.why_text(name))
            out.append(" ".join(line))
        return "\n\n".join(out)

    def sections(self, match=None) -> List[Tuple[str, str]]:
        if self.equipment and not (self.hypothetical or self.explain or self.exclude):
            from app.rag import equipment
            return equipment.sections(self, match) + self._bank_sections()
        c, out = self.calc, []
        if self.case_type():               # a special case: its own figures too (a plain case has the profile table)
            out.append(("CASE TYPE (found by the app)", self.case_type()))
            if self.figures_table():
                out.append(("CASE FIGURES (as the partner stated them, none verified; built by the app; copy exactly)",
                            self.figures_table()))
            if self.transfer_check():
                out.append(("BALANCE TRANSFER CHECK (calculated by the app; copy exactly)", self.transfer_check()))
            if self.case_checks():
                out.append(("CASE CHECKS (what lenders check first for this case; found by the app)",
                            "\n".join(f"- {c}" for c in self.case_checks())))
        if self.fit:
            out.append(("FIT LENDERS (lenders whose material in the knowledge base mentions this case's program; "
                        "the passage marked \"Lender: <name>\" is each one's best passage)", ", ".join(self.fit)))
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
        if detail_states.is_on() and plain_figures(c):
            out.append(("PLAIN FIGURES (rounded by the app for sentences; the tables keep the exact figures)",
                        "\n".join(f"- {x}" for x in plain_figures(c))))
        if detail_states.is_on():
            secured = re.search(r"(?i)home|lap|property|plot|mortgage", self.fields.get("loan_type") or "")
            states = detail_states.prompt_lines(self.fields, [kl for kl in DETAIL_STATE_KEYS
                                                              if secured or kl[0] != "property_value"])
            out.append(("DETAIL STATES (found by the app; use these words: a confirmed none is not missing, an unknown "
                        "is never zero; never ask again for a confirmed or unknown detail. Every other detail is as the "
                        "partner stated it, not yet verified with documents)",
                        "\n".join(states) if states else "Every key detail was stated by the partner."))
        if self.hypothetical:
            out.insert(0, ("HYPOTHETICAL SCENARIO (start the answer with exactly: \"**Hypothetical scenario:** "
                           f"{self.scenario or 'changed details'}. The customer's recorded details are unchanged.\")",
                           self.scenario or "changed details"))
        if self.exclude:
            out.append(("ALREADY SHOWN for this customer (excluded from this search; say the list below has "
                        "additional lenders beyond these)", ", ".join(self.exclude)))
        if match is not None and getattr(match, "contacts_hidden", False):     # a General User: lenders only
            where = self.city or "the location"
            out.append((f"LENDERS TABLE for {where} (chosen and ranked by the app; this reader is a General User, who "
                        "never gets RM names or numbers; copy exactly)", bankers_table(match)))
            out.append(("RANKING BASIS (state it in one short line under the lenders table)", self.ranking_basis()))
            out.append(("ALSO CHECK (more lenders in the knowledge base)", ", ".join(also_check(match)) or "(none)"))
            out.append(("GENERAL USER (these rules replace anything above about RMs, bankers, UM codes or payout)",
                        GENERAL_USER_RULES))
        elif match is not None:
            where = " ".join(x for x in [self.city] if x) + (f" at {', '.join(self.lenders)}" if self.lenders else "")
            codes = (um_codes(list(dict.fromkeys(b.lender for b in match.top[:TOP_SHOWN])), self.loan_type)
                     if match.top and _ASKS_CODE.search(self.question) else None)
            out.append((f"BANKERS TABLE for {where or 'the location'} (chosen and ranked by the app from the knowledge "
                        "base" + ("; UM codes from the newest code book" if codes is not None else "") +
                        "; copy exactly)", bankers_table(match, codes)))
            out.append(("RANKING BASIS (state it in one short line under the bankers table)", self.ranking_basis()))
            out.append(("ALSO CHECK (more lenders in the knowledge base)", ", ".join(also_check(match)) or "(none)"))
        out += self._bank_sections()
        out.append(("CUSTOMER PROFILE TABLE (built by the app; copy exactly)", self.profile_table()))
        from app.rag import lender_eligibility
        elig = lender_eligibility.table(self.eligibility)
        if elig:
            out.append(("LENDER ELIGIBILITY TABLE (rules engine; copy exactly)", elig))
        if self.explain:
            out.append((f"WHY {', '.join(self.explain).upper()} (established by the app; copy exactly)", self.why(match)))
        if self.compare:
            out.append(("COMPARE (the partner asked to compare these lenders for this customer)", ", ".join(self.compare)))
        return out

    def _bank_sections(self) -> List[Tuple[str, str]]:
        """BANK_COMPARE=on: the scored comparison's blocks (app/intelligence/bank_recommend.py); [] otherwise."""
        if self.bank is None:
            return []
        from app.intelligence import bank_recommend
        return bank_recommend.sections(self.bank)

    def trace(self) -> dict:
        return {"fields": self.fields, "other": self.other, "location": self.city, "search": self.search,
                "lenders": self.lenders, "relation": self.relation, "exclude": self.exclude,
                "hypothetical": self.hypothetical, "scenario": self.scenario, "explain": self.explain, "compare": self.compare,
                "base_id": self.base_id, "eligibility": self.eligibility,
                "case_type": self.case_type(), "fit": list(self.fit),
                "eligibility": {k: v for k, v in self.calc.items() if k not in ("table", "verdict")}}


GENERAL_USER_RULES = """The person reading is a General User (the borrower or someone helping them), not a loan partner.
- Same parts and order as for a partner, with these changes. Part 10 is "### Lenders for this case": the LENDERS
  TABLE exactly, the RANKING BASIS line and "**Also check:**". There are no RM names, phone numbers, UM codes or
  payout for this reader: never write or invent one, and never mention RM lists or codes.
- Never tell the reader to call, ask or approach an RM, a banker or a lender themselves, and never say "in parallel".
  Instead: the 9paisa team takes the case to these lenders, confirms their criteria and comes back. Write the
  placement and the next step that way ("the 9paisa team can check this with ...").
- Speak to the reader about "the customer" or "you" as fits the message; plain words, no partner jargon.
- End the answer with exactly this line: "**To apply, contact the 9paisa team:** call the number shown below this
  answer, or use Help & Support in the app." """


def bankers_table(match, codes: Optional[Dict[str, str]] = None) -> str:
    """The first TOP_SHOWN bankers of the app's match; with an Urban Money code column when codes are given. The
    leading # column is what followup.read_lenders reads back. A General User's match: lenders only."""
    if getattr(match, "contacts_hidden", False):
        from app.rag.bankers import lenders_table
        return lenders_table(match)
    if not match.top:
        return match.table()
    head = "| # | Lender | Banker / RM | Contact |" + (" UM code |" if codes is not None else "")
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


def plain_figures(calc: Dict[str, object]) -> List[str]:
    """The eligibility result in sentence form, rounded by code (NATURAL_ANSWERS_PROMPT.md 3b): "Indicative maximum loan:
    about ₹24.67 lakh", "... about ₹5.33 lakh below the requested ₹30.00 lakh". The model uses these instead of rounding
    the table's exact figures itself. [] when nothing was calculated."""
    if not calc.get("computed") or not calc.get("max_loan"):
        return []
    max_loan = float(calc["max_loan"])
    before = "" if calc.get("existing_emi_known", True) else " (before existing EMIs, which were not deducted)"
    out = [f"Indicative maximum loan: about {lakh(max_loan)}{before}",
           f"EMI capacity: about {rupees(float(calc['emi_capacity']))} a month{before}"]
    req = calc.get("requested")
    if req:
        req = float(req)
        gap = abs(req - max_loan)
        out.append(f"Requested loan: {lakh(req)}, EMI about {rupees(float(calc['emi_requested']))} a month")
        if gap < 1000:
            out.append("The requested loan is about the same as the indicative maximum")
        elif calc.get("covers"):
            out.append(f"The requested loan is within the indicative maximum, with about {lakh(gap)} to spare")
        else:
            out.append(f"The indicative maximum is about {lakh(gap)} below the requested amount")
    return out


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
    from app.rag import business_intake
    from app.rag.questionnaire import product_types
    LOAN_TYPES = product_types()                    # with NEW_LOAN_TYPES=on, the three business types too
    business_rule = ("\n- \"MSME\", \"SME\", \"Udyam\" and \"CGTMSE\" mean MSME Loan; medical equipment (MRI, CT, "
                     "dialysis) is Medical Equipment Loan; a factory or plant project is Project Finance."
                     if business_intake.is_on() else "")
    unknown_rule = ("\n  A detail the message says is not known (\"CIBIL not known\", \"doesn't know the property value\", "
                    "\"pata nahi\", \"maahit nahi\"): write \"Unknown\"." if detail_states.is_on() else "")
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
  "PL" Personal Loan, "BL" Business Loan. Moving an existing loan secured on property to another lender (balance
  transfer / takeover / BT) is LAP, unless the message says it is a home loan.{business_rule}
- monthly_income: monthly salary / income as written; annual_income only if the message gives a yearly income or
  profit. A business's turnover / sales / receipts / fee collection is annual_turnover, never income; a stated
  margin or profit percentage is profit_margin (e.g. "50%").
- property_type: what kind of property it is, as written (e.g. "school building", "sheti navikas", "NA plot").
- loan_purpose: what the loan is for, as written (e.g. "transfer the Avanse loan for a lower rate").
- existing_outstanding: the amount still owed on the loan to be transferred; remaining_tenure: the time left on
  it (e.g. "8 years"). interest_rate is that loan's current rate when the message is about a transfer.
- borrower_constitution: who borrows, as written (e.g. "trust", "society", "Pvt Ltd company", "proprietor");
  property_owner: whose name the property is in, as written (e.g. "the trust", "promoter's father").
- property_location: the city of the property / where the loan is needed (e.g. "Pune"); job_location: where the
  customer works, if stated separately. Only a place name: the property's area type or authority (municipal
  corporation, gram panchayat, R-zone, red zone, gunthewari, NA plot) goes in other.
- Fill the matching field for each detail: CIBIL / credit score in cibil, EMIs in existing_emi, the loan needed in
  loan_amount, dues in outstanding_dues. A detail stated as "none" or "no" is still stated: write "None".{unknown_rule}
- A machine / vehicle loan: asset_make_model (e.g. "JCB backhoe loader"), manufacture_year, asset_valuation (the
  machine's value, never property_value), funding_required (e.g. "90% of valuation"), existing_fleet,
  business_vintage (e.g. "12 yrs"), last_loan_date. An ITR income is annual_income; "obligations" are existing_emi.
- customer_name only if the message names the customer. Never extract phone numbers.
- other: a list of any remaining stated details as short phrases.

MESSAGE:
{question}

Return JSON only, with exactly these keys:
{_SHAPE}""")
    fields = {k: str(v).strip() for k, v in out.model_dump().items() if k != "other" and v not in (None, "")}
    if fields.get("loan_type") not in LOAN_TYPES:
        fields.pop("loan_type", None)
    if business_intake.is_on():                       # the words decide a business type, not the model's reading
        from app.rag import case_memory
        lt = case_memory._loan_type(question)
        if lt in business_intake.TYPES:
            fields["loan_type"] = lt
    _fix_turnover(question, fields)
    _infer_employment(question, fields)
    if not fields.get("loan_type") and _TRANSFER.search(question) and (fields.get("property_value") or
                                                                       _SECURED.search(question)):
        fields["loan_type"] = "LAP"                  # a takeover of a loan secured on property
    other = [str(o).strip() for o in out.other if str(o).strip()]
    for k in ("property_location", "job_location"):
        if k in fields:
            place, detail = split_place(fields[k])
            if detail:
                other.insert(0, f"{label(k)}: {detail}")
                fields.pop(k) if not place else fields.__setitem__(k, place)
    from app.rag import equipment
    if equipment.applies(fields.get("loan_type") or "", question):
        equipment.fill(question, fields)          # the intake lines the extraction missed ("mfg date: 2019")
    prof = Profile(question=question, fields=fields, other=other[:8])
    prof.calc = compute(prof.fields)
    return prof


_TURNOVER = re.compile(r"(?i)\b(?:turn ?over|sales|receipts|fee collection)\b\D{0,25}(\d[\d,.]*\s*"
                       r"(?:crores?|cr|lakhs?|lacs?|l)?)")
_MARGIN = re.compile(r"(?i)(\d+(?:\.\d+)?)\s*%\s*(?:net\s+|profit\s+)*margin|margin\D{0,15}(\d+(?:\.\d+)?)\s*%")


_BUSINESS = re.compile(r"(?i)\b(?:udyam|udyog aadhaar|business|proprietor\w*|partnership firm|shop|trader|trading|"
                       r"transporter|transport|fleet|gst|turnover|self[- ]?employed|own (?:firm|company|clinic|factory))\b")
_SALARIED = re.compile(r"(?i)\b(?:salar\w*|employee|payslips?|salary slips?|form ?16|job)\b")


def _infer_employment(question: str, fields: Dict[str, str]) -> None:
    """A case that describes only a business (Udyam, a shop, a fleet, turnover) and never a job or salary is
    self-employed, though the message did not use the word. Nothing is set when salary or a job is mentioned."""
    if fields.get("employment"):
        return
    text = " ".join([question or "", fields.get("business_details") or "", fields.get("existing_fleet") or ""])
    if _BUSINESS.search(text) and not _SALARIED.search(text):
        fields["employment"] = "Self-employed"


def _fix_turnover(question: str, fields: Dict[str, str]):
    """A turnover the model put in annual_income is moved to annual_turnover (it is not income); a stated margin the
    model left in the text is filled in."""
    m = _TURNOVER.search(question or "")
    if m and not fields.get("annual_turnover"):
        if eligibility.num(fields.get("annual_income")) == eligibility.num(m.group(1)):
            fields["annual_turnover"] = fields.pop("annual_income")
    m = _MARGIN.search(question or "")
    if m and not fields.get("profit_margin"):
        fields["profit_margin"] = f"{m.group(1) or m.group(2)}%"


def _percent(s: Optional[str]) -> Optional[float]:
    m = re.search(r"(\d+(?:\.\d+)?)", s or "")
    v = float(m.group(1)) if m else None
    return v / 100 if v and 0 < v <= 100 else None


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


def _given(fields: Dict[str, str], key: str) -> str:
    """A detail's value, or "" when not given. NATURAL_ANSWERS=on: a confirmed none ("None" existing loans) is not
    given either, so it is never read as "the customer has a loan" (detail_states.py)."""
    v = fields.get(key) or ""
    if v and detail_states.is_on() and detail_states.state(key, v) == detail_states.NONE_STATE:
        return ""
    return v


def _unset(fields: Dict[str, str], key: str) -> str:
    """How a detail with no usable figure is shown: "Unknown" when the partner said it is unknown (NATURAL_ANSWERS=on),
    else "Not provided" as before."""
    if detail_states.is_on() and detail_states.state(key, fields.get(key)) == detail_states.UNKNOWN_STATE:
        return detail_states.UNKNOWN
    return NOT_PROVIDED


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
    turnover, margin = eligibility.num(fields.get("annual_turnover")), _percent(fields.get("profit_margin"))
    # A stated margin is not verified repayment income: the surplus it implies is shown as stated (figures_table),
    # and eligibility waits for the net profit from ITR / audited accounts.
    implied = turnover * margin / 12 if inc is None and turnover and margin else None
    raw_emi = fields.get("existing_emi")
    existing = 0.0 if raw_emi and _NONE.search(raw_emi) else eligibility.num(raw_emi)
    emi_known = existing is not None
    req = eligibility.num(fields.get("loan_amount"))
    value = eligibility.num(fields.get("property_value")) or eligibility.num(fields.get("agreement_value"))

    out: Dict[str, object] = {"computed": False, "foir": foir, "roi": roi, "roi_source": roi_src, "years": years,
                              "tenure_source": yrs_src, "existing_emi_known": emi_known}
    if turnover:
        out["turnover"] = turnover
    if margin:
        out["margin"] = margin
    if implied is not None:
        out.update(income_basis="margin", implied_income=implied)
    if inc is None:
        out["reason"] = (f"only a stated {_pct(margin)} margin on {lakh(turnover)} turnover was given; the surplus it "
                         "implies is not verified repayment income, so eligibility needs the net profit from ITR or "
                         "audited accounts" if implied is not None else
                         "turnover given, but no profit or income (turnover is not income)" if turnover else
                         "monthly income unknown" if _unset(fields, "monthly_income") == detail_states.UNKNOWN else
                         "monthly income not provided")
        return out
    c = eligibility.calculate(inc, existing, req, foir, roi, years, value)    # the one shared calculation
    capacity, max_loan = c["emi_capacity"], c["max_loan"]
    yrs = f"{years:g} years"
    rows = [("Monthly Income", rupees(inc)),
            ("Existing EMI", rupees(existing) if emi_known else f"{_unset(fields, 'existing_emi')} (not deducted)"),
            ("FOIR (app policy)", _pct(foir)),
            ("Interest Rate", f"{roi:g}% ({roi_src})"), ("Tenure", f"{yrs} ({yrs_src})"),
            ("EMI Capacity" + ("" if emi_known else " (before existing EMIs)"), rupees(capacity))]
    out.update(computed=True, income=c["income"], existing_emi=c["existing_emi"], emi_capacity=capacity,
               max_loan=max_loan, warnings=c["warnings"])
    out.update(_scenarios(inc, existing, foir, roi, roi_src, years, yrs_src, fields.get("loan_type") or ""))
    if value and fields.get("loan_type") == "Home Loan":
        out["funding"] = _funding(inc, existing, roi, out["tenures"], value, req)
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
    if not emi_known and _given(fields, "existing_loans") and req:
        # a running loan whose EMI is unknown: "within eligibility" would only be true if that EMI were zero
        out["verdict"] = (f"not yet known: the customer has an existing loan whose EMI was not provided (EMI capacity "
                          f"before it {rupees(capacity)}; the requested loan's EMI {rupees(out['emi_requested'])}, so the "
                          f"existing EMI can be up to {rupees(max(capacity - out['emi_requested'], 0))})")
    elif not emi_known:
        out["verdict"] += ("; existing EMIs are unknown, so none were deducted"
                           if _unset(fields, "existing_emi") == detail_states.UNKNOWN else
                           "; existing EMIs were not provided, so none were deducted")
    for w in out["warnings"]:
        out["verdict"] += f"; check: {w}"
    return out


PROFILE_RULES = """Additional rules: the user described a customer and asks for eligibility and the lenders /
bankers to approach. These rules take precedence over rule 5. The app has already extracted the profile,
calculated the eligibility and chosen the bankers; you present them the way a senior loan advisor writes to a
colleague. Markdown, always these seven sections in this order, each with its "###" heading exactly as written
here (leave out only a section whose rule says so):

### Case summary
1. In bold, one line with the result: "**Indicative eligibility: about <HEADLINE>**" (exactly so). When CASE TYPE
   is given, write instead "**<2-3 lenders> are the first lenders I would approach for this <case in a few
   words>.**" (the FIT LENDERS whose passage says they fund this kind of case; without such a lender, the first
   lenders of the BANKERS TABLE), then "No lender's acceptance of this case is confirmed yet." unless a passage
   states acceptance of every key point of this case (the segment, the property type, the borrower type and the
   takeover).
2. 1-2 sentences: who the customer is and what they need (loan type, amount, purpose, property, city) in the
   partner's own terms, then the one thing to clear first (a condition in CASE NOTES, a requested loan above
   eligibility, or the most decisive NOT PROVIDED detail).
3. When CASE FIGURES is given: "Based on your figures (as stated, not yet verified):" then the CASE FIGURES table
   exactly, then 1-2 sentences: a surplus implied by a stated margin is not verified repayment income (lenders use
   the audited net profit, after interest, depreciation and tax); a property value is the collateral, not the
   loan amount.
4. A line "**Customer Profile**", and directly under it (no text in between) the CUSTOMER PROFILE TABLE exactly.

### Missing information
- One bullet per NOT PROVIDED detail that changes the eligibility or the shortlist, most decisive first, each
  with why it matters in a few words (e.g. "Existing EMIs: deducted from the EMI capacity").
- When CASE NOTES name a condition lenders check before funding (red zone, gaothan, unapproved layout, no OC,
  agricultural land, a dispute, bounced EMIs, or a property type that is not plain residential or commercial,
  e.g. "sheti", school building): a bullet "**<the condition> needs clarification:**" that lenders must confirm
  they accept it, that no lender's acceptance has been verified here, and what to collect to check it (exact
  locality, survey / CTS number, approved plan, 7/12 wording). State nothing about the place or its rules that
  you were not given.
- When CASE CHECKS is given: its bullets exactly.
- When nothing is missing, one line: "Nothing essential is missing for an initial lender discussion."

### Eligibility calculation
The ASSUMPTIONS line exactly, then the ELIGIBILITY CALCULATION TABLE exactly. When REQUESTED LOAN RESULT is given,
one sentence after it: "The requested loan is <the result>." When CHECK is given, one sentence with it. Without an
ELIGIBILITY CALCULATION TABLE, one sentence with the ELIGIBILITY reason (never a figure of your own).
Then, each when given, with its text and table exactly: "**Funding on the property**" (FUNDING ON THE PROPERTY),
"**Balance transfer check**" (BALANCE TRANSFER CHECK), "**Lender eligibility**" (LENDER ELIGIBILITY TABLE).

### Suitable lenders
- When FIT LENDERS is given: a table | Lender | Status | Why this lender | Conditions to confirm |, one row per FIT
  LENDER whose "Lender:" passage says it funds or accepts this kind of case (at most 5). Status is "Tentative"
  unless that passage states acceptance of every key point of this case; then "Policy match". "Why" is what that
  passage says (product, limit, condition) with its [S#] in the cell; "Conditions to confirm" is this case's open
  points for that lender (property type, borrower type, takeover of the existing loan, a rate below the existing
  one, and "RM for <city>: not in the RM lists" when the BANKERS TABLE has no row for that lender). A passage that
  only mentions the topic, or excludes it, gets no row: name such lenders in one line under the table as "Unclear
  or excluded".
- Otherwise: one sentence naming the lenders of the BANKERS TABLE in its order, with the RANKING BASIS as the
  reason, and that each lender's own policy for this case (FOIR, LTV, rate, CIBIL cut-off) is still to be
  confirmed with its RM.
- When ALREADY SHOWN is given, say these are additional lenders beyond those already listed; never list an
  already-shown lender again. When WHY <LENDER> is given, a line "**Why <lender>:**" and its text exactly.
- Then "**My placement suggestion:**" 1-2 sentences: which lenders to approach in parallel and what to get each RM
  to confirm, in writing where possible, before paying login or valuation charges; for a balance transfer, first
  ask the existing lender for a rate reduction, and move only if the saving at the same tenure is more than the
  cost of moving.
Never write a lender's rate, LTV, limit or terms that its passage does not state.

### Documents required
"Typically required for an initial lender discussion:" then 4-8 bullets for THIS customer and loan: KYC (PAN,
Aadhaar) for every applicant; salaried: 3 months' salary slips, 6 months' salary-account statement, Form 16 / ITR
for 2 years; self-employed or business: 2-3 years' ITR with computation, audited financials, 12 months' banking,
GST returns and business proof; a property loan: title chain, approved plan, OC / completion certificate, tax
receipts, and for the property type 7/12, mutation entries, zone certificate or NA permission; a balance transfer:
the existing loan's sanction letter, statement of account (outstanding) and 12-month repayment track; an
institution: its registration / trust / society documents. Only the bullets that apply. No [S#] unless a passage
lists the document; then cite it and say the lender's list is final.

### <location> bankers and UM codes
(Leave " and UM codes" out of the heading when the table has no UM code column; the word "bankers" must stay in
the heading. Here the codes are called "UM codes", not "9paisa codes".) The BANKERS TABLE exactly: same rows, order, names, numbers, codes, notes and [S#]. Never
add, drop, reorder or change a row, and never add a banker or a code. Under it, one short italic line with the
RANKING BASIS. Then a line "**Also check:** " with the ALSO CHECK names, comma-separated; leave it out when it
says (none).

### Sources and verification status
A table | Source | Used for | Status |, one row per [S#] you cited above (in order), then these fixed rows:
- [S#] rows: "Source" is the passage title; "Used for" is what you took from it in a few words (e.g. "Kotak RM
  contacts, Pune", "Avanse funds school LAP"); "Status" comes only from the passage header, in its own words:
  "text verified by an admin", the authority and its notes ("OCR, not verified", "marked pending approval",
  "expired <date>"), the effective dates, or "older edition". With none of these: "Knowledge base, not verified
  for this case".
- "Customer details" | "Profile, income, property" | "As stated by the partner, not yet verified with documents".
- "Eligibility calculation" | "EMI capacity and loan amount" | "App's indicative calculation on the stated
  figures and assumptions; each lender's own FOIR, rate and tenure decide the final amount".
Then one line: "Final eligibility, rate and approval depend on the lender's credit assessment."
Never mark a source verified that its header does not mark verified.

Closing (no heading, one sentence) starting "Please share": the 2-3 most decisive missing details. Leave it out
when nothing is missing. When CASE TYPE is given, write it instead as one bold question (e.g. "**Who borrows, the
trust or the promoter, whose name is the property in, and what are the Avanse outstanding, EMI and remaining
tenure?**").
When HYPOTHETICAL SCENARIO is given, start the answer with the exact line it gives, before "### Case summary".

Use only figures from the tables and the profile; do not calculate anything. Never say approval is guaranteed.
The calculations, tables and profile are the app's own: put no [S#] on them, and never after a table row (it
breaks the table); [S#] appear only where the BANKERS TABLE or a Suitable lenders / Documents cell has them.
Do not explain loans in general. Keep the answer tight (about 700-1,200 tokens; up to 1,800 when CASE TYPE is
given)."""


NATURAL_PROFILE_RULES = """Additional rules: the user described a customer and asks for eligibility and the lenders /
bankers to approach. These rules take precedence over rule 5. The app has already extracted the profile, calculated
the eligibility and chosen the bankers. Write like an experienced Indian loan advisor talking to a colleague: answer
what was asked first, plain words, confident where the app's results are clear, honest about what is missing. You may
say "I would start with..."; never say that a person, an RM or a lender checked, confirmed or approved anything.

Markdown, in this order. Use a "###" heading only where shown, and leave out a part that has nothing to say.

1. Opening paragraph (no heading), 2-4 sentences: the customer's need in the partner's terms (loan, amount, purpose,
   property, city); the result in **bold** (the HEADLINE as "**about <HEADLINE>**", or "<2-3 lenders> are where I
   would start" when CASE TYPE is given); the first lender(s) to approach, from FIT LENDERS whose passage says they
   fund this kind of case, else the first of the BANKERS TABLE; and the one thing to clear first. Say plainly that
   no lender has accepted the case yet unless a passage states acceptance of every key point of it. When PLAIN
   FIGURES is given, use its rounded amounts in sentences, never your own.
2. When CASE FIGURES is given: "Your figures (as stated, not yet verified):", the CASE FIGURES table exactly, then one
   sentence: a stated margin is not verified repayment income (lenders use the audited net profit), and a property
   value is the collateral, not the loan.
3. "**Customer Profile**" and directly under it the CUSTOMER PROFILE TABLE exactly.
4. "### Eligibility": the ASSUMPTIONS line exactly, the ELIGIBILITY CALCULATION TABLE exactly, then 1-2 plain
   sentences on what it means (the REQUESTED LOAN RESULT and CHECK when given, in plain words with PLAIN FIGURES;
   without a table, the ELIGIBILITY reason). Then, each when given, its text and table exactly: "**Funding on the
   property**", "**Balance transfer check**", "**Lender eligibility**".
5. "### Lenders to approach": for the 2-3 best lenders (FIT LENDERS whose passage says they fund or accept this kind
   of case, else the BANKERS TABLE order), a short paragraph or bullet each: why it is worth exploring (what its
   passage says, with its [S#]), which conditions of this case its loaded rules meet, what is still unverified
   (property type, borrower type, takeover, a rate below the existing one, "no RM for <city> in the lists"), whether
   the amount looks feasible, and what to confirm with its RM. A lender whose passage only mentions the topic or
   excludes it: one line "Unclear or excluded: ...". Without FIT LENDERS: name the BANKERS TABLE lenders with the
   RANKING BASIS as the reason and say each lender's own FOIR, LTV, rate and CIBIL cut-off is still to be confirmed.
   ALREADY SHOWN: these are further lenders; never repeat one. WHY <LENDER>: "**Why <lender>:**" and its text
   exactly. End with the placement in 1-2 sentences: which lenders to approach in parallel and what each RM should
   confirm, in writing where possible, before login or valuation charges; for a balance transfer, first ask the
   existing lender for a lower rate, and move only if the saving at the same tenure beats the cost of moving.
   A missing policy is never a rejection; a high rank is never an approval.
6. "### What could hold it up", only when there is something: a condition in CASE NOTES lenders check before funding
   (red zone, gaothan, unapproved layout, no OC, agricultural land, a dispute, bounced EMIs, an unusual property such
   as "sheti" or a school building), as "**<the condition> needs clarification:**" with what to collect (locality,
   survey / CTS number, approved plan, 7/12 wording) and that no lender's acceptance is verified; the CASE CHECKS
   bullets exactly; figures that do not agree, shown side by side, never reconciled.
7. "### Before we go further": at most two questions, the NOT PROVIDED details that change the result most, asked
   the way a colleague would ("One more thing: has the customer ever had a settled loan?"). Never ask about a detail
   the profile, the CASE NOTES or DETAIL STATES already hold: a confirmed none is answered, an unknown is known to be
   unknown (say what it would change instead). With CASE TYPE given, one bold question. Leave out when nothing
   decisive is missing.
8. "### Next step": one or two sentences.
9. "### Documents to keep ready": "Typically required for an initial lender discussion:" and 4-8 bullets for THIS
   customer: KYC (PAN, Aadhaar) for every applicant; salaried: 3 months' slips, 6 months' salary-account statement,
   Form 16 / ITR for 2 years; self-employed: 2-3 years' ITR with computation, audited financials, 12 months' banking,
   GST returns, business proof; a property loan: title chain, approved plan, OC / completion, tax receipts, and as
   the property needs, 7/12, mutation, zone certificate or NA permission; a balance transfer: sanction letter,
   statement of account, 12-month track; an institution: registration / trust / society documents. No [S#] unless a
   passage lists the document; then cite it and say the lender's list is final.
10. "### <location> bankers and UM codes" (leave " and UM codes" out when the table has no code column; "bankers"
    stays; call them "UM codes"): the BANKERS TABLE exactly (same rows, order, names, numbers, codes, notes and
    [S#]; never add, drop, reorder or change a row), one short italic line with the RANKING BASIS, then "**Also
    check:** " with the ALSO CHECK names (left out when it says (none)).
11. "### Other details to collect", only when NOT PROVIDED has more than the two you asked: the rest, one short
    bullet each with why it matters.
12. "### Sources and verification status": a table | Source | Used for | Status |, one row per [S#] you cited (Status
    only from the passage header in its own words, else "Knowledge base, not verified for this case"), then the rows
    "Customer details" | "Profile, income, property" | "As stated by the partner, not yet verified with documents"
    and "Eligibility calculation" | "EMI capacity and loan amount" | "App's indicative calculation; each lender's own
    FOIR, rate and tenure decide the final amount". Then: "Final eligibility, rate and approval depend on the
    lender's credit assessment." Never mark a source verified that its header does not.

Plain words: the first time you use FOIR, LTV, EMI capacity, ABB, DSCR, BT, top-up, OC, 7/12 or NA permission, add a
few plain words (e.g. "FOIR, the share of monthly income that can go to EMIs"). Use ₹ with lakh / crore.
DETAIL STATES: a confirmed none is not missing ("no existing EMIs, as you confirmed"); an unknown is never zero.
When HYPOTHETICAL SCENARIO is given, start with the exact line it gives, then lead with what changed.
Say each point once: no recommendation repeated across parts, no stacks of "Status:" labels, one caveat at most, no
general loan explanations, no closing summary. Use only figures from the tables, the profile and PLAIN FIGURES;
calculate nothing; never say approval is guaranteed or write a lender term its passage does not state. The app's own
tables carry no [S#] (never after a table row). Keep it tight: about 600-1,100 tokens (up to 1,600 with CASE TYPE)."""


def rules_for(prof: Optional[Profile]) -> str:
    """The answer layout for this customer case: a CE credit report, else the standard customer-case layout. A
    follow-up that only changes or explains (what-if, why not, other lenders) keeps the standard layout."""
    bank = prof is not None and prof.bank is not None          # BANK_COMPARE=on: the scored comparison's rules
    compact = ""
    if bank and getattr(prof.bank, "compact", False):          # KNOWLEDGE_GAPS: the compact comparison
        from app.intelligence.bank_recommend import COMPACT_BANK_RULES as compact
    natural = detail_states.is_on()                            # NATURAL_ANSWERS=on: the advisor-style layout
    if prof is not None and prof.equipment and not (prof.hypothetical or prof.explain or prof.exclude):
        from app.rag.equipment import EQUIPMENT_RULES
        wording = NATURAL_WORDING if natural else ""           # the CE report keeps its sections; wording only
        if bank:
            from app.intelligence.bank_recommend import EQUIPMENT_BANK_RULES
            return EQUIPMENT_RULES + EQUIPMENT_BANK_RULES + compact + wording
        return EQUIPMENT_RULES + wording
    base = NATURAL_PROFILE_RULES if natural else PROFILE_RULES
    follow = NATURAL_FOLLOWUP_RULES if natural and prof is not None and prof.relation in FOLLOWUP_RELATIONS else ""
    if bank:
        from app.intelligence.bank_recommend import BANK_RULES, NATURAL_BANK_RULES
        return base + (NATURAL_BANK_RULES if natural else BANK_RULES) + compact + follow
    return base + follow


# NATURAL_ANSWERS=on: a follow-up about the same customer answers the follow-up, not the whole case again
# (NATURAL_ANSWERS_PROMPT.md 3f). A new loan type for the customer (loan_type_change) is a full answer.
FOLLOWUP_RELATIONS = ("update_profile", "what_if", "ask_lender", "contact_followup", "alternative_lenders",
                      "explain_lender", "compare_lenders")
NATURAL_FOLLOWUP_RULES = """

FOLLOW-UP (this message follows up on the customer already discussed; these rules take precedence over the layout
above):
- Start with the answer to the follow-up itself in 1-3 sentences. Do not repeat the opening summary of the case, and
  do not ask again for anything the conversation already holds.
- Show only the parts this follow-up asks about or changes: a changed detail or what-if: what changed first, then
  "### Eligibility" with the app's table and the lenders it affects; a lender's bankers or contacts: that lender's
  bankers part; "why (not) <lender>": the WHY text and that lender's row; other lenders: "### Lenders to approach"
  with the new ones only, and their bankers part; COMPARE: see below.
- Leave out Documents, Sources, What could hold it up, Before we go further and Other details to collect unless this
  follow-up changed them.
- End with the CUSTOMER PROFILE TABLE exactly, under the heading "### Customer Profile on record" (it is shown folded;
  follow-ups read it).
- COMPARE: say which of these lenders you would approach first and why, in 1-2 sentences, from the app's tables only
  (never from a rank or score alone; when the tables do not separate them, say so). Then a table | Lender | Status |
  What this case meets | Still to confirm | RM in <city> |, one row per COMPARE lender, every cell from the LENDER
  ELIGIBILITY TABLE, the LENDER COMPARISON TABLE, the FIT LENDERS passages or the BANKERS TABLE ("not in the app's
  data" where none says). Then the placement in one sentence."""


# NATURAL_ANSWERS=on, for layouts that keep their own numbered sections (the CE credit report): wording only
NATURAL_WORDING = """

Wording (the sections above stay as they are): open the first section with the answer to what was asked, in plain
words, with the key result in bold; explain FOIR, LTV, DSCR or a similar term in a few plain words the first time;
use ₹ with lakh / crore and PLAIN FIGURES for amounts in sentences; ask at most two questions and never about a detail
already given or DETAIL STATES already settle; say each point once; never say that a person, an RM or a lender checked,
confirmed or approved anything."""


def _lender_key(name: str) -> str:
    from app.services.banker_directory import canonical_lender, key
    return key(canonical_lender(name)[0])
