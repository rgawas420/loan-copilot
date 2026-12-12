"""Stage 2 of REPORT_PATTERNS_PROMPT.md: the one-off model pass that drafts blueprint wording (owner's decision 5).

    python scripts/report_patterns_draft.py --estimate        # tokens and cost, no call
    python scripts/report_patterns_draft.py --run [--only ID]  # call the model, stop before the budget is passed

Sends only redacted build-split cases (var/report_patterns/redacted.jsonl) and the code's statistics
(var/report_patterns/stats.json). Drafts go to var/report_patterns/drafts/ (git-ignored): a person edits them into
app/report_patterns/*.yaml, and an admin approves each version before any answer uses it.
"""
import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import report_cases as rc                 # noqa: E402
from app.services import report_patterns_build as rb        # noqa: E402

DRAFTS = rc.STORE / "drafts"
STATS = rc.STORE / "stats.json"
MODEL = "gpt-5.5"
PRICE_IN, PRICE_OUT = 1.25, 10.00            # US$ per million tokens (app/services/usage.py SEED_PRICES)
INR_PER_USD = 87.0
BUDGET_INR = 100.0
OUT_TOKENS_EST = 5000                         # per call, reasoning included (estimate only)
MODULE_CASE_WORDS = 500                       # a module prompt carries the parts of each case about the issue

FAMILY_NAMES = {"business_loan": "unsecured business loans (fresh, BT + top-up, with OD)",
                "education_domestic": "education loans for courses in India",
                "education_abroad": "education loans for study abroad",
                "lap": "loans against property, including commercial LAP and lease rental discounting",
                "personal_loan": "personal loans for salaried customers (including BT + top-up and OD/flexi)",
                "home_loan": "home loans (purchase, construction, BT + top-up)",
                "vehicle": "car, commercial vehicle, tractor, construction equipment and machinery loans",
                "working_capital": "working capital: cash credit and overdraft limits"}
MODULE_NAMES = {"bt_topup": "a balance transfer and/or top-up of an existing loan",
                "adverse_credit": "adverse credit: DPD, settled or written-off accounts, bounces, many enquiries",
                "card_utilisation": "high credit card utilisation",
                "income_mismatch": "income documents that disagree: GST, ITR and banking; cash-heavy income; "
                                   "several bank accounts",
                "property_legal": "property legal or zoning questions: NA, gaothan, agricultural land, title, "
                                  "HUF / trust / school property, approvals",
                "co_borrower_income": "a co-borrower's or guarantor's income being relied on",
                "related_party_income": "income from a related party (a tenant or buyer owned by the family)",
                "retired_borrower": "a retired or near-retirement borrower, pension income"}

RULES = """RULES FOR WHAT YOU WRITE (each one is checked by code; a draft that breaks one is thrown away):
1. Learn HOW the examples analyse and present a case, never WHAT they say. Write instructions for a writer who will
   report on a NEW customer of this kind, using that customer's own data and the lenders the app's rules engine
   matched.
2. No figures at all: no rupee amounts, no percentages, no "lakh"/"crore" amounts, no rates, no FOIR / LTV / DSCR
   limits, no day counts except in "tat". Say "the assumed FOIR limits" or "the lender's DSCR floor": the values come
   from the app's formula code and an admin assumptions table.
3. No lender, bank, NBFC, scheme or product brand names. Say "the first lender", "a public-sector bank", "the
   lender's education scheme".
4. No place, person or business names. The examples' [PLACE], [PERSON], [BUSINESS]â€¦ are removed details.
5. Do not copy sentences: never more than six consecutive words from any example.
6. The examples quote public web pages, a policy booklet and RM spreadsheets. The new report never cites web pages,
   files or row numbers; sources are shown to admins only.
7. Lender statuses, rates, limits, banker contacts, UM codes and payouts come from the app, never from the writer.
8. Every assumption the writer makes about an unclear input must be stated as an assumption.
9. Plain, direct English for Indian loan partners (DSAs). Each instruction one sentence, at most about 35 words.
"""

SECTION_MEANING = """THE REPORT'S SECTIONS (ids, in this order; the app's approved layout):
- case_summary: one-line verdict (what is supportable, what is not yet), who the customer is and what they need,
  stated assumptions about unclear inputs, the customer profile table
- what_decides: "What decides this case": the few open points that decide approval, each with why it matters and the
  evidence that settles it (issue modules add their own blocks here)
- eligibility_calculation: the app's calculation tables and what they mean for this case
- suitable_lenders: lender comparison table, the first two or three lenders and why, lenders that do not fit and
  why, structuring options (smaller amount, co-applicant, closing a loan, a different product)
- documents_required: documents by category, specific to this case's issues
- bankers: the app's banker table with UM codes (filled by the app; give only how to introduce it)
- sources: the app's sources table (filled by the app)
- closing: what to get confirmed before paying login or valuation fees, next steps, the planning TAT
"""


def _catalogue() -> str:
    from app.rag.formulas import FORMULAS
    from app.services.report_blueprints import PLANNED_CALCS
    lines = [f"- {fid}: {f.name}" for fid, f in FORMULAS.items()]
    lines += [f"- {cid}: {d} (being added)" for cid, d in PLANNED_CALCS.items()]
    return "CALCULATION IDS YOU MAY USE (the app computes them; never write their values):\n" + "\n".join(lines)


PRODUCT_SHAPE = """Return one JSON object with exactly these keys:
{"title": str,
 "profiles": [customer profiles this covers, e.g. "Salaried", "Self-Employed Business", "Student with co-borrower"],
 "opening": [2-4 rules for the first lines of the report],
 "sections": [{"id": section id, "blocks": [1-6 instructions for that section]}, ...] (all 8 sections, in order),
 "calculations": [{"id": calculation id, "show": what to show and how to explain it, "when": when it applies or ""}],
 "lender_table_columns": [3-6 column names],
 "placement_notes": [how to explain the first lenders, non-fits and structuring options],
 "decisive_points": [the points that usually decide such a case, each with the evidence that settles it],
 "red_flags": [what to look for in the partner's inputs],
 "cautions": [case-specific cautions the examples use; never boilerplate],
 "document_categories": [{"category": str, "items": [documents]}],
 "exemplars": [at most 2 {"section": section id, "text": a short passage (under 200 words) showing the writing
   style, with EVERY figure and name as a {slot} such as {requested_amount}, {emi}, {foir_at_limit}, {lender_1},
   {customer_profile}}],
 "tat": {"low": int, "high": int, "unit": "working days" or "weeks"} or null (a planning range only if the
   examples give one for this kind of loan)}
"""

MODULE_SHAPE = """Return one JSON object with exactly these keys:
{"title": str,
 "heading": the block's title in "What decides this case" (e.g. "Why the recent DPD matters"),
 "applies_to": ["all"] or a list of loan family ids,
 "triggers": [case-insensitive regular expressions that find this issue in a partner's typed case],
 "case_rules": [conditions on intake answers, written "key op value", e.g. "bounces_6m > 0"],
 "why_it_matters": [1-3 sentences, generic],
 "lender_checks": [what the lender will check],
 "evidence": [what the partner should collect to settle it],
 "effect": [how it changes the amount, the structure or the lender choice],
 "structuring_options": [ways to make the case workable],
 "documents": [documents specific to this issue],
 "calculations": [{"id": calculation id, "show": str, "when": str}],
 "exemplar": {"section": "what_decides", "text": under 150 words, every figure and name as a {slot}} or null}
Intake answer keys you may use in case_rules: bounces_6m, max_dpd_6m, overdue_6m, settled_writtenoff, enquiries_6m,
cibil, card_dues, card_limit, existing_emi, bt_outstanding, age, retirement_age, co_applicant_income, property_type,
legal_category, ownership_proof, gst_turnover, itr_turnover, banking_turnover, cash_share.
"""


def records():
    return rc.build_cases(json.loads(l) for l in rc.REDACTED.read_text(encoding="utf-8").splitlines() if l.strip())


def _module_excerpt(r: dict, module: str) -> str:
    """The question and the answer's parts about the issue (blocks that mention it, and the section under a heading
    that does)."""
    rx = rb.MODULES[module]
    keep, under = [], False
    for b in r["blocks"]:
        t = b.get("text") or " | ".join(b.get("header", []) + b.get("cells", []))
        if b["kind"] == "heading":
            under = bool(rx.search(t))
            if under:
                keep.append(f"## {t}")
            continue
        if under or rx.search(t):
            keep.append(("- " if b["kind"] == "bullet" else "") + t)
    body = " ".join("\n".join(keep).split()[:MODULE_CASE_WORDS])
    return f"### CASE {r['no']} ({r['loan_type']})\nQUESTION:\n{r['question']['text']}\nANSWER (parts about this issue):\n{body}"


def prompts():
    stats = json.loads(STATS.read_text(encoding="utf-8"))
    recs = records()
    catalogue = _catalogue()
    out = {}
    for fam, name in FAMILY_NAMES.items():
        cases = [r for r in recs if r["family"] == fam]
        s = dict(stats["families"][fam])
        out[fam] = ("You are a senior Indian retail and SME credit analyst designing a REPORT BLUEPRINT: the structure "
                    f"and reasoning a loan assessment report follows for {name}.\n\n{RULES}\n{SECTION_MEANING}\n"
                    f"{catalogue}\n\nSTATISTICS COMPUTED BY CODE FROM THESE EXAMPLES:\n"
                    f"{json.dumps(s, ensure_ascii=False)}\n\n{PRODUCT_SHAPE}\n\n"
                    f"THE {len(cases)} APPROVED EXAMPLE REPORTS (redacted):\n\n"
                    + "\n\n".join(rb.render(r) for r in cases))
    for mod, name in MODULE_NAMES.items():
        cases = [r for r in recs if mod in rb.modules_of(r)]
        s = dict(stats["modules"][mod])
        out[mod] = ("You are a senior Indian retail and SME credit analyst designing an ISSUE MODULE: a short block "
                    f"a loan assessment report adds when the case shows {name}. It sits under \"What decides this "
                    f"case\".\n\n{RULES}\n{catalogue}\n\nSTATISTICS COMPUTED BY CODE:\n"
                    f"{json.dumps(s, ensure_ascii=False)}\n\n{MODULE_SHAPE}\n\n"
                    f"EXCERPTS FROM THE {len(cases)} APPROVED EXAMPLE REPORTS THAT SHOW THIS ISSUE (redacted):\n\n"
                    + "\n\n".join(_module_excerpt(r, mod) for r in cases))
    return out


def _tokens(text: str) -> int:
    try:
        import tiktoken
        return len(tiktoken.get_encoding("o200k_base").encode(text))
    except Exception:
        return len(text) // 4


def _inr(tin: int, tout: int) -> float:
    return (tin * PRICE_IN + tout * PRICE_OUT) / 1e6 * INR_PER_USD


def estimate(ps: dict) -> float:
    total_in = 0
    for k, p in ps.items():
        t = _tokens(p)
        total_in += t
        print(f"  {k}: {t:,} input tokens")
    cost = _inr(total_in, OUT_TOKENS_EST * len(ps))
    print(f"{len(ps)} calls, {total_in:,} input tokens, about {OUT_TOKENS_EST * len(ps):,} output tokens "
          f"(reasoning included): about Rs {cost:.0f} on {MODEL} (budget Rs {BUDGET_INR:.0f})")
    return cost


def run(ps: dict, only=None):
    from app.rag.llm import _build_openai, _freeze
    llm = _build_openai(_freeze({"model": MODEL, "max_tokens": 24000, "timeout": 600, "reasoning_effort": "low"}))
    llm = llm.bind(response_format={"type": "json_object"})
    DRAFTS.mkdir(parents=True, exist_ok=True)
    spent, log = 0.0, []
    for k, p in ps.items():
        if only and k not in only:
            continue
        need = _inr(_tokens(p), OUT_TOKENS_EST)
        if spent + need > BUDGET_INR:
            print(f"stopped before {k}: Rs {spent:.0f} spent, next call about Rs {need:.0f}, budget Rs {BUDGET_INR:.0f}")
            break
        t0 = time.time()
        resp = llm.invoke(p)
        u = getattr(resp, "usage_metadata", None) or {}
        tin, tout = u.get("input_tokens", 0), u.get("output_tokens", 0)
        cost = _inr(tin, tout)
        spent += cost
        try:
            draft = json.loads(resp.content)
        except json.JSONDecodeError:
            draft = {"_unparsed": resp.content}
        (DRAFTS / f"{k}.json").write_text(json.dumps(draft, ensure_ascii=False, indent=1), encoding="utf-8")
        log.append({"id": k, "input_tokens": tin, "output_tokens": tout, "inr": round(cost, 2),
                    "seconds": round(time.time() - t0)})
        print(f"  {k}: {tin:,} in, {tout:,} out, Rs {cost:.2f}, {time.time() - t0:.0f}s")
    (DRAFTS / "_cost.json").write_text(json.dumps({"model": MODEL, "calls": log, "inr": round(spent, 2)}, indent=1),
                                       encoding="utf-8")
    print(f"spent about Rs {spent:.2f}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--estimate", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--only", nargs="*")
    a = ap.parse_args(argv)
    ps = prompts()
    if a.only:
        ps = {k: v for k, v in ps.items() if k in a.only}
    cost = estimate(ps)
    if a.run:
        if cost > BUDGET_INR:
            print("estimate is over budget: not run")
            return 1
        run(ps, a.only)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
