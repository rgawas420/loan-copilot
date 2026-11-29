"""Structured policy facts: exact values (ROI, payout, fees, LTV, FOIR, minimum CIBIL ...) per lender and product,
with the document, page and dates they come from.

Numbers asked for by a question ("HDFC home loan ROI") are answered from approved rows here first, as a STRUCTURED
FACTS passage the model must copy, and only then from document passages. Rows are imported from a CSV by admins
(or extracted from rate / payout sheets later) and are used only after an admin approves them, so an extraction
mistake never reaches a partner.

CSV columns: lender, product, fact, value, unit, customer_category, effective_from, effective_until, source, page;
optional: source_url, source_type, published_on, amount_min, amount_max

Each row's verification (shown to admins, and in the gap report) follows from its approval, dates and source:
    UNVERIFIED          pending: nobody has checked it, never used
    VERIFIED            approved, in force, from an internal document, the lender's own or a regulator's
    PARTIALLY_VERIFIED  approved, but only a public (third-party) source supports it: shown with a warning, never
                        used as a lender rule
    EXPIRED             approved, but its effective_until has passed: kept for history, never used
A regulator's value (source_type "regulator", e.g. an RBI LTV ceiling) is a ceiling for every lender, not a limit
any one lender has set, so it never becomes a lender rule either.

Values read from an official page (save_from_page) are compared with the approved values in force for the same
lender, product, fact, customer category and amount slab from the same kind of source:
    the same value      nothing is added; the approved fact's last_seen is refreshed (never an approval by itself)
    a different value   a pending CHANGE (replaces = the approved fact); approving it ends the old fact yesterday
                        (kept as history) and the new one applies from today
    no longer stated    after a full reading of its page, an approved fact the page did not state gets missing_since:
                        shown to admins to check, never expired automatically
"""
import csv
import re
import io
import logging
import sqlite3
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from typing import Dict, List, Optional

from langchain_core.documents import Document

log = logging.getLogger(__name__)
FACTS = {"roi": "Rate of interest", "payout": "Payout", "processing_fee": "Processing fee",
         "max_amount": "Maximum loan amount", "min_amount": "Minimum loan amount", "tenure": "Maximum tenure",
         "ltv": "Maximum LTV", "foir": "Maximum FOIR", "min_cibil": "Minimum CIBIL", "min_income": "Minimum income",
         "age": "Age limits", "documents": "Documents required", "property_types": "Property types accepted",
         "property_excluded": "Property types not accepted", "locations": "Locations accepted",
         "locations_excluded": "Locations not accepted",
         # 21-point checklist (LOAN_CHECKLIST_PROMPT.md section 8); read into lender rules by fact_programs.parse
         "age_at_maturity": "Maximum age at loan maturity", "pins": "PIN codes accepted",
         "pins_excluded": "PIN codes not accepted", "ownership_proof": "Ownership proof required",
         "overdue_6m": "Overdues allowed in 6 months", "max_dpd": "Maximum DPD per overdue",
         "enquiries_6m": "Enquiries allowed in 6 months", "foir_income_basis": "FOIR income basis (gross / net)",
         "foir_obligations": "Obligations counted in FOIR", "assessment_methods": "Income assessment methods",
         "facility_types": "Facility types (TL / CC / OD)", "renewal": "CC / OD renewal period",
         "insurance": "Insurance", "salary_credits": "Minimum months of salary credits",
         "constitutions": "Business constitutions accepted", "qualifications": "Professional qualifications accepted",
         "gross_receipts": "Minimum gross professional receipts", "occupancy": "Property occupancy accepted",
         "valuation_basis": "LTV valuation basis", "employer_categories": "Employer categories accepted",
         "bt_app_loans": "Takes over lending-app loans", "bt_credit_card": "Takes over credit card balances / EMIs",
         # the four business loans (NEW_LOAN_TYPES.md); read into lender rules by fact_programs.parse
         "min_dscr": "Minimum DSCR", "min_promoter_share": "Minimum promoter contribution",
         "ltv_by_condition": "Maximum LTV by asset condition", "max_asset_age": "Maximum machine age at loan end",
         "cgtmse_accepted": "Lends under CGTMSE cover", "udyam_classes": "Udyam classes accepted",
         # a scheme figure, not a lender's rule: filed under the lender "CGTMSE"; read by business_figures only
         "cgtmse_ceiling": "CGTMSE cover ceiling per borrower"}
# The product each business fact is shown with in the CSV template
BUSINESS_FACT_PRODUCT = {"min_dscr": "Project Finance", "min_promoter_share": "Project Finance",
                         "ltv_by_condition": "Machinery Loan", "max_asset_age": "Machinery Loan",
                         "cgtmse_accepted": "MSME Loan", "udyam_classes": "MSME Loan", "cgtmse_ceiling": "MSME Loan"}
# How each checklist fact's value is written in a CSV (shown to admins with the import; fact_programs.parse reads it)
FACT_FORMATS = {
    "age_at_maturity": "Years, e.g. 65", "pins": "PIN codes or prefixes, e.g. 411001, 411002 or 4110",
    "pins_excluded": "PIN codes or prefixes", "ownership_proof": "Yes, No, or Case to case (a deviation)",
    "overdue_6m": "A count, e.g. 0 or 1", "max_dpd": "Days, e.g. 30", "enquiries_6m": "A count, e.g. 4",
    "foir_income_basis": "Gross or Net", "foir_obligations": "EMIs, Credit card dues",
    "assessment_methods": "ITR, Banking surrogate, GST surrogate, Other program", "facility_types": "TL, CC, OD",
    "renewal": "Months, e.g. 12", "insurance": "Compulsory, Optional or None (premium and collection in the note)",
    "salary_credits": "Months, e.g. 3", "constitutions": "Proprietorship, Partnership, LLP, Private Limited",
    "qualifications": "e.g. MBBS, MD, CA, CS, Architect", "gross_receipts": "Rupees a year, e.g. 6 lakh",
    "occupancy": "Self-occupied, Rented, Vacant", "valuation_basis": "Purchase price, Valuation, or Lower of the two",
    "employer_categories": "Listed, Unlisted, MNC, Government, Other", "bt_app_loans": "Yes or No",
    "bt_credit_card": "Yes or No",
    "min_dscr": "A ratio, e.g. 1.25", "min_promoter_share": "Percent of cost, e.g. 25%",
    "ltv_by_condition": "Per condition, e.g. New 85%, Used 65%, Refurbished 60%",
    "max_asset_age": "Years, e.g. 15", "cgtmse_accepted": "Yes or No", "udyam_classes": "Micro, Small, Medium",
    "cgtmse_ceiling": "Rupees per borrower, e.g. 10 crore (lender CGTMSE, source type regulator)",
}
FACT_FOR_METRIC = {"roi": "roi", "payout": "payout", "processing_fee": "processing_fee", "max_amount": "max_amount",
                   "min_amount": "min_amount", "tenure": "tenure", "ltv": "ltv", "foir": "foir", "cibil": "min_cibil",
                   "min_income": "min_income", "age": "age", "documents": "documents"}
# How a customer's figure is compared with the value (the comparison operator; the fact kind fixes it)
OPERATOR = {"roi": "range", "payout": "=", "processing_fee": "=", "max_amount": "<=", "min_amount": ">=",
            "tenure": "<=", "ltv": "<=", "foir": "<=", "min_cibil": ">=", "min_income": ">=", "age": "range",
            "documents": "list",
            "age_at_maturity": "<=", "pins": "list", "pins_excluded": "list", "ownership_proof": "=",
            "overdue_6m": "<=", "max_dpd": "<=", "enquiries_6m": "<=", "foir_income_basis": "=",
            "foir_obligations": "list", "assessment_methods": "list", "facility_types": "list", "renewal": "=",
            "insurance": "=", "salary_credits": ">=", "constitutions": "list", "qualifications": "list",
            "gross_receipts": ">=", "occupancy": "list", "valuation_basis": "=", "employer_categories": "list",
            "bt_app_loans": "=", "bt_credit_card": "=",
            "min_dscr": ">=", "min_promoter_share": ">=", "ltv_by_condition": "<=", "max_asset_age": "<=",
            "cgtmse_accepted": "=", "udyam_classes": "list", "cgtmse_ceiling": "<="}
PENDING, APPROVED = "pending", "approved"
VERIFIED, PARTIALLY_VERIFIED, EXPIRED, UNVERIFIED = "VERIFIED", "PARTIALLY_VERIFIED", "EXPIRED", "UNVERIFIED"
INTERNAL, REGULATOR, LENDER_OFFICIAL, PUBLIC = "", "regulator", "lender_official", "public"
SOURCE_TYPES = {INTERNAL: "Internal document", REGULATOR: "Regulator (ceiling for all lenders)",
                LENDER_OFFICIAL: "Lender's official website / document", PUBLIC: "Public source (not official)"}
MAX_ROWS_SHOWN = 30

SCHEMA = """
CREATE TABLE IF NOT EXISTS policy_facts(fact_id INTEGER PRIMARY KEY, lender TEXT NOT NULL, lender_key TEXT NOT NULL,
    product TEXT NOT NULL DEFAULT '', fact TEXT NOT NULL, value TEXT NOT NULL, unit TEXT NOT NULL DEFAULT '',
    customer_category TEXT NOT NULL DEFAULT '', effective_from TEXT, effective_until TEXT,
    source TEXT NOT NULL DEFAULT '', page TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'pending',
    created TEXT, by TEXT, approved_by TEXT,
    UNIQUE(lender_key, product, fact, customer_category, effective_from, value));
CREATE INDEX IF NOT EXISTS policy_facts_find ON policy_facts(lender_key, fact, status);
"""
# Added after the first release (knowledge_base._migrate adds them to an existing table)
COLUMNS = {"evidence": "TEXT NOT NULL DEFAULT ''",        # the text a fact was extracted from, for the approver
           "source_url": "TEXT NOT NULL DEFAULT ''",      # the web page / PDF, for an external source
           "source_type": "TEXT NOT NULL DEFAULT ''",     # SOURCE_TYPES ('' = internal document)
           "published_on": "TEXT",                        # the source's publication date, when it gives one
           "verified_at": "TEXT",                         # when an admin approved it
           "amount_min": "REAL", "amount_max": "REAL",    # the loan-amount slab it applies to (NULL = any amount)
           "replaces": "INTEGER",                         # a pending CHANGE: the approved fact it would replace
           "last_seen": "TEXT",                           # when its official page last stated this same value
           "missing_since": "TEXT"}                       # its page's readings no longer state it (check the page)


def verification(row: dict, today: Optional[date] = None) -> str:
    """VERIFIED / PARTIALLY_VERIFIED / EXPIRED / UNVERIFIED (see the module docstring)."""
    if row.get("status") != APPROVED:
        return UNVERIFIED
    until = row.get("effective_until")
    if until and until < (today or date.today()).isoformat():
        return EXPIRED
    return PARTIALLY_VERIFIED if row.get("source_type") == PUBLIC else VERIFIED


def _db():
    from app.services.knowledge_base import _db
    return _db()


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def day(ts: Optional[str]) -> str:
    """The date in India of a stored UTC timestamp ("2026-11-03T20:00:00+00:00" -> "2026-11-04")."""
    if not ts:
        return ""
    from app.services.spend import IST
    try:
        d = datetime.fromisoformat(ts)
    except ValueError:
        return ts[:10]
    return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).astimezone(IST).date().isoformat()


def _date(s: str, row: int, col: str) -> Optional[str]:
    s = (s or "").strip()
    if not s:
        return None
    try:
        return date.fromisoformat(s[:10]).isoformat()
    except ValueError:
        raise ValueError(f"Row {row}: {col} must be a date like 2026-08-01, not '{s}'.")


def _amount(s: str, row: int, col: str) -> Optional[float]:
    from app.rag.eligibility import num
    s = (s or "").strip()
    if not s:
        return None
    n = num(s)
    if n is None or n < 0:
        raise ValueError(f"Row {row}: {col} must be an amount like 5000000 or 50 lakh, not '{s}'.")
    return n


TEMPLATE_COLUMNS = ("lender", "product", "fact", "value", "unit", "customer_category", "effective_from",
                    "effective_until", "source", "page", "source_type", "source_url", "published_on", "amount_min",
                    "amount_max")
# One example value per checklist fact, written as FACT_FORMATS says (fact_programs.parse reads exactly these)
TEMPLATE_EXAMPLES = {
    "age_at_maturity": "65", "pins": "411001, 411002", "pins_excluded": "4000", "ownership_proof": "Case to case",
    "overdue_6m": "1", "max_dpd": "30", "enquiries_6m": "4", "foir_income_basis": "Net",
    "foir_obligations": "EMIs, Credit card dues", "assessment_methods": "ITR, Banking surrogate",
    "facility_types": "TL, CC, OD", "renewal": "12", "insurance": "Optional", "salary_credits": "3",
    "constitutions": "Proprietorship, Partnership, LLP, Private Limited", "qualifications": "MBBS, MD, CA",
    "gross_receipts": "6 lakh", "occupancy": "Self-occupied, Rented", "valuation_basis": "Lower of the two",
    "employer_categories": "Listed, MNC, Government", "bt_app_loans": "No", "bt_credit_card": "Yes",
    "min_dscr": "1.25", "min_promoter_share": "25%", "ltv_by_condition": "New 85%, Used 65%", "max_asset_age": "15",
    "cgtmse_accepted": "Yes", "udyam_classes": "Micro, Small", "cgtmse_ceiling": "10 crore",
}


def template_csv(kinds: Optional[List[str]] = None) -> str:
    """A CSV to fill and import: the import's columns, and one example row per fact kind (the 21-point checklist
    kinds by default), for a made-up lender. Every imported row waits for approval as usual."""
    kinds = [k for k in (kinds or list(TEMPLATE_EXAMPLES)) if k in FACTS]
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(TEMPLATE_COLUMNS)
    for k in kinds:
        scheme = k == "cgtmse_ceiling"
        row = {"lender": "CGTMSE" if scheme else "Example Bank", "product": BUSINESS_FACT_PRODUCT.get(k, "Home Loan"),
               "fact": k, "value": TEMPLATE_EXAMPLES.get(k, ""),
               "source": "CGTMSE scheme guidelines" if scheme else "Credit policy, section n",
               "source_type": "regulator" if scheme else "internal",
               "source_url": "https://www.cgtmse.in/" if scheme else "",
               "customer_category": "Salaried" if k in ("salary_credits", "employer_categories") else ""}
        w.writerow([row.get(c, "") for c in TEMPLATE_COLUMNS])
    return buf.getvalue()


def import_csv(text: str, by: str = "") -> dict:
    """Validate every row first (nothing is saved if one is wrong), then add them as pending. A row identical to
    one already there is skipped."""
    from app.services.banker_directory import canonical_lender, fact_product, key
    rows = list(csv.DictReader(io.StringIO(text.lstrip("﻿"))))
    if not rows:
        raise ValueError("The file has no rows.")
    missing = {"lender", "fact", "value"} - {(c or "").strip().lower() for c in rows[0].keys()}
    if missing:
        raise ValueError(f"Missing column(s): {', '.join(sorted(missing))}.")
    clean = []
    for n, r in enumerate(rows, 2):
        r = {(k or "").strip().lower(): (v or "").strip() for k, v in r.items()}
        fact = r.get("fact", "").lower().replace(" ", "_")
        if fact not in FACTS:
            raise ValueError(f"Row {n}: fact must be one of {', '.join(FACTS)}, not '{r.get('fact')}'.")
        if not r.get("lender") or not r.get("value"):
            raise ValueError(f"Row {n}: lender and value are required.")
        lender = canonical_lender(r["lender"])[0]
        stype = r.get("source_type", "").lower().replace(" ", "_")
        stype = INTERNAL if stype == "internal" else stype
        if stype not in SOURCE_TYPES:
            raise ValueError(f"Row {n}: source_type must be internal, {', '.join(t for t in SOURCE_TYPES if t)}, "
                             f"not '{r.get('source_type')}'.")
        url = r.get("source_url", "")
        if url and not re.match(r"https?://\S+$", url):
            raise ValueError(f"Row {n}: source_url must be a web address starting with https://, not '{url}'.")
        if stype in (REGULATOR, LENDER_OFFICIAL, PUBLIC) and not url:
            raise ValueError(f"Row {n}: a {stype.replace('_', ' ')} source needs its source_url.")
        clean.append((lender, key(lender), fact_product(r.get("product", "")), fact, r["value"][:300],
                      r.get("unit", "")[:20], r.get("customer_category", "")[:60],
                      _date(r.get("effective_from", ""), n, "effective_from"),
                      _date(r.get("effective_until", ""), n, "effective_until"),
                      r.get("source", "")[:300], r.get("page", "")[:20], PENDING, _now(), by or "system",
                      url[:500], stype, _date(r.get("published_on", ""), n, "published_on"),
                      _amount(r.get("amount_min", ""), n, "amount_min"), _amount(r.get("amount_max", ""), n, "amount_max")))
    with closing(_db()) as db:
        before = db.total_changes
        db.executemany("INSERT OR IGNORE INTO policy_facts(lender, lender_key, product, fact, value, unit, "
                       "customer_category, effective_from, effective_until, source, page, status, created, by, "
                       "source_url, source_type, published_on, amount_min, amount_max) "
                       "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", clean)
        added = db.total_changes - before
        db.commit()
    return {"rows": len(clean), "added": added, "skipped": len(clean) - added}


_PCT = re.compile(r"\d+(?:\.\d+)?\s*%")
_LENDER_COLS = ("bank name", "lender", "lender name", "bank", "nbfc name")
_NOTE_COLS = re.compile(r"remark|t ?& ?c|terms|note|comment|condition", re.I)   # notes, not a product column


def extract_payout_grid(path, rel: str = "", by: str = "system") -> dict:
    """Payout facts from a slab book / payout grid (one row per lender, one column per product, percentages in
    the cells), added as pending for an admin to check. The effective date is the month in the file name."""
    from pathlib import Path
    from app.services.banker_directory import canonical_lender, canonical_product, key
    from app.services.ingestion import extract
    from app.services.kb_versions import parse_period
    path = Path(path)
    period = parse_period(path.name)
    rows = []
    for part in extract(path):
        for line in part.rows:
            segs = line.split(" | ")
            cells = [(k.strip(), v.strip()) for k, v in (c.split(":", 1) for c in segs if ":" in c)]
            lender = next((v for k, v in cells if k.lower() in _LENDER_COLS and v), "")
            first = segs[0].strip()
            if not lender and ":" not in first and re.search(r"[A-Za-z]{3}", first) and "%" not in first:
                lender = first                       # the lender column has no header (first, unlabelled cell)
            if not lender:
                continue
            name = canonical_lender(lender)[0]
            for col, value in cells:
                if col.lower() in _LENDER_COLS or _NOTE_COLS.search(col) or not _PCT.search(value):
                    continue
                product = canonical_product(re.sub(r"\(.*?\)", "", col).strip())
                rows.append((name, key(name), product, "payout", value[:300], "", "",
                             period.isoformat() if period else None, None, rel or path.name, part.label[:20],
                             PENDING, _now(), by))
    with closing(_db()) as db:
        before = db.total_changes
        db.executemany("INSERT OR IGNORE INTO policy_facts(lender, lender_key, product, fact, value, unit, "
                       "customer_category, effective_from, effective_until, source, page, status, created, by) "
                       "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
        added = db.total_changes - before
        db.commit()
    return {"rows": len(rows), "added": added, "skipped": len(rows) - added}


CHANGES, MISSING = "changes", "missing"     # listing filters: pending changes; approved facts their page no longer states
_FILTERS = {PENDING: ("f.status=?", (PENDING,)), APPROVED: ("f.status=?", (APPROVED,)),
            CHANGES: ("f.status=? AND f.replaces IS NOT NULL", (PENDING,)),
            MISSING: ("f.status=? AND f.missing_since IS NOT NULL", (APPROVED,))}


def listing(status: str = "", limit: int = 500) -> List[dict]:
    """Facts (all, or one of _FILTERS); a pending change carries the value it would replace (was_value ...)."""
    where, args = _FILTERS.get(status, ("1=1", ()))
    with closing(_db()) as db:
        rows = [dict(r) for r in db.execute(
            "SELECT f.*, o.value AS was_value, o.unit AS was_unit, o.source AS was_source, o.verified_at AS was_verified "
            f"FROM policy_facts f LEFT JOIN policy_facts o ON o.fact_id=f.replaces WHERE {where} "
            "ORDER BY f.lender, f.product, f.fact LIMIT ?", (*args, limit))]
    today = date.today()
    return [{**r, "verification": verification(r, today)} for r in rows]


def approve(ids: List[int], by: str = "") -> int:
    """Approve pending facts. A change ends the approved fact it replaces yesterday (kept, EXPIRED) and applies from
    today; when that fact was already ended (another change approved first), the change is approved as it is."""
    today = date.today()
    yesterday = (today - timedelta(days=1)).isoformat()
    n = 0
    with closing(_db()) as db:
        for i in ids:
            row = db.execute("SELECT replaces FROM policy_facts WHERE fact_id=? AND status=?", (i, PENDING)).fetchone()
            if row is None:
                continue
            db.execute("UPDATE policy_facts SET status=?, approved_by=?, verified_at=? WHERE fact_id=?",
                       (APPROVED, by, _now(), i))
            n += 1
            if row["replaces"] and db.execute(
                    "UPDATE policy_facts SET effective_until=? WHERE fact_id=? AND status=? "
                    "AND (effective_until IS NULL OR effective_until>=?)",
                    (yesterday, row["replaces"], APPROVED, today.isoformat())).rowcount:
                try:
                    db.execute("UPDATE policy_facts SET effective_from=? WHERE fact_id=? AND effective_from IS NULL",
                               (today.isoformat(), i))
                except sqlite3.IntegrityError:       # the same value already starts today: leave it open-ended
                    pass
        db.commit()
    return n


def _same_value(a: str, b: str) -> bool:
    return re.sub(r"\s+", "", (a or "").lower()) == re.sub(r"\s+", "", (b or "").lower())


def save_from_page(rows: List[dict], page: dict, source_type: str, by: str, complete: bool = False) -> dict:
    """Add values read from an official page ({url, title}) as PENDING facts, compared with the approved values
    (see the module docstring). complete: the reading covered every fact kind on the whole page, so an approved fact
    from this page it did not state is marked missing_since. An earlier PENDING reading of this page by the same
    reader for the same criterion is removed when the page now states another value: it is no longer on the page.
    Returns {added, refreshed, changes: [{fact, product, was, now}], missing: [{fact, product, value}],
    out_of_date}."""
    today, now = date.today().isoformat(), _now()
    out = {"added": 0, "refreshed": 0, "changes": [], "missing": [], "out_of_date": 0}
    seen, new_ids = set(), set()
    slab = "amount_min IS ? AND amount_max IS ?"
    with closing(_db()) as db:
        for r in rows:
            crit = (r["lender_key"], r["product"], r["fact"], r["customer_category"])
            live = [dict(x) for x in db.execute(
                f"SELECT * FROM policy_facts WHERE status=? AND lender_key=? AND product=? AND fact=? "
                f"AND customer_category=? AND source_type=? AND {slab} AND (effective_until IS NULL OR effective_until>=?)",
                (APPROVED, *crit, source_type, r["amount_min"], r["amount_max"], today))]
            same = [x["fact_id"] for x in live if _same_value(x["value"], r["value"])]
            if same:
                seen.update(same)
                db.executemany("UPDATE policy_facts SET last_seen=?, missing_since=NULL WHERE fact_id=?",
                               [(now, i) for i in same])
                out["refreshed"] += len(same)
                continue
            stale = [x["fact_id"] for x in db.execute(
                f"SELECT fact_id, value FROM policy_facts WHERE status=? AND source_url=? AND by=? AND lender_key=? "
                f"AND product=? AND fact=? AND customer_category=? AND {slab}",
                (PENDING, page["url"], by, *crit, r["amount_min"], r["amount_max"]))
                if x["fact_id"] not in new_ids and not _same_value(x["value"], r["value"])]
            if stale:
                db.executemany("DELETE FROM policy_facts WHERE fact_id=?", [(i,) for i in stale])
                out["out_of_date"] += len(stale)
            if db.execute("SELECT 1 FROM policy_facts WHERE source_url=? AND fact=? AND customer_category=? AND value=?",
                          (page["url"], r["fact"], r["customer_category"], r["value"])).fetchone():
                continue                              # already read from this page (waiting, or approved before)
            # the fact this value would replace: the one from this page first, else the latest approved
            old = max(live, key=lambda x: (x["source_url"] == page["url"], x["verified_at"] or ""), default=None)
            if old:
                seen.add(old["fact_id"])              # still stated, with another value: changed, not missing
            cur = db.execute(
                "INSERT OR IGNORE INTO policy_facts(lender, lender_key, product, fact, value, unit, customer_category, "
                "source, page, status, created, by, evidence, amount_min, amount_max, source_url, source_type, replaces) "
                "VALUES (?,?,?,?,?,?,?,?,'',?,?,?,?,?,?,?,?,?)",
                (r["lender"], r["lender_key"], r["product"], r["fact"], r["value"], r["unit"], r["customer_category"],
                 page["title"], PENDING, now, by, r["evidence"], r["amount_min"], r["amount_max"], page["url"],
                 source_type, old["fact_id"] if old else None))
            if cur.rowcount:
                new_ids.add(cur.lastrowid)
                out["added"] += 1
                if old:
                    out["changes"].append({"fact": r["fact"], "product": r["product"], "was": old["value"],
                                           "now": r["value"]})
        if complete:
            gone = [dict(x) for x in db.execute(
                "SELECT fact_id, fact, product, value FROM policy_facts WHERE status=? AND source_url=? "
                "AND source_type=? AND missing_since IS NULL AND (effective_until IS NULL OR effective_until>=?)",
                (APPROVED, page["url"], source_type, today)) if x["fact_id"] not in seen]
            db.executemany("UPDATE policy_facts SET missing_since=? WHERE fact_id=?", [(now, x["fact_id"]) for x in gone])
            out["missing"] = [{k: x[k] for k in ("fact", "product", "value")} for x in gone]
        db.commit()
    return out


def delete(ids: List[int]) -> int:
    with closing(_db()) as db:
        n = db.executemany("DELETE FROM policy_facts WHERE fact_id=?", [(i,) for i in ids]).rowcount
        db.commit()
    return n


def current(lenders: List[str], facts: List[str], product: str = "", today: Optional[date] = None) -> List[dict]:
    """Approved rows in force today for these lenders and facts (and the product, or rows naming none)."""
    from app.services.banker_directory import fact_product, key
    if not lenders or not facts:
        return []
    today = (today or date.today()).isoformat()
    keys = [key(n) for n in lenders]
    sql = (f"SELECT * FROM policy_facts WHERE status=? AND lender_key IN ({','.join('?' * len(keys))}) "
           f"AND fact IN ({','.join('?' * len(facts))}) AND (effective_from IS NULL OR effective_from<=?) "
           "AND (effective_until IS NULL OR effective_until>=?)")
    args: list = [APPROVED, *keys, *facts, today, today]
    if product:
        sql += " AND product IN (?, '')"
        args.append(fact_product(product))
    with closing(_db()) as db:
        return [dict(r) for r in db.execute(sql + " ORDER BY lender, product, fact, effective_from DESC LIMIT ?",
                                            (*args, MAX_ROWS_SHOWN))]


def lenders_for(product: str, today: Optional[date] = None) -> List[str]:
    """Lenders with an approved fact in force filed under this product (payout alone is not a policy). Facts that name
    no product are left out: they would make every lender a candidate for every loan."""
    from app.services.banker_directory import fact_product
    if not product:
        return []
    day_ = (today or date.today()).isoformat()
    with closing(_db()) as db:
        return [r["lender"] for r in db.execute(
            "SELECT lender, COUNT(*) AS n FROM policy_facts WHERE status=? AND product=? AND fact!='payout' "
            "AND (effective_from IS NULL OR effective_from<=?) AND (effective_until IS NULL OR effective_until>=?) "
            "GROUP BY lender ORDER BY n DESC, lender", (APPROVED, fact_product(product), day_, day_))]


def _slab(lo, hi) -> str:
    from app.rag.rules import rupees as inr
    if lo is None and hi is None:
        return ""
    if hi is None:
        return f"above {inr(lo)}"
    return f"up to {inr(hi)}" if lo is None else f"{inr(lo)} to {inr(hi)}"


def _changing(ids: List[int]) -> set:
    """The approved facts among these that a pending change (a newer official reading) would replace."""
    if not ids:
        return set()
    with closing(_db()) as db:
        return {r["replaces"] for r in db.execute(
            f"SELECT replaces FROM policy_facts WHERE status=? AND replaces IN ({','.join('?' * len(ids))})",
            (PENDING, *ids))}


def _conflicts(rows: List[dict]) -> List[str]:
    """A CONFLICT line for each lender / product / fact / customer category / amount slab whose approved sources
    state different values (e.g. an internal rate sheet and the lender's own page)."""
    groups: Dict[tuple, List[dict]] = {}
    for r in rows:
        groups.setdefault((r["lender_key"], r["product"], r["fact"], r["customer_category"], r.get("amount_min"),
                           r.get("amount_max")), []).append(r)
    out = []
    for g in groups.values():
        if len({re.sub(r"\s+", "", r["value"].lower()) for r in g}) < 2:
            continue
        said = "; ".join(f"{r['value']}{' ' + r['unit'] if r['unit'] else ''} per "
                         f"{SOURCE_TYPES.get(r.get('source_type') or '', 'source')} ({r['source'] or r.get('source_url')})"
                         for r in g)
        first = g[0]
        out.append(f"CONFLICT: {first['lender']} {first['product'] or 'all products'} "
                   f"{FACTS[first['fact']]}{' for ' + first['customer_category'] if first['customer_category'] else ''}"
                   f": the approved sources differ: {said}. Give each value with its source and ask the user to "
                   "confirm with the lender.")
    return out


HEADER = ["Source: Structured policy facts | Approved by admins",
          "Document: Structured policy facts (approved values)",
          "STRUCTURED FACTS: exact values approved by the knowledge-base admins, each with its source document, "
          "page and the dates it applies; only values in force today are listed. A value marked 'Check with the "
          "lender' must be quoted with that warning. Where sources differ (CONFLICT), give each value with its "
          "source; do not pick one."]


def passage(lines: List[str]) -> Document:
    return Document(id="policy-facts", page_content="\n".join(lines),
                    metadata={"source": "Structured policy facts", "title": "Structured policy facts (approved)",
                              "section": "Approved values", "lookup": True, "corpus": "urban_money"})


def line(r: dict, changing: set, extra: List[str] = ()) -> str:
    """One approved value with its source, dates and official-page status (extra: the app's notes for it)."""
    bits = [f"Lender: {r['lender']}", f"Product: {r['product'] or 'all products'}", f"{FACTS[r['fact']]}: {r['value']}"
            + (f" {r['unit']}" if r["unit"] else ""), *extra]
    slab = _slab(r.get("amount_min"), r.get("amount_max"))
    bits += [f"{k}: {v}" for k, v in (("Customer", r["customer_category"]), ("Loan amount", slab),
                                     ("Effective from", r["effective_from"]),
                                     ("Effective until", r["effective_until"]), ("Document", r["source"]),
                                     ("Page", r["page"]), ("Published", r.get("published_on")),
                                     ("URL", r.get("source_url"))) if v]
    if r.get("source_type"):
        bits.append(f"Source type: {SOURCE_TYPES.get(r['source_type'], r['source_type'])}")
    if r.get("source_type") == PUBLIC:
        bits.append("Partially verified: public source only, confirm with the lender")
    if r.get("last_seen") and not r.get("missing_since"):
        bits.append(f"Last confirmed on the official page: {day(r['last_seen'])}")
    if r["fact_id"] in changing:
        bits.append("Check with the lender: the official page now states a different value, not yet checked "
                    "by admins")
    elif r.get("missing_since"):
        bits.append(f"Check with the lender: the official page no longer states this value "
                    f"(since {day(r['missing_since'])})")
    return " | ".join(bits)


def for_question(plan, figures: Optional[dict] = None) -> Optional[Document]:
    """A STRUCTURED FACTS passage for a question naming a lender and a fact that approved rows hold, else None. A
    question naming no lender gets the approved values across lenders, ranked by the app for the customer's
    figures (the chat's loan case), from app/services/fact_search.py."""
    if not plan.banks:
        from app.services import fact_search
        try:
            return fact_search.across_lenders(plan, figures or {})
        except Exception:
            log.exception("Policy facts search failed")
            return None
    facts = list(dict.fromkeys(FACT_FOR_METRIC[m] for m in plan.metrics if m in FACT_FOR_METRIC))
    try:
        rows = current(plan.banks, facts, plan.products[0] if plan.products else "")
    except Exception:
        log.exception("Policy facts unreadable")
        return None
    if not rows:
        return None
    changing = _changing([r["fact_id"] for r in rows])
    doc = passage(HEADER + [line(r, changing) for r in rows] + _conflicts(rows))
    doc.metadata["fact_strength"] = "official" if all(r.get("source_type") in (REGULATOR, LENDER_OFFICIAL) for r in rows) else ""
    return doc
