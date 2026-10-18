"""Files a user attaches to a chat message. The text is extracted once and kept per user. Attachments are never
added to the shared knowledge base and only their owner can use or view them.

Images are read the way a chat assistant looks at a picture: a vision model transcribes the text with its
layout (tables stay tables) and describes the image (app/services/vision.py); OCR is the fallback. The image
itself is kept so the chat can show it as a thumbnail. For other files only the extracted text is kept.

A long upload is also split into labelled chunks with embeddings at upload, so each question searches the whole
file instead of reading only its start (app/rag/attachment_search.py).

Uploads expire: each is kept until ATTACHMENT_RETENTION_DAYS after it was last used in a question, then a
cleanup (sweep(), hourly and at startup) deletes its text, chunks, embeddings and image. A small tombstone keeps
the file name, so a later question that still names the file is told it expired instead of silently answered
without it. The expiry is stored with each upload, so a restart loses nothing.
"""
import json
import logging
import re
import secrets
import threading
import time
from pathlib import Path
from typing import List, NamedTuple, Optional

from app.core.config import get_settings
from app.services.ingestion import ALLOWED_EXTENSIONS, IMAGE_EXTENSIONS, extract

log = logging.getLogger(__name__)

MAX_CHARS = 60000
FULL_MAX_CHARS = 2_000_000      # a bank statement longer than MAX_CHARS is kept whole for its analysis
ID_RE = re.compile(r"^[0-9a-f]{24}$")
MEDIA = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".gif": "image/gif",
         ".bmp": "image/bmp", ".tif": "image/tiff", ".tiff": "image/tiff"}
DAY = 86400
TOUCH_EVERY_S = 3600            # a question pushes the expiry forward at most once an hour (no write per question)
SWEEP_EVERY_S = 3600
ORPHAN_AGE_S = DAY              # a file left by an interrupted upload (no .json) is deleted after a day
TOMBSTONE_DAYS = 180


class Attachment(NamedTuple):
    name: str
    text: str
    id: str = ""
    kind: str = "file"                 # "image", "file" or "expired"
    full: str = ""                     # the whole text of a long bank statement (text is cut at MAX_CHARS)
    index: str = ""                    # where its chunks and embeddings are stored (app/rag/attachment_search.py)


class AttachmentError(Exception):
    def __init__(self, message: str, code: int = 400):
        super().__init__(message)
        self.code = code


def _dir(user_id: int) -> Path:
    return get_settings().attachment_dir / str(int(user_id))


def retention_s() -> float:
    return max(1, get_settings().attachment_retention_days) * DAY


def _render(parts) -> str:
    out = []
    for p in parts:
        block = [x for x in (p.label, p.context, p.text, "\n".join(p.rows)) if x]
        if block:
            out.append("\n".join(block))
    return "\n\n".join(out).strip()


def save(user_id: int, filename: str, data: bytes, use_vision: bool = True) -> dict:
    """use_vision=False: OCR only (a partner's own key that cannot be used now must not fall back to the app's)."""
    from app.rag import attachment_search
    s = get_settings()
    name = Path((filename or "").replace("\\", "/")).name.strip() or "attachment"
    ext = Path(name).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise AttachmentError(f"{name}: this file type cannot be read. Use PDF, Word, Excel, CSV, text or an image.")
    if not data:
        raise AttachmentError(f"{name}: the file is empty.")
    if len(data) > s.attachment_max_mb * 1024 * 1024:
        raise AttachmentError(f"{name}: larger than {s.attachment_max_mb} MB.", 413)
    is_image = ext in IMAGE_EXTENSIONS
    aid = secrets.token_hex(12)
    d = _dir(user_id)
    d.mkdir(parents=True, exist_ok=True)
    original = d / f"{aid}{ext}"
    original.write_bytes(data)
    ocr, text, read_with, parts = "", "", "text", None
    try:
        if is_image and use_vision:               # the vision model first; OCR only when it is unavailable
            from app.services import vision
            text = vision.read_image(data) or ""
            read_with = "vision" if text else "ocr"
        if not text:
            try:
                parts = extract(original)
                ocr = text = _render(parts)
            except Exception as e:
                if not is_image:
                    raise AttachmentError(f"{name}: could not read the file ({type(e).__name__}).", 422)
        if not text:
            raise AttachmentError(f"{name}: no readable text was found in this "
                                  f"{'image' if is_image else 'file'}.", 422)
    except AttachmentError:
        original.unlink(missing_ok=True)
        raise
    if not is_image:
        original.unlink(missing_ok=True)          # only images are kept (to show them in the chat)
    full = ""
    if not is_image and len(text) > MAX_CHARS:    # a long bank statement: every month is needed for ABB / BTO
        from app.rag import statement
        if statement.looks_like(text):
            full = text[:FULL_MAX_CHARS]
    searchable = len(text) > attachment_search.BUDGET_CHARS
    if searchable:                                # too long to send whole: index it once for the questions
        chunks = attachment_search.chunks_from_parts(parts) if parts else attachment_search.chunks_from_text(text)
        attachment_search.build(d / aid, chunks)
    now = time.time()
    info = {"id": aid, "name": name[:160], "size": len(data), "chars": len(text), "truncated": len(text) > MAX_CHARS,
            "kind": "image" if is_image else "file", "read_with": read_with, "searchable": searchable,
            "expires_at": now + retention_s(), "retention_days": get_settings().attachment_retention_days}
    (d / f"{aid}.json").write_text(json.dumps({**info, "ext": ext, "text": text[:MAX_CHARS], "ocr": ocr[:MAX_CHARS],
                                               "created": now, "last_used": now, **({"full": full} if full else {})},
                                              ensure_ascii=False), encoding="utf-8")
    return info


def _expires(data: dict, f: Path) -> float:
    """When an upload expires; an upload saved before expiry existed counts from its file's last change."""
    return data.get("expires_at") or (f.stat().st_mtime + retention_s())


def _files_of(d: Path, aid: str) -> List[Path]:
    return [p for p in d.glob(f"{aid}*") if p.name != f"{aid}.gone"]


def _expire(d: Path, aid: str, name: str):
    """Delete everything kept for an upload and leave a tombstone with its name only."""
    for p in _files_of(d, aid):
        p.unlink(missing_ok=True)
    (d / f"{aid}.gone").write_text(json.dumps({"name": name, "expired_at": time.time()}), encoding="utf-8")


def load(user_id: int, ids: List[str]) -> List[Attachment]:
    """The user's own attachments; unknown ids are ignored. An expired one comes back as a notice (kind
    "expired") so the answer can say so; using an upload pushes its expiry forward."""
    out, now = [], time.time()
    d = _dir(user_id)
    for aid in ids[:5]:
        if not ID_RE.match(aid or ""):
            continue
        f, gone = d / f"{aid}.json", d / f"{aid}.gone"
        if f.exists():
            data = json.loads(f.read_text(encoding="utf-8"))
            if _expires(data, f) <= now:
                _expire(d, aid, data.get("name", "attachment"))
            else:
                if now - data.get("last_used", 0) >= TOUCH_EVERY_S:
                    data.update(last_used=now, expires_at=now + retention_s())
                    f.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
                index = str(d / aid) if (d / f"{aid}.chunks.json").exists() else ""
                out.append(Attachment(data["name"], data["text"], aid, data.get("kind", "file"), data.get("full", ""),
                                      index))
                continue
        if gone.exists():
            name = json.loads(gone.read_text(encoding="utf-8")).get("name", "attachment")
            out.append(Attachment(name, f"[This file was deleted after {get_settings().attachment_retention_days} days "
                                        "without use. Its content is no longer available: ask the user to attach it "
                                        "again.]", aid, "expired"))
    return out


def image_file(user_id: int, aid: str) -> Optional[tuple]:
    """(path, media type) of the user's own attached image, or None."""
    if not ID_RE.match(aid or ""):
        return None
    f = _dir(user_id) / f"{aid}.json"
    if not f.exists():
        return None
    ext = json.loads(f.read_text(encoding="utf-8")).get("ext", "")
    p = _dir(user_id) / f"{aid}{ext}"
    return (p, MEDIA.get(ext, "application/octet-stream")) if ext in MEDIA and p.exists() else None


def delete(user_id: int, aid: str) -> bool:
    if not ID_RE.match(aid or ""):
        return False
    d = _dir(user_id)
    if (d / f"{aid}.json").exists():
        for p in _files_of(d, aid):               # text, image, chunks and embeddings
            p.unlink(missing_ok=True)
        return True
    return False


def owned(user_id: int, aid: Optional[str]) -> bool:
    return bool(aid and ID_RE.match(aid) and (_dir(user_id) / f"{aid}.json").exists())


# ------------------------------------------------------------------ cleanup
def sweep(now: Optional[float] = None) -> dict:
    """Delete expired uploads, files left by interrupted uploads and old tombstones, for every user. Only files
    named <24-hex id>.* inside the attachment folder are ever touched."""
    now = now or time.time()
    root = get_settings().attachment_dir
    done = {"expired": 0, "orphans": 0, "tombstones": 0, "errors": 0, "bytes": 0}
    if not root.exists():
        return done
    for d in (p for p in root.iterdir() if p.is_dir() and p.name.isdigit()):
        ids = {p.name[:24] for p in d.iterdir() if ID_RE.match(p.name[:24])}
        for aid in ids:
            f, gone = d / f"{aid}.json", d / f"{aid}.gone"
            try:
                if f.exists():
                    data = json.loads(f.read_text(encoding="utf-8"))
                    if _expires(data, f) <= now:
                        done["bytes"] += sum(p.stat().st_size for p in _files_of(d, aid))
                        _expire(d, aid, data.get("name", "attachment"))
                        done["expired"] += 1
                elif gone.exists():
                    left = _files_of(d, aid)              # a deletion interrupted half way
                    for p in left:
                        p.unlink(missing_ok=True)
                    if now - gone.stat().st_mtime > TOMBSTONE_DAYS * DAY:
                        gone.unlink(missing_ok=True)
                        done["tombstones"] += 1
                else:
                    for p in _files_of(d, aid):
                        if now - p.stat().st_mtime > ORPHAN_AGE_S:
                            done["bytes"] += p.stat().st_size
                            p.unlink(missing_ok=True)
                            done["orphans"] += 1
            except Exception as e:
                done["errors"] += 1
                log.warning("Attachment cleanup failed for one upload: %s", type(e).__name__)
    if done["expired"] or done["orphans"] or done["errors"]:
        log.info("Attachment cleanup: %s", done)
    return done


_sweeper: Optional[threading.Thread] = None
_sweeper_lock = threading.Lock()


def ensure_sweeper():
    """Start the hourly cleanup once per process (from the app's start-up warm-up, app/main.py)."""
    global _sweeper
    with _sweeper_lock:
        if _sweeper is not None and _sweeper.is_alive():
            return

        def run():
            while True:
                try:
                    sweep()
                except Exception:
                    log.exception("Attachment cleanup failed")
                time.sleep(SWEEP_EVERY_S)

        _sweeper = threading.Thread(target=run, name="attachment-cleanup", daemon=True)
        _sweeper.start()
