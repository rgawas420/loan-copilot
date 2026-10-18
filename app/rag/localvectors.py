"""Local vector index (VECTOR_STORE=local): the knowledge-base vectors in this process, saved to one file.

Why: a Pinecone query takes 0.3-0.6 s, but now and then every query in flight stalls for 8-45 s at once (measured
2026-10-12), and the answer then falls back to keyword search. The vectors are small (31.5k chunks x 384 floats =
48 MB), so an exact search over all of them takes a few milliseconds here, with no network.

Search: one matrix product of the (normalised) query against every vector = cosine similarity, the same score
Pinecone returns. Filters use Pinecone's syntax ({"corpus": "urban_money", "bank": {"$in": [...]}}), evaluated on
integer-coded metadata columns, so retrieval sends the same filters to either store; a callable (as for
LangChain's in-memory store) also works.

Writes: add_documents / delete change an in-memory snapshot (searches running at the same time keep the snapshot
they started with); flush() saves the file. The file is written to a temporary name and then renamed over the
old one, so a crash or a backup taken during a save never sees half a file. knowledge_base.sync flushes after
its changes, and checks at startup that every chunk it recorded as indexed is in the file (a restored older
backup, or a crash before a save, is repaired by re-indexing just the missing files).

File (numpy .npz): vectors float32 [n, dim]; docs = zlib-compressed JSON [[id, text, metadata], ...]; info = JSON
{format, model, dim, count, saved}. A file made with another embedding model is not used.

Size: about 1.5 KB of vectors per chunk plus its text. Exact search stays under ~50 ms up to about 500k chunks;
beyond that an approximate index (hnswlib / FAISS) is the next step, behind the same methods.
"""
import json
import logging
import os
import threading
import uuid
import zlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np
from langchain_core.documents import Document

log = logging.getLogger(__name__)
FORMAT = 1


class _Snapshot:
    """Immutable view of the index. Writers build a new one; searches keep the one they started with."""

    def __init__(self, ids: List[str], vectors: np.ndarray, texts: List[str], metas: List[dict]):
        self.ids, self.vectors, self.texts, self.metas = ids, vectors, texts, metas
        self.pos = {i: n for n, i in enumerate(ids)}
        self._columns: Dict[str, Tuple[np.ndarray, Dict]] = {}
        self._views = None
        self._lock = threading.Lock()

    @classmethod
    def empty(cls, dim: int) -> "_Snapshot":
        return cls([], np.zeros((0, dim), dtype=np.float32), [], [])

    def column(self, key: str) -> Tuple[np.ndarray, Dict]:
        """(integer code per chunk, value -> code) for one metadata field; a missing value is coded as None."""
        with self._lock:
            got = self._columns.get(key)
            if got is None:
                lookup: Dict = {}
                codes = np.fromiter((lookup.setdefault(_hashable(m.get(key)), len(lookup)) for m in self.metas),
                                    dtype=np.int32, count=len(self.metas))
                got = self._columns[key] = (codes, lookup)
            return got

    def views(self) -> List[Document]:
        with self._lock:
            if self._views is None:
                self._views = [Document(id=i, page_content=t, metadata=m) for i, t, m in zip(self.ids, self.texts, self.metas)]
            return self._views

    def mask(self, flt) -> Optional[np.ndarray]:
        if not flt:
            return None
        if callable(flt):
            return np.fromiter((bool(flt(d)) for d in self.views()), dtype=bool, count=len(self.ids))
        out = np.ones(len(self.ids), dtype=bool)
        for key, cond in flt.items():
            codes, lookup = self.column(key)
            ops = cond if isinstance(cond, dict) else {"$eq": cond}
            for op, val in ops.items():
                vals = val if op in ("$in", "$nin") else [val]
                wanted = [lookup[_hashable(v)] for v in vals if _hashable(v) in lookup]
                hit = np.isin(codes, wanted) if wanted else np.zeros(len(codes), dtype=bool)
                if op in ("$eq", "$in"):
                    out &= hit
                elif op in ("$ne", "$nin"):
                    out &= ~hit
                else:
                    raise ValueError(f"Unsupported filter operator {op}")
        return out


def _hashable(v):
    try:
        hash(v)
        return v
    except TypeError:
        return json.dumps(v, sort_keys=True, default=str)


def _compressed_json(rows: Iterable[tuple]) -> bytes:
    """zlib(json.dumps([[id, text, meta], ...])), encoded one row at a time: building the whole JSON string first
    needs several times the index's size in memory, and ran out of it on a PC with the app running."""
    z = zlib.compressobj(3)
    out = [z.compress(b"[")]
    for n, (i, t, m) in enumerate(rows):
        out.append(z.compress((("," if n else "") + json.dumps([i, t, m], ensure_ascii=False, default=str)).encode()))
    out.append(z.compress(b"]"))
    out.append(z.flush())
    return b"".join(out)


def _normalise(m: np.ndarray) -> np.ndarray:
    m = np.asarray(m, dtype=np.float32)
    if m.ndim == 1:
        m = m[None, :]
    norms = np.linalg.norm(m, axis=1, keepdims=True)
    return m / np.where(norms == 0, 1, norms)


class LocalVectorStore:
    def __init__(self, path: Path, embed_query: Callable[[str], Sequence[float]],
                 embed_documents: Callable[[List[str]], List[List[float]]], model: str, dim: int):
        self.path, self.model, self.dim = Path(path), model, dim
        self._embed_query, self._embed_documents = embed_query, embed_documents
        self._write = threading.RLock()
        self._snap = _Snapshot.empty(dim)
        self._dirty = False
        self._disk_stamp = None
        self.info: dict = {}
        self._load()

    # ------------------------------------------------------------------ persistence
    def _stamp(self):
        try:
            st = self.path.stat()
            return (st.st_mtime_ns, st.st_size, st.st_ino)
        except FileNotFoundError:
            return None

    def refresh_if_changed(self) -> bool:
        """Pick up a completed external import without discarding an in-process sync."""
        with self._write:
            if self._dirty:
                return False
            stamp = self._stamp()
            if stamp is None or stamp == self._disk_stamp:
                return False
            return self._load()

    def _load(self):
        # Capture before opening: a concurrent atomic replacement will be noticed
        # on the next read, even if this load reads the preceding file.
        self._disk_stamp = self._stamp()
        if self._disk_stamp is None:
            log.info("Local vector index %s not found; it is built by the knowledge-base sync", self.path)
            return False
        try:
            with np.load(self.path, allow_pickle=False) as z:
                info = json.loads(bytes(z["info"]).decode())
                if info.get("format") != FORMAT or info.get("model") != self.model or info.get("dim") != self.dim:
                    log.warning("Local vector index %s was made with %s (%s dims); the current model is %s: rebuilding",
                                self.path, info.get("model"), info.get("dim"), self.model)
                    return False
                vectors = np.array(z["vectors"], dtype=np.float32)
                docs = json.loads(zlib.decompress(bytes(z["docs"])).decode())
            if vectors.shape != (len(docs), self.dim):
                raise ValueError(f"expected {(len(docs), self.dim)} vectors, got {vectors.shape}")
            self._snap = _Snapshot([d[0] for d in docs], vectors, [d[1] for d in docs], [d[2] for d in docs])
            self.info = info
            log.info("Local vector index: %d vectors loaded from %s", len(docs), self.path)
            return True
        except Exception:
            log.exception("Local vector index %s could not be read; it is rebuilt by the next sync", self.path)
            return False

    def flush(self) -> bool:
        """Save the index if it changed since the last save. True when a file was written."""
        with self._write:
            if not self._dirty:
                return False
            snap = self._snap
            info = {"format": FORMAT, "model": self.model, "dim": self.dim, "count": len(snap.ids),
                    "saved": datetime.now(timezone.utc).isoformat(timespec="seconds")}
            docs = _compressed_json(zip(snap.ids, snap.texts, snap.metas))
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_name(f".{self.path.name}.{os.getpid()}.tmp")
            try:
                with open(tmp, "wb") as f:
                    np.savez(f, vectors=snap.vectors, docs=np.frombuffer(docs, dtype=np.uint8),
                             info=np.frombuffer(json.dumps(info).encode(), dtype=np.uint8))
                    f.flush()
                    os.fsync(f.fileno())
                    st = os.fstat(f.fileno())
                    saved_stamp = (st.st_mtime_ns, st.st_size, st.st_ino)
                os.replace(tmp, self.path)              # atomic: readers and backups see the old or the new file
            finally:
                tmp.unlink(missing_ok=True)
            self.info, self._dirty = info, False
            self._disk_stamp = saved_stamp
            log.info("Local vector index saved: %d vectors", len(snap.ids))
            return True

    # ------------------------------------------------------------------ writes
    def add_documents(self, documents: List[Document], ids: Optional[List[str]] = None, **_) -> List[str]:
        if not documents:
            return []
        ids = list(ids) if ids else [d.id or str(uuid.uuid4()) for d in documents]
        vectors = self._embed_documents([d.page_content for d in documents])
        self.add_vectors(ids, vectors, [d.page_content for d in documents], [dict(d.metadata) for d in documents])
        return ids

    def add_vectors(self, ids: Sequence[str], vectors, texts: Sequence[str], metas: Sequence[dict]):
        """Insert or replace (upsert, as Pinecone does) chunks whose vectors are already known."""
        vectors = _normalise(vectors)
        if vectors.shape != (len(ids), self.dim) or len(texts) != len(ids) or len(metas) != len(ids):
            raise ValueError(f"expected {len(ids)} vectors of {self.dim} dims with texts and metadata")
        last = {i: n for n, i in enumerate(ids)}                  # a repeated id in one batch: the last one wins
        keep_new = sorted(last.values())
        with self._write:
            self.refresh_if_changed()
            old = self._snap
            keep_old = [n for n, i in enumerate(old.ids) if i not in last]
            self._snap = _Snapshot([old.ids[n] for n in keep_old] + [ids[n] for n in keep_new],
                                   np.vstack([old.vectors[keep_old], vectors[keep_new]]),
                                   [old.texts[n] for n in keep_old] + [texts[n] for n in keep_new],
                                   [old.metas[n] for n in keep_old] + [dict(metas[n]) for n in keep_new])
            self._dirty = True

    def delete(self, ids: Optional[Iterable[str]] = None, **_) -> bool:
        drop = set(ids or [])
        with self._write:
            self.refresh_if_changed()
            old = self._snap
            keep = [n for n, i in enumerate(old.ids) if i not in drop]
            if len(keep) != len(old.ids):
                self._snap = _Snapshot([old.ids[n] for n in keep], old.vectors[keep],
                                       [old.texts[n] for n in keep], [old.metas[n] for n in keep])
                self._dirty = True
        return True

    # ------------------------------------------------------------------ reads
    def __len__(self) -> int:
        self.refresh_if_changed()
        return len(self._snap.ids)

    def has_all(self, ids: Iterable[str]) -> bool:
        self.refresh_if_changed()
        pos = self._snap.pos
        return all(i in pos for i in ids)

    def similarity_search_by_vector_with_score(self, embedding, k: int = 4, filter=None, **_) -> List[Tuple[Document, float]]:
        self.refresh_if_changed()
        snap = self._snap
        if not snap.ids or k <= 0:
            return []
        scores = snap.vectors @ _normalise(embedding)[0]
        mask = snap.mask(filter)
        if mask is not None:
            scores = np.where(mask, scores, -np.inf)
        n = min(k, int(np.isfinite(scores).sum()))
        if n == 0:
            return []
        top = np.argpartition(-scores, n - 1)[:n]
        top = top[np.argsort(-scores[top], kind="stable")]
        return [(Document(id=snap.ids[i], page_content=snap.texts[i], metadata=dict(snap.metas[i])), float(scores[i]))
                for i in top]

    def similarity_search_with_score(self, query: str, k: int = 4, filter=None, **kw) -> List[Tuple[Document, float]]:
        return self.similarity_search_by_vector_with_score(self._embed_query(query), k=k, filter=filter, **kw)

    def similarity_search(self, query: str, k: int = 4, filter=None, **kw) -> List[Document]:
        return [d for d, _ in self.similarity_search_with_score(query, k=k, filter=filter, **kw)]


# ------------------------------------------------------------------ one-time import from Pinecone
def import_from_pinecone(store: LocalVectorStore, index, namespace: str, ids: Optional[List[str]] = None,
                         batch: int = 100, threads: int = 4, save_every: int = 2000,
                         on_progress: Optional[Callable[[str], None]] = None) -> int:
    """Copy every vector (with its text and metadata) of a Pinecone namespace into the local store, so moving to
    VECTOR_STORE=local needs no re-embedding. Resumable: vectors already in the store are not fetched again, and
    the file is saved every save_every vectors (Pinecone fetches are slow and connections drop). Returns the
    number of vectors copied by this run. ids: the vectors to copy (default: list the whole namespace, which is
    slow: one request per 100 ids)."""
    from concurrent.futures import ThreadPoolExecutor
    from app.rag.vectorstore import TEXT_KEY

    def fetch(chunk):
        for attempt in range(4):
            try:                               # a time limit: a stalled Pinecone request otherwise waits forever
                return index.fetch(ids=chunk, namespace=namespace, _request_timeout=(10, 20)).vectors
            except Exception:
                if attempt == 3:
                    raise
                log.warning("Pinecone fetch failed; retrying", exc_info=True)

    if ids is None:
        ids = [i for page in index.list(namespace=namespace) for i in page]
    todo = [i for i in ids if i not in store._snap.pos]
    copied, buf = 0, ([], [], [], [])
    with ThreadPoolExecutor(threads) as pool:
        for n, vectors in enumerate(pool.map(fetch, [todo[s:s + batch] for s in range(0, len(todo), batch)]), 1):
            for vid, v in vectors.items():
                meta = dict(v.metadata or {})
                if TEXT_KEY not in meta:
                    continue
                buf[0].append(vid)
                buf[1].append(list(v.values))
                buf[2].append(meta.pop(TEXT_KEY))
                buf[3].append(meta)
            done = n * batch >= len(todo)
            if buf[0] and (len(buf[0]) >= save_every or done):
                store.add_vectors(buf[0], np.asarray(buf[1], dtype=np.float32), buf[2], buf[3])
                store.flush()
                copied += len(buf[0])
                buf = ([], [], [], [])
            if on_progress:
                on_progress(f"{len(ids) - len(todo) + min(n * batch, len(todo))}/{len(ids)} vectors")
    return copied
