"""Judge calibration (ACCURACY_PROMPT.md, Stage 1 item 6; decision D2). No model calls.

Does the golden judge agree with a person? Export answers from a finished golden run into a sheet *without* the
judge's verdict, have the owner grade each one, then compare.

    python scripts/judge_calibration.py export --run 31 --n 30      # writes var/judge_calibration/run31.xlsx
    python scripts/judge_calibration.py score var/judge_calibration/run31.xlsx

The sample takes cases from every category, failures and passes alike. The grader fills two columns per answer:
    correct    yes / partly / no     is the answer right for the question (against the documents)?
    grounded   yes / partly / no     is every fact in it supported by the sources shown?
Scoring maps the judge's verdict PASS / WARN / FAIL to yes / partly / no and its correctness to correct / partial /
incorrect, and reports agreement overall and where they disagree. Rule of thumb: below about 80% agreement on
"correct", don't use that judge's pass rate to decide prompt changes.
"""
import argparse
import json
import random
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import BASE_DIR, get_settings  # noqa: E402

OUT = BASE_DIR / "var" / "judge_calibration"
GRADES = ("yes", "partly", "no")
VERDICT_TO_GRADE = {"PASS": "yes", "WARN": "partly", "FAIL": "no"}
CORRECTNESS_TO_GRADE = {"correct": "yes", "partial": "partly", "incorrect": "no"}
HEADER = ["case", "category", "question", "answer", "sources given", "expected / reference", "correct", "grounded",
          "your note"]


def _results(run_id: int) -> list:
    c = sqlite3.connect(f"file:{get_settings().audit_db}?mode=ro", uri=True)
    row = c.execute("select results from rag_eval_runs where id=?", (run_id,)).fetchone()
    if not row:
        raise SystemExit(f"Run {run_id} not found.")
    return [r for r in json.loads(row[0] or "[]") if not r.get("error") and (r.get("judge") or {}).get("verdict")]


def sample(results: list, n: int, seed: int = 7) -> list:
    """n answers spread over the categories, judged FAIL/WARN ones included in proportion."""
    rnd = random.Random(seed)
    by = defaultdict(list)
    for r in results:
        by[r.get("category") or ""].append(r)
    for rs in by.values():
        rnd.shuffle(rs)
    out = []
    while len(out) < n and any(by.values()):
        for cat in sorted(by):
            if by[cat] and len(out) < n:
                out.append(by[cat].pop())
    return out


def export(run_id: int, n: int) -> Path:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font
    from openpyxl.worksheet.datavalidation import DataValidation
    picked = sample(_results(run_id), n)
    wb = Workbook()
    ws = wb.active
    ws.title = f"run {run_id}"
    ws.append(HEADER)
    for c in ws[1]:
        c.font = Font(bold=True)
    for r in picked:
        ws.append([r["id"], r.get("category") or "", r.get("question") or "", r.get("answer_text") or "",
                   "\n".join(r.get("sources") or []),
                   r.get("reference_answer") or r.get("expected_answer") or "", "", "", ""])
    dv = DataValidation(type="list", formula1='"yes,partly,no"', allow_blank=True)
    ws.add_data_validation(dv)
    dv.add(f"G2:H{len(picked) + 1}")
    for col, width in zip("ABCDEFGHI", (6, 12, 40, 90, 40, 40, 10, 10, 30)):
        ws.column_dimensions[col].width = width
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"run{run_id}.xlsx"
    wb.save(path)
    (OUT / f"run{run_id}.judge.json").write_text(json.dumps(
        {str(r["id"]): {"verdict": r["judge"].get("verdict"), "correctness": r["judge"].get("correctness")}
         for r in picked}), encoding="utf-8")
    return path


def agreement(pairs: list) -> dict:
    """pairs: (person, judge) grades; exact agreement and the off-diagonal counts."""
    graded = [(p, j) for p, j in pairs if p in GRADES and j in GRADES]
    same = sum(p == j for p, j in graded)
    return {"graded": len(graded), "agree": same, "agree_pct": round(100 * same / len(graded), 1) if graded else None,
            "judge_stricter": sum(GRADES.index(j) > GRADES.index(p) for p, j in graded),
            "judge_softer": sum(GRADES.index(j) < GRADES.index(p) for p, j in graded),
            "pairs": dict(Counter(f"person {p} / judge {j}" for p, j in graded if p != j))}


def score(path: Path) -> dict:
    from openpyxl import load_workbook
    judge = json.loads(path.with_suffix(".judge.json").read_text(encoding="utf-8"))
    ws = load_workbook(path).active
    correct, grounded = [], []
    for row in ws.iter_rows(min_row=2, values_only=True):
        case, person_correct, person_grounded = str(row[0]), (row[6] or "").strip().lower(), (row[7] or "").strip().lower()
        j = judge.get(case)
        if not j:
            continue
        correct.append((person_correct, CORRECTNESS_TO_GRADE.get(j.get("correctness") or "")))
        grounded.append((person_grounded, VERDICT_TO_GRADE.get(j.get("verdict") or "")))
    return {"correct": agreement(correct), "grounded": agreement(grounded)}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("export")
    e.add_argument("--run", type=int, required=True)
    e.add_argument("--n", type=int, default=30)
    s = sub.add_parser("score")
    s.add_argument("file", type=Path)
    a = ap.parse_args()
    if a.cmd == "export":
        print(f"Saved {export(a.run, a.n)}: fill 'correct' and 'grounded' (yes / partly / no), then run score.")
    else:
        print(json.dumps(score(a.file), indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
