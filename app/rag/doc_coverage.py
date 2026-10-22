"""What one Document Chat answer covers, said to the model and kept with the answer.

For each file: the pages detected and read, pages with no text (blank, or a scan OCR could not read), OCR pages
(app/services/doc_chat_process.manifest); how much of its text the model was given (the whole text, or so many
passages from which pages: never "the whole document" when it was not); what the app's own analysis covered (a
bank statement: every transaction, its dates and pages); and whether a period the question names lies within the
document's dates. The model is told to say what it was not given, and never to present search passages as a
reading of the whole document."""
import calendar
import re
from datetime import date
from typing import Dict, List, Optional, Tuple

from app.rag import statement

_MONTH_YEAR = statement._MONTH_YEAR
_FY = re.compile(r"\bFY\s*'?(20\d{2})\s*[-–/]\s*(\d{2,4})\b", re.I)


def transactions(f: dict) -> List[statement.Txn]:
    """A bank statement's transactions, parsed from the whole text once per file version ([] when not one)."""
    from app.rag import doc_calc, doc_chat_search

    def make():
        txns, _ = statement.parse(doc_chat_search.full_text(f))
        return txns if len(txns) >= statement.MIN_TRANSACTIONS else []
    return doc_calc._cached(("txns", f["id"], f.get("extractor_version")), make)


def _ranges(nums: List[int]) -> str:
    out, start, prev = [], None, None
    for n in sorted(set(nums)):
        if start is None:
            start = prev = n
        elif n == prev + 1:
            prev = n
        else:
            out.append(f"{start}" if start == prev else f"{start}–{prev}")
            start = prev = n
    if start is not None:
        out.append(f"{start}" if start == prev else f"{start}–{prev}")
    return ", ".join(out)


def _pages_from_text(f: dict) -> Tuple[Optional[int], List[int]]:
    """(pages, pages without text) for a file processed before manifests were kept: from its "Page n" lines."""
    from app.rag import doc_chat_search
    seen = {int(n) for n in re.findall(r"(?m)^Page (\d+)\s*$", doc_chat_search.full_text(f))}
    pages = f.get("pages") or (max(seen) if seen else None)
    return pages, ([i for i in range(1, pages + 1) if i not in seen] if pages and seen else [])


def asked_months(question: str) -> List[Tuple[int, int]]:
    """(year, month) of every month the question names: "July 2026", "FY 2025-26" (April to March)."""
    q = question or ""
    out = [(int(y), list(calendar.month_abbr).index(m[:3].title())) for m, y in _MONTH_YEAR.findall(q)]
    for a, _ in _FY.findall(q):
        s = int(a)
        out += [(s, m) for m in range(4, 13)] + [(s + 1, m) for m in range(1, 4)]
    return sorted(set(out))


def _label(ym: Tuple[int, int]) -> str:
    return f"{calendar.month_abbr[ym[1]]} {ym[0]}"


def report(files: List[dict], passages, question: str, sent_whole: bool) -> Tuple[str, str]:
    """The DOCUMENT COVERAGE section."""
    from app.rag import doc_chat_search
    from app.services import doc_chat_process
    by_file: Dict[str, list] = {}
    for p in passages:
        by_file.setdefault(p.file_id, []).append(p)
    lines = []
    asked = asked_months(question)
    for f in files:
        man = doc_chat_process.manifest(f)
        pages, blank = (man.get("pages"), man.get("pages_without_text", [])) if man else _pages_from_text(f)
        ocr = man.get("ocr_pages", []) if man else []
        chunks, _ = doc_chat_search._load(f)
        got = by_file.get(f["id"], [])
        bits = [f"File: {f['name']}"]
        if pages:
            bits.append(f"{pages} page(s); {pages - len(blank)} with text"
                        + (f"; NO TEXT on page(s) {_ranges(blank)} (blank, or a scan that could not be read)" if blank else "")
                        + (f"; {len(ocr)} page(s) read by OCR (figures may be misread)" if ocr else ""))
        n = len(chunks or [])
        if sent_whole or (n and len(got) >= n):
            bits.append("text given to you: the WHOLE extracted text")
        elif got:
            pg = [int(m.group(1)) for p in got for m in [re.match(r"Page (\d+)", p.label or "")] if m]
            bits.append(f"text given to you: {len(got)} of {n} passages (search results)"
                        + (f" from page(s) {_ranges(pg)}" if pg else "") + "; the rest of the text was NOT given to you")
        else:
            bits.append("text given to you: none of this file's passages matched the question")
        txns = transactions(f)
        if txns:
            tp = [t.page for t in txns if t.page]
            first, last = txns[0].when, txns[-1].when
            bits.append(f"bank statement: the app read ALL {len(txns)} transactions, {first:%d %b %Y} to {last:%d %b %Y}"
                        + (f" (pages {min(tp)}–{max(tp)})" if tp else "")
                        + "; its tables and figures cover the whole statement")
            if asked:
                outside = [ym for ym in asked if not (first.replace(day=1) <= date(ym[0], ym[1], 1) <= last)]
                if outside:
                    bits.append("the question names " + ", ".join(_label(ym) for ym in outside[:6])
                                + (" …" if len(outside) > 6 else "") + f", outside the statement's dates "
                                f"({first:%d %b %Y} to {last:%d %b %Y}): say so and ask for that period's statement")
        lines.append(" — ".join(bits))
    return "DOCUMENT COVERAGE (what you were given and what the app covered)", "\n".join(f"- {x}" for x in lines)


RULE = """10. The DOCUMENT COVERAGE section says how much of each document you were given. When it says passages,
   you saw only part of the text: never say you read or checked the whole document; figures for a whole period
   (totals, monthly figures, ABB, counts) come only from the app's sections, which cover every transaction; if
   neither has the answer, say which part was not given to you. Mention pages with no text and periods outside
   the document when they matter to the question, and ask for a clearer copy or the missing period."""
