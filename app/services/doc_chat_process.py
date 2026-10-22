"""Document Chat processing: upload -> validate -> extract -> normalise -> index -> ready.

A background worker reads each uploaded file once, on this server: text straight from a digital PDF, Word or
spreadsheet (page numbers, headings, sheet names and table rows kept), OCR only for pages with no usable text
(app/services/ingestion.py). Nothing is sent to an outside service here.

The extracted text is split into labelled chunks (app/rag/attachment_search.py). Only a document with more than
DOC_CHAT_SMALL_CHUNKS chunks gets an embedding index: a small one is searched by keyword alone (or sent whole),
which is cheaper and as accurate at that size. For a temporary file the original is deleted as soon as its text
is out (the chunks and index stay until the chat expires); a retained file keeps it, so it can be read again
when the extractor changes.

Jobs are idempotent: results are written to temporary names and renamed into place, a file already processed by
this extractor version is skipped, and a job cut short by a restart is picked up again (the worker starts with
every file still "uploaded"; one stuck "processing" is marked failed by the cleanup, and retry queues it)."""
import json
import logging
import os
import queue
import threading
import time
from pathlib import Path
from typing import Optional

from app.core.config import get_settings
from app.services import doc_chat_store as store

log = logging.getLogger(__name__)

CHUNKER = "doc-chunks-2"                 # 2: OCR pages are labelled
INDEX = "index"                      # <file folder>/index.chunks.json, index.vec.npy, text.txt


def version(ext: str) -> str:
    from app.services.ingestion import extractor_version
    return f"{extractor_version(ext)}|{CHUNKER}|{get_settings().embedding_model}"


def _write_atomic(path: Path, data: bytes):
    tmp = path.with_name(path.name + ".part")
    tmp.write_bytes(data)
    os.replace(tmp, path)


class ProcessingError(Exception):
    pass


class _Probe:
    """Peak memory (RSS) and CPU time of this process while one file is processed, sampled every 50 ms (psutil;
    nothing is measured without it). CPU includes the server's other threads, so on a busy server it is an upper
    bound."""

    def __init__(self):
        try:
            import psutil
            self._p = psutil.Process()
            self._rss0 = self._peak = self._p.memory_info().rss
            self._cpu0 = sum(self._p.cpu_times()[:2])
        except Exception:
            self._p = None
            return
        self._stop = threading.Event()
        self._t = threading.Thread(target=self._sample, name="doc-chat-probe", daemon=True)
        self._t.start()

    def _sample(self):
        while not self._stop.wait(0.05):
            try:
                self._peak = max(self._peak, self._p.memory_info().rss)
            except Exception:
                return

    def stop(self) -> dict:
        if self._p is None:
            return {}
        self._stop.set()
        self._t.join(1)
        try:
            self._peak = max(self._peak, self._p.memory_info().rss)
            cpu = sum(self._p.cpu_times()[:2]) - self._cpu0
        except Exception:
            return {}
        mb = 1024 * 1024
        return {"rss_peak_mb": round(self._peak / mb, 1), "rss_delta_mb": round((self._peak - self._rss0) / mb, 1),
                "cpu_s": round(cpu, 3)}


def manifest_of(parts, pages: Optional[int], text: str, chunks: list) -> dict:
    """What was read from a file: pages detected and read, pages with no text (a blank page, or a scan OCR could
    not read or was not available for), OCR pages, tables, characters and chunks. Saved beside the text, so an
    answer can say what the document holds and what could not be read."""
    read = sorted({p.page for p in parts if p.page and ((p.text or "").strip() or p.rows)})
    out = {"pages": pages, "pages_read": len(read), "chars": len(text), "chunks": len(chunks),
           "ocr_pages": sorted({p.page for p in parts if p.page and p.ocr}),
           "tables": sum(1 for p in parts if p.rows)}
    if pages:
        out["pages_without_text"] = [i for i in range(1, pages + 1) if i not in set(read)]
    return out


def manifest(row: dict) -> dict:
    """The file's manifest ({} for a file processed before manifests were kept)."""
    p = store.file_dir(row) / "manifest.json"
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    except ValueError:
        return {}


def _pdf_pages(path: Path) -> Optional[int]:
    try:
        import pymupdf
        with pymupdf.open(str(path)) as doc:
            return doc.page_count
    except Exception:
        return None


def process(fid: str) -> str:
    """Process one file; returns its final status. Safe to call twice."""
    from app.rag import attachment_search
    from app.services.attachments import _render
    from app.services.ingestion import extract

    s = store.conf()
    row = store.file_by_id(fid)
    if row is None or row["status"] not in ("uploaded", "processing"):
        return row["status"] if row else "missing"
    want = version(row["ext"])
    folder = store.file_dir(row)
    if row["extractor_version"] == want and (folder / f"{INDEX}.chunks.json").exists():
        store.set_status(fid, "ready")                    # already done (a repeated job)
        return "ready"
    store.set_status(fid, "processing")
    original = folder / f"original{row['ext']}"
    t0 = time.perf_counter()
    probe = _Probe()
    try:
        if not original.exists():
            raise ProcessingError("The original file is no longer available; upload it again.")
        pages = _pdf_pages(original) if row["ext"] == ".pdf" else None
        if pages and pages > s["max_pages"]:
            raise ProcessingError(f"{pages} pages: more than the {s['max_pages']}-page limit.")
        try:
            parts = extract(original)
        except Exception as e:
            raise ProcessingError(f"The file could not be read ({type(e).__name__}).")
        t_extract = time.perf_counter() - t0
        text = _render(parts)
        if not text.strip():
            raise ProcessingError("No readable text was found in this file.")
        chunks = attachment_search.chunks_from_parts(parts)
        ocr_pages = sum(1 for p in parts if p.ocr)
        pages = pages or max([p.page for p in parts if p.page] or [0]) or None
        _write_atomic(folder / "text.txt", text.encode("utf-8"))
        man = manifest_of(parts, pages, text, chunks)
        _write_atomic(folder / "manifest.json", json.dumps(man).encode("utf-8"))
        t1 = time.perf_counter()
        base = folder / INDEX
        embedded = False
        if len(chunks) > s["small_chunks"]:          # worth an embedding index
            embedded = attachment_search.build(base, chunks)
        else:
            _write_atomic(Path(f"{base}.chunks.json"), json.dumps(chunks, ensure_ascii=False).encode("utf-8"))
            Path(f"{base}.vec.npy").unlink(missing_ok=True)
        t_index = time.perf_counter() - t1
        if row["mode"] == store.TEMPORARY:
            original.unlink(missing_ok=True)             # the text is out: the original is no longer needed
        index_bytes = sum(p.stat().st_size for p in folder.iterdir() if p.is_file())
        resources = probe.stop()
        store.set_status(fid, "ready", pages=pages, chars=len(text), extractor_version=want)
        store.record("file_processed", row["owner"], row["origin_session"] or None, fid, nbytes=index_bytes,
                     detail=json.dumps({"extract_s": round(t_extract, 3), "index_s": round(t_index, 3),
                                        "chunks": len(chunks), "embedded": embedded, "ocr_pages": ocr_pages,
                                        "pages": pages, "chars": len(text), "upload_bytes": row["size"],
                                        "pages_without_text": len(man.get("pages_without_text", [])),
                                        **resources}))
        return "ready"
    except ProcessingError as e:
        probe.stop()
        store.set_status(fid, "failed", str(e))
        store.record("file_failed", row["owner"], row["origin_session"] or None, fid, ok=False, detail=str(e))
        return "failed"
    except Exception as e:
        probe.stop()
        log.exception("Document Chat processing failed")
        store.set_status(fid, "failed", "Processing failed; retry.")
        store.record("file_failed", row["owner"], row["origin_session"] or None, fid, ok=False,
                     detail=type(e).__name__)
        return "failed"


# ------------------------------------------------------------------ worker
_jobs: "queue.Queue[str]" = queue.Queue()
_worker: Optional[threading.Thread] = None
_lock = threading.Lock()


def enqueue(fid: str):
    _jobs.put(fid)
    _ensure_worker()


def _ensure_worker():
    global _worker
    with _lock:
        if _worker is not None and _worker.is_alive():
            return

        def run():
            for fid in store.pending_ids():              # what a restart left waiting
                _jobs.put(fid)
            while True:
                fid = _jobs.get()
                try:
                    process(fid)
                except Exception:
                    log.exception("Document Chat job failed")

        _worker = threading.Thread(target=run, name="doc-chat-processing", daemon=True)
        _worker.start()


def start():
    """At startup: process what was waiting when the app stopped."""
    _ensure_worker()
