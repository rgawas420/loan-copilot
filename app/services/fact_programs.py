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
CRITERIA = ("foir", "max_ltv", "min_monthly_income", "amount", "age")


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
        return {"roi": max(p)} if p else {}                       # the higher rate: the cautious EMI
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
def _fields(rows: List[dict], issues: List[str], label: str) -> Dict[str, float]:
    """Merged program fields from rows of one profile group; a field with conflicting values is dropped."""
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
    return out


def _criteria(f: Dict[str, float]) -> int:
    return sum(1 for c in CRITERIA if (c == "amount" and ("amount_max" in f or "amount_min" in f))
               or (c == "age" and ("age_min" in f or "age_max" in f)) or c in f)


def _qualifies(f: Dict[str, float]) -> bool:
    return "min_cibil" in f and _criteria(f) >= 2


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
        p[k] = list(v) if isinstance(v, tuple) else int(v) if k in ("min_cibil", "age_min", "age_max") else v
    if verified:
        p["policy_last_verified"] = verified
    return p


def build(facts: List[dict], hand_written: set) -> Tuple[List[dict], List[str]]:
    """(programs, report lines) from approved facts in force. hand_written: (lender key, loan type) pairs that
    already have a policy file."""
    from app.rag.questionnaire import LOAN_TYPES
    from app.services import policy_facts
    from app.services.banker_directory import key
    groups: Dict[Tuple[str, str], List[dict]] = {}
    spellings: Dict[Tuple[str, str], Counter] = {}
    report = []
    for f in facts:
        if f["fact"] in ("payout", "documents", "processing_fee"):
            continue
        label = f"{f['lender']} / {f['product'] or 'no product'}: {f['fact']} '{f['value']}'"
        if f.get("source_type") == policy_facts.REGULATOR:
            report.append(f"{label} is a regulator's ceiling, not this lender's own limit; not used as a rule")
            continue
        if f.get("source_type") == policy_facts.PUBLIC:
            report.append(f"{label} comes from a public (non-official) source only; not used as a rule")
            continue
        if f.get("amount_min") is not None or f.get("amount_max") is not None:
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
        by_profile: Dict[str, List[dict]] = {"": [], SALARIED: [], SELF: []}
        for r in rows:
            prof = profile_of(r.get("customer_category", ""))
            if prof is None:
                issues.append(f"{label}: {r['fact']} '{r['value']}' applies only to '{r['customer_category']}'; "
                              "add it as a hand-written rule")
                continue
            by_profile[prof].append(r)
        general = _fields(by_profile[""], issues, label)
        verified = max((r.get("effective_from") or "" for r in rows), default="") or None
        if not by_profile[SALARIED] and not by_profile[SELF]:
            if _qualifies(general):
                programs.append(_program(lender, product, general, None, len(by_profile[""]), verified))
            else:
                issues.append(f"{label}: needs a minimum CIBIL and two more criteria (has: {', '.join(sorted(general)) or 'none'})")
        else:
            per = {p: {**general, **_fields(by_profile[p], issues, f"{label} ({p})")} for p in (SALARIED, SELF)}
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
    programs, report = build(facts, _hand_written(s.policy_dir))
    summary = {"programs": len(programs), "lenders": len({p["lender"] for p in programs}), "report": report}
    if not write:
        return {**summary, "built": [f"{p['lender']} / {p['name']}" for p in programs]}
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


def rebuild_quietly():
    try:
        r = rebuild()
        log.info("Lender programs from approved facts: %s programs, %s lenders", r["programs"], r["lenders"])
    except Exception:
        log.exception("Could not build lender programs from approved facts")
