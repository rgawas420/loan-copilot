"""Which lenders accept a kind of property / case ("R zone plot property doing lenders in Maharashtra").

The passage search sends the model its top RAG_TOP_K passages, at most PER_DOCUMENT_CAP from one file: enough to
answer about one lender, never to list the fifteen lenders whose flyers mention R-Zone (most of them pages of one
flyer collection). Such a question is answered here instead: every passage naming the topic (keyword index, all of
its spellings: "R-Zone", "RZone", "Residential Zone"), grouped by lender, the best passage of each lender.

Only topics in TOPICS are surveyed: a question about anything else keeps the usual search.

Contacts: with a city in the question, one RM per lender from the banker directory (BANKER MATCH); without one,
the number printed on the lender's own flyer page, if any.
"""
import json
import logging
import re
from contextlib import closing
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from langchain_core.documents import Document

from app.rag import bankers as bankers_mod, entities

log = logging.getLogger(__name__)
MAX_LENDERS = 30                  # lenders listed in one answer
MAX_HITS = 400                    # keyword hits read before grouping
FLYER_CHUNKS = 8                  # a file without pages this small is one flyer: its numbers are the lender's
_MOBILE = re.compile(r"(?<!\d)(?:\+?91[\s-]?)?([6-9]\d{4}[\s-]?\d{5})(?!\d)")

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
    city: str = ""                                     # a city in the question: its RMs for these lenders
    bankers: Optional["bankers_mod.Match"] = None

    def documents(self) -> List[Document]:
        return self.docs + (self.bankers.documents() if self.bankers and self.bankers.top else [])

    def trace(self) -> dict:
        return {"topic": self.topic, "lenders": self.lenders, "passages": self.total, "city": self.city,
                "bankers": self.bankers.trace() if self.bankers else None}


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


def find(question: str, banks: List[str], products: List[str] = ()) -> Optional[Survey]:
    """The best passage of each lender naming the asked topic(s) (all of them), or None."""
    asked = detect(question, banks)
    if not asked:
        return None
    best, total = best_by_lender(" AND ".join(f"({_match(t)})" for t in asked))
    if not best:
        return None
    s = Survey(topic=" + ".join(asked), lenders=list(best), docs=list(best.values()), total=total)
    s.city = _city(question)
    if s.city:
        s.bankers = bankers_mod.find(products[0] if products else "", s.city, s.lenders, top=MAX_LENDERS)
        firsts = {}
        for b in s.bankers.top:                       # the best RM of each lender (ranked one per lender first)
            firsts.setdefault(b.lender, b)
        s.bankers.top = list(firsts.values())
    else:
        _flyer_numbers(s.docs)
    return s


def best_by_lender(match: str, limit: int = MAX_LENDERS) -> tuple:
    """({lender: its best passage}, passages read) for a keyword-index MATCH expression: active documents only, a
    passage naming no lender left out. Also used by a customer profile's lender fit (app/rag/profile.py)."""
    from app.rag.retrieval import _active
    from app.services.knowledge_base import CORPUS, _db
    try:
        with closing(_db()) as db:
            rows = db.execute("SELECT id, meta, text, bm25(kb_fts) AS score FROM kb_fts WHERE kb_fts MATCH ? "
                              "ORDER BY score LIMIT ?", (match, MAX_HITS)).fetchall()
    except Exception:
        log.exception("Lender survey search failed")
        return {}, 0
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
        if lender not in best and len(best) < limit:
            best[lender] = Document(id=r["id"], page_content=f"Lender: {lender}\n{r['text']}",
                                    metadata={**meta, "bank": lender, "match": "survey",
                                              "keyword_score": round(-r["score"], 4)})
    return best, total


def _city(question: str) -> str:
    from app.services import banker_directory
    try:
        return banker_directory.known_city(question)
    except Exception:
        log.exception("Could not read the banker directory's cities")
        return ""


def _flyer_numbers(docs: List[Document]):
    """Add the mobile numbers printed on each passage's flyer (its page, or the whole file of a one-page flyer)
    when the passage itself shows none: the flyer's RM, as the partner would read it off the poster."""
    from app.services.knowledge_base import _db
    from app.services.ingestion import strip_header
    with closing(_db()) as db:
        for i, d in enumerate(docs):
            if _MOBILE.search(strip_header(d.page_content)):
                continue
            m = d.metadata
            rows = db.execute("SELECT meta, text FROM kb_fts WHERE path=?", (m.get("source"),)).fetchall()
            if m.get("page"):
                rows = [r for r in rows if json.loads(r["meta"]).get("page") == m["page"]]
            elif len(rows) > FLYER_CHUNKS:
                continue                          # a list or sheet: its numbers are other people's
            nums = list(dict.fromkeys(re.sub(r"\D", "", x)[-10:] for r in rows
                                      for x in _MOBILE.findall(strip_header(r["text"]))))[:2]
            if nums:
                docs[i] = Document(id=d.id, page_content=f"{d.page_content}\nNumber on this lender's flyer: "
                                                         f"{', '.join(nums)}", metadata=m)


RULES = """Additional rules: the user asked which lenders accept a kind of property or case ({topic}). Each passage
marked "Lender:" is the best passage of a different lender that mentions it.
- List every lender whose passage says it accepts or funds {topic}, one per row of a table (lender, what the passage
  says: product, condition, limit), with its citation on the row. Group them by what they fund when the passages
  say (plot purchase, plot + construction, loan against an existing property).
- A passage that only mentions {topic} without saying the lender funds it (e.g. "not allowed", "negative") goes in a
  separate short list of lenders that exclude it or are unclear: never list it as a lender that accepts it.
- Do not say these are the only lenders: say they are the lenders whose material in the knowledge base mentions it,
  and that acceptance depends on the property's papers and the lender's current branch policy.
- Contacts: when a BANKER MATCH passage is provided, give each lender's RM and phone from it in a separate bankers
  table after the lenders (as written, with its citation). Otherwise give a lender's "Number on this lender's
  flyer" in its row, as the flyer's number (no name is known), and ask for the city to list the RMs.
- Then give the CHECKLIST below under the heading "Check before login", word for word, as a general checklist (not
  a lender's policy; no citation).
- End with one question that would narrow the list: what the loan is for (plot purchase, plot + construction, loan
  against the property), the city, and the amount.{zone}

CHECKLIST
{checklist}"""

# The papers a partner checks before logging a zoned / plot property case: fixed text, never the model's own list.
CHECKLIST = ["7/12 extract or property card in the seller's / customer's name",
             "Zoning certificate showing the zone (a proposed zone is not the same as a sanctioned one)",
             "NA order or conversion permission, where the land was agricultural",
             "Approved layout or sanctioned building plan",
             "Access road to the property",
             "Clear and marketable title, with the chain of documents"]
TOPIC_CHECKS = {"Gunthewari": "Gunthewari regularisation certificate",
                "Gaothan": "Gaothan certificate / property card from the gram panchayat or city survey office",
                "Gram panchayat": "Gram panchayat property extract (Form 8) and its tax receipt"}


def rules(s: Survey) -> str:
    checks = CHECKLIST + [TOPIC_CHECKS[t] for t in s.topic.split(" + ") if t in TOPIC_CHECKS]
    # "R zone" is read as Residential zone; a Red zone (restricted) property is a different case
    zone = (' Also ask whether "R zone" means Residential zone or Red zone, which lenders treat differently.'
            if s.topic.split(" + ")[0] in ("R-Zone", "Red zone") else "")
    return RULES.format(topic=s.topic, zone=zone, checklist="\n".join(f"- {c}" for c in checks))
