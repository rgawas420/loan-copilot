"""Coverage of the golden cases (evals/golden_cases.yaml) over the structured policies: which programs, checks,
results and thresholds the cases exercise, and the boundaries no case tests. No LLM, no KB, no network.

    python -m evals.golden_coverage                                 # against the sample policies (the cases' basis)
    python -m evals.golden_coverage --policies data/policies        # against another policy folder
    python -m evals.golden_coverage --json coverage.json

A numeric threshold is covered at its boundary when cases put the customer's figure exactly on it, just inside it
and just outside it ("just": within 5% or one unit, whichever is wider)."""
import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Optional

ROOT = Path(__file__).resolve().parent.parent
SAMPLE_POLICIES = ROOT / "tests" / "fixtures" / "policies"
RESULTS = ("pass", "fail", "deviation", "unknown")
STATUSES = ("Strong Match", "Possible - Credit Check Required", "Not Suitable", "More Information Required")


def load_programs(folder: Path):
    from app.rag.policies import parse_policy
    out = []
    for f in sorted(folder.glob("*.y*ml")):
        out.extend(parse_policy(f.read_text(encoding="utf-8")).programs)
    return out


def figures(case: dict, p) -> Dict[str, Optional[float]]:
    """The customer's figure each numeric check compares (as app/rag/rules.py reads it)."""
    from app.rag.eligibility import _latest, monthly_income, num
    from app.rag.rules import LTV_BASE_KEYS, _ltv_limit
    req = num(case.get("loan_amount"), 0) or 0
    raw = str(case.get("cibil") or "")
    base_key = next((k for k in LTV_BASE_KEYS if num(case.get(k))), None)
    yrs = num(case.get("business_years"))
    return {
        "Age": num(case.get("age")),
        "CIBIL": None if raw.lower().startswith("not") else num(raw),
        "Monthly income": monthly_income(case)[0],
        "Years in current job": num(case.get("current_job_years")),
        "Total experience": num(case.get("total_exp_years")),
        "Business vintage": yrs if yrs is not None else num(case.get("practice_years")),
        "Turnover": num(case.get("turnover")) or _latest(case.get("turnover_3y")) or num(case.get("gst_turnover_12m")),
        "Loan amount": req or None,
        "Unsecured loans running": num(case.get("unsecured_running")),
        "Enquiries in 3 months": num(case.get("enquiries_3m")),
        "LTV": (req / num(case.get(base_key))) if base_key and req and _ltv_limit(p, req) else None,
    }


def thresholds(p, case: dict) -> Dict[str, List[tuple]]:
    """{criterion: [(threshold, side)]}: side "min" (the figure must be at least it) or "max" (at most it)."""
    from app.rag.eligibility import num
    from app.rag.rules import _ltv_limit
    t = defaultdict(list)
    if p.age_min is not None:
        t["Age"].append((p.age_min, "min"))
    if p.age_max is not None:
        t["Age"].append((p.age_max, "max"))
    if p.min_cibil:
        t["CIBIL"].append((p.min_cibil, "min"))
        if p.cibil_deviation_floor:
            t["CIBIL"].append((p.cibil_deviation_floor, "min"))
    for crit, v in (("Monthly income", p.min_monthly_income), ("Years in current job", p.min_job_years),
                    ("Total experience", p.min_total_exp_years), ("Business vintage", p.min_business_years),
                    ("Turnover", p.min_turnover), ("Loan amount", p.amount_min)):
        if v:
            t[crit].append((v, "min"))
    if p.amount_max:
        t["Loan amount"].append((p.amount_max, "max"))
    if p.max_unsecured_loans is not None:
        t["Unsecured loans running"].append((p.max_unsecured_loans, "max"))
    if p.max_enquiries_3m is not None:
        t["Enquiries in 3 months"].append((p.max_enquiries_3m, "max"))
    lim = _ltv_limit(p, num(case.get("loan_amount"), 0) or 0)
    if lim:
        t["LTV"].append((lim, "max"))
    return t


_UNIT_STEP = {"Age": 1.0, "CIBIL": 1.0, "Unsecured loans running": 1.0, "Enquiries in 3 months": 1.0,
              "Years in current job": 0.1, "Total experience": 0.1, "Business vintage": 0.1}


def _position(value: float, threshold: float, side: str, criterion: str = "") -> Optional[str]:
    near = max(abs(threshold) * 0.05, _UNIT_STEP.get(criterion, 0.0))
    if abs(value - threshold) < 1e-9:
        return "at"
    if abs(value - threshold) > near:
        return None
    inside = value > threshold if side == "min" else value < threshold
    return "just_inside" if inside else "just_outside"


def coverage(policy_dir: Path = SAMPLE_POLICIES) -> dict:
    from app.rag.questionnaire import enough_info, prune_case
    from app.rag.rules import evaluate
    from evals.run_evals import load_cases
    programs = load_programs(policy_dir)
    cases = list(load_cases())
    seen_results: Dict[str, Dict[str, set]] = defaultdict(lambda: defaultdict(set))
    boundary: Dict[str, Dict[tuple, set]] = defaultdict(lambda: defaultdict(set))
    statuses = defaultdict(list)
    by_type = defaultdict(lambda: defaultdict(list))
    for cid, case, expect in cases:
        statuses[expect["status"]].append(cid)
        c = prune_case(case)
        if not enough_info(c)[0]:
            by_type[case.get("loan_type")][case.get("profile")].append(cid)
            continue
        by_type[case.get("loan_type")][case.get("profile")].append(cid)
        for p in programs:
            if p.loan_type != c.get("loan_type"):
                continue
            r = evaluate(p, c)
            for chk in r["checks"]:
                seen_results[p.id][chk["criterion"]].add(chk["result"])
            figs = figures(c, p)
            for crit, ts in thresholds(p, c).items():
                v = figs.get(crit)
                if v is None:
                    continue
                for th, side in ts:
                    pos = _position(v, th, side, crit)
                    if pos:
                        boundary[p.id][(crit, th, side)].add(pos)
    report = {"policies": str(policy_dir), "cases": len(cases), "programs": {}, "statuses": {},
              "loan_types": {}, "gaps": []}
    for s in STATUSES:
        report["statuses"][s] = len(statuses.get(s, []))
        if not statuses.get(s):
            report["gaps"].append(f"no case expects status {s}")
    loan_types = sorted({p.loan_type for p in programs})
    for lt in loan_types:
        report["loan_types"][lt] = {str(k): len(v) for k, v in by_type.get(lt, {}).items()}
    for p in programs:
        crit = {}
        sample = evaluate(p, {"loan_type": p.loan_type})
        for chk in sample["checks"]:
            if chk["result"] == "warn":
                continue
            crit[chk["criterion"]] = sorted(seen_results[p.id].get(chk["criterion"], set()))
        bounds = {}
        for crit_name, ts in thresholds(p, {"loan_type": p.loan_type, "loan_amount": "1"}).items():
            for th, side in ts:
                got = boundary[p.id].get((crit_name, th, side), set())
                bounds[f"{crit_name} {'≥' if side == 'min' else '≤'} {th:g}"] = sorted(got)
        if p.ltv_slabs:                                   # each slab's cap is its own boundary
            for upto, cap in p.ltv_slabs:
                key = (("LTV", cap, "max"))
                bounds[f"LTV ≤ {cap:g} (loans {'up to ' + format(upto, ',.0f') if upto else 'above the last slab'})"] = \
                    sorted(boundary[p.id].get(key, set()))
            bounds.pop(next((k for k in bounds if k.startswith("LTV ≤") and "loans" not in k), ""), None)
        report["programs"][p.id] = {"lender": p.lender, "loan_type": p.loan_type, "profiles": p.profiles,
                                    "check_results_seen": crit, "boundaries": bounds}
        for c_name, seen in crit.items():
            missing = [x for x in RESULTS if x not in seen and _possible(p, c_name, x)]
            if missing:
                report["gaps"].append(f"{p.id} {c_name}: never {', '.join(missing)}")
        for b, got in bounds.items():
            missing = [x for x in ("at", "just_inside", "just_outside") if x not in got]
            if missing:
                report["gaps"].append(f"{p.id} {b}: no case {', '.join(missing).replace('_', ' ')}")
    return report


# Inputs each check reads. An "unknown" result needs the input missing; when every input is a critical question
# for the loan type (app/rag/questionnaire.py), a case without it stops at "More Information Required" before the
# rules engine runs, so "unknown" cannot happen through the full flow. Checks listed in ANSWER_UNKNOWN can still
# be unknown from an answer ("Not Checked", "Do Not Know").
INPUTS = {"Profile": ["profile"], "Age": ["age"], "Loan amount": [], "Monthly income": ["net_salary", "itr_income"],
          "Years in current job": ["current_job_years"], "Total experience": ["total_exp_years"],
          "Business vintage": ["business_years", "practice_years"], "Turnover": ["turnover"],
          "Salary mode": ["salary_mode"], "Unsecured loans running": ["unsecured_running"],
          "Enquiries in 3 months": ["enquiries_3m"], "LTV": ["agreement_value", "market_value"],
          "Repayment capacity (FOIR)": ["net_salary", "itr_income", "net_profit"]}
ANSWER_UNKNOWN = {"CIBIL", "Current overdue / DPD", "Settled / written-off", "Legal category", "RERA", "Bounces"}


def _unknown_reachable(p, criterion: str) -> bool:
    from app.rag.questionnaire import critical_keys
    if criterion in ANSWER_UNKNOWN:
        return True
    keys = INPUTS.get(criterion)
    if keys is None:
        return True
    if not keys:                                          # never reported unknown (e.g. Loan amount)
        return False
    for profile in p.profiles or ["Salaried", "Self-Employed Business"]:
        crit = set(critical_keys({"loan_type": p.loan_type, "profile": profile}))
        if not any(k in crit for k in keys):
            return True
    return False


def _possible(p, criterion: str, result: str) -> bool:
    """Whether a check can give that result through the full flow (e.g. a hard rule has no deviation)."""
    if result == "unknown":
        return _unknown_reachable(p, criterion)
    if result == "deviation":
        return (criterion == "CIBIL" and bool(p.cibil_deviation_floor)) or criterion == "Repayment capacity (FOIR)" or \
            (criterion == "Legal category" and bool(p.legal_case_to_case)) or \
            (criterion in ("Current overdue / DPD", "Settled / written-off") and not getattr(
                p, "no_overdue" if criterion.startswith("Current") else "no_settled"))
    if result == "fail":
        return not (criterion in ("Current overdue / DPD", "Settled / written-off") and not getattr(
            p, "no_overdue" if criterion.startswith("Current") else "no_settled"))
    return True


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--policies", type=Path, default=SAMPLE_POLICIES)
    ap.add_argument("--json", type=Path)
    a = ap.parse_args(argv)
    sys.path.insert(0, str(ROOT))
    r = coverage(a.policies)
    print(f"{r['cases']} cases against {r['policies']}")
    print("Expected statuses: " + ", ".join(f"{k} {v}" for k, v in r["statuses"].items()))
    for lt, profiles in r["loan_types"].items():
        print(f"  {lt}: " + (", ".join(f"{k} {v}" for k, v in profiles.items()) or "no case"))
    for pid, d in r["programs"].items():
        print(f"\n{pid} ({d['lender']}, {d['loan_type']})")
        for c, seen in d["check_results_seen"].items():
            print(f"  {c:<28} {', '.join(seen) or '—'}")
        for b, got in d["boundaries"].items():
            print(f"  boundary {b:<40} {', '.join(got) or 'none'}")
    print(f"\n{len(r['gaps'])} gaps")
    for g in r["gaps"]:
        print(f"  - {g}")
    if a.json:
        a.json.write_text(json.dumps(r, indent=1, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
