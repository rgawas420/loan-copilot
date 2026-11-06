"""Lender Preference Rules: the order of lenders inside an eligibility band.

Eligibility comes first and is never touched here: results keep their status, and a lender never leaves its band. A
rule only says which lenders come first inside a band (app/intelligence/bands.py), as named lenders and / or lender
types in order. Lenders it does not list come last in their band. There are no scores: a weight on something unknown
would be an invented number, and payout is not a ranking factor.

A lender's type comes from the institutions registry, and only once an admin has confirmed it: an unconfirmed type is
treated as unknown, never guessed. With a rule, lenders the rule puts level are ordered by name, so New Chat, Document
Chat and a recommendation agree. With no rule, each flow keeps its own order inside the bands.

Only AI_ENGINE=on does anything here."""
import logging
import re
from dataclasses import dataclass, replace
from typing import Dict, List, Optional, Tuple

from app.intelligence import bands, context, rule_store

log = logging.getLogger(__name__)

_BY_FIT = "by how well each program fits"
_RANGES = (("amount", "amount"), ("credit_score", "credit_score"), ("income", "income"), ("tenure", "tenure"))


@dataclass
class CaseFacts:
    product: str = ""
    customer_profile: str = ""
    property_type: str = ""
    location: str = ""
    amount: Optional[float] = None
    credit_score: Optional[float] = None
    income: Optional[float] = None
    tenure: Optional[float] = None


def _years(value) -> Optional[float]:
    from app.rag.eligibility import num
    n = num(value)
    return round(n / 12, 2) if n is not None and re.search(r"month", str(value), re.I) else n


def facts_of(case: dict) -> CaseFacts:
    """The details rules match on, from a full case (the keys the rules engine reads)."""
    from app.rag.eligibility import monthly_income, num
    from app.rag.rules import property_category, property_text
    raw = str(case.get("cibil") or "")
    return CaseFacts(case.get("loan_type") or "", case.get("profile") or "", property_category(property_text(case)) or "",
                     " ".join(str(case.get("property_location") or "").split()), num(case.get("loan_amount")) or None,
                     None if raw.lower().startswith("not") else num(raw), monthly_income(case)[0],
                     _years(case.get("tenure")))


def _matches(cond: dict, f: CaseFacts) -> bool:
    for key, value in (("products", f.product), ("customer_profiles", f.customer_profile),
                       ("property_types", f.property_type)):
        if cond[key] and value not in cond[key]:
            return False
    if cond["locations"] and f.location.lower() not in [x.lower() for x in cond["locations"]]:
        return False
    for key, attr in _RANGES:                     # a range is a condition: an unknown value does not meet it
        lo, hi, v = cond[f"{key}_min"], cond[f"{key}_max"], getattr(f, attr)
        if (lo is not None or hi is not None) and (v is None or (lo is not None and v < lo) or (hi is not None and v > hi)):
            return False
    return True


def _specificity(cond: dict) -> int:
    lists = sum(bool(cond[k]) for k in ("products", "customer_profiles", "property_types", "locations"))
    return lists + sum(cond[f"{k}_min"] is not None or cond[f"{k}_max"] is not None for k, _ in _RANGES)


def choose(facts: CaseFacts, rules: List[dict]) -> Optional[dict]:
    """The rule for a case: the most conditions set, then priority, then the newest version."""
    found = [r for r in rules if _matches(r["spec"]["conditions"], facts)]
    return max(found, key=lambda r: (_specificity(r["spec"]["conditions"]), r["spec"]["priority"], r["version"], r["id"]),
               default=None)


def _key(name: str) -> str:
    from app.services.banker_directory import canonical_lender, key
    return key(canonical_lender(name)[0])


def confirmed_types() -> Dict[str, str]:
    """Lender key -> type, for the institutions an admin has confirmed (their aliases too)."""
    from app.services import institutions
    out = {}
    for i in institutions.listing():
        if i["type_checked"] and i["type"] != "Unclassified":
            for name in [i["name"], *i["aliases"]]:
                out.setdefault(_key(name), i["type"])
    return out


def _position(spec: dict, lender: str, types: Dict[str, str]) -> int:
    k, named, order = _key(lender), [_key(n) for n in spec["lenders"]], spec["lender_types"]
    if k in named:
        return named.index(k)
    kind = types.get(k)
    return len(named) + (order.index(kind) if kind in order else len(order))


def arrange(items: List, band_of, name_of, rule: Optional[dict], types: Optional[Dict[str, str]] = None) -> List:
    """Band first; then the rule's order, then the name. No rule: the given order stays inside each band."""
    def rank(x):
        band = bands.BANDS.index(band_of(x))
        return (band, _position(rule["spec"], name_of(x), types or {}), name_of(x).lower()) if rule else (band,)
    return sorted(items, key=rank)


def note(rule: Optional[dict], within: str) -> str:
    """What the partner is told about the order."""
    first = "Lenders are grouped by eligibility first (Eligible, Conditional, Not verified, Not eligible). "
    if rule:
        return first + (f"Inside each group the order is 9paisa's own preference (rule v{rule['version']}), "
                        "not the lenders' terms or any sign of approval.")
    return first + f"Inside each group they are {within}."


@dataclass
class Plan:
    rule: Optional[dict]
    note: str

    def trace(self) -> dict:
        r = self.rule
        return {"rule_versions": {r["id"]: r["version"]}, "name": r["name"]} if r else {}


def _rule_for(facts: CaseFacts) -> Tuple[Optional[dict], Dict[str, str]]:
    try:
        rule = choose(facts, rule_store.in_force(rule_store.LENDER))
        return rule, (confirmed_types() if rule else {})
    except Exception:
        log.exception("Lender preference rules failed; ordering by eligibility only")
        return None, {}


def for_chat(fields: Dict[str, str], match, results: List[dict], inferred: bool = False):
    """(match, results, plan) for a chat customer: the same lenders and bankers in band-then-preference order. Only the
    shown bankers move; "Show more bankers" pages the rest of the RM lists as before. (match, results, None) unless on.
    inferred: the customer's figures were read from documents, so nobody can be better than Conditional yet."""
    if context.mode() != context.ON:
        return match, results, None
    from app.rag import lender_eligibility as le
    rule, types = _rule_for(facts_of({**le.case_from_profile(fields), "tenure": fields.get("tenure")}))
    found = {r["lender"]: bands.of_result(r, fields) for r in results}
    if inferred:
        found = {k: replace(b, band=bands.CONDITIONAL) if b.band == bands.ELIGIBLE else b for k, b in found.items()}
    out = []
    for r in results:
        b = found[r["lender"]]
        silent = b.band == bands.NOT_VERIFIED and r["outcome"] != le.NO_POLICY     # passed, but says nothing on the property
        out.append({**r, "band": b.band, **({"outcome": le.MISSING, "label": "Unverified - rules do not cover this property",
                                             "missing": b.reasons} if silent else {})})
    out = arrange(out, lambda r: r["band"], lambda r: r["lender"], rule, types)
    place = {r["lender"]: i for i, r in enumerate(out)}
    if match is not None:
        match = replace(match, top=sorted(match.top, key=lambda b: place.get(b.lender, len(place))))
    return match, out, Plan(rule, note(rule, "by RM availability in the knowledge base (newest list first)"))


def for_programs(results: List[dict], case: dict) -> Tuple[List[dict], Optional[Plan]]:
    """Rules-engine results for a full case, in band-then-preference order. Unchanged unless on."""
    if context.mode() != context.ON or not results:
        return results, None
    rule, types = _rule_for(facts_of(case))
    band = {id(r): bands.for_program(r, case).band for r in results}
    ordered = arrange(results, lambda r: band[id(r)], lambda r: r["lender"], rule, types)
    return ordered, Plan(rule, note(rule, _BY_FIT))


def plan_for(case: dict) -> Optional[Plan]:
    """The rule and the note for a full case, without its results. None unless on."""
    if context.mode() != context.ON:
        return None
    rule = _rule_for(facts_of(case))[0]
    return Plan(rule, note(rule, _BY_FIT))
