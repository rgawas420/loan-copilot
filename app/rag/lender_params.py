"""Lender parameter sets for Document Chat eligibility (FOIR, LTV, LTC, minimum DSCR, caps, tenure …), versioned and
sourced, with a verification status:

  VERIFIED     an admin approved this exact version (Admin console > Document Chat > Lender parameters);
  PENDING      lender evidence from the formula masters (flyers, product pages, user-supplied policy pages), not
               confirmed as the lender's current policy;
  ILLUSTRATIVE the workbooks' example values; never presented as any lender's rule.

Claude never marks a set VERIFIED. A set is stored in Document Chat's database (app/services/doc_chat_store.py),
seeded from SEED below the first time it is read; an admin can approve, revoke, edit (a new version, back to
PENDING) or add sets. Only the numbers a lender's set states are used; anything else comes from the product's
illustrative defaults (app/rag/products.py), labelled as such in every answer."""
import logging
import re
from typing import Dict, List, Optional, Tuple

from app.rag.rules import rupees

log = logging.getLogger(__name__)

VERIFIED, PENDING, ILLUSTRATIVE = "VERIFIED", "PENDING", "ILLUSTRATIVE"
STATUSES = (VERIFIED, PENDING, ILLUSTRATIVE)
LABEL = {VERIFIED: "lender policy (verified by an admin)",
         PENDING: "lender evidence pending verification (not confirmed as current policy)",
         ILLUSTRATIVE: "illustrative example (not any lender's rule)"}

# The numbers a set may hold (fractions for shares, rupees for amounts, months for tenure).
PARAM_KEYS = {"foir": "fraction", "ltv": "fraction", "ltc": "fraction", "min_dscr": "times", "card_factor": "fraction",
              "recognition": "fraction", "rent_share": "fraction", "max_loan": "₹", "min_loan": "₹",
              "min_income": "₹ per month", "max_tenure_months": "months", "max_age_at_maturity": "years",
              "stock_margin": "fraction", "debtor_margin": "fraction", "valuation_haircut": "fraction"}
# Structured keys: "ltv_bands": [[upto ₹ or null, ltv], ...] (loan-size bands); "ltv_by_property": {type: ltv}.

_MS = "user-supplied all-bank HL/LAP policy compilation as on 14 Sept 2026"


def _s(id_, lender, product, params, status, source, notes="", segment="", collateral="", effective="2026-11-01"):
    return {"id": id_, "lender": lender, "product": product, "segment": segment, "collateral": collateral,
            "params": params, "status": status, "source": source, "notes": notes, "effective": effective}


SEED: List[dict] = [
    # ---- Home loan (HL master, Policy Evidence)
    _s("hl.bajaj.salaried", "Bajaj Housing Finance", "hl", {"foir": 0.80, "ltv": 0.90}, PENDING,
       f"{_MS}, flyer p54", "program-specific; validate currency", segment="salaried"),
    _s("hl.kotak", "Kotak Mahindra Bank", "hl", {}, PENDING, f"{_MS}, flyer p3",
       "FOIR up to 200% for self-employed under a special program: cannot be applied with the standard FOIR formula; "
       "manual review", segment="self-employed"),
    _s("hl.icici", "ICICI Bank", "hl", {"ltv_bands": [[3000000, 0.90], [7500000, 0.80], [None, 0.75]]}, PENDING,
       f"{_MS}, flyer p6", "LTV 90% up to 30L, 80% 30-75L, 75% above 75L; band basis to be verified"),
    _s("hl.bandhan.bt", "Bandhan Bank", "hl", {"ltv_bands": [[3000000, 0.90], [7500000, 0.80], [None, 0.75]]}, PENDING,
       f"{_MS}, flyer p83", "balance-transfer LTV bands; separate BT configuration", segment="balance transfer"),
    # ---- LAP (LAP master, Policy_Examples)
    _s("lap.kotak", "Kotak Mahindra Bank", "lap", {"ltv": 0.70}, PENDING, f"{_MS}, p24",
       "FOIR up to 200% in promotional material: manual review; residential / commercial / industrial"),
    _s("lap.godrej", "Godrej Prime", "lap",
       {"ltv_by_property": {"residential": 0.85, "commercial": 0.80, "industrial": 0.65}}, PENDING, f"{_MS}, p2",
       "FOIR up to 150%; booster conditional"),
    _s("lap.idfc", "IDFC FIRST Bank (Suvidha)", "lap",
       {"ltv_by_property": {"residential self occupied": 0.80, "commercial self occupied": 0.70,
                            "residential rented": 0.70, "commercial rented": 0.60}}, PENDING, f"{_MS}, p47",
       "income program varies"),
    _s("lap.chola", "Cholamandalam", "lap",
       {"ltv_by_property": {"residential": 0.70, "commercial self occupied": 0.65, "commercial rented": 0.60,
                            "industrial rented": 0.60}}, PENDING, f"{_MS}, p43", "income programs apply"),
    _s("lap.saraswat", "Saraswat Bank", "lap",
       {"ltv_by_property": {"residential": 0.80, "commercial": 0.70, "special": 0.65, "industrial": 0.60,
                            "na plot": 0.55}}, PENDING, f"{_MS}, p97", "independent underwriting"),
    _s("lap.yes.micro", "Yes Bank (Micro LAP)", "lap",
       {"ltv_by_property": {"residential": 0.75, "commercial": 0.65, "industrial": 0.60, "plot": 0.50}}, PENDING,
       f"{_MS}, p66", "income program varies"),
    # ---- Business loan (BL master, Lender Policy Pending): figures look mislabelled (audit §4.18), kept as notes
    _s("bl.kvb", "Karur Vysya Bank", "bl", {}, PENDING, "user-provided policy Oct 2026",
       "sheet says DSCR 1; up to 50L at 0.90, up to 25L at 0.80: the metric is unclear, check the source"),
    _s("bl.mas", "MAS Financial", "bl", {}, PENDING, "user-provided policy Oct 2026",
       "sheet says DSCR 0.6 (likely mislabelled); new-to-book 1 cr; debt/equity conditions"),
    _s("bl.protium", "Protium", "bl", {"foir": 0.85}, PENDING, "user-provided poster Sept 2026 p78",
       "GST BL: FOIR up to 85%; margins depend on industry", segment="GST program"),
    _s("bl.lnt", "L&T Finance", "bl", {}, PENDING, "user-provided Oct 2026", "income, GST and banking programs"),
    _s("bl.poonawalla", "Poonawalla Fincorp", "bl", {}, PENDING, "user-provided Oct 2026", "income/GST/ABB programs"),
    _s("bl.ratnaafin", "Ratnaafin", "bl", {}, PENDING, "user-provided Oct 2026", "income, GST, banking programs"),
    # ---- Machinery (Machinery master, Lender Policy Evidence; official pages)
    _s("mach.indian", "Indian Bank", "machinery", {"ltv": 0.85}, PENDING,
       "https://indianbank.bank.in/en/ind-equipment-wheels-ce-cv-scheme", "15% promoter margin; cash flows and DSCR"),
    _s("mach.idbi", "IDBI Bank", "machinery", {"ltv": 0.80, "max_loan": 50000000, "max_tenure_months": 84}, PENDING,
       "https://www.idbi.bank.in/idbi-equipment-finance.aspx", "new equipment only; 20% margin"),
    _s("mach.sbi", "State Bank of India", "ce", {"ltv": 0.80, "max_tenure_months": 72}, PENDING,
       "https://sbi.co.in/web/business/sme/sme-loans/sbi-construction-equipment-loan",
       "construction equipment for EPC/MDO contractors; 20% margin"),
    _s("mach.jkb", "J&K Bank", "ce", {"ltv": 0.85}, PENDING, "https://jkb.bank.in/construction-equipment-finance",
       "15% margin; up to 90% for certain existing borrowers (conditional)"),
    _s("mach.iob", "Indian Overseas Bank", "machinery", {"ltv": 0.80, "max_tenure_months": 72}, PENDING,
       "https://www.iob.bank.in/en/IOB-MSME-Machinery", "new machinery only; existing relationship required"),
    _s("mach.union", "Union Bank of India", "machinery", {}, PENDING,
       "https://www.unionbankofindia.bank.in/en/details/union-equipment-finance",
       "5-10% minimum margin by scheme: no single LTV"),
    _s("mach.indusind", "IndusInd Bank", "machinery", {"ltv": 0.80}, PENDING,
       "IndusInd MSME policy guidelines PDF (official)", "20% promoter margin; vintage requirements"),
    _s("mach.abc", "Aditya Birla Capital", "machinery", {"max_loan": 35000000}, PENDING,
       "user-supplied HL/LAP policy compilation p50", "promotional flyer; up to 3.5 cr; ABB up to 1 cr; LTV not stated"),
    # ---- CV (CV master, Policy Matrix: illustrative placeholders)
    _s("cv.sample.new", "Sample (illustrative)", "cv", {"ltv": 0.85, "foir": 0.60, "min_dscr": 1.25,
                                                        "max_tenure_months": 60, "max_age_at_maturity": 12,
                                                        "max_loan": 5000000}, ILLUSTRATIVE,
       "CV master, Policy Matrix row 2", "do not publish as lender policy", segment="new CV"),
    _s("cv.sample.used", "Sample (illustrative)", "cv", {"ltv": 0.70, "foir": 0.50, "min_dscr": 1.30,
                                                         "max_tenure_months": 36, "max_age_at_maturity": 10,
                                                         "max_loan": 2500000}, ILLUSTRATIVE,
       "CV master, Policy Matrix row 3", "do not publish as lender policy", segment="used CV"),
]


# ------------------------------------------------------------------ reading
def all_sets() -> List[dict]:
    """Every set (seeded on first read). Falls back to SEED when the store cannot be read."""
    try:
        from app.services import doc_chat_store as store
        return store.lender_param_sets(SEED)
    except Exception as e:                                # no store: the seed, as seeded (nothing verified)
        log.warning("lender parameters unreadable: %s", type(e).__name__)
        return [dict(s, version=1) for s in SEED]


def _norm(s: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9 ]", " ", (s or "").lower()).split())


def _matches(lender: str, name: str) -> bool:
    a, b = _norm(lender), _norm(name)
    if not a or not b:
        return False
    stop = {"bank", "ltd", "limited", "finance", "financial", "housing", "capital", "the", "of", "india"}
    ta, tb = set(a.split()) - stop, set(b.split()) - stop
    return a in b or b in a or bool(ta and ta <= tb) or bool(tb and tb <= ta)


def find(lender: Optional[str], product: str, segment: Optional[str] = None) -> Optional[dict]:
    """The lender's set for the product (the segment's when several), or None. ILLUSTRATIVE sets are never a lender's."""
    if not lender:
        return None
    sets = [s for s in all_sets() if s["product"] == product and s["status"] != ILLUSTRATIVE
            and _matches(lender, s["lender"])]
    if not sets:
        return None
    if segment and len(sets) > 1:
        seg = [s for s in sets if s.get("segment") and _matches(segment, s["segment"])]
        if seg:
            sets = seg
    sets.sort(key=lambda s: (s["status"] != VERIFIED, bool(s.get("segment"))))
    return sets[0]


def ltv_for_property(params: dict, property_type: Optional[str]) -> Optional[Tuple[float, str]]:
    """(LTV, matched type) from ltv_by_property, the most specific key the property type contains."""
    table = params.get("ltv_by_property") or {}
    if not table or not property_type:
        return None
    p = _norm(property_type)
    hits = [(k, v) for k, v in table.items() if all(w in p.split() for w in _norm(k).split())]
    if not hits:
        return None
    k, v = max(hits, key=lambda kv: len(kv[0]))
    return v, k


def ltv_band_cap(value: float, bands: list) -> Tuple[float, str]:
    """The largest loan L with L ≤ ltv(L) × value under loan-size LTV bands [[upto, ltv], ...] (upto None = above)."""
    lo, best, why = 0.0, 0.0, ""
    for upto, ltv in bands:
        x = value * ltv if upto is None else min(upto, value * ltv)
        if x > lo and x > best:
            best, why = x, f"{ltv * 100:g}% band" + (f" up to {rupees(upto)}" if upto else " (top band)")
        lo = upto if upto is not None else lo
    return best, why


def validate(params: dict) -> List[str]:
    """Problems with a set's numbers (for the admin's edits)."""
    bad = []
    for k, v in (params or {}).items():
        if k == "ltv_bands":
            if not isinstance(v, list) or not all(isinstance(b, list) and len(b) == 2 and 0 < b[1] <= 1 for b in v):
                bad.append("ltv_bands must be [[up to ₹ or null, LTV 0-1], ...]")
        elif k == "ltv_by_property":
            if not isinstance(v, dict) or not all(isinstance(x, (int, float)) and 0 < x <= 1 for x in v.values()):
                bad.append("ltv_by_property must map a property type to an LTV between 0 and 1")
        elif k not in PARAM_KEYS:
            bad.append(f"unknown parameter {k}")
        elif not isinstance(v, (int, float)) or v < 0:
            bad.append(f"{k} must be a number, 0 or more")
        elif PARAM_KEYS[k] == "fraction" and v > 1 and k != "foir":
            bad.append(f"{k} is a share: give 0.8 for 80%")
        elif k == "foir" and v > 2:
            bad.append("foir above 200% is a special program, not a FOIR")
    return bad
