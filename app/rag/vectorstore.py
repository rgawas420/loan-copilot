"""Embeddings + vector store. Pinecone when PINECONE_API_KEY is set, otherwise in-memory.

The Urban Money folder is the primary knowledge base (see app/services/knowledge_base.py). Pinecone is
synced incrementally; in-memory mode rebuilds from data/sample_kb, the Urban Money folder (using cached text
extractions) and every policy file uploaded earlier (kept in uploads/ and listed in the policy_docs table).

search() is hybrid: Urban Money chunks rank ahead of other sources, and exact-match terms in the query
(pincodes, codes, phone numbers) are looked up in a keyword index as well as by embedding similarity.
"""
import contextvars
import logging
import threading
import time
from functools import lru_cache
from typing import List, Optional

from app.core.config import get_settings
from app.services.ingestion import load_and_chunk, load_directory

log = logging.getLogger(__name__)
PRIMARY_BOOST = 0.1          # similarity bonus for Urban Money chunks over other sources
RRF_K = 60                   # reciprocal-rank fusion constant
_build_lock = threading.Lock()
_vs = None


def query_prompt(model: str) -> str:
    """The instruction an embedding model expects before search queries (passages are embedded as they are)."""
    m = model.lower()
    if "bge-" in m and "-en" in m:              # BAAI/bge-small-en-v1.5, bge-base-en-v1.5, ...
        return "Represent this sentence for searching relevant passages: "
    return ""


@lru_cache
def get_embeddings():
    from langchain_huggingface import HuggingFaceEmbeddings
    model = get_settings().embedding_model
    prompt = query_prompt(model)

    def build(local_only: bool):
        return HuggingFaceEmbeddings(model_name=model, model_kwargs={"local_files_only": local_only},
                                     encode_kwargs={"normalize_embeddings": True},
                                     query_encode_kwargs={"normalize_embeddings": True, **({"prompt": prompt} if prompt else {})})
    try:                       # cached copy first: checking the Hub for every file takes a minute on a slow link
        return build(True)
    except Exception:
        log.info("Embedding model %s not cached; downloading", model)
        return build(False)


TEXT_KEY = "text"            # where LangChain's Pinecone store keeps a chunk's text in its metadata
BACKENDS = ("local", "pinecone", "memory")


def backend() -> str:
    """VECTOR_STORE: local, pinecone or memory; auto = pinecone when PINECONE_API_KEY is set, else memory."""
    s = get_settings()
    v = (s.vector_store or "auto").strip().lower()
    if v == "auto":
        return "pinecone" if s.pinecone_api_key else "memory"
    if v not in BACKENDS:
        raise ValueError(f"VECTOR_STORE must be one of auto, {', '.join(BACKENDS)}; got {s.vector_store!r}")
    return v


def is_pinecone() -> bool:
    return backend() == "pinecone"


def is_persistent() -> bool:
    """The store keeps its vectors across restarts (Pinecone, or the local file): syncs are incremental."""
    return is_pinecone() or backend() == "local"


def dict_filters() -> bool:
    """The store takes Pinecone-style metadata filters ({"bank": {"$in": [...]}}) rather than Python callables."""
    return is_persistent()


def describe() -> str:
    s = get_settings()
    if is_pinecone():
        return f"Pinecone ({s.pinecone_index_name})"
    if backend() == "local":
        n = len(_vs) if _vs is not None and hasattr(_vs, "__len__") else None
        return f"Local file ({s.vector_index_path.name}" + (f", {n:,} vectors)" if n is not None else ")")
    return "In-memory"


def _reload_uploads(vs, rows=None):
    from app.services import audit
    s = get_settings()
    for row in audit.list_policy_docs() if rows is None else rows:
        path = s.upload_dir / f"{row['sha']}{row['ext']}"
        if not path.exists():
            continue
        try:
            docs = load_and_chunk(path, source_name=row["filename"], lender=row["lender"], loan_type=row["loan_type"])
            vs.add_documents(docs, ids=chunk_ids(row["sha"], len(docs)))
        except Exception:
            log.exception("Could not reload uploaded policy %s", row["filename"])


def _seed_local(vs):
    """The policy texts in KB_DIR and uploaded policy documents (the Urban Money folder is synced separately):
    added once, under the same ids ingest_sample_kb.py and the upload endpoint use in Pinecone."""
    s = get_settings()
    chunks = load_directory(s.kb_dir) if s.kb_dir.is_dir() else []
    ids = [f"kb-{c.metadata['source']}-{i}" for i, c in enumerate(chunks)]
    if chunks and not vs.has_all(ids):
        vs.add_documents(chunks, ids=ids)
    from app.services import audit
    for row in audit.list_policy_docs():
        if not vs.has_all(chunk_ids(row["sha"], row["chunks"] or 0)):
            _reload_uploads(vs, [row])
    vs.flush()


def _local():
    from app.rag.localvectors import LocalVectorStore
    s = get_settings()
    vs = LocalVectorStore(s.vector_index_path, embed_query=lambda q: _query_vector(q),
                          embed_documents=lambda texts: get_embeddings().embed_documents(texts),
                          model=s.embedding_model, dim=s.embedding_dim)
    try:
        _seed_local(vs)
    except Exception:
        log.exception("Could not add the policy texts / uploads to the local vector index")
    return vs


def _build():
    s = get_settings()
    if backend() == "local":
        return _local()
    if is_pinecone():
        from pinecone import Pinecone, ServerlessSpec
        from langchain_pinecone import PineconeVectorStore
        pc = Pinecone(api_key=s.pinecone_api_key)
        if s.pinecone_index_name not in [i["name"] for i in pc.list_indexes()]:
            pc.create_index(name=s.pinecone_index_name, dimension=s.embedding_dim, metric="cosine",
                            spec=ServerlessSpec(cloud="aws", region="us-east-1"))
            while not pc.describe_index(s.pinecone_index_name).status["ready"]:
                time.sleep(1)
        return PineconeVectorStore(index=pc.Index(s.pinecone_index_name), embedding=get_embeddings(),
                                   namespace=s.pinecone_namespace)
    from langchain_core.vectorstores import InMemoryVectorStore
    from app.services import knowledge_base
    log.warning("PINECONE_API_KEY not set: building in-memory KB from the Urban Money folder, %s and uploads", s.kb_dir)
    vs = InMemoryVectorStore(get_embeddings())
    vs.add_documents(load_directory(s.kb_dir))
    _reload_uploads(vs)
    try:
        knowledge_base.sync(vs)
    except Exception:
        log.exception("Urban Money knowledge base could not be loaded")
    return vs


def get_vectorstore():
    """Built once; concurrent first callers wait for the same build instead of building twice."""
    global _vs
    if _vs is None:
        with _build_lock:
            if _vs is None:
                _vs = _build()
    return _vs


def chunk_ids(sha: str, n: int) -> List[str]:
    return [f"{sha[:16]}-{i}" for i in range(n)]


def add_documents(docs, ids: Optional[List[str]] = None) -> int:
    get_vectorstore().add_documents(docs, ids=ids)
    return len(docs)


def delete_documents(ids: List[str]):
    for i in range(0, len(ids), 1000):                 # Pinecone deletes at most 1000 ids per call
        get_vectorstore().delete(ids=ids[i:i + 1000])


def flush():
    """Save the local vector index after changes (no-op for Pinecone and the in-memory store)."""
    vs = _vs
    if vs is not None and hasattr(vs, "flush"):
        try:
            vs.flush()
        except Exception:
            log.exception("Could not save the local vector index; the next sync re-indexes what is missing")


_search_pool = None
_pool_lock = threading.Lock()
# Vector searches that timed out or failed during the current retrieval: retrieval.retrieve collects them, so an
# outage is not reported as "not found" (worker threads get a copy of the context that shares the same list).
issues: contextvars.ContextVar = contextvars.ContextVar("vector_issues", default=None)
timeout_scale: contextvars.ContextVar = contextvars.ContextVar("vector_timeout_scale", default=1.0)


def note_issue(kind: str):
    got = issues.get()
    if got is not None:
        got.append(kind)


@lru_cache(maxsize=512)
def _query_vector(query: str) -> tuple:
    """One embedding per query text: a question's primary, other-sources and bank-scoped searches share it."""
    return tuple(get_embeddings().embed_query(query))


def _scored(vs, query: str, k: int, flt):
    """Similarity search bounded by VECTOR_TIMEOUT_S: a slow vector store must not hold up the answer; the keyword
    search still runs, and the timeout is logged. Measured 2026-10-12: a Pinecone query takes 0.3-0.6 s on a warm
    connection and about 2 s on a new one, but now and then every query in flight stalls for 8-45 s at once
    (repeating the request stalls too, so it is not retried)."""
    global _search_pool
    timeout = get_settings().vector_timeout_s * timeout_scale.get()
    try:
        if not timeout or not is_pinecone():
            return vs.similarity_search_with_score(query, k=k, filter=flt)
        if _search_pool is None:
            from concurrent.futures import ThreadPoolExecutor
            with _pool_lock:
                # Shared by every user, and the timeout counts time spent queued: too few threads under load
                # means searches silently time out and answers come from keyword search alone.
                _search_pool = _search_pool or ThreadPoolExecutor(get_settings().vector_search_threads,
                                                                  thread_name_prefix="vector")
        if hasattr(vs, "similarity_search_by_vector_with_score"):      # Pinecone: embedded with get_embeddings()
            call = vs.similarity_search_by_vector_with_score, list(_query_vector(query))
        else:
            call = vs.similarity_search_with_score, query
        return _search_pool.submit(call[0], call[1], k=k, filter=flt).result(timeout=timeout)
    except TimeoutError:
        log.warning("Vector search took longer than %ss; answering from keyword search", timeout)
        note_issue("timeout")
        return []
    except Exception:
        log.exception("Vector search failed")
        note_issue("error")
        return []


def _active_only(docs):
    """Drop Urban Money chunks that are not from a document's ACTIVE version (archived / disabled / stale)."""
    try:
        from app.services import kb_versions
        active = kb_versions.active_versions()
    except Exception:
        log.exception("Could not read active document versions")
        return docs
    out = []
    for d in docs:
        m = d.metadata
        if m.get("status") and m["status"] != "ACTIVE":
            continue
        if m.get("sha") and active.get(m.get("source")) != m["sha"]:
            continue
        out.append(d)
    return out


def search(query: str, loan_type: Optional[str] = None, lenders: Optional[List[str]] = None, k: int = 6):
    """Hybrid search. Urban Money chunks (primary KB) first, then policy text restricted to the case's loan
    type (plus untagged uploads) and, optionally, lenders."""
    from app.services.knowledge_base import CORPUS, keyword_search, lexical_search
    vs = get_vectorstore()
    types = [loan_type, "Unknown"] if loan_type else None
    # Urban Money documents are not tagged by lender / loan type, so those filters do not apply; lender
    # names steer the query instead.
    um_query = f"{query} {' '.join(lenders)}" if lenders else query
    if dict_filters():
        flt = {}
        if types: flt["loan_type"] = {"$in": types}
        if lenders: flt["lender"] = {"$in": lenders}
        primary = _scored(vs, um_query, k, {"corpus": CORPUS})
        others = _scored(vs, query, k, flt or None)
    else:
        def keep(d):
            m = d.metadata
            return (m.get("corpus") != CORPUS and (not types or m.get("loan_type") in types)
                    and (not lenders or m.get("lender") in lenders))
        primary = _scored(vs, um_query, k, lambda d: d.metadata.get("corpus") == CORPUS)
        others = _scored(vs, query, k, keep)

    vector = [d for _, d in sorted([(s + PRIMARY_BOOST, d) for d, s in primary] +
                                   [(s + (PRIMARY_BOOST if d.metadata.get("corpus") == CORPUS else 0), d)
                                    for d, s in others], key=lambda x: -x[0])]
    # Reciprocal-rank fusion of exact-term hits, BM25 word hits (Urban Money only) and embedding hits.
    fused, docs = {}, {}
    for weight, hits in ((2.0, keyword_search(um_query, k)), (1.0, lexical_search(um_query, k)), (1.0, vector)):
        for rank, d in enumerate(hits):
            key = d.page_content
            fused[key] = fused.get(key, 0.0) + weight / (RRF_K + rank)
            docs.setdefault(key, d)
    ranked = _active_only([docs[key] for key in sorted(fused, key=lambda x: -fused[x])])
    if lenders:      # the matched lenders' own policy text must not be crowded out
        own = [d for d, _ in others if d.metadata.get("lender") in lenders][:(k + 1) // 2]
        ranked = own + [d for d in ranked if d not in own]
    return ranked[:k]
