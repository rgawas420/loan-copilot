"""Answer accuracy report (ACCURACY_PROMPT.md, Stage 1). Read-only, no model calls, counts only.

Reads the answer log and the RAG traces and prints aggregate numbers: how answers end, what the checks found, why
"not found" happened, and a replay of the figure check on stored first drafts. No question or answer text is
printed: figures are shown only as masked shapes (letters -> a/A, digits -> 9). Safe to run on the server.

    python scripts/accuracy_report.py                     # the configured AUDIT_DB
    python scripts/accuracy_report.py --db /srv/var/audit.db --days 30
    python scripts/accuracy_report.py --json              # machine-readable, for comparing runs

The "not found" causes (audit F3):
    kb_lacks_lender      a lender is named and the keyword index has no passage naming it
    retrieval_miss       a lender is named and the index has passages naming it: search or threshold to check
    general_question     no lender, but a loan product or metric ("what is FOIR"): decision D3
    followup             read as a follow-up, or a short message after earlier turns
    out_of_scope         no lender, product or metric (greetings, other topics, gibberish)
    app_reply            the app's own reply, no search (asks, checklists)
"""
import argparse
import collections
import json
import re
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def _ro(path) -> sqlite3.Connection:
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True)


def mask(token: str) -> str:
    """A figure's shape without its value: '12-month' -> '99-aaaaa', '₹4,50,000' -> '₹9,99,999'."""
    return re.sub(r"[A-Z]", "A", re.sub(r"[a-z]", "a", re.sub(r"\d", "9", token)))


def _since(days):
    return f"date('now','-{int(days)} day')" if days else "'0000'"


def answer_log(c, days) -> dict:
    since = _since(days)
    one = lambda s: c.execute(s).fetchall()
    try:
        rows = one(f"select source, count(*), sum(not_found), sum(flagged), sum(unsupported!=''), "
                   f"sum(error_state!=''), sum(regenerated) from answer_log where ts>={since} and kind!='result' "
                   f"group by 1")
    except sqlite3.OperationalError:
        return {"error": "no answer_log table"}
    out = {"by_source": {s: dict(zip(("answers", "not_found", "flagged", "unsupported", "errors", "regenerated"), r))
                         for s, *r in rows}}
    for name, col in (("confidence", "confidence"), ("state", "state"), ("rating", "rating"),
                      ("review", "review_status"), ("language", "language")):
        out[name] = dict(one(f"select coalesce({col},''), count(*) from answer_log where ts>={since} "
                             f"and kind!='result' group by 1 order by 2 desc"))
    out["users"] = one(f"select count(distinct user_id) from answer_log where ts>={since}")[0][0]
    return out


def _bank_in_kb():
    """bank -> whether the keyword index has a passage naming it (cached)."""
    from app.rag import entities, retrieval
    seen = {}

    def has(bank: str) -> bool:
        if bank not in seen:
            try:
                seen[bank] = any(retrieval.keyword_hits(a, 3, exact=True)
                                 for a in ([bank] + entities.bank_aliases(bank))[:4])
            except Exception:
                seen[bank] = None
        return seen[bank]
    return has


def not_found_cause(d: dict, has_bank) -> str:
    plan = (d.get("retrieval") or {}).get("plan") or {}
    if not plan:
        return "app_reply"
    banks = plan.get("banks") or []
    route = d.get("route") or {}
    relation = route.get("relation") if isinstance(route, dict) else None
    if banks:
        found = [has_bank(b) for b in banks]
        if any(f is None for f in found):
            return "lender_unknown_index"
        return "retrieval_miss" if all(found) else "kb_lacks_lender"
    words = len(re.findall(r"\w+", plan.get("question") or ""))
    if plan.get("followup") or relation in ("followup", "alternative_lenders", "contact_followup") or (
            words <= 5 and (d.get("case_memory") or {}).get("turns")):
        return "followup"
    if plan.get("products") or plan.get("metrics"):
        return "general_question"
    return "out_of_scope"


def figure_replay(d: dict):
    """(flagged then, flagged by the current check) for a stored first draft, or None."""
    from app.rag import grounding
    corr = (d.get("generation") or {}).get("correction") or {}
    then = (corr.get("before") or {}).get("unsupported_figures") or []
    original = corr.get("original")
    p = d.get("prompt") or {}
    # what the check saw: the passages (context) plus the user message's other parts (sections, history, question),
    # never the system prompt, whose own example figures would hide real flags
    full = p.get("full") or ""
    context = p.get("context") or (full.split("--- HUMAN ---", 1)[1] if "--- HUMAN ---" in full else "")
    if not then or not original or not context:
        return None
    if "allowed" in p:                    # traces from 2026-12-14 keep what the check accepted (chat.Prepared.allowed_text)
        return then, grounding.verify_figures(original, p.get("context") or "", p["allowed"])
    if d.get("profile") or d.get("case_memory") or d.get("calculation"):
        # older traces: the check also accepted the app's own calculations (eligibility, EMI), which they do not
        # keep, so replaying such a draft would flag them all
        return "case"
    allowed = d.get("asked") or d.get("question") or ""
    return then, grounding.verify_figures(original, context, allowed)


def traces(c, days, replay=True) -> dict:
    since = _since(days)
    rows = c.execute(f"select origin, not_found, data from rag_traces where origin in ('chat','api') "
                     f"and ts>={since}").fetchall()
    n = collections.Counter()
    causes, shapes_then, shapes_now = collections.Counter(), collections.Counter(), collections.Counter()
    has_bank = _bank_in_kb()
    for origin, nf, data in rows:
        try:
            d = json.loads(data)
        except ValueError:
            continue
        n["traces"] += 1
        if nf:
            n["not_found"] += 1
            causes[not_found_cause(d, has_bank)] += 1
            continue
        g = d.get("generation") or {}
        if d.get("app_written"):
            n["app_written"] += 1
            continue
        n["model_answers"] += 1
        corr = g.get("correction")
        if corr:
            n["rewrite_tried"] += 1
            n["rewrite_kept"] += bool(corr.get("accepted"))
            for k, v in (corr.get("before") or {}).items():
                if v:
                    n[f"rewrite_trigger:{k}"] += 1
            if replay:
                r = figure_replay(d)
                if r == "case":
                    n["replay_skipped_case_answers"] += 1
                elif r is not None:
                    then, now = r
                    n["replayed_drafts"] += 1
                    n["replay_flags_then"] += len(then)
                    n["replay_flags_now"] += len(now)
                    n["replay_drafts_clean_now"] += not now
                    shapes_then.update(mask(f) for f in then)
                    shapes_now.update(mask(f) for f in now)
        lc = g.get("live_check")
        if lc:
            first = lc.get("first") or {}
            n["live_ran"] += 1
            n[f"live_first:{first.get('verdict')}"] += 1
            n["live_claims"] += int(first.get("claims") or 0)
            n["live_unsupported"] += int(first.get("unsupported") or 0)
            n["live_partial"] += int(first.get("partial") or 0)
            n["live_had_unsupported"] += bool(first.get("unsupported"))
            n["live_rewrite_kept"] += bool(lc.get("accepted"))
        else:
            n["live_not_run"] += 1
        n["final_unsupported_figures"] += bool(d.get("unsupported_figures"))
        n["final_contact_mismatches"] += bool(d.get("contact_mismatches"))
        n["final_invalid_citations"] += bool(d.get("invalid_citations"))
    return {"counts": dict(n), "not_found_causes": dict(causes.most_common()),
            "flag_shapes_then": dict(shapes_then.most_common(15)), "flag_shapes_now": dict(shapes_now.most_common(15))}


def _pct(a, b):
    return f"{a} of {b} ({100 * a / b:.0f}%)" if b else f"{a} of 0"


def render(rep: dict) -> str:
    t, al = rep["traces"]["counts"], rep["answer_log"]
    get = lambda k: t.get(k, 0)
    out = [f"Answer accuracy report ({rep['db']}, last {rep['days'] or 'all'} days)", ""]
    for s, v in (al.get("by_source") or {}).items():
        out.append(f"answer log {s:4s}: {v['answers']} answers, not found {_pct(v['not_found'] or 0, v['answers'])}, "
                   f"errors {v['errors']}, regenerated {v['regenerated']}")
    if al.get("confidence"):
        out.append("confidence: " + ", ".join(f"{k or '(none)'} {v}" for k, v in al["confidence"].items()))
        out.append("rating: " + ", ".join(f"{k or '(none)'} {v}" for k, v in al["rating"].items())
                   + " | review: " + ", ".join(f"{k} {v}" for k, v in al["review"].items()))
    out += ["", f"traces {get('traces')}: model answers {get('model_answers')}, app-written {get('app_written')}, "
                f"not found {get('not_found')}",
            "not found causes: " + ", ".join(f"{k} {v}" for k, v in rep["traces"]["not_found_causes"].items()),
            f"first draft rewritten: {_pct(get('rewrite_tried'), get('model_answers'))}, kept {get('rewrite_kept')}",
            "  triggers: " + ", ".join(f"{k.split(':')[1]} {v}" for k, v in t.items() if k.startswith("rewrite_trigger:")),
            f"live claim check: ran {get('live_ran')}, not run {get('live_not_run')}; first PASS {get('live_first:PASS')}"
            f" WARN {get('live_first:WARN')} FAIL {get('live_first:FAIL')} ERROR {get('live_first:ERROR')}",
            f"  claims {get('live_claims')}, unsupported {_pct(get('live_unsupported'), get('live_claims'))}, "
            f"partial {get('live_partial')}; answers with unsupported {get('live_had_unsupported')}, "
            f"rewrite kept {get('live_rewrite_kept')}",
            f"final answers with unsupported figures {get('final_unsupported_figures')}, contact mismatches "
            f"{get('final_contact_mismatches')}, invalid citations {get('final_invalid_citations')}"]
    if get("replayed_drafts"):
        out += ["", f"figure check replay on {get('replayed_drafts')} flagged first drafts: flags then "
                    f"{get('replay_flags_then')}, with today's check {get('replay_flags_now')}; drafts now clean "
                    f"{get('replay_drafts_clean_now')} (customer-case drafts not replayable: "
                    f"{get('replay_skipped_case_answers')})",
                "  shapes then: " + ", ".join(f"{k} {v}" for k, v in rep["traces"]["flag_shapes_then"].items()),
                "  shapes now:  " + ", ".join(f"{k} {v}" for k, v in rep["traces"]["flag_shapes_now"].items())]
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", type=Path, help="audit database (default: AUDIT_DB)")
    ap.add_argument("--days", type=int, default=0, help="only the last N days (default: all)")
    ap.add_argument("--no-replay", action="store_true", help="skip the figure-check replay")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    if a.db is None:
        from app.core.config import get_settings
        a.db = get_settings().audit_db
    c = _ro(a.db)
    rep = {"db": str(a.db), "days": a.days, "answer_log": answer_log(c, a.days),
           "traces": traces(c, a.days, replay=not a.no_replay)}
    print(json.dumps(rep, indent=1, ensure_ascii=False) if a.json else render(rep))
    return 0


if __name__ == "__main__":
    sys.exit(main())
