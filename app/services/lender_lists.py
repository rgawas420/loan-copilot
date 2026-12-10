"""Lenders' own lists, as tables (PARTNER_TOOLS_PROMPT.md Stage 3; Stage 4 adds PIN lists to the same store).

A company list is a lender's spreadsheet of employers: company name, the lender's category for it (CAT A, Super A,
Cat 1...), optionally CIN and city; plus the lender's minimum take-home salary per category, typed by the admin.

    file (upload, or a KB file tagged "Company list") -> preview: sheets, header row, columns guessed
      -> import as a DRAFT version for one lender and product, with the column mapping the admin confirmed
      -> admin checks the counts, categories and minimum salaries -> APPROVE: it becomes the lender's ACTIVE list;
         the previous active version is ARCHIVED (kept, and can be restored)
    A draft can be REJECTED (its rows are deleted). An approved list is never edited: "Copy as new draft" makes the
    next version (for a changed minimum salary, say), which is approved in turn.

Two kinds (TOOLS_AUDIT.md decision 7, chosen at import):
    category  a category list: a company not in it is "Not in <lender>'s list loaded in the app" (no fail)
    approved  an approved-company list: the lender lends only to companies on it

Only ACTIVE lists are read by the tool and the rules engine. No model call anywhere; names are matched by code
(app/rag/company_names.py). TOOL_COMPANY_CATEGORY: off (nothing read), admin (admins import, approve and try the
tool), on (partners use the tool and New Chat's checkpoint 20 reads the lists).

A PIN list (Stage 4, app/services/pin_lists.py) is a lender's spreadsheet of PIN codes: serviceable, negative area or
OGL, with branch, city and notes. It has its own kinds (serviceable / negative / mixed) and the same lifecycle; a
lender may have one active main list (serviceable or mixed) and one active negative-area list per loan type.

Tables (main database: SQLite file or Postgres, additive only):
  ll_lists      one row per imported version: lender, product, kind, status, version, list date, source, mapping,
                minimum salaries, category counts
  ll_companies  the rows of a company list version: name as written, its key, first word of the key, category, CIN,
                city
  ll_pins       the rows of a PIN list version: PIN, status (serviceable / negative / ogl / unread), the status as
                written, city, district, state, branch, note"""
import csv
import io
import json
import logging
import re
import sqlite3
import uuid
from contextlib import closing, contextmanager
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Tuple

from app.core.config import get_settings
from app.rag import company_names
from app.services import db

log = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS ll_lists(id INTEGER PRIMARY KEY AUTOINCREMENT, list_type TEXT NOT NULL, lender TEXT NOT NULL,
    product TEXT NOT NULL DEFAULT '', kind TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'draft',
    version INTEGER NOT NULL DEFAULT 0, list_date TEXT, source TEXT NOT NULL DEFAULT '', source_kind TEXT NOT NULL DEFAULT '',
    mapping TEXT NOT NULL DEFAULT '{}', min_salary TEXT NOT NULL DEFAULT '{}', categories TEXT NOT NULL DEFAULT '{}',
    rows INTEGER NOT NULL DEFAULT 0, skipped INTEGER NOT NULL DEFAULT 0, note TEXT NOT NULL DEFAULT '',
    created TEXT NOT NULL, created_by TEXT, decided TEXT, decided_by TEXT);
CREATE TABLE IF NOT EXISTS ll_companies(list_id INTEGER NOT NULL, row_no INTEGER NOT NULL, name TEXT NOT NULL,
    key TEXT NOT NULL, first TEXT NOT NULL, category TEXT NOT NULL DEFAULT '', cin TEXT NOT NULL DEFAULT '',
    city TEXT NOT NULL DEFAULT '', PRIMARY KEY(list_id, row_no));
CREATE INDEX IF NOT EXISTS ll_companies_key ON ll_companies(list_id, key);
CREATE INDEX IF NOT EXISTS ll_companies_first ON ll_companies(list_id, first);
CREATE TABLE IF NOT EXISTS ll_pins(list_id INTEGER NOT NULL, row_no INTEGER NOT NULL, pin TEXT NOT NULL,
    status TEXT NOT NULL, raw_status TEXT NOT NULL DEFAULT '', city TEXT NOT NULL DEFAULT '',
    district TEXT NOT NULL DEFAULT '', state TEXT NOT NULL DEFAULT '', branch TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '', PRIMARY KEY(list_id, row_no));
CREATE INDEX IF NOT EXISTS ll_pins_pin ON ll_pins(list_id, pin);
"""
COMPANY, PIN = "company", "pin"
LIST_TYPES = (COMPANY, PIN)
KINDS = ("category", "approved")                       # company lists
PIN_KINDS = ("serviceable", "negative", "mixed")      # PIN lists: mixed = a status column says which each PIN is
ROW_TABLE = {COMPANY: "ll_companies", PIN: "ll_pins"}
ROW_COLUMNS = {COMPANY: "row_no, name, key, first, category, cin, city",
               PIN: "row_no, pin, status, raw_status, city, district, state, branch, note"}
DRAFT, ACTIVE, ARCHIVED, REJECTED = "draft", "active", "archived", "rejected"
DEFAULT_PRODUCT = "Personal Loan"
MAX_ROWS = 300_000
MAX_COLS = 60
MAX_SALARY = 10_000_000                     # a month's take-home; anything above is a typing mistake
FILE_TYPES = (".xlsx", ".xlsm", ".xls", ".xlsb", ".csv", ".tsv", ".txt")
COMPANY_FIELDS = ("name", "category", "cin", "city")
INDICATIVE = "Indicative only. The lender makes the final decision."
# Header words, also joined the way LOS exports write them ("EMPLOYERNAME", "Emp_Category", "COMPANY_CITY")
_HEADERS = {"name": re.compile(r"(?<![a-z])(company|employer|emp|organi[sz]ation|corporate|firm)(?:[\s_.]*name)?(?![a-z])"
                               r"|(?<![a-z])name(?![a-z])", re.I),
            "category": re.compile(r"(cat(egory)?|grade|class|band|segment|tier)(?![a-z])", re.I),
            "cin": re.compile(r"(?<![a-z])cin(?![a-z])|corporate identity", re.I),
            "city": re.compile(r"(city|location|town|district)(?![a-z])", re.I)}
_STRONG_NAME = re.compile(r"(?<![a-z])(company|employer|emp|organi[sz]ation|corporate)(?:[\s_.]*name)?(?![a-z])", re.I)
_ID_COLUMN = re.compile(r"(id|code|no|number|sr|serial)\.?$", re.I)
_LEGAL = re.compile(r"\b(limited|ltd|pvt|private|llp|inc|corporation)\b", re.I)   # a company's name, not a heading


def _heading(cell: str) -> bool:
    return bool(cell) and len(cell) <= 40 and not _LEGAL.search(cell)


class ListError(ValueError):
    """The list cannot be imported or changed: problems is one sentence each."""

    def __init__(self, problems: List[str]):
        super().__init__("; ".join(problems))
        self.problems = problems


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _conn():
    pg = db.postgres()
    if pg is not None:
        return pg
    c = sqlite3.connect(get_settings().audit_db, timeout=db.BUSY_TIMEOUT_S)
    c.row_factory = sqlite3.Row
    return db.tune(c)


def _mode(value) -> str:
    v = (value or "off").strip().lower()
    return v if v in ("off", "admin", "on") else "off"


def company_mode() -> str:
    """off / admin / on (TOOL_COMPANY_CATEGORY)."""
    from app.services import tool_settings
    return _mode(tool_settings.get("tool_company_category"))


def pin_mode() -> str:
    """off / admin / on (TOOL_PINCODE)."""
    from app.services import tool_settings
    return _mode(tool_settings.get("tool_pincode"))


def mode_for(list_type: str) -> str:
    return pin_mode() if list_type == PIN else company_mode()


def init_db():
    get_settings().audit_db.parent.mkdir(parents=True, exist_ok=True)
    with closing(_conn()) as c:
        c.executescript(SCHEMA)
        c.commit()


def _pending_dir() -> Path:
    d = get_settings().audit_db.parent / "lender_lists"
    d.mkdir(parents=True, exist_ok=True)
    return d


# ------------------------------------------------------------------ reading a spreadsheet
def _cell(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    if isinstance(v, (datetime, date)):
        return v.date().isoformat() if isinstance(v, datetime) else v.isoformat()
    return " ".join(str(v).split())


def _rows_csv(data: bytes) -> Dict[str, Iterator[List[str]]]:
    text = None
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            text = data.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    return {"Sheet1": ([_cell(v) for v in row] for row in csv.reader(io.StringIO(text), dialect))}


@contextmanager
def sheets(path: Path) -> Iterator[Dict[str, Iterator[List[str]]]]:
    """Each sheet's rows as lists of text, read lazily (a 50,000-row list is never all in memory as cells). The
    workbook is closed on leaving (Windows keeps an open file from being deleted)."""
    suffix = path.suffix.lower()
    if suffix not in FILE_TYPES:
        raise ListError([f"A list must be a spreadsheet ({', '.join(FILE_TYPES)})."])
    close = None
    try:                                             # opening only: a damaged or password-protected file
        if suffix in (".csv", ".tsv", ".txt"):
            books = _rows_csv(path.read_bytes())
        elif suffix in (".xlsx", ".xlsm"):
            import openpyxl
            wb = openpyxl.load_workbook(str(path), read_only=True, data_only=True)
            close = wb.close
            books = {ws.title: ([_cell(c) for c in row] for row in ws.iter_rows(values_only=True)) for ws in wb.worksheets}
        elif suffix == ".xls":
            import xlrd
            book = xlrd.open_workbook(str(path), on_demand=True)
            close = book.release_resources
            books = {sh.name: ([_cell(c.value) for c in sh.row(r)] for r in range(sh.nrows)) for sh in book.sheets()}
        else:
            from pyxlsb import open_workbook
            xb = open_workbook(str(path))
            close = xb.close

            def rows(name):
                with xb.get_sheet(name) as sh:
                    for row in sh.rows():
                        yield [_cell(c.v) for c in row]
            books = {name: rows(name) for name in xb.sheets}
    except Exception as e:
        if close:
            close()
        log.info("list file unreadable %s: %s", path.name, e)
        raise ListError(["The file could not be read as a spreadsheet. Save it again as .xlsx or .csv."]) from e
    try:
        yield books
    finally:
        if close:
            close()


def _head(rows: Iterator[List[str]], n: int) -> List[List[str]]:
    out = []
    for row in rows:
        out.append(row[:MAX_COLS])
        if len(out) >= n:
            break
    return out


def guess_header(rows: List[List[str]], headers: Optional[dict] = None) -> int:
    """The index of the row that looks most like a header (most cells naming a known column), else the first row
    with two or more filled cells."""
    headers = headers or _HEADERS
    best, best_score = None, 0
    for i, row in enumerate(rows[:25]):
        score = sum(1 for cell in row for rx in headers.values() if _heading(cell) and rx.search(cell))
        if score > best_score:
            best, best_score = i, score
    if best is not None:
        return best
    return next((i for i, r in enumerate(rows) if sum(1 for c in r if c) >= 2), 0)


def guess_mapping(header: List[str]) -> Dict[str, Optional[int]]:
    """Column index per field from the header's words. The company name prefers a column that says company /
    employer over one that only says name."""
    out: Dict[str, Optional[int]] = {f: None for f in COMPANY_FIELDS}
    for f in ("category", "cin", "city"):
        out[f] = next((i for i, h in enumerate(header) if _heading(h) and _HEADERS[f].search(h)), None)
    taken = {v for v in out.values() if v is not None}
    usable = [(i, h) for i, h in enumerate(header) if _heading(h) and i not in taken and not _ID_COLUMN.search(h)]
    out["name"] = next((i for i, h in usable if _STRONG_NAME.search(h)), None)
    if out["name"] is None:
        out["name"] = next((i for i, h in usable if _HEADERS["name"].search(h)), None)
    return out


def _guess_lender(source: str, kb_bank: str = "") -> str:
    if kb_bank:
        return kb_bank
    from app.rag import entities
    found = entities.find_banks(re.sub(r"[_\-/\\.]+", " ", source))
    return found[0] if found else ""


def _guess_date(source: str) -> Optional[str]:
    from app.services import kb_versions
    d = kb_versions.parse_period(Path(source).name)
    return d.isoformat() if d else None


def kb_files(list_type: str = COMPANY) -> List[dict]:
    """KB files tagged as this kind of list (Admin > Knowledge base), for "Import from the knowledge base"."""
    from app.services import knowledge_base as kb
    category = "Company list" if list_type == COMPANY else "Pincode list"
    root = kb.kb_root()
    with closing(kb._db()) as c:
        rows = c.execute("SELECT path, bank, product FROM kb_docs WHERE category=? ORDER BY path", (category,)).fetchall()
    out = []
    for r in rows:
        p = (root / r["path"]) if root else None
        if Path(r["path"]).suffix.lower() not in FILE_TYPES:
            continue
        out.append({"path": r["path"], "bank": r["bank"] or "", "product": r["product"] or "",
                    "on_server": bool(p and p.is_file())})
    return out


def _kb_path(rel: str) -> Path:
    from app.services import knowledge_base as kb
    root = kb.kb_root()
    if not root:
        raise ListError(["The knowledge base folder is not set up on this server."])
    p = (root / rel).resolve()
    if root.resolve() not in p.parents or not p.is_file():
        raise ListError(["That file is not in the knowledge base on this server."])
    if p.suffix.lower() not in FILE_TYPES:
        raise ListError([f"A list must be a spreadsheet ({', '.join(FILE_TYPES)})."])
    return p


def stage_upload(filename: str, data: bytes) -> str:
    """Keep an uploaded list until it is imported; returns the token preview / import use."""
    suffix = Path(filename or "").suffix.lower()
    if suffix not in FILE_TYPES:
        raise ListError([f"A list must be a spreadsheet ({', '.join(FILE_TYPES)})."])
    if not data:
        raise ListError(["The file is empty."])
    token = uuid.uuid4().hex
    (_pending_dir() / f"{token}{suffix}").write_bytes(data)
    (_pending_dir() / f"{token}.name").write_text(Path(filename).name, encoding="utf-8")
    return token


def _source(token: str = "", kb_path: str = "") -> Tuple[Path, str, str, str, str]:
    """(file, source name shown to admins, 'upload' / 'kb', the KB file's lender tag, its product tag)."""
    if kb_path:
        from app.services import knowledge_base as kb
        with closing(kb._db()) as c:
            r = c.execute("SELECT bank, product FROM kb_docs WHERE path=?", (kb_path,)).fetchone()
        return _kb_path(kb_path), kb_path, "kb", (r["bank"] if r else "") or "", (r["product"] if r else "") or ""
    if not re.fullmatch(r"[0-9a-f]{32}", token or ""):
        raise ListError(["Upload the file again."])
    found = [p for p in _pending_dir().glob(f"{token}.*") if p.suffix != ".name"]
    if not found:
        raise ListError(["Upload the file again (it is no longer kept)."])
    name_file = _pending_dir() / f"{token}.name"
    name = name_file.read_text(encoding="utf-8") if name_file.is_file() else found[0].name
    return found[0], name, "upload", "", ""


def preview(token: str = "", kb_path: str = "", sheet: str = "", header_row: Optional[int] = None,
            list_type: str = COMPANY) -> dict:
    """The file's sheets, the first rows of the chosen sheet, and the guessed header row, columns, lender and date.
    header_row -1: the sheet has no header row (a bare column of PIN codes)."""
    path, name, source_kind, kb_bank, kb_product = _source(token, kb_path)
    with sheets(path) as books:
        names = list(books)
        if not names:
            raise ListError(["The file has no sheets."])
        use = sheet if sheet in books else names[0]
        head = _head(books[use], 40)
    if not head:
        raise ListError([f"The sheet {use} is empty."])
    if list_type == PIN:
        from app.services import pin_lists
        h = header_row if header_row is not None and -1 <= header_row < len(head) else pin_lists.guess_header(head)
    else:
        h = header_row if header_row is not None and 0 <= header_row < len(head) else guess_header(head)
    width = max(len(r) for r in head)
    header = head[h] + [""] * (width - len(head[h])) if h >= 0 else [f"Column {_col(i)}" for i in range(width)]
    body = head[h + 1:h + 11]
    if list_type == PIN:
        from app.services import pin_lists
        mapping = pin_lists.guess_mapping(header if h >= 0 else [""] * width, body)
    else:
        mapping = guess_mapping(header)
    lender = _guess_lender(name, kb_bank)
    from app.services.banker_directory import canonical_lender
    return {"token": token, "kb_path": kb_path, "source": name, "source_kind": source_kind, "sheets": names,
            "sheet": use, "header_row": h, "header": header, "rows": body, "mapping": mapping,
            "lender": canonical_lender(lender)[0] if lender else "", "list_date": _guess_date(name),
            "product": _guess_product(name, kb_product) or DEFAULT_PRODUCT, "list_type": list_type}


def _col(i: int) -> str:
    return chr(65 + i % 26) * (i // 26 + 1)


def _guess_product(source: str, kb_product: str = "") -> str:
    if kb_product:
        return kb_product
    if re.search(r"(?<![a-z])(bl|business|sme|msme|udyog)(?![a-z])", source, re.I):
        return "Business Loan"
    return ""


# ------------------------------------------------------------------ importing a version
def _clean_salaries(raw) -> Dict[str, float]:
    out, problems = {}, []
    for cat, v in (raw or {}).items():
        cat = " ".join(str(cat).split())
        if not cat or v in (None, ""):
            continue
        try:
            amount = float(str(v).replace(",", ""))
        except ValueError:
            problems.append(f"Minimum salary for {cat} is not a number.")
            continue
        if not 0 < amount <= MAX_SALARY:
            problems.append(f"Minimum salary for {cat} must be a monthly amount above 0.")
            continue
        out[cat] = amount
    if problems:
        raise ListError(problems)
    return out


def _check_meta(lender: str, kind: str, list_date: Optional[str], product: str, list_type: str = COMPANY) -> List[str]:
    problems = []
    if not lender.strip():
        problems.append("Choose the lender this list belongs to.")
    if list_type == PIN and kind not in PIN_KINDS:
        problems.append("Choose whether the list holds serviceable PIN codes, negative-area PIN codes, or both.")
    elif list_type != PIN and kind not in KINDS:
        problems.append("Choose whether this is a category list or an approved-company list.")
    if list_date:
        try:
            d = date.fromisoformat(list_date)
            if d > date.today():
                problems.append("The list date is in the future.")
        except ValueError:
            problems.append("The list date must be a date (YYYY-MM-DD).")
    if not product.strip():
        problems.append("Choose the loan type the list is for.")
    return problems


def import_company_list(*, token: str = "", kb_path: str = "", sheet: str = "", header_row: int = 0,
                        mapping: Dict[str, Optional[int]], lender: str, product: str = DEFAULT_PRODUCT, kind: str = "",
                        list_date: Optional[str] = None, min_salary: Optional[dict] = None, note: str = "",
                        by: str = "") -> dict:
    """Read the whole sheet into a new DRAFT version. Rows without a company name are skipped (and counted)."""
    from app.services.banker_directory import canonical_lender
    path, name, source_kind, _, _ = _source(token, kb_path)
    lender = canonical_lender(" ".join((lender or "").split()))[0]
    product = " ".join((product or DEFAULT_PRODUCT).split())
    col = {f: (int(mapping[f]) if mapping.get(f) not in (None, "") else None) for f in COMPANY_FIELDS}
    kind = kind or ("category" if col["category"] is not None else "approved")
    problems = _check_meta(lender, kind, list_date, product)
    if col["name"] is None:
        problems.append("Choose the column with the company name.")
    if kind == "category" and col["category"] is None:
        problems.append("A category list needs the column with the category.")
    if any(v is not None and not 0 <= v < MAX_COLS for v in col.values()):
        problems.append("A chosen column is outside the sheet.")
    salaries = _clean_salaries(min_salary)
    if problems:
        raise ListError(problems)
    def get(row, f):
        i = col[f]
        return row[i] if i is not None and i < len(row) else ""

    t = _now()
    out, skipped, cats, seen = [], 0, {}, set()
    with sheets(path) as books:
        rows = books.get(sheet) if sheet else next(iter(books.values()), None)
        if rows is None:
            raise ListError([f"The file has no sheet named {sheet}."])
        for n, row in enumerate(rows):
            if n <= header_row:
                continue
            company = get(row, "name")
            k = company_names.key(company)
            if not k:
                skipped += 1
                continue
            cat = get(row, "category")[:60]
            if (k, cat) in seen:                    # the same company twice with the same category: once
                skipped += 1
                continue
            seen.add((k, cat))
            out.append((len(out) + 1, company[:200], k[:200], company_names.first_word(k)[:60], cat,
                        get(row, "cin")[:30], get(row, "city")[:80]))
            if cat:
                cats[cat] = cats.get(cat, 0) + 1
            if len(out) > MAX_ROWS:
                raise ListError([f"The sheet has more than {MAX_ROWS:,} companies; split it or check the sheet chosen."])
    if not out:
        raise ListError(["No company names were found in the chosen column."])
    unknown = [c for c in salaries if c not in cats] if kind == "category" else []
    if unknown:
        raise ListError([f"Minimum salary given for a category not in the list: {', '.join(unknown)}."])
    mapping_saved = {"sheet": sheet, "header_row": header_row, **col}
    lid = store_draft(COMPANY, lender=lender, product=product, kind=kind, list_date=list_date, source=name,
                      source_kind=source_kind, mapping=mapping_saved, min_salary=salaries, categories=cats, rows=out,
                      skipped=skipped, note=note, by=by, token=token)
    return get_list(lid)


def store_draft(list_type: str, *, lender, product, kind, list_date, source, source_kind, mapping, min_salary,
                categories, rows, skipped, note, by, token="") -> int:
    """A new DRAFT version and its rows (each row: the row table's columns after list_id). Returns its id; an
    uploaded file is deleted once stored."""
    table, cols = ROW_TABLE[list_type], ROW_COLUMNS[list_type]
    marks = ",".join("?" * (cols.count(",") + 2))
    with closing(_conn()) as c:
        lid = c.execute("INSERT INTO ll_lists(list_type, lender, product, kind, status, version, list_date, source, "
                        "source_kind, mapping, min_salary, categories, rows, skipped, note, created, created_by) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) RETURNING id",
                        (list_type, lender, product, kind, DRAFT, 0, list_date, source, source_kind,
                         json.dumps(mapping), json.dumps(min_salary), json.dumps(categories), len(rows), skipped,
                         (note or "")[:500], _now(), by)).fetchone()["id"]
        for i in range(0, len(rows), 5000):
            c.executemany(f"INSERT INTO {table}(list_id, {cols}) VALUES ({marks})", [(lid, *r) for r in rows[i:i + 5000]])
        c.commit()
    if source_kind == "upload" and token:
        for p in _pending_dir().glob(f"{token}.*"):
            p.unlink(missing_ok=True)
    return lid


# ------------------------------------------------------------------ admin: read, approve, change
def _view(r) -> dict:
    return {"id": r["id"], "list_type": r["list_type"], "lender": r["lender"], "product": r["product"],
            "kind": r["kind"], "status": r["status"], "version": r["version"], "list_date": r["list_date"],
            "source": r["source"], "source_kind": r["source_kind"], "mapping": json.loads(r["mapping"] or "{}"),
            "min_salary": json.loads(r["min_salary"] or "{}"), "categories": json.loads(r["categories"] or "{}"),
            "rows": r["rows"], "skipped": r["skipped"], "note": r["note"], "created": r["created"],
            "created_by": r["created_by"], "decided": r["decided"], "decided_by": r["decided_by"]}


def lists(list_type: str = COMPANY, include_rejected: bool = False) -> List[dict]:
    with closing(_conn()) as c:
        rows = c.execute("SELECT * FROM ll_lists WHERE list_type=? ORDER BY lender, product, id DESC",
                         (list_type,)).fetchall()
    return [_view(r) for r in rows if include_rejected or r["status"] != REJECTED]


def get_list(list_id: int, sample: int = 0) -> Optional[dict]:
    with closing(_conn()) as c:
        r = c.execute("SELECT * FROM ll_lists WHERE id=?", (list_id,)).fetchone()
        if not r:
            return None
        out = _view(r)
        if sample:
            cols = ("name, category, cin, city" if r["list_type"] == COMPANY
                    else "pin, status, raw_status, city, district, state, branch, note")
            out["sample"] = [dict(x) for x in c.execute(
                f"SELECT {cols} FROM {ROW_TABLE[r['list_type']]} WHERE list_id=? ORDER BY row_no LIMIT ?",
                (list_id, sample))]
    return out


def update_draft(list_id: int, data: dict, by: str = "") -> Optional[dict]:
    """A draft's lender, product, kind, list date, minimum salaries and note (its rows are as imported)."""
    from app.services.banker_directory import canonical_lender
    cur = get_list(list_id)
    if cur is None:
        return None
    if cur["status"] != DRAFT:
        raise ListError(["Only a draft can be changed. Copy the list as a new draft to change it."])
    lender = canonical_lender(" ".join(str(data.get("lender", cur["lender"])).split()))[0]
    product = " ".join(str(data.get("product", cur["product"])).split())
    kind = data.get("kind", cur["kind"])
    list_date = data.get("list_date", cur["list_date"]) or None
    problems = _check_meta(lender, kind, list_date, product, cur["list_type"])
    if cur["list_type"] == PIN:
        if (kind == "mixed") != (cur["mapping"].get("status") is not None):
            problems.append("Only a list with a status column is mixed; re-import the file to change that.")
        if problems:
            raise ListError(problems)
        with closing(_conn()) as c:
            c.execute("UPDATE ll_lists SET lender=?, product=?, kind=?, list_date=?, note=? WHERE id=?",
                      (lender, product, kind, list_date, str(data.get("note", cur["note"]))[:500], list_id))
            if kind != "mixed" and kind != cur["kind"]:      # a one-kind list: every PIN takes the new kind
                c.execute("UPDATE ll_pins SET status=? WHERE list_id=?", (kind, list_id))
                c.execute("UPDATE ll_lists SET categories=? WHERE id=?", (json.dumps({"": {"status": kind,
                          "rows": cur["rows"]}}), list_id))
            c.commit()
        return get_list(list_id)
    if kind == "category" and cur["mapping"].get("category") is None:
        problems.append("This list has no category column; it can only be an approved-company list.")
    if problems:
        raise ListError(problems)
    salaries = _clean_salaries(data.get("min_salary", cur["min_salary"]))
    unknown = [c for c in salaries if c not in cur["categories"]] if kind == "category" else []
    if unknown:
        raise ListError([f"Minimum salary given for a category not in the list: {', '.join(unknown)}."])
    with closing(_conn()) as c:
        c.execute("UPDATE ll_lists SET lender=?, product=?, kind=?, list_date=?, min_salary=?, note=? WHERE id=?",
                  (lender, product, kind, list_date, json.dumps(salaries), str(data.get("note", cur["note"]))[:500],
                   list_id))
        c.commit()
    return get_list(list_id)


def _slot(cur: dict) -> Tuple[str, tuple]:
    """The versions that replace each other: a lender's lists of one type for one loan type; for PIN lists the
    negative-area list and the main (serviceable / mixed) list are separate slots."""
    sql, args = "list_type=? AND lender=? AND product=?", (cur["list_type"], cur["lender"], cur["product"])
    if cur["list_type"] == PIN:
        sql += " AND kind IN (?, ?)" if cur["kind"] != "negative" else " AND kind IN (?)"
        args += ("serviceable", "mixed") if cur["kind"] != "negative" else ("negative",)
    return sql, args


def approve(list_id: int, by: str = "") -> Optional[dict]:
    """The draft becomes the lender's active list for its product; the one it replaces is archived."""
    cur = get_list(list_id)
    if cur is None:
        return None
    if cur["status"] != DRAFT:
        raise ListError(["Only a draft can be approved."])
    if not cur["list_date"]:
        raise ListError(["Set the list date before approving: every result shows it."])
    t = _now()
    slot, args = _slot(cur)
    with closing(_conn()) as c:
        top = c.execute(f"SELECT MAX(version) AS v FROM ll_lists WHERE {slot}", args).fetchone()["v"] or 0
        c.execute(f"UPDATE ll_lists SET status=?, decided=?, decided_by=? WHERE {slot} AND status=?",
                  (ARCHIVED, t, by, *args, ACTIVE))
        c.execute("UPDATE ll_lists SET status=?, version=?, decided=?, decided_by=? WHERE id=?",
                  (ACTIVE, top + 1, t, by, list_id))
        c.commit()
    return get_list(list_id)


def restore(list_id: int, by: str = "") -> Optional[dict]:
    """An archived version is made active again (the active one is archived): a rollback."""
    cur = get_list(list_id)
    if cur is None:
        return None
    if cur["status"] != ARCHIVED:
        raise ListError(["Only an archived version can be restored."])
    t = _now()
    slot, args = _slot(cur)
    with closing(_conn()) as c:
        c.execute(f"UPDATE ll_lists SET status=?, decided=?, decided_by=? WHERE {slot} AND status=?",
                  (ARCHIVED, t, by, *args, ACTIVE))
        c.execute("UPDATE ll_lists SET status=?, decided=?, decided_by=? WHERE id=?", (ACTIVE, t, by, list_id))
        c.commit()
    return get_list(list_id)


def withdraw(list_id: int, by: str = "") -> Optional[dict]:
    """The active version stops being used (archived); the lender then shows "List not loaded"."""
    cur = get_list(list_id)
    if cur is None:
        return None
    if cur["status"] != ACTIVE:
        raise ListError(["Only the active version can be withdrawn."])
    with closing(_conn()) as c:
        c.execute("UPDATE ll_lists SET status=?, decided=?, decided_by=? WHERE id=?", (ARCHIVED, _now(), by, list_id))
        c.commit()
    return get_list(list_id)


def reject(list_id: int, by: str = "") -> Optional[dict]:
    """A draft is dropped: its rows are deleted, the record stays (who rejected it, when)."""
    cur = get_list(list_id)
    if cur is None:
        return None
    if cur["status"] != DRAFT:
        raise ListError(["Only a draft can be rejected."])
    with closing(_conn()) as c:
        c.execute(f"DELETE FROM {ROW_TABLE[cur['list_type']]} WHERE list_id=?", (list_id,))
        c.execute("UPDATE ll_lists SET status=?, decided=?, decided_by=? WHERE id=?", (REJECTED, _now(), by, list_id))
        c.commit()
    return get_list(list_id)


def copy_as_draft(list_id: int, by: str = "") -> Optional[dict]:
    """A new draft with the same rows and settings: change it, then approve it as the next version."""
    cur = get_list(list_id)
    if cur is None:
        return None
    if cur["status"] not in (ACTIVE, ARCHIVED):
        raise ListError(["Only an approved version can be copied."])
    with closing(_conn()) as c:
        new = c.execute("INSERT INTO ll_lists(list_type, lender, product, kind, status, version, list_date, source, "
                        "source_kind, mapping, min_salary, categories, rows, skipped, note, created, created_by) "
                        "SELECT list_type, lender, product, kind, ?, 0, list_date, source, source_kind, mapping, "
                        "min_salary, categories, rows, skipped, ?, ?, ? FROM ll_lists WHERE id=? RETURNING id",
                        (DRAFT, f"Copy of v{cur['version']}", _now(), by, list_id)).fetchone()["id"]
        table, cols = ROW_TABLE[cur["list_type"]], ROW_COLUMNS[cur["list_type"]]
        c.execute(f"INSERT INTO {table}(list_id, {cols}) SELECT ?, {cols} FROM {table} WHERE list_id=?", (new, list_id))
        c.commit()
    return get_list(new)


# ------------------------------------------------------------------ reading the active lists
def _active(c, list_type: str, product: str) -> List[sqlite3.Row]:
    return c.execute("SELECT * FROM ll_lists WHERE list_type=? AND status=? AND product=? ORDER BY lender",
                     (list_type, ACTIVE, product)).fetchall()


def active_lenders(list_type: str = COMPANY, product: str = DEFAULT_PRODUCT) -> List[str]:
    try:
        with closing(_conn()) as c:
            return [r["lender"] for r in _active(c, list_type, product)]
    except (sqlite3.Error, Exception) as e:          # tables not made yet (a bare test): no lists
        log.debug("lender lists unavailable: %s", e)
        return []


def _salary_check(kind: str, category: str, salaries: Dict[str, float], salary: Optional[float]) -> dict:
    need = salaries.get(category) if category else None
    if need is None and category:
        need = next((v for k, v in salaries.items() if company_names.key(k) == company_names.key(category)), None)
    if need is None:
        return {"min_salary": None, "salary_check": "no_minimum"}
    if salary is None:
        return {"min_salary": need, "salary_check": "not_given"}
    return {"min_salary": need, "salary_check": "meets" if salary >= need else "below"}


def company_status(company: str, lender: str, product: str = DEFAULT_PRODUCT) -> Optional[dict]:
    """The lender's active list's word on one company (the rules engine's read): None when the lender has no active
    list for the product. {kind, listed, category, min_salary_table, list_date, version, matched}"""
    k = company_names.key(company)
    if not k:
        return None
    from app.services.banker_directory import canonical_lender
    name = canonical_lender(lender)[0]
    try:
        with closing(_conn()) as c:
            lst = c.execute("SELECT * FROM ll_lists WHERE list_type=? AND status=? AND product=? AND lower(lender)=?",
                            (COMPANY, ACTIVE, product, name.lower())).fetchone()
            if not lst:
                return None
            hit = c.execute("SELECT name, category FROM ll_companies WHERE list_id=? AND key=? ORDER BY row_no LIMIT 1",
                            (lst["id"], k)).fetchone()
    except sqlite3.Error:
        return None
    return {"lender": lst["lender"], "kind": lst["kind"], "listed": hit is not None,
            "category": hit["category"] if hit else "", "matched": hit["name"] if hit else "",
            "min_salary": json.loads(lst["min_salary"] or "{}"), "list_date": lst["list_date"],
            "version": lst["version"]}


def not_listed_text(lender: str) -> str:
    return f"Not in {lender}'s list loaded in the app"


def check_company(company: str, salary: Optional[float] = None, product: str = DEFAULT_PRODUCT,
                  lenders: Optional[List[str]] = None) -> dict:
    """The Company Category tool: each lender's active list on this company (exact key match only), close names
    offered as suggestions (never used as a match), and the lenders that have no list loaded."""
    k = company_names.key(company)
    if not k:
        raise ListError(["Type the company name."])
    results, pool = [], {}
    with closing(_conn()) as c:
        for lst in _active(c, COMPANY, product):
            hits = c.execute("SELECT name, category, city FROM ll_companies WHERE list_id=? AND key=? ORDER BY row_no",
                             (lst["id"], k)).fetchall()
            salaries = json.loads(lst["min_salary"] or "{}")
            base = {"lender": lst["lender"], "kind": lst["kind"], "list_date": lst["list_date"],
                    "version": lst["version"], "list_id": lst["id"]}
            if hits:
                cats = list(dict.fromkeys(h["category"] for h in hits))
                for cat in cats:
                    h = next(x for x in hits if x["category"] == cat)
                    results.append({**base, "status": "listed", "category": cat, "matched": h["name"],
                                    "city": h["city"], **_salary_check(lst["kind"], cat, salaries, salary)})
            else:
                results.append({**base, "status": "not_listed", "category": "", "matched": "", "city": "",
                                "text": not_listed_text(lst["lender"]), "min_salary": None, "salary_check": ""})
                # close names: same first word, or a name starting with the first 3 letters (a typo later on)
                fw = company_names.first_word(k)
                for r in c.execute("SELECT name, key FROM ll_companies WHERE list_id=? AND (first=? OR first LIKE ?) "
                                   "LIMIT 3000", (lst["id"], fw, fw[:3] + "%")):
                    pool.setdefault(r["name"], r["key"])
    loaded = {r["lender"].lower() for r in results}
    missing = sorted({x for x in (lenders or []) if x and x.lower() not in loaded}, key=str.lower)
    suggestions = []
    if any(r["status"] == "not_listed" for r in results):
        listed_keys = {company_names.key(r["matched"]) for r in results if r["status"] == "listed"}
        suggestions = [n for n, _ in company_names.close_matches(k, pool.items(), limit=8)
                       if company_names.key(n) not in listed_keys][:5]
    order = {"listed": 0, "not_listed": 1}
    results.sort(key=lambda r: (order[r["status"]], r["lender"].lower()))
    return {"query": " ".join(company.split()), "key": k, "salary": salary, "product": product, "results": results,
            "suggestions": suggestions, "not_loaded": missing, "indicative": INDICATIVE}
