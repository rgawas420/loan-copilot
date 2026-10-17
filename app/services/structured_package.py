import csv
import hashlib
import io
import json
import logging
import re
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

from app.core.config import BASE_DIR, get_settings
from app.rag import lookup
from app.services import kb_versions, policy_facts
from app.services.ingestion import Part
from app.services.knowledge_base import _db

log = logging.getLogger(__name__)
BY = "system (structured package)"
PREFIX = "Structured Package/"
META_ROWS_KEY = "structured_package:rows"
META_FACTS_KEY = "structured_package:facts"
PACKAGE_VERSION = "2"             # bump when the rows built from the package change: the next sync re-imports
                                  # 2: contacts split back into their RM lists (contact_evidence.csv)


def package_dir() -> Path:
    configured = get_settings().structured_data_dir
    if configured and str(configured) not in ("", "."):
        return configured
    return BASE_DIR / "data" / "Urban_Money_RAG_Data"


def data_dir() -> Path:
    return package_dir() / "data"


def present() -> bool:
    d = data_dir()
    return d.is_dir() and (d / "contacts.csv").is_file()


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _rows(path: Path) -> List[dict]:
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def _sources() -> Dict[str, dict]:
    path = data_dir() / "sources.csv"
    return {r.get("source_id", ""): r for r in _rows(path)} if path.is_file() else {}


def _parse_locator(raw: str) -> str:
    try:
        loc = json.loads(raw or "{}")
    except json.JSONDecodeError:
        return (raw or "")[:60]
    if not isinstance(loc, dict):
        return ""
    for keys in (("sheet", "row", "cell"), ("sheet", "row"), ("line_start", "line_end")):
        bits = []
        for key in keys:
            if loc.get(key) not in (None, ""):
                bits.append(f"{key}: {loc[key]}")
        if bits:
            return ", ".join(bits)[:60]
    return ""


def _part(rows: Iterable[str], label: str) -> List[Part]:
    items = [r for r in rows if r.strip()]
    return [Part(label=label, rows=items)] if items else []


ROLES = {"banker_or_rm": "RM", "connector": "Connector"}     # the package's role codes, as partners read them


def _contact_row(r: dict) -> str:
    bits = []
    if r.get("lender_name"):
        bits.append(f"Lender Name: {r['lender_name']}")
    if r.get("product"):
        bits.append(f"Type of Loan: {r['product']}")
    if r.get("city"):
        bits.append(f"City: {r['city']}")
    if r.get("state"):
        bits.append(f"State: {r['state']}")
    if r.get("name"):
        bits.append(f"Bank/ NBFC RM Name: {r['name']}")
    if r.get("phone_e164"):
        bits.append(f"Bank/ NBFC RM Contact No: {r['phone_e164']}")
    if r.get("email"):
        bits.append(f"Email: {r['email']}")
    if r.get("contact_role"):
        bits.append(f"Designation: {ROLES.get(r['contact_role'], r['contact_role'])}")
    if r.get("approval_status"):
        bits.append(f"Approval Status: {r['approval_status']}")
    return " | ".join(bits)


def _slug(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9 ._&()-]+", " ", s).strip(" .")[:80] or "list"


def contact_files(d: Path, sources: Dict[str, dict]) -> Dict[str, Tuple[str, List[Part]]]:
    """{published path: (title, parts)}: the contacts split back into the RM lists they came from.

    The package merges every person into one contacts.csv, but the lists differ in age (Jan, May, Jun, Aug 2026
    ...), and the banker directory ranks a person by the newest list naming them there, from the list's title.
    contact_evidence.csv says which lists each contact appears in, so each list becomes its own row file (titled
    as the list) holding its contacts; a contact in several lists is in each. Contacts with no evidence stay in
    'Structured Package/contacts.csv' (no known date)."""
    lists: Dict[str, set] = {}
    ev = d / "contact_evidence.csv"
    if ev.is_file():
        for r in _rows(ev):
            if r.get("contact_id") and r.get("source_id"):
                lists.setdefault(r["contact_id"], set()).add(r["source_id"])
    rows: Dict[str, List[str]] = {}
    for r in _rows(d / "contacts.csv"):
        text = _contact_row(r)
        if text:
            for sid in sorted(lists.get(r.get("contact_id", ""), ())) or [""]:
                rows.setdefault(sid, []).append(text)
    out = {}
    for sid, items in rows.items():
        if not sid:
            out[_rel("contacts.csv")] = ("Structured contacts", _part(items, "Sheet: contacts"))
            continue
        title = (sources.get(sid, {}).get("title") or sid).strip()
        out[f"{PREFIX}contacts/{_slug(title)} [{sid[:8]}]"] = (title, _part(items, "Sheet: contacts"))
    return out


def _codes_rows(path: Path, sources: Dict[str, dict]) -> List[Part]:
    out = []
    for r in _rows(path):
        bits = []
        if r.get("lender_name"):
            bits.append(f"BANK NAME: {r['lender_name']}")
        if r.get("product"):
            bits.append(f"PRODUCT: {r['product']}")
        if r.get("code_value") or r.get("code_raw"):
            bits.append(f"CODE: {r.get('code_value') or r.get('code_raw')}")
        if r.get("location_scope"):
            bits.append(f"LOCATION: {r['location_scope']}")
        src = sources.get(r.get("source_id", ""), {})
        if src.get("title"):
            bits.append(f"SOURCE TITLE: {src['title']}")
        if bits:
            out.append(" | ".join(bits))
    return _part(out, "Sheet: codes")


def _payout_rows(path: Path, sources: Dict[str, dict]) -> List[Part]:
    out = []
    for r in _rows(path):
        bits = []
        if r.get("lender_name"):
            bits.append(f"BANK NAME: {r['lender_name']}")
        if r.get("product"):
            bits.append(f"PRODUCT: {r['product']}")
        payout = r.get("payout_percent")
        if payout:
            bits.append(f"PAYOUT: {payout}%")
        elif r.get("payout_raw"):
            bits.append(f"PAYOUT: {r['payout_raw']}")
        if r.get("conditions"):
            bits.append(f"Conditions: {r['conditions']}")
        if r.get("source_period_hint"):
            bits.append(f"Period: {r['source_period_hint']}")
        src = sources.get(r.get("source_id", ""), {})
        if src.get("title"):
            bits.append(f"SOURCE TITLE: {src['title']}")
        if bits:
            out.append(" | ".join(bits))
    return _part(out, "Sheet: payouts")


def _serviceability_rows(path: Path, sources: Dict[str, dict]) -> List[Part]:
    out = []
    for r in _rows(path):
        bits = []
        if r.get("lender_name"):
            bits.append(f"BANK NAME: {r['lender_name']}")
        if r.get("product"):
            bits.append(f"PRODUCT: {r['product']}")
        if r.get("pincode"):
            bits.append(f"Pincode: {r['pincode']}")
        if r.get("city"):
            bits.append(f"City: {r['city']}")
        if r.get("state"):
            bits.append(f"State: {r['state']}")
        if r.get("serviceability_status"):
            bits.append(f"Status: {r['serviceability_status']}")
        src = sources.get(r.get("source_id", ""), {})
        if src.get("title"):
            bits.append(f"SOURCE TITLE: {src['title']}")
        if bits:
            out.append(" | ".join(bits))
    return _part(out, "Sheet: serviceability")


ROW_SPECS = {
    "urban_money_codes.csv": {"title": "Structured Urban Money codes", "category": "Codes", "builder": _codes_rows},
    "payouts.csv": {"title": "Structured payouts", "category": "Payout", "builder": _payout_rows},
    "serviceability.csv": {"title": "Structured serviceability", "category": "Pincode list", "builder": _serviceability_rows},
}


def _rel(name: str) -> str:
    return PREFIX + name


def _row_fingerprint(d: Path) -> str:
    h = hashlib.sha256(PACKAGE_VERSION.encode())
    for name in sorted([*ROW_SPECS, "contacts.csv", "contact_evidence.csv", "sources.csv"]):
        path = d / name
        if path.is_file():
            h.update(name.encode())
            h.update(_sha(path).encode())
    return h.hexdigest()


FIELD_TO_FACT = {
    "roi": "roi",
    "ltv": "ltv",
    "foir": "foir",
    "cibil_score": "min_cibil",
    "salary": "min_income",
    "tenure": "tenure",
    "age": "age",
}


def _fact_csv(d: Path, sources: Dict[str, dict]) -> str:
    src = d / "bank_parameters.csv"
    if not src.is_file():
        return ""
    out = io.StringIO()
    fields = ["lender", "product", "fact", "value", "unit", "customer_category", "effective_from",
              "effective_until", "source", "page", "source_url", "source_type"]
    writer = csv.DictWriter(out, fieldnames=fields)
    writer.writeheader()
    for r in _rows(src):
        field = (r.get("field") or "").strip().lower()
        fact = FIELD_TO_FACT.get(field)
        if not fact and field == "loan_amount":
            op = (r.get("operator") or "").strip().lower()
            fact = "max_amount" if op in ("lte", "lt", "eq") else "min_amount" if op in ("gte", "gt") else ""
        if not fact:
            continue
        value = (r.get("numeric_value") or r.get("text_value") or "").strip()
        if not value:
            continue
        src_row = sources.get(r.get("source_id", ""), {})
        category = " | ".join(x for x in (r.get("program", ""), r.get("scope", "")) if x)
        writer.writerow({
            "lender": (r.get("lender_name") or "").strip(),
            "product": (r.get("product") or "").strip(),
            "fact": fact,
            "value": value,
            "unit": (r.get("unit") or "").strip(),
            "customer_category": category[:60],
            "effective_from": (r.get("effective_from") or "").strip(),
            "effective_until": (r.get("effective_to") or "").strip(),
            "source": (src_row.get("title") or r.get("source_id") or "Structured bank parameters")[:300],
            "page": _parse_locator(r.get("locator", ""))[:20],
            "source_url": (r.get("source_url") or src_row.get("source_url") or "")[:500],
            "source_type": "internal",
        })
    return out.getvalue()


def _content_sha(parts: List[Part]) -> Tuple[str, int]:
    """(sha, size) of rows built from the package (a split contacts list has no file of its own)."""
    blob = "\n".join(r for p in parts for r in p.rows).encode()
    return hashlib.sha256(blob).hexdigest(), len(blob)


def _upsert_row_source(db, rel: str, path: Optional[Path], meta: dict, parts: List[Part]):
    sha, size = (_sha(path), path.stat().st_size) if path is not None else _content_sha(parts)
    sample = "\n".join(r for p in parts for r in p.rows[:3])[:3000]
    kb_versions.register(rel, sha, size, sample=sample, by=BY, db=db)
    clean = {k: str(meta.get(k) or "").strip()[:120] for k in ("title", "bank", "product", "category")}
    db.execute("UPDATE kb_docs SET title=?, bank=?, product=?, category=?, doc_type=?, meta_source='admin', updated=? WHERE path=?",
               (clean["title"], clean["bank"], clean["product"], clean["category"], clean["category"],
                datetime.now(timezone.utc).isoformat(timespec="seconds"), rel))
    chunk_meta = kb_versions.chunk_meta(rel, sha) or {**meta, "sha": sha[:12]}
    return lookup.index_rows(db, rel, parts, chunk_meta)


def sync() -> Optional[dict]:
    d = data_dir()
    if not d.is_dir():
        return None
    report = {"row_files": 0, "row_rows": 0, "facts": None}
    source_map = _sources()
    fp = _row_fingerprint(d)
    facts_file = d / "bank_parameters.csv"
    facts_fp = _sha(facts_file) if facts_file.is_file() else ""
    gone: List[str] = []
    with closing(_db()) as db:
        prior = db.execute("SELECT value FROM kb_meta WHERE key=?", (META_ROWS_KEY,)).fetchone()
        if not prior or prior[0] != fp:
            contacts = contact_files(d, source_map) if (d / "contacts.csv").is_file() else {}
            for rel, (title, parts) in contacts.items():
                meta = {"title": title, "category": "Contacts", "bank": "", "product": ""}
                report["row_rows"] += _upsert_row_source(db, rel, None, meta, parts)
                report["row_files"] += 1
            gone = [r[0] for r in db.execute("SELECT path FROM kb_row_files WHERE path LIKE ?", (PREFIX + "contacts%",))
                    if r[0] not in contacts]
            for rel in gone:                              # a list no longer in the package
                lookup.remove_rows(db, rel)
            for name, spec in ROW_SPECS.items():
                path = d / name
                rel = _rel(name)
                if not path.is_file():
                    lookup.remove_rows(db, rel)
                    continue
                builder = spec["builder"]
                parts = builder(path, source_map) if builder.__code__.co_argcount == 2 else builder(path)
                meta = {"title": spec["title"], "category": spec["category"], "bank": "", "product": ""}
                report["row_rows"] += _upsert_row_source(db, rel, path, meta, parts)
                report["row_files"] += 1
            db.execute("INSERT OR REPLACE INTO kb_meta(key, value) VALUES (?,?)", (META_ROWS_KEY, fp))
            db.commit()
    for rel in gone:                                      # after the commit: disable() takes its own connection
        kb_versions.disable(rel, "no longer in the structured package")
    with closing(_db()) as db:
        prior = db.execute("SELECT value FROM kb_meta WHERE key=?", (META_FACTS_KEY,)).fetchone()
        if facts_fp and (not prior or prior[0] != facts_fp):
            text = _fact_csv(d, source_map)
            report["facts"] = policy_facts.import_csv(text, BY) if text.strip() else {"rows": 0, "added": 0, "skipped": 0}
            db.execute("INSERT OR REPLACE INTO kb_meta(key, value) VALUES (?,?)", (META_FACTS_KEY, facts_fp))
            db.commit()
        elif facts_fp:
            report["facts"] = {"skipped": "unchanged"}
    return report
