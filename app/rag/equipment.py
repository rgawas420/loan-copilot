"""Construction equipment (CE) customer cases in New Chat: "JCB backhoe loader, refinance, 90% of valuation, mfg
2019, 3 tippers + 1 excavator, vintage 12 yrs, ITR 34 lac, obligations 1,68,000, CIBIL 735 ..." answered as a credit
report (EQUIPMENT_RULES), the way the partner's reference answer was laid out (2026-11-12):

  Case summary -> 1. Customer credit assessment -> 2. Financial eligibility (FOIR, EMI headroom, LTV, machine age,
  DSCR proxy) -> 3. Suitable lenders -> 4. Documents -> 5. Bankers, UM codes and payout -> 6. Expected TAT ->
  7. Credit recommendation -> 8. Details needed to finalise.

The app builds every table and figure here; the model only arranges them and writes the verdict lines. Nothing
missing is assumed: no valuation means no loan amount (LTV is shown per ₹10 lakh of valuation instead), and an
obligations figure is read as monthly EMIs (said so in the assumptions). FOIR ceilings, rate and tenure are labelled
as the app's illustrations, never as a lender's policy; lender figures come from lender_params (pending
verification unless an admin approved them)."""
import re
from datetime import date
from typing import Dict, List, Optional, Tuple

from app.rag import eligibility
from app.rag.rules import rupees

CE = "Construction Equipment"
FOIR_CEILINGS = (0.60, 0.65, 0.70, 0.75)        # illustrative ceilings for the EMI-headroom table
LTV_STEPS = (0.70, 0.80)                        # shown beside the requested share
AGE_TENURES = (3, 4, 5)                         # years: the machine's age at the end of each
EXAMPLE_VALUATIONS = (10e5, 20e5, 30e5)         # LTV per valuation when none was given (examples only)
# Planning estimates, not a lender's commitment (EDIT THESE)
TAT_STAGES = [("Documents and loan-track verification", "1-2 working days"),
              ("Machine inspection and valuation", "2-4 working days"),
              ("Credit appraisal and sanction", "2-5 working days"),
              ("Foreclosure / NOC of the existing loan and disbursement", "2-5 working days"),
              ("Total indicative TAT", "7-16 working days")]

# The asset words that make a loan a CE loan (a tipper / truck is a commercial vehicle, not CE).
_ASSET = re.compile(r"(?i)\b(construction equipment|backhoe|jcb|excavator|poclain|hydra crane|crane|wheel loader|"
                    r"skid steer|motor grader|grader|road roller|soil compactor|bulldozer|dozer|transit mixer|"
                    r"batching plant|paver|earth ?mover)\b")
_LOAN_LINE = re.compile(r"(?i)\bloan\s*type\s*[:\-]\s*([^\n]+)")
_REFINANCE = re.compile(r"(?i)\b(re-?financ\w*|refi|loan against (?:the )?(?:machine|equipment|jcb)|top[- ]?up|"
                        r"bal(?:ance)?\.? ?transfer|bt)\b")


def applies(loan_type: str, question: str) -> bool:
    """A construction-equipment case: the loan type says so, or (no loan type / machinery) the message names a CE
    asset in its loan line or make / model."""
    if loan_type == CE:
        return True
    if loan_type not in ("", None, "Machinery Loan"):
        return False
    q = question or ""
    m = _LOAN_LINE.search(q)
    if m and _ASSET.search(m.group(1)):
        return True
    mm = re.search(r"(?i)\b(?:make|model)\b[^:\n]{0,20}[:\-]\s*([^\n]+)", q)
    return bool(mm and _ASSET.search(mm.group(1)))


# ------------------------------------------------------------------ reading the message
# "label: value" lines of an intake-style message -> profile fields (only when the extraction left them empty)
_LABELLED = [
    ("asset_make_model", r"make\s*(?:and|&|/)?\s*model|model|machine|equipment|asset"),
    ("manufacture_year", r"mfg\.?\s*(?:date|year)?|manufactur\w*\s*(?:date|year)?|model year|year of (?:mfg|manufacture)"),
    ("asset_valuation", r"(?:current |machine |jcb )?valuation|market value|idv"),
    ("funding_required", r"funding\s*(?:required|requested|needed)?|ltv required|loan required"),
    ("existing_fleet", r"(?:existing )?fleet(?: vehicles| details)?"),
    ("business_vintage", r"business vintage|vintage"),
    ("vintage_proofs", r"(?:business )?vintage proofs?"),
    ("last_loan_date", r"last (?:commercial vehicle|cv|ce|equipment)? ?loan(?: date)?"),
    ("property_ownership_proof", r"property ownership proof|ownership proof"),
    ("own_property", r"own (?:property|house|home)[^:\n]{0,50}"),
    ("work_order", r"(?:any )?work order(?:/agreement)?|contracts?|agreement"),
    ("credit_history", r"cibil issues?|credit issues?|bureau issues?"),
    ("loan_purpose", r"purpose"),
    ("business_details", r"business type|nature of business"),
    ("annual_income", r"itr income|annual income|net profit"),
    ("annual_turnover", r"turn ?over"),
    ("existing_emi", r"(?:current|existing) (?:obligations?|emis?)|obligations?"),
    ("cibil", r"cibil(?: score)?|credit score"),
]
_LINE = re.compile(r"^\s*[-•*]?\s*([^:\n]{2,60}?)\s*[:\-–]\s*(.+?)\s*$")


def read_labelled(question: str) -> Dict[str, str]:
    """The intake lines of the message ("mfg date: 2019") as profile fields. A line asking a question is skipped."""
    out: Dict[str, str] = {}
    for line in (question or "").splitlines():
        m = _LINE.match(line)
        if not m or "?" in line:
            continue
        label, value = m.group(1).strip().lower(), m.group(2).strip()
        for key, pat in _LABELLED:
            if key not in out and re.fullmatch(rf"(?:{pat})", label):
                out[key] = value
                break
    return out


def fill(question: str, fields: Dict[str, str]) -> None:
    """Fill the CE fields the extraction left empty from the message's labelled lines, and the loan type."""
    for k, v in read_labelled(question).items():
        if not fields.get(k):
            fields[k] = v
    fields["loan_type"] = CE
    if not fields.get("employment") and (fields.get("business_details") or fields.get("business_vintage")):
        fields["employment"] = "Self-employed (business)"
    if fields.get("property_value") and not fields.get("asset_valuation"):
        fields["asset_valuation"] = fields.pop("property_value")     # a machine's value, not a property's


def _year(s: Optional[str]) -> Optional[int]:
    m = re.search(r"\b(19[89]\d|20\d\d)\b", s or "")
    return int(m.group(1)) if m else None


def _share(s: Optional[str]) -> Optional[float]:
    m = re.search(r"(\d+(?:\.\d+)?)\s*%", s or "")
    v = float(m.group(1)) / 100 if m else None
    return v if v and 0 < v <= 1.5 else None


def _date(s: Optional[str]) -> Optional[date]:
    m = re.search(r"\b(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})\b", s or "")      # Indian order: day-month-year
    if not m:
        return None
    try:
        return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    except ValueError:
        return None


def _years_of(s: Optional[str]) -> Optional[float]:
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:\+\s*)?(?:yrs?|years?)", s or "", re.I)
    return float(m.group(1)) if m else None


def _pct(x: float) -> str:
    return f"{x * 100:.2f}".rstrip("0").rstrip(".") + "%"


def lakh(v: float) -> str:
    if v >= 1e7:
        return f"₹{v / 1e7:.2f} crore"
    return f"₹{v / 1e5:.2f} lakh" if v >= 1e5 else rupees(v)


def _yes(s: Optional[str]) -> bool:
    return bool(re.match(r"(?i)\s*(yes|y|haan|ha|owned|own)\b", s or ""))


# ------------------------------------------------------------------ the case
class Case:
    """A CE case's figures, from the profile fields; every number the answer shows is computed here."""

    def __init__(self, fields: Dict[str, str], question: str = "", today: Optional[date] = None):
        f = self.fields = fields
        self.question, self.today = question, today or date.today()
        a = eligibility.ASSUMPTIONS[CE]
        rate = re.search(r"(\d+(?:\.\d+)?)", f.get("interest_rate") or "")
        self.roi, self.roi_src = ((float(rate.group(1)), "customer") if rate and 1 <= float(rate.group(1)) <= 30
                                  else (a["roi"], "app assumption"))
        ten = _years_of(f.get("tenure")) or (eligibility.num(f.get("tenure")) / 12 if re.search(
            r"(?i)month", f.get("tenure") or "") and eligibility.num(f.get("tenure")) else None)
        self.years, self.years_src = (ten, "customer") if ten and 1 <= ten <= 10 else (a["years"], "app assumption")
        inc = eligibility._to_monthly(f.get("monthly_income"), "monthly")
        if inc is None and eligibility.num(f.get("annual_income")) is not None:
            inc = eligibility.num(f.get("annual_income")) / 12
        self.income = inc
        raw = f.get("existing_emi")
        self.emi = 0.0 if raw and re.match(r"(?i)\s*(nil|none|no|zero|0)\b", raw) else eligibility.num(raw)
        self.turnover = eligibility.num(f.get("annual_turnover"))
        self.cibil = eligibility.num(f.get("cibil"))
        self.vintage = _years_of(f.get("business_vintage"))
        self.mfg = _year(f.get("manufacture_year"))
        self.valuation = eligibility.num(f.get("asset_valuation"))
        self.share = _share(f.get("funding_required"))
        self.requested = eligibility.num(f.get("loan_amount"))
        if not self.requested and self.valuation and self.share:
            self.requested = self.valuation * self.share
        self.outstanding = eligibility.num(f.get("existing_outstanding"))
        self.last_loan = _date(f.get("last_loan_date"))
        self.refinance = bool(_REFINANCE.search(" ".join([f.get("loan_purpose") or "", question])))

    # ---- the asset
    @property
    def asset(self) -> str:
        return self.fields.get("asset_make_model") or "the machine"

    @property
    def age(self) -> Optional[int]:
        return self.today.year - self.mfg if self.mfg else None

    @property
    def foir(self) -> Optional[float]:
        return self.emi / self.income if self.income and self.emi is not None else None

    # ---- 1. credit assessment
    def assessment(self) -> str:
        f, rows = self.fields, []
        if f.get("business_vintage"):
            v = self.vintage
            rows.append(("Business vintage", f["business_vintage"],
                         "Strong" if v and v >= 5 else "Adequate" if v and v >= 3 else
                         "Short: check each lender's minimum" if v else "As stated"))
        if self.turnover:
            note = "Positive"
            if self.income:
                note = f"ITR income is {_pct(self.income * 12 / self.turnover)} of turnover: lender checks it in the P&L"
            rows.append(("Annual turnover", lakh(self.turnover), note))
        if self.income:
            if f.get("annual_income"):
                rows.append(("Annual ITR income", lakh(self.income * 12), "Positive"))
            rows.append(("Monthly assessed income", rupees(self.income), "Subject to ITR verification"))
        if self.emi is not None:
            fo = self.foir
            rows.append(("Existing monthly EMIs", rupees(self.emi),
                         "None" if not self.emi else
                         "High obligations" if fo and fo > 0.55 else "Moderate" if fo and fo > 0.40 else "Comfortable"))
        if self.cibil:
            c = self.cibil
            rows.append(("CIBIL", f"{c:g}", "Good" if c >= 750 else "Generally acceptable" if c >= 700 else
                         "Weak: fewer lenders" if c >= 650 else "High risk: most lenders decline"))
        if f.get("credit_history"):
            rows.append(("Repayment issues", f["credit_history"],
                         "Positive" if re.match(r"(?i)\s*(no|nil|none|clean)", f["credit_history"]) else "Check"))
        if f.get("existing_fleet"):
            rows.append(("Existing fleet", f["existing_fleet"], "Experienced operator"))
        if self.mfg:
            rows.append(("Machine manufacture year", str(self.mfg), f"About {self.age} years old"))
        if f.get("own_property"):
            rows.append(("Own property at current location", f["own_property"],
                         "Supporting strength" if _yes(f["own_property"]) else "No owned property: check lender norms"))
        if f.get("property_ownership_proof"):
            weak = re.search(r"(?i)electric|light bill|bill", f["property_ownership_proof"])
            rows.append(("Ownership proof", f["property_ownership_proof"],
                         "An electricity bill proves address, not ownership: get the sale deed / index II / property "
                         "tax receipt" if weak else "As stated"))
        if f.get("vintage_proofs"):
            rows.append(("Vintage proofs", f["vintage_proofs"], "Available"))
        if f.get("work_order"):
            own = re.search(r"(?i)\bown\b|self|no\b", f["work_order"])
            rows.append(("Work order / agreement", f["work_order"],
                         "No third-party contract: show site work / hire income in banking" if own else "Supporting"))
        if self.last_loan:
            months = (self.today.year - self.last_loan.year) * 12 + self.today.month - self.last_loan.month
            rows.append(("Last CV / CE loan", self.last_loan.strftime("%d-%m-%Y"),
                         "Date is in the future: check it" if months < 0 else
                         f"Recent ({months} months ago): confirm its EMI is in the obligations and on the bureau"
                         if months < 6 else f"{months} months ago"))
        if not rows:
            return ""
        return "\n".join(["| Parameter | Details | Assessment |", "|---|---|---|"] +
                         [f"| {a} | {_cell(b)} | {c} |" for a, b, c in rows])

    # ---- 2. financial eligibility
    def assumptions(self) -> str:
        return (f"Assumptions: monthly income = annual ITR income ÷ 12; the obligations figure is the existing EMIs a "
                f"month; {self.roi:g}% interest ({self.roi_src}), {self.years:g} years ({self.years_src}); the EMI "
                "limits below are illustrations, not a lender's FOIR policy.")

    def foir_line(self) -> str:
        if self.foir is None:
            return ""
        return f"Current FOIR: **{_pct(self.foir)}** ({rupees(self.emi)} ÷ {rupees(self.income)} × 100)"

    def headroom(self) -> Tuple[str, List[float]]:
        """| EMI limit | Total EMI capacity | Additional EMI | Loan at <rate>, <years> |, and the loans."""
        if not self.income or self.emi is None:
            return "", []
        rows = ["| EMI limit (FOIR) | Total EMI capacity | Additional EMI | Loan eligibility "
                f"({self.roi:g}%, {self.years:g} years) |", "|---|---:|---:|---:|"]
        loans = []
        for c in FOIR_CEILINGS:
            cap = self.income * c
            add = max(cap - self.emi, 0)
            loan = eligibility.emi_to_principal(add, self.roi, self.years) if add else 0
            loans.append(loan)
            rows.append(f"| {_pct(c)} | {rupees(cap)} | {rupees(add)} | {lakh(loan) if loan else 'Nil'} |")
        return "\n".join(rows), loans

    def replacement(self) -> str:
        """A refinance that closes the machine's own loan frees its EMI: what is known about it."""
        if not self.refinance:
            return ""
        asset_emi = eligibility.num(self.fields.get("asset_emi"))
        if asset_emi and self.income and self.emi is not None and asset_emi <= self.emi:
            left = self.emi - asset_emi
            return (f"If the machine's own EMI of {rupees(asset_emi)} is in the obligations and the refinance closes "
                    f"that loan, obligations fall to {rupees(left)} (FOIR {_pct(left / self.income)}) before the new "
                    "EMI. The table above does not assume this.")
        return ("Refinance: if the machine's existing loan is part of the obligations and is closed by this refinance, "
                "its EMI drops out and eligibility rises. The table above does not assume any EMI replacement; it "
                "needs that loan's EMI and outstanding.")

    def ltv(self) -> str:
        share = self.share
        steps = sorted(set(LTV_STEPS + ((share,) if share else ())))
        head = "| Valuation | " + " | ".join(f"{_pct(s)} LTV" + (" (requested)" if s == share else "")
                                             for s in steps) + " |"
        rows = [head, "|---|" + "---:|" * len(steps)]
        if self.valuation:
            rows.append(f"| {lakh(self.valuation)} | " + " | ".join(lakh(self.valuation * s) for s in steps) + " |")
            text = f"Loan = LTV × the machine's current valuation ({lakh(self.valuation)})."
            if self.requested and self.income and self.emi is not None:
                new = eligibility.emi(self.requested, self.roi, self.years)
                text += (f" EMI on {lakh(self.requested)}: {rupees(new)} a month; total FOIR with it "
                         f"{_pct((self.emi + new) / self.income)} (before any EMI replacement).")
            if self.outstanding and self.requested:
                text += f" Cash-out after closing the {lakh(self.outstanding)} outstanding: {lakh(max(self.requested - self.outstanding, 0))}."
            return text + "\n\n" + "\n".join(rows)
        for v in EXAMPLE_VALUATIONS:
            rows.append(f"| {lakh(v)} (example) | " + " | ".join(lakh(v * s) for s in steps) + " |")
        return ("Loan = LTV × the machine's current valuation. The valuation is not known yet: the rows are examples, "
                "not the machine's assessed value.\n\n" + "\n".join(rows))

    def age_table(self) -> str:
        if not self.mfg:
            return ""
        rows = ["| Tenure | Machine age at the end of the loan |", "|---|---:|"]
        rows += [f"| {t} years | {self.age + t} years |" for t in AGE_TENURES]
        return (f"{self.asset} ({self.mfg}) is about {self.age} years old. Lenders cap the machine's age at the end of "
                "the loan and fund a lower share of valuation for older machines; confirm each lender's limit.\n\n"
                + "\n".join(rows))

    def dscr(self) -> str:
        if not self.income or not self.emi:
            return ""
        annual, emis = self.income * 12, self.emi * 12
        text = (f"Income-to-EMI proxy on existing EMIs: {lakh(annual)} ÷ {lakh(emis)} = **{annual / emis:.2f}×**")
        if self.requested:
            new = eligibility.emi(self.requested, self.roi, self.years) * 12
            text += (f"; with the requested loan's EMI: {lakh(annual)} ÷ {lakh(emis + new)} = "
                     f"**{annual / (emis + new):.2f}×**")
        return (text + ". This is a proxy, not a formal DSCR: DSCR = (net profit + depreciation + interest) ÷ "
                "(principal + interest due in the year), from the P&L, with the existing machine loan's treatment "
                "decided.")

    # ---- 4. documents
    def documents(self) -> List[str]:
        f = self.fields
        out = [
            "PAN, Aadhaar, photographs and address proof of the applicant and every co-applicant",
            "Business proof: " + (f.get("vintage_proofs") or "Udyam, Shop Act / trade licence") +
            ", and constitution documents (partnership deed / company documents if not a proprietor)",
            "Last 2-3 years' ITR with computation, P&L and balance sheet",
            "Last 12 months' current-account statements (hire / site receipts visible)",
            "Statements and repayment track of all existing loans, with the fleet's loan schedules",
            f"RC, original purchase invoice and current insurance of {self.asset}",
            "Chassis / engine number, photographs and inspection report of the machine",
            "Independent current valuation report of the machine",
            "RC copies of the existing fleet",
            "GST returns, if registered",
        ]
        if self.refinance:
            out.insert(8, "Existing loan's foreclosure letter, NOC and hypothecation details (or proof the machine is "
                          "loan-free)")
        if f.get("own_property") and _yes(f["own_property"]):
            out.append("Property ownership document (sale deed / index II / property tax receipt) and a recent "
                       "electricity bill")
        if f.get("work_order"):
            out.append("Work orders / agreements, or proof of own-site activity")
        return out

    # ---- 8. what is still needed
    def missing(self, city: str) -> List[str]:
        out = []
        if not city:
            out.append("Machine's operating location (city / district): bankers are listed per city")
        if not self.valuation:
            out.append("Current valuation of the machine (₹)")
        if self.refinance and not self.outstanding:
            out.append("Outstanding on the machine's existing loan (₹), or that it is loan-free")
        if self.refinance and not self.fields.get("asset_emi"):
            out.append("Is the machine's current EMI included in the existing obligations? (Yes / No / loan-free)")
        if self.emi is None:
            out.append("Existing monthly EMIs (or 'none')")
        if not self.income:
            out.append("Annual ITR income / net profit")
        if not self.cibil:
            out.append("CIBIL score")
        if self.last_loan and 0 <= (self.today - self.last_loan).days < 183:
            out.append("The recent CV loan's EMI, and whether it is in the obligations figure")
        return out

    def verdict(self, city: str) -> str:
        pend = [m.split(" (")[0].split(":")[0].lower() for m in self.missing(city)[:3]]
        if not pend:
            return "Eligible for lender discussion on the stated figures"
        return "Conditional eligibility: " + ", ".join(pend) + " pending"


def _cell(s) -> str:
    return str(s).replace("|", "/").replace("\n", " ").strip()


# ------------------------------------------------------------------ lenders the app holds evidence for
def lender_evidence() -> str:
    """Lender parameter sets for CE / machinery (pending verification unless an admin approved them)."""
    from app.rag import lender_params
    rows = []
    for s in lender_params.all_sets():
        if s["product"] not in ("ce", "machinery") or s["status"] == lender_params.ILLUSTRATIVE:
            continue
        p = s.get("params") or {}
        ltv = f"{p['ltv'] * 100:g}%" if p.get("ltv") else "Not stated"
        ten = f"{p['max_tenure_months'] / 12:g} years" if p.get("max_tenure_months") else "Not stated"
        status = "Verified" if s["status"] == lender_params.VERIFIED else "Pending verification"
        rows.append(f"| {s['lender']} | {'CE' if s['product'] == 'ce' else 'Machinery'} | {ltv} | {ten} | "
                    f"{_cell(s.get('notes') or '')} | {status} |")
    if not rows:
        return ""
    return "\n".join(["| Lender | Product | Max LTV (stated) | Max tenure | Notes | Status |", "|---|---|---:|---:|---|---|"]
                     + rows)


def sections(prof, match=None) -> List[Tuple[str, str]]:
    """The app's sections for a CE customer case (the model copies them under EQUIPMENT_RULES)."""
    from app.rag import profile as profiles
    case = Case(prof.fields, prof.question)
    city, out = prof.city, []
    out.append(("CASE HEADER (found by the app)", "\n".join(x for x in [
        f"Verdict: {case.verdict(city)}",
        f"Asset: {case.asset}" + (f" ({case.mfg} model)" if case.mfg else ""),
        f"Purpose: {prof.fields.get('loan_purpose') or ('Refinance' if case.refinance else 'Purchase')}",
        f"Funding requested: {prof.fields.get('funding_required') or prof.fields.get('loan_amount') or 'Not stated'}",
        f"Business: {prof.fields.get('business_details') or 'Not stated'}",
    ])))
    if case.assessment():
        out.append(("CREDIT ASSESSMENT TABLE (built by the app; copy exactly)", case.assessment()))
    out.append(("ASSUMPTIONS (copy exactly)", case.assumptions()))
    if case.foir_line():
        out.append(("CURRENT FOIR (calculated by the app; copy exactly)", case.foir_line()))
    table, _ = case.headroom()
    if table:
        out.append(("EMI HEADROOM TABLE (calculated by the app; copy exactly)", table))
    else:
        out.append(("ELIGIBILITY", "Not calculated: " + ("annual ITR income not provided" if not case.income
                                                          else "existing EMIs not provided")))
    if case.replacement():
        out.append(("REFINANCE NOTE (copy exactly)", case.replacement()))
    out.append(("LTV (calculated by the app; copy exactly)", case.ltv()))
    if case.age_table():
        out.append(("MACHINE AGE (calculated by the app; copy exactly)", case.age_table()))
    if case.dscr():
        out.append(("DSCR PROXY (calculated by the app; copy exactly)", case.dscr()))
    if prof.fit:
        out.append(("FIT LENDERS (lenders whose material in the knowledge base mentions construction equipment; the "
                    "passage marked \"Lender: <name>\" is each one's best passage)", ", ".join(prof.fit)))
    ev = lender_evidence()
    if ev:
        out.append(("LENDER EVIDENCE TABLE (the app's lender parameter sets; copy exactly)", ev))
    out.append(("DOCUMENTS (the app's checklist for this case; copy as bullets)",
                "\n".join(f"- {d}" for d in case.documents())))
    lenders = list(dict.fromkeys(([b.lender for b in match.top[:profiles.TOP_SHOWN]] if match is not None else [])
                                 + list(prof.fit)))[:profiles.TOP_SHOWN]
    if match is not None and match.top:
        codes = (profiles.um_codes(list(dict.fromkeys(b.lender for b in match.top[:profiles.TOP_SHOWN])), CE)
                 if profiles._ASKS_CODE.search(prof.question) else None)
        out.append((f"BANKERS TABLE for {city} (chosen and ranked by the app; copy exactly)",
                    profiles.bankers_table(match, codes)))
        out.append(("ALSO CHECK (more lenders in the knowledge base)", ", ".join(profiles.also_check(match)) or "(none)"))
    elif lenders and profiles._ASKS_CODE.search(prof.question):
        codes = profiles.um_codes(lenders, CE)
        out.append(("UM CODES (from the newest code book; copy exactly)",
                    "\n".join(["| Lender | UM code (Construction Equipment) |", "|---|---|"] +
                              [f"| {l} | {codes.get(l, 'Not in code book')} |" for l in lenders])))
    out.append(("TAT TABLE (the app's planning estimates, not commitments; copy exactly)",
                "\n".join(["| Stage | Planning estimate |", "|---|---|"] + [f"| {a} | {b} |" for a, b in TAT_STAGES])))
    out.append(("CUSTOMER PROFILE TABLE (built by the app; copy exactly)", prof.profile_table()))
    out.append(("DETAILS NEEDED (the app's list; copy as a numbered list)",
                "\n".join(f"{i}. {m}" for i, m in enumerate(case.missing(city), 1)) or "(none)"))
    return out


EQUIPMENT_RULES = """Additional rules: the user described a construction equipment (CE) loan customer and asks for
eligibility, lenders, documents, codes, payout and TAT. These rules take precedence over rule 5. The app has
calculated every figure and built every table; you present them as a credit analyst's report. Markdown, these
sections in this order, each "###" heading exactly as written:

### Construction Equipment Loan – <Purpose from CASE HEADER> Eligibility Report
"**<Verdict from CASE HEADER>**" in bold, then the Asset, Purpose, Funding requested and Business lines of CASE
HEADER, one per line.
A line "**Customer Profile**", and directly under it (no text in between) the CUSTOMER PROFILE TABLE exactly.

### 1. Customer credit assessment
The CREDIT ASSESSMENT TABLE exactly. Then "**Initial verdict:**" 2 sentences: the case's strengths and its main
risks, only from the table's Assessment column and the figures below (e.g. high obligations, an aggressive
funding share for an older machine, a recent loan, a weak ownership proof).

### 2. Financial eligibility
The ASSUMPTIONS line exactly. "**Current FOIR**" with the CURRENT FOIR line. "**EMI headroom and loan
eligibility**" with the EMI HEADROOM TABLE exactly (or the ELIGIBILITY reason). The REFINANCE NOTE when given.
"**LTV**" with the LTV text and table exactly. "**Machine age**" with MACHINE AGE when given. "**DSCR**" with the DSCR
PROXY when given. Never calculate a figure of your own.

### 3. Suitable lenders
- When FIT LENDERS is given: a table | Priority | Lender | Refinance / CE suitability | ROI |, one row per FIT LENDER
  whose "Lender:" passage says it funds construction equipment (at most 5), most explicit first. Suitability is what
  the passage says (used equipment, refinance, top-up, backhoe loaders) with its [S#]; ROI only as the passage
  states it, else "Case-specific; not published".
- Then, when LENDER EVIDENCE TABLE is given: "**Lender parameters held by the app**" and that table exactly, then one
  line: these LTV figures are for new equipment where the source says so and are not 90% of today's resale value
  of a used machine.
- Without FIT LENDERS or LENDER EVIDENCE: one sentence that no lender's CE policy was found in the knowledge base.
- Never write a lender's rate, LTV or term that a passage or the table does not state. Never name a lender that is
  not in FIT LENDERS, the LENDER EVIDENCE TABLE or the BANKERS TABLE.

### 4. Documents required
"Case login checklist:" then the DOCUMENTS bullets exactly. One line: final requirements depend on the lender and
on whether it is a balance transfer or a loan against a loan-free machine.

### 5. Bankers, UM codes and payout
- When BANKERS TABLE is given: the table exactly (same rows, order, names, numbers, codes); then "**Also check:** "
  with the ALSO CHECK names (leave it out when it says (none)).
- Otherwise: "Bankers: not listed yet: the machine's operating city is needed (the RM lists are per city)."
- When UM CODES is given: that table exactly.
- Payout: only when a passage states a payout for construction equipment at a lender, the rate with its [S#];
  otherwise "Urban Money payout for construction equipment: not verified for this product." Never compute a payout
  from a rate you were not given.

### 6. Expected turnaround time
The TAT TABLE exactly, then: "These are planning estimates, not commitments." A lender's own TAT only from a passage,
with its [S#].

### 7. Credit recommendation
2-3 sentences: the placement sequence (the lenders of section 3 in order), whether the requested funding is
realistic for the machine's age, and the first thing to do (valuation, loan-track, whether the machine's EMI is
replaced, hypothecation status).

### 8. Details needed to finalise eligibility
The DETAILS NEEDED list exactly (leave the section out when it says (none)). Then one line: "With these, I can
calculate the actual refinance amount, maximum funding, revised FOIR and cash-out, and list the bankers for the
location."

Use only figures from the tables. Never say approval is guaranteed. Put no [S#] on the app's tables or after a table
row; [S#] appear only in section 3, payout and TAT lines that quote a passage. Keep it tight (about 1,200-1,800
tokens)."""
