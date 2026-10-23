"""A Document Chat worker process: reads uploads (extract, OCR, chunk, embed) outside the web process.

    python -m app.services.doc_chat_worker          (docker compose --profile workers up -d doc-worker)

It claims waiting files from the Document Chat database (app/services/doc_chat_store.claim_next), one at a time, so
a 300-page scan uses this process's CPU and memory, not the web server's. Run as many as the CPUs allow (on the same
host as the web process: they share its storage volume and SQLite database); a file is never read by two. Set
DOC_CHAT_WORKER=external for the web process too, so it leaves the reading to them (it still reads a file left
waiting DOC_CHAT_WORKER_FALLBACK_S, so uploads never stall when no worker runs).

On SIGTERM / SIGINT it stops claiming, lets the current file finish for up to SHUTDOWN_GRACE_S, and otherwise puts
it back in the queue for the next worker (results are written atomically, so a half-read file leaves nothing)."""
import logging
import signal
import sys
import threading

from app.core.config import get_settings
from app.services import doc_chat_process as process, doc_chat_store as store

log = logging.getLogger("doc_chat_worker")

SHUTDOWN_GRACE_S = 45                # docker compose's stop_grace_period for the worker is 60 s


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    s = get_settings()
    stop = threading.Event()

    def on_signal(signum, _frame):
        log.info("Signal %s: finishing the current file, then stopping", signum)
        stop.set()
        process._wake.set()

    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, on_signal)
    db = "Postgres" if store.sqldb.is_postgres(store._db_url()) else s.doc_chat_db     # never the URL: it holds the password
    log.info("Document Chat worker started (database %s, polling every %ss)", db, s.doc_chat_poll_s)
    t = threading.Thread(target=process.loop, args=(stop, s.doc_chat_poll_s), name="doc-chat-worker", daemon=True)
    t.start()
    while t.is_alive() and not stop.is_set():
        t.join(1)
    t.join(SHUTDOWN_GRACE_S)
    if t.is_alive() and process._current:
        log.warning("File %s was not finished in %ss: back in the queue", process._current, SHUTDOWN_GRACE_S)
        store.requeue(process._current)
    log.info("Document Chat worker stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
