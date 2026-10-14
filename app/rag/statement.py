"""Bank statement analysis from an uploaded statement: ABB, monthly credits and debits, BTO, bounces / returns,
EMI and NACH debits, and cash deposits, computed by the app (the model only presents the table).

Statements arrive as extracted text: spreadsheet / table rows ("Date: 01/04/2026 | Narration: ... | Deposit Amt.:
10,000.00 | Closing Balance: ...") or PDF text lines ("01/04/26 NEFT-ABC 10,000.00 1,25,430.50"). Each
transaction's direction comes from the change in the running balance, which does not depend on how the PDF's
columns were read; a line whose amount does not match the balance change is counted and reported, never guessed.

Indicative only: the lender's own banking analysis (its sample dates, exclusions and bounce rules) decides."""
import calendar
import re
from dataclasses import dataclass, field
from datetime import date
from typing import Dict, List, Optional, Tuple

from app.rag import calculators as calc
from app.rag.rules import rupees

MIN_TRANSACTIONS = 10
SAMPLE_DAYS = (5, 10, 15, 20, 25)           # plus the last day of the month; lenders differ (see the assumption)
_MONTHS = {m.lower(): i for i, m in enumerate(calendar.month_abbr) if m}
_DATE = re.compile(r"(?<!\d)(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{2,4})(?!\d)|(?<!\d)(\d{1,2})[\s\-]([A-Za-z]{3})[a-z]*[\s\-,]+(\d{2,4})(?!\d)")
_AMOUNT = re.compile(r"(?<![\d.])(\d{1,3}(?:,\d{2,3})+|\d+)\.(\d{2})(?![\d])(\s*(?:cr|dr)\b)?", re.I)
_BOUNCE = re.compile(r"\b(return\w*|rtn|retd|bounce\w*|dishono\w*|unpaid|insuff\w*|i/w chq ret|o/w chq ret|"
                     r"chq ret|ecs ret|nach ret|ach ret|funds insufficient)\b", re.I)
_CHARGE = re.compile(r"\b(charges?|chrg|chg|fee|gst)\b", re.I)
_EMI = re.compile(r"\b(nach|ach|ecs|emi|si|standing instruction|auto ?debit|loan repay\w*)\b", re.I)
_NON_BUSINESS = re.compile(r"\b(loan disb\w*|disbursal|disbursement|reversal|reversed|rev|refund|fd closure|"
                           r"fd prematur\w*|od limit)\b", re.I)
_CASH = re.compile(r"\b(cash dep\w*|by cash|cash|csh dep)\b", re.I)
_ASK = re.compile(r"\b(bank statement|statement|abb|average bank balance|bounces?|bounced|cheque returns?|returns?|"
                  r"bto|banking turnover|turnover|credits?|banking|analy[sz]e|analysis|nach|emi debits?)\b", re.I)


@dataclass
class Txn:
    when: date
    narration: str
    amount: float
    balance: float
    direction: Optional[str] = None          # "C" credit, "D" debit, None when it could not be told


@dataclass
class Analysis:
    txns: List[Txn]
    unreconciled: int = 0
    results: List[calc.Result] = field(default_factory=list)
    summary: List[Tuple[str, str]] = field(default_factory=list)
    monthly: List[Tuple[str, str, str, str]] = field(default_factory=list)
    bounces: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    def section(self) -> Tuple[str, str]:
        lines = ["#### Statement summary", "| Metric | Value |", "|---|---:|"] + [f"| {k} | {v} |" for k, v in self.summary]
        lines += ["", "#### Month by month", "| Month | Credits | Debits | ABB |", "|---|---:|---:|---:|"]
        lines += [f"| {m} | {c} | {d} | {a} |" for m, c, d, a in self.monthly]
        for r in self.results:
            lines += ["", f"#### {r.name}", r.table()]
        if self.bounces:
            lines += ["", "#### Bounces / returns found", *[f"- {b}" for b in self.bounces[:15]]]
            if len(self.bounces) > 15:
                lines.append(f"- … and {len(self.bounces) - 15} more")
        if self.warnings:
            lines += ["", "#### Check", *[f"- {w}" for w in self.warnings]]
        return ("STATEMENT ANALYSIS (built by the app from the uploaded statement; copy exactly)", "\n".join(lines))

    def trace(self) -> dict:
        return {"transactions": len(self.txns), "unreconciled": self.unreconciled, "summary": dict(self.summary),
                "bounces": len(self.bounces)}


# ------------------------------------------------------------------ parsing
def _date(text: str) -> Optional[date]:
    m = _DATE.search(text or "")
    if not m:
        return None
    try:
        if m.group(1):
            d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        else:
            d, mo, y = int(m.group(4)), _MONTHS.get(m.group(5).lower()[:3], 0), int(m.group(6))
        y = y + 2000 if y < 100 else y
        return date(y, mo, d)
    except ValueError:
        return None


def _amount(text: str) -> Optional[float]:
    """'1,25,430.50' -> 125430.5; '500.00 Dr' -> -500.0 (a debit balance); None when there is no amount."""
    s = (text or "").strip()
    m = re.search(r"-?\d[\d,]*(?:\.\d+)?", s)
    if not m:
        return None
    v = float(m.group().replace(",", ""))
    return -abs(v) if re.search(r"\bdr\b", s[m.end():], re.I) else v


def _field(cells: Dict[str, str], pattern: str, avoid: str = "") -> Optional[str]:
    for k, v in cells.items():
        if re.search(pattern, k, re.I) and not (avoid and re.search(avoid, k, re.I)):
            return v
    return None


def _from_row(line: str):
    """A labelled table row -> (date, narration, credit, debit, balance), or None."""
    cells = {}
    for seg in line.split(" | "):
        k, sep, v = seg.partition(":")
        if sep:
            cells[k.strip()] = v.strip()
    if len(cells) < 3:
        return None
    when = _date(_field(cells, r"txn|tran|post|^date$|date", r"value") or "")
    bal = _amount(_field(cells, r"balance") or "")
    if when is None or bal is None:
        return None
    credit = _amount(_field(cells, r"deposit|credit|\bcr\b", r"balance") or "")
    debit = _amount(_field(cells, r"withdraw|debit|\bdr\b", r"balance") or "")
    narration = _field(cells, r"narration|description|particular|remark|details") or ""
    return when, narration, credit or 0.0, debit or 0.0, bal


def _from_text(line: str):
    """A PDF text line starting with a date and ending with (amount, balance) -> (date, narration, amount, marker,
    balance), or None."""
    m = _DATE.search(line)
    if not m or m.start() > len(line) - len(line.lstrip()) + 5:     # the date opens the line (after a serial no.)
        return None
    when = _date(line)
    amounts = list(_AMOUNT.finditer(line))
    if when is None or len(amounts) < 2:
        return None
    bal_m, amt_m = amounts[-1], amounts[-2]
    bal = float(bal_m.group(1).replace(",", "") + "." + bal_m.group(2))
    if (bal_m.group(3) or "").strip().lower() == "dr":
        bal = -bal
    amt = float(amt_m.group(1).replace(",", "") + "." + amt_m.group(2))
    if amt == 0 and len(amounts) >= 3:                    # "0.00 5,000.00 12,000.00": the empty column printed
        amt_m = amounts[-3]
        amt = float(amt_m.group(1).replace(",", "") + "." + amt_m.group(2))
    marker = (amt_m.group(3) or "").strip().upper()[:1] or None
    narration = line[m.end():amt_m.start()].strip(" |-")
    return when, narration, amt, marker, bal


def parse(text: str) -> Tuple[List[Txn], int]:
    """Transactions in statement order, and how many could not be reconciled with the running balance."""
    txns: List[Txn] = []
    prev: Optional[float] = None
    unreconciled = 0
    for line in (text or "").splitlines():
        if re.search(r"opening balance", line, re.I):
            amts = list(_AMOUNT.finditer(line))
            if amts:
                prev = float(amts[-1].group(1).replace(",", "") + "." + amts[-1].group(2))
            continue
        row = _from_row(line) if " | " in line and ":" in line else None
        if row:
            when, narration, credit, debit, bal = row
            amount, direction = (credit, "C") if credit and not debit else (debit, "D") if debit and not credit else (0.0, None)
            if direction and prev is not None and abs((bal - prev) - (amount if direction == "C" else -amount)) > 1:
                unreconciled += 1
        else:
            got = _from_text(line)
            if not got:
                continue
            when, narration, amount, marker, bal = got
            direction = None
            if prev is not None:
                delta = bal - prev
                direction = "C" if abs(delta - amount) <= 1 else "D" if abs(delta + amount) <= 1 else None
                if direction is None:
                    unreconciled += 1
            if direction is None and marker in ("C", "D"):
                direction = marker
        if not amount:
            continue
        txns.append(Txn(when, narration, amount, bal, direction))
        prev = bal
    return txns, unreconciled


# ------------------------------------------------------------------ analysis
def _month(d: date) -> str:
    return f"{d.year}-{d.month:02d}"


def _sample_balances(txns: List[Txn]) -> Dict[str, List[float]]:
    """End-of-day balance on each sample date (and the month's last day) inside the statement period."""
    first, last = txns[0].when, txns[-1].when
    out: Dict[str, List[float]] = {}
    y, m = first.year, first.month
    while (y, m) <= (last.year, last.month):
        days = list(SAMPLE_DAYS) + [calendar.monthrange(y, m)[1]]
        for d in days:
            day = date(y, m, d)
            if day < first or day > last:
                continue
            bal = [t.balance for t in txns if t.when <= day]
            if bal:
                out.setdefault(f"{y}-{m:02d}", []).append(bal[-1])
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def analyse(text: str) -> Optional[Analysis]:
    """The analysis of a statement, or None when the text does not read as one (too few transactions)."""
    txns, unreconciled = parse(text)
    if len(txns) < MIN_TRANSACTIONS:
        return None
    txns.sort(key=lambda t: t.when)                       # stable: statement order kept within a day
    a = Analysis(txns, unreconciled)
    credits: Dict[str, float] = {}
    debits: Dict[str, float] = {}
    excluded: Dict[str, float] = {}
    emi: Dict[str, float] = {}
    cash = 0.0
    for t in txns:
        mo = _month(t.when)
        credits.setdefault(mo, 0.0)
        debits.setdefault(mo, 0.0)
        if t.direction == "C":
            credits[mo] += t.amount
            if _NON_BUSINESS.search(t.narration):
                excluded[mo] = excluded.get(mo, 0.0) + t.amount
            if _CASH.search(t.narration):
                cash += t.amount
        elif t.direction == "D":
            debits[mo] += t.amount
            if _EMI.search(t.narration) and not _BOUNCE.search(t.narration) and not _CHARGE.search(t.narration):
                emi[mo] = emi.get(mo, 0.0) + t.amount
        if _BOUNCE.search(t.narration) and not _CHARGE.search(t.narration):
            a.bounces.append(f"{t.when:%d %b %Y}: {t.narration[:80]} ({rupees(t.amount)})")
    abb = calc.abb(_sample_balances(txns))
    bto = calc.bto(credits, excluded)
    bto.assumptions = ["loan disbursals, reversals and refunds found in the narration are excluded; "
                       "own-account transfers cannot be told from the text, remove them if any"]
    abb.assumptions.append("sample dates: the 5th, 10th, 15th, 20th, 25th and last day; lenders' dates differ")
    a.results = [abb, bto]
    months = sorted(credits)
    per_abb = {r[0].removeprefix("ABB "): r[1] for r in abb.rows if r[0].startswith("ABB 2")}
    a.monthly = [(m, rupees(credits[m]), rupees(debits[m]), per_abb.get(m, "-")) for m in months]
    total_c = sum(credits.values())
    unknown = sum(1 for t in txns if t.direction is None)
    a.summary = [("Period", f"{txns[0].when:%d %b %Y} to {txns[-1].when:%d %b %Y}"),
                 ("Months", str(len(months))), ("Transactions read", str(len(txns))),
                 ("Total credits", rupees(total_c)), ("Total debits", rupees(sum(debits.values()))),
                 ("Average monthly credits", rupees(total_c / len(months))),
                 ("ABB", rupees(abb.value) if abb.value is not None else "Unverified"),
                 ("Bounces / returns", str(len(a.bounces))),
                 ("EMI / NACH debits per month (average)", rupees(sum(emi.values()) / len(months)) if emi else "none found"),
                 ("Cash deposits", f"{rupees(cash)} ({cash / total_c:.0%} of credits)" if total_c else "-"),
                 ("Closing balance", rupees(txns[-1].balance))]
    if unknown:
        a.warnings.append(f"{unknown} transaction(s) could not be classed as credit or debit and are left out of the totals")
    if unreconciled:
        a.warnings.append(f"{unreconciled} line(s) do not match the running balance: the file may have been read out "
                          "of order or a line was missed; check the totals against the statement")
    if len(months) < 6:
        a.warnings.append(f"only {len(months)} month(s) of statement; lenders usually ask for 6 to 12")
    return a


def wanted(question: str, focus: bool) -> bool:
    """A question that asks for a statement analysis (or any question about the upload itself)."""
    return focus or bool(_ASK.search(question or ""))


def from_attachments(question: str, attachments, focus: bool) -> Optional[Analysis]:
    if not attachments or not wanted(question, focus):
        return None
    for a in attachments:
        text, kind = a[1], (a[3] if len(a) > 3 else "file")
        if kind != "image":                               # OCR'd photos of statements misread figures
            got = analyse(text)
            if got:
                return got
    return None


RULES = """Additional rules: the user uploaded a bank statement. The app has already analysed it (STATEMENT
ANALYSIS); you present it.
1. One line (no heading): the period and the headline figures (ABB, average monthly credits, bounces), as given.
2. The STATEMENT ANALYSIS tables exactly as given (same rows and figures), including the bounces and checks.
3. "**What it means:**" 1-3 short sentences using only the tables' figures and warnings (e.g. bounces a lender
   will ask about, a short statement period, unreconciled lines to check).
Never calculate, round or change a figure, and never add one that is not in the tables or the statement.
Indicative only: the lender's own banking analysis decides."""
