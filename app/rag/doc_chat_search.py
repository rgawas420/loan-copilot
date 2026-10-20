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
import re
from dataclasses import dataclass
from typing import List, Sequence, Tuple

from app.rag import attachment_search as base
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


def _load(row: dict):
    folder = store.file_dir(row)
    return base.load(str(folder / INDEX))


def _exact(question: str, docs) -> List[Tuple[int, int]]:
    """(doc, chunk) of the chunks holding a code or number the question names: a term with a digit, of three or more
    characters, found in at most EXACT_MAX_CHUNKS chunks."""
    codes = {w for w in base._terms(question) if len(w) >= 3 and any(ch.isdigit() for ch in w)}
    if not codes:
        return []
    found = {w: [] for w in codes}
    for d, (_, chunks, _) in enumerate(docs):
        for i, c in enumerate(chunks):
            terms = set(base._terms(c["label"] + " " + c["text"]))
            for w in codes & terms:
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
        chunks, vecs = _load(f)
        if chunks:
            docs.append((f, chunks, vecs))
    if not docs:
        return []
    total = sum(_size(chunks) for _, chunks, _ in docs)
    if total <= budget:                                   # small documents: send everything
        return [Passage(f["id"], f["name"], c["label"], c["text"], i) for f, chunks, _ in docs for i, c in enumerate(chunks)]
    queries = [question, *[v for v in variants if v and v != question]]
    cands = []                                            # (doc index, chunk index)
    if base.is_summary(question):
        share = budget // len(docs)
        for d, (f, chunks, vecs) in enumerate(docs):
            cands += [(d, i) for i in base.select(question, chunks, vecs, share)]
        ranked = [(1.0, d, i) for d, i in cands]
    else:
        for d, (f, chunks, vecs) in enumerate(docs):
            lists = [base.candidates(q, chunks, vecs, PER_FILE_CANDIDATES) for q in queries]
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
        more = [[(d, i) for i in base.candidates(question, chunks, vecs, budget // 500)]
                for d, (_, chunks, vecs) in enumerate(docs)]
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
