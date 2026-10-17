"""Claim-level evidence records: for each material claim in an answer, what it says, which retrieved source it
cites, the passage that supports it, and how far that support goes. Kept in the answer's trace (admins see it
in RAG quality), so every figure can be traced back to the retrieved text.

A claim is a sentence or list item of the answer; it is material when it holds a figure (rate, amount, score,
percentage, tenure, phone number, code) or a citation. Each record:

    claim_id, claim                        the claim as written
    institution                            a lender or insurer the claim names (null when none)
    source_ref, source_url, source_title   the cited source (null when the claim cites none)
    locator                                page / section / sheet of the source (null when unknown)
    supporting_passage                     the source text around the claim's figures (null when not found)
    figures, figures_supported             the claim's figures, and those found in the cited source
    qualifiers_dropped                     figures the source qualifies ("starting from", "up to") and the claim
                                           states without the qualifier
    retrieved_at, extraction_method        when and how the source was read (page text, search snippet, OCR...)
    publication_date, effective_from, effective_to   as stated by the source's metadata, else null (a search
                                           date or an upload date is not a publication date)
    verification                           supported | partial | unsupported | unverified (snippet or OCR only) |
                                           uncited (a figure with no citation) | not_checked (no figure to match;
                                           the live claim check reads the claim itself)
    approval_status                        approved | pending approval | public (web) | null

Nothing is inferred: an unknown value is null. The record never changes the answer itself; the existing checks
(figures, contacts, citations, live claim check) decide what the partner is warned about.
"""
import re
from typing import Dict, List, Optional

from app.rag import grounding

_CITE = re.compile(r"[\[【]((?:[SW]\d+[,;\s†\w-]*)+)[\]】]")
QUALIFIER = re.compile(r"(?i)\b(starting\s+(?:from|at)|starts?\s+(?:from|at)|from|up\s*to|upto|as\s+low\s+as|"
                       r"min(?:imum)?|max(?:imum)?|onwards|at\s+least|not\s+exceeding|below|above|over|under)\b")
_FIG = re.compile(r"(?:₹|rs\.?\s*)?\d[\d,]*(?:\.\d+)?\s*(?:%|lakhs?|lacs?|crores?|cr\b|years?|months?|days?)?", re.I)


def _sentences(answer: str) -> List[str]:
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z*\-•\d])|\n+", answer or "")
    return [p.strip(" -•*") for p in parts if p and p.strip(" -•*")]


def _figures(text: str) -> List[str]:
    out = []
    for m in _FIG.finditer(re.sub(r"[\[【][SW]\d+[^\]】]*[\]】]", " ", text)):
        f = m.group(0).strip()
        if re.search(r"\d", f) and len(re.sub(r"\D", "", f)) >= 1 and not re.fullmatch(r"\d", f):
            out.append(f)
    return out


def _num(fig: str) -> str:
    return re.sub(r"[^\d.]", "", fig).rstrip(".")


def _find(fig: str, text: str) -> Optional[re.Match]:
    n = _num(fig)
    if not n:
        return None
    pat = r"(?<![\d.])" + re.escape(n).replace(r"\.", r"\.") + r"(?![\d])"
    m = re.search(pat, re.sub(r"(?<=\d),(?=\d)", "", text))
    return m


def _passage(text: str, figs: List[str]) -> Optional[str]:
    flat = re.sub(r"(?<=\d),(?=\d)", "", text or "")
    for f in figs:
        m = _find(f, flat)
        if m:
            a, b = max(0, m.start() - 160), min(len(flat), m.end() + 160)
            return flat[a:b].strip()
    return None


def dropped_qualifiers(claim: str, source: str) -> List[str]:
    """Figures the source states with a qualifier ("starting from 8.5%", "up to ₹50 lakh") that the claim states
    without one."""
    flat_src = re.sub(r"(?<=\d),(?=\d)", "", source or "")
    flat_claim = re.sub(r"(?<=\d),(?=\d)", "", claim or "")
    out = []
    for f in _figures(claim):
        if not re.search(r"%|lakh|lac|crore|cr\b|₹|rs", f, re.I):
            continue                                  # rates and amounts only
        sm = _find(f, flat_src)
        cm = _find(f, flat_claim)
        if not sm or not cm:
            continue
        before_src = flat_src[max(0, sm.start() - 30):sm.start()]
        after_src = flat_src[sm.end():sm.end() + 8]
        before_claim = flat_claim[max(0, cm.start() - 30):cm.start()]
        after_claim = flat_claim[cm.end():cm.end() + 8]
        if (QUALIFIER.search(before_src) or "*" in after_src) and not (QUALIFIER.search(before_claim) or "*" in after_claim):
            out.append(f)
    return list(dict.fromkeys(out))


def records(answer: str, refs: List[dict], passages: Optional[Dict[str, str]] = None) -> List[dict]:
    """The evidence record of every material claim. refs: the answer's sources ({ref, title, url/source, excerpt,
    ...}); passages: the full text given to the model per ref (else the ref's excerpt)."""
    from app.rag import entities, sources
    by_ref = {r["ref"]: r for r in refs}
    text_of = {k: (passages or {}).get(k) or by_ref[k].get("excerpt") or "" for k in by_ref}
    out = []
    for sent in _sentences(grounding.normalize_citations(answer or "")):
        cited = [c for m in _CITE.finditer(sent) for c in re.findall(r"[SW]\d+", m.group(1))]
        figs = _figures(sent)
        if not cited and not figs:
            continue
        claim = re.sub(r"(?<=[a-z]\.)\.(?!\.)", "", re.sub(r"\s+([.,;:!?])", r"\1", _CITE.sub("", sent))).strip()
        names = entities.find_banks(claim) + sources.insurers_in(claim)
        for ref in dict.fromkeys(cited or [None]):
            r = by_ref.get(ref) if ref else None
            src = text_of.get(ref, "") if ref else ""
            supported = [f for f in figs if src and _find(f, src)]
            dropped = dropped_qualifiers(claim, src) if src else []
            method = (r or {}).get("extraction") or ("ocr" if any("OCR" in w for w in (r or {}).get("warnings") or [])
                                                     else "document text" if r else None)
            if r is None:
                verification = "uncited" if not ref else "unsupported"      # a citation to nothing retrieved
            elif method in ("snippet", "ocr") and figs:
                verification = "unverified"
            elif not figs:
                verification = "not_checked" if src else "unsupported"   # no figure to match: the live check reads it
            elif len(supported) == len(figs) and not dropped:
                verification = "supported"
            else:
                verification = "partial" if supported else "unsupported"
            warnings = (r or {}).get("warnings") or []
            approval = None if r is None else "public" if r.get("web") else \
                "pending approval" if any("approv" in w for w in warnings) else "approved"
            out.append({
                "claim_id": f"c{len(out) + 1}", "claim": claim, "institution": names[0] if names else None,
                "source_ref": ref if r else ref, "source_url": (r or {}).get("url") or (r or {}).get("source"),
                "source_title": (r or {}).get("title"),
                "locator": ((r or {}).get("location") or (r or {}).get("section") or None) if r else None,
                "supporting_passage": _passage(src, figs) if figs else (src[:300] or None),
                "figures": figs, "figures_supported": supported, "qualifiers_dropped": dropped,
                "retrieved_at": (r or {}).get("retrieved_at"), "extraction_method": method,
                "publication_date": (r or {}).get("publication_date"),
                "effective_from": (r or {}).get("effective_from"), "effective_to": (r or {}).get("effective_to"),
                "verification": verification, "approval_status": approval, "conflict_status": None})
    return out
