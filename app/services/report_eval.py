"""Scoring answers against their report blueprint (REPORT_PATTERNS_PROMPT.md, Stage 6). Code only: no model.

structure score, each part 0..1, and their mean:
  sections      the seven anchors of the approved layout are present ("What decides this case" or, without a
                blueprint, "Missing information")
  calculations  of the figures the app filled for the case, the share the answer shows (any row's value)
  lender_table  a table header with the blueprint's lender columns (1 or 0; 1 when the answer names no lender table
                because the app matched no lender)
  documents     the share of the blueprint's document categories named under Documents required
  decisive      "What decides this case" (or Missing information) holds at least two points
plus the guard counts (app/rag/report_guards.py: copied runs, deny-list names, unmatched lenders, uncalculated
figures in the calculation section).

scripts/report_patterns_eval.py runs it on the 20 held-out cases' questions, today's answer against REPORT_PATTERNS=on.
"""
import re
from typing import Dict, List, Optional

ANCHORS = (("sections_case_summary", r"^#{2,3}\s*case summary"),
           ("sections_decides", r"^#{2,3}\s*(what decides this case|missing information)"),
           ("sections_calculation", r"^#{2,3}\s*eligibility calculation"),
           ("sections_lenders", r"^#{2,3}\s*suitable lenders"),
           ("sections_documents", r"^#{2,3}\s*documents required"),
           ("sections_bankers", r"^#{2,3}\s*.*\bbankers\b"),
           ("sections_sources", r"^#{2,3}\s*sources and verification"))
_ANCHORS = [(k, re.compile(p, re.I | re.M)) for k, p in ANCHORS]


def _section(answer: str, heading: str) -> str:
    """The text under the first heading matching `heading` (regex), up to the next heading."""
    m = re.search(rf"^#{{2,3}}\s*(?:{heading})[^\n]*\n(.*?)(?=^#{{2,3}}\s|\Z)", answer or "", re.I | re.M | re.S)
    return m.group(1) if m else ""


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip().lower()


def score(answer: str, blueprint: Optional[dict], filled: List = (), prompt_text: str = "", app_text: str = "") -> Dict:
    """The structure score and guard counts of one answer. blueprint: the product blueprint for the case's family
    (None: only the sections and guards are scored). filled: report_patterns.Filled items for the case."""
    from app.rag import report_guards
    a = answer or ""
    parts: Dict[str, float] = {}
    hits = {k: bool(rx.search(a)) for k, rx in _ANCHORS}
    parts["sections"] = sum(hits.values()) / len(hits)
    known = [f for f in filled if getattr(f, "known", False)]
    if known:
        shown = [f for f in known if any(v and v in a for _, v in f.rows)]
        parts["calculations"] = len(shown) / len(known)
    if blueprint:
        cols = [c.lower() for c in blueprint.get("lender_table_columns", [])]
        headers = [l.lower() for l in a.splitlines() if l.strip().startswith("|")]
        lenders = _section(a, "suitable lenders")
        parts["lender_table"] = 1.0 if any(all(c in h for c in cols) for h in headers) or "|" not in lenders else 0.0
        docs = _norm(_section(a, "documents required"))
        cats = [d["category"] for d in blueprint.get("document_categories", [])]
        named = [c for c in cats if _norm(c).split(" ")[0] in docs]
        parts["documents"] = len(named) / len(cats) if cats else 1.0
    decides = _section(a, "what decides this case|missing information")
    parts["decisive"] = 1.0 if len([l for l in decides.splitlines() if re.match(r"\s*(?:[-*•]|\d+[.)])\s+", l)]) >= 2 \
        else 0.0
    issues = report_guards.check(a, prompt_text, app_text) if a else []
    return {"structure": round(sum(parts.values()) / len(parts), 3), "parts": {k: round(v, 3) for k, v in parts.items()},
            "missing_sections": [k.replace("sections_", "") for k, v in hits.items() if not v],
            "guards": report_guards.counts(issues), "words": len(a.split())}


def summary(rows: List[Dict]) -> Dict:
    """Means over answers, by arm ("off" / "on")."""
    out = {}
    for arm in sorted({r["arm"] for r in rows}):
        rs = [r for r in rows if r["arm"] == arm and r.get("score")]
        if not rs:
            continue
        mean = lambda xs: round(sum(xs) / len(xs), 3) if xs else None
        out[arm] = {"answers": len(rs), "structure": mean([r["score"]["structure"] for r in rs]),
                    "words": mean([r["score"]["words"] for r in rs]),
                    "parts": {p: mean([r["score"]["parts"][p] for r in rs if p in r["score"]["parts"]])
                              for p in ("sections", "calculations", "lender_table", "documents", "decisive")},
                    "guards": {g: sum(r["score"]["guards"][g] for r in rs) for g in ("leak", "lender", "figure")},
                    "unsupported_figures": sum(len(r.get("unsupported_figures") or []) for r in rs)}
    return out
