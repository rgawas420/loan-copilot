"""Side-by-side sample of natural answers (NATURAL_ANSWERS_PROMPT.md, Stage 6).

A fixed set of made-up New Chat questions (no real customer: invented figures, no names or numbers) is answered twice,
as today (NATURAL_ANSWERS=off) and with the natural layout (on), including follow-up chains ("What about L&T?",
"What if the loan is 25 lakh?", "compare both") and Hindi / Marathi / Hinglish questions. Each answer is scored by
code, with no model: words, headings, questions asked, stock openers, claims not on record (answer_style.py), the
Customer Profile table still readable, and figures the figure check could not match. The answers are written side by
side to a Markdown file for the owner to read.

    python scripts/natural_answers_sample.py                       # the cost estimate only (default; no model)
    python scripts/natural_answers_sample.py --run --accept-cost   # answers with the live model: costs money
    python scripts/natural_answers_sample.py --score FILE          # score a saved run again (no model)

A run needs the owner's OK. It uses the configured answer model and counts against the month's AI budget. Document
Chat is not sampled here (it needs the partner's own files): check it in the browser with NATURAL_ANSWERS=admins.
Results go to var/natural_answers/ (git-ignored)."""
import argparse
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import BASE_DIR, get_settings  # noqa: E402

OUT = BASE_DIR / "var" / "natural_answers"
IN_TOKENS, OUT_TOKENS = 9000, 1100     # per customer-case answer, from the traces; general answers are smaller
OVERHEAD = 1.6                          # profile extraction, the follow-up router, a rewrite on some answers
USD_TO_INR = 87.0

CASE = ("Salaried customer in Pune, monthly in-hand salary ₹95,000, wants a home loan of ₹60 lakh for a flat worth "
        "₹80 lakh. CIBIL 760, no existing EMI. Which lenders should I approach?")
BL = ("Self-employed trader in Nashik, business vintage 6 years, ITR net profit ₹14 lakh last year, wants a LAP of "
      "₹45 lakh against a commercial shop. CIBIL 720, existing EMI ₹18,000. Which bank first?")

# (name, [messages in order]): each list is one conversation; every message is answered with the earlier ones as history
SAMPLES = [
    ("case_home_loan", [CASE]),
    ("case_follow_lender", [CASE, "What about L&T Finance?"]),
    ("case_follow_amount", [CASE, "What if the loan amount is ₹25 lakh?"]),
    ("case_follow_compare", [CASE, "Compare both."]),
    ("case_follow_why_not", [CASE, "Why not HDFC?"]),
    ("case_lap", [BL]),
    ("case_lap_unknown_cibil", ["Salaried customer in Mumbai, salary ₹70,000, needs a personal loan of ₹8 lakh. CIBIL "
                                "not known, no existing loans. Is he eligible?"]),
    ("case_incomplete", ["Customer wants a business loan of ₹20 lakh in Thane. What do you need from me?"]),
    ("general_definition", ["What is FOIR?"]),
    ("general_fact", ["HDFC Bank home loan ROI for salaried?"]),
    ("general_documents", ["What documents are required for LAP for a self-employed customer?"]),
    ("general_lenders", ["Which banks give loans against an NA plot in Pune?"]),
    ("hinglish_case", ["Customer ki salary 60 hazar hai, 25 lakh ka home loan chahiye Nagpur mein, CIBIL 740, koi EMI "
                       "nahi. Kaunsa bank best rahega?"]),
    ("marathi_latin", ["Customer cha pagar 80 hazar aahe, Pune madhe 40 lakh home loan pahije, CIBIL 750. Konti bank "
                       "changli?"]),
    ("hindi", ["ग्राहक की मासिक आय ₹75,000 है, ₹30 लाख का होम लोन चाहिए, CIBIL 730। कौन सा बैंक ठीक रहेगा?"]),
    ("marathi", ["ग्राहकाचा पगार ₹90,000 आहे, ₹50 लाख गृहकर्ज हवे आहे, पुण्यात. कोणती बँक चांगली?"]),
]


def _answers() -> int:
    return sum(len(msgs) for _, msgs in SAMPLES)


def _price(provider: str, model: str):
    """(input, output) USD per million tokens: the admin's price table (Admin > usage prices) first, then the seeds."""
    from app.services import usage
    from app.services.db import iso, now, read
    try:
        with read() as c:
            row = usage.price_for(c, provider, model, iso(now()))
        if row is not None:
            r = dict(row)
            return float(r["input_per_1m"]), float(r["output_per_1m"])
    except Exception:
        pass
    return next(((p[2], p[3]) for p in usage.SEED_PRICES if p[0] == provider and model.startswith(p[1])), None)


def estimate() -> dict:
    from app.rag import llm
    provider = llm.provider()
    model = llm.model_for("rag", provider)
    n = _answers()
    price = _price(provider, model)
    if price is None:
        return {"model": f"{provider}/{model}", "answers": 2 * n, "inr": None, "note": "no price on record for this model"}
    per = (IN_TOKENS * price[0] + OUT_TOKENS * price[1]) / 1e6 * USD_TO_INR * OVERHEAD
    return {"model": f"{provider}/{model}", "conversations": len(SAMPLES), "answers": 2 * n,
            "inr_per_answer": round(per, 2), "inr": round(2 * n * per, 0), "inr_high": round(2 * n * per * 1.5, 0)}


_HEADING = re.compile(r"^\s{0,3}#{1,4}\s", re.M)


def score(answer: str, unsupported: list) -> dict:
    from app.intelligence import answer_style
    from app.rag import followup
    words = len(re.findall(r"\w+", answer or ""))
    questions = [s for _, s in answer_style._prose(answer) if s.endswith("?")]
    return {"words": words, "headings": len(_HEADING.findall(answer or "")), "questions": len(questions),
            "style": answer_style.style(answer), "claims": [i.text for i in answer_style.accuracy(answer)],
            "profile_table": followup.read_table(answer) is not None, "unsupported_figures": len(unsupported or [])}


def run() -> Path:
    from app.rag import chat
    s = get_settings()
    rows = []
    try:
        for arm in ("off", "on"):
            s.natural_answers = arm
            for name, msgs in SAMPLES:
                history: list = []
                for i, q in enumerate(msgs):
                    t0 = time.monotonic()
                    try:
                        res = chat.run("kb", q, history=list(history), origin="natural_sample")
                        answer = res.get("answer") or ""
                        row = {"sample": name, "turn": i, "arm": arm, "question": q, "answer": answer,
                               "unsupported_figures": res.get("unsupported_figures") or [],
                               "route": (res.get("trace") or {}).get("route"),
                               "seconds": round(time.monotonic() - t0, 1)}
                    except Exception as e:                   # one failure does not stop the run
                        answer = ""
                        row = {"sample": name, "turn": i, "arm": arm, "question": q, "answer": "",
                               "error": f"{type(e).__name__}: {e}"[:300]}
                    rows.append(row)
                    history += [{"role": "user", "text": q}, {"role": "assistant", "text": answer}]
                    print(f"{arm:3s} {name:24s} turn {i} {'error' if row.get('error') else 'ok'}", flush=True)
    finally:
        s.natural_answers = "off"
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"sample-{datetime.now():%Y%m%d-%H%M}.json"
    path.write_text(json.dumps({"rows": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
    return path


def score_file(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    for row in data["rows"]:
        row["score"] = score(row["answer"], row.get("unsupported_figures")) if row.get("answer") else None
    summary = {}
    for arm in ("off", "on"):
        rs = [r["score"] for r in data["rows"] if r["arm"] == arm and r.get("score")]
        if not rs:
            continue
        summary[arm] = {"answers": len(rs), "avg_words": round(sum(r["words"] for r in rs) / len(rs)),
                        "avg_headings": round(sum(r["headings"] for r in rs) / len(rs), 1),
                        "over_two_questions": sum(r["questions"] > 2 for r in rs),
                        "stock_openers": sum("stock_opener" in r["style"] for r in rs),
                        "asks_held_detail": sum(any(x.startswith("asks_held_detail") for x in r["style"]) for r in rs),
                        "claims_not_on_record": sum(len(r["claims"]) for r in rs),
                        "unsupported_figures": sum(r["unsupported_figures"] for r in rs),
                        "errors": sum(1 for r in data["rows"] if r["arm"] == arm and r.get("error"))}
    data["summary"] = summary
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    _side_by_side(data, path.with_suffix(".md"))
    return summary


def _side_by_side(data: dict, path: Path):
    """One section per question: today's answer, then the natural one, each with its code score."""
    by = {(r["sample"], r["turn"], r["arm"]): r for r in data["rows"]}
    out = ["# Natural answers: side-by-side sample", "", "```", json.dumps(data.get("summary"), indent=1), "```", ""]
    for name, msgs in SAMPLES:
        for i, q in enumerate(msgs):
            out += [f"## {name} · turn {i + 1}", "", f"> {q}", ""]
            for arm, title in (("off", "Today (NATURAL_ANSWERS=off)"), ("on", "Natural (NATURAL_ANSWERS=on)")):
                r = by.get((name, i, arm)) or {}
                sc = r.get("score") or {}
                out += [f"### {title}", "", f"*{sc.get('words', 0)} words · {sc.get('headings', 0)} headings · "
                        f"{sc.get('questions', 0)} questions · style {sc.get('style') or '-'} · claims "
                        f"{len(sc.get('claims') or [])} · profile table {'yes' if sc.get('profile_table') else 'no'}*",
                        "", r.get("answer") or f"(error: {r.get('error', 'not run')})", ""]
    path.write_text("\n".join(out), encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", action="store_true", help="answer the samples with the live model")
    ap.add_argument("--accept-cost", action="store_true", help="required with --run: the estimate was accepted")
    ap.add_argument("--score", type=Path, help="score a saved run again (no model)")
    a = ap.parse_args()
    if a.score:
        print(json.dumps(score_file(a.score), indent=1))
        return 0
    print(json.dumps(estimate(), indent=1))
    if not a.run:
        print("Estimate only. Run with --run --accept-cost once the owner has accepted the cost.")
        return 0
    if not a.accept_cost:
        print("Refused: --run needs --accept-cost (the owner's OK on the estimate above).")
        return 2
    path = run()
    print(json.dumps(score_file(path), indent=1))
    print(f"Saved to {path} and {path.with_suffix('.md')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
