"""Shadow review of the lender screening rules (LENDER_RULES_PROMPT.md Stage 6), over the cases already saved in this
app's database, read-only.

For every saved New Chat case (a conversation's intake case, and the saved-cases table) it runs today's rules engine
(rules.match, as New Chat does) and the screening rules on the same answers, in memory, and counts:
  - how often each rule matched / needed answers / did not match, and which answers it waited for most
  - per loan type: lenders today (not "Not Suitable") against lenders screening shows, the overlap, the lenders only
    screening brings in and today's lenders screening does not name
  - each screening class, and the checks lenders were not shown for

Anonymised: only counts, rule keys and lender names are written. No case answer, case id, conversation id, user or
name is printed or saved, and no run is logged (sr_runs is untouched). No model call, no network.

    python scripts/lender_rules_shadow.py                      # drafts when nothing is approved yet, else active
    python scripts/lender_rules_shadow.py --rules active
    python scripts/lender_rules_shadow.py --out review.md      # default data/policy_review/lender_rules_shadow_<date>.md
"""
import argparse
import json
import sys
from collections import Counter, defaultdict
from contextlib import closing
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.rag import screening_eval, screening_seed  # noqa: E402
from app.services import screening  # noqa: E402

NOT_SUITABLE = "Not Suitable"
# The seed file as it stands, used in memory when this database has no rules loaded (nothing is written)
SEED_RULES = [{"key": r["key"], "body": r["body"]} for r in screening_seed.RULES]
SEED_SETS = {s["key"]: {"body": s["body"], "verification": s["verification"]} for s in screening_seed.all_sets()}


def saved_cases():
    """Every saved intake case with a loan type (conversations, then the saved-cases table). Read-only."""
    from app.services import accounts, audit
    out = []
    for conn, sql in ((accounts._conn, "SELECT data FROM conversations"), (audit._conn, "SELECT data FROM cases")):
        try:
            with closing(conn()) as c:
                rows = c.execute(sql).fetchall()
        except Exception:                        # a table this database does not have
            continue
        for r in rows:
            try:
                d = json.loads(r["data"] or "{}")
            except ValueError:
                continue
            case = d.get("case") if isinstance(d, dict) and isinstance(d.get("case"), dict) else d
            if isinstance(case, dict) and case.get("loan_type"):
                out.append(case)
    return out


def review(cases, use_drafts):
    from app.rag import rules
    rule_out = defaultdict(Counter)
    waited = defaultdict(Counter)
    names = {}
    per_lt = defaultdict(lambda: Counter())
    only_screen, only_today = defaultdict(Counter), defaultdict(Counter)
    classes = Counter()
    hidden_checks = Counter()
    failed = 0
    for case in cases:
        lt = screening_eval.loan_type_of(case)
        try:
            today = rules.match(case)
            if use_drafts == "seed":
                res = screening.classify(screening_eval.screen(case, SEED_RULES, SEED_SETS, lt), case, today)
            else:
                res = screening.screen(case, loan_type=lt, use_drafts=use_drafts, comparison=today, log_run=False)
        except Exception:
            failed += 1
            continue
        k = lambda n: screening_eval._key(n)[0]          # noqa: E731
        today_names = {k(r["lender"]): screening_eval._key(r["lender"])[1] for r in today
                       if r.get("status") != NOT_SUITABLE}
        shown = {k(l["lender"]): l["lender"] for l in res["lenders"]}
        for r in res["rules"]:
            names[r["key"]] = r["name"]
            rule_out[r["key"]][r["outcome"]] += 1
            for m in r.get("missing") or []:
                waited[r["key"]][m] += 1
        c = per_lt[lt or "(none)"]
        c["cases"] += 1
        c["today"] += len(today_names)
        c["screening"] += len(shown)
        c["both"] += len(set(today_names) & set(shown))
        c["with_screening"] += 1 if shown else 0
        for key in set(shown) - set(today_names):
            only_screen[lt][shown[key]] += 1
        for key in set(today_names) - set(shown):
            only_today[lt][today_names[key]] += 1
        for l in res["lenders"]:
            classes[l["class"]] += 1
        for n in res.get("not_shown") or []:
            for chk in n.get("checks") or ["list floor or profile"]:
                hidden_checks[chk] += 1
    return {"rules": rule_out, "waited": waited, "names": names, "per_lt": per_lt, "only_screen": only_screen,
            "only_today": only_today, "classes": classes, "hidden": hidden_checks, "failed": failed}


def report(r, n_cases, which) -> str:
    L = [f"# Lender rules: shadow review ({date.today().isoformat()})", "",
         f"{n_cases} saved cases from this database, screened with the **{which}** rules in memory. Counts only: no "
         "case answers, ids or names. Nothing was logged. Indicative screening, never approval.", ""]
    if r["failed"]:
        L += [f"{r['failed']} cases could not be screened (old or partial answers) and are left out.", ""]
    L += ["## How often each rule fired", "", "| Rule | Matched | Needs answers | Did not match | Answers it waited for most |",
          "|---|---:|---:|---:|---|"]
    for key, c in sorted(r["rules"].items(), key=lambda kv: -kv[1]["match"]):
        top = ", ".join(f"{m} ({n})" for m, n in r["waited"][key].most_common(3)) or "–"
        L.append(f"| {r['names'][key]} (`{key}`) | {c['match']} | {c['needs answers']} | {c['no']} | {top} |")
    L += ["", "## Lists against today's results, per loan type", "",
          "Today = lenders the rules engine does not mark Not Suitable. Screening = lenders the screening block shows.", "",
          "| Loan type | Cases | Cases with screening lenders | Avg today | Avg screening | Avg in both |", "|---|---:|---:|---:|---:|---:|"]
    for lt, c in sorted(r["per_lt"].items(), key=lambda kv: -kv[1]["cases"]):
        n = c["cases"] or 1
        L.append(f"| {lt} | {c['cases']} | {c['with_screening']} | {c['today'] / n:.1f} | {c['screening'] / n:.1f} | "
                 f"{c['both'] / n:.1f} |")
    for title, src in (("Lenders only screening brings in (most often)", r["only_screen"]),
                       ("Today's lenders screening does not name (most often)", r["only_today"])):
        L += ["", f"## {title}", ""]
        rows = [(lt, ", ".join(f"{name} ({n})" for name, n in c.most_common(8))) for lt, c in sorted(src.items()) if c]
        L += [f"- **{lt}**: {names}" for lt, names in rows] or ["- None"]
    L += ["", "## Screening classes", ""] + ([f"- {c}: {n}" for c, n in r["classes"].most_common()] or ["- None"])
    L += ["", "## Why lenders were not shown", ""] + \
        ([f"- {chk}: {n}" for chk, n in r["hidden"].most_common(12)] or ["- None"])
    return "\n".join(L) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rules", choices=["auto", "active", "drafts", "seed"], default="auto",
                    help="auto: active when any rule is approved, else drafts, else the seed file in memory")
    ap.add_argument("--out", type=Path,
                    default=ROOT / "data" / "policy_review" / f"lender_rules_shadow_{date.today().isoformat()}.md")
    a = ap.parse_args()
    screening.init_db()
    which = a.rules
    if which == "auto":
        which = "active" if screening.active(screening.RULE) else \
            "drafts" if screening.list_items(screening.RULE, screening.DRAFT) else "seed"
    use = {"active": False, "drafts": True, "seed": "seed"}[which]
    cases = saved_cases()
    text = report(review(cases, use), len(cases), {"active": "active", "drafts": "draft", "seed": "seed-file"}[which])
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(text, encoding="utf-8")
    print(text)
    print(f"Written to {a.out}")


if __name__ == "__main__":
    main()
