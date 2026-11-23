"""The approved example cases (data/Sample question and answer.pdf) behind the New Chat report patterns
(REPORT_PATTERNS_PROMPT.md, Stage 1).

The PDF is a style source, never a fact source. It holds real people's details, so it and everything read from it
stay private: the raw split goes to var/report_patterns/ (git-ignored), never into the knowledge base, the vector
store, Document Chat or a model. Only the redacted copy (app/services/report_redact.py) may be used to build patterns.

This module knows which loan family each case belongs to, which cases are held out for evaluation and which are left
out (owner's decisions of 2026-11-23, REPORT_PATTERNS_AUDIT.md section 11), and reads the PDF into structured records.
"""
import re
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

from app.core.config import BASE_DIR

SOURCE_PDF = BASE_DIR / "data" / "Sample question and answer.pdf"
STORE = BASE_DIR / "var" / "report_patterns"
RAW = STORE / "cases.jsonl"              # the PDF split into records: private, contains personal details
DENY = STORE / "denylist.json"           # names and places found at extraction: private
REDACTED = STORE / "redacted.jsonl"      # what later stages may read

# family -> {app loan type: case numbers}. Families are the product blueprints of the audit (section 9).
FAMILIES: Dict[str, Dict[str, Tuple[int, ...]]] = {
    "business_loan": {"Business Loan": (1, 38, 39, 40, 41, 42, 43, 44, 45, 61, 62, 63, 64, 65, 66, 67, 68, 69, 84,
                                        95, 96, 97, 98, 99)},
    "education_domestic": {"Education Loan": (49, 51, 52, 54, 56, 59, 101, 103)},
    "education_abroad": {"Education Loan": (50, 53, 55, 57, 58, 60, 100, 102, 104)},
    "lap": {"LAP": (10, 14, 15, 16, 35, 47, 48, 72, 83, 89, 90, 93, 94), "LRD": (70,)},
    "personal_loan": {"Personal Loan": (17, 18, 19, 20, 28, 29, 30, 31, 32, 33, 34)},
    "home_loan": {"Home Loan": (7, 11, 12, 21, 27, 36, 37, 88)},
    "vehicle": {"New Car": (2, 3), "Used Car": (6, 24, 106), "Car Loan": (22, 26),
                "Commercial Vehicle": (4, 23, 25, 92, 105, 107), "Construction Equipment": (5,),
                "Machinery Loan": (82,)},
    "working_capital": {"Working Capital": (8, 9, 13, 46)},
}
# Products with no app loan type (TReDS, export credit, LC, BG, inventory / PO / warehouse finance, project loans,
# loans against securities, FDs or LIC policies, KCC): left out of the patterns (decisions 7 and 8).
EXCLUDED: Tuple[int, ...] = (71, 73, 74, 75, 76, 77, 78, 79, 80, 81, 85, 86, 87, 91)
# 20 held-out cases, in proportion to the families (random.Random(20261123).sample per family, fixed here so the
# split never moves). Their text is never used to build a pattern; they are the evaluation set.
HOLDOUT: Tuple[int, ...] = (6, 8, 10, 11, 15, 18, 21, 34, 42, 51, 56, 67, 69, 82, 84, 90, 92, 96, 100, 104)
TOTAL = 107

BUILD, HELD_OUT, LEFT_OUT = "build", "holdout", "excluded"


def family_of(no: int) -> Optional[Tuple[str, str]]:
    """(family, app loan type) of a case, or None for a left-out case."""
    for fam, types in FAMILIES.items():
        for loan_type, nos in types.items():
            if no in nos:
                return fam, loan_type
    return None


def split_of(no: int) -> str:
    if no in EXCLUDED:
        return LEFT_OUT
    return HELD_OUT if no in HOLDOUT else BUILD


def build_cases(records: Iterable[dict]) -> List[dict]:
    """Only the records a pattern may be built from."""
    return [r for r in records if r.get("split") == BUILD]


# ------------------------------------------------------------------ reading the PDF
_CASE = re.compile(r"^\W*Case\s*no\.?\s*(\d+)\s*$", re.I)
_FIGURE = re.compile(r"^[₹\d.,%×x\s–\-:/()]+(?:lakh|crore|cr|L|months?|years?)?\.?$", re.I)
_FIELD = re.compile(r"^[\s\-*•]*([A-Za-z][A-Za-z /&()'.\-]{0,45}?)\s*[:–]\s*(.+)$")


def _line(line: dict) -> Tuple[str, str, bool, float]:
    spans = line["spans"]
    text = "".join(s["text"] for s in spans)
    first = next((s for s in spans if s["text"].strip()), spans[0])
    bold = all((s["flags"] & 16) or "Bold" in s["font"] for s in spans if s["text"].strip())
    return text.strip(), first["font"], bold, (line["bbox"][0], line["bbox"][2])


def _table_cell(font: str) -> bool:
    return font.startswith("Aptos")             # the PDF's tables are set in Aptos, its text in Times


def _blocks(doc) -> Iterable[Tuple[str, str, bool, int]]:
    """(text, font, bold, page) per text block in reading order, lines joined with spaces. Table text is yielded per
    cell: a block's lines that overlap across the page belong to one cell (a wrapped cell), a line beside the last
    one starts the next cell."""
    for pno, page in enumerate(doc, 1):
        for b in page.get_text("dict")["blocks"]:
            lines = [_line(l) for l in b.get("lines", []) if l.get("spans")]
            lines = [x for x in lines if x[0]]
            buf: List[Tuple[str, str, bool, tuple]] = []
            for t, font, bold, x in lines:
                marker = _CASE.match(t) or (bold and t.lower() in ("question", "answer"))
                new_cell = buf and _table_cell(font) and _table_cell(buf[-1][1]) and \
                    (x[0] >= buf[-1][3][1] - 1 or x[1] <= buf[-1][3][0] + 1)
                if buf and (marker or new_cell or _table_cell(font) != _table_cell(buf[-1][1])):
                    yield _join(buf) + (pno,)
                    buf = []
                if marker:
                    yield t, font, bold, x[0], pno
                else:
                    buf.append((t, font, bold, x))
            if buf:
                yield _join(buf) + (pno,)


def _join(lines: List[Tuple[str, str, bool, tuple]]) -> Tuple[str, str, bool, float]:
    """(text, font, bold, left x of the first line)."""
    return " ".join(t for t, _, _, _ in lines), lines[0][1], all(b for _, _, b, _ in lines), lines[0][3][0]


def parse(path: Path = SOURCE_PDF) -> List[dict]:
    """The PDF as one record per case: question text and fields, answer blocks (heading, para, bullet, table with its
    header and cells). Raw text: personal details are still in it."""
    import pymupdf
    cases: List[dict] = []
    cur: Optional[dict] = None
    part = None
    bullet = False
    with pymupdf.open(str(path)) as doc:
        for text, font, bold, x, pno in _blocks(doc):
            m = _CASE.match(text)
            if m:
                cur = {"no": int(m.group(1)), "page_from": pno, "page_to": pno, "question_lines": [], "blocks": []}
                cases.append(cur)
                part, bullet = "question", False
                continue
            if cur is None:
                continue
            cur["page_to"] = pno
            if bold and text.lower() in ("question", "answer"):
                part = text.lower()
                continue
            if part == "question":
                cur["question_lines"].append(text)
                continue
            blocks = cur["blocks"]
            if text in ("•", "◦", "▪", "-"):
                bullet = True
                continue
            if _table_cell(font):
                if not (blocks and blocks[-1]["kind"] == "table"):
                    blocks.append({"kind": "table", "header": [], "cells": [], "x": None, "body": False})
                t = blocks[-1]
                # bold cells in the first row are the header. A cell back at the left after cells further right
                # starts a new row, so a bold row label below the header stays in the body.
                if t["x"] is not None and x < t["x"] - 5:
                    t["body"] = True
                t["x"] = x
                if bold and not t["body"] and not t["cells"]:
                    t["header"].append(text)
                else:
                    t["body"] = True
                    t["cells"].append(text)
            elif bullet or "• " in text:
                head, *items = re.split(r"\s*[•◦▪]\s+", text)
                if head and not bullet:
                    blocks.append({"kind": "para", "text": head, "page": pno})
                elif head:
                    items.insert(0, head)
                blocks.extend({"kind": "bullet", "text": i} for i in items if i.strip())
            elif bold and len(text) <= 110 and not _FIGURE.match(text) and "=" not in text:
                blocks.append({"kind": "heading", "text": text})
            elif blocks and blocks[-1]["kind"] == "para" and blocks[-1].get("page") != pno \
                    and not blocks[-1]["text"].rstrip().endswith((".", ":", "?", ")")):
                blocks[-1]["text"] += " " + text                     # a paragraph carried over a page break
                blocks[-1]["page"] = pno
            else:
                blocks.append({"kind": "para", "text": text, "page": pno})
            bullet = False
    for c in cases:
        q = "\n".join(c.pop("question_lines"))
        c["question"] = {"text": q, "fields": fields(q)}
        for b in c["blocks"]:
            for k in ("page", "x", "body"):
                b.pop(k, None)
        fam = family_of(c["no"])
        c["family"], c["loan_type"] = fam if fam else (None, None)
        c["split"] = split_of(c["no"])
    return cases


def fields(question: str) -> List[List[str]]:
    """The labelled fields of a question ("Loan Amount: 30,00,000"), in order."""
    out = []
    for line in question.splitlines():
        m = _FIELD.match(line)
        if m and len(m.group(1).split()) <= 6:
            out.append([m.group(1).strip(), m.group(2).strip()])
    return out


def text_of(record: dict) -> Iterable[str]:
    """Every string of a record (for redaction checks)."""
    yield record["question"]["text"]
    for label, value in record["question"]["fields"]:
        yield label
        yield value
    for b in record["blocks"]:
        if b["kind"] == "table":
            yield from b["header"]
            yield from b["cells"]
        else:
            yield b["text"]
