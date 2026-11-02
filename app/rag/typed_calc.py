"""New Chat calculations from the figures the user typed ("Income 2L, existing EMI 40k, calculate FOIR", "EMI for
25 lakh at 9.5% for 20 years", "home loan eligibility, income 2 lakh"), with Document Chat's engine: the formula
library (app/rag/formulas.py) defines the calculation, code computes it, the model only presents it.

The same planner and checks as Document Chat (app/rag/doc_calc.py), with no documents: every input must be a
figure the user wrote in this message or their recent ones (checked in their words, never taken from an answer);
a figure the user did not give is reported missing, never assumed; a lender number (FOIR cap, LTV, rate, tenure)
not given is the lender's parameter set or a labelled illustrative default; an eligibility question that names no
product asks which loan it is. A follow-up ("calculate at 10% for 20 years", "what if income is 2.5 lakh") is
planned with the conversation, so the figures given earlier are kept and only the changed one is replaced.

Which questions come here (wanted): a figure, a formula word (FOIR, EMI, DBR, LTV, eligibility, how much loan ...)
and a request to work it out (or two figures) - but never a question that asks which bank, lender or RM: that is the
customer-profile flow (app/rag/profile.py), which picks the bankers. The calculators New Chat already had (DSCR,
MPBF, ABB ..., app/rag/calc_question.py) are tried first, unchanged.
"""
import logging
import re
from dataclasses import dataclass
from typing import List, Optional

from app.rag import doc_calc, grounding, spelling
from app.rag.doc_calc import Plan

log = logging.getLogger(__name__)

_FORMULA = re.compile(
    r"\b(foir|dbr|fixed obligation\w*|emis?|instal\w*|ltv|loan[- ]to[- ]value|eligib\w*|how much loan|"
    r"maximum loan|max(imum)? (loan|amount|eligibility)|loan amount|loan eligib\w*|repayment capacity|"
    r"disposable income|residual income|required income|margin money|down ?payment|own contribution|"
    r"total interest|prepay\w*|outstanding|tenure)\b", re.I)
_CALC = re.compile(r"\b(calculat\w*|compute\w*|work out|recalculat\w*|estimate|kitna|kitni|kitne|nikalo|"
                   r"how much|what if|suppose|instead|now)\b", re.I)
_LENDERS = re.compile(
    r"\b((which|what|any|best|suitable|other) (banks?|lenders?|nbfcs?|financiers?)|bankers?|rms?|"
    r"relationship managers?|contacts?|who (can|will|would) (fund|finance|give|do)|"
    r"(recommend|suggest)\w* (a |the )?(banks?|lenders?)|lender (list|options?)|banks? (list|options?))\b", re.I)
_FIGURE = re.compile(r"\d")
# an input a follow-up may give or change ("existing EMI is 35,000", "at 10% for 20 years")
_INPUT = re.compile(r"\b(income|salary|emis?|obligations?|property|valuation|value|roi|rate|interest|tenure|years?|"
                    r"months?|amount)\b|%", re.I)


def _asks(q: str) -> bool:
    return bool(_FIGURE.search(q) and not _LENDERS.search(q) and _FORMULA.search(q)
                and (_CALC.search(q) or len(re.findall(r"\d+(?:[.,]\d+)*", q)) >= 2))


def wanted(question: str, history: Optional[list] = None) -> bool:
    """A calculation request from typed figures (see the module docstring)."""
    q = spelling.fix(question or "")
    if not _FIGURE.search(q) or _LENDERS.search(q):
        return False
    if _asks(q):
        return True
    # a follow-up of a calculation the user asked for in their recent messages: "calculate at 10% for 20 years",
    # "what if income is 2.5 lakh", "existing EMI is 35,000"
    recent = [spelling.fix(m.get("text", "")) for m in (history or [])[-8:] if m.get("role") == "user"][-4:]
    return bool((_CALC.search(q) or _INPUT.search(q)) and any(_asks(r) or _FORMULA.search(r) and _CALC.search(r)
                                                              for r in recent))


# Formulas that need the loan product: without one they wait for the user's answer to "which loan?".
_NEEDS_PRODUCT = ("eligibility.", "loan.max_by_foir", "loan.indicative")


@dataclass
class Typed:
    """The calculation in the shape New Chat's other calculation has (section, trace, rules)."""
    outcome: doc_calc.Outcome
    ask: str = ""                   # the product question, beside what could be computed ("FOIR and eligibility")

    @property
    def rules(self) -> str:
        return RULES

    def section(self):
        title, body = self.outcome.section(lambda *a: "")
        body = body.replace("HYPOTHETICAL (assumed inputs; the documents' values are unchanged)",
                            "HYPOTHETICAL (a changed input; the earlier value is shown beside it)")
        if self.ask:
            body += "\n\n#### Loan eligibility (not started: the loan product is needed)\n" + self.ask
        return title, body

    def trace(self) -> dict:
        return {"engine": "formula library (typed figures)", "ask": self.outcome.ask or self.ask or None,
                "calcs": [{"formula": c.formula.id, "result": c.result.value if c.result else None,
                           "status": c.result.status if c.result else ("conflict" if c.conflicts else "not computed"),
                           "inputs": {k: v.shown for k, v in c.inputs.items()},
                           "missing": [i.name for i in c.formula.inputs if i.required and i.name not in c.inputs],
                           "rejected": c.rejected, "conflicts": c.conflicts} for c in self.outcome.calcs]}


def run(question: str, history: Optional[list] = None, asked: str = "", use_llm: bool = True) -> Optional[Typed]:
    """The calculation, or None (not one, no model, or nothing to compute: then the question is answered as before).
    question: the message in English (translated when the user wrote Hindi or Marathi); asked: their own words."""
    history = history or []
    if not use_llm or not wanted(question, history):
        return None
    try:
        htext = grounding.history_text(history)
        recent = [m.get("text", "") for m in history[-8:] if m.get("role") == "user"][-4:]
        # the user's own words: a "user" figure must be in them (never in an answer); for a follow-up the request
        # itself ("calculate EMI ...") is in an earlier message too
        words = "\n".join([asked or "", question] + recent)
        intent = question if _asks(spelling.fix(question)) else "\n".join([question] + recent)
        planned = doc_calc._plan(question, [], [], None, htext)
        plan = doc_calc.route_eligibility(planned, question, htext, None)
        if plan is not None and plan.ask_product and not plan.items and doc_calc.ELIGIBILITY.search(spelling.fix(question)):
            # "calculate FOIR and loan eligibility" with no product: FOIR now, eligibility once the product is known
            rest = [i for i in (planned.items if planned else []) if not i.formula.startswith(_NEEDS_PRODUCT)]
            calcs = doc_calc.compute(Plan(calculate=True, items=rest), question, words, {}, [], None) if rest else []
            if calcs:
                return Typed(doc_calc.Outcome(calcs, [], []), ask=doc_calc.PRODUCT_QUESTION)
            return Typed(doc_calc.Outcome([], [], [], ask=doc_calc.PRODUCT_QUESTION))
        if plan is None or not plan.calculate or not plan.items:
            return None
        calcs = doc_calc.compute(plan, intent, words, {}, [], None)
        return Typed(doc_calc.Outcome(calcs, [], [])) if calcs else None
    except Exception:
        log.exception("Could not work out the typed calculation")
        return None


RULES = """Additional rules: the user asked for a calculation from figures they typed. The app has computed it
(CALCULATION) with its formula library; you present it. These rules take precedence over the formatting rules.

Answer in this structure (Markdown):
**Result** — the headline value(s) exactly as in the Result table (label a HYPOTHETICAL calculation as such in the
first line).
**Inputs** — the Inputs table as given (value, source, how sure).
**Calculation** — the formula's name, expression and method, and the main steps from the Result table.
**What it means** — 1-3 sentences using only the table's figures, assumptions and warnings. Compare with a lender's
threshold only when a knowledge-base passage states it, cited [S#].
For an eligibility calculation add **Binding constraint**, **Parameters** (every "Parameter:" row exactly as
labelled: given / lender policy (verified) / lender evidence, pending verification / illustrative default, not a
lender rule; never call an illustrative or pending number the lender's policy) and **Please provide** (the missing
items). End an eligibility answer with: "Indicative calculation only. Lender eligibility needs current lender
policy, bureau, DPD, enquiries, employer, KYC, title and fraud checks."
If the CALCULATION says the loan product is needed, ask that question and work out no eligibility; when it also
holds other results (FOIR, EMI), present those first, then ask.
If inputs are missing, say exactly which ones and ask for them; never assume a figure, an FOIR or LTV cap, a rate or
a tenure. Never calculate, round, convert or change a figure yourself, and never add one that is not in the
CALCULATION or the passages. For a short single-figure question you may merge the sections into a few lines."""
