"""Append-only delivery intake, run before the existing KB sync.

JSONL is authoritative. Existing IDs are never overwritten; changed IDs are
reported for review. Raw staging is archived, never published as shared evidence.
"""
import csv
import hashlib
import json
import shutil
import tempfile
import threading
from pathlib import Path

_lock = threading.Lock()
IDS = {"contacts": "contact_id", "contact_evidence": "evidence_id", "policy_chunks": "chunk_id",
       "policy_claims": "claim_id", "fact_candidates": "candidate_id", "faqs": "faq_id",
       "bank_parameters": "rule_id", "eligibility_rules": "rule_id", "sources": "source_version_id",
       "source_rows": "row_id"}


def digest(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def records(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        if path.suffix == ".csv":
            yield from csv.DictReader(stream)
        else:
            for line in stream:
                if line.strip():
                    row = json.loads(line)
                    if not isinstance(row, dict):
                        raise ValueError(f"{path.name}: expected an object")
                    yield row


def identity(stem, row):
    if stem == "sheet_inventory":
        return json.dumps([row.get("source_version_id"), row.get("sheet")])
    key = IDS.get(stem, "record_id")
    if row.get(key):
        return str(row[key])
    return hashlib.sha256(canonical(row).encode()).hexdigest()


def canonical(row):
    return json.dumps(row, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def resolve_file(path):
    path = Path(path)
    # Some downloads extract a directory named source_rows.jsonl containing the file.
    if path.is_dir() and (path / path.name).is_file():
        return path / path.name
    if not path.is_file():
        raise FileNotFoundError(str(path))
    return path


def within(base, relative):
    target = (base / relative).resolve()
    if not target.is_relative_to(base.resolve()):
        raise ValueError("Destination must stay inside the data package")
    return target


def copy_new(source, target):
    """Never replace an existing file, including on an interrupted/repeated run."""
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        with target.open("xb") as out, source.open("rb") as inp:
            shutil.copyfileobj(inp, out)
    except FileExistsError:
        if digest(source) != digest(target):
            raise ValueError(f"Destination collision: {target}")


def _known(base, stem):
    directories = [base / "data", *sorted((base / "batches").glob("*/data"))]
    known = {}
    for directory in directories:
        path = directory / (stem + ".jsonl")
        if not path.is_file() and path.with_suffix(".csv").is_file():
            path = path.with_suffix(".csv")
        if path.is_file():
            for row in records(path):
                known.setdefault(identity(stem, row), hashlib.sha256(canonical(row).encode()).digest())
    return known


def _dataset(source, target, base, label, report):
    stem = source.stem
    entry = {"found": 0, "new": 0, "duplicates": 0, "conflicts": 0, "updated": 0}
    report["datasets"][stem] = entry
    # The common case avoids rebuilding a cross-package record ledger.
    if target.is_file() and digest(source) == digest(target):
        for row in records(source):
            entry["found"] += 1
        entry["duplicates"] = entry["found"]
        return
    known = _known(base, stem)
    novel, conflicts = [], []
    for row in records(source):
        entry["found"] += 1
        key = identity(stem, row)
        content = hashlib.sha256(canonical(row).encode()).digest()
        if key in known:
            if known[key] == content:
                entry["duplicates"] += 1
            else:
                entry["conflicts"] += 1
                conflicts.append(key)
            continue
        known[key] = content
        novel.append(row)
    entry["new"] = len(novel)
    if conflicts:
        entry["conflicting_ids"] = conflicts[:50]
    if not novel:
        return
    # Immutable delta package: old files, citations and versions stay intact.
    version = digest(source)[:16]
    destination = base / "batches" / f"{label}-{version}"
    text = "".join(canonical(r) + "\n" for r in novel)
    if destination.exists():
        raise ValueError(f"Delta collision: {destination}")
    # Publish the complete package in one rename, so a stopped import exposes no partial dataset.
    with tempfile.TemporaryDirectory(prefix=".delivery-", dir=base) as temporary:
        staged = Path(temporary) / "package"
        data = staged / "data"
        data.mkdir(parents=True)
        output = data / (stem + ".jsonl")
        output.write_text(text, encoding="utf-8")
        fields = list(dict.fromkeys(k for r in novel for k in r))
        with output.with_suffix(".csv").open("x", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields)
            writer.writeheader()
            writer.writerows({k: canonical(v) if isinstance(v, (dict, list)) else v for k, v in r.items()}
                             for r in novel)
        companions = ["sources.jsonl", "sources.csv"]
        if stem == "contacts":
            companions.append("contact_evidence.jsonl")
        for name in companions:
            companion = source.parent / name
            if companion.is_file() and companion.name != output.name:
                copy_new(companion, data / name)
        destination.parent.mkdir(parents=True, exist_ok=True)
        staged.rename(destination)


def sync():
    from app.services.structured_package import package_dir
    base = package_dir()
    config = base / "delivery_sources.json"
    if not config.is_file():
        return None
    with _lock:
        settings = json.loads(config.read_text(encoding="utf-8"))
        result = {"deliveries": [], "failures": []}
        from app.services.knowledge_base import kb_root
        from app.services.ingestion import ALLOWED_EXTENSIONS
        policy_root = kb_root()
        policy_hashes = {digest(p) for p in policy_root.rglob("*") if p.is_file()} if policy_root else set()
        for item in settings["sources"]:
            report = {"name": item["name"], "datasets": {}, "files_found": 0, "files_skipped": 0,
                      "files_added": 0, "staging_only": item.get("kind") == "staging"}
            result["deliveries"].append(report)
            try:
                target = within(base, item["destination"])
                if item.get("kind") == "staging":
                    source = resolve_file(item["path"])
                    report["files_found"] = 1
                    _archive_staging(source, target, report)
                    continue
                source = Path(item["path"])
                if not source.is_dir():
                    raise FileNotFoundError(str(source))
                for file in sorted(source.rglob("*")):
                    if not file.is_file() or any(p.startswith(".") for p in file.relative_to(source).parts):
                        continue
                    report["files_found"] += 1
                    rel = file.relative_to(source)
                    dest = target / rel
                    same = dest.is_file() and digest(file) == digest(dest)
                    if rel.parts[0] == "data" and (file.suffix == ".jsonl" or
                            (file.suffix == ".csv" and not file.with_suffix(".jsonl").is_file())):
                        if file.stem == "source_rows":
                            _archive_staging(file, dest, report)
                            continue
                        else:
                            _dataset(file, dest, base, item["name"], report)
                    elif not same and rel.parts[0] != "data":
                        # Keep operational resources in their corresponding batch folders.
                        versioned = dest if not dest.exists() else dest.with_name(dest.stem + "-" + digest(file)[:16] + dest.suffix)
                        copy_new(file, versioned)
                        report["files_added"] += 1
                    if rel.parts[0] == "policies" and file.suffix.lower() in ALLOWED_EXTENSIONS:
                        sha = digest(file)
                        if sha not in policy_hashes:
                            if policy_root is None:
                                raise ValueError("Configure URBAN_MONEY_DIR before publishing policy documents")
                            published = policy_root / "Imported Deliveries" / item["name"] / (file.stem + "-" + sha[:16] + file.suffix)
                            copy_new(file, published)
                            policy_hashes.add(sha)
                            report["policy_files_published"] = report.get("policy_files_published", 0) + 1
                        else:
                            report["policy_files_already_present"] = report.get("policy_files_already_present", 0) + 1
                    if same:
                        report["files_skipped"] += 1
            except Exception as exc:
                result["failures"].append({"source": item["name"], "error": f"{type(exc).__name__}: {exc}"})
        reports = base / "reports"
        reports.mkdir(parents=True, exist_ok=True)
        # A content-addressed audit report is repeatable and does not replace old reports.
        payload = json.dumps(result, indent=2, ensure_ascii=False)
        name = hashlib.sha256(payload.encode()).hexdigest()[:16]
        path = reports / f"delivery-import-{name}.json"
        if not path.exists():
            path.write_text(payload + "\n", encoding="utf-8")
        return result


def _archive_staging(source, target, report):
    count = sum(1 for _ in records(source))
    same = target.is_file() and digest(source) == digest(target)
    report["datasets"]["source_rows"] = {"found": count, "new": 0 if same else count,
                                            "duplicates": count if same else 0, "updated": 0,
                                            "indexed": 0, "reason": "internal_staging; keyword-searchable through the raw evidence index"}
    if same:
        report["files_skipped"] += 1
    else:
        dest = target if not target.exists() else target.with_name(target.stem + "-" + digest(source)[:16] + target.suffix)
        copy_new(source, dest)
        report["files_added"] += 1
