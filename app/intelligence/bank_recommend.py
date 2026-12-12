"""The bank recommendation in New Chat (BANK_RECOMMENDATION_PROMPT.md Stage 4): the typed customer case's lenders
scored (fit_score.py), compared (bank_compare.py) and recommended, as blocks the answer copies, plus the record a
follow-up reads. The questionnaire result gets the same comparison (for_questionnaire).

Everything here is code: the model copies the table, the recommendation and the why lines, and writes only the
placement suggestion around them. Only BANK_COMPARE=on with AI_ENGINE=on (bank_case.is_on) does anything.

Follow-ups this reads from the partner's words (no model call):
  "show all lenders"         every compared lender (up to ALL rows), not only the first TOP
  "only NBFCs" / "PSU banks only" ...  only lenders whose type an admin has confirmed as that type (decision 11)
  "lowest rate first"        rows ordered by the lowest rate stated in policy data; lenders stating none last
  "compare SBI and HDFC", "other than above", "why not ICICI", what-if changes: the profile's own follow-up reading
  (followup.py) narrows, excludes or re-scores, and this works on what it gives."""
import logging
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from app.intelligence import bank_case, bank_compare, fit_score
from app.intelligence.bands import CONDITIONAL, ELIGIBLE, NOT_ELIGIBLE, NOT_VERIFIED
from app.intelligence.fit_score import FitScore

log = logging.getLogger(__name__)
TOP, ALL = 5, 15
DISCLAIMER = "Indicative only. Not a sanction. The lender makes the final decision."

_ALL = re.compile(r"\b(?:show|list|give|see|send)\b[^.?!\n]{0,20}\ball\b[^.?!\n]{0,20}\b(?:lenders|banks|nbfcs|options)\b|"
                  r"\ball (?:the )?(?:lenders|banks|options)\b|\bsab(?:hi)? (?:bank|lender)", re.I)
_RATE = re.compile(r"\b(?:lowest|cheapest|least|minimum|best|low)\s+(?:rate|roi|interest)|\bsasta\b", re.I)
_TYPE_WORDS = [(r"psu|public sector|government|govt|nationali[sz]ed", ("Public Bank",)),
               (r"private(?: sector)?", ("Private Bank",)), (r"nbfcs?", ("NBFC",)), (r"hfcs?|housing finance", ("HFC",)),
               (r"small finance(?: banks?)?|sfbs?", ("Small Finance Bank",)), (r"co-?operative|coop", ("Cooperative Bank",)),
               (r"foreign", ("Foreign Bank",))]
_ALTS = "|".join(w for w, _ in _TYPE_WORDS)
_ONLY = re.compile(rf"\bonly\s+(?:the\s+)?({_ALTS})\b|\b({_ALTS})\s+(?:banks?\s+|lenders?\s+|options?\s+)?only\b", re.I)


def type_filter(text: str) -> Tuple[str, ...]:
    """The lender types the partner limited the list to ("only NBFCs", "PSU banks only"), or ()."""
    out: List[str] = []
    for m in _ONLY.finditer(text or ""):
        word = (m.group(1) or m.group(2) or "").lower()
        for rx, types in _TYPE_WORDS:
            if re.fullmatch(rx, word, re.I):
                out += [t for t in types if t not in out]
    return tuple(out)


def _rate_of(cell) -> Optional[float]:
    if not cell.status:
        return None
    m = re.search(r"(\d+(?:\.\d+)?)\s*%", cell.text)
    v = float(m.group(1)) if m else None
    return v if v is not None and 4 <= v <= 30 else None


@dataclass
class Advice:
    loan_type: str
    city: str
    subcategory: str
    comparison: bank_compare.Comparison
    scores: List[FitScore]
    top: int = TOP
    recommendation: str = ""
    notes: List[str] = field(default_factory=list)
    order: str = "fit"                      # "fit" or "rate" (rows ordered by the lowest stated rate)
    compact: bool = False                   # KNOWLEDGE_GAPS: short rows + a detail line per lender (decision 12)

    def table(self) -> str:
        """The table the answer shows: compact rows for accounts KNOWLEDGE_GAPS allows, else every column."""
        return (bank_compare.compact_table if self.compact else bank_compare.table)(self.comparison, self.top)

    def full_table(self) -> str:
        """Every value column (the answer checker's evidence, whichever table the answer shows)."""
        return bank_compare.table(self.comparison, self.top)

    def score_of(self, lender: str) -> Optional[FitScore]:
        k = bank_case.lender_key(lender)
        return next((s for s in self.scores if bank_case.lender_key(s.lender) == k), None)

    def row_of(self, lender: str):
        k = bank_case.lender_key(lender)
        return next((r for r in self.comparison.rows if bank_case.lender_key(r.lender) == k), None)

    def why_text(self, lender: str) -> str:
        """"Why <lender>?": its score, place and reasons, as the app worked them out."""
        r = self.row_of(lender)
        if r is None:
            return ""
        out = [f"{r.lender} is #{r.rank} of {len(self.comparison.rows)} compared lenders: {r.band}, "
               f"Bank Fit Score {r.score}."]
        if r.why:
            out.append(f"Meets: {r.why}.")
        if r.conditions:
            out.append(r.conditions + ".")
        return " ".join(out)

    def record(self) -> dict:
        """What the recommendation record keeps (recommendations.scores): enough for "why", "compare" and "show
        all" follow-ups to use what was shown, without recomputing."""
        from app.intelligence import lender_status
        return {"loan_type": self.loan_type, "subcategory": self.subcategory, "order": self.order, "top": self.top,
                "recommendation": self.recommendation, "notes": self.notes, "compact": self.compact,
                "rows": [{"rank": r.rank, "lender": r.lender, "band": r.band, "score": r.score, "type": r.lender_type,
                          "rm": r.rm, "why": r.why, "conditions": r.conditions,
                          "status_code": r.status_code, "status": lender_status.label(r.status_code),
                          "next_step": r.next_step, "details": r.details,
                          "cells": {c: r.cells[c].show() for c in self.comparison.columns}}
                         for r in self.comparison.rows[:ALL]],
                "scores": [{"lender": s.lender, "band": s.band, "score": s.score, "raw": s.raw,
                            "parts": [(p.name, round(p.earned, 2), p.max_points) for p in s.parts],
                            "more_points": s.more_points, "program": s.program} for s in self.scores],
                "missing": [m["text"] for m in self.comparison.missing]}


def recommendation(scores: List[FitScore], rows, loan_type: str, city: str) -> str:
    """The app's own recommendation: the best scored lender, two alternatives, and what to do when too few lenders
    could be scored. Never a lender the rules rule out, never one the app cannot check."""
    ok = [s for s in scores if s.score is not None and s.band != NOT_ELIGIBLE]
    conds = {r.lender: r.conditions for r in rows}
    where = f" in {city}" if city else ""
    with_rm = [r.lender for r in rows if r.rm and not r.score[:1].isdigit()][:4]
    lines = []
    if ok:
        first = ok[0]
        clear = conds.get(first.lender, "")
        lines.append(f"**Approach first: {first.lender}** (Bank Fit Score {first.score}/100, {first.band})"
                     + (f". {clear}" if clear else "") + ".")
        alts = [f"{s.lender} ({s.score}/100, {s.band})" for s in ok[1:3]]
        if alts:
            lines.append("**Alternatives:** " + ", ".join(alts) + ".")
        if len(ok) < 2:
            lines.append(f"Only {len(ok)} lender could be scored on the rules loaded in the app for {loan_type}."
                         + (f" Lenders with RMs{where} whose rules are not loaded: {', '.join(with_rm)}; approach them as "
                            "a list, not a ranking, and confirm their criteria." if with_rm else ""))
    else:
        failed = sum(s.band == NOT_ELIGIBLE and s.score is not None for s in scores)
        lines.append(f"**No lender can be recommended on the rules loaded in the app** for this {loan_type or 'loan'}: "
                     f"{failed} fail a loaded rule, and the others' rules are not loaded."
                     + (f" Lenders with RMs{where}: {', '.join(with_rm)}; confirm their criteria with the RM before "
                        "login." if with_rm else ""))
    lines.append(DISCLAIMER)
    return "\n".join(lines)


def _order_by_rate(rows):
    rated = sorted((r for r in rows if _rate_of(r.cells.get("rate", bank_compare.Cell())) is not None),
                   key=lambda r: _rate_of(r.cells["rate"]))
    return rated + [r for r in rows if r not in rated]


def build(loan_type: str, fields: Dict[str, str], question: str, rm_lenders: List[str], fit_lenders: List[str],
          city: str = "", named: Optional[List[str]] = None, exclude: Optional[List[str]] = None,
          chat_bands: Optional[Dict[str, str]] = None, case: Optional[dict] = None,
          subcategory: Optional[str] = None, screened: Optional[List[str]] = None) -> Optional[Advice]:
    """The advice for one case. named: the only lenders the partner asked about; exclude: lenders already shown;
    screened: lenders a screening rule brought in (LENDER_RULES=on): they join the universe, and their Fit Score
    still comes only from their own loaded rules."""
    if not loan_type:
        return None
    if case is None:
        bc = bank_case.from_profile(fields, question)
        case, sub = bc.case, bc.subcategory
    else:
        sub = subcategory if subcategory is not None else bank_case.subcategory(loan_type, case, question)[0]
    uni = bank_case.universe(loan_type, rm_lenders, fit_lenders, screened=screened or ())
    notes = []
    if named:
        keys = {bank_case.lender_key(n): n for n in named}
        have = {l.key for l in uni}
        uni = [l for l in uni if l.key in keys] + [bank_case.Lender(n, k, []) for k, n in keys.items() if k not in have]
    if exclude:
        gone = {bank_case.lender_key(n) for n in exclude}
        uni = [l for l in uni if l.key not in gone]
    types = type_filter(question)
    if types:
        before = len(uni)
        uni = [l for l in uni if l.type in types]
        notes.append(f"Only {', '.join(types)} lenders whose type an admin has confirmed ({len(uni)} of {before}); "
                     "lenders without a confirmed type are left out.")
    with_rules = [l.name for l in uni if l.has_rules]
    scores = fit_score.for_profile(fields, with_rules, question, bands_by_lender=chat_bands) if fields else \
        fit_score.for_results(_evaluate(case, with_rules), None)
    scores = [s for s in scores if s.score is not None or s.findings]       # lenders with programs
    comp = bank_compare.build(loan_type, scores, case, universe=uni, rm_lenders=rm_lenders, subcategory=sub)
    top, order = (ALL if _ALL.search(question or "") else TOP), "fit"
    if _RATE.search(question or ""):
        comp.rows, order = _order_by_rate(comp.rows), "rate"
        notes.append("Ordered by the lowest rate stated in policy data, not by fit; lenders stating no rate are last. "
                     "The # column is each lender's fit rank.")
    from app.intelligence import lender_status
    adv = Advice(loan_type, city, sub, comp, scores, top, notes=notes, order=order, compact=lender_status.shown())
    adv.recommendation = recommendation(scores, comp.rows, loan_type, city)
    return adv


def _evaluate(case: dict, lenders: List[str]) -> List[dict]:
    from app.rag.policies import programs_for
    from app.rag.rules import evaluate
    keys = {bank_case.lender_key(l) for l in lenders}
    return [evaluate(p, case) for p in programs_for(case.get("loan_type") or "") if bank_case.lender_key(p.lender) in keys]


def for_profile(profile, match) -> Optional[Advice]:
    """The advice for a typed customer case in New Chat; None when off or it cannot be built (the answer is then the
    one without it: this never breaks an answer)."""
    if not bank_case.is_on() or profile is None or not profile.loan_type:
        return None
    try:
        rm = list(dict.fromkeys((match.lenders + list(match.also)) if match is not None else []))
        bands = {r["lender"]: r.get("band") for r in profile.eligibility or []}
        return build(profile.loan_type, profile.fields, profile.question, rm, list(profile.fit or []), profile.city,
                     named=profile.lenders or None, exclude=profile.exclude or None, chat_bands=bands)
    except Exception:
        log.exception("Bank comparison failed; the answer goes without it")
        return None


def for_questionnaire(case: dict, screened: Optional[List[str]] = None) -> Optional[dict]:
    """The comparison for a questionnaire result (workflow._finish), as data the result card shows."""
    if not bank_case.is_on() or not case.get("loan_type"):
        return None
    try:
        bc = bank_case.from_questionnaire(case)
        adv = build(bc.loan_type, {}, "", [], [], case=bc.case, subcategory=bc.subcategory, screened=screened)
        if adv is None:
            return None
        return {**adv.record(), "table": adv.table(), "columns": [bank_compare.COLUMNS[c][0] for c in adv.comparison.columns],
                "unstated": adv.comparison.unstated, "documents": adv.comparison.documents,
                "lender_documents": adv.comparison.lender_documents,
                "legend": bank_compare.COMPACT_LEGEND if adv.compact else bank_compare.LEGEND}
    except Exception:
        log.exception("Bank comparison failed for the questionnaire result")
        return None


# ------------------------------------------------------------------ the answer's blocks and rules
def sections(adv: Advice) -> List[Tuple[str, str]]:
    c = adv.comparison
    out = [("RECOMMENDATION (worked out by the app from the Bank Fit Scores; copy exactly)", adv.recommendation),
           ("LENDER COMPARISON TABLE (built by the app from lender rules and approved policy facts; copy exactly)",
            adv.table() or "(no lender to compare)"),
           ("COMPARISON NOTE (one italic line under the table)",
            " ".join([bank_compare.COMPACT_LEGEND if adv.compact else bank_compare.LEGEND, *adv.notes]
                     + ([f"Not stated by any lender here: {', '.join(c.unstated)}."] if c.unstated else [])
                     + ([f"{len(c.rows) - adv.top} more lenders: ask \"show all lenders\"."]
                        if len(c.rows) > adv.top else [])))]
    if adv.compact:              # every shown lender gets a line: its stated values, grouped unstated ones, why
        whys = [f"**{r.lender}:** " + " ".join(x for x in [(r.details + ".") if r.details else "",
                                                            f"Meets: {r.why}." if r.why else "",
                                                            (r.conditions + ".") if r.conditions else ""] if x)
                for r in c.rows[:adv.top]]
    else:
        whys = [f"**{r.lender}:** " + " ".join(x for x in [f"Meets: {r.why}." if r.why else "",
                                                            (r.conditions + ".") if r.conditions else ""] if x)
                for r in c.rows[:adv.top] if r.why or r.conditions]
    if whys:
        out.append(("WHY LINES (worked out by the app from each lender's rules; copy exactly, one bullet each)",
                    "\n".join(f"- {w}" for w in whys)))
    if c.missing:
        out.append(("MISSING FOR LENDER RULES (details the lenders' rules could not check; copy as bullets, first in "
                    "Missing information)", "\n".join(f"- {m['text']}" for m in c.missing[:6])))
    if c.documents:
        out.append(("STANDARD DOCUMENTS (the app's checklist for this case)",
                    "\n".join(f"- {g}: {'; '.join(items)}" for g, items in c.documents.items())))
    if c.lender_documents:
        out.append(("LENDER DOCUMENTS (each lender's own approved list; copy exactly)",
                    "\n".join(f"- **{l} asks for:** {'; '.join(d)}" for l, d in c.lender_documents.items())))
    return out


BANK_RULES = """

BANK COMPARISON (given when the app scored and compared the lenders). These rules take precedence over the rules for
the same sections above:
- Case summary, item 1: instead of the bold eligibility line, the first line of RECOMMENDATION exactly.
- "### Suitable lenders": first the line "**Lender comparison**", directly under it the LENDER COMPARISON TABLE
  exactly (same rows, order, names, values and scores; never add, drop, reorder or change a row or a cell), then the
  COMPARISON NOTE as one italic line, then "**Why and what to clear:**" and the WHY LINES bullets exactly, then the
  RECOMMENDATION lines exactly (all of them, the disclaimer last), then "**My placement suggestion:**" in 1-2
  sentences: which of the compared lenders to approach in parallel and what each RM must confirm in writing before
  login or valuation charges. FIT LENDERS rows, when given, go after the WHY LINES as before.
- Never state a Bank Fit Score, band, rate, LTV, FOIR, limit or fee that the LENDER COMPARISON TABLE does not show
  for that lender, and never call a lender suitable, eligible or approved beyond its band in the table.
- Missing information: the MISSING FOR LENDER RULES bullets first, exactly, then the other bullets.
- Documents required: the STANDARD DOCUMENTS items that apply, then the LENDER DOCUMENTS lines exactly.
- The bankers table section stays as it is (the comparison does not replace the RM list)."""

NATURAL_BANK_RULES = """

BANK COMPARISON (given when the app scored and compared the lenders). These rules take precedence over the rules for
the same parts above:
- Opening paragraph: say what RECOMMENDATION's first line says, in your own plain words, without changing a lender,
  band or figure in it.
- "### Lenders to approach": the line "**Lender comparison**", directly under it the LENDER COMPARISON TABLE exactly
  (same rows, order, names, values and scores; never add, drop, reorder or change a row or a cell), the COMPARISON
  NOTE as one italic line, then for the top 2-3 lenders a short paragraph each built from their WHY LINES (what is met,
  what is still to clear), then the RECOMMENDATION lines exactly (the disclaimer last), then the placement in 1-2
  sentences. FIT LENDERS paragraphs, when given, go after the top lenders. The other WHY LINES bullets go exactly
  under their own heading "### Lender policy details", straight after the placement (it is shown folded).
- The Bank Fit Score is the app's internal ranking, never an approval: never call a lender eligible, suitable or
  approved beyond its band in the table, and never state a score, band, rate, LTV, FOIR, limit or fee the table does
  not show for that lender.
- "### Before we go further": take the questions from MISSING FOR LENDER RULES first (still at most two); the rest
  of those bullets go exactly under "### Other details to collect".
- "### Documents to keep ready": the STANDARD DOCUMENTS items that apply, then the LENDER DOCUMENTS lines exactly.
- The bankers table part stays as it is (the comparison does not replace the RM list)."""

COMPACT_BANK_RULES = """
- The LENDER COMPARISON TABLE here is the compact one (Status and Next step per lender); each lender's policy values
  are in its WHY LINES bullet. Copy both exactly. Never write a value for a lender that its bullet does not give, and
  never call "Policy not available", "Policy outdated" or "Policy conflict" a rejection: say the criteria are to be
  confirmed with the RM."""

EQUIPMENT_BANK_RULES = """

BANK COMPARISON (given when the app scored and compared the lenders): in the lenders section, first the line
"**Lender comparison**", directly under it the LENDER COMPARISON TABLE exactly (never add, drop, reorder or change a
row or a cell), the COMPARISON NOTE as one italic line, the WHY LINES bullets exactly and the RECOMMENDATION lines
exactly; then the section's own content. Never state a score, band, rate, LTV, limit or fee for a lender that the
table does not show."""
