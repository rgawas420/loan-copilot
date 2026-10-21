"""The delivered structured data packages (data/Urban_Money_RAG_Data, STRUCTURED_DATA_DIR) in the row index and
the policy facts.

A package is a folder with data/*.csv: codes, payouts and serviceability become exact-lookup rows (one row file
each), contacts become RM-list rows for the banker directory (one row file per source list, so each person keeps
the list's date), and bank parameters become PENDING policy facts. Every record of a package says "pending", so
its rows are marked "imported package, pending approval" (app/services/kb_versions.py).

Packages: the main one (<package dir>/data, published as "Structured Package/...") and each later delivery kept
beside it in <package dir>/batches/<name>/data (published as "Structured Package/batches/<name>/..."). A batch is
an addition: it never replaces the main package's rows. Deliveries differ in their columns (contact_role / role,
payout_raw / numeric_payout_candidates, serviceability_status / listed_status ...), so each builder reads both.
Employers, rules, requirements, claims, candidate facts, FAQs, bank parameters and policy chunks are also
imported as reference rows. All imported tables feed keyword retrieval as well as exact table lookups;
policy facts still require approval before the approved-fact answer path uses them.
Raw staging rows (source_rows.jsonl) are not imported here: the tables above hold their business content. They are
keyword-searchable through their own index (app/services/raw_evidence.py), marked as raw, unreviewed data.

A package is imported again when its files change, and also when its rows are missing from the row index (a sync
must never leave the lookups empty because a fingerprint said "unchanged").
"""
import csv
import hashlib
import io
import json
import logging
import re
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Iterable, Iterator, List, Optional, Tuple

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
PACKAGE_VERSION = "5"             # bump when the rows built from the package change: the next sync re-imports
                                  # 2: contacts split back into their RM lists (contact_evidence.csv)
                                  # 3: batches, both column layouts, code holders / asset and area conditions
                                  # 5: policy chunks of derived compilations left out
# Sources the package marks as compilations of other files ("Merged_All_Files_Single_Sheet", "Loan Reference
# Master"): their policy chunks repeat every lender's rows, so a question about one lender matched hundreds of them
# and they outranked the original documents. The originals' own chunks (or files) are kept.
COMPILATION = "derived_compilation"


@dataclass
class Package:
    name: str                     # "" for the main package
    data: Path
    prefix: str

    def key(self, base: str) -> str:
        return base if not self.name else f"{base}:{self.name}"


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


def packages() -> List[Package]:
    """The main package and every batch beside it that has data."""
    out = [Package("", data_dir(), PREFIX)] if data_dir().is_dir() else []
    batches = package_dir() / "batches"
    if batches.is_dir():
        for b in sorted(p for p in batches.iterdir() if (p / "data").is_dir()):
            out.append(Package(b.name, b / "data", f"{PREFIX}batches/{_slug(b.name)}/"))
    return out


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _rows(path: Path) -> List[dict]:
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def _records(d: Path, stem: str) -> Iterator[dict]:
    """The rows of <stem>.csv, else of <stem>.jsonl (a delivery may ship only one of them)."""
    if (d / f"{stem}.csv").is_file():
        yield from _rows(d / f"{stem}.csv")
    elif (d / f"{stem}.jsonl").is_file():
        with open(d / f"{stem}.jsonl", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    yield json.loads(line)


def _sources(d: Optional[Path] = None) -> Dict[str, dict]:
    d = d or data_dir()
    path = d / "sources.csv"
    return {r.get("source_id", ""): r for r in _rows(path)} if path.is_file() else {}


def _json(raw) -> object:
    if isinstance(raw, (dict, list)):
        return raw
    try:
        return json.loads(raw or "null")
    except (json.JSONDecodeError, TypeError):
        return None


def _parse_locator(raw: str) -> str:
    loc = _json(raw)
    if not isinstance(loc, dict):
        return (raw or "")[:60] if loc is None else ""
    for keys in (("sheet", "row", "cell"), ("sheet", "row"), ("line_start", "line_end")):
        bits = [f"{key}: {loc[key]}" for key in keys if loc.get(key) not in (None, "")]
        if bits:
            return ", ".join(bits)[:60]
    return ""


def _part(rows: Iterable[str], label: str) -> List[Part]:
    items = [r for r in rows if r.strip()]
    return [Part(label=label, rows=items)] if items else []


ROLES = {"banker_or_rm": "RM", "connector": "Connector"}     # the package's role codes, as partners read them


def _role(raw: str) -> str:
    raw = (raw or "").strip()
    if raw in ROLES:
        return ROLES[raw]
    if re.search(r"(?i)\brm\b|banker|relationship", raw):
        return "RM"                       # "Bank/ NBFC RM Name", "RM_NAME", "Banker name": the column it came from
    return raw.replace("_", " ").title()


def _contact_row(r: dict) -> str:
    bits = []
    for label, key in (("Lender Name", "lender_name"), ("Type of Loan", "product"), ("City", "city"),
                       ("State", "state"), ("Bank/ NBFC RM Name", "name"), ("Bank/ NBFC RM Contact No", "phone_e164"),
                       ("Email", "email")):
        if r.get(key):
            bits.append(f"{label}: {r[key]}")
    role = r.get("contact_role") or r.get("role")
    if role:
        bits.append(f"Designation: {_role(role)}")
    if r.get("approval_status"):
        bits.append(f"Approval Status: {r['approval_status']}")
    return " | ".join(bits)


def _slug(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9 ._&()-]+", " ", s).strip(" .")[:80] or "list"


def contact_files(d: Path, sources: Dict[str, dict], prefix: str = PREFIX) -> Dict[str, Tuple[str, List[Part]]]:
    """{published path: (title, parts)}: the contacts split back into the RM lists they came from.

    A package merges every person into one contacts table, but the lists differ in age (Jan, May, Jun, Aug 2026
    ...), and the banker directory ranks a person by the newest list naming them there, from the list's title.
    contact_evidence says which lists each contact appears in, so each list becomes its own row file (titled as
    the list) holding its contacts; a contact in several lists is in each. Contacts with no evidence stay in
    '<prefix>contacts.csv' (no known date)."""
    lists: Dict[str, set] = {}
    for r in _records(d, "contact_evidence"):
        if r.get("contact_id") and r.get("source_id"):
            lists.setdefault(r["contact_id"], set()).add(r["source_id"])
    rows: Dict[str, List[str]] = {}
    for r in _records(d, "contacts"):
        text = _contact_row(r)
        if text:
            for sid in sorted(lists.get(r.get("contact_id", ""), ())) or [""]:
                rows.setdefault(sid, []).append(text)
    out = {}
    for sid, items in rows.items():
        if not sid:
            out[f"{prefix}contacts.csv"] = ("Structured contacts", _part(items, "Sheet: contacts"))
            continue
        title = (sources.get(sid, {}).get("title") or sid).strip()
        out[f"{prefix}contacts/{_slug(title)} [{sid[:8]}]"] = (title, _part(items, "Sheet: contacts"))
    return out


def _source_title(r: dict, sources: Dict[str, dict]) -> str:
    return (sources.get(r.get("source_id", ""), {}).get("title") or "").strip()


def _codes_rows(path: Path, sources: Dict[str, dict]) -> List[Part]:
    out = []
    for r in _rows(path):
        bits = []
        for label, value in (("BANK NAME", r.get("lender_name")), ("PRODUCT", r.get("product")),
                             ("CODE", r.get("code_value") or r.get("code_raw")), ("CODE HOLDER", r.get("code_in_name")),
                             ("CONDITIONS", r.get("asset_conditions")), ("LOCATION", r.get("location_scope")),
                             ("SOURCE TITLE", _source_title(r, sources))):
            if value and str(value).strip():
                bits.append(f"{label}: {str(value).strip()}")
        if bits:
            out.append(" | ".join(bits))
    return _part(out, "Sheet: codes")


def _candidates(raw) -> List[str]:
    """Percentages a delivery normalised under an explicit payout header ("H: 0.6%")."""
    out = []
    for c in _json(raw) or []:
        if isinstance(c, dict) and c.get("percent") not in (None, ""):
            out.append(f"{c.get('column') or '?'}: {c['percent']}%")
    return out


def _payout_rows(path: Path, sources: Dict[str, dict]) -> List[Part]:
    out = []
    for r in _rows(path):
        bits = []
        if r.get("lender_name"):
            bits.append(f"BANK NAME: {r['lender_name']}")
        if r.get("product"):
            bits.append(f"PRODUCT: {r['product'].strip()}")
        payout = r.get("payout_percent")
        cands = _candidates(r.get("numeric_payout_candidates"))
        if payout:
            bits.append(f"PAYOUT: {payout}%")
        elif r.get("payout_raw"):
            bits.append(f"PAYOUT: {r['payout_raw']}")
        elif cands:
            bits.append("PAYOUT: " + ", ".join(cands))
        elif isinstance(_json(r.get("values")), dict) and _json(r.get("values")):
            cells = _json(r.get("values"))
            bits.append("VALUES: " + ", ".join(f"{k}: {v}" for k, v in list(cells.items())[:8]))   # as in the sheet
        ctx = _json(r.get("context"))
        cond = r.get("conditions") or (ctx.get("section") if isinstance(ctx, dict) else "")
        if cond:
            bits.append(f"Conditions: {str(cond)[:200]}")
        if r.get("normalization_status") and r["normalization_status"] != "normalized":
            bits.append(f"Review: {r['normalization_status'].replace('_', ' ')}")
        if r.get("source_period_hint"):
            bits.append(f"Period: {r['source_period_hint']}")
        if _source_title(r, sources):
            bits.append(f"SOURCE TITLE: {_source_title(r, sources)}")
        if len(bits) > 1:
            out.append(" | ".join(bits))
    return _part(out, "Sheet: payouts")


def _serviceability_rows(path: Path, sources: Dict[str, dict]) -> List[Part]:
    out = []
    for r in _rows(path):
        bits = []
        limit = " ".join(x for x in (r.get("geographic_limit"), r.get("geographic_limit_unit")) if x)
        for label, value in (("BANK NAME", r.get("lender_name")), ("PRODUCT", r.get("product")),
                             ("Pincode", r.get("pincode")), ("City", r.get("city")), ("State", r.get("state")),
                             ("Status", r.get("serviceability_status") or r.get("listed_status")),
                             ("Area", r.get("area")), ("Restriction", r.get("restriction_scope")),
                             ("Limit", limit), ("SOURCE TITLE", _source_title(r, sources))):
            if value and str(value).strip():
                bits.append(f"{label}: {str(value).strip()}")
        if bits:
            out.append(" | ".join(bits))
    return _part(out, "Sheet: serviceability")


def _business_rows(path: Path, sources: Dict[str, dict]) -> List[Part]:
    """Keep business records searchable with their original labels and review status."""
    rows = []
    for record in _records(path.parent, path.stem):
        if path.stem == "policy_chunks" and sources.get(record.get("source_id", ""), {}).get("category") == COMPILATION:
            continue
        bits = ["Imported business data; verify pending records before applying lending rules"]
        for key, value in record.items():
            if value is None or value == "" or key in {"embedding", "vector"}:
                continue
            rendered = json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else str(value)
            bits.append(f"{key.replace('_', ' ')}: {rendered}")
        title = _source_title(record, sources)
        if title:
            bits.append(f"SOURCE TITLE: {title}")
        rows.append(" | ".join(bits))
    return _part(rows, f"Sheet: {path.stem}")


ROW_SPECS = {
    "urban_money_codes.csv": {"title": "Structured Urban Money codes", "category": "Codes", "builder": _codes_rows},
    "payouts.csv": {"title": "Structured payouts", "category": "Payout", "builder": _payout_rows},
    "serviceability.csv": {"title": "Structured serviceability", "category": "Pincode list", "builder": _serviceability_rows},
}
ROW_SPECS.update({name + ".csv": {"title": "Structured " + name.replace("_", " "),
                                  "category": "Company list" if name == "employers" else "Reference",
                                  "builder": _business_rows}
                  for name in ("employers", "eligibility_rules", "document_requirements", "policy_claims",
                               "fact_candidates", "faqs", "bank_parameters", "policy_chunks")})


def _rel(name: str, prefix: str = PREFIX) -> str:
    return prefix + name


def _row_fingerprint(d: Path) -> str:
    h = hashlib.sha256(PACKAGE_VERSION.encode())
    for name in sorted([*ROW_SPECS, *(Path(n).stem + ".jsonl" for n in ROW_SPECS), "contacts.csv", "contacts.jsonl", "contact_evidence.csv", "contact_evidence.jsonl",
                        "sources.csv"]):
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
        value = (r.get("numeric_value") or r.get("text_value") or r.get("value_raw") or "").strip()
        if not value:
            continue
        src_row = sources.get(r.get("source_id", ""), {})
        scope = _json(r.get("scope"))
        program = r.get("program") or (scope.get("program") if isinstance(scope, dict) else "") or ""
        category = " | ".join(x for x in (program, r.get("scope", "") if not isinstance(scope, dict) else "") if x)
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
    count = lookup.index_rows(db, rel, parts, chunk_meta)
    # Also expose business rows to ordinary questions, not only the table-intent router.
    # Group rows to bound the size of the second full-text index; no embedding download is needed.
    from app.services.knowledge_base import _index_keywords, chunk_ids
    from langchain_core.documents import Document
    rows = [row for part in parts for row in part.rows]
    docs = [Document(page_content="Source: " + rel + "\n" + "\n".join(rows[i:i + 10]),
                     metadata={**chunk_meta, "source": rel, "corpus": "urban_money"})
            for i in range(0, len(rows), 10)]
    _index_keywords(db, rel, chunk_ids(rel, sha, len(docs)), docs)
    return count


def _own_paths(db, pkg: Package) -> List[str]:
    """The row files this package published (the main package's exclude the batches beside it)."""
    return [r[0] for r in db.execute("SELECT path FROM kb_row_files WHERE path LIKE ?", (pkg.prefix + "%",))
            if pkg.name or not r[0].startswith(PREFIX + "batches/")]


def _sync_rows(pkg: Package, report: dict) -> List[str]:
    """Import the package's rows when they changed or are missing; returns the row files it no longer has."""
    d, sources = pkg.data, _sources(pkg.data)
    fp = _row_fingerprint(d)
    gone: List[str] = []
    with closing(_db()) as db:
        prior = db.execute("SELECT value FROM kb_meta WHERE key=?", (pkg.key(META_ROWS_KEY),)).fetchone()
        owned = _own_paths(db, pkg)
        keywords_present = False
        if prior and prior[0] == fp and owned:
            searchable = {r[0] for r in db.execute("SELECT DISTINCT path FROM kb_fts WHERE path LIKE ?",
                                                  (pkg.prefix + "%",))}
            keywords_present = set(owned).issubset(searchable)
        if prior and prior[0] == fp and owned and keywords_present:
            return []
        if prior and prior[0] == fp:
            log.warning("Structured package %s: rows missing from the row index; importing them again", pkg.name or "main")
        contacts = contact_files(d, sources, pkg.prefix) if any((d / f"contacts.{x}").is_file() for x in ("csv", "jsonl")) else {}
        for rel, (title, parts) in contacts.items():
            meta = {"title": title, "category": "Contacts", "bank": "", "product": ""}
            report["row_rows"] += _upsert_row_source(db, rel, None, meta, parts)
            report["row_files"] += 1
        gone = [p for p in _own_paths(db, pkg) if p.startswith(pkg.prefix + "contacts") and p not in contacts]
        for rel in gone:                                  # a list no longer in the package
            lookup.remove_rows(db, rel)
            db.execute("DELETE FROM kb_fts WHERE path=?", (rel,))
        for name, spec in ROW_SPECS.items():
            path, rel = d / name, _rel(name, pkg.prefix)
            if not path.is_file() and spec["builder"] is _business_rows:
                path = path.with_suffix(".jsonl")
            if not path.is_file():
                lookup.remove_rows(db, rel)
                db.execute("DELETE FROM kb_fts WHERE path=?", (rel,))
                continue
            # Deliveries often repeat the entire employer master. Reuse the main
            # package's identical dataset instead of storing hundreds of thousands of rows twice.
            main_path = data_dir() / path.name
            if pkg.name and main_path.is_file() and _sha(path) == _sha(main_path):
                lookup.remove_rows(db, rel)
                db.execute("DELETE FROM kb_fts WHERE path=?", (rel,))
                continue
            parts = spec["builder"](path, sources)
            title = spec["title"] + (f" ({pkg.name})" if pkg.name else "")
            meta = {"title": title, "category": spec["category"], "bank": "", "product": ""}
            report["row_rows"] += _upsert_row_source(db, rel, path, meta, parts)
            report["row_files"] += 1
        db.execute("INSERT OR REPLACE INTO kb_meta(key, value) VALUES (?,?)", (pkg.key(META_ROWS_KEY), fp))
        db.commit()
    return gone


def _sync_facts(pkg: Package) -> Optional[dict]:
    facts_file = pkg.data / "bank_parameters.csv"
    if not facts_file.is_file():
        return None
    facts_fp = _sha(facts_file)
    with closing(_db()) as db:
        prior = db.execute("SELECT value FROM kb_meta WHERE key=?", (pkg.key(META_FACTS_KEY),)).fetchone()
        if prior and prior[0] == facts_fp:
            return {"skipped": "unchanged"}
        text = _fact_csv(pkg.data, _sources(pkg.data))
        out = policy_facts.import_csv(text, BY) if text.strip() else {"rows": 0, "added": 0, "skipped": 0}
        db.execute("INSERT OR REPLACE INTO kb_meta(key, value) VALUES (?,?)", (pkg.key(META_FACTS_KEY), facts_fp))
        db.commit()
    return out


def sync() -> Optional[dict]:
    """Import every package (main first, then the batches). Returns the totals and, per batch, its own report."""
    pkgs = packages()
    if not pkgs:
        return None
    report = {"row_files": 0, "row_rows": 0, "facts": None, "batches": {}}
    for pkg in pkgs:
        r = report if not pkg.name else {"row_files": 0, "row_rows": 0, "facts": None}
        gone = _sync_rows(pkg, r)
        for rel in gone:                                  # after the commit: disable() takes its own connection
            kb_versions.disable(rel, "no longer in the structured package")
        r["facts"] = _sync_facts(pkg)
        if pkg.name:
            report["batches"][pkg.name] = r
            report["row_files"] += r["row_files"]
            report["row_rows"] += r["row_rows"]
    return report
