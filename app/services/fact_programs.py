"""Lender programs for the rules engine (app/rag/rules.py), built from APPROVED policy facts, so lender matching can
rank lenders whose rules nobody has written by hand yet.

Written to <POLICY_DIR>/approved_facts.yaml after facts are approved or deleted, and at startup. The rules are
deliberately cautious, because a wrong rule is worse than none (a false "Policy Match", or a lender wrongly shown
as "Not Suitable"):

  - a value is used only when it applies to everyone, or to a customer profile (salaried / self-employed);
    a value for a property type, program, city or amount band ("Residential 70%", "Income Program") is not
    used: those need a hand-written rule, and are listed in the report;
  - a regulator's value (a ceiling for every lender, e.g. an RBI LTV cap), a value only a public third-party source
    supports, and a value for one loan-amount slab are not used either;
  - a fact with two different values for the same customers is not used (the report says so);
  - a value that cannot be read as a number is not used;
  - a program needs a minimum CIBIL and at least two other criteria (FOIR, LTV, income, loan amount, age);
  - when values differ by profile, a program is written only if every profile is covered (a salaried-only
    program would fail every self-employed customer);
  - a lender and loan type with a hand-written policy file keeps it: nothing is generated for it.
One lender written several ways ("DBS Bank India" / "DBS Bank India Ltd", a known bank's aliases) is one lender:
its facts are read together, so its rules are neither split over two programs nor checked against each other only
in part. A category that means every customer ("Everyone", "All") or salaried customers ("SAL") is read as such.
"""
from collections import Counter
import logging
import re
from datetime import date
from typing import Dict, List, Optional, Tuple

import yaml

from app.core.config import get_settings

log = logging.getLogger(__name__)
FILE_NAME = "approved_facts.yaml"
SALARIED, SELF = "Salaried", "Self-Employed"
PROFILE_LISTS = {SALARIED: ["Salaried"], SELF: ["Self-Employed Professional", "Self-Employed Business"]}
CRITERIA = ("foir", "max_ltv", "min_monthly_income", "amount", "age",
            # the business loans' own criteria (a project or MSME lender rarely states a FOIR or income floor)
            "min_dscr", "min_promoter_share", "max_ltv_by_condition", "max_asset_age_at_maturity")


# ------------------------------------------------------------------ reading values
def _pcts(v: str) -> List[float]:
    return [float(x) for x in re.findall(r"(\d+(?:\.\d+)?)\s*%", v or "")]


def _one(values: List[float]) -> Optional[float]:
    return values[0] if values and len(set(values)) == 1 else None


def _amounts(v: str) -> List[float]:
    from app.rag.eligibility import num
    parts = re.split(r"\s+to\s+|\s*[-–—]\s*|/", v or "", flags=re.I)
    return [x for x in (num(p) for p in parts) if x is not None and x >= 1000]


_LISTS = {"property_types": "property_types_allowed", "property_excluded": "property_types_excluded",
          "locations": "locations_allowed", "locations_excluded": "locations_excluded"}


def _names(fact: str, value: str) -> tuple:
    """The listed property types or places, sorted. A property type the app does not know makes the value unreadable."""
    from app.rag.policies import PROPERTY_CATEGORIES
    names = [" ".join(x.split()) for x in re.split(r"[,;/|]|\band\b", value or "") if x.strip()]
    if fact.startswith("property"):
        known = {c.lower(): c for c in PROPERTY_CATEGORIES}
        if any(n.lower() not in known for n in names):
            return ()
        names = [known[n.lower()] for n in names]
    return tuple(sorted(set(names)))


# ---- 21-point checklist facts (policy_facts.FACT_FORMATS). Each reader returns {} for a value it cannot read
# safely: an unread value is reported and never becomes a rule.
def _int_in(v: str, lo: int, hi: int) -> Optional[int]:
    nums = [int(x) for x in re.findall(r"(?<![\d.])(\d+)(?![\d.])", v or "")]
    return nums[0] if len(nums) == 1 and lo <= nums[0] <= hi else None


def _yes_no(v: str) -> Optional[bool]:
    t = " ".join((v or "").lower().split())
    if re.fullmatch(r"(yes|y|allowed|accepted|mandatory|required|compulsory)\b.*", t):
        return True
    if re.fullmatch(r"(no|n|not allowed|not accepted|not required|nil)\b.*", t):
        return False
    return None


def _pick(v: str, vocab: Dict[str, str]) -> tuple:
    """Items of a list, each mapped to the app's word for it; one unknown item makes the whole value unreadable."""
    items = [" ".join(x.split()).lower() for x in re.split(r"[,;/|]|\band\b|\bor\b", v or "") if x.strip()]
    out = []
    for it in items:
        hit = next((word for pat, word in vocab.items() if re.fullmatch(pat, it)), None)
        if hit is None:
            return ()
        out.append(hit)
    return tuple(sorted(set(out)))


_METHODS = {r"itr|income tax returns?|itr based": "ITR", r"bank(ing)?( statement)?( surrogate)?|banking surrogate": "Banking surrogate",
            r"gst( returns?)?( surrogate)?|gst surrogate": "GST surrogate", r"other( program)?|cash ?flow|field( assessment)?": "Other program"}
_FACILITY = {r"tl|term loan": "TL", r"cc|cash credit": "CC", r"od|overdraft": "OD"}
_CONSTITUTION = {r"(sole )?proprietor(ship)?": "Proprietorship", r"partnership( firm)?": "Partnership",
                 r"llp|limited liability partnership": "LLP", r"pvt\.? ?ltd\.?|private limited( company)?": "Private Limited",
                 r"public limited( company)?|ltd\.?": "Public Limited"}
_OCCUPANCY = {r"self[- ]?occupied|owner[- ]?occupied": "Self-occupied", r"rented|let out|leased": "Rented", r"vacant": "Vacant"}
_EMPLOYER = {r"listed": "Listed", r"unlisted": "Unlisted", r"mnc|multinational": "MNC",
             r"govt\.?|government|psu": "Government", r"other(s)?": "Other"}
_OBLIGATIONS = {r"emis?|existing emis?|loans?": "emi", r"credit card( dues| payments)?|card dues": "card_dues"}


def _pins(v: str) -> tuple:
    items = [x.strip() for x in re.split(r"[,;/|\s]+", v or "") if x.strip()]
    return tuple(sorted(set(items))) if items and all(re.fullmatch(r"\d{2,6}", x) for x in items) else ()


def _ownership(v: str) -> dict:
    t = (v or "").lower()
    if re.search(r"case[- ]to[- ]case|deviation|waiv", t):
        return {"ownership_proof_required": True, "ownership_proof_waivable": True}
    yn = _yes_no(v)
    return {} if yn is None else {"ownership_proof_required": yn}


def _valuation(v: str) -> dict:
    t = (v or "").lower()
    if re.search(r"lower|lesser|min", t):
        return {"valuation_basis": "lower_of"}
    if re.search(r"valuation|market", t):
        return {"valuation_basis": "valuation"}
    if re.search(r"purchase|agreement|invoice", t):
        return {"valuation_basis": "purchase"}
    return {}


def _insurance(v: str) -> dict:
    t = (v or "").lower()
    word = "compulsory" if re.search(r"compulsory|mandatory|required", t) and "not required" not in t else \
        "optional" if "optional" in t else "none" if re.search(r"\bnone\b|not required|\bno\b", t) else None
    return {"insurance": word} if word else {}


def _receipts(v: str) -> dict:
    """Yearly gross receipts; a monthly figure is not read (the checkpoint is a yearly minimum)."""
    from app.rag.eligibility import num
    if re.search(r"month|p\.?\s?m\b", v or "", re.I):
        return {}
    n = num(v)
    return {"min_gross_receipts": n} if n is not None and n >= 10_000 else {}


def _listed(field, vocab):
    return lambda v: ({field: _pick(v, vocab)} if _pick(v, vocab) else {})


_CHECKLIST = {
    "age_at_maturity": lambda v: {"age_max_at_maturity": n} if (n := _int_in(v, 40, 90)) else {},
    "pins": lambda v: {"pins_allowed": p} if (p := _pins(v)) else {},
    "pins_excluded": lambda v: {"pins_excluded": p} if (p := _pins(v)) else {},
    "ownership_proof": _ownership,
    "overdue_6m": lambda v: {"overdue_6m_max_count": n} if (n := _int_in(v, 0, 12)) is not None else {},
    "max_dpd": lambda v: {"overdue_max_dpd": n} if (n := _int_in(v, 0, 180)) is not None else {},
    "enquiries_6m": lambda v: {"enquiries_6m_max": n} if (n := _int_in(v, 0, 30)) is not None else {},
    "foir_income_basis": lambda v: ({"foir_income_basis": "gross"} if re.fullmatch(r"\s*gross\b.*", (v or "").lower())
                                    else {"foir_income_basis": "net"} if re.fullmatch(r"\s*(net|in[- ]hand|take[- ]home)\b.*", (v or "").lower())
                                    else {}),
    "foir_obligations": _listed("foir_obligations_counted", _OBLIGATIONS),
    "assessment_methods": _listed("assessment_methods", _METHODS),
    "facility_types": _listed("facility_types", _FACILITY),
    "renewal": lambda v: {"renewal_months": n} if (n := _int_in(v, 1, 60)) else {},
    "insurance": _insurance,
    "salary_credits": lambda v: {"min_salary_credits": n} if (n := _int_in(v, 1, 24)) else {},
    "constitutions": _listed("constitutions_allowed", _CONSTITUTION),
    "qualifications": lambda v: ({"qualifications_accepted": q} if (q := tuple(sorted({" ".join(x.split()) for x in
                                  re.split(r"[,;/|]", v or "") if x.strip()}))) else {}),
    "gross_receipts": lambda v: _receipts(v),
    "occupancy": _listed("occupancy_allowed", _OCCUPANCY),
    "valuation_basis": _valuation,
    "employer_categories": _listed("employer_categories", _EMPLOYER),
    "bt_app_loans": lambda v: {"bt_app_loans": yn} if (yn := _yes_no(v)) is not None else {},
    "bt_credit_card": lambda v: {"bt_credit_card": yn} if (yn := _yes_no(v)) is not None else {},
}


# ---- the four business loans (NEW_LOAN_TYPES.md). Same rule: a value not read safely never becomes a rule.
_UDYAM = {r"micro": "Micro", r"small": "Small", r"medium": "Medium"}
_CONDITION = {"new": "New", "used": "Used", "second hand": "Used", "second-hand": "Used", "pre-owned": "Used",
              "refurbished": "Refurbished"}


def _dscr(v: str) -> dict:
    nums = [float(x) for x in re.findall(r"(?<![\d.])(\d+(?:\.\d+)?)(?![\d.])", v or "")]
    return {"min_dscr": nums[0]} if len(nums) == 1 and 1.0 <= nums[0] <= 3.0 else {}


def _share(v: str) -> dict:
    p = _one(_pcts(v))
    return {"min_promoter_share": round(p / 100, 4)} if p is not None and 0 < p < 100 else {}


def _ltv_by_condition(v: str) -> dict:
    """'New 85%, Used 65%' -> ((New, 0.85), (Used, 0.65)); one part not read makes the whole value unread."""
    out = {}
    for part in [x.strip().lower() for x in re.split(r"[,;/|]", v or "") if x.strip()]:
        m = re.fullmatch(r"(new|used|second[- ]hand|pre-owned|refurbished)\s*(?:machines?|equipment|assets?)?\s*[:=-]?\s*"
                         r"(?:up ?to\s*)?(\d+(?:\.\d+)?)\s*%", part)
        if not m or not 0 < float(m.group(2)) <= 100:
            return {}
        cond = _CONDITION[m.group(1)]
        if cond in out and out[cond] != float(m.group(2)) / 100:
            return {}
        out[cond] = round(float(m.group(2)) / 100, 4)
    return {"max_ltv_by_condition": tuple(sorted(out.items()))} if out else {}


_CHECKLIST.update({
    "min_dscr": _dscr,
    "min_promoter_share": _share,
    "ltv_by_condition": _ltv_by_condition,
    "max_asset_age": lambda v: {"max_asset_age_at_maturity": n} if (n := _int_in(v, 1, 40)) else {},
    "cgtmse_accepted": lambda v: {"cgtmse_accepted": yn} if (yn := _yes_no(v)) is not None else {},
    "udyam_classes": _listed("udyam_classes", _UDYAM),
})


def parse(fact: str, value: str) -> Dict[str, float]:
    """Program fields for one fact value; {} when the value cannot be read safely."""
    if fact in _LISTS:
        names = _names(fact, value)
        return {_LISTS[fact]: names} if names else {}
    v = value or ""
    if fact == "min_cibil":
        scores = [int(x) for x in re.findall(r"(?<!\d)([3-9]\d{2})(?!\d)", v)]
        return {"min_cibil": max(scores)} if scores else {}
    if fact in ("foir", "ltv"):
        p = _one(_pcts(v))
        return {"foir" if fact == "foir" else "max_ltv": round(p / 100, 4)} if p is not None and 0 < p <= 100 else {}
    if fact == "roi":
        p = [x for x in _pcts(v) if 4 <= x <= 40]
        if not p:
            return {}
        out = {"roi": max(p)}                                     # the higher rate: the cautious EMI
        if len(set(p)) >= 2:                                      # a range: also the lender term (checkpoint 10)
            out.update(roi_min=min(p), roi_max=max(p))
        return out
    if fact in _CHECKLIST:
        return _CHECKLIST[fact](v)
    if fact == "max_amount":
        a = _amounts(v)
        return {"amount_max": max(a)} if a else {}
    if fact == "min_amount":
        a = _amounts(v)
        return {"amount_min": min(a)} if a else {}
    if fact == "min_income":
        from app.rag.eligibility import num
        n = num(v)
        if n is None or n < 1000:
            return {}
        return {"min_monthly_income": round(n / 12) if re.search(r"annual|year|p\.?\s?a\b|lpa", v, re.I) else n}
    if fact == "age":
        ages = [int(x) for x in re.findall(r"(?<!\d)(1[89]|[2-7]\d|80)(?!\d)", v)]
        if len(ages) >= 2:
            return {"age_min": min(ages), "age_max": max(ages)}
        if len(ages) == 1:
            if re.search(r"max|upto|up to|below|less", v, re.I):
                return {"age_max": ages[0]}
            if re.search(r"min|\+|above|at least", v, re.I):
                return {"age_min": ages[0]}
        return {}
    if fact == "tenure":
        nums = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", v)]
        if not nums:
            return {}
        if re.search(r"day", v, re.I):
            return {"tenure_years": round(max(nums) / 365, 2)}
        if re.search(r"month", v, re.I):
            return {"tenure_years": round(max(nums) / 12, 2)}
        return {"tenure_years": max(nums)} if re.search(r"year|yr", v, re.I) and max(nums) <= 40 else {}
    return {}


_EVERYONE = re.compile(r"^(everyone|everybody|all|all customers|all profiles|all applicants|any|any profile|general|"
                       r"both|salaried\s*(?:&|and|/)\s*self[- ]employed|self[- ]employed\s*(?:&|and|/)\s*salaried)$")


def profile_of(condition: str) -> Optional[str]:
    """Salaried / Self-Employed for a profile condition, "" for none (or every customer), None for another kind of
    condition."""
    c = " ".join((condition or "").strip().lower().split())
    if not c or _EVERYONE.match(c):
        return ""
    if re.search(r"self|business|professional|\bsenp\b|\bsep\b|non[- ]salar", c):
        return SELF
    if re.search(r"salar|\bsal\b", c):
        return SALARIED
    return None


_FILLER = re.compile(r"^(the|ltd|limited|pvt|private|co|company|india|and)$")


def lender_group(name: str) -> str:
    """One key for one lender however it is written: a known bank by its canonical name (banker_directory), any
    other by its words without corporate filler ("DBS Bank India Ltd" -> "dbs bank"). For other names the words
    that tell lenders apart (Housing, Finance, Capital) are kept; a known bank follows the app's lender list
    (app/rag/entities.py), as the banker directory and questions do."""
    from app.services.banker_directory import canonical_lender, key
    canon, known = canonical_lender(name or "")
    if known:
        return "bank:" + key(canon)
    words = re.findall(r"[a-z0-9]+", (name or "").lower().replace("&", " and "))
    return "name:" + (" ".join(w for w in words if not _FILLER.match(w)) or key(name))


def _display(spellings: Counter) -> str:
    from app.services.banker_directory import canonical_lender
    name = sorted(spellings.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
    canon, known = canonical_lender(name)
    return canon if known else name


# ------------------------------------------------------------------ building programs
def _fields(rows: List[dict], issues: List[str], label: str, conflict=None) -> Dict[str, float]:
    """Merged program fields from rows of one profile group; a field with conflicting values is dropped (and passed
    to conflict(field), so the lender shows POLICY_CONFLICT rather than a rule-less match: lender_status)."""
    seen: Dict[str, set] = {}
    for r in rows:
        got = parse(r["fact"], r["value"])
        if not got:
            issues.append(f"{label}: could not read {r['fact']} '{r['value']}'")
        for k, v in got.items():
            seen.setdefault(k, set()).add(v)
    out = {}
    for k, vals in seen.items():
        if len(vals) == 1:
            out[k] = vals.pop()
        else:
            issues.append(f"{label}: {k} has different values {sorted(vals)}; not used")
            if conflict:
                conflict(k)
    return out


def _criteria(f: Dict[str, float]) -> int:
    return sum(1 for c in CRITERIA if (c == "amount" and ("amount_max" in f or "amount_min" in f))
               or (c == "age" and ("age_min" in f or "age_max" in f)) or (c == "max_ltv" and "ltv_slabs" in f)
               or c in f)


def _is_slab(f: dict) -> bool:
    return f.get("amount_min") is not None or f.get("amount_max") is not None


SLAB_STEP = 1000          # "up to ₹30 lakh" then "₹30,00,001 to ₹75 lakh": slabs that meet within this join up


def _ltv_slabs(rows: List[dict], issues: List[str], label: str, conflict=None) -> Optional[list]:
    """[[upto amount or None, LTV], ...] from LTV facts for loan-amount slabs (BANK_COMPARE=on), or None. Used only
    when the slabs start at zero and join up without a gap or an overlap, one value each: a slab table with a hole
    would leave some loan amounts with a wrong limit."""
    by: Dict[tuple, set] = {}
    for r in rows:
        p = _one(_pcts(r["value"]))
        if p is None or not 0 < p <= 100:
            issues.append(f"{label}: could not read ltv '{r['value']}' for a loan-amount slab")
            continue
        by.setdefault((r.get("amount_min"), r.get("amount_max")), set()).add(round(p / 100, 4))
    if not by:
        return None
    if any(len(v) > 1 for v in by.values()):
        issues.append(f"{label}: LTV slabs give different values for the same slab; not used")
        if conflict:
            conflict("ltv_slabs")
        return None
    order = sorted(by, key=lambda s: (s[1] is None, s[1] or 0, s[0] or 0))
    prev = 0.0
    for i, (lo, hi) in enumerate(order):
        start = prev if lo is None else lo        # "up to ₹75 lakh" after "up to ₹30 lakh": the slab in between
        if not prev <= start <= prev + SLAB_STEP or (hi is not None and hi <= start) or \
                (hi is None and i != len(order) - 1):
            issues.append(f"{label}: LTV slabs do not start at zero or do not join up (a gap or an overlap); "
                          "not used")
            return None
        prev = hi or 0.0
    return [[hi, by[(lo, hi)].pop()] for lo, hi in order]


def _add_slabs(f: Dict[str, object], rows: List[dict], issues: List[str], label: str, conflict=None):
    slabs = _ltv_slabs(rows, issues, label, conflict) if rows else None
    if slabs:
        f["ltv_slabs"] = slabs


def _qualifies(f: Dict[str, float]) -> bool:
    return "min_cibil" in f and _criteria(f) >= 2


_INT_FIELDS = ("min_cibil", "age_min", "age_max", "overdue_6m_max_count", "overdue_max_dpd", "enquiries_6m_max",
               "renewal_months", "min_salary_credits", "max_asset_age_at_maturity")
_DICT_FIELDS = ("max_ltv_by_condition",)          # kept as sorted (key, value) pairs while values are compared


def _program(lender: str, loan_type: str, fields: Dict[str, float], profiles: Optional[List[str]], n: int,
             verified: Optional[str]) -> dict:
    from app.services.banker_directory import key
    suffix = f"-{key(profiles[0])[:8]}" if profiles else ""
    p = {"id": f"facts-{key(lender)}-{key(loan_type)}{suffix}", "lender": lender,
         "name": f"{loan_type}{' - ' + ('Salaried' if profiles == PROFILE_LISTS[SALARIED] else 'Self-employed') if profiles else ''}"
                 " (from approved policy facts)",
         "loan_type": loan_type, "source": f"Approved policy facts ({n})"}
    if profiles:
        p["profiles"] = profiles
    for k, v in fields.items():
        p[k] = dict(v) if k in _DICT_FIELDS else list(v) if isinstance(v, tuple) else int(v) if k in _INT_FIELDS else v
    if verified:
        p["policy_last_verified"] = verified
    return p


def build(facts: List[dict], hand_written: set, conflicts: Optional[Dict[Tuple[str, str], set]] = None
          ) -> Tuple[List[dict], List[str]]:
    """(programs, report lines) from approved facts in force. hand_written: (lender key, loan type) pairs that
    already have a policy file. conflicts, when given, collects {(lender, loan type): {field, ...}}: the fields left
    out because two approved values disagree for the same customers."""
    from app.intelligence import bank_case
    from app.rag.questionnaire import product_types
    from app.services import policy_facts
    from app.services.banker_directory import key
    LOAN_TYPES = product_types()                 # the new business types too, with NEW_LOAN_TYPES=on
    bank_on = bank_case.is_on()                  # LTV slabs and approval dates (BANK_RECOMMENDATION_AUDIT.md 5, 6)
    groups: Dict[Tuple[str, str], List[dict]] = {}
    spellings: Dict[Tuple[str, str], Counter] = {}
    report = []
    for f in facts:
        if f["fact"] in ("payout", "documents", "processing_fee"):
            continue
        if f["fact"] == "cgtmse_ceiling":            # a scheme figure (business_figures.cgtmse_ceiling), not a rule
            continue
        label = f"{f['lender']} / {f['product'] or 'no product'}: {f['fact']} '{f['value']}'"
        if f.get("source_type") == policy_facts.REGULATOR:
            report.append(f"{label} is a regulator's ceiling, not this lender's own limit; not used as a rule")
            continue
        if f.get("source_type") == policy_facts.PUBLIC:
            report.append(f"{label} comes from a public (non-official) source only; not used as a rule")
            continue
        if _is_slab(f) and not (bank_on and f["fact"] == "ltv"):
            report.append(f"{label} applies to one loan-amount slab; add it as a hand-written rule")
            continue
        g = (lender_group(f["lender"]), f["product"])
        groups.setdefault(g, []).append(f)
        spellings.setdefault(g[0], Counter())[f["lender"]] += 1   # per lender: one name for all its loan types
    programs = []
    named = sorted(((_display(spellings[g[0]]), g[1]), g) for g in groups)
    for (lender, product), g in named:
        rows = groups[g]
        label = f"{lender} / {product or 'no product'}"
        here = sorted({r["lender"] for r in rows})
        if len(here) > 1 or here != [lender]:
            report.append(f"{label}: written as {', '.join(here)}; read as one lender")
        if product not in LOAN_TYPES:
            report.append(f"{label}: not a questionnaire loan type; not built")
            continue
        if any(x in hand_written for x in [(key(n), product) for n in [lender, *here]] + [(g[0], product)]):
            report.append(f"{label}: has a hand-written policy file; not built")
            continue
        issues: List[str] = []
        clash = (lambda k, _g=(lender, product): conflicts.setdefault(_g, set()).add(k)) if conflicts is not None else None
        by_profile: Dict[str, List[dict]] = {"": [], SALARIED: [], SELF: []}
        slab_by: Dict[str, List[dict]] = {"": [], SALARIED: [], SELF: []}      # LTV slabs (BANK_COMPARE=on only)
        for r in rows:
            prof = profile_of(r.get("customer_category", ""))
            if prof is None:
                issues.append(f"{label}: {r['fact']} '{r['value']}' applies only to '{r['customer_category']}'; "
                              "add it as a hand-written rule")
                continue
            (slab_by if _is_slab(r) else by_profile)[prof].append(r)
        general = _fields(by_profile[""], issues, label, clash)
        _add_slabs(general, slab_by[""], issues, label, clash)
        verified = max((r.get("effective_from") or "" for r in rows), default="") or None
        if bank_on and not verified:              # when the admin approved them, if no fact says from when it applies
            verified = max((policy_facts.day(r.get("verified_at")) for r in rows), default="") or None
        if not (by_profile[SALARIED] or by_profile[SELF] or slab_by[SALARIED] or slab_by[SELF]):
            if _qualifies(general):
                programs.append(_program(lender, product, general, None, len(by_profile[""]) + len(slab_by[""]),
                                         verified))
            else:
                issues.append(f"{label}: needs a minimum CIBIL and two more criteria (has: {', '.join(sorted(general)) or 'none'})")
        else:
            per = {p: {**general, **_fields(by_profile[p], issues, f"{label} ({p})", clash)} for p in (SALARIED, SELF)}
            for p in (SALARIED, SELF):
                _add_slabs(per[p], slab_by[p], issues, f"{label} ({p})", clash)
            if all(_qualifies(f) for f in per.values()):
                for p, f in per.items():
                    programs.append(_program(lender, product, f, PROFILE_LISTS[p], len(by_profile[""]) + len(by_profile[p]),
                                             verified))
            else:
                short = [p for p, f in per.items() if not _qualifies(f)]
                issues.append(f"{label}: values differ by profile, but {', '.join(short)} lacks a minimum CIBIL and two "
                              "more criteria; not built (a one-profile program would reject the other customers)")
        report += issues
    return programs, report


def _hand_written(policy_dir) -> set:
    from app.rag.policies import parse_policy
    from app.services.banker_directory import key
    out = set()
    for f in sorted(policy_dir.glob("*.y*ml")) if policy_dir.exists() else []:
        if f.name == FILE_NAME:
            continue
        try:
            for p in parse_policy(f.read_text(encoding="utf-8")).programs:
                out.add((key(p.lender), p.loan_type))
                out.add((lender_group(p.lender), p.loan_type))   # however the facts write the lender
        except ValueError:
            continue
    return out


def rebuild(write: bool = True) -> dict:
    """Write approved_facts.yaml from the approved facts in force (or remove it when none qualify). write=False
    only reports what would be built (Admin > Data quality > Lender rules)."""
    from app.rag import policies
    from app.services import policy_facts
    from contextlib import closing
    s = get_settings()
    today = date.today().isoformat()
    with closing(policy_facts._db()) as db:
        facts = [dict(r) for r in db.execute(
            "SELECT * FROM policy_facts WHERE status=? AND (effective_from IS NULL OR effective_from<=?) "
            "AND (effective_until IS NULL OR effective_until>=?)", (policy_facts.APPROVED, today, today))]
    found: Dict[Tuple[str, str], set] = {}
    programs, report = build(facts, _hand_written(s.policy_dir), found)
    summary = {"programs": len(programs), "lenders": len({p["lender"] for p in programs}), "report": report,
               "conflicts": len(found)}
    if not write:
        return {**summary, "built": [f"{p['lender']} / {p['name']}" for p in programs]}
    _write_conflicts(s.policy_dir, found)
    path = s.policy_dir / FILE_NAME
    if programs:
        s.policy_dir.mkdir(parents=True, exist_ok=True)
        header = ("# Generated from approved policy facts (app/services/fact_programs.py). Do not edit: it is rewritten\n"
                  "# whenever facts are approved or deleted. Write a separate policy file to override a lender.\n")
        path.write_text(header + yaml.safe_dump({"lender": "Approved policy facts", "programs": programs},
                                                sort_keys=False, allow_unicode=True), encoding="utf-8")
    elif path.exists():
        path.unlink()
    policies.reload()
    return summary


CONFLICTS_FILE = "approved_facts_conflicts.json"   # next to FILE_NAME; not a policy file (the loader reads *.yaml)
_conflict_cache: Dict[str, tuple] = {}


def _write_conflicts(policy_dir, found: Dict[Tuple[str, str], set]):
    import json
    path = policy_dir / CONFLICTS_FILE
    rows = [{"lender": l, "loan_type": t, "fields": sorted(f)} for (l, t), f in sorted(found.items())]
    if rows:
        policy_dir.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(rows, indent=1, ensure_ascii=False), encoding="utf-8")
    elif path.exists():
        path.unlink()


def conflicts() -> List[dict]:
    """[{lender, loan_type, fields}] for approved facts that disagree, as of the last rebuild: read from the file
    (every worker sees the same), re-read when it changes. A file that cannot be read gives []."""
    import json
    path = get_settings().policy_dir / CONFLICTS_FILE
    try:
        mtime = path.stat().st_mtime if path.exists() else None
        key = str(path)
        if key in _conflict_cache and _conflict_cache[key][0] == mtime:
            return _conflict_cache[key][1]
        rows = json.loads(path.read_text(encoding="utf-8")) if mtime is not None else []
        _conflict_cache[key] = (mtime, rows)
        return rows
    except (OSError, ValueError):
        log.exception("Could not read %s", path)
        return []


def rebuild_quietly():
    try:
        r = rebuild()
        log.info("Lender programs from approved facts: %s programs, %s lenders", r["programs"], r["lenders"])
    except Exception:
        log.exception("Could not build lender programs from approved facts")
