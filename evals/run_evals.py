"""Run the golden cases through the full agent and print accuracy.

    python -m evals.run_evals                              # your .env (real LLM / KB), the SAMPLE policies
    python -m evals.run_evals --policies data/policies     # another policy folder (rewrite the cases for it first)

The cases are written against the sample policies (tests/fixtures/policies), so those are used unless --policies
names another folder; the .env's POLICY_DIR is not used (it may hold real policies, or nothing).

Use it before and after changing prompts, models, policies or retrieval. Exit code 1 if any case fails. Cases
marked pending_review are run and shown, but not counted until someone confirms their expectation.

A case's expect always has status and lender (the top lender, or null). These are optional, and checked only when
given (see check()):
  program                the top program's name
  rules_decision         matches_loaded_rules / does_not_match_loaded_rules / more_information_required / ...
  checks                 {criterion: result} on the top program (the closest one when nothing fits)
  lender_checks          {lender: {criterion: result}} on that lender's program
  lender_status          {lender: status} of that lender's program
  lender_status_code     {lender: code}: KNOWLEDGE_GAPS status code (app/intelligence/lender_status.py) of the lender's
                         best program; a lender with no rules for the loan type: not available / read failure / conflict;
                         None when it has rules but the run stopped before checking lenders
  reason_contains        phrases that must appear in the top program's check details or the result's message
  missing_fields         fields that must be listed as missing (More Information Required)
  max_loan               {value, tolerance}: the top program's indicative maximum loan, in rupees
  eligibility_warning    a phrase one of the eligibility warnings must contain
"""
import sys
import time
from pathlib import Path
from typing import List

import yaml

CASES_FILE = Path(__file__).with_name("golden_cases.yaml")
OPTIONAL = ("program", "rules_decision", "checks", "lender_checks", "lender_status", "lender_status_code", "reason_contains",
            "missing_fields", "max_loan", "eligibility_warning")


def load_cases(path: Path = CASES_FILE, include_pending: bool = True):
    """(id, case, expect) per case; expect carries "pending_review" when the case is waiting for review."""
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    for c in data["cases"]:
        if c.get("pending_review") and not include_pending:
            continue
        case = {**data["bases"][c["base"]], **(c.get("changes") or {})}
        expect = dict(c["expect"])
        if c.get("pending_review"):
            expect["pending_review"] = True
        yield c["id"], {k: v for k, v in case.items() if v not in (None, "")}, expect


def _program(result: dict, lender: str = None):
    rows = result.get("comparison") or []
    if lender is None:
        return rows[0] if rows else None
    return next((r for r in rows if r.get("lender") == lender), None)


def _checks(program) -> dict:
    out = {}
    for c in (program or {}).get("checks") or []:
        if isinstance(c, dict):
            out[c["criterion"]] = c["result"]
    return out


def _details(program) -> List[str]:
    return [c.get("detail", "") for c in (program or {}).get("checks") or [] if isinstance(c, dict)]


def _status_code(result: dict, lender: str):
    """The lender's status code: its best program in the comparison, else (no rules for the loan type) what the
    app says of a lender without a program."""
    from app.intelligence import lender_status
    from app.rag.policies import programs_for
    rows = [r for r in result.get("comparison") or [] if r.get("lender") == lender]
    if rows:
        return (lender_status.best(rows) or {}).get("status_code")
    lt = result.get("loan_type") or ""
    if any(lender_status._key(p.lender) == lender_status._key(lender) for p in programs_for(lt)):
        return None                    # it has rules, but the run stopped before checking any lender
    return lender_status.without_program(lender, lt)["status_code"]


def check(result: dict, expect: dict) -> List[str]:
    """What does not match the expectation ([] when the case passes); each item names the field, the expected and
    the actual value."""
    bad = []
    if result.get("status") != expect["status"]:
        bad.append(f"status: expected {expect['status']!r}, got {result.get('status')!r}")
    if result.get("top_lender") != expect.get("lender"):
        bad.append(f"lender: expected {expect.get('lender')!r}, got {result.get('top_lender')!r}")
    if "program" in expect and result.get("program") != expect["program"]:
        bad.append(f"program: expected {expect['program']!r}, got {result.get('program')!r}")
    if "rules_decision" in expect and result.get("rules_decision") != expect["rules_decision"]:
        bad.append(f"rules_decision: expected {expect['rules_decision']!r}, got {result.get('rules_decision')!r}")
    top = _program(result)
    for crit, want in (expect.get("checks") or {}).items():
        got = _checks(top).get(crit)
        if got != want:
            bad.append(f"checks[{crit}]: expected {want!r}, got {got!r}")
    for lender, want_checks in (expect.get("lender_checks") or {}).items():
        got_checks = _checks(_program(result, lender))
        for crit, want in want_checks.items():
            if got_checks.get(crit) != want:
                bad.append(f"lender_checks[{lender}][{crit}]: expected {want!r}, got {got_checks.get(crit)!r}")
    for lender, want in (expect.get("lender_status") or {}).items():
        got = (_program(result, lender) or {}).get("status")
        if got != want:
            bad.append(f"lender_status[{lender}]: expected {want!r}, got {got!r}")
    for lender, want in (expect.get("lender_status_code") or {}).items():
        got = _status_code(result, lender)
        if got != want:
            bad.append(f"lender_status_code[{lender}]: expected {want!r}, got {got!r}")
    text = " | ".join(_details(top) + [str(result.get("message") or "")] + list(result.get("concerns_or_deviations") or []))
    for phrase in expect.get("reason_contains") or []:
        if phrase.lower() not in text.lower():
            bad.append(f"reason_contains: {phrase!r} not in the check details ({text[:300]})")
    missing = set(result.get("missing_fields") or [])
    for f in expect.get("missing_fields") or []:
        if f not in missing:
            bad.append(f"missing_fields: expected {f!r} listed, got {sorted(missing)}")
    if "max_loan" in expect:
        want = expect["max_loan"]
        got = (top or {}).get("max_loan")
        if got is None or abs(got - want["value"]) > want.get("tolerance", 1):
            bad.append(f"max_loan: expected {want['value']:,} ± {want.get('tolerance', 1):,}, got {got}")
    if "eligibility_warning" in expect:
        warns = ((result.get("eligibility_calc") or {}).get("warnings") or [])
        if not any(expect["eligibility_warning"].lower() in w.lower() for w in warns):
            bad.append(f"eligibility_warning: {expect['eligibility_warning']!r} not in {warns}")
    unknown = set(expect) - {"status", "lender", "pending_review", *OPTIONAL}
    if unknown:
        bad.append(f"unknown expectation field(s): {sorted(unknown)}")
    return bad


SAMPLE_POLICIES = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "policies"


def main(argv=None):
    import argparse
    import os
    ap = argparse.ArgumentParser(description="Run the golden cases through the full agent.")
    ap.add_argument("--policies", type=Path, default=SAMPLE_POLICIES, help="policy folder (default: the samples)")
    a = ap.parse_args(argv)
    os.environ["POLICY_DIR"] = str(a.policies.resolve())   # before the app's settings are first read
    print(f"Policies: {a.policies.resolve()}")
    from app.rag.workflow import run_recommendation
    rows, ok, counted = [], 0, 0
    for cid, case, exp in load_cases():
        t = time.perf_counter()
        r = run_recommendation(case)
        bad = check(r, exp)
        pending = exp.get("pending_review")
        if not pending:
            counted += 1
            ok += not bad
        rows.append((cid, "PENDING" if pending else "PASS" if not bad else "FAIL", r.get("status"), r.get("top_lender"),
                     f"{time.perf_counter() - t:.1f}s", "; ".join(bad)))
    w = max(len(r[0]) for r in rows)
    for row in rows:
        print(f"{row[0]:<{w}}  {row[1]:<7}  {row[2]} / {row[3]}  ({row[4]})  {row[5]}")
    print(f"\n{ok}/{counted} passed" + (f" ({len(rows) - counted} pending review, not counted)" if len(rows) > counted else ""))
    return 0 if ok == counted else 1


if __name__ == "__main__":
    sys.exit(main())
