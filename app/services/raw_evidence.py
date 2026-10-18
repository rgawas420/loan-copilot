"""Keyword search over the package's raw evidence: the staging rows (source_rows) and the Drive originals.

The curated knowledge base (policies/, the structured tables) is built from cleaned, filtered extractions. This
index holds what that cleaning left out, so every word in data/Urban_Money_RAG_Data can be found:
  - every raw staging row (data/source_rows.jsonl[.gz] and each batch's), once, by row_id;
  - the full text of every Drive original (drive_imports/*/originals, including zip members and the chat photos,
    read through the same cached extraction / OCR as the knowledge base). Members identical to a file already in
    the package are skipped; .jsonl members are the staging rows above.
Passwords, API keys and PAN numbers are masked, as in the Drive import. Audio (.opus) is listed as unsupported.

It is a separate SQLite file (RAW_INDEX_DB, var/raw_index.db): over a million rows would otherwise crowd the
curated chunks out of the shared keyword index. Retrieval adds a few raw hits to every question's candidates at a
lower weight (app/rag/retrieval.py), marked "Raw source data; not reviewed or approved". The index is rebuilt at
the startup / manual KB sync when any input file changed, into a new file swapped in whole, so searches never see
a half-built index. It can always be rebuilt from the package, so backups leave it out.
"""
import gzip
import hashlib
import json
import logging
import os
import re
import sqlite3
import time
import zipfile
from contextlib import closing
from pathlib import Path
from typing import Dict, Iterable, Iterator, List, Optional, Tuple

from langchain_core.documents import Document

from app.core.config import get_settings

log = logging.getLogger(__name__)
RAW_VERSION = "1"               # bump when the indexed text changes: the next sync rebuilds
ROWS_PER_CHUNK = 10
TEXT_CHUNK = 1500
PREFIX = "Raw Data/"
VERIFICATION = "Raw source data; not reviewed or approved"
_PAN = re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b")
_SECRET = re.compile(r"(?i)\b(password|pwd|api[_ -]?key|access[_ -]?token|secret)\s*[:=]\s*\S+")


def _mask(text: str) -> str:
    return _SECRET.sub(r"\1: [REDACTED_CREDENTIAL]", _PAN.sub("[REDACTED_PAN]", text))


def _package() -> Path:
    from app.services.structured_package import package_dir
    return package_dir()


# ------------------------------------------------------------------ inputs
def row_files(package: Optional[Path] = None) -> List[Path]:
    """Every staging-row file of the main package and its batches. A delivery has shipped them as a file, as a
    folder of that name holding the file, and gzipped; the delivery import adds source_rows-<hash>.jsonl."""
    package = package or _package()
    out = []
    for data in [package / "data", *sorted(package.glob("batches/*/data"))]:
        for p in sorted(data.glob("source_rows*.jsonl*")):
            if p.is_file() and p.name.endswith((".jsonl", ".jsonl.gz")):
                out.append(p)
            elif p.is_dir():
                out += sorted(p.glob("*.jsonl"))
    return out


def original_files(package: Optional[Path] = None) -> List[Path]:
    package = package or _package()
    return sorted(p for p in package.glob("drive_imports/*/originals/**/*") if p.is_file())


def _fingerprint(files: Iterable[Path]) -> str:
    h = hashlib.sha256(RAW_VERSION.encode())
    for p in files:
        st = p.stat()
        h.update(f"{p.as_posix()}|{st.st_size}|{st.st_mtime_ns}\n".encode())
    return h.hexdigest()


def _titles(package: Path) -> Dict[str, str]:
    """source_id -> title, from the packages' source lists and the Drive inventories."""
    import csv
    out: Dict[str, str] = {}
    for data in [package / "data", *package.glob("batches/*/data")]:
        if (data / "sources.csv").is_file():
            with open(data / "sources.csv", encoding="utf-8-sig", newline="") as f:
                out.update({r["source_id"]: r.get("title") or "" for r in csv.DictReader(f) if r.get("source_id")})
        elif (data / "sources.jsonl").is_file():
            with open(data / "sources.jsonl", encoding="utf-8-sig") as f:
                for line in f:
                    if line.strip():
                        r = json.loads(line)
                        out.setdefault(r.get("source_id", ""), r.get("title") or "")
    for inv in package.glob("drive_imports/*/inventory.json"):
        for e in json.loads(inv.read_text(encoding="utf-8")).get("entries", []):
            out.setdefault(e.get("id", ""), e.get("title") or "")
    return out


def _col(letter: str) -> int:
    n = 0
    for ch in letter.upper():
        if not "A" <= ch <= "Z":
            return -1
        n = n * 26 + ord(ch) - 64
    return n - 1


def _row_text(r: dict) -> str:
    headers = r.get("headers") or []
    cells = []
    for letter, value in (r.get("cells") or {}).items():
        value = str(value).strip() if value is not None else ""
        if not value:
            continue
        i = _col(letter)
        name = str(headers[i]).strip() if 0 <= i < len(headers) and headers[i] else letter
        cells.append(f"{name}: {value}")
    return " | ".join(cells)


def _read_rows(path: Path) -> Iterator[dict]:
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                try:
                    yield json.loads(line)
                except json.JSONDecodeError:
                    continue


def _meta(source: str, title: str, **extra) -> dict:
    return {"source": PREFIX + source, "title": title, "corpus": "urban_money", "category": "Raw data",
            "raw": True, "approval_status": "pending", "verification": VERIFICATION, **extra}


def row_chunks(files: List[Path], titles: Dict[str, str]) -> Iterator[Tuple[str, dict]]:
    """(text, metadata) per group of consecutive rows of one sheet; each row_id once across all files."""
    seen = set()
    group: List[str] = []
    key: Optional[Tuple[str, str]] = None
    first = last = None

    def flush():
        sid, sheet = key
        title = titles.get(sid) or sid
        head = f"Raw source: {title}" + (f" | Sheet: {sheet}" if sheet else "")
        return (_mask(head + "\n" + "\n".join(group)),
                _meta(f"{title}" + (f" / {sheet}" if sheet else ""), title, source_id=sid, sheet=sheet,
                      page=f"rows {first}-{last}" if first != last else f"row {first}"))

    for path in files:
        for r in _read_rows(path):
            rid = r.get("row_id") or hashlib.sha1(json.dumps(r, sort_keys=True).encode()).hexdigest()
            if rid in seen:
                continue
            seen.add(rid)
            text = _row_text(r)
            if not text:
                continue
            k = (str(r.get("source_id") or ""), str(r.get("sheet") or ""))
            if group and (k != key or len(group) >= ROWS_PER_CHUNK):
                yield flush()
                group = []
            if not group:
                key, first = k, r.get("row")
            last = r.get("row")
            group.append(f"Row {r.get('row')}: {text}")
    if group:
        yield flush()


def _split(text: str) -> List[str]:
    text = text.strip()
    out, start = [], 0
    while start < len(text):
        end = min(len(text), start + TEXT_CHUNK)
        if end < len(text):
            cut = text.rfind("\n", start + TEXT_CHUNK // 2, end)
            end = cut if cut > start else end
        out.append(text[start:end].strip())
        start = end
    return [t for t in out if t]


def _file_chunks(path: Path, title: str, source: str, sha: str) -> List[Tuple[str, dict]]:
    from app.services.knowledge_base import machine_extract
    out = []
    for part in machine_extract(path, sha):
        label = part.label or ""
        head = f"Raw source: {title}" + (f" | {label}" if label else "")
        for i in range(0, len(part.rows), ROWS_PER_CHUNK):
            out.append((_mask(head + "\n" + "\n".join(part.rows[i:i + ROWS_PER_CHUNK])),
                        _meta(source, title, page=label, ocr=part.ocr)))
        for piece in _split(part.text):
            out.append((_mask(head + "\n" + piece), _meta(source, title, page=label, ocr=part.ocr)))
    return out


def original_chunks(files: List[Path], known: set, report: dict) -> Iterator[Tuple[str, dict]]:
    """The full text of every Drive original and zip member not already in the package (by content)."""
    from app.services.ingestion import ALLOWED_EXTENSIONS
    work = get_settings().raw_index_db.parent / "raw_extract"

    def one(path: Path, title: str, source: str, data: Optional[bytes] = None):
        sha = hashlib.sha256(data if data is not None else path.read_bytes()).hexdigest()
        ext = Path(title).suffix.lower()
        if sha in known:
            report["duplicates"] += 1
            return []
        known.add(sha)
        if ext in (".opus", ".mp3", ".m4a", ".ogg", ".wav"):
            report["unsupported"].append(source)
            return []
        if ext not in ALLOWED_EXTENSIONS:
            report["skipped"].append(source)
            return []
        if data is not None:                            # a zip member: extract it once, beside the index
            path = work / (sha[:16] + "__" + re.sub(r"[^\w .-]", "_", Path(title).name)[-80:])
            if not path.exists():
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
        try:
            chunks = _file_chunks(path, title, source, sha)
        except Exception as exc:
            report["failed"].append(f"{source}: {type(exc).__name__}: {exc}"[:300])
            return []
        report["files"] += 1
        return chunks

    for path in files:
        title = path.name.split("__", 1)[-1]
        if path.suffix.lower() == ".zip":
            try:
                with zipfile.ZipFile(path) as z:
                    for info in z.infolist():
                        if info.is_dir():
                            continue
                        yield from one(path, Path(info.filename).name, f"{title}/{info.filename}", z.read(info))
            except zipfile.BadZipFile as exc:
                report["failed"].append(f"{title}: {exc}")
            continue
        yield from one(path, title, title)


# ------------------------------------------------------------------ the index file
def _connect(path: Path) -> sqlite3.Connection:
    c = sqlite3.connect(path, timeout=30)
    c.row_factory = sqlite3.Row
    return c


def _stored_fingerprint(path: Path) -> Optional[str]:
    if not path.is_file():
        return None
    try:
        with closing(_connect(path)) as db:
            row = db.execute("SELECT value FROM raw_meta WHERE key='fingerprint'").fetchone()
            return row[0] if row else None
    except sqlite3.Error:
        return None


def _package_hashes(package: Path) -> set:
    """Content hashes of the package's own files, so a zip member that repeats one is not indexed twice."""
    from app.services.structured_package import _sha
    skip = {"drive_imports", "reports"}
    return {_sha(p) for p in package.rglob("*")
            if p.is_file() and not (set(p.relative_to(package).parts[:1]) & skip)}


def sync(force: bool = False) -> dict:
    """Rebuild the raw index when its inputs changed. Returns a short report."""
    package = _package()
    target = get_settings().raw_index_db
    rows_in, originals = row_files(package), original_files(package)
    if not rows_in and not originals:
        return {"skipped": "no raw data in the package"}
    fp = _fingerprint(rows_in + originals)
    if not force and _stored_fingerprint(target) == fp:
        return {"skipped": "unchanged"}
    started = time.time()
    report = {"row_files": len(rows_in), "row_chunks": 0, "original_files": len(originals), "files": 0,
              "chunks": 0, "duplicates": 0, "unsupported": [], "skipped": [], "failed": []}
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".building")
    tmp.unlink(missing_ok=True)
    with closing(_connect(tmp)) as db:
        db.executescript("""
        PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF;
        CREATE VIRTUAL TABLE raw_fts USING fts5(id UNINDEXED, path UNINDEXED, meta UNINDEXED, text,
            tokenize='porter unicode61');
        CREATE TABLE raw_meta(key TEXT PRIMARY KEY, value TEXT);""")
        n = 0

        def put(chunks: Iterable[Tuple[str, dict]], counter: str):
            nonlocal n
            batch = []
            for text, meta in chunks:
                batch.append((f"raw-{n}", meta["source"], json.dumps(meta, ensure_ascii=False), text))
                n += 1
                report[counter] += 1
                if len(batch) >= 5000:
                    db.executemany("INSERT INTO raw_fts(id, path, meta, text) VALUES (?,?,?,?)", batch)
                    batch = []
            if batch:
                db.executemany("INSERT INTO raw_fts(id, path, meta, text) VALUES (?,?,?,?)", batch)

        put(row_chunks(rows_in, _titles(package)), "row_chunks")
        put(original_chunks(originals, _package_hashes(package), report), "chunks")
        db.execute("INSERT INTO raw_fts(raw_fts) VALUES ('optimize')")
        db.execute("INSERT INTO raw_meta VALUES ('fingerprint', ?)", (fp,))
        db.commit()
    for attempt in range(5):                     # a search may hold the old file open for a moment (Windows)
        try:
            os.replace(tmp, target)
            break
        except PermissionError:
            time.sleep(1)
    report["seconds"] = round(time.time() - started, 1)
    log.info("Raw evidence index: %d row chunks, %d chunks from %d originals (%d duplicates) in %.0fs",
             report["row_chunks"], report["chunks"], report["files"], report["duplicates"], report["seconds"])
    return report


# ------------------------------------------------------------------ search
def _fts(db, match: str, k: int, how: str) -> List[Document]:
    rows = db.execute("SELECT id, meta, text, bm25(raw_fts) AS score FROM raw_fts WHERE raw_fts MATCH ? "
                      "ORDER BY score LIMIT ?", (match, k)).fetchall()
    return [Document(id=r["id"], page_content=r["text"],
                     metadata={**json.loads(r["meta"]), "match": how, "keyword_score": round(-r["score"], 4)})
            for r in rows]


def search(query: str, k: int = 3) -> List[Document]:
    """Raw hits for a question: rows with its exact numbers / codes first, then its rarest words (BM25)."""
    from app.services.knowledge_base import _salient_terms, lexical_match
    path = get_settings().raw_index_db
    if not path.is_file():
        return []
    terms = _salient_terms(query)
    exact = " OR ".join('"' + t.replace('"', "") + '"' for t in terms)
    words = lexical_match(query)
    out: Dict[str, Document] = {}
    try:
        with closing(_connect(path)) as db:
            for match, how in ((exact, "exact"), (words, "lexical")):
                if match and len(out) < k:
                    for d in _fts(db, match, k, how):
                        out.setdefault(d.page_content, d)
    except sqlite3.Error:
        log.exception("Raw evidence search failed")
        return []
    return list(out.values())[:k]
