"""Retrieval pipeline for grounded answers.

    question ─> understand (entities, follow-up resolution, query rewrite)
             ─> hybrid search per query: vector (embeddings) + BM25 keyword + exact terms (codes, pincodes)
             ─> merge candidates (reciprocal-rank fusion)
             ─> metadata filtering (ACTIVE version only, bank / product / loan type)
             ─> rerank the top candidates (cross-encoder, or lexical fallback), adjusted by source authority
                (document priority, and the document type the question asks for: payout -> payout sheets)
             ─> select the top passages above the relevance threshold
             ─> validate the evidence (relevance, bank coverage, the asked-for fact with a value)
                 insufficient -> expand the search once (more candidates, broader queries, no bank filter)
                 still insufficient -> the caller answers "not found" without asking the LLM

Every step's inputs, scores and decisions are kept on the Retrieval object, so an admin can see exactly why
a passage was or was not used (see app/services/rag_debug.py).
"""
import contextvars
import hashlib
import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from typing import Dict, List, Optional

from langchain_core.documents import Document
from pydantic import BaseModel, Field

from app.core.config import get_settings
from app.rag import entities, rerank
from app.rag.entities import METRICS, VALUE_PATTERNS

log = logging.getLogger(__name__)
RETRIEVAL_VERSION = "hybrid-rerank-v4"      # v4: reserved slots for the asked lender + product (v3: vector retry)
RRF_K = 60
WEIGHTS = {"vector": 1.0, "lexical": 1.0, "exact": 2.0, "raw": 0.5}
RAW_K = 3                       # raw staging rows / Drive originals added per question (app/services/raw_evidence.py)
PER_DOCUMENT_CAP = 4                  # passages from one document in the final context
BANK_BONUS, PRODUCT_BONUS, PRODUCT_PENALTY = 0.05, 0.03, 0.08
PRIORITY_WEIGHT = 0.06               # priority 100 -> +0.06, 50 -> 0, 0 -> -0.06 (orders evidence; never filters it)
TYPE_BONUS = 0.05                    # the document type the question asks for
OLDER_EDITION_PENALTY = 0.04         # a newer edition of the same document (e.g. Aug vs May RM list) also matched
TYPE_FOR_METRIC = {"payout": {"Payout"}, "code": {"Codes"}, "contact": {"Contacts"}, "pincode": {"Pincode list"},
                   "roi": {"Rate sheet", "Policy"}, "eligibility": {"Policy", "Eligibility"}}
MAX_HISTORY_TURNS = 4
RECOVERY_TIMEOUT_SCALE = 3           # the recovery search waits this many times VECTOR_TIMEOUT_S
SUPPORTING_CANDIDATES = 10           # candidates reranked when passages only support a directory / lookup answer
# A passage naming the asked lender AND product is reranked even when the hybrid search ranked it below the pool
# (a sheet whose row says "L & T" among 60 other lenders), and may fill an empty slot below the threshold.
ENTITY_RESERVED = 4                  # such passages added to the reranking pool beyond its size
ENTITY_BELOW_THRESHOLD = 2           # of them selected below the relevance threshold, into free slots only
ENTITY_FLOOR = 0.05                  # the reranker score they still need (0 = unrelated text)


# ------------------------------------------------------------------ query understanding
@dataclass
class Plan:
    question: str
    standalone: str
    queries: List[str]
    banks: List[str] = field(default_factory=list)
    products: List[str] = field(default_factory=list)
    metrics: List[str] = field(default_factory=list)
    followup: bool = False
    rewrite: str = "none"                       # none | rules | llm | llm rejected: <why> | llm failed
    loan_type: Optional[str] = None
    carried: Dict[str, List[str]] = field(default_factory=dict)
    case: Dict[str, str] = field(default_factory=dict)      # the chat's loan case applied (app/rag/case_memory.py)

    def to_dict(self):
        return asdict(self)


class QueryRewrite(BaseModel):
    standalone_question: str = Field(description="The question rewritten to stand on its own")
    search_query: str = Field(description="Keywords to search the knowledge base with")


def _user_turns(history: Optional[list]) -> List[str]:
    return [str(m.get("text", ""))[:500] for m in (history or []) if m.get("role", "user") == "user"][-MAX_HISTORY_TURNS:]


def _known():
    try:
        from app.services import kb_versions
        return kb_versions.known_names()
    except Exception:
        return {"banks": [], "products": []}


def _metric_phrase(metrics: List[str]) -> str:
    return " ".join(METRICS[m]["search"] for m in metrics)


def _search_query(text: str, banks, products, metrics, loan_type) -> str:
    """Keyword-rich query: canonical bank / product names, the fact asked for, acronym expansions, the words."""
    bits = list(banks) + list(products)
    if loan_type and loan_type not in products and loan_type != "Other":
        bits.append(loan_type)
    bits.append(_metric_phrase(metrics))
    bits += entities.expand_acronyms(text)
    bits.append(text)
    seen, out = set(), []
    for w in " ".join(bits).split():
        k = w.lower().strip("?,.!")
        if k and k not in seen:
            seen.add(k)
            out.append(w.strip("?,.!"))
    return " ".join(out)[:400]


def _needs_llm_rewrite(question: str, banks, products, metrics) -> bool:
    """Only conversational questions are rewritten; a precise one (bank or product, and the fact asked for, or
    an exact code) is searched as it is."""
    words = re.findall(r"\w+", question)
    if entities.salient_terms(question) or len(words) < 5:
        return False
    return not ((banks or products) and metrics)


def _rewrite_ok(question: str, history_text: str, new: str, translated: bool = False) -> Optional[str]:
    """None if the rewrite keeps the meaning, else why it was rejected. A translation (a Marathi or Hindi question)
    names its banks in English for the first time, so the added-bank check does not apply to it."""
    for t in entities.salient_terms(question):
        if t.lower() not in new.lower():
            return f"dropped '{t}'"
    allowed = set(entities.find_banks(question + " " + history_text))
    added = [b for b in entities.find_banks(new) if b not in allowed]
    if added and not translated:
        return f"added {', '.join(added)}"
    if len(new) > 3 * len(question) + 200:
        return "too long"
    return None


def _case_bits(case: Dict[str, str]) -> List[str]:
    """"LAP", "Self-employed customer", "Commercial property", "Pune": the case's subject as search words."""
    bits = [case.get("loan_type", "")]
    bits.append(f"{case['employment']} customer" if case.get("employment") else "")
    bits.append(f"{case['property_type']} property" if case.get("property_type") else "")
    bits.append(case.get("property_location", ""))
    return [b for b in bits if b]


def understand(question: str, history: Optional[list] = None, loan_type: Optional[str] = None,
               use_llm: bool = True, case: Optional[Dict[str, str]] = None) -> Plan:
    """case: the subject of the chat's loan case this question belongs to (loan type, employment, property type,
    city; never a figure). A follow-up that names no product is searched for the case's product, and the case's
    product wins over one carried from the conversation (which may be another customer's)."""
    known = _known()
    banks = entities.find_banks(question, known["banks"])
    products = entities.find_products(question, known["products"])
    metrics = entities.find_metrics(question)
    followup = entities.is_followup(question, history)
    standalone, how, carried = question.strip(), "none", {}
    case = {k: v for k, v in (case or {}).items() if v}
    case_bits = _case_bits(case)
    from app.rag import business_intake        # NEW_LOAN_TYPES=on: "msme" is an MSME Loan, not a Business Loan
    products = business_intake.route_products(question, products)
    if case_bits:
        case_lt = case.get("loan_type", "")
        if not products and (p := business_intake.route_products(case_lt, entities.find_products(case_lt))):
            carried["products"] = p[:1]
            products = products + p[:1]
        missing = [b for b in case_bits if b.lower() not in question.lower()]
        if missing:
            standalone = f"{question.strip()} (for the loan case in this chat: {', '.join(missing)})"
            how = "rules"
    prior = _user_turns(history)
    if followup and prior:
        prior_text = " ".join(prior)
        hist = {}
        if not banks and (b := entities.find_banks(prior_text, known["banks"])):
            hist["banks"] = b[-1:]
        if not products and (p := entities.find_products(prior_text, known["products"])):
            hist["products"] = p[-1:]
        if not metrics and (m := entities.find_metrics(prior[-1])):
            hist["metrics"] = m
        if hist:
            banks = banks + hist.get("banks", [])
            products = products + hist.get("products", [])
            metrics = metrics + hist.get("metrics", [])
            carried.update(hist)
            about = "; ".join(f"{k[:-1]}: {', '.join(METRICS[x]['search'] if k == 'metrics' else x for x in v)}"
                              for k, v in carried.items())
            case_note = standalone[len(question.strip()):] if case_bits else ""
            standalone = f"{question.strip()} (follow-up to: {prior[-1]}; {about}){case_note}"
            how = "rules"

    queries = []
    s = get_settings()
    from app.rag.llm import get_llm, structured
    llm = get_llm("fast") if use_llm and s.rag_query_rewrite else None
    from app.rag import language
    translate = language.needs_translation(language.detect(question))   # the knowledge base is in English
    if llm is not None and ((followup and prior) or translate or _needs_llm_rewrite(question, banks, products, metrics)
                            or (case_bits and how == "rules")):
        conv = "\n".join(f"{m.get('role', 'user').upper()}: {str(m.get('text', ''))[:400]}"
                         for m in (history or [])[-MAX_HISTORY_TURNS:])
        case_line = (f"\nLOAN CASE THIS QUESTION BELONGS TO (from earlier in the chat): {', '.join(case_bits)}\n"
                     if case_bits else "")
        try:
            from app.rag.metering import purpose
            with purpose("query_rewrite"):
                r = structured(llm, QueryRewrite, f"""You prepare a user's question for searching a loan knowledge base
(lender policies, codes, payout sheets, RM contacts, pincode lists).

Rules:
- Do not change the meaning of the question. Do not add facts, numbers, banks or products that are not in the
  question or the conversation.
- If the question is a follow-up ("what about HDFC?"), resolve it with the conversation into a standalone question.
- If the question is already precise and standalone, return it unchanged.
- Keep names, numbers and codes exactly as written.
- search_query: the important keywords (bank, product, the fact asked for), no filler words.
- If the question is not in English (e.g. Marathi or Hindi), translate it: write standalone_question and
  search_query in English, with bank and product names in their usual English form.
- If a LOAN CASE is given and the question is about it (it names no other product or customer), resolve the
  question for that case: its loan product, customer type and property type. Add no amounts or figures.

CONVERSATION:
{conv or '(none)'}
{case_line}
QUESTION: {question}

Return JSON only: {{"standalone_question": "...", "search_query": "..."}}""")
            why = _rewrite_ok(question, " ".join(prior + case_bits), r.standalone_question + " " + r.search_query,
                              translate)
            if why:
                how = f"llm rejected: {why}"
            else:
                standalone, how = r.standalone_question.strip() or standalone, "llm"
                queries.append(r.search_query.strip())
                banks = list(dict.fromkeys(banks + entities.find_banks(standalone, known["banks"])))
                products = list(dict.fromkeys(products + business_intake.route_products(
                    standalone, entities.find_products(standalone, known["products"]))))
                metrics = list(dict.fromkeys(metrics + entities.find_metrics(standalone)))
        except Exception as e:
            log.warning("Query rewrite failed: %s", e)
            how = how if how != "none" else "llm failed"
    banks, products, metrics = (list(dict.fromkeys(x)) for x in (banks, products, metrics))
    # the case's customer / property type are search words; its city is not (policies rarely name one)
    case_words = [b for b in case_bits if b != case.get("property_location")]
    rules_query = _search_query(standalone if how == "llm" else " ".join(
        [question] + carried.get("banks", []) + carried.get("products", []) + case_words), banks, products, metrics,
        loan_type)
    queries = [q for q in dict.fromkeys([question.strip() if how == "none" else standalone, *queries, rules_query]) if q]
    return Plan(question=question.strip(), standalone=standalone, queries=queries[:3], banks=banks, products=products,
                metrics=metrics, followup=followup, rewrite=how, loan_type=loan_type, carried=carried, case=case)


# ------------------------------------------------------------------ candidates
@dataclass
class Candidate:
    doc: Document
    key: str
    vector_score: Optional[float] = None
    vector_rank: Optional[int] = None
    keyword_score: Optional[float] = None
    exact: bool = False
    fused: float = 0.0
    found_by: List[str] = field(default_factory=list)
    rerank: Optional[float] = None
    priority: Optional[int] = None
    score: float = 0.0
    bank_match: bool = False
    product_match: Optional[bool] = None
    dropped: str = ""
    selected: bool = False
    newer_edition: str = ""                     # label of a newer edition of this document in the pool
    reserved: bool = False                      # reranked for naming the lender and product, not for its rank
    below_threshold: bool = False               # selected for naming the lender and product, below the threshold

    def view(self, text_chars: int = 700) -> dict:
        m = self.doc.metadata
        return {"id": self.key, "source": m.get("source"), "title": m.get("title") or "", "page": m.get("page"),
                "section": m.get("section") or "", "bank": m.get("bank") or m.get("lender") or "",
                "product": m.get("product") or m.get("loan_type") or "", "version": m.get("version"),
                "status": m.get("status") or "", "corpus": m.get("corpus") or "policy_upload",
                "vector_score": _r(self.vector_score), "vector_rank": self.vector_rank,
                "keyword_score": _r(self.keyword_score), "exact": self.exact, "found_by": self.found_by,
                "fused": _r(self.fused, 5), "rerank": _r(self.rerank), "priority": self.priority, "score": _r(self.score),
                "bank_match": self.bank_match, "product_match": self.product_match,
                "dropped": self.dropped, "selected": self.selected, "newer_edition": self.newer_edition,
                "reserved": self.reserved, "below_threshold": self.below_threshold,
                "text": self.doc.page_content[:text_chars]}


def _r(x, n=4):
    return None if x is None else round(float(x), n)


def _key(d: Document) -> str:
    return d.id or "h-" + hashlib.sha1(d.page_content.encode()).hexdigest()[:16]


def _kb_related(loan_type: str) -> tuple:
    from app.rag import business_intake
    return business_intake.kb_related(loan_type)


def vector_hits(query: str, k: int, loan_type: Optional[str], banks: Optional[List[str]] = None) -> List[tuple]:
    """(Document, similarity) from the vector store: Urban Money chunks, plus policy uploads for the loan type.
    With banks: only documents tagged with those banks, filtered in the search itself (without it a bank's
    passages can fall outside the top candidates, and the bank filter afterwards finds nothing)."""
    from app.rag import vectorstore as v
    from app.services.knowledge_base import CORPUS
    vs = v.get_vectorstore()
    if banks:
        if v.dict_filters():
            return v._scored(vs, query, k, {"corpus": CORPUS, "bank": {"$in": list(banks)}})
        return v._scored(vs, query, k, lambda d: d.metadata.get("corpus") == CORPUS and d.metadata.get("bank") in banks)
    from app.rag import business_intake        # a business type also reads its related loan types' policies
    types = [loan_type, *business_intake.kb_related(loan_type), "Unknown"] if loan_type else None
    if v.is_pinecone():                  # two network round-trips: run them side by side
        with ThreadPoolExecutor(2) as pool:
            primary = pool.submit(contextvars.copy_context().run, v._scored, vs, query, k, {"corpus": CORPUS})
            others = pool.submit(contextvars.copy_context().run, v._scored, vs, query, max(3, k // 3),
                                 {"loan_type": {"$in": types}} if types else None)
            primary, others = primary.result(), others.result()
    elif v.dict_filters():               # local index: a few milliseconds each
        primary = v._scored(vs, query, k, {"corpus": CORPUS})
        others = v._scored(vs, query, max(3, k // 3), {"loan_type": {"$in": types}} if types else None)
    else:
        primary = v._scored(vs, query, k, lambda d: d.metadata.get("corpus") == CORPUS)
        others = v._scored(vs, query, max(3, k // 3),
                           lambda d: d.metadata.get("corpus") != CORPUS and (not types or d.metadata.get("loan_type") in types))
    return sorted(primary + others, key=lambda x: -x[1])


def bank_keyword_hits(query: str, k: int, banks: List[str]) -> List[Document]:
    """BM25 hits that must name one of the banks (any alias) as well as the question's words."""
    from app.services.knowledge_base import lexical_search
    aliases = [a for b in banks for a in entities.bank_aliases(b)]
    # "ICICIBank", "YESBANK" in OCR'd posters: the alias run together, when long enough not to match other words
    aliases += [a.replace(" ", "") for a in aliases if " " in a and len(a.replace(" ", "")) >= entities.LOOSE_MIN]
    return lexical_search(query, k, require_any=aliases)


def keyword_hits(query: str, k: int, exact: bool) -> List[Document]:
    from app.services.knowledge_base import keyword_search, lexical_search
    return keyword_search(query, k) if exact else lexical_search(query, k)


def raw_hits(query: str, k: int) -> List[Document]:
    from app.services import raw_evidence
    try:
        return raw_evidence.search(query, k)
    except Exception:
        log.exception("Raw evidence search failed")
        return []


def gather(plan: Plan, k: int) -> Dict[str, Candidate]:
    """Run every query through vector, BM25 and exact-term search and fuse the ranked lists (RRF)."""
    from app.rag import vectorstore as vstore
    cands: Dict[str, Candidate] = {}

    def add(kind: str, rank: int, d: Document, score: Optional[float]):
        key = _key(d)
        c = cands.get(key)
        if c is None:
            c = cands[key] = Candidate(doc=d, key=key)
        c.fused += WEIGHTS[kind] / (RRF_K + rank)
        if kind not in c.found_by:
            c.found_by.append(kind)
        if kind == "vector":
            c.vector_score = max(c.vector_score or 0.0, float(score))
            c.vector_rank = rank + 1 if c.vector_rank is None else min(c.vector_rank, rank + 1)
        elif kind == "lexical" or (kind == "raw" and d.metadata.get("match") != "exact"):
            c.keyword_score = max(c.keyword_score or 0.0, float(d.metadata.get("keyword_score") or 0.0))
        else:
            c.exact = True
            c.keyword_score = max(c.keyword_score or 0.0, float(d.metadata.get("keyword_score") or 0.0))

    def vector(q):
        try:
            return vector_hits(q, k, plan.loan_type)
        except Exception:
            log.exception("Vector search failed")
            vstore.note_issue("error")
            return []

    def scoped(q):
        try:
            return vector_hits(q, max(4, k // 2), plan.loan_type, banks=plan.banks)
        except Exception:
            log.debug("Bank-scoped vector search failed", exc_info=True)
            vstore.note_issue("error")
            return []

    queries = list(plan.queries)
    exact_qs = list(dict.fromkeys([plan.question, plan.standalone]))
    banked_on = bool(plan.banks and queries)
    # Every search starts at once: the vector searches are network round-trips and the keyword searches local
    # SQLite reads, so the keyword work is done while Pinecone answers. Results are fused in a fixed order below.
    with ThreadPoolExecutor(min(8, 2 * len(queries) + len(exact_qs) + 2)) as pool:
        def run(fn, *args):
            return pool.submit(contextvars.copy_context().run, fn, *args)
        vectors = [run(vector, q) for q in queries]
        lexical = [run(keyword_hits, q, k, False) for q in queries]
        banked = run(scoped, queries[0]) if banked_on else None
        bank_lex = run(bank_keyword_hits, queries[-1], max(4, k // 2), plan.banks) if banked_on else None
        exact = [run(keyword_hits, q, k, True) for q in exact_qs]
        raw = run(raw_hits, plan.standalone or plan.question, RAW_K)
    for v_hits, l_hits in zip(vectors, lexical):
        for rank, (d, s) in enumerate(v_hits.result()):
            add("vector", rank, d, s)
        for rank, d in enumerate(l_hits.result()):
            add("lexical", rank, d, None)
    if banked_on:
        for rank, (d, s) in enumerate(banked.result()):
            add("vector", rank, d, s)
        for rank, d in enumerate(bank_lex.result()):
            add("lexical", rank, d, None)
    for hits in exact:
        for rank, d in enumerate(hits.result()):
            add("exact", rank, d, None)
    for rank, d in enumerate(raw.result()):
        add("raw", rank, d, None)
    for c in cands.values():                     # FTS copies of a chunk carry scores the vector copy lacks
        c.doc.metadata.pop("keyword_score", None)
        c.doc.metadata.pop("match", None)
    return cands


# ------------------------------------------------------------------ metadata filtering
def _active():
    try:
        from app.services import kb_versions
        return kb_versions.active_versions()
    except Exception:
        log.exception("Could not read active document versions")
        return None


def _doc_type(meta: dict, authority: dict) -> str:
    """A knowledge-base passage's document type: the admin-set one (kb_versions), else from its file name."""
    a = authority.get(meta.get("source") or "") or {}
    return a.get("doc_type") or a.get("category") or entities.infer_doc_type(str(meta.get("source") or ""))


def apply_filters(plan: Plan, cands: Dict[str, Candidate], bank_filter: bool = True) -> dict:
    """Drop inactive versions, other loan types and other banks' documents; mark bank / product matches.
    Returns a summary of what the filters did (for the trace)."""
    from app.core import permissions
    from app.rag import metering
    from app.services.knowledge_base import CORPUS
    active = _active()
    summary = {"status": "ACTIVE versions only", "banks": plan.banks, "products": plan.products,
               "bank_filter": bank_filter and bool(plan.banks), "loan_type": plan.loan_type, "dropped": {}}
    # A customer's (User's) request: partners' working documents (payouts, codes, contact lists) are never evidence.
    internal = None if metering.shows("partner_documents") else _authority()
    for c in cands.values():
        m, text = c.doc.metadata, c.doc.page_content
        if internal is not None and m.get("corpus") == CORPUS and _doc_type(m, internal) in permissions.PARTNER_DOC_TYPES:
            c.dropped = "partner-only document"
        elif m.get("corpus") == CORPUS:
            if m.get("status") and m["status"] != "ACTIVE":
                c.dropped = f"{m['status'].lower()} version"
            elif active is not None and m.get("sha") and active.get(m.get("source")) not in (None, m["sha"]):
                c.dropped = "not the active version"
            elif active is not None and m.get("sha") and m.get("source") not in active:
                c.dropped = "document disabled"
        elif plan.loan_type and m.get("loan_type") not in (None, "Unknown", plan.loan_type,
                                                            *_kb_related(plan.loan_type)):
            c.dropped = f"other loan type ({m.get('loan_type')})"
        if c.dropped:
            continue
        doc_bank = m.get("bank") or ""
        if plan.banks:
            c.bank_match = doc_bank in plan.banks or entities.mentions(text, plan.banks, entities.table("bank"))
            if bank_filter and doc_bank and not c.bank_match:
                c.dropped = f"different bank ({doc_bank})"
                continue
        if plan.products:
            doc_product = m.get("product") or ""
            c.product_match = doc_product in plan.products or entities.mentions(text, plan.products, entities.table("product"))
            if doc_product and not c.product_match:
                c.score -= PRODUCT_PENALTY        # product tags are fuzzy (one poster covers HL and LAP): demote only
    for c in cands.values():
        if c.dropped:
            reason = re.sub(r" \(.*", "", c.dropped)
            summary["dropped"][reason] = summary["dropped"].get(reason, 0) + 1
    return summary


# ------------------------------------------------------------------ reranking + selection
def rerank_and_select(plan: Plan, cands: Dict[str, Candidate], pool_size: Optional[int] = None) -> dict:
    s = get_settings()
    ranked = sorted((c for c in cands.values() if not c.dropped), key=lambda c: -c.fused)
    pool = ranked[:pool_size or s.rag_candidates]
    if plan.banks and plan.products:
        extra = [c for c in ranked[len(pool):] if c.bank_match and c.product_match][:ENTITY_RESERVED]
        for c in extra:
            c.reserved = True
        pool += extra
    if s.rag_keyword_reserved:
        # the best keyword matches that rank fusion left out: a passage found only by keyword search ranks low in
        # fusion however exact the match (the Aavas poster had the top keyword score and was never reranked:
        # ACCURACY_PROMPT.md Stage 2). When lenders are named, only their own passages.
        rest = [c for c in ranked[len(pool):] if c.keyword_score and not c.reserved
                and (c.bank_match or not plan.banks)]
        extra = sorted(rest, key=lambda c: -c.keyword_score)[:s.rag_keyword_reserved]
        for c in extra:
            c.reserved = True
        pool += extra
    weights = {}
    for b in plan.banks:
        for a in entities.bank_aliases(b):
            for w in a.split():
                weights[w] = 3.0
    for w in _metric_phrase(plan.metrics).lower().split():
        weights.setdefault(w, 2.0)
    scores, used = rerank.score(plan.standalone, [c.doc.page_content for c in pool], weights)
    top_fused = max((c.fused for c in pool), default=1.0) or 1.0
    authority = _authority()
    wanted = set().union(*(TYPE_FOR_METRIC.get(m, set()) for m in plan.metrics)) if plan.metrics else set()
    for c, sc in zip(pool, scores):
        c.rerank = sc
        base = sc if sc is not None else c.fused / top_fused
        c.score += base + (BANK_BONUS if c.bank_match else 0.0) + (PRODUCT_BONUS if c.product_match else 0.0)
        a = authority.get(c.doc.metadata.get("source") or "")
        if a:
            c.priority = a["priority"]
            c.score += PRIORITY_WEIGHT * (a["priority"] - 50) / 50 + (TYPE_BONUS if a.get("doc_type", a["category"]) in wanted else 0.0)
    _mark_older_editions(pool)
    pool.sort(key=lambda c: -c.score)
    threshold = s.rag_min_relevance if used != "none" else 0.0
    picked, per_doc, seen, duplicates = [], {}, set(), 0
    for c in pool:
        if len(picked) >= s.rag_top_k:
            break
        if (c.rerank if c.rerank is not None else c.score) < threshold:
            continue
        src = c.doc.metadata.get("source")
        if per_doc.get(src, 0) >= PER_DOCUMENT_CAP:
            continue
        body = _body_key(c.doc.page_content)
        if body in seen:
            duplicates += 1                       # the same text in another file or copy: no new evidence
            continue
        seen.add(body)
        per_doc[src] = per_doc.get(src, 0) + 1
        c.selected = True
        picked.append(c)
    below = []
    if threshold and plan.banks and plan.products:
        # free slots: the asked lender's passages for the asked product, however the question was worded
        for c in pool:
            if len(picked) >= s.rag_top_k or len(below) >= ENTITY_BELOW_THRESHOLD:
                break
            if c.selected or not (c.bank_match and c.product_match) or c.rerank is None or c.rerank < ENTITY_FLOOR:
                continue
            src, body = c.doc.metadata.get("source"), _body_key(c.doc.page_content)
            if per_doc.get(src, 0) >= PER_DOCUMENT_CAP or body in seen:
                continue
            seen.add(body)
            per_doc[src] = per_doc.get(src, 0) + 1
            c.selected = c.below_threshold = True
            picked.append(c)
            below.append(c.key)
    return {"reranker": used, "pool": len(pool), "threshold": threshold, "duplicates_skipped": duplicates,
            "reserved": [c.key for c in pool if c.reserved], "below_threshold": below,
            "selected": [c.key for c in picked]}


def _mark_older_editions(pool: List[Candidate]):
    """Demote, and label for the prompt, passages from an older edition of a document whose newer edition is also
    a candidate (never dropped: monthly lists and sheets are updates, not full replacements)."""
    try:
        from app.services import kb_versions
        older = kb_versions.older_editions(c.doc.metadata.get("source") or "" for c in pool)
    except Exception:
        log.exception("Could not compare document editions")
        return
    for c in pool:
        label = older.get(c.doc.metadata.get("source") or "")
        if label:
            c.newer_edition = label
            c.score -= OLDER_EDITION_PENALTY
            c.doc = Document(id=c.doc.id, page_content=c.doc.page_content,
                             metadata={**c.doc.metadata, "newer_edition": label})


def _authority() -> dict:
    try:
        from app.services import kb_versions
        return kb_versions.authority_map()
    except Exception:
        log.exception("Could not read document priorities")
        return {}


def _body_key(text: str) -> str:
    """Passage text without its file header, case and spacing: equal keys mean duplicate passages."""
    from app.services.ingestion import strip_header
    return " ".join(re.findall(r"\w+", strip_header(text).lower()))


# ------------------------------------------------------------------ evidence validation
def _has_value(text: str, metric: str) -> bool:
    d = METRICS[metric]
    t = text.lower()
    if not re.search(d["evidence"], t):
        return False
    return d["value"] is None or bool(re.search(VALUE_PATTERNS[d["value"]], text, re.I))


def validate(plan: Plan, selected: List[Candidate]) -> dict:
    """Is there reliable evidence for this question in the selected passages? Passages taken below the threshold for
    naming the lender and product are sent along, but are not evidence here: they must not stop the wider pass."""
    selected = [c for c in selected if not c.below_threshold]
    checks = []
    top = max(((c.rerank if c.rerank is not None else c.score) for c in selected), default=None)
    checks.append({"check": "relevant passages", "ok": bool(selected),
                   "detail": f"{len(selected)} passage(s) above the relevance threshold" + (f", best {top:.2f}" if top is not None else "")})
    if plan.banks:
        hit = [c for c in selected if c.bank_match]
        checks.append({"check": "bank covered", "ok": bool(hit),
                       "detail": f"{len(hit)} passage(s) about {', '.join(plan.banks)}" if hit else f"no passage mentions {', '.join(plan.banks)}"})
    if plan.products:
        hit = [c for c in selected if c.product_match]
        checks.append({"check": "product covered", "ok": True, "info": True,
                       "detail": f"{len(hit)} passage(s) mention {', '.join(plan.products)}"})
    # Only facts that have a value (amount, %, tenure, score, code, pincode) are required. Generic asks
    # (eligibility, documents, contacts) are worded too many ways; relevance and bank coverage decide those.
    general = [m for m in plan.metrics if METRICS[m]["value"] is None]
    if general:
        hit = sorted({m for m in general for c in selected if _has_value(c.doc.page_content, m)})
        checks.append({"check": "topic wording", "ok": True, "info": True,
                       "detail": f"passages mention: {', '.join(METRICS[m]['search'] for m in hit)}" if hit
                       else "no passage uses the usual wording for " + ", ".join(METRICS[m]["search"] for m in general)})
    asked = [m for m in plan.metrics if METRICS[m]["value"] is not None]
    if asked:
        found = sorted({m for m in asked for c in selected if _has_value(c.doc.page_content, m)})
        names = ", ".join(METRICS[m]["search"] for m in asked)
        checks.append({"check": "asked-for fact present", "ok": bool(found),
                       "detail": f"found: {', '.join(METRICS[m]['search'] for m in found)}" if found
                       else f"no passage states {names} with a value"})
    required = [c for c in checks if not c.get("info")]
    ok = all(c["ok"] for c in required)
    return {"sufficient": ok, "checks": checks,
            "reason": "" if ok else "; ".join(c["detail"] for c in required if not c["ok"])}


# ------------------------------------------------------------------ the whole pipeline
@dataclass
class Retrieval:
    plan: Plan
    candidates: List[Candidate]
    selected: List[Candidate]
    validation: dict
    passes: List[dict]
    timings: Dict[str, float]
    degraded: List[str] = field(default_factory=list)     # vector searches that timed out / failed (final pass)

    @property
    def docs(self) -> List[Document]:
        return [c.doc for c in self.selected]

    def trace(self) -> dict:
        return {"plan": self.plan.to_dict(), "passes": self.passes, "validation": self.validation,
                "candidates": [c.view() for c in sorted(self.candidates, key=lambda c: (not c.selected, bool(c.dropped), -c.score, -c.fused))][:60],
                "selected": [c.key for c in self.selected], "timings": self.timings, "degraded": self.degraded,
                "version": RETRIEVAL_VERSION}


def _run_pass(plan: Plan, k: int, bank_filter: bool):
    t = time.perf_counter()
    cands = gather(plan, k)
    t_search = time.perf_counter() - t
    filt = apply_filters(plan, cands, bank_filter)
    t = time.perf_counter()
    sel = rerank_and_select(plan, cands, k)
    t_rerank = time.perf_counter() - t
    selected = sorted((c for c in cands.values() if c.selected), key=lambda c: -c.score)
    return cands, selected, validate(plan, selected), {"queries": plan.queries, "k": k, "filters": filt, **sel,
                                                       "search_s": round(t_search, 3), "rerank_s": round(t_rerank, 3)}


def retrieve(question: str, history: Optional[list] = None, loan_type: Optional[str] = None,
             use_llm: bool = True, plan: Optional[Plan] = None, supporting: bool = False) -> Retrieval:
    """supporting: the answer comes from elsewhere (the banker directory, a table lookup) and passages are only
    supporting evidence: a smaller candidate pool and no second, wider pass (it cost up to 40 s on the live
    index for nothing)."""
    from app.rag import vectorstore as vstore
    s = get_settings()
    t0 = time.perf_counter()
    plan = plan or understand(question, history, loan_type, use_llm)
    t_plan = time.perf_counter() - t0
    k = min(s.rag_candidates, SUPPORTING_CANDIDATES) if supporting else s.rag_candidates
    token = vstore.issues.set([])
    try:
        cands, selected, val, info = _run_pass(plan, k, bank_filter=True)
        passes = [{"pass": 1, **info, "sufficient": val["sufficient"], **({"supporting": True} if supporting else {}),
                   **({"vector_issues": list(vstore.issues.get())} if vstore.issues.get() else {})}]
        if not val["sufficient"] and not supporting and vstore.issues.get():
            # The vector search timed out or failed: before calling anything "not found", search again once with
            # a longer time limit (an outage must not look like missing information).
            vstore.issues.set([])
            scale = vstore.timeout_scale.set(RECOVERY_TIMEOUT_SCALE)
            try:
                cands, selected, val, info = _run_pass(plan, k, bank_filter=True)
            finally:
                vstore.timeout_scale.reset(scale)
            passes.append({"pass": "recovery", **info, "sufficient": val["sufficient"], "why": "vector search failed",
                           **({"vector_issues": list(vstore.issues.get())} if vstore.issues.get() else {})})
        cands, selected, val, passes = _widen(plan, s, supporting, cands, selected, val, passes)
        degraded = list(vstore.issues.get())
    finally:
        vstore.issues.reset(token)
    timings = {"understand_s": round(t_plan, 3), "total_s": round(time.perf_counter() - t0, 3)}
    return Retrieval(plan=plan, candidates=list(cands.values()), selected=selected, validation=val,
                     passes=passes, timings=timings, degraded=degraded)


def _widen(plan: Plan, s, supporting: bool, cands, selected, val, passes):
    """The second, wider pass for a question without enough evidence."""
    if not val["sufficient"] and not supporting:
        # Expand once: more candidates, a broader entity + fact query, the original wording, no bank filter.
        broad = " ".join(plan.banks + plan.products + [_metric_phrase(plan.metrics)]).strip()
        wider = Plan(**{**plan.to_dict(), "queries": list(dict.fromkeys(plan.queries + [q for q in (broad, plan.question) if q]))[:4]})
        c2, sel2, val2, info2 = _run_pass(wider, s.rag_candidates * 2, bank_filter=False)
        passes.append({"pass": 2, **info2, "sufficient": val2["sufficient"], "why": val["reason"]})
        cands, selected, val = c2, sel2, val2
    return cands, selected, val, passes
