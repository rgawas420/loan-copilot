"""Evaluate report patterns on the 20 held-out example cases (REPORT_PATTERNS_PROMPT.md, Stage 6).

Each held-out case's question (the REDACTED text: no name, number or contact reaches a model) is answered twice by
New Chat, as today (REPORT_PATTERNS=off) and with the approved blueprints (on), and each answer is scored by code
(app/services/report_eval.py): structure, calculations shown, lender table, document categories, decisive points,
and the guards' counts.

    python scripts/report_patterns_eval.py                       # the cost estimate only (default; no model)
    python scripts/report_patterns_eval.py --run --accept-cost   # answers with the live model: costs money
    python scripts/report_patterns_eval.py --score FILE          # score a saved run again (no model)

A run needs the owner's OK. It uses the configured answer model and counts against the month's AI budget. Results go
to var/report_patterns/eval/ (git-ignored): they hold the redacted questions and the answers."""
import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import BASE_DIR, get_settings  # noqa: E402

STORE = BASE_DIR / "var" / "report_patterns"
OUT = STORE / "eval"
# per answer, from the customer-case traces and Stage 4's measurements; the model's reasoning tokens are extra
IN_TOKENS = {"off": 9000, "on": 11000}
OUT_TOKENS = {"off": 1200, "on": 1700}
OVERHEAD = 1.6                 # profile extraction, one rewrite on some answers, reasoning tokens (rough)
USD_TO_INR = 87.0


def held_out() -> list:
    from app.services import report_cases as rc
    path = STORE / "redacted.jsonl"
    if not path.exists():
        sys.exit(f"{path} not found: run scripts/report_patterns_extract.py first")
    rows = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]
    return [r for r in rows if rc.split_of(r["no"]) == rc.HELD_OUT]


def estimate(n: int) -> dict:
    from app.rag import llm
    from app.services.usage import SEED_PRICES
    provider = llm.provider()
    model = llm.model_for("rag", provider)
    price = next(((p[2], p[3]) for p in SEED_PRICES if p[0] == provider and model.startswith(p[1])), None)
    if price is None:
        return {"model": f"{provider}/{model}", "cases": n, "inr": None, "note": "no price on record for this model"}
    per = {arm: (IN_TOKENS[arm] * price[0] + OUT_TOKENS[arm] * price[1]) / 1e6 * USD_TO_INR * OVERHEAD for arm in IN_TOKENS}
    return {"model": f"{provider}/{model}", "cases": n, "answers": 2 * n,
            "inr_per_answer": {k: round(v, 2) for k, v in per.items()},
            "inr": round(n * sum(per.values()), 0), "inr_high": round(n * sum(per.values()) * 1.5, 0)}


def _score(row: dict) -> dict:
    """Score one answer against the in-force blueprint for its case, the figures rebuilt by code from its profile."""
    from app.rag import profile as profiles, report_patterns as rp
    from app.rag.profile import PROFILE_RULES
    from app.services import report_eval
    fields = row.get("fields") or {}
    lt = fields.get("loan_type") or row["loan_type"]
    rep = rp.build(lt, fields, profiles.compute(fields), text=row["question"]) if fields else None
    bp = rep.blueprint if rep else rp.pick(lt, text=row["question"])
    prompt = row.get("prompt") or (PROFILE_RULES + "\n" + (rep.rules if rep else ""))
    return report_eval.score(row["answer"], bp, rep.filled if rep else [], prompt, row["question"])


def run(cases: list) -> Path:
    from app.rag import chat
    s = get_settings()
    rows = []
    for arm in ("off", "on"):
        s.report_patterns = arm
        for r in cases:
            q = r["question"]["text"]
            t0 = time.monotonic()
            try:
                res = chat.run("kb", q, origin="report_eval")
                trace = res.get("trace") or {}
                row = {"no": r["no"], "family": r["family"], "loan_type": r["loan_type"], "arm": arm, "question": q,
                       "answer": res["answer"], "unsupported_figures": res.get("unsupported_figures") or [],
                       "fields": (trace.get("profile") or {}).get("fields") or {},
                       "report_pattern": trace.get("report_pattern"),
                       "prompt": (trace.get("prompt") or {}).get("full", ""), "seconds": round(time.monotonic() - t0, 1)}
            except Exception as e:                       # one failure does not stop the run
                row = {"no": r["no"], "family": r["family"], "loan_type": r["loan_type"], "arm": arm, "question": q,
                       "answer": "", "error": f"{type(e).__name__}: {e}"[:300]}
            rows.append(row)
            print(f"{arm:3s} case {r['no']:3d} {r['family']:20s} {'error' if row.get('error') else 'ok'}", flush=True)
    s.report_patterns = "off"
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"eval-{datetime.now():%Y%m%d-%H%M}.json"
    path.write_text(json.dumps({"rows": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
    return path


def score_file(path: Path) -> dict:
    from app.services import report_eval
    data = json.loads(path.read_text(encoding="utf-8"))
    for row in data["rows"]:
        row["score"] = _score(row) if row.get("answer") else None
    data["summary"] = report_eval.summary(data["rows"])
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return data["summary"]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", action="store_true", help="answer the held-out questions with the live model")
    ap.add_argument("--accept-cost", action="store_true", help="required with --run: the estimate was accepted")
    ap.add_argument("--score", type=Path, help="score a saved run again (no model)")
    a = ap.parse_args()
    if a.score:
        print(json.dumps(score_file(a.score), indent=1))
        return 0
    cases = held_out()
    est = estimate(len(cases))
    print(json.dumps(est, indent=1))
    if not a.run:
        print("Estimate only. Run with --run --accept-cost once the owner has accepted the cost.")
        return 0
    if not a.accept_cost:
        print("Refused: --run needs --accept-cost (the owner's OK on the estimate above).")
        return 2
    from app.services import report_blueprints as rb
    if not any(b["in_force"] for b in rb.listing()["blueprints"]):
        print("Refused: no blueprint is approved, so the 'on' answers would equal today's.")
        return 2
    path = run(cases)
    print(json.dumps(score_file(path), indent=1))
    print(f"Saved to {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
