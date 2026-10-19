"""Benchmark Document Chat: storage, latency, token cost and accuracy across document sizes, question counts and
the three setups.

  keyword    every document searched by keyword (BM25) only: no embeddings at all
  hybrid     the default: documents above DOC_CHAT_SMALL_CHUNKS chunks get a per-chat embedding index
  retained   hybrid, saved for future chats: a second chat reuses it without reading it again

Documents are synthetic PDFs (small / medium / large) with facts planted on known pages, half named by a code ("the
processing fee for scheme QX-12016 is 1.37%") and half by a made-up word ("the bounce charge under the Velora
programme is Rs 450"); each question asks for one of them. Three more facts per document are asked in other words
than the document uses ("close my loan early" for "foreclosure charge"): the "paraphrase" rows. The filler around
them is a jumble of loan words, so every chunk looks alike to an embedding model: these rows are a worst case for
embeddings, not a fair measure of them. For that, use your own documents with a question list (--sample-questions). Accuracy is whether the planted figure is in the
passages that would be sent to the model (retrieval accuracy); with --llm the model also answers and accuracy is
whether the figure is in its answer (this calls the configured model and costs tokens). Cost is the input tokens
the passages would take (context characters / 3.5) at --price-per-1m.

Runs in a throwaway folder: nothing touches var/doc_chat, the knowledge base or any user's data.

    python scripts/benchmark_document_chat.py                       # all sizes, all setups, 1/5/20 questions
    python scripts/benchmark_document_chat.py --sizes small,medium --questions 1,5 --out bench.json
    python scripts/benchmark_document_chat.py --sample my.pdf        # also time your own file
    python scripts/benchmark_document_chat.py --sizes small --sample policy.pdf --sample-questions qs.json

qs.json: [{"q": "What is the maximum LTV for commercial property?", "expect": "60%"}, ...]; each sample file is then
also measured in every setup, with its own accuracy.
"""
import argparse
import json
import os
import random
import shutil
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
WORK = Path(tempfile.mkdtemp(prefix="docchat-bench-"))
os.environ["DOC_CHAT_DIR"] = str(WORK / "doc_chat")       # before the app reads its settings
os.environ["DOC_CHAT_DB"] = str(WORK / "doc_chat.db")
os.environ.setdefault("WARMUP", "false")

SIZES = {"small": 5, "medium": 60, "large": 300}          # pages
OWNER = 1
WORDS = ("loan applicant property income tenure lender branch eligibility salaried self-employed collateral "
         "valuation sanction disbursal margin obligation bureau score repayment foreclosure moratorium guarantor "
         "co-applicant documentation verification underwriting policy exception deviation approval committee "
         "residential commercial industrial plot builder construction balance transfer top-up overdraft").split()


def _filler(rng: random.Random, n_chars: int) -> str:
    out, size = [], 0
    while size < n_chars:
        s = " ".join(rng.choice(WORDS) for _ in range(rng.randint(8, 18))).capitalize() + "."
        out.append(s)
        size += len(s) + 1
    return " ".join(out)


# Asked in other words than the document's (no shared distinctive term): where embeddings should earn their cost.
PARAPHRASE = [
    ("Prepaying the facility within the first twelve months attracts a foreclosure levy of 4.25 percent.",
     "How much do I pay if I close my loan early in the first year?", "4.25 percent"),
    ("Borrowers aged above 67 years must add an earning family member below 60 as joint obligant.",
     "Is there an age cap for applicants, and what if someone is older?", "67 years"),
    ("Stamp duty and registration costs of 6.8 percent of the agreement value are borne by the mortgagor.",
     "Who pays the government fees for registering the property and how much are they?", "6.8 percent"),
]


def _name(rng: random.Random) -> str:
    return "".join(rng.choice(a) for a in ("BDKLMRTV", "aeiou", "lnrs", "aeiou", "ckmnrt", "a")).capitalize()


def make_pdf(path: Path, pages: int, seed: int) -> list:
    """A PDF of `pages` pages of loan-policy-like prose with one planted fact on about every fifth page.
    Returns the facts: [(question, expected figure, page)]."""
    import pymupdf
    rng = random.Random(seed)
    facts, para = [], {max(1, round(pages * k / 4)): PARAPHRASE[k - 1] for k in (1, 2, 3)}
    doc = pymupdf.open()
    for p in range(1, pages + 1):
        text = _filler(rng, 2200)
        if p % 5 == 1 or pages <= 5:
            if len(facts) % 2 == 0:                      # named by a code
                code = f"QX-{seed % 100}{p:03d}"
                fee, tenure = f"{rng.randint(25, 299) / 100:.2f}%", f"{rng.choice([84, 120, 180, 240, 300])} months"
                fact = f" For scheme code {code}, the processing fee is {fee} and the maximum tenure is {tenure}. "
                q, expect = f"What is the processing fee for scheme {code}?", fee
            else:                                        # named by a word: no exact code to pin
                name, amt = _name(rng), f"Rs {rng.randint(10, 99) * 50}"
                fact = f" Under the {name} programme, the cheque bounce charge is {amt} per instance. "
                q, expect = f"What is the cheque bounce charge under the {name} programme?", amt
            cut = rng.randint(0, len(text) // 2)
            text = text[:cut] + fact + text[cut:]
            facts.append((q, expect, p))
        if p in para:
            fact, q, expect = para[p]
            cut = rng.randint(len(text) // 2, len(text) - 1)
            text = text[:cut] + " " + fact + " " + text[cut:]
            facts.append((q, expect, p, "paraphrase"))
        page = doc.new_page()
        page.insert_textbox(pymupdf.Rect(40, 40, 555, 800), f"Page {p}\n" + text, fontsize=8)
    doc.save(str(path))
    doc.close()
    return facts


def _pct(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(p / 100 * (len(xs) - 1))))] if xs else None


def _event_detail(fid: str) -> dict:
    from contextlib import closing
    from app.services import doc_chat_store as store
    with closing(store._conn()) as c:
        r = c.execute("SELECT detail FROM doc_events WHERE file_id=? AND kind='file_processed' ORDER BY id DESC LIMIT 1",
                      (fid,)).fetchone()
    return json.loads(r["detail"]) if r else {}


def upload_and_read(sid: str, path: Path) -> dict:
    from app.services import doc_chat_process as process, doc_chat_store as store
    t0 = time.perf_counter()
    with open(path, "rb") as fh:
        f = store.add_file(OWNER, sid, path.name, fh)
    if f["status"] == "uploaded":
        process.process(f["id"])
    row = store.file_by_id(f["id"])
    return {"file": f, "status": row["status"], "ready_s": round(time.perf_counter() - t0, 3),
            "disk_bytes": store._dir_bytes(store.file_dir(row)), "detail": _event_detail(f["id"])}


def ask(sid: str, questions: list, use_llm: bool) -> dict:
    from app.rag import doc_chat_search
    from app.services import doc_chat_store as store
    files = store.session_files(OWNER, sid)
    lat, chars, hits, first = [], [], 0, None
    for i, (q, expect, _page) in enumerate(questions):
        t0 = time.perf_counter()
        if use_llm:
            from app.rag.doc_chat_answer import answer_stream
            text = "".join(p for k, p in answer_stream(OWNER, sid, q) if k == "token")
            found = expect in text
            meta = store.messages(OWNER, sid, limit=1)[-1]["meta"]
            chars.append(meta.get("context_chars", 0))
        else:
            passages = doc_chat_search.search(q, files)
            found = any(expect in p.text for p in passages)
            chars.append(sum(len(p.text) for p in passages))
        dt = time.perf_counter() - t0
        first = dt if first is None else first
        lat.append(dt)
        hits += found
    return {"n": len(questions), "accuracy": round(hits / len(questions), 3), "first_s": round(first, 3),
            "mean_s": round(statistics.mean(lat), 3), "p95_s": round(_pct(lat, 95), 3),
            "context_chars": round(statistics.mean(chars)), "input_tokens": round(statistics.mean(chars) / 3.5)}


def run_setup(setup: str, docs: dict, counts: list, use_llm: bool, price: float) -> list:
    from app.core.config import get_settings
    from app.services import doc_chat_store as store
    store.update_conf({"small_chunks": 100000 if setup == "keyword" else get_settings().doc_chat_small_chunks,
                       "max_pages": 5000, "max_file_mb": 200, "retained_quota_mb": 10000})
    rows = []
    for size, (path, facts) in docs.items():
        sid = store.create_session(OWNER, f"bench {setup} {size}")["id"]
        up = upload_and_read(sid, path)
        if up["status"] != "ready":
            rows.append({"setup": setup, "size": size, "error": up["status"]})
            continue
        reuse_s = None
        if setup == "retained":                     # saved, then used from a second chat with no re-reading
            store.set_retained(OWNER, sid, up["file"]["id"], True)
            sid2 = store.create_session(OWNER, f"bench reuse {size}")["id"]
            t0 = time.perf_counter()
            store.attach_saved(OWNER, sid2, up["file"]["id"])
            reuse_s = round(time.perf_counter() - t0, 3)
            sid = sid2
        d = up["detail"]
        base = {"setup": setup, "size": size, "pages": d.get("pages"), "upload_bytes": path.stat().st_size,
                "disk_bytes": up["disk_bytes"] if setup != "retained" else store._dir_bytes(
                    store.file_dir(store.file_by_id(up["file"]["id"]))),
                "chunks": d.get("chunks"), "embedded": d.get("embedded"), "ready_s": up["ready_s"],
                "extract_s": d.get("extract_s"), "index_s": d.get("index_s"), "rss_peak_mb": d.get("rss_peak_mb"),
                "cpu_s": d.get("cpu_s"), "reuse_ready_s": reuse_s}
        named = [f for f in facts if len(f) == 3]
        rng = random.Random(len(named))
        for n in counts:
            qs = [named[i % len(named)] for i in range(n)] if n > len(named) else rng.sample(named, n)
            a = ask(sid, qs, use_llm)
            rows.append({**base, "questions": n, **a,
                         "cost_per_question_usd": round(a["input_tokens"] * price / 1e6, 6)})
        if any(len(f) == 4 for f in facts):
            a = ask(sid, [f[:3] for f in facts if len(f) == 4], use_llm)
            rows.append({**base, "questions": "paraphrase", **a,
                         "cost_per_question_usd": round(a["input_tokens"] * price / 1e6, 6)})
        print(f"  {setup:8} {size:6} ready {up['ready_s']:.2f}s  "
              + "  ".join(f"q{r['questions']}: acc {r['accuracy']:.0%} {r['mean_s'] * 1000:.0f}ms"
                          for r in rows if r.get("setup") == setup and r.get("size") == size), flush=True)
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sizes", default="small,medium,large")
    ap.add_argument("--setups", default="keyword,hybrid,retained")
    ap.add_argument("--questions", default="1,5,20")
    ap.add_argument("--llm", action="store_true", help="also let the model answer (costs tokens)")
    ap.add_argument("--price-per-1m", type=float, default=0.15, help="input price, USD per 1M tokens")
    ap.add_argument("--sample", action="append", default=[], help="your own file to measure as well")
    ap.add_argument("--sample-questions", help='JSON list of {"q": ..., "expect": ...} about the sample files')
    ap.add_argument("--out", help="write the results as JSON here")
    args = ap.parse_args()
    counts = [int(x) for x in args.questions.split(",")]
    try:
        print(f"Generating documents in {WORK} ...", flush=True)
        docs = {}
        for i, size in enumerate(x for x in args.sizes.split(",") if x):
            path = WORK / f"bench-{size}.pdf"
            docs[size] = (path, make_pdf(path, SIZES[size], seed=11 + i))
        if args.sample and args.sample_questions:            # your files, with your questions, in every setup
            qs = [(x["q"], x["expect"], None) for x in json.loads(Path(args.sample_questions).read_text(encoding="utf-8"))]
            for src in map(Path, args.sample):
                dst = WORK / src.name
                shutil.copy(src, dst)
                docs[f"sample:{src.name}"] = (dst, qs)
        from app.rag.vectorstore import get_embeddings
        t0 = time.perf_counter()
        get_embeddings().embed_query("warm up")       # loaded once per server, not per chat: kept out of the timings
        print(f"Embedding model loaded in {time.perf_counter() - t0:.1f}s", flush=True)
        rows = []
        for setup in args.setups.split(","):
            rows += run_setup(setup, docs, counts, args.llm, args.price_per_1m)
        samples = []
        if args.sample and not args.sample_questions:
            from app.services import doc_chat_store as store
            store.update_conf({"small_chunks": 40})
            sid = store.create_session(OWNER, "bench samples")["id"]
            for s in args.sample:
                src = Path(s)
                dst = WORK / src.name
                shutil.copy(src, dst)
                up = upload_and_read(sid, dst)
                samples.append({"file": src.name, "status": up["status"], "ready_s": up["ready_s"],
                                "disk_bytes": up["disk_bytes"], **up["detail"]})
        print()
        hdr = ("setup", "size", "pages", "questions", "accuracy", "ready_s", "first_s", "mean_s", "p95_s",
               "input_tokens", "cost_per_question_usd", "disk_bytes", "rss_peak_mb")
        print(" | ".join(hdr))
        for r in rows:
            print(" | ".join(str(r.get(h, "")) for h in hdr))
        for s in samples:
            print(f"sample {s['file']}: {s['status']} in {s['ready_s']}s, {s.get('pages')} pages, "
                  f"{s.get('chunks')} chunks, {s['disk_bytes']} bytes on disk, peak {s.get('rss_peak_mb')} MB")
        if args.out:
            Path(args.out).write_text(json.dumps({"rows": rows, "samples": samples, "llm": args.llm,
                                                  "price_per_1m": args.price_per_1m}, indent=2), encoding="utf-8")
            print(f"\nWrote {args.out}")
    finally:
        shutil.rmtree(WORK, ignore_errors=True)


if __name__ == "__main__":
    main()
