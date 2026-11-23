"""Offline: what the approved example cases do, per loan family and per issue module (REPORT_PATTERNS_PROMPT.md,
Stage 2). Reads only the redacted cases (var/report_patterns/redacted.jsonl), and only the build split: held-out and
left-out cases never shape a pattern.

Everything here is counting and classifying with code. The wording of a pattern is drafted from these counts and the
redacted text (scripts/report_patterns_draft.py), edited by a person, and approved by an admin before any answer uses
it (app/services/report_blueprints.py)."""
import re
import statistics
from collections import Counter
from typing import Dict, Iterable, List, Optional

from app.services import report_cases as rc

# ------------------------------------------------------------------ the report's parts
# Section ids of the answer layout (decision 1 of REPORT_PATTERNS_AUDIT.md): today's 7 sections, "Missing information"
# becoming "What decides this case", structuring options inside Suitable lenders, TAT and next steps in the closing.
SECTIONS = ("case_summary", "what_decides", "eligibility_calculation", "suitable_lenders", "documents_required",
            "bankers", "sources", "closing")

# a heading of an example answer -> the section it belongs to (first match wins)
HEADING_SECTION = [
    ("bankers", r"banker|\brm\b|rms\b|contact|um code|urban money code|payout|codes?\b"),
    ("documents_required", r"document|checklist|papers|kyc"),
    ("closing", r"\btat\b|turnaround|next step|next action|action plan|timeline|before login|final|conclusion|"
                r"recommendation|bottom line|summary of"),
    ("suitable_lenders", r"lender|bank|nbfc|placement|where to|which .*approach|option|structur|alternative|route|"
                         r"product|scheme"),
    ("eligibility_calculation", r"eligib|financial|calculat|foir|dscr|ltv|emi|income|repayment|cash ?flow|"
                                r"affordab|funding|cost|margin|limit|capacity|ratio|assessment of|net rent|"
                                r"moratorium|balance transfer|top-?up|saving"),
    ("what_decides", r"why|how .* affect|risk|concern|issue|what (?:will|must|the lender)|decide|approval|"
                     r"red flag|credit|cibil|dpd|bounce|mismatch|matters|can |is |does |property|legal|title|"
                     r"verification|check"),
    ("case_summary", r"profile|case|customer|overview|snapshot|report"),
]
HEADING_SECTION = [(s, re.compile(p, re.I)) for s, p in HEADING_SECTION]

CALCS = {   # what an answer calculates -> id used in a blueprint (report_blueprints.CALC_IDS)
    "loan.emi": r"\bemi\b",
    "loan.foir": r"\bfoir\b",
    "loan.foir_grid": r"(?:50|55|60|65|70)%\s*foir|foir (?:at|of) (?:50|55|60|65|70)%|assumed (?:maximum )?foir",
    "loan.income_for_foir": r"needs? (?:approximately )?₹?[\d.,]+ (?:lakh )?(?:monthly|a month)|income (?:needed|required)",
    "ratio.dscr": r"\bdscr\b",
    "loan.dscr_required_cash": r"required (?:annual |monthly )?cash|cash available for debt service",
    "loan.ltv": r"\bltv\b|loan[- ]to[- ]value",
    "loan.min_property_value": r"minimum (?:accepted )?property value",
    "loan.margin_money": r"own contribution|margin money|\bmargin\b",
    "loan.moratorium_interest": r"moratorium",
    "banking.abb": r"\babb\b|average (?:bank )?balance",
    "banking.bto": r"banking turnover|\bbto\b|banking credits",
    "business.mpbf": r"\bmpbf\b|drawing power|turnover method|working capital gap",
    "loan.bt_savings": r"\bbt\b|balance transfer|takeover|top[- ]?up",
    "loan.rate_sensitivity": r"higher[- ]rate|at the top of|rate sensitivity|if the rate",
    "business.net_profit": r"net profit|cash accrual|depreciation",
    "ratio.other": r"current ratio|tol/tnw|leverage|interest coverage|\bicr\b",
    "loan.age_at_maturity": r"age (?:at|on) maturity|at maturity",
    "card.utilisation": r"utili[sz]ation",
    "loan.lowest_of": r"lowest of|lower of",
    "lrd.net_rent": r"net rent|rental coverage",
}
CALCS = {k: re.compile(p, re.I) for k, p in CALCS.items()}

# issue modules (audit section 9): added to any product's report when the case shows the issue
MODULES = {
    "bt_topup": r"\bbt\b|balance transfer|takeover|top[- ]?up",
    "adverse_credit": r"\bdpd\b|settle(?:d|ment)|written[- ]off|bounce|nach return|overdue|enquir(?:y|ies)|"
                      r"cibil issue|low cibil|default|\bnpa\b|restructur",
    "card_utilisation": r"utili[sz]ation|credit card (?:outstanding|dues)",
    "income_mismatch": r"mismatch|cash (?:deposits?|sales|salary|transactions|component)|multiple (?:bank )?accounts|"
                       r"not (?:separately )?reflected in (?:the )?itr|no gst|gst turnover is (?:higher|lower)|"
                       r"under-?reported|high cash",
    "property_legal": r"gaothan|\bna\b property|non-?agri|agricultural|sheti|\bzone\b|unapproved|no oc|occupancy "
                      r"certificate|title|\bhuf\b|school property|\btrust\b|layout|7/12|encroach|dispute",
    "co_borrower_income": r"\b(?:co-?borrowers?|co-?applicants?|guarantors?|father|mother|spouse|wife|husband|son|"
                          r"daughter|brother|sister|uncle)\b",
    "related_party_income": r"related[- ]party|spouse.{0,30}(?:owned|owns)|group compan|family[- ]owned|"
                            r"partner.{0,10}spouse|own (?:company|firm) as tenant",
    "retired_borrower": r"retired|pension|retirement|age:?\s*(?:5[89]|6\d|7\d)\b",
}
MODULES = {k: re.compile(p, re.I) for k, p in MODULES.items()}
_NEGATIVE = re.compile(r"[:\-–]\s*(?:no|nil|none|zero|0|na|n/a|not applicable|clean|no dpd|nil dpd|no bounces?|"
                       r"not available|no issues?)\s*[.;]?\s*$", re.I)
_NEGATED = re.compile(r"\b(?:no|nil|zero|0|without)\s+(?:[\w-]+\s+){0,2}?(?:bounces?|dpds?|overdues?|defaults?|"
                      r"enquir(?:y|ies)|settlements?|nach returns?)\b", re.I)
_DPD_ZERO = re.compile(r"\bdpd\s*[:\-–]?\s*0\b", re.I)

_TOKENS_PER_WORD = 1.75          # measured on these answers (tiktoken o200k): about 1,500 tokens for 860 words


def text(record: dict) -> str:
    """The answer as plain text (tables as their header and cells)."""
    out = []
    for b in record["blocks"]:
        if b["kind"] == "table":
            out.append(" | ".join(b["header"]) + ("  [table removed]" if b.get("removed") else ""))
            out.append(" | ".join(b["cells"]))
        else:
            out.append(b["text"])
    return "\n".join(out)


def section_of(heading: str) -> Optional[str]:
    h = re.sub(r"^\s*\d+[.)]\s*", "", heading)
    for sec, rx in HEADING_SECTION:
        if rx.search(h):
            return sec
    return None


def modules_of(record: dict) -> List[str]:
    """The issue modules a case shows. Read from the question (what the partner told) and the answer's headings
    (what the expert chose to discuss), not from every word of the answer, which mentions most issues in passing."""
    # a field answered "No", "Nil", "0", "Clean"… is not the issue ("DPD History: No", "Obligations: Nil")
    q = "\n".join(l for l in record["question"]["text"].splitlines() if not _NEGATIVE.search(l))
    q = _DPD_ZERO.sub("", _NEGATED.sub("", q))                  # "no cheque bounce", "No DPD", "DPD: 0"
    heads = " ".join(b["text"] for b in record["blocks"] if b["kind"] == "heading")
    return [m for m, rx in MODULES.items() if rx.search(q) or rx.search(heads)]


def profile(record: dict) -> dict:
    """What one case's answer does, by code."""
    heads = [b["text"] for b in record["blocks"] if b["kind"] == "heading"]
    order: List[str] = []
    for h in heads:
        s = section_of(h)
        if s and (not order or order[-1] != s):
            order.append(s)
    body = text(record)
    tables = [b for b in record["blocks"] if b["kind"] == "table"]
    return {
        "no": record["no"], "family": record["family"], "loan_type": record["loan_type"],
        "words": len(body.split()), "headings": len(heads), "order": order,
        "calcs": [k for k, rx in CALCS.items() if rx.search(body)],
        "modules": modules_of(record),
        "table_headers": [" | ".join(t["header"]) for t in tables if t["header"] and not t.get("removed")],
        "removed_tables": sum(1 for t in tables if t.get("removed")),
        "bullets": sum(1 for b in record["blocks"] if b["kind"] == "bullet"),
        "documents": _document_items(record),
    }


def _document_items(record: dict) -> List[str]:
    """Document categories an answer lists: the first column of a documents table, or the bold-free lead words of
    bullets under a documents heading."""
    out, under = [], False
    for b in record["blocks"]:
        if b["kind"] == "heading":
            under = bool(re.search(r"document|checklist", b["text"], re.I))
            continue
        if b["kind"] == "table" and re.search(r"categor|document", " ".join(b["header"]), re.I):
            cols = max(len(b["header"]), 1)
            out += [c for i, c in enumerate(b["cells"]) if i % cols == 0]
        elif under and b["kind"] == "bullet":
            lead = re.split(r"[:—–]", b["text"])[0]
            if len(lead.split()) <= 5:
                out.append(lead)
    return [re.sub(r"\s+", " ", x).strip().rstrip(".") for x in out if x.strip()]


def _norm_header(h: str) -> str:
    h = h.lower()
    h = re.sub(r"\[[a-z_]+\]", "", h)
    h = re.sub(r"[^a-z/ |]+", " ", h)
    return re.sub(r"\s+", " ", h).strip(" |")


def aggregate(profiles: List[dict]) -> dict:
    n = len(profiles)
    if not n:
        return {"cases": 0}
    share = lambda c: {k: round(v / n, 2) for k, v in c.most_common()}
    position: Dict[str, List[float]] = {}
    for p in profiles:
        for i, s in enumerate(p["order"]):
            position.setdefault(s, []).append(i / max(len(p["order"]) - 1, 1))
    typical = sorted(position, key=lambda s: statistics.median(position[s]))
    return {
        "cases": n, "case_numbers": sorted(p["no"] for p in profiles),
        "loan_types": dict(Counter(p["loan_type"] for p in profiles)),
        "median_words": int(statistics.median(p["words"] for p in profiles)),
        "median_tokens": int(statistics.median(p["words"] for p in profiles) * _TOKENS_PER_WORD),
        "sections_share": share(Counter(s for p in profiles for s in set(p["order"]))),
        "typical_order": typical,
        "calcs_share": share(Counter(c for p in profiles for c in p["calcs"])),
        "modules_share": share(Counter(m for p in profiles for m in p["modules"])),
        "table_headers": Counter(_norm_header(h) for p in profiles for h in p["table_headers"]).most_common(15),
        "document_items": Counter(d.lower() for p in profiles for d in p["documents"]).most_common(25),
        "contact_tables_per_case": round(sum(p["removed_tables"] for p in profiles) / n, 1),
    }


def build_records(records: Iterable[dict]) -> List[dict]:
    return rc.build_cases(records)


def by_family(records: Iterable[dict]) -> Dict[str, dict]:
    profiles = [profile(r) for r in build_records(records)]
    return {fam: aggregate([p for p in profiles if p["family"] == fam]) for fam in rc.FAMILIES}


def by_module(records: Iterable[dict]) -> Dict[str, dict]:
    profiles = [profile(r) for r in build_records(records)]
    out = {}
    for m in MODULES:
        ps = [p for p in profiles if m in p["modules"]]
        agg = aggregate(ps)
        agg["families"] = dict(Counter(p["family"] for p in ps))
        out[m] = agg
    return out


def render(record: dict, max_words: int = 0) -> str:
    """A redacted case as compact text for a drafting prompt: question, then the answer with headings marked."""
    lines = [f"### CASE {record['no']} ({record['loan_type']})", "QUESTION:", record["question"]["text"], "ANSWER:"]
    for b in record["blocks"]:
        if b["kind"] == "heading":
            lines.append(f"## {b['text']}")
        elif b["kind"] == "bullet":
            lines.append(f"- {b['text']}")
        elif b["kind"] == "table":
            if b.get("removed"):
                lines.append(f"[table: {' | '.join(b['header'])} — {b['cells_removed']} cells removed]")
            else:
                lines.append("TABLE: " + " | ".join(b["header"]))
                lines.append("  " + " | ".join(b["cells"][:24]) + (" …" if len(b["cells"]) > 24 else ""))
        else:
            lines.append(b["text"])
    out = "\n".join(lines)
    if max_words and len(out.split()) > max_words:
        out = " ".join(out.split()[:max_words]) + " …"
    return out
