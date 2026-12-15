"""Retrieval check on the golden cases (ACCURACY_PROMPT.md, Stage 2). No answer model: near-free.

Each golden case goes through the real New Chat path (translation, follow-up router, customer profile, banker
directory, table lookups, hybrid search, reranker, evidence check) up to the point where the answer would be
written; the answer call, the rewrite, the claim check and web search are switched off. What the model *would*
have been given is then compared with the case's expected document.

    python scripts/retrieval_check.py                                  # seed + v2 golden files
    python scripts/retrieval_check.py --files evals/rag_golden_v2.yaml --category policy
    python scripts/retrieval_check.py --score var/retrieval_check/<file>.json     # print a saved run again

Cost: the fast model still reads Hindi/Marathi questions, routes follow-ups and reads customer profiles, so a few
small calls per case. Follow-up history is the earlier user messages only (no answers are written).

Per case: GOOD (expected document in the top 3 passages), PARTIAL (given to the model, lower down), MISSED (not
given), REFUSED (the app said "not found" without calling the model), DIRECT (the app answered itself: asks,
directory tables), n/a (no expected document). Recall@5 = expected document in the first 5 passages.
"""
import argparse
import json
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import BASE_DIR  # noqa: E402

OUT = BASE_DIR / "var" / "retrieval_check"
FILES = [BASE_DIR / "evals" / "rag_golden_seed.yaml", BASE_DIR / "evals" / "rag_golden_v2.yaml"]


def load(files, category=None) -> list:
    import yaml
    cases = []
    for f in files:
        for c in yaml.safe_load(Path(f).read_text(encoding="utf-8"))["cases"]:
            if c.get("pending_review") or (category and c.get("category") != category):
                continue
            h = c.get("history") or []
            c["history"] = [x for x in (h if isinstance(h, list) else str(h).splitlines()) if str(x).strip()]
            c["file"] = Path(f).name
            cases.append(c)
    return cases


class _NoAnswer:
    """Switches off everything after the context is built: answer, rewrite, claim check, web search."""

    def __enter__(self):
        from app.rag import chat, live_check, websearch
        self._saved = [(chat, "_invoke_fitting", chat._invoke_fitting), (live_check, "enabled", live_check.enabled),
                       (websearch, "available", websearch.available), (chat, "_official_target", chat._official_target),
                       (chat.Prepared, "problems", chat.Prepared.problems)]
        chat._invoke_fitting = lambda llm, prep: ""
        live_check.enabled = lambda: False
        websearch.available = lambda: False
        chat._official_target = lambda prep, llm: None
        chat.Prepared.problems = staticmethod(lambda post: 0)
        return self

    def __exit__(self, *exc):
        for obj, name, value in self._saved:
            setattr(obj, name, value)


def check_case(c: dict) -> dict:
    from app.rag import chat
    from app.services import rag_debug
    history = [{"role": "user", "text": t} for t in c["history"]]
    t0 = time.monotonic()
    try:
        res = chat.run("kb", c["question"], loan_type=c.get("loan_type") or None, history=history,
                       origin="retrieval_check")
    except Exception as e:
        return {"outcome": "ERROR", "error": f"{type(e).__name__}: {e}"[:300]}
    tr = res.get("trace") or {}
    refs = tr.get("context_refs") or []
    exp = c.get("expected_document") or ""
    out = {"seconds": round(time.monotonic() - t0, 1), "passages": len(refs),
           "given": [r.get("title") for r in refs[:8]], "not_found": bool(res.get("not_found")),
           "direct": bool(tr.get("app_written")), "route": (tr.get("route") or {}).get("relation") if isinstance(tr.get("route"), dict) else None,
           "validation": ((tr.get("retrieval") or {}).get("validation") or {}).get("reason")}
    if exp:
        hits = [i for i, r in enumerate(refs, 1) if rag_debug._doc_matches(exp, r.get("source") or "", r.get("title") or "")]
        out["rank"] = hits[0] if hits else None
        out["outcome"] = ("GOOD" if hits and hits[0] <= 3 else "PARTIAL" if hits else
                          "REFUSED" if res.get("not_found") else "DIRECT" if out["direct"] else "MISSED")
    else:
        out["rank"] = None
        out["outcome"] = "REFUSED" if res.get("not_found") else "DIRECT" if out["direct"] else "n/a"
    if (c.get("expected_answer") or "").strip().lower() == "(not found)":
        out["refusal_ok"] = bool(res.get("not_found"))
    return out


def summary(rows: list) -> dict:
    by = defaultdict(Counter)
    for r in rows:
        by[r["category"]][r["outcome"]] += 1
        by["(all)"][r["outcome"]] += 1
    out = {}
    for cat, cnt in sorted(by.items()):
        rs = [r for r in rows if cat == "(all)" or r["category"] == cat]
        with_doc = [r for r in rs if r.get("expected_document")]
        at5 = sum(1 for r in with_doc if r.get("rank") and r["rank"] <= 5)
        refusals = [r for r in rs if "refusal_ok" in r]
        out[cat] = {**dict(cnt), "cases": len(rs),
                    "recall@5": f"{at5}/{len(with_doc)}" if with_doc else "-",
                    **({"refusals ok": f"{sum(r['refusal_ok'] for r in refusals)}/{len(refusals)}"} if refusals else {})}
    return out


def render(data: dict) -> str:
    lines = [f"Retrieval check {data['started']} ({len(data['rows'])} cases)", ""]
    for cat, s in data["summary"].items():
        lines.append(f"{cat:16s} " + ", ".join(f"{k} {v}" for k, v in s.items()))
    bad = [r for r in data["rows"] if r["outcome"] in ("MISSED", "REFUSED", "ERROR") and r.get("expected_document")]
    if bad:
        lines += ["", "Expected document not given to the model:"]
        for r in bad:
            lines.append(f"  [{r['category']}] {r['question'][:70]} -> {r['outcome']}"
                         f"{' (' + r['validation'][:70] + ')' if r.get('validation') else ''}"
                         f"\n      expected: {r['expected_document'][:70]}\n      given:    {'; '.join(t or '' for t in r['given'][:4])[:160]}")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--files", nargs="*", type=Path, default=FILES)
    ap.add_argument("--category")
    ap.add_argument("--score", type=Path, help="print a saved run again")
    a = ap.parse_args()
    if a.score:
        print(render(json.loads(a.score.read_text(encoding="utf-8"))))
        return 0
    cases = load(a.files, a.category)
    rows = []
    with _NoAnswer():
        for i, c in enumerate(cases, 1):
            r = check_case(c)
            rows.append({"category": c.get("category") or "", "question": c["question"], "file": c["file"],
                         "expected_document": c.get("expected_document") or "", **r})
            print(f"{i:3d}/{len(cases)} {r['outcome']:8s} [{c.get('category')}] {c['question'][:60]}", flush=True)
    data = {"started": f"{datetime.now():%Y-%m-%d %H:%M}", "rows": rows, "summary": summary(rows)}
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"check-{datetime.now():%Y%m%d-%H%M}.json"
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print("\n" + render(data) + f"\n\nSaved to {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
