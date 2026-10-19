"""Read-only Drive polling into pending reference evidence and the existing KB.

No cloud writes, policy approval, archive expansion, or remote-delete propagation.
The process lock prevents multiple application workers from downloading together.
"""
import hashlib
import json
import logging
import re
import shutil
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

from app.core.config import BASE_DIR, get_settings

log = logging.getLogger(__name__)
API = "https://www.googleapis.com/drive/v3/files"
FOLDER = "application/vnd.google-apps.folder"
EXPORTS = {
    "application/vnd.google-apps.document": ("text/plain", ".txt"),
    "application/vnd.google-apps.spreadsheet": (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", ".xlsx"),
    "application/vnd.google-apps.presentation": ("application/pdf", ".pdf"),
}


def atomic_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    pending = path.with_suffix(".pending")
    pending.write_text(json.dumps(value, indent=2), encoding="utf-8")
    pending.replace(path)


@contextmanager
def process_lock(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as stream:
        stream.seek(0)
        stream.write(b"0")
        stream.flush()
        stream.seek(0)
        if __import__("os").name == "nt":
            import msvcrt
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            yield
        finally:
            stream.seek(0)
            if __import__("os").name == "nt":
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(stream, fcntl.LOCK_UN)


def session_for(path):
    import google.auth
    from google.auth.transport.requests import AuthorizedSession
    credentials, _ = google.auth.load_credentials_from_file(
        str(path), scopes=["https://www.googleapis.com/auth/drive.readonly"])
    return AuthorizedSession(credentials)


def inventory(session, folders):
    pending, seen = list(folders), set()
    while pending:
        folder = pending.pop()
        if not re.fullmatch(r"[\w-]+", folder):
            raise ValueError("Invalid Drive folder ID")
        if folder in seen:
            continue
        seen.add(folder)
        token = None
        while True:
            response = session.get(API, params={
                "q": f"'{folder}' in parents and trashed=false",
                "fields": "nextPageToken,incompleteSearch,files(id,name,mimeType,modifiedTime,size,webViewLink,version)",
                "pageSize": 1000, "pageToken": token,
                "supportsAllDrives": True, "includeItemsFromAllDrives": True,
            }, timeout=60)
            response.raise_for_status()
            page = response.json()
            if page.get("incompleteSearch"):
                raise RuntimeError("Drive returned an incomplete folder listing")
            for item in page.get("files", []):
                if item["mimeType"] == FOLDER:
                    pending.append(item["id"])
                else:
                    yield item
            token = page.get("nextPageToken")
            if not token:
                break


def download(session, item, destination, limit):
    mime = item["mimeType"]
    url = API + "/" + quote(item["id"], safe="")
    params = {"alt": "media", "supportsAllDrives": True}
    if mime in EXPORTS:
        url += "/export"
        params = {"mimeType": EXPORTS[mime][0]}
    pending = destination.with_suffix(destination.suffix + ".pending")
    try:
        with session.get(url, params=params, stream=True, timeout=120) as response:
            response.raise_for_status()
            size = 0
            with pending.open("wb") as output:
                for chunk in response.iter_content(1024 * 1024):
                    size += len(chunk)
                    if size > limit:
                        raise ValueError("File exceeds configured download limit")
                    output.write(chunk)
        pending.replace(destination)
    finally:
        pending.unlink(missing_ok=True)


def reference_text(item, parts):
    from import_drive_snapshot import CASE, LOAN, PAN, clean, messages
    bodies = []
    for part in parts:
        values = part.rows if part.rows else [part.text]
        for value in values:
            if "whatsapp chat" in item["name"].casefold():
                bodies.extend(messages(value))
            elif LOAN.search(item['name'] + ' ' + part.label + ' ' + part.context + ' ' + value) and not CASE.search(value) and not PAN.search(value):
                bodies.append(f"Section: {clean(part.label)}\n{clean(part.context)}\n{clean(value)}")
    if not bodies:
        return ""
    return (f"Source title: {clean(item['name'])}\nSource ID: {item['id']}\n"
            f"Source URL: {item.get('webViewLink', '')}\n"
            f"Source modified time (not effective date): {item.get('modifiedTime', '')}\n"
            "Approval status: pending\nImported reference; not approved lending rules.\n\n"
            + "\n\n".join(dict.fromkeys(bodies)) + "\n")


def sync_once(session=None):
    from app.services import knowledge_base as kb
    from app.services.ingestion import ALLOWED_EXTENSIONS, extract
    settings = get_settings()
    work = BASE_DIR / "var" / "drive_sync"
    report = {"started": datetime.now(timezone.utc).isoformat(), "downloaded": [],
              "unchanged": 0, "skipped": [], "failed": [], "status": "running"}
    with process_lock(work / "sync.lock"):
        try:
            folders = [v.strip() for v in settings.drive_sync_folder_ids.split(",") if v.strip()]
            if not folders or not settings.drive_sync_credentials:
                raise ValueError("Configure DRIVE_SYNC_FOLDER_IDS and DRIVE_SYNC_CREDENTIALS")
            if session is None and not settings.drive_sync_credentials.is_file():
                raise ValueError("DRIVE_SYNC_CREDENTIALS must point to an existing credential JSON file")
            root = kb.kb_root()
            if root is None:
                raise ValueError("Configure the local knowledge-base directory")
            if shutil.disk_usage(work).free < settings.drive_sync_min_free_mb * 1024**2:
                raise RuntimeError("Insufficient free disk space for Drive sync")
            state_path = work / "state.json"
            state = json.loads(state_path.read_text()) if state_path.exists() else {}
            owned_session = session is None
            session = session or session_for(settings.drive_sync_credentials)
            try:
                items = {item['id']: item for item in inventory(session, folders)}
                for file_id, item in items.items():
                    if not re.fullmatch(r"[\w-]+", file_id):
                        raise ValueError("Invalid Drive file ID")
                    version = str(item.get("version") or item.get("modifiedTime") or "")
                    old = state.get(file_id, {})
                    target = root / "Drive Imports" / "Automatic" / (file_id + ".md")
                    if old.get("version") == version and (target.exists() or old.get("excluded")):
                        report["unchanged"] += 1
                        continue
                    suffix = EXPORTS.get(item['mimeType'], (None, Path(item['name']).suffix.lower()))[1]
                    if suffix not in ALLOWED_EXTENSIONS:
                        report["skipped"].append({"id": file_id, "reason": "unsupported format"})
                        continue
                    limit = settings.drive_sync_max_file_mb * 1024**2
                    if int(item.get('size', 0)) > limit:
                        report["skipped"].append({"id": file_id, "reason": "file too large"})
                        continue
                    raw = work / (file_id + suffix)
                    try:
                        if shutil.disk_usage(work).free < settings.drive_sync_min_free_mb * 1024**2 + limit:
                            raise RuntimeError("Insufficient free disk space for next download")
                        download(session, item, raw, limit)
                        text = reference_text(item, extract(raw))
                        target.parent.mkdir(parents=True, exist_ok=True)
                        if target.exists() and target.read_text(encoding="utf-8") != text:
                            previous = target.read_bytes()
                            revision = work / "revisions" / (file_id + "-" + hashlib.sha256(previous).hexdigest() + ".md")
                            revision.parent.mkdir(parents=True, exist_ok=True)
                            if not revision.exists():
                                revision.write_bytes(previous)
                        if text:
                            pending = target.with_suffix(".pending")
                            pending.write_text(text, encoding="utf-8")
                            pending.replace(target)
                        else:
                            target.unlink(missing_ok=True)  # only this worker's derived evidence
                        state[file_id] = {"version": version, "excluded": not bool(text)}
                        atomic_json(state_path, state)
                        report["downloaded"].append(file_id)
                    except Exception as exc:
                        report["failed"].append({"id": file_id, "error": type(exc).__name__})
                    finally:
                        raw.unlink(missing_ok=True)
            finally:
                if owned_session:
                    session.close()
            # Retry indexing on every poll, even if the preceding run downloaded successfully but indexing failed.
            paths = {p.relative_to(root).as_posix() for p in (root / "Drive Imports" / "Automatic").glob("*.md")}
            paths.update("Drive Imports/Automatic/" + file_id + ".md" for file_id in state)
            if paths:
                report["index"] = kb.sync(only=paths, by="automatic Drive sync")
            report["status"] = "partial" if report["failed"] or report.get("index", {}).get("failed") else "complete"
        except Exception as exc:
            report["status"] = "blocked"
            report["error"] = str(exc) if isinstance(exc, (ValueError, RuntimeError)) else type(exc).__name__
        report["finished"] = datetime.now(timezone.utc).isoformat()
        atomic_json(work / "last_report.json", report)
    return report


def start_worker(ready=None):
    stop = threading.Event()
    def run():
        while ready is not None and not ready.wait(1):
            if stop.is_set():
                return
        while not stop.is_set():
            try:
                report = sync_once()
                log.info("Drive sync: %s", report["status"])
            except Exception:
                log.exception("Drive sync could not acquire lock or write report")
            stop.wait(max(60, get_settings().drive_sync_interval_s))
    threading.Thread(target=run, daemon=True, name="drive-sync").start()
    return stop
