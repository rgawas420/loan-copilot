"""What this process remembers about a Document Chat file, forgotten when the file is deleted.

The readers keep what a model read from a document in memory (financials._CACHE, gst._CACHE,
statement._LABEL_CACHE) and doc_calc keeps each file's analysis, so a question does not read a file twice. Those
are figures from the user's document: when the file is removed from a chat or deleted (by its owner, with its
chat, or by the cleanup), every entry made while reading it goes too.

While doc_calc reads a file it marks the file as current (reading()); a reader that stores an entry calls
remember() and the entry is filed under that file. forget() removes them. An entry two files share (the same text
uploaded twice) is forgotten with either; the other file is simply read again when asked."""
import threading
from collections import defaultdict
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Dict, Iterable, List, Optional, Tuple

_current: ContextVar[Optional[str]] = ContextVar("doc_chat_file", default=None)
_entries: Dict[str, List[Tuple[dict, object]]] = defaultdict(list)
_lock = threading.Lock()


@contextmanager
def reading(file_id: Optional[str]):
    """Entries remembered inside this block belong to file_id."""
    token = _current.set(file_id)
    try:
        yield
    finally:
        _current.reset(token)


def remember(cache: dict, key, file_id: Optional[str] = None):
    """File cache[key] under file_id, or the file being read (nothing outside Document Chat)."""
    fid = file_id or _current.get()
    if fid:
        with _lock:
            _entries[fid].append((cache, key))


def forget(file_ids: Iterable[str]) -> int:
    """Drop every entry kept for these files; returns how many were dropped."""
    n = 0
    with _lock:
        for fid in file_ids:
            for cache, key in _entries.pop(fid, []):
                n += cache.pop(key, None) is not None
    return n


def held(file_id: str) -> int:
    """How many entries are still kept for a file (tests, admin checks)."""
    with _lock:
        return sum(1 for cache, key in _entries.get(file_id, []) if key in cache)
