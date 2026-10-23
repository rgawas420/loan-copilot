"""Document Chat search: the passages of a chat's own documents that answer one question.

Only the files linked to the chat, owned by its user and ready are searched (the caller passes them from
app/services/doc_chat_store.session_files). The knowledge base is never searched here.

  - When everything the chat holds fits the budget, it is all sent, as ChatGPT or Claude would read it: no search,
    so summaries, "list every condition" and questions worded unlike the text all see the whole document. The
    budget is the admin's "document text per question" (DOC_CHAT_CONTEXT_CHARS); BUDGET_CHARS is the small one
    used when the AI provider refuses a request that large, or the user's plan allowance cannot cover it.
  - Otherwise each document is ranked on its own: keyword (BM25), plus embeddings when it has an index, for the
    question and for other wordings of it (written by a fast model, app/rag/doc_chat_answer.py); the best
    candidates of every document are reranked together and the best ones that fit the budget are kept. Budget
    still left goes to the rest of those passages' pages and tables, then to further search matches, so a large
    budget is used on a large file.
  - A comparison ("compare", "difference", "both", "each document" ...) keeps at least the two best passages of
    every document, so none is left out of the answer.
  - A summary takes passages spread over each document.
  - A code or number the question names ("scheme QX-12016", an account number) keeps the passages that contain it:
    the reranker cannot tell such codes apart and would otherwise rank a neighbour's figures above them.
Duplicate passages (the same text in two files) are sent once. Each passage carries its file and its page /
sheet label for the citation."""
import os
import re
import threading
from collections import OrderedDict
from dataclasses import dataclass
from typing import List, Sequence, Tuple

from app.rag import attachment_search as base, doc_memory
from app.services import doc_chat_store as store
from app.services.doc_chat_process import INDEX

BUDGET_CHARS = 12000             # the fallback when the provider or the plan refuses the full text (and the benchmark's)
PER_FILE_CANDIDATES = 15        # reranked per file (the reranker is the slow part on CPU)
VARIANT_CANDIDATES = 5           # reranked per file for each other wording of the question
NEIGHBOUR_RADIUS = 3             # chunks either side of a chosen passage, on its page / in its table, while budget is left
COMPARE_MIN_PER_FILE = 2
_ROWS = re.compile(r" · rows \d+[–-]\d+$")
EXACT_MAX_CHUNKS = 3             # a code found in more chunks than this is not distinctive enough to pin
_COMPARE = re.compile(r"\b(compare|comparison|difference|differ|versus|vs\.?|both|each (document|file|one)|"
                      r"all (the )?(documents|files)|between)\b", re.I)


@dataclass
class Passage:
    file_id: str
    file: str                        # the file name
    label: str                       # "Page 30", "Sheet: LAP"
    text: str
    order: int                       # position in its file
    score: float = 0.0


class Index:
    """A file's chunks and vectors as read from disk, with their keyword statistics (made on first use)."""

    def __init__(self, chunks, vecs):
        self.chunks, self.vecs, self._terms = chunks, vecs, None
        self.size = _size(chunks or [])

    @property
    def terms(self) -> base.Terms:
        if self._terms is None:
            self._terms = base.Terms(base.chunk_texts(self.chunks or []))
        return self._terms


# A question reads a file's index several times (its size, the search, the row match, the coverage), and the next
# question on the same files reads it again: the most recent indexes are kept in memory (at most CACHE_INDEXES files
# and CACHE_CHARS characters of text; the keyword statistics take about ten times the text), keyed by their files'
# modification times (a file read again gets a new entry), and forgotten with the file (app/rag/doc_memory.py).
CACHE_INDEXES = 32
CACHE_CHARS = 8_000_000
_indexes: "OrderedDict[tuple, Index]" = OrderedDict()
_indexes_lock = threading.Lock()


def _stamp(p: str):
    try:
        st = os.stat(p)
        return st.st_mtime_ns, st.st_size
    except OSError:
        return None


def index(row: dict) -> Index:
    base_path = str(store.file_dir(row) / INDEX)
    key = (base_path, _stamp(f"{base_path}.chunks.json"), _stamp(f"{base_path}.vec.npy"))
    with _indexes_lock:
        got = _indexes.get(key)
        if got is not None:
            _indexes.move_to_end(key)
            return got
    got = Index(*base.load(base_path))
    if got.chunks and key[1] is not None and got.size <= CACHE_CHARS:
        with _indexes_lock:
            _indexes[key] = got
            while len(_indexes) > CACHE_INDEXES or sum(x.size for x in _indexes.values()) > CACHE_CHARS:
                _indexes.popitem(last=False)
        doc_memory.remember(_indexes, key, row["id"])
    return got


def _load(row: dict):
    ix = index(row)
    return ix.chunks, ix.vecs


def _index_of(row: dict) -> Index:
    """The file's Index with its keyword statistics: the cached one when _load gave the cached chunks."""
    chunks, vecs = _load(row)
    with _indexes_lock:
        for x in _indexes.values():
            if x.chunks is chunks:
                return x
    return Index(chunks, vecs)


def _exact(question: str, docs) -> List[Tuple[int, int]]:
    """(doc, chunk) of the chunks holding a code or number the question names: a term with a digit, of three or more
    characters, found in at most EXACT_MAX_CHUNKS chunks."""
    codes = {w for w in base._terms(question) if len(w) >= 3 and any(ch.isdigit() for ch in w)}
    if not codes:
        return []
    found = {w: [] for w in codes}
    for d, doc in enumerate(docs):                        # (file, chunks, vecs[, Index])
        ix = doc[3] if len(doc) > 3 else Index(doc[1], None)
        for i, tf in enumerate(ix.terms.tf):
            for w in codes.intersection(tf):
                found[w].append((d, i))
    return list(dict.fromkeys(x for hits in found.values() if len(hits) <= EXACT_MAX_CHUNKS for x in hits))


def _size(chunks) -> int:
    return sum(len(c["text"]) + len(c["label"]) + 8 for c in chunks)


def text_chars(files: List[dict]) -> int:
    """Characters these files send when sent whole (what search() compares with its budget)."""
    return sum(_size(_load(f)[0] or []) for f in files)


def _table(label: str) -> str:
    """A chunk's page / sheet without its row span: the chunks of one table share it."""
    return _ROWS.sub("", label or "")


def search(question: str, files: List[dict], budget: int = BUDGET_CHARS, variants: Sequence[str] = ()) -> List[Passage]:
    """Passages for the question from these files, grouped by file in file order, in document order.
    variants: other wordings of the question (the words a loan document would use); their keyword and embedding
    matches join the candidates, and the reranker still judges every candidate against the question as asked."""
    docs = []
    for f in files:
        ix = _index_of(f)
        if ix.chunks:
            docs.append((f, ix.chunks, ix.vecs, ix))
    if not docs:
        return []
    total = sum(ix.size for *_, ix in docs)
    if total <= budget:                                   # small documents: send everything
        return [Passage(f["id"], f["name"], c["label"], c["text"], i) for f, chunks, *_ in docs for i, c in enumerate(chunks)]
    queries = [question, *[v for v in variants if v and v != question]]
    # Each wording is embedded once for all the files (only when a file has vectors).
    qvecs = {q: base.query_vector(q) for q in queries} \
        if not base.is_summary(question) and any(vecs is not None for _, _, vecs, _ in docs) else {}
    cands = []                                            # (doc index, chunk index)
    if base.is_summary(question):
        share = budget // len(docs)
        for d, (f, chunks, vecs, _) in enumerate(docs):
            cands += [(d, i) for i in base.select(question, chunks, vecs, share)]
        ranked = [(1.0, d, i) for d, i in cands]
    else:
        for d, (f, chunks, vecs, ix) in enumerate(docs):
            lists = [base.candidates(q, chunks, vecs, PER_FILE_CANDIDATES, ix.terms, qvecs.get(q)) for q in queries]
            cands += [(d, i) for i in base._rrf(*lists)[:PER_FILE_CANDIDATES + VARIANT_CANDIDATES * (len(queries) - 1)]]
        texts = [docs[d][1][i]["label"] + "\n" + docs[d][1][i]["text"] for d, i in cands]
        scores = base.rerank_scores(question, texts) or [1.0 / (1 + n) for n in range(len(cands))]
        ranked = sorted(((sc, d, i) for sc, (d, i) in zip(scores, cands)), key=lambda x: -x[0])
    picked, used, seen, chosen = [], 0, set(), set()

    def take(sc, d, i) -> bool:
        nonlocal used
        c = docs[d][1][i]
        key = re.sub(r"\s+", " ", c["text"]).strip().lower()
        size = len(c["text"]) + len(c["label"]) + 8
        if (d, i) in chosen or key in seen or used + size > budget:
            return False
        picked.append((sc, d, i))
        chosen.add((d, i))
        seen.add(key)
        used += size
        return True

    score_of = {(d, i): sc for sc, d, i in ranked}
    for d, i in _exact(question, docs):
        take(score_of.get((d, i), 1.0), d, i)
    if len(docs) > 1 and _COMPARE.search(question or ""):
        for d in range(len(docs)):
            for sc, dd, i in [r for r in ranked if r[1] == d][:COMPARE_MIN_PER_FILE]:
                take(sc, dd, i)
    for sc, d, i in ranked:
        take(sc, d, i)
    if not base.is_summary(question):
        # Budget left: the rest of each chosen passage's page or table first (a condition or a table that runs on
        # into the next chunk arrives whole), nearest first, best passages first; then further search matches.
        seeds = list(picked)
        for r in range(1, NEIGHBOUR_RADIUS + 1):
            for sc, d, i in seeds:
                for j in (i - r, i + r):
                    if 0 <= j < len(docs[d][1]) and _table(docs[d][1][j]["label"]) == _table(docs[d][1][i]["label"]):
                        take(sc * 0.5, d, j)
        more = [[(d, i) for i in base.candidates(question, chunks, vecs, budget // 500, ix.terms, qvecs.get(question))]
                for d, (_, chunks, vecs, ix) in enumerate(docs)]
        for n in range(max(len(m) for m in more)):        # file by file in turn, so no file is crowded out
            for m in more:
                if n < len(m):
                    take(0.0, *m[n])
    picked.sort(key=lambda x: (x[1], x[2]))
    return [Passage(docs[d][0]["id"], docs[d][0]["name"], docs[d][1][i]["label"], docs[d][1][i]["text"], i, sc)
            for sc, d, i in picked]


PAGE_MAX_CHARS = 30000


def page(row: dict, order: int) -> dict:
    """The whole page (or section, or block of sheet rows) holding a cited passage: the run of chunks around
    chunk `order` that share its label, and the chunks just before and after it, to page through the file."""
    chunks, _ = _load(row)
    if not chunks or not 0 <= order < len(chunks):
        raise IndexError(order)
    label = chunks[order]["label"]
    lo = hi = order
    while lo > 0 and chunks[lo - 1]["label"] == label and order - lo < 40:
        lo -= 1
    while hi + 1 < len(chunks) and chunks[hi + 1]["label"] == label and hi - order < 40:
        hi += 1
    parts, used = [], 0
    for i in range(lo, hi + 1):
        if used > PAGE_MAX_CHARS and i > order:
            hi = i - 1
            break
        parts.append({"order": i, "text": chunks[i]["text"]})
        used += len(chunks[i]["text"])
    return {"file_id": row["id"], "file": row["name"], "label": label, "parts": parts,
            "prev": lo - 1 if lo > 0 else None, "next": hi + 1 if hi + 1 < len(chunks) else None}


def full_text(row: dict) -> str:
    """A file's whole extracted text (for the app's own statement / financials analysis)."""
    p = store.file_dir(row) / "text.txt"
    return p.read_text(encoding="utf-8") if p.exists() else ""
