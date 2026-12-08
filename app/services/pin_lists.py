"""Lenders' PIN code lists (PARTNER_TOOLS_PROMPT.md Stage 4), in the lender-list store (app/services/lender_lists.py:
same upload / KB import, draft, approve, archive, restore).

A PIN list's kind is chosen at import:
    serviceable  every PIN in it is serviceable (most lenders' "serviceable PIN codes" sheets)
    negative     every PIN in it is a negative area (Bajaj's "Total Negative List")
    mixed        a status column says which each PIN is ("Serviceable" / "Negative" / "OGL" / "Yes" / "No" ...)
A lender has at most one active main list (serviceable or mixed) and one active negative-area list per loan type.

How a status cell is read is shown to the admin on the draft (each value written in the file, what it was read as,
how many rows): a value the app cannot read is kept as "unread" and never used, so a wrongly read file is seen before
it is approved.

What a partner sees for a PIN, per lender (never "approved" / "not serviceable" from a missing row):
    Negative area           the PIN is in the lender's negative-area list, or marked negative in its main list
    OGL                     marked outside geographic limits (ask the lender)
    Serviceable             in the lender's main list as serviceable
    Not in list loaded      the lender has a main list and the PIN is not in it
    Not in negative list    the lender has only a negative-area list loaded and the PIN is not in it
    List not loaded         the lender has no active PIN list for the loan type
No model call anywhere. TOOL_PINCODE: off / admin (admins import and try it) / on (partners use the tool; New Chat's
PIN check reads the lists, and a negative-area PIN fails the lender's "PIN code" rule)."""
import re
import sqlite3
from contextlib import closing
from typing import Dict, List, Optional

from app.services import lender_lists as ll
from app.services.lender_lists import ListError

PIN_FIELDS = ("pin", "status", "city", "district", "state", "branch", "note")
SERVICEABLE, NEGATIVE, OGL, UNREAD = "serviceable", "negative", "ogl", "unread"
MAX_REVERSE = 500
_HEADERS = {"pin": re.compile(r"pin\s*[-_]?\s*(code)?(?![a-z])|zip|postal\s*code|post\s*code", re.I),
            "status": re.compile(r"status|serviceab\w*|negative|(?<![a-z])type(?![a-z])|flag|(?<![a-z])ogl(?![a-z])|"
                                 r"category|remarks?\s*status", re.I),
            "city": re.compile(r"(city|location|town|area|locality)(?![a-z])", re.I),
            "district": re.compile(r"district", re.I),
            "state": re.compile(r"(?<![a-z])state(?![a-z])", re.I),
            "branch": re.compile(r"branch|(?<![a-z])sol(?![a-z])|hub|cent(re|er)", re.I),
            "note": re.compile(r"note|remark|comment", re.I)}
_PIN = re.compile(r"^[1-9]\d{5}$")

# How status cells are read (lower case, spaces squeezed). Checked in this order: negative words first, so
# "not serviceable" is negative, then OGL, then serviceable.
_NEG = re.compile(r"\b(negative|neg|non[\s-]?serviceable|not\s+serviceable|unserviceable|non[\s-]?service|blocked|"
                  r"barred|caution|restricted|inactive|deactivated?|no|n|excluded|exclude|stop|closed|red)\b")
_OGL = re.compile(r"\b(ogl|out\s+of\s+geo\w*(\s+limits?)?|outside\s+geo\w*|beyond\s+limits?)\b")
_POS = re.compile(r"\b(serviceable|servicable|serviced|service|positive|active|live|yes|y|ok|allowed|approved|"
                  r"open|green|covered|igl|inside\s+geo\w*)\b")


def read_status(value: str, default: str = "") -> str:
    """serviceable / negative / ogl for a status cell; the list's kind for a blank one; unread otherwise."""
    v = " ".join(str(value or "").lower().replace("_", " ").split())
    if not v:
        return default or UNREAD
    if _NEG.search(v):
        return NEGATIVE
    if _OGL.search(v):
        return OGL
    if _POS.search(v):
        return SERVICEABLE
    return UNREAD


def clean_pin(value) -> str:
    """A 6-digit PIN from a cell ("411 001", "411001.0", " 411001 ") or ''."""
    s = str(value or "").strip()
    if re.fullmatch(r"\d+\.0+", s):
        s = s.split(".")[0]
    s = re.sub(r"[\s-]", "", s)
    return s if _PIN.match(s) else ""


def _is_pin_column(values: List[str]) -> bool:
    filled = [v for v in values if v]
    return bool(filled) and sum(1 for v in filled if clean_pin(v)) >= 0.8 * len(filled)


def guess_header(rows: List[List[str]]) -> int:
    """The header row; -1 when the first row is already data (a bare column of PIN codes)."""
    if rows and any(clean_pin(c) for c in rows[0]):
        return -1
    return ll.guess_header(rows, _HEADERS)


def guess_mapping(header: List[str], body: List[List[str]]) -> Dict[str, Optional[int]]:
    """Column per field from the header's words; the PIN column also from the data (the column of 6-digit codes)."""
    out: Dict[str, Optional[int]] = {f: None for f in PIN_FIELDS}
    taken = set()
    for f in PIN_FIELDS:
        i = next((i for i, h in enumerate(header) if i not in taken and ll._heading(h) and _HEADERS[f].search(h)), None)
        if f == "pin" and i is not None and not _is_pin_column([r[i] if i < len(r) else "" for r in body]):
            i = None                                       # "Pincode type" or "PIN status": not the codes
        if i is not None:
            out[f] = i
            taken.add(i)
    if out["pin"] is None:
        width = max([len(header)] + [len(r) for r in body])
        out["pin"] = next((i for i in range(width) if i not in taken and
                           _is_pin_column([r[i] if i < len(r) else "" for r in body])), None)
    return out


def import_pin_list(*, token: str = "", kb_path: str = "", sheet: str = "", header_row: int = 0,
                    mapping: Dict[str, Optional[int]], lender: str, product: str = ll.DEFAULT_PRODUCT, kind: str = "",
                    list_date: Optional[str] = None, note: str = "", by: str = "") -> dict:
    """Read the whole sheet into a new DRAFT PIN list. Rows without a valid 6-digit PIN are skipped (and counted);
    the same PIN twice keeps the first row (a negative mark wins over serviceable)."""
    from app.services.banker_directory import canonical_lender
    path, name, source_kind, _, _ = ll._source(token, kb_path)
    lender = canonical_lender(" ".join((lender or "").split()))[0]
    product = " ".join((product or ll.DEFAULT_PRODUCT).split())
    col = {f: (int(mapping[f]) if mapping.get(f) not in (None, "") else None) for f in PIN_FIELDS}
    kind = kind or ("mixed" if col["status"] is not None else SERVICEABLE)
    problems = ll._check_meta(lender, kind, list_date, product, ll.PIN)
    if col["pin"] is None:
        problems.append("Choose the column with the PIN codes.")
    if kind == "mixed" and col["status"] is None:
        problems.append("A mixed list needs the column that says serviceable or negative.")
    if kind != "mixed" and col["status"] is not None:
        problems.append("A list of one kind does not use a status column: choose mixed, or leave the status column out.")
    if any(v is not None and not 0 <= v < ll.MAX_COLS for v in col.values()):
        problems.append("A chosen column is outside the sheet.")
    if problems:
        raise ListError(problems)

    def get(row, f, n=80):
        i = col[f]
        return (row[i] if i is not None and i < len(row) else "")[:n]

    found: Dict[str, list] = {}
    skipped, values = 0, {}
    with ll.sheets(path) as books:
        rows = books.get(sheet) if sheet else next(iter(books.values()), None)
        if rows is None:
            raise ListError([f"The file has no sheet named {sheet}."])
        for n, row in enumerate(rows):
            if n <= header_row:
                continue
            pin = clean_pin(get(row, "pin"))
            if not pin:
                skipped += 1
                continue
            raw = get(row, "status", 60) if kind == "mixed" else ""
            status = read_status(raw) if kind == "mixed" else kind
            v = values.setdefault(raw, {"status": status, "rows": 0})
            v["rows"] += 1
            old = found.get(pin)
            if old is not None:
                skipped += 1
                if status == NEGATIVE and old[1] != NEGATIVE:      # a negative mark is never lost to a repeat
                    old[1], old[2] = NEGATIVE, raw
                continue
            found[pin] = [pin, status, raw, get(row, "city"), get(row, "district"), get(row, "state"),
                          get(row, "branch"), get(row, "note", 200)]
            if len(found) > ll.MAX_ROWS:
                raise ListError([f"The sheet has more than {ll.MAX_ROWS:,} PIN codes; check the sheet chosen."])
    if not found:
        raise ListError(["No 6-digit PIN codes were found in the chosen column."])
    out = [(i, *r) for i, r in enumerate(found.values(), 1)]
    lid = ll.store_draft(ll.PIN, lender=lender, product=product, kind=kind, list_date=list_date, source=name,
                         source_kind=source_kind, mapping={"sheet": sheet, "header_row": header_row, **col},
                         min_salary={}, categories=values, rows=out, skipped=skipped, note=note, by=by, token=token)
    return ll.get_list(lid)


# ------------------------------------------------------------------ reading the active lists
def _active(c, product: str, lender: Optional[str] = None) -> List[sqlite3.Row]:
    sql, args = "SELECT * FROM ll_lists WHERE list_type=? AND status=? AND product=?", [ll.PIN, ll.ACTIVE, product]
    if lender:
        sql += " AND lower(lender)=?"
        args.append(lender.lower())
    return c.execute(sql + " ORDER BY lender", args).fetchall()


def products() -> List[str]:
    """Loan types with an active PIN list (Personal Loan first)."""
    try:
        with closing(ll._conn()) as c:
            got = {r["product"] for r in c.execute("SELECT DISTINCT product FROM ll_lists WHERE list_type=? AND status=?",
                                                    (ll.PIN, ll.ACTIVE))}
    except sqlite3.Error:
        return [ll.DEFAULT_PRODUCT]
    return [ll.DEFAULT_PRODUCT] + sorted(got - {ll.DEFAULT_PRODUCT})


def active_lenders(product: str = ll.DEFAULT_PRODUCT) -> List[str]:
    try:
        with closing(ll._conn()) as c:
            return sorted({r["lender"] for r in _active(c, product)}, key=str.lower)
    except sqlite3.Error:
        return []


_ORDER = {NEGATIVE: 0, OGL: 1, SERVICEABLE: 2}
TEXT = {NEGATIVE: "Negative area", OGL: "OGL (outside geographic limits)", SERVICEABLE: "Serviceable",
        "not_listed": "Not in {lender}'s PIN list loaded in the app",
        "not_negative": "Not in {lender}'s negative-area list loaded in the app (no serviceable list loaded)"}


def _lender_view(c, lender: str, lists: List[sqlite3.Row], pin: str) -> dict:
    """One lender's word on one PIN from its active lists (main and negative-area)."""
    hits = []
    for lst in lists:
        r = c.execute("SELECT * FROM ll_pins WHERE list_id=? AND pin=? AND status<>?", (lst["id"], pin, UNREAD)).fetchone()
        if r:
            hits.append((lst, r))
    base = {"lender": lender, "branch": "", "city": "", "note": "", "list_date": None, "version": None}
    if hits:
        lst, r = min(hits, key=lambda h: _ORDER[h[1]["status"]])
        return {**base, "status": r["status"], "text": TEXT[r["status"]], "branch": r["branch"],
                "city": ", ".join(x for x in (r["city"], r["district"]) if x), "note": r["note"],
                "list_date": lst["list_date"], "version": lst["version"], "list_kind": lst["kind"]}
    main = [x for x in lists if x["kind"] != NEGATIVE]
    lst = (main or lists)[0]
    status = "not_listed" if main else "not_negative"
    return {**base, "status": status, "text": TEXT[status].format(lender=lender), "list_date": lst["list_date"],
            "version": lst["version"], "list_kind": lst["kind"]}


def check_pin(pin: str, product: str = ll.DEFAULT_PRODUCT, lenders: Optional[List[str]] = None,
              place: Optional[dict] = None) -> dict:
    """The PIN tool: each lender's active PIN lists on this PIN, and the lenders with no list loaded."""
    p = clean_pin(pin)
    if not p:
        raise ListError(["Type a 6-digit PIN code."])
    by_lender: Dict[str, List[sqlite3.Row]] = {}
    with closing(ll._conn()) as c:
        for lst in _active(c, product):
            by_lender.setdefault(lst["lender"], []).append(lst)
        results = [_lender_view(c, name, lists, p) for name, lists in by_lender.items()]
    order = {NEGATIVE: 0, OGL: 1, SERVICEABLE: 2, "not_listed": 3, "not_negative": 4}
    results.sort(key=lambda r: (order[r["status"]], r["lender"].lower()))
    loaded = {x.lower() for x in by_lender}
    missing = sorted({x for x in (lenders or []) if x and x.lower() not in loaded}, key=str.lower)
    return {"pin": p, "place": place, "product": product, "results": results, "not_loaded": missing,
            "indicative": ll.INDICATIVE}


def pin_status(pin: str, lender: str, product: str = ll.DEFAULT_PRODUCT) -> Optional[dict]:
    """One lender's word on one PIN (the rules engine's read); None when it has no active PIN list for the product."""
    p = clean_pin(pin)
    if not p:
        return None
    from app.services.banker_directory import canonical_lender
    name = canonical_lender(lender)[0]
    try:
        with closing(ll._conn()) as c:
            lists = _active(c, product, name)
            return _lender_view(c, lists[0]["lender"], lists, p) if lists else None
    except sqlite3.Error:
        return None


def lender_pins(lender: str, product: str = ll.DEFAULT_PRODUCT, q: str = "") -> dict:
    """The reverse view: one lender's PIN codes for a city, district, state or branch (or a PIN prefix)."""
    from app.services.banker_directory import canonical_lender
    lender = canonical_lender(" ".join((lender or "").split()))[0]
    q = " ".join((q or "").split())[:60]
    if len(q) < 2:
        raise ListError(["Type a city, district or the first digits of a PIN code (at least 2 characters)."])
    with closing(ll._conn()) as c:
        lists = _active(c, product, lender)
        if not lists:
            raise ListError([f"{lender} has no PIN list loaded for {product}."])
        ids = [x["id"] for x in lists]
        marks = ",".join("?" * len(ids))
        if q.isdigit():
            where, args = "pin LIKE ?", [q + "%"]
        else:
            like = f"%{q.lower()}%"
            where, args = ("(lower(city) LIKE ? OR lower(district) LIKE ? OR lower(state) LIKE ? OR lower(branch) LIKE ?)",
                           [like] * 4)
        rows = c.execute(f"SELECT pin, status, city, district, state, branch, note, list_id FROM ll_pins "
                         f"WHERE list_id IN ({marks}) AND status<>? AND {where} ORDER BY pin LIMIT ?",
                         [*ids, UNREAD, *args, MAX_REVERSE + 1]).fetchall()
    dates = {x["id"]: x["list_date"] for x in lists}
    out = [{"pin": r["pin"], "status": r["status"], "text": TEXT[r["status"]], "city": r["city"],
            "district": r["district"], "state": r["state"], "branch": r["branch"], "note": r["note"],
            "list_date": dates.get(r["list_id"])} for r in rows[:MAX_REVERSE]]
    has_place = any(r["city"] or r["district"] or r["state"] or r["branch"] for r in out)
    return {"lender": lists[0]["lender"], "product": product, "query": q, "pins": out,
            "more": len(rows) > MAX_REVERSE, "lists": [{"kind": x["kind"], "list_date": x["list_date"],
                                                        "version": x["version"]} for x in lists],
            "place_columns": has_place or q.isdigit(), "indicative": ll.INDICATIVE}


def summary(lst: dict) -> Dict[str, int]:
    """Rows per status for an admin's draft view."""
    out: Dict[str, int] = {}
    for v in (lst.get("categories") or {}).values():
        if isinstance(v, dict):
            out[v["status"]] = out.get(v["status"], 0) + v["rows"]
    return out

