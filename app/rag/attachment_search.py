"""Search inside an uploaded file, so a question about page 30 of a long upload finds page 30.

A file whose text fits the prompt budget is sent whole, as before. A longer one is split once, at upload, into
chunks that keep their page / sheet / section label, and the chunks are embedded with the app's local
embedding model (no AI cost); both are stored next to the upload and expire with it (app/services/
attachments.py). At each question the chunks are ranked by keyword (BM25) and by embedding, fused, reranked
with the app's reranker, and the best ones that fit the budget are sent in document order, each with its label.
A request for a summary gets chunks spread over the whole document instead of the closest matches."""
import json
import logging
import math
import re
from collections import Counter
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

from app.rag import spelling

log = logging.getLogger(__name__)

BUDGET_CHARS = 12000             # characters of one upload sent with a question (as before the search)
CHUNK_CHARS = 1000
CANDIDATES = 30                  # fused candidates the reranker scores
_SUMMARY = re.compile(r"\b(summari[sz]e|summary|overview|gist|brief|key points|what is (this|the) (doc|document|file)|"
                      r"explain (this|the) (doc|document|file))\b", re.I)
_STOP = {"the", "and", "for", "with", "this", "that", "from", "what", "which", "are", "was", "were", "has", "have",
         "how", "does", "did", "can", "per", "its", "into", "about", "give", "tell", "show", "please"}


# ------------------------------------------------------------------ chunks
def _split(text: str, size: int = CHUNK_CHARS) -> List[str]:
    """Pieces of about `size` characters, cut at line ends (a table row is never split)."""
    out, cur = [], []
    for line in (text or "").splitlines():
        if cur and sum(len(x) + 1 for x in cur) + len(line) > size:
            out.append("\n".join(cur))
            cur = []
        cur.append(line)
    if cur and "\n".join(cur).strip():
        out.append("\n".join(cur))
    return [p for p in (x.strip() for x in out) if p]


def chunks_from_parts(parts) -> List[dict]:
    """Chunks of extracted parts (app/services/ingestion.py): each keeps its label ("Page 30", "Sheet: LAP"), and
    a table's chunks repeat its title rows so each can be read on its own."""
    out = []
    for p in parts:
        label = " · ".join(x for x in (getattr(p, "label", ""), getattr(p, "heading", "")) if x)[:74]
        if getattr(p, "ocr", False):                     # read from a scanned page: figures may be misread
            label = f"{label} · OCR" if label else "OCR"
        if getattr(p, "text", ""):
            out += [{"label": label, "text": piece} for piece in _split(p.text)]
        rows = getattr(p, "rows", None) or []
        if rows:                                          # whole rows per chunk, labelled with their row numbers
            head = (getattr(p, "context", "") or "").strip()
            size, start, cur = CHUNK_CHARS - len(head), 0, []
            for n, row in enumerate(rows):
                if cur and sum(len(x) + 1 for x in cur) + len(row) > size:
                    out.append(_rows_chunk(label, head, cur, start))
                    start, cur = n, []
                cur.append(row)
            if cur:
                out.append(_rows_chunk(label, head, cur, start))
    return out


def _rows_chunk(label: str, head: str, rows: List[str], start: int) -> dict:
    span = f"rows {start + 1}–{start + len(rows)}"
    body = "\n".join(rows)
    return {"label": f"{label} · {span}" if label else span.capitalize(),
            "text": (head + "\n" + body).strip() if head else body}


def chunks_from_text(text: str) -> List[dict]:
    """Chunks of plain extracted text, labelled by the "Page N" / "Sheet: X" lines it carries."""
    out, label, buf = [], "", []

    def flush():
        if buf:
            out.extend({"label": label, "text": piece} for piece in _split("\n".join(buf)))
            buf.clear()

    for line in (text or "").splitlines():
        if re.fullmatch(r"\s*(Page \d+|Sheet: .{1,60}|Table \d+)\s*", line):
            flush()
            label = line.strip()
            continue
        buf.append(line)
    flush()
    return out


def build(path_base: Path, chunks: List[dict]) -> bool:
    """Store the chunks and their embeddings at path_base (.chunks.json, .vec.npy). False when the embeddings
    could not be made (the keyword search still works from the chunks)."""
    Path(f"{path_base}.chunks.json").write_text(json.dumps(chunks, ensure_ascii=False), encoding="utf-8")
    try:
        import numpy as np
        from app.rag.vectorstore import get_embeddings
        vecs = get_embeddings().embed_documents([c["text"] for c in chunks])
        np.save(Path(f"{path_base}.vec.npy"), np.asarray(vecs, dtype=np.float16))
        return True
    except Exception as e:
        log.warning("Could not embed an upload's chunks (keyword search only): %s", type(e).__name__)
        return False


def load(path_base: Optional[str]):
    """(chunks, vectors or None) stored for an upload, or (None, None)."""
    if not path_base:
        return None, None
    base = Path(path_base)
    try:
        chunks = json.loads(Path(f"{base}.chunks.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, None
    vecs = None
    try:
        import numpy as np
        if Path(f"{base}.vec.npy").exists():
            vecs = np.load(Path(f"{base}.vec.npy")).astype("float32")
            vecs = vecs if len(vecs) == len(chunks) else None
    except Exception:
        vecs = None
    return chunks, vecs


# ------------------------------------------------------------------ ranking
def _terms(text: str) -> List[str]:
    return [w for w in re.findall(r"[a-z0-9]+", (text or "").lower()) if w not in _STOP and (len(w) > 2 or w.isdigit())]


class Terms:
    """The keyword statistics of a list of texts (each one's word counts, and how many texts hold each word), worked
    out once: a file searched with several wordings of a question, or asked about again, is not re-tokenised."""

    def __init__(self, docs: Sequence[str]):
        self.tf = [Counter(_terms(d)) for d in docs]
        self.lens = [sum(c.values()) for c in self.tf]
        self.n = len(self.tf) or 1
        self.avg = sum(self.lens) / self.n or 1
        self.df = Counter(w for c in self.tf for w in c)


def chunk_texts(chunks: List[dict]) -> List[str]:
    """What the keyword search and the reranker read of each chunk: its label, then its text."""
    return [c["label"] + "\n" + c["text"] for c in chunks]


def _bm25(query: str, docs: Sequence[str], k1: float = 1.5, b: float = 0.75, terms: Optional[Terms] = None) -> List[float]:
    t = terms or Terms(docs)
    q = list(dict.fromkeys(_terms(query)))
    idf = {w: math.log(1 + (t.n - t.df[w] + 0.5) / (t.df[w] + 0.5)) for w in q if t.df[w]}
    out = []
    for tf, ln in zip(t.tf, t.lens):
        s = 0.0
        for w, wi in idf.items():
            f = tf.get(w)
            if f:
                s += wi * f * (k1 + 1) / (f + k1 * (1 - b + b * ln / t.avg))
        out.append(s)
    return out


# Loan documents and partners name the same thing differently ("close the loan early" / "foreclosure"). A question
# word (or phrase) from a group adds the group's other words to the keyword search only; the embedding search and
# the reranker still read the question as asked.
SYNONYMS = [
    ({"foreclosure", "foreclose", "preclosure", "prepayment", "prepay", "prepaying"},
     r"close\w* (?:\w+ ){0,3}early|repay\w* early|pay\w* off early|early (?:closure|repayment)"),
    ({"roi", "interest"}, r"rate of interest|interest rate"),
    ({"ltv", "margin"}, r"loan[- ]to[- ]value|how much (?:of the )?(?:property|value)"),
    ({"processing", "fee", "fees", "charges", "charge"}, r"\bpf\b"),
    ({"cibil", "bureau"}, r"credit score|cibil score"),
    ({"foir", "obligation", "obligations"}, r"emi to income|existing emis?"),
    ({"tenure", "tenor"}, r"how long|repayment period|loan term"),
    ({"age", "aged", "retirement"}, r"age (?:cap|limit)|how old|older"),
    ({"stamp", "duty", "registration", "registering", "register"}, r"government fees?"),
    ({"bounce", "bounced", "dishonour", "dishonor", "returned"}, None),
    ({"penal", "penalty", "late"}, r"late payment"),
    ({"turnover", "sales", "revenue", "receipts"}, None),
    ({"moratorium", "holiday"}, r"emi holiday"),
]


def expand(question: str) -> str:
    """The question plus the other words of every synonym group it touches (keyword search only)."""
    words, low = set(_terms(question)), (question or "").lower()
    extra = []
    for group, phrase in SYNONYMS:
        if words & group or (phrase and re.search(phrase, low)):
            extra += sorted(group - words)
    return f"{question} {' '.join(extra)}" if extra else question


def _rrf(*rankings: List[int], k: int = 60) -> List[int]:
    score = Counter()
    for r in rankings:
        for pos, i in enumerate(r):
            score[i] += 1 / (k + pos + 1)
    return [i for i, _ in score.most_common()]


def is_summary(question: str) -> bool:
    return bool(_SUMMARY.search(spelling.fix(question or "")))


def query_vector(question: str):
    """The question's embedding (float32), or None when the embedding model fails."""
    try:
        import numpy as np
        from app.rag.vectorstore import get_embeddings
        return np.asarray(get_embeddings().embed_query(question), dtype="float32")
    except Exception as e:
        log.warning("Embedding a question failed (keyword only): %s", type(e).__name__)
        return None


def candidates(question: str, chunks: List[dict], vecs=None, k: int = CANDIDATES, terms: Optional[Terms] = None,
               qvec=None) -> List[int]:
    """The k most promising chunks: keyword (BM25) and embedding rankings fused (keyword only without vectors).
    terms: the chunks' keyword statistics and qvec: the question's embedding, when the caller already has them."""
    kw = _bm25(expand(question), [] if terms else chunk_texts(chunks), terms=terms)
    rankings = [[i for i in sorted(range(len(chunks)), key=lambda i: -kw[i]) if kw[i] > 0]]
    q = (qvec if qvec is not None else query_vector(question)) if vecs is not None else None
    if q is not None:                                     # (a failed embedding was logged by query_vector)
        try:
            import numpy as np
            rankings.append([int(i) for i in np.argsort(-(vecs @ q))])
        except Exception as e:
            log.warning("Embedding search over a document failed (keyword only): %s", type(e).__name__)
    return _rrf(*rankings)[:k] or list(range(min(len(chunks), k)))


def rerank_scores(question: str, texts: List[str]) -> Optional[List[float]]:
    """The app's reranker scores (0..1), or None when it is off or fails."""
    try:
        from app.rag import rerank
        scores, _ = rerank.score(question, texts)
        return scores if scores and scores[0] is not None else None
    except Exception as e:
        log.warning("Reranking passages failed: %s", type(e).__name__)
        return None


def select(question: str, chunks: List[dict], vecs=None, budget: int = BUDGET_CHARS) -> List[int]:
    """Indexes of the chunks to send, in document order."""
    if not chunks:
        return []
    if is_summary(question):                              # spread over the whole document
        per = max(1, sum(len(c["text"]) for c in chunks) // budget + 1)
        order = list(range(0, len(chunks), per))
    else:
        fused = candidates(question, chunks, vecs)
        scores = rerank_scores(question, [chunks[i]["label"] + "\n" + chunks[i]["text"] for i in fused])
        order = [i for _, i in sorted(zip(scores, fused), key=lambda x: -x[0])] if scores else fused
    picked, used = [], 0
    for i in order:
        size = len(chunks[i]["text"]) + len(chunks[i]["label"]) + 8
        if used + size > budget:
            continue
        picked.append(i)
        used += size
    return sorted(picked)


def context(question: str, text: str, index_base: Optional[str] = None, budget: int = BUDGET_CHARS) -> Tuple[str, bool]:
    """(the text to send for one upload, whether it was searched). A file that fits the budget is sent whole."""
    if len(text or "") <= budget:
        return text or "", False
    chunks, vecs = load(index_base)
    if not chunks:
        chunks, vecs = chunks_from_text(text), None    # an upload made before the index existed
    keep = select(question, chunks, vecs, budget)
    parts, last = [], None
    for i in keep:
        if last is not None and i != last + 1:
            parts.append("…")
        c = chunks[i]
        parts.append((f"({c['label']})\n" if c["label"] else "") + c["text"])
        last = i
    return "\n\n".join(parts), True
