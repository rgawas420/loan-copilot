"""Which lenders accept a kind of property / case ("R zone plot property doing lenders in Maharashtra").

The passage search sends the model its top RAG_TOP_K passages, at most PER_DOCUMENT_CAP from one file: enough to
answer about one lender, never to list the fifteen lenders whose flyers mention R-Zone (most of them pages of one
flyer collection). Such a question is answered here instead: every passage naming the topic (keyword index, all of
its spellings: "R-Zone", "RZone", "Residential Zone"), grouped by lender, the best passage of each lender.

Only topics in TOPICS are surveyed: a question about anything else keeps the usual search.
"""
import json
import logging
import re
from contextlib import closing
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from langchain_core.documents import Document

from app.rag import entities

log = logging.getLogger(__name__)
MAX_LENDERS = 30                  # lenders listed in one answer
MAX_HITS = 400                    # keyword hits read before grouping

# topic -> its spellings (the first is how the answer names it). OCR runs words together: "RZone", "NAPlot".
TOPICS: Dict[str, List[str]] = {
    "R-Zone": ["r zone", "rzone", "residential zone"],
    "Red zone": ["red zone", "redzone"],
    "Gunthewari": ["gunthewari", "gunthewadi"],
    "Gaothan": ["gaothan", "gavthan", "gaonthan"],
    "Gram panchayat": ["gram panchayat", "grampanchayat"],
    "NA plot": ["na plot", "naplot", "non agricultural plot"],
    "Plot + construction": ["plot construction", "land construction", "plot cum construction"],
    "Plot purchase": ["plot purchase", "land purchase", "plot loan"],
}
# a question that asks for lenders, not about one lender's figure
_ASKS_LENDERS = re.compile(r"\b(lenders?|banks?|nbfcs?|hfcs?|financiers?|who (?:does|do|funds?|finances?|accepts?)|"
                           r"which (?:one|all))\b", re.I)


@dataclass
class Survey:
    topic: str
    lenders: List[str]
    docs: List[Document] = field(default_factory=list)
    total: int = 0                                     # matching passages, all lenders

    def documents(self) -> List[Document]:
        return self.docs

    def trace(self) -> dict:
        return {"topic": self.topic, "lenders": self.lenders, "passages": self.total}


def topics(question: str) -> List[str]:
    t = entities._norm(question)
    return [name for name, spellings in TOPICS.items()
            if any(re.search(rf"(?<![a-z0-9]){re.escape(s)}(?![a-z0-9])", t) for s in spellings)]


def detect(question: str, banks: List[str]) -> List[str]:
    """The topics of a "which lenders ..." question naming no lender, else []."""
    if banks or not _ASKS_LENDERS.search(question):
        return []
    return topics(question)


def _match(topic: str) -> str:
    return " OR ".join(f'"{s}"' for s in TOPICS[topic])


def find(question: str, banks: List[str]) -> Optional[Survey]:
    """The best passage of each lender naming the asked topic(s) (all of them), or None."""
    asked = detect(question, banks)
    if not asked:
        return None
    from app.rag.retrieval import _active
    from app.services.knowledge_base import CORPUS, _db
    match = " AND ".join(f"({_match(t)})" for t in asked)
    try:
        with closing(_db()) as db:
            rows = db.execute("SELECT id, meta, text, bm25(kb_fts) AS score FROM kb_fts WHERE kb_fts MATCH ? "
                              "ORDER BY score LIMIT ?", (match, MAX_HITS)).fetchall()
    except Exception:
        log.exception("Lender survey search failed")
        return None
    active = _active()
    best: Dict[str, Document] = {}
    total = 0
    for r in rows:
        meta = json.loads(r["meta"])
        if meta.get("corpus") == CORPUS and (meta.get("status") not in (None, "", "ACTIVE") or (
                active is not None and meta.get("sha") and active.get(meta.get("source")) not in (None, meta["sha"]))):
            continue
        lender = meta.get("bank") or entities.page_lender(r["text"])
        if not lender:
            continue                      # a passage that names no lender cannot say which lender accepts it
        total += 1
        if lender not in best and len(best) < MAX_LENDERS:
            best[lender] = Document(id=r["id"], page_content=f"Lender: {lender}\n{r['text']}",
                                    metadata={**meta, "bank": lender, "match": "survey",
                                              "keyword_score": round(-r["score"], 4)})
    if not best:
        return None
    return Survey(topic=" + ".join(asked), lenders=list(best), docs=list(best.values()), total=total)


RULES = """Additional rules: the user asked which lenders accept a kind of property or case ({topic}). Each passage
marked "Lender:" is the best passage of a different lender that mentions it.
- List every lender whose passage says it accepts or funds {topic}, one per row of a table (lender, what the passage
  says: product, condition, limit), with its citation on the row. Group them by what they fund when the passages
  say (plot purchase, plot + construction, loan against an existing property).
- A passage that only mentions {topic} without saying the lender funds it (e.g. "not allowed", "negative") goes in a
  separate short list of lenders that exclude it or are unclear: never list it as a lender that accepts it.
- Do not say these are the only lenders: say they are the lenders whose material in the knowledge base mentions it,
  and that acceptance depends on the property's papers and the lender's current branch policy.
- End with one question that would narrow the list: what the loan is for (plot purchase, plot + construction, loan
  against the property), the city, and the amount."""


def rules(s: Survey) -> str:
    return RULES.format(topic=s.topic)
