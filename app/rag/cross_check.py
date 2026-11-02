"""Document Chat: the same figure across a chat's documents, compared by the app.

Built on the facts app/rag/doc_calc.py already reads from every document (bank statements, financial statements,
GST returns, ITRs, Form 16, salary slips, sanction letters), so each figure keeps its source and status:
  - business turnover by financial year: revenue in the books, GST total outward supplies (full years only) and
    the ITR's gross turnover;
  - bank business credits against declared turnover: by matching months when the GST returns cover the
    statement's months, otherwise against the latest full year's monthly average (labelled indicative);
  - profit: the ITR's business income against the books' profit before tax for the same year;
  - salary: each month's net pay on the slip against the salary credited in the bank that month;
  - obligations: sanction letters' EMIs against the EMIs debited in the bank (matched by amount).
Each comparison gives both figures, their sources, the difference and a reading. Figures for different periods
are compared only when labelled so. A difference is something to explain (with the usual causes), never a
finding of fraud or misstatement; the app never chooses one document's figure over another's."""
import calendar
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from app.rag import spelling
from app.rag.financials import _short
from app.rag.gst import _table
from app.rag.rules import rupees

TURNOVER_PCT = 0.05              # two turnover figures for the same year closer than this: "consistent"
PROFIT_PCT = 0.10                # taxable business income and book profit: tax adjustments make them differ more
BANK_LOW, BANK_HIGH = 0.70, 1.50     # bank business credits against declared turnover (credits include GST)
SALARY_PCT = 0.01                # a slip's net pay and the month's salary credit closer than this: "credited"
EMI_PCT = 0.02                   # a sanctioned EMI and a bank EMI debit closer than this: the same loan

_ASK = re.compile(r"\bcompar\w*|\bcross\b|reconcil\w*|discrepanc\w*|mismatch\w*|differen\w*|consisten\w*|"
                  r"\bverif\w*|\bmatch\w*|tally|against|\bvs\.?\b|versus|apprais\w*|all (the )?documents?|"
                  r"credit (view|insights?|assessment)|red flags?|risks?", re.I)
_KIND = {"statement": "bank statement", "fin": "financial statements", "gst": "GST returns", "itr": "ITR",
         "form16": "Form 16", "slip": "salary slips", "sanction": "sanction letters"}


@dataclass
class CrossCheck:
    blocks: List[Tuple[str, str]] = field(default_factory=list)
    concerns: List[str] = field(default_factory=list)
    agreements: List[str] = field(default_factory=list)
    gaps: List[str] = field(default_factory=list)            # what could not be compared, and what would allow it

    def section(self) -> Tuple[str, str]:
        parts = [f"{name}:\n{body}" for name, body in self.blocks]
        if self.agreements:
            parts.append("WHAT AGREES:\n" + "\n".join(f"- {x}" for x in self.agreements))
        if self.concerns:
            parts.append("DIFFERENCES TO EXPLAIN:\n" + "\n".join(f"- {x}" for x in self.concerns))
        if self.gaps:
            parts.append("NOT COMPARED:\n" + "\n".join(f"- {x}" for x in self.gaps))
        return "CROSS-DOCUMENT CHECKS (computed by the app from the figures read from each document)", "\n\n".join(parts)


def kinds(fs) -> List[str]:
    """The kinds of document the facts come from, e.g. ["bank statement", "GST returns"]."""
    return [v for k, v in _KIND.items() if any(f.key.split(".")[0] == k for f in fs)]


def wanted(question: str) -> bool:
    return bool(_ASK.search(spelling.fix(question or "")))


def _fy(period: str) -> Optional[str]:
    m = re.search(r"FY \d{4}-\d{2}", period or "")
    return m.group(0) if m else None


def _pct(a: float, b: float) -> str:
    return f"{(a - b) / b * 100:+.1f}%" if b else "–"


def _mlabel(m: str) -> str:
    y, mo = m.split("-")
    return f"{calendar.month_abbr[int(mo)]} {y}"


def _by_fy(fs, prefix: str, full_only: bool = False) -> Dict[str, object]:
    out = {}
    for f in fs:
        if f.key.startswith(prefix) and isinstance(f.value, (int, float)):
            fy = _fy(f.period)
            if fy and not (full_only and f.status.startswith("inferred")) and fy not in out:
                out[fy] = f
    return out


def compare(fs) -> Optional[CrossCheck]:
    """The comparisons the facts allow; None when they come from fewer than two kinds of document."""
    if len(kinds(fs)) < 2:
        return None
    c = CrossCheck()
    _turnover(fs, c)
    _bank_vs_declared(fs, c)
    _profit(fs, c)
    _salary(fs, c)
    _obligations(fs, c)
    if not c.blocks:
        c.gaps.append("The documents hold no figure that two of them both state for the same period: e.g. upload "
                      "the GST returns or ITR for the year of the financial statements, or salary slips for the "
                      "bank statement's months")
    return c


def _turnover(fs, c: CrossCheck) -> None:
    books = _by_fy(fs, "fin.revenue")
    gst_full = _by_fy(fs, "gst.turnover:", full_only=True)
    gst_part = {k: v for k, v in _by_fy(fs, "gst.turnover:").items() if k not in gst_full}
    itr = _by_fy(fs, "itr.turnover:")
    rows = []
    for fy in sorted(set(books) | set(gst_full) | set(itr) | set(gst_part), reverse=True):
        have = [(n, s[fy]) for n, s in (("Books (revenue from operations)", books), ("GST (total outward supplies)", gst_full),
                                        ("ITR (gross turnover)", itr)) if fy in s]
        if fy in gst_part and (books or itr):
            span = re.search(r"\d+ of 12 months", gst_part[fy].label)
            c.gaps.append(f"{fy}: the GST returns cover part of the year ({span.group(0) if span else 'not all months'}), "
                          "so they are not compared with a full year's turnover")
        if len(have) < 2:
            continue
        base_name, base = have[0]
        for name, f in have[1:]:
            d = f.value - base.value
            ok = abs(d) <= abs(base.value) * TURNOVER_PCT
            rows.append([fy, f"{_short(base.value)} ({base_name}; {base.source})", f"{_short(f.value)} ({name}; {f.source})",
                         _short(d), _pct(f.value, base.value), "consistent" if ok else "differs: explain"])
            text = f"{fy}: {name.split(' (')[0]} turnover {_short(f.value)} against {base_name.split(' (')[0]} {_short(base.value)} ({_pct(f.value, base.value)})"
            if ok:
                c.agreements.append(text)
            else:
                c.concerns.append(text + ": ask for the reconciliation (other income, stock transfers, timing of "
                                         "invoices, credit notes, a different GSTIN or a revised return)")
    if rows:
        c.blocks.append(("TURNOVER BY FINANCIAL YEAR", _table(
            ["Financial year", "First figure", "Compared with", "Difference", "%", "Result"], rows)))


def _bank_vs_declared(fs, c: CrossCheck) -> None:
    credits = next((f for f in fs if f.key == "statement.credits_by_month"), None)
    nonbiz = next((f for f in fs if f.key == "statement.non_business_by_month"), None)
    if credits is None:
        return
    biz = {m: v - (nonbiz.value.get(m, 0.0) if nonbiz else 0.0) for m, v in credits.value.items()}
    gst_m = next((f for f in fs if f.key == "gst.turnover_by_month"), None)
    common = sorted(set(biz) & set(gst_m.value)) if gst_m else []
    note = ("Bank receipts include the GST charged on sales and collections of earlier sales; GST turnover excludes "
            "GST. Business credits are total credits less those classified as own transfers, loans, FD closures, "
            "reversals and related parties (inferred).")
    if len(common) >= 3:
        rows = [[_mlabel(m), rupees(biz[m]), rupees(gst_m.value[m]), f"{biz[m] / gst_m.value[m]:.2f}×" if gst_m.value[m] else "–"]
                for m in common]
        b, g = sum(biz[m] for m in common), sum(gst_m.value[m] for m in common)
        rows.append([f"Total ({len(common)} months)", rupees(b), rupees(g), f"{b / g:.2f}×" if g else "–"])
        c.blocks.append(("BANK BUSINESS CREDITS AGAINST GST TURNOVER, SAME MONTHS", _table(
            ["Month", f"Bank business credits ({credits.source})", f"GST outward supplies ({gst_m.source})", "Bank ÷ GST"],
            rows) + "\n\n" + note))
        _ratio(c, b, g, f"over the same {len(common)} months")
        return
    declared = None
    for prefix, name in (("gst.turnover:", "GST"), ("fin.revenue", "books"), ("itr.turnover:", "ITR")):
        full = _by_fy(fs, prefix, full_only=True)
        if full:
            fy = sorted(full)[-1]
            declared = (full[fy], f"{name} {fy}")
            break
    if declared is None or not biz:
        return
    f, name = declared
    monthly_bank, monthly_declared = sum(biz.values()) / len(biz), f.value / 12
    c.blocks.append(("BANK BUSINESS CREDITS AGAINST DECLARED TURNOVER (DIFFERENT PERIODS: INDICATIVE)", _table(
        ["Figure", "Average a month", "Basis"],
        [["Bank business credits", rupees(round(monthly_bank)), f"{len(biz)} month(s), {_mlabel(min(biz))} to "
          f"{_mlabel(max(biz))} ({credits.source})"],
         [f"Turnover, {name}", rupees(round(monthly_declared)), f"{_short(f.value)} ÷ 12 ({f.source})"]])
        + "\n\n" + note + " The periods differ, so this shows scale only."))
    _ratio(c, monthly_bank, monthly_declared, f"a month (statement months against {name}; different periods)")


def _ratio(c: CrossCheck, bank: float, declared: float, basis: str) -> None:
    if not declared:
        return
    r = bank / declared
    text = f"Bank business credits are {r:.2f}× the declared turnover {basis}"
    if r < BANK_LOW:
        c.concerns.append(text + ": sales may be collected in cash or another account; ask for all bank statements")
    elif r > BANK_HIGH:
        c.concerns.append(text + ": credits well above sales; ask what the other receipts are (loans, transfers, "
                                 "advances, another business)")
    else:
        c.agreements.append(text)


def _profit(fs, c: CrossCheck) -> None:
    books = _by_fy(fs, "fin.pbt")
    itr = _by_fy(fs, "itr.business:")
    rows = []
    for fy in sorted(set(books) & set(itr), reverse=True):
        b, i = books[fy], itr[fy]
        ok = abs(i.value - b.value) <= abs(b.value) * PROFIT_PCT
        rows.append([fy, f"{_short(b.value)} ({b.source})", f"{_short(i.value)} ({i.source})", _short(i.value - b.value),
                     _pct(i.value, b.value), "consistent" if ok else "differs: explain"])
        text = f"{fy}: business income in the ITR {_short(i.value)} against profit before tax in the books {_short(b.value)}"
        (c.agreements if ok else c.concerns).append(text if ok else text + ": tax adjustments (disallowances, tax "
                                                    "depreciation, partners' remuneration) explain some difference; ask for the computation of income")
    if rows:
        c.blocks.append(("PROFIT: ITR AGAINST THE BOOKS", _table(
            ["Financial year", "Profit before tax (books)", "Business income (ITR)", "Difference", "%", "Result"], rows)))


def _salary(fs, c: CrossCheck) -> None:
    slips = next((f for f in fs if f.key == "slip.net_pay_by_month"), None)
    bank = next((f for f in fs if f.key == "statement.salary_by_month"), None)
    if slips is None:
        return
    if bank is None:
        if any(f.key.startswith("statement.") for f in fs):
            c.gaps.append("No salary credit was found in the bank statement (by its narration), so the slips' net pay "
                          "could not be matched: check which account the salary is paid into")
        return
    rows = []
    for m in sorted(slips.value):
        net = slips.value[m]
        got = bank.value.get(m)
        if got is None:
            res = "not in the statement's months" if not (min(bank.value) <= m <= max(bank.value)) else "no salary credit that month"
            rows.append([_mlabel(m), rupees(net), "–", "–", res])
            if res == "no salary credit that month":
                c.concerns.append(f"{_mlabel(m)}: the slip's net pay {rupees(net)} is not seen as a salary credit in the bank")
            continue
        ok = abs(got - net) <= net * SALARY_PCT
        rows.append([_mlabel(m), rupees(net), rupees(got), rupees(got - net), "credited as on the slip" if ok else "differs: explain"])
        if not ok:
            c.concerns.append(f"{_mlabel(m)}: net pay on the slip {rupees(net)}, salary credited {rupees(got)}: arrears, "
                              "reimbursements, a split credit or another employer; ask for the reason")
    matched = [r for r in rows if r[-1] == "credited as on the slip"]
    if matched:
        c.agreements.append(f"Net pay on {len(matched)} slip(s) is credited to the bank as stated")
    c.blocks.append(("SALARY: SLIP AGAINST BANK CREDIT", _table(
        ["Month", f"Net pay (slip; {slips.source})", f"Salary credited (bank; {bank.source})", "Difference", "Result"], rows)
        + "\n\nThe bank's salary credits are found from the narration (inferred)."))


def _obligations(fs, c: CrossCheck) -> None:
    sanctioned = [f for f in fs if f.key.startswith("sanction.emi:")]
    debits = [f for f in fs if f.key.startswith("statement.emi:")]
    if not sanctioned or not any(f.key.startswith("statement.") for f in fs):
        return
    rows, used = [], set()
    for s in sanctioned:
        m = next((d for d in debits if d.id not in used and abs(d.value - s.value) <= s.value * EMI_PCT), None)
        lender = s.key.split(":", 1)[1]
        if m:
            used.add(m.id)
            rows.append([lender, rupees(s.value), f"{rupees(m.value)} ({m.label.split(' (')[0].replace('EMI: ', '')})",
                         "debited in the bank"])
        else:
            rows.append([lender, rupees(s.value), "–", "not seen in the bank statement"])
            c.concerns.append(f"{lender}: the sanctioned EMI {rupees(s.value)} is not debited in the bank statement "
                              "(not disbursed yet, paid from another account, or closed): ask for the loan statement")
    for d in debits:
        if d.id not in used:
            rows.append([d.label.split(" (")[0].replace("EMI: ", ""), "–", rupees(d.value), "no sanction letter uploaded"])
            c.gaps.append(f"The bank shows an EMI of {rupees(d.value)} ({d.label.split(' (')[0].replace('EMI: ', '')}) "
                          "with no sanction letter: ask for it or the loan statement")
    total_bank = sum(d.value for d in debits)
    extra = sum(s.value for s, r in zip(sanctioned, rows) if r[-1] == "not seen in the bank statement")
    c.blocks.append(("EXISTING OBLIGATIONS: SANCTION LETTERS AGAINST BANK EMIs", _table(
        ["Lender", "Sanctioned EMI (letter)", "EMI debited (bank, latest)", "Result"], rows)
        + f"\n\nEMIs debited in the bank: {rupees(total_bank)} a month"
        + (f"; with the sanctioned EMIs not seen in the bank: {rupees(total_bank + extra)} a month (use this until the "
           "loan statements show which are running)" if extra else "")
        + ". Bank EMIs are found from the narration or a recurring auto-debit (inferred)."))


RULES = """Additional rules: the user's documents were compared with each other by the app (CROSS-DOCUMENT CHECKS).
1. Put the comparison the user asked about first: one bold line with the result (consistent, or the difference
   and %), then its table exactly as given. For a general cross-check, give a short "### Cross-document checks"
   section with each table and then WHAT AGREES and DIFFERENCES TO EXPLAIN.
2. Every figure keeps its document and period as given. When the table says the periods differ, say so; never
   present an indicative comparison as a like-for-like one.
3. A difference is something to explain: give the causes listed and what to ask for. Never call it fraud,
   inflation, suppression or misstatement, and never choose one document's figure over another's.
4. List NOT COMPARED items briefly as what to upload for a complete check."""
