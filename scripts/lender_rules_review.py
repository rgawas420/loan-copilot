"""A review list of PENDING policy facts for the credit team, ranked by how close each lender and loan type is to a
rules-engine program (app/services/fact_programs.py builds programs from APPROVED facts only).

Read-only: nothing is approved, changed or written to any database. For each lender and loan type it asks "if the
credit team approved these facts as they are, would the app build a program, and what would stop it?", using the
app's own builder, and lists every fact with its quote and source so each one can be checked before approval.

    python scripts/lender_rules_review.py                    # data/policy_review/lender_rules_review_<date>.xlsx
    python scripts/lender_rules_review.py --out review.xlsx

Approve in Admin console > Data quality > Lender rules (or Policy facts); this file is only the checklist."""
import argparse
import re
import sqlite3
import sys
from collections import Counter, defaultdict
from contextlib import closing
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

ELIGIBILITY = ("min_cibil", "foir", "ltv", "min_income", "min_amount", "max_amount", "age", "roi", "tenure")
POLICY_FOLDER = {"system (sheet extraction)": "Policy folder (rate sheet / policy)",
                 "system (structured package)": "Policy folder (structured import)"}
CHAT = "Partner chat history (pasted flyer)"
# product names the questionnaire does not use, and the loan type a reviewer would probably file them under
PRODUCT_HINT = {"car loan": "New Car or Used Car", "unsecured business": "Business Loan", "self employee": "(a profile, not a product)",
                "salaried": "(a profile, not a product)", "rental asset loan": "LRD", "term loan (secured)": "LAP or Machinery Loan",
                "commercial purchase": "LAP or Home Loan", "industrial property": "LAP", "": "(no product given)",
                "unknown": "(no product given)"}
TIER = {1: "1 - Program if approved", 2: "2 - One step away", 3: "3 - Needs a minimum CIBIL", 4: "4 - Not enough yet"}


_FILLER = {"ltd", "limited", "pvt", "private", "india", "the", "co", "company", "bank", "and"}
# customer categories that mean "every customer" or a profile, which the app's builder (fact_programs.profile_of)
# does not recognise today: facts with them are set aside as if they needed a hand-written rule
UNRECOGNISED_GENERAL = re.compile(r"^\s*(everyone|all|all customers|any|general|everybody|na|n/a)\s*$", re.I)
UNRECOGNISED_SALARIED = re.compile(r"^\s*(sal|bank salaried|salaried\w*|cat\s*[a-c]\s*salaried)\s*$", re.I)


def same_lender(name: str) -> str:
    """A loose key for spotting one lender written two ways ("DBS Bank India" / "DBS Bank India Ltd")."""
    words = re.findall(r"[a-z0-9]+", (name or "").lower())
    return " ".join(w for w in words if w not in _FILLER) or (name or "").lower()


def origin(by: str) -> str:
    return POLICY_FOLDER.get(by or "", CHAT if "chatgpt" in (by or "").lower() else (by or "unknown"))


def pending_facts(db_path: Path):
    with closing(sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)) as c:   # read-only
        c.row_factory = sqlite3.Row
        return [dict(r) for r in c.execute(
            "SELECT * FROM policy_facts WHERE status='pending' AND fact IN (%s)" % ",".join("?" * len(ELIGIBILITY)),
            ELIGIBILITY)]


def flags(f: dict, group_conflicts: set) -> list:
    """Problems a reviewer should look at before approving this fact."""
    from app.services import fact_programs
    from app.services.fact_extraction import _norm, _occurs
    out = []
    quote = f.get("evidence") or ""
    if not quote.strip():
        out.append("no quote: check the source")
    elif not _occurs(f["value"], _norm(quote)):
        out.append("the value is not in the quote: possible misreading")
    if f["fact"] in ("min_cibil", "foir", "ltv", "min_income", "min_amount", "max_amount", "age", "roi", "tenure") \
            and not fact_programs.parse(f["fact"], f["value"]):
        out.append("the app cannot read this value as a number: rewrite it when approving")
    cat = f.get("customer_category") or ""
    if fact_programs.profile_of(cat) is None:
        if UNRECOGNISED_GENERAL.match(cat) or UNRECOGNISED_SALARIED.match(cat):
            out.append(f"'{cat}' means every customer / salaried, but the app does not read it so: clear or change the "
                       "category when approving, or the fact is not used")
        else:
            out.append(f"applies only to '{cat}': needs a hand-written rule, not used automatically")
    if f.get("amount_min") is not None or f.get("amount_max") is not None:
        out.append("applies to one loan-amount slab: not used automatically")
    if f["fact"] in group_conflicts:
        out.append("another pending fact gives a different value for the same customers: approve one")
    if f.get("page") == "OCR text" or "ocr" in (f.get("page") or "").lower():
        out.append("read by OCR from an image: check the figure against the image")
    return out


def assess(rows: list, hand_written: set):
    """{(lender, product): {...}}: what approving these rows as they are would build, and what stops it."""
    from app.rag.questionnaire import LOAN_TYPES
    from app.services import fact_programs
    groups, spellings = defaultdict(list), defaultdict(Counter)
    for f in rows:                                        # one lender however it is written, as the builder reads it
        g = (fact_programs.lender_group(f["lender"]), f["product"] or "")
        groups[g].append(f)
        spellings[g[0]][f["lender"]] += 1
    out = {}
    for g, fs in groups.items():
        lender, product = fact_programs._display(spellings[g[0]]), g[1]
        programs, report = fact_programs.build([{**f, "status": "approved"} for f in fs], hand_written)
        usable = [f for f in fs if fact_programs.profile_of(f.get("customer_category") or "") is not None
                  and f.get("amount_min") is None and f.get("amount_max") is None]
        fields, values, conflicts = {}, defaultdict(set), set()
        for f in usable:
            for k, v in fact_programs.parse(f["fact"], f["value"]).items():
                values[k].add(v)
        for k, vs in values.items():
            if len(vs) == 1:
                fields[k] = next(iter(vs))
            else:
                conflicts.add({"min_cibil": "min_cibil", "foir": "foir", "max_ltv": "ltv", "min_monthly_income": "min_income",
                               "amount_min": "min_amount", "amount_max": "max_amount", "age_min": "age", "age_max": "age",
                               "roi": "roi", "tenure_years": "tenure"}.get(k, k))
        criteria = fact_programs._criteria(fields)
        has_cibil = "min_cibil" in values
        if product not in LOAN_TYPES:
            tier, why = 4, f"'{product or 'no product'}' is not a loan type the questionnaire uses" + (
                f" (probably {PRODUCT_HINT.get(product.lower(), '?')})" if product.lower() in PRODUCT_HINT else "")
        elif programs:
            tier, why = 1, f"would build {len(programs)} program(s)" + (
                f"; but {len(conflicts)} criterion/criteria have two values and would be left out" if conflicts else "")
        elif has_cibil and (criteria >= 1 or "min_cibil" in conflicts):
            tier, why = 2, "; ".join(r.split(": ", 1)[-1] for r in report[:3]) or "one more criterion or one decision needed"
        elif criteria >= 2:
            tier, why = 3, "has other criteria but no minimum CIBIL"
        else:
            tier, why = 4, f"only {criteria} usable criterion/criteria" + ("" if has_cibil else " and no minimum CIBIL")
        out[(lender, product)] = {"tier": tier, "why": why, "facts": fs, "programs": programs, "fields": fields,
                                  "values": values, "conflicts": conflicts, "report": report,
                                  "spellings": sorted({f["lender"] for f in fs} | set(spellings[g[0]]))}
    return out


def _fmt(k, v):
    if k in ("foir", "max_ltv"):
        return f"{v:.0%}"
    if k in ("amount_min", "amount_max", "min_monthly_income"):
        from app.rag.rules import rupees
        return rupees(v)
    return f"{v:g}" if isinstance(v, float) else str(v)


def write(path: Path, assessed: dict, all_rows: list):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation
    wb = Workbook()
    head = Font(bold=True, color="FFFFFF")
    fill = PatternFill("solid", fgColor="305496")
    tier_fill = {1: "E2EFDA", 2: "FFF2CC", 3: "FCE4D6", 4: "EDEDED"}

    def sheet(ws, headers, widths):
        ws.append(headers)
        for i, w in enumerate(widths, 1):
            ws.column_dimensions[get_column_letter(i)].width = w
            ws.cell(1, i).font, ws.cell(1, i).fill = head, fill
        ws.freeze_panes = "A2"

    # --- read me
    ws = wb.active
    ws.title = "Read me"
    by_tier = Counter(a["tier"] for a in assessed.values())
    lines = [
        "Pending lender rules: review list for the credit team",
        f"Generated {date.today():%d %b %Y} from the app's pending policy facts (read-only: nothing was approved or changed).",
        "",
        "The rules engine checks a customer only against lender rules someone has approved. Today no eligibility",
        "rule is approved (the 361 approved facts are payouts), so lender matching has no real lenders yet.",
        "",
        "A lender and loan type becomes a program when its approved facts give a minimum CIBIL and at least two of:",
        "FOIR, LTV, minimum income, loan amount, age. Values for one property type, city, program or amount slab are",
        "not used automatically; two different values for the same customers are not used either.",
        "",
        "Tiers (sheet 'Lenders'): " + "; ".join(f"{TIER[t]}: {by_tier.get(t, 0)}" for t in TIER),
        "",
        "How to use it:",
        "1. Start with tier 1, then tier 2. Facts from the policy folder come before facts from partner chat history.",
        "2. In 'Facts to review', check each value against its quote and source file. Read the 'Check' column first.",
        "3. Note your decision (Approve / Reject / Change value) and approve in the admin console:",
        "   Admin console > Data quality > Lender rules (or Policy facts). This spreadsheet changes nothing by itself.",
        "4. After approving, the program is built automatically; rerun scripts/lender_rules_review.py to see what is left.",
        "",
        f"Pending eligibility facts: {len(all_rows)} ({sum(1 for f in all_rows if origin(f['by']) != CHAT)} from the policy "
        f"folder, {sum(1 for f in all_rows if origin(f['by']) == CHAT)} from partner chat history).",
    ]
    for ln in lines:
        ws.append([ln])
    ws["A1"].font = Font(bold=True, size=14)
    ws.column_dimensions["A"].width = 120

    # --- lenders
    ws = wb.create_sheet("Lenders")
    sheet(ws, ["Tier", "Lender", "Loan type", "What approving would do / what stops it", "Min CIBIL", "FOIR", "LTV",
               "Min income / month", "Loan amount", "Age", "ROI", "Tenure (yrs)", "Two values for", "Facts",
               "From policy folder", "From chat history", "Same lender also written as"],
          [24, 30, 18, 70, 12, 9, 9, 16, 26, 10, 9, 11, 22, 7, 9, 9, 34])
    order = sorted(assessed.items(), key=lambda kv: (kv[1]["tier"], -sum(origin(f["by"]) != CHAT for f in kv[1]["facts"]),
                                                     kv[0][0].lower(), kv[0][1]))
    names = defaultdict(set)
    for lender, _ in assessed:
        names[same_lender(lender)].add(lender)
    for (lender, product), a in order:
        vals = a["values"]
        cell = lambda *ks: "; ".join(" / ".join(_fmt(k, v) for v in sorted(vals[k])) for k in ks if vals.get(k)) or ""
        amount = " to ".join(x for x in (cell("amount_min"), cell("amount_max")) if x)
        age = "-".join(x for x in (cell("age_min"), cell("age_max")) if x)
        ws.append([TIER[a["tier"]], lender, product or "(none)", a["why"], cell("min_cibil"), cell("foir"), cell("max_ltv"),
                   cell("min_monthly_income"), amount, age, cell("roi"), cell("tenure_years"),
                   ", ".join(sorted(a["conflicts"])), len(a["facts"]), sum(origin(f["by"]) != CHAT for f in a["facts"]),
                   sum(origin(f["by"]) == CHAT for f in a["facts"]),
                   ", ".join(sorted((set(a["spellings"]) | names[same_lender(lender)]) - {lender}))])
        for c in ws[ws.max_row]:
            c.fill = PatternFill("solid", fgColor=tier_fill[a["tier"]])
            c.alignment = Alignment(wrap_text=True, vertical="top")
    ws.auto_filter.ref = ws.dimensions

    # --- facts to review (tiers 1-3)
    ws = wb.create_sheet("Facts to review")
    sheet(ws, ["Decision", "Reviewer note", "Tier", "Lender", "Loan type", "Criterion", "Value as extracted",
               "Applies to", "Quote from the source", "Source file", "Page / part", "Where it came from", "Check",
               "Fact id"], [14, 28, 22, 26, 16, 14, 22, 18, 60, 40, 12, 30, 60, 8])
    dv = DataValidation(type="list", formula1='"Approve,Reject,Change value,Ask lender"', allow_blank=True)
    ws.add_data_validation(dv)
    for (lender, product), a in order:
        if a["tier"] > 3:
            continue
        fs = sorted(a["facts"], key=lambda f: (origin(f["by"]) == CHAT, ELIGIBILITY.index(f["fact"]), f["value"]))
        for f in fs:
            ws.append(["", "", TIER[a["tier"]], lender, product or "(none)", f["fact"], f["value"],
                       f.get("customer_category") or "everyone", f.get("evidence") or "", f.get("source") or "",
                       f.get("page") or "", origin(f["by"]), "; ".join(flags(f, a["conflicts"])), f["fact_id"]])
            dv.add(f"A{ws.max_row}")
            for c in ws[ws.max_row]:
                c.alignment = Alignment(wrap_text=True, vertical="top")
            if origin(f["by"]) != CHAT:
                ws.cell(ws.max_row, 12).font = Font(bold=True)
    ws.auto_filter.ref = ws.dimensions

    # --- not usable automatically
    ws = wb.create_sheet("Not loan types")
    sheet(ws, ["Product as extracted", "Probably", "Facts", "Lenders"], [30, 30, 8, 80])
    odd = defaultdict(list)
    for (lender, product), a in assessed.items():
        if "not a loan type" in a["why"]:
            odd[product].append((lender, len(a["facts"])))
    for product, items in sorted(odd.items(), key=lambda kv: -sum(n for _, n in kv[1])):
        ws.append([product or "(none)", PRODUCT_HINT.get(product.lower(), ""), sum(n for _, n in items),
                   ", ".join(sorted(l for l, _ in items))])
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Review list of pending lender rules (read-only).")
    ap.add_argument("--db", type=Path, default=ROOT / "var" / "kb_index.db")
    ap.add_argument("--out", type=Path, default=ROOT / "data" / "policy_review" / f"lender_rules_review_{date.today()}.xlsx")
    a = ap.parse_args(argv)
    from app.core.config import get_settings
    from app.services.fact_programs import _hand_written
    rows = pending_facts(a.db)
    assessed = assess(rows, _hand_written(get_settings().policy_dir))
    write(a.out, assessed, rows)
    by_tier = Counter(x["tier"] for x in assessed.values())
    names = defaultdict(set)
    for lender, _ in assessed:
        names[same_lender(lender)].add(lender)
    dupes = {k: v for k, v in names.items() if len(v) > 1}           # still apart after the builder's merging
    merged = sorted({" / ".join(x["spellings"]) for x in assessed.values() if len(x["spellings"]) > 1})
    from app.services.fact_programs import profile_of
    unread = Counter(f.get("customer_category") for f in rows if profile_of(f.get("customer_category") or "") is None
                     and (UNRECOGNISED_GENERAL.match(f.get("customer_category") or "")
                          or UNRECOGNISED_SALARIED.match(f.get("customer_category") or "")))
    print(f"{len(rows)} pending eligibility facts, {len(assessed)} lender / loan type groups")
    print(f"  {sum(origin(f['by']) != CHAT for f in rows)} from the policy folder, {sum(origin(f['by']) == CHAT for f in rows)} from chat history")
    print(f"  {len(merged)} lender(s) written several ways, now read as one: " + "; ".join(merged))
    print(f"  {len(dupes)} lender(s) that may still be one lender under two names: "
          + "; ".join(" / ".join(sorted(v)) for v in dupes.values()))
    print(f"  {sum(unread.values())} fact(s) whose category means everyone / salaried but is not read so: {dict(unread)}")
    for t, label in TIER.items():
        print(f"  {label}: {by_tier.get(t, 0)}")
    for (lender, product), x in sorted(assessed.items(), key=lambda kv: kv[1]["tier"]):
        if x["tier"] <= 2:
            print(f"  [{x['tier']}] {lender} / {product}: {x['why']}")
    print(f"Written: {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
