"""Document Chat: which lenders can fund this customer ("Based on these documents, which banks can provide LAP?").

The customer is the chat's documents plus what the partner typed (app/rag/case_memory.py). The app builds the
customer profile, then uses New Chat's own lender pieces, so both chats match lenders the same way:
  - the RM lists for the loan type and city (app/rag/bankers.py), the bankers to approach;
  - the deterministic rules engine for each of those lenders (app/rag/lender_eligibility.py);
  - those lenders' approved policy values (ROI, minimum CIBIL / income, FOIR, LTV, maximum amount, tenure, fee),
    each checked against the profile, with the EMI at the lender's rate, the source and whether the lender's
    official page still states it (app/services/fact_search.for_lenders);
no knowledge-base passage is searched, and no lender is ever said to approve.

PROFILE (each field with where it came from and how sure it is; nothing is assumed):
  - typed by the partner (the chat's case) first: loan type, city, CIBIL, loan amount, property value ... ;
  - else read from the documents (doc_calc.facts): monthly income from salary slips (read and checked) or the
    statement's salary credits (inferred), or, for a self-employed customer, the latest ITR's total income / 12;
    existing EMIs from sanction letters (read) or the statement's EMI debits (inferred); turnover from the GST
    returns (a full year) or the ITR. Bank credits are never income or turnover;
  - employment inferred from the documents (salary slips / Form 16 -> salaried; ITR business income or GST returns
    -> self-employed) only when the partner did not say it.
A lender that passes its loaded rules on a figure that is only inferred is shown as a conditional match, never a
policy match. Without a loan type or a city the app asks for them (the RM lists are by product and city).
"""
import logging
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from app.intelligence import preference
from app.rag import bankers, lender_eligibility as le
from app.rag.case_memory import inr

log = logging.getLogger(__name__)

_ASK = re.compile(r"\b(which|what|suitable|best|any|list|suggest\w*|recommend\w*|approach|options?)\b.{0,40}"
                  r"\b(banks?|lenders?|nbfcs?|hfcs?|financiers?|bankers?|rms?)\b"
                  r"|\b(banks?|lenders?|nbfcs?)\b.{0,30}\b(can|will|would|may|to)\b.{0,20}"
                  r"\b(fund|finance|give|lend|approve|provide|sanction|do)\b", re.I)
_POLICY_FILE = re.compile(r"\b(this|the uploaded|attached|above) (policy|lender'?s? policy)\b", re.I)
# ... about this customer: "which lenders are in Goa?" over an uploaded rate sheet is a question about its rows
_CUSTOMER = re.compile(r"\b(customer|client|applicant|borrower|profile|case|him|her|them|fund\w*|financ\w*|"
                       r"suit\w*|eligib\w*|approv\w*|sanction\w*|give|lend|provide|these documents|this file)\b", re.I)
LABELS = {"loan_type": "Loan type", "property_location": "City", "employment": "Employment",
          "monthly_income": "Monthly income", "annual_income": "Annual income", "annual_turnover": "Annual turnover",
          "existing_emi": "Existing EMIs (monthly)", "cibil": "CIBIL", "loan_amount": "Loan amount",
          "property_value": "Property value", "age": "Age", "property_type": "Property type",
          "tenure": "Tenure"}
WANTED = ("cibil", "loan_amount", "property_value", "age")
SHOWN_LENDERS = 10


def wanted(question: str) -> bool:
    """A question asking which lenders / bankers suit the customer (not a check against an uploaded policy, not a
    question about the rows of an uploaded list)."""
    q = question or ""
    return bool(_ASK.search(q)) and bool(_CUSTOMER.search(q)) and not _POLICY_FILE.search(q)


@dataclass
class Basis:
    field: str
    value: str
    source: str                     # "typed by the partner" / the document and how the figure was obtained
    status: str                     # given / read and checked / computed / inferred

    @property
    def inferred(self) -> bool:
        return "inferred" in self.status


@dataclass
class Outcome:
    fields: Dict[str, str]
    basis: List[Basis]
    match: Optional["bankers.Match"] = None
    results: List[dict] = field(default_factory=list)
    ask: str = ""                   # the app's question when the loan type or city is missing
    values: List[str] = field(default_factory=list)     # the approved lender values table (app/services/fact_search)
    valued: set = field(default_factory=set)            # lenders (fact_programs.lender_group) with approved values
    plan: Optional[object] = None                       # the lender order, when AI_ENGINE=on (app/intelligence/preference.py)

    def table(self) -> str:
        rows = ["| Detail | Value | Source | Status |", "|---|---|---|---|"]
        rows += [f"| {LABELS.get(b.field, b.field)} | {b.value} | {b.source.replace('|', '/')} | {b.status} |"
                 for b in self.basis]
        return "\n".join(rows)

    def missing(self) -> List[str]:
        out = [LABELS[k] for k in WANTED if not self.fields.get(k)]
        for r in self.results:
            out += [m.split(":")[0] for m in r.get("missing") or []]
        return list(dict.fromkeys(out))

    def _outcome(self, r: dict) -> str:
        used = {b.field for b in self.basis if b.inferred}
        if r["outcome"] == le.ELIGIBLE and used & {"monthly_income", "existing_emi", "annual_income", "employment"}:
            return "Conditional Match - passes the loaded rules on inferred figures (verify them)"
        return r["label"]

    def section(self) -> tuple:
        m = self.match
        lines = [f"Loan type: {self.fields.get('loan_type')}; city: {self.fields.get('property_location')}.",
                 "", "CUSTOMER PROFILE (built by the app):", self.table()]
        if m is not None and m.error:
            lines += ["", "The RM lists could not be read, so the lender search is incomplete."]
        if self.plan is not None:
            lines += ["", "LENDER ORDER (state it in one line): " + self.plan.note]
        if self.results:
            rows = ["| Lender | Outcome (rules engine) | Reason |", "|---|---|---|"]
            for r in self.results:
                if r["outcome"] == le.NO_POLICY:
                    continue
                why = "; ".join(r.get("failed") or r.get("missing") or r.get("deviations") or []) or "All loaded rules pass"
                rows.append(f"| {r['lender']} | {self._outcome(r)} | {why.replace('|', '/')} |")
            lines += ["", "LENDER RULES (deterministic rules engine, lenders' loaded programs):"]
            lines += rows if len(rows) > 2 else ["No lender in the list has its rules loaded in the app."]
            from app.services.fact_programs import lender_group
            unruled = [r["lender"] for r in self.results if r["outcome"] == le.NO_POLICY]
            bare = [n for n in unruled if lender_group(n) not in self.valued]
            known = [n for n in unruled if lender_group(n) in self.valued]
            if bare:
                lines += ["", "Lenders with an RM here whose rules are not loaded (nothing concluded about them): "
                          + ", ".join(bare)]
            if known:
                lines += ["", "Lenders with an RM here whose rules are not loaded but who have approved values below "
                          "(each value checked on its own; not a full eligibility check): " + ", ".join(known)]
        if self.values:
            lines += ["", "APPROVED LENDER VALUES (admin-approved policy facts in force today; each checked against "
                      "this customer's profile by the app; EMI by the app's formula):"] + self.values
        if m is not None and m.top:
            rows = ["| Lender | Banker / RM | Contact |", "|---|---|---|"]
            rows += [f"| {b.lender} | {b.name} | {b.phone} |" for b in m.top[:5]]
            lines += ["", f"BANKERS TO APPROACH ({m.loan_type}, {m.city}; from the RM lists):"] + rows
        elif m is not None:
            lines += ["", f"No banker for {m.loan_type} in {m.city} is in the RM lists."]
        if self.missing():
            lines += ["", "NOT GIVEN (eligibility gaps; never assume them): " + ", ".join(self.missing())]
        return "LENDER MATCHING (by the app; not an approval)", "\n".join(lines)


RULES = """Additional rules: the user asked which lenders suit this customer. The app has built the customer's profile
from the documents and what the partner typed, and matched lenders with its rules engine and RM lists (LENDER
MATCHING). You present it; these rules take precedence over the formatting rules.

Answer with these headings (Markdown):
**Customer Financial Profile** - the profile table as given (value, source, status). Say plainly which figures are
inferred (an EMI or salary spotted in a bank statement) and need checking.
**Document-Based Findings** - 2-4 bullets from the documents' analysis that matter for lending, cited [D#].
**Lender Policy Findings** - the LENDER RULES table as given, and the lenders whose rules are not loaded in one line
(nothing is concluded about them). Then the APPROVED LENDER VALUES table as given (value, this customer, source,
note): keep every "Check with the lender" note and every source; a value the customer meets is one criterion met,
not an eligibility. Never present a lender as approving; a conditional match stays conditional.
**Eligibility Gaps** - the NOT GIVEN items and any rule marked missing.
**Additional Documents Required** - only what the gaps call for (e.g. CIBIL report, property papers).
**Recommended Next Steps** - the BANKERS TO APPROACH table as given, then 1-3 concrete steps.
End with: "Indicative only: approval depends on the lender's policy, credit assessment, legal verification and
property valuation."
"""


def _latest(facts, prefix: str):
    xs = [f for f in facts if f.key.startswith(prefix) and isinstance(f.value, (int, float))]
    return max(xs, key=lambda f: f.key) if xs else None


def _doc(f) -> str:
    return f.source.split(";")[0][:80]


def profile(typed: Dict[str, str], facts) -> tuple:
    """(fields for the rules engine, the basis of each) from the partner's typed details and the documents' facts."""
    fields: Dict[str, str] = {}
    basis: List[Basis] = []

    def put(k, v, source, status):
        if v in (None, "") or k in fields:
            return
        fields[k] = str(v)
        basis.append(Basis(k, str(v), source, status))

    for k, v in typed.items():
        if k in LABELS:
            put(k, v, "typed by the partner", "given")
    by_key = {f.key: f for f in facts}
    has = lambda p: any(k.startswith(p) for k in by_key)
    if "employment" not in fields:
        if has("slip.") or has("form16."):
            put("employment", "Salaried", "salary slips / Form 16 in the documents", "inferred")
        elif has("gst.") or any(k.startswith("itr.business") and (by_key[k].value or 0) > 0 for k in by_key):
            put("employment", "Self-employed", "GST returns / ITR business income in the documents", "inferred")
    salaried = (fields.get("employment") or "").lower().startswith("salar")
    if "monthly_income" not in fields:
        slip = by_key.get("slip.net_pay_latest")
        sal = by_key.get("statement.salary_latest")
        itr = _latest(facts, "itr.total_income:")
        if salaried and slip:
            put("monthly_income", inr(slip.value), f"salary slip ({slip.period})", "read and checked")
        elif salaried and sal:
            put("monthly_income", inr(sal.value), f"salary credits in {_doc(sal)}", "inferred (narration says salary)")
        elif itr and not salaried:
            put("monthly_income", inr(itr.value / 12), f"ITR total income {itr.period} / 12", "read and checked")
            put("annual_income", inr(itr.value), f"ITR total income ({itr.period})", "read and checked")
    if "existing_emi" not in fields:
        sanction = [f for f in facts if f.key.startswith("sanction.emi:")]
        emis = [f for f in facts if f.key.startswith("statement.emi:")]
        if sanction:
            put("existing_emi", inr(sum(f.value for f in sanction)),
                f"sanction letters ({len(sanction)})", "read (sanctioned; not proof of disbursement)")
        elif emis:
            put("existing_emi", inr(sum(f.value for f in emis)),
                f"EMI debits in the bank statement ({len(emis)})", "inferred (narration / recurring debit)")
    if "annual_turnover" not in fields:
        gst = [f for f in facts if f.key.startswith("gst.turnover:") and "PART-YEAR" not in f.label]
        itr_t = _latest(facts, "itr.turnover:")
        if gst:
            g = max(gst, key=lambda f: f.key)
            put("annual_turnover", inr(g.value), f"GST returns ({g.period})", "computed from the returns")
        elif itr_t:
            put("annual_turnover", inr(itr_t.value), f"ITR ({itr_t.period})", "read and checked")
    return fields, basis


def run(typed: Dict[str, str], files: List[dict], use_llm: bool = True) -> Outcome:
    """The lender matching for the chat's customer (see the module docstring)."""
    from app.rag import doc_calc
    facts = doc_calc.facts(files, use_llm)[0] if files else []
    fields, basis = profile(typed, facts)
    out = Outcome(fields, basis)
    need = [w for k, w in (("loan_type", "the loan type (e.g. LAP, home loan)"),
                           ("property_location", "the city (where the property or customer is)")) if not fields.get(k)]
    if need:
        out.ask = ("To match lenders I need " + " and ".join(need) + ": the RM lists are by product and city. "
                   "For example: \"LAP in Pune\".\n\nWhat the documents give so far:\n\n" + out.table())
        return out
    out.match = bankers.find(fields["loan_type"], fields["property_location"])
    lenders = list(dict.fromkeys(out.match.lenders + list(out.match.also)))[:SHOWN_LENDERS]
    out.results = le.evaluate_all(fields, lenders)
    guessed = bool({b.field for b in basis if b.inferred} & {"monthly_income", "existing_emi", "annual_income", "employment"})
    out.match, out.results, out.plan = preference.for_chat(fields, out.match, out.results, guessed)
    from app.services import knowledge_gaps              # KNOWLEDGE_GAPS: noted only, saved by the route
    knowledge_gaps.note_lender_results(out.results, fields["loan_type"], fields["property_location"])
    try:
        from app.services import fact_search
        out.values, out.valued = fact_search.for_lenders(lenders, fields["loan_type"], fields)
    except Exception:
        log.exception("Approved lender values unreadable")
    return out
