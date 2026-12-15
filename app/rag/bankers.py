"""Banker / RM matching for a customer profile: the app, not the model, picks who to approach.

The RM lists hold thousands of rows per city (one list per month, plus copies), far more than the model can be
shown, and the table lookup refuses such broad matches. So here the rows are read straight from the keyword row
index (kb_rows) and:

1. filtered: ACTIVE document versions only; the row's city is the customer's city; its loan type is the one
   asked for ("Strong"), or the row names no loan type ("Good");
2. parsed into lender / banker / phone / email / branch, from the labelled columns ("Lender Name: ...");
   rows without a lender, a name and a phone are skipped (nothing is guessed from unlabelled columns);
3. de-duplicated by lender + banker + phone, keeping the most recent list (its effective date, else the month
   in the file name, then the knowledge-base authority priority). The same banker with different phones keeps
   the number from the most recent list; two numbers in equally recent lists are marked "verify";
4. ranked: Strong before Good; then the most recent list; then how many monthly lists the banker appears in
   (a contact kept from January to August is more likely current); then how many RMs the lender has for this
   product in this city; one banker per lender before a second one, so the top 10 cover 10 lenders when the
   lists have them. The rest of the lenders go to "Also check".

Bank-specific eligibility (each lender's own CIBIL / income / FOIR rules) is not in the RM lists and no
structured lender policies are loaded, so it does not change the ranking; the eligibility snapshot is the app's
indicative calculation for the customer.

Steps 1-3 are done once per sync by the banker directory (app/services/banker_directory.py: normalised lender,
city and product names, identical files skipped, indexed tables). Until the directory matches the current
knowledge base, the rows are read and parsed here, as before; both paths are ranked by rank_records().
"""
import json
import logging
import re
import sqlite3
from contextlib import closing
from dataclasses import dataclass, field, replace
from typing import Dict, List, Optional, Tuple

from langchain_core.documents import Document

from app.rag import entities

log = logging.getLogger(__name__)
TOP = 10
CHANNEL_PARTNER_CONTACT_LIMIT = 5
ALSO_CHECK = 8
PAGE = 20                         # bankers per "Show more bankers" page (the app's ranking; no model call)
MAX_ROWS_READ = 60000

NOT_FOUND = ("No matching banker was found in the knowledge base for this loan type and location. Try another city, "
             "lender, or loan category, or update the knowledge base with the latest RM list.")
# A customer's (User's) account: bank RM names and numbers are for 9paisa partners (app/core/permissions.py).
HIDDEN = ("Use Help & Support to ask the 9paisa team to connect you with the right banker.")

_BANKER_ROLE = re.compile(
    r"\b(?:r\.?\s*ms?|bankers?|asms?|(?:relationship|sales|bank|branch) managers?)\b|आर\s*एम|बैंकर|बँकर",
    re.I,
)
_CONTACT_REQUEST = re.compile(
    r"\b(?:numbers?|no\.?|contacts?|phone|mobile|call|reach|whatsapp|email|names?)\b|नंबर|नम्बर|क्रमांक|फोन|संपर्क",
    re.I,
)


def contact_requested(question: str, prior_question: str = "") -> bool:
    """Catch direct banker requests and short requests for details about the banker just discussed."""
    return bool(_BANKER_ROLE.search(question) or (
        prior_question and _BANKER_ROLE.search(prior_question)
        and _CONTACT_REQUEST.search(question) and len(question.split()) <= 10
    ))


def contact_products(question: str, loan_type: str = "", prior_question: str = "") -> List[str]:
    from app.rag import business_intake, entities
    for text in (question, loan_type, prior_question):
        products = business_intake.route_products(text, entities.find_products(text))
        if products:
            return products
    return []

_KEYS = {
    "lender": ("lender name", "lender", "bank name", "bank", "nbfc name", "financier"),
    "name": ("bank/ nbfc rm name", "bank/nbfc rm name", "rm name", "banker name", "banker / rm", "banker", "contact person",
             "sm name", "asm name", "manager name", "name"),
    "phone": ("bank/ nbfc rm contact no", "bank/nbfc rm contact no", "rm contact no", "contact no", "contact number",
              "mobile no", "mobile number", "mobile", "phone", "phone no"),
    "email": ("email", "email id", "mail id", "e-mail"),
    "city": ("city*", "city", "location"),
    "loan_type": ("type of loan", "loan type", "product"),
    "branch": ("branch", "branch name", "area"),
    "designation": ("designation", "role"),
}
_MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def _fields(text: str) -> Dict[str, str]:
    """'Lender Name: X | City*: Pune | ...' -> {'lender': 'X', 'city': 'Pune', ...} (labelled columns only)."""
    text = re.sub(r"^\s*Business record:\s*", "", text, flags=re.I)
    raw = {}
    for part in text.split("|"):
        if ":" not in part:
            continue
        k, v = part.split(":", 1)
        k, v = k.strip().lower(), v.strip()
        if v and k not in raw:
            raw[k] = v
    out = {}
    for field_, names in _KEYS.items():
        for n in names:
            if raw.get(n):
                out[field_] = raw[n]
                break
    return out


def _recency(path: str, title: str, effective_from: Optional[str]) -> int:
    """yyyymm of the list: its effective date, else the month in its name ('Aug 2026', 'Jun-26'); 0 if unknown."""
    if effective_from and re.match(r"\d{4}-\d{2}", effective_from):
        return int(effective_from[:4] + effective_from[5:7])
    m = re.search(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s*[-. ]?\s*'?(20\d{2}|\d{2})\b",
                  f"{title} {path}".lower())
    if not m:
        return 0
    year = int(m.group(2)) + (2000 if len(m.group(2)) == 2 else 0)
    return year * 100 + _MONTHS[m.group(1)]


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def _digits(s: str) -> str:
    """The comparable phone number: digits only, without +91 or a leading 0."""
    d = re.sub(r"\D", "", s or "")
    if len(d) == 12 and d.startswith("91"):
        return d[2:]
    return d[1:] if len(d) == 11 and d.startswith("0") else d


def _phone_note(phone: str) -> str:
    return "" if len(_digits(phone)) == 10 else "verify number"


@dataclass
class Banker:
    lender: str
    name: str
    phone: str
    match: str                    # Strong | Good
    path: str
    title: str
    recency: int
    priority: int
    email: str = ""
    branch: str = ""
    designation: str = ""
    loan_type: str = ""
    notes: List[str] = field(default_factory=list)
    ref: str = ""                 # [S#] once the passages are numbered
    lists: int = 1                # monthly lists the banker appears in
    presence: int = 1             # the lender's RMs for this product in this city
    periods: frozenset = frozenset()   # yyyymm of every list naming this record (default: its own recency)
    occurrences: int = 1          # rows this record stands for

    def row(self) -> str:
        bits = [f"Lender Name: {self.lender}", f"Banker / RM: {self.name}", f"Contact No: {self.phone}"]
        bits += [f"{k}: {v}" for k, v in (("Designation", self.designation), ("Email", self.email),
                                          ("Branch", self.branch), ("Type of Loan", self.loan_type),
                                          ("Note", "; ".join(self.notes))) if v]
        return " | ".join(bits)

    def public(self) -> dict:
        """One row of a "Show more bankers" page (no source path: the RM lists are internal)."""
        return {"lender": self.lender, "name": self.name, "phone": self.phone, "email": self.email,
                "branch": self.branch, "designation": self.designation, "loan_type": self.loan_type,
                "match": self.match, "listed": _month_name(self.recency), "notes": list(self.notes)}


def _month_name(yyyymm: int) -> str:
    """202608 -> 'Aug 2026'; '' when the list's month is unknown."""
    month = yyyymm % 100
    if not 1 <= month <= 12:
        return ""
    return f"{list(_MONTHS)[month - 1].title()} {yyyymm // 100}"


@dataclass
class Match:
    loan_type: str
    city: str
    top: List[Banker] = field(default_factory=list)
    also: List[str] = field(default_factory=list)          # more lenders, names only
    rows_read: int = 0
    duplicates: int = 0
    conflicts: int = 0
    lenders_filter: List[str] = field(default_factory=list)  # only these lenders (a question naming a bank)
    excluded: List[str] = field(default_factory=list)        # lenders already shown ("other than above bank")
    error: str = ""                                           # the RM lists could not be read: the search is incomplete
    source: str = "row index"                                 # "directory" when read from the banker directory
    total: int = 0                                            # distinct bankers matched (before the top TOP)
    rest: List[Banker] = field(default_factory=list)          # the ranked bankers after the top ("Show more bankers")
    products: List[str] = field(default_factory=list)         # the loan types searched (several when combined)
    listed_as: str = ""                                       # the RM lists' product used for a business loan type
    order: str = ""                                           # how the rows are ordered, when not the usual ranking
    hidden: bool = False                                      # a customer's request: RM contacts are partners' only
    contacts_hidden: bool = False                             # lenders only, no RM: a General User's case answer

    @property
    def lenders(self) -> List[str]:
        return list(dict.fromkeys(b.lender for b in self.top))

    def more(self) -> Optional[dict]:
        """The search behind "Show more bankers" (sent with the answer's state): the UI sends it back to page
        through self.rest with more_page(). None when every matched banker is already shown."""
        if not self.rest or self.contacts_hidden:
            return None
        return {"products": self.products, "city": self.city, "lenders": self.lenders_filter,
                "exclude": self.excluded, "shown": len(self.top), "remaining": len(self.rest), "page": PAGE}

    def limit_for_partner(self) -> None:
        self.top = [
            replace(b, notes=["verify: conflicting number in the RM lists"
                              if note.startswith("verify: also listed as ") else note for note in b.notes])
            for b in self.top[:CHANNEL_PARTNER_CONTACT_LIMIT]
        ]
        self.rest = []

    def documents(self) -> List[Document]:
        """One passage per source list, with the chosen bankers' rows (so the answer can cite [S#])."""
        if self.contacts_hidden:          # a General User: no RM list passage ever reaches the model
            return []
        by_path: Dict[str, List[Banker]] = {}
        for b in self.top:
            by_path.setdefault(b.path, []).append(b)
        docs = []
        for i, (path, rows) in enumerate(by_path.items()):
            at = f" at {', '.join(self.lenders_filter)}" if self.lenders_filter else ""
            lines = [f"Source: {path} | Banker match", f"Document: {rows[0].title}",
                     f"BANKER MATCH: {self.loan_type or 'loan'} bankers{at} in {self.city} chosen by the app from this list "
                     f"(de-duplicated, newest list first; {self.total} distinct bankers matched, the best {len(self.top)} "
                     f"shown across all lists)."]
            if self.lenders_filter:
                # "bajaj housing finance" asked, "Bajaj Finserv" listed: without this the model refused, judging the
                # names different, although the app matched them on purpose
                lines.append(f"The lender named in the question was matched to {', '.join(self.lenders_filter)} by the "
                             "app's lender names (group company, short or former name of the same lender): these are "
                             "the bankers for the lender asked about.")
            lines += [b.row() for b in rows]
            docs.append(Document(id=f"bankers-{i}", page_content="\n".join(lines),
                                 metadata={"source": path, "section": "Banker match", "part": "Banker match",
                                           "lookup": True, "corpus": "urban_money"}))
        return docs

    def table(self) -> str:
        if self.hidden:
            return HIDDEN
        if self.contacts_hidden:
            return lenders_table(self)
        if not self.top:
            return NOT_FOUND
        out = ["| # | Bank / Lender | Banker / RM | Phone | Match |", "|---|---|---|---|---|"]
        for i, b in enumerate(self.top, 1):
            note = f" ({', '.join(b.notes)})" if b.notes else ""
            out.append(f"| {i} | {b.lender} | {b.name} {b.ref}".rstrip() + f" | {b.phone}{note} | {b.match} |")
        return "\n".join(out)

    def trace(self) -> dict:
        return {"loan_type": self.loan_type, "city": self.city, "source": self.source,
                "lenders_filter": self.lenders_filter, "excluded": self.excluded, "error": self.error,
                "rows_read": self.rows_read,
                "duplicates": self.duplicates, "conflicts": self.conflicts, "also_check": self.also,
                "top": [{"lender": b.lender, "name": b.name, "phone": b.phone, "match": b.match, "list": b.title,
                         "recency": b.recency, "lists": b.lists, "presence": b.presence, "notes": b.notes}
                        for b in self.top]}


def _rows(db, expr: str, active: Optional[dict]) -> List[Tuple[str, str]]:
    out = []
    for path, sha, text in db.execute("SELECT r.path, f.sha, r.text FROM kb_rows r JOIN kb_row_files f ON f.path = r.path "
                                      "WHERE kb_rows MATCH ? LIMIT ?", (expr, MAX_ROWS_READ)):
        if active is None or (path in active and active[path] == sha):
            out.append((path, text))
    return out


def find(loan_type: str, city: str, lenders: Optional[List[str]] = None, exclude: Optional[List[str]] = None,
         top: int = TOP) -> Match:
    """The bankers to approach for this loan type in this city, optionally only at these lenders (canonical
    names, e.g. from entities.find_banks) and never at the excluded ones (already shown). See the module
    docstring. top: bankers kept (a lender survey wants one for each of its lenders).

    The four business loans (NEW_LOAN_TYPES=on) are filed in the RM lists under other names ("MSME", "Term Loan",
    "Machinery loan", "Medical Equipment Loans"): their products are tried in order (business_intake.RM_PRODUCTS),
    the first with bankers listed for that product wins, and listed_as says which it was.

    A customer's (User's) request never gets bankers: an empty match marked hidden (app/core/permissions.py)."""
    from app.rag import metering
    if not metering.shows("rm_contacts"):
        return Match(loan_type, city, lenders_filter=list(lenders or []), hidden=True)
    return _search(loan_type, city, lenders, exclude, top)


def customer_lenders_on() -> bool:
    """CUSTOMER_CASE_ANSWERS=on and the request is a General User's (a customer account): their case answer gets the
    lenders the app ranks, without any RM contact."""
    from app.core import permissions
    from app.core.config import get_settings
    from app.rag import metering
    return ((get_settings().customer_case_answers or "off").strip().lower() == "on"
            and permissions.general_style(metering.account_type()))     # a General User or a Banking Partner


def find_for_case(loan_type: str, city: str, lenders: Optional[List[str]] = None,
                  exclude: Optional[List[str]] = None, top: int = TOP) -> Match:
    """find() for a customer-case answer. A partner gets the bankers as before; a General User (with
    CUSTOMER_CASE_ANSWERS=on) gets the same ranking with every RM name, number, email, branch and note removed
    (lenders only, one row each). Every other customer request still gets the hidden match."""
    if not customer_lenders_on():         # exactly the call the case answer made before (a partner's bankers)
        args = [loan_type, city, lenders, exclude] + ([top] if top != TOP else [])
        while len(args) > 2 and args[-1] is None:
            args.pop()
        return find(*args)
    return without_contacts(_search(loan_type, city, lenders, exclude, top))


def without_contacts(m: Match) -> Match:
    """The match with lenders only: one row per lender in the ranked order, no RM name, phone, email, designation,
    branch or note, nothing left to page through."""
    seen, rows = set(), []
    for b in m.top:
        if b.lender not in seen:
            seen.add(b.lender)
            rows.append(replace(b, name="", phone="", email="", designation="", branch="", notes=[], ref=""))
    also = [l for l in dict.fromkeys([*(b.lender for b in m.rest), *m.also]) if l not in seen]
    return replace(m, top=rows, rest=[], also=also, contacts_hidden=True, conflicts=0, duplicates=0)


LENDERS_SHOWN = 5                    # as many as a partner's banker table (profile.TOP_SHOWN); the rest go to "Also check"


def lenders_table(m: Match) -> str:
    """A General User's lender table: the ranked lenders, contacted through the 9paisa team."""
    if not m.top:
        return NOT_FOUND
    out = ["| # | Lender | Contact |", "|---|---|---|"]
    out += [f"| {i} | {b.lender} | Through the 9paisa team |" for i, b in enumerate(m.top[:LENDERS_SHOWN], 1)]
    return "\n".join(out)


def _search(loan_type: str, city: str, lenders: Optional[List[str]] = None, exclude: Optional[List[str]] = None,
            top: int = TOP) -> Match:
    from app.rag import business_intake
    tries = business_intake.rm_products(loan_type)
    if tries:
        first = None
        for product in tries:
            m = _find(product, city, lenders, exclude, top)
            m.loan_type, m.listed_as = loan_type, product
            if any(b.match == "Strong" for b in m.top):
                return m
            first = first or m
        return first
    return _find(loan_type, city, lenders, exclude, top)


def _find(loan_type: str, city: str, lenders: Optional[List[str]] = None, exclude: Optional[List[str]] = None,
          top: int = TOP) -> Match:
    from app.services import banker_directory
    from app.services.knowledge_base import _db
    res = Match(loan_type=loan_type, city=city, lenders_filter=list(lenders or []), excluded=list(exclude or []),
                products=[loan_type])
    if not city:
        return res
    try:
        with closing(_db()) as db:
            if banker_directory.ready(db):
                recs = banker_directory.records(db, city, loan_type, lenders)
                res.source, res.rows_read = "directory", len(recs)
                return rank_records(res, [_from_directory(r) for r in recs], top)
    except sqlite3.Error as e:
        log.exception("Banker directory unreadable; reading the row index")
        res.error = f"banker directory: {type(e).__name__}"
    return _find_in_rows(res, loan_type, city)


def _from_directory(r: dict) -> "Banker":
    periods = frozenset(int(p) for p in str(r["periods"]).split(",") if p and p != "0")
    return Banker(lender=r["lender"], name=r["name"], phone=r["phone"], match="Strong" if r["product"] else "Good",
                  path=r["source_path"], title=r["source_title"], recency=r["last_seen"], priority=r["priority"],
                  email=r["email"], branch=r["branch"], designation=r["designation"], loan_type=r["raw_product"],
                  periods=periods or frozenset({r["last_seen"]}), occurrences=r["occurrences"])


def _find_in_rows(res: Match, loan_type: str, city: str) -> Match:
    from app.rag import lookup
    from app.services import kb_versions
    from app.services.knowledge_base import _db
    aliases = entities.product_aliases(loan_type) if loan_type else []
    try:
        active = kb_versions.active_versions()
    except Exception:
        active = None
    try:
        authority = kb_versions.authority_map()
    except Exception:
        authority = {}
    try:
        with closing(_db()) as db:
            product = lookup._any(aliases) if aliases else ""
            rows = _rows(db, f"{lookup._phrase(city)} AND {product}" if product else lookup._phrase(city), active)
            if product and not rows:                   # no row names the product: the city's unlabelled RMs
                rows = _rows(db, lookup._phrase(city), active)
            metas = {p: json.loads(m) for p, m in db.execute("SELECT path, meta FROM kb_row_files")}
    except sqlite3.Error as e:
        log.exception("Banker rows unreadable")
        res.error = f"RM lists: {type(e).__name__}"
        return res
    res.error = ""                                  # the row index answered after the directory failed
    return rank(res, rows, metas, authority)


def rank(res: Match, rows: List[Tuple[str, str]], metas: Dict[str, dict], authority: Dict[str, dict]) -> Match:
    """Filter, parse, de-duplicate and rank (path, row text) pairs into res (steps 1-4 of the module docstring)."""
    city_n = _norm(res.city)
    aliases = entities.product_aliases(res.loan_type) if res.loan_type else []
    alias_n = [_norm(a) for a in aliases if len(_norm(a)) > 2] or ([_norm(res.loan_type)] if res.loan_type else [])
    res.rows_read = len(rows)

    records: List[Banker] = []
    for path, text in rows:
        f = _fields(text)
        if not (f.get("lender") and f.get("name") and f.get("phone")):
            continue
        if city_n not in _norm(f.get("city") or ""):
            continue
        lt = _norm(f.get("loan_type") or "")
        if lt and alias_n and not any(a in lt for a in alias_n):
            continue                                            # another product's RM
        meta = metas.get(path, {})
        auth = authority.get(path, {})
        b = Banker(lender=f["lender"], name=f["name"], phone=f["phone"], match="Strong" if lt else "Good",
                   path=path, title=meta.get("title") or path, recency=_recency(path, meta.get("title", ""), auth.get("effective_from")),
                   priority=int(auth.get("priority") or 0), email=f.get("email", ""), branch=f.get("branch", ""),
                   designation=f.get("designation", ""), loan_type=f.get("loan_type", ""))
        records.append(b)
    return rank_records(res, records)


def rank_records(res: Match, records: List[Banker], top: int = TOP) -> Match:
    """De-duplicate (one record per lender + banker in this city: the most recent list's) and rank (steps 3-4)."""
    if res.lenders_filter or res.excluded:
        from app.services.banker_directory import canonical_lender, key
        keep = {key(n) for n in res.lenders_filter}
        drop = {key(canonical_lender(n)[0]) for n in res.excluded} | {key(n) for n in res.excluded}
        records = [b for b in records if (not keep or key(canonical_lender(b.lender)[0]) in keep)
                   and key(canonical_lender(b.lender)[0]) not in drop and key(b.lender) not in drop]
    best: Dict[Tuple[str, str], List[Banker]] = {}           # (lender, banker) -> records, best first
    for b in records:
        best.setdefault((_norm(b.lender), _norm(b.name)), []).append(b)
    chosen: List[Banker] = []
    for recs in best.values():
        recs.sort(key=lambda b: (b.match != "Strong", -b.recency, -b.priority, b.path))
        first = recs[0]
        first.lists = len(set().union(*(r.periods or {r.recency} for r in recs)))    # undated lists count once
        same_phone = [r for r in recs if _digits(r.phone) == _digits(first.phone)]
        res.duplicates += sum(r.occurrences for r in same_phone) - 1
        rival = [r for r in recs if _digits(r.phone) != _digits(first.phone)
                 and (r.recency, r.priority) == (first.recency, first.priority)]
        if rival:
            res.conflicts += 1
            first.notes.append(f"verify: also listed as {rival[0].phone}")
        if note := _phone_note(first.phone):
            first.notes.append(note)
        chosen.append(first)

    presence: Dict[str, int] = {}
    for b in chosen:
        presence[_norm(b.lender)] = presence.get(_norm(b.lender), 0) + 1
    for b in chosen:
        b.presence = presence[_norm(b.lender)]
    chosen.sort(key=lambda b: (b.match != "Strong", -b.recency, -b.lists, -b.presence, -b.priority,
                               _norm(b.lender), _norm(b.name)))
    seen, firsts, seconds = set(), [], []
    for b in chosen:                                           # one banker per lender first
        (seconds if _norm(b.lender) in seen else firsts).append(b)
        seen.add(_norm(b.lender))
    ranked = firsts + seconds
    res.total = len(ranked)
    res.top, res.rest = ranked[:top], ranked[top:]
    shown = {_norm(b.lender) for b in res.top}
    res.also = list(dict.fromkeys(b.lender for b in ranked[top:] if _norm(b.lender) not in shown))[:ALSO_CHECK]
    return res


def combine(matches: List[Match]) -> Match:
    """One match for a question naming several loan types: each type's bankers in turn (a banker listed under no
    loan type, so matched for every type, once)."""
    if len(matches) == 1:
        return matches[0]
    first = matches[0]
    res = Match(loan_type=", ".join(m.loan_type for m in matches if m.loan_type), city=first.city,
                lenders_filter=first.lenders_filter, excluded=first.excluded, source=first.source,
                products=[p for m in matches for p in m.products])
    key = lambda b: (_norm(b.lender), _norm(b.name), _digits(b.phone))
    seen = set()
    for m in matches:
        for b in m.top:
            if key(b) not in seen:
                seen.add(key(b))
                res.top.append(b)
        res.also += [x for x in m.also if x not in res.also]
        res.rows_read += m.rows_read
        res.duplicates += m.duplicates
        res.conflicts += m.conflicts
        res.total += m.total
    for m in matches:                                          # then each type's further bankers, in turn
        for b in m.rest:
            if key(b) not in seen:
                seen.add(key(b))
                res.rest.append(b)
    return res


def more_page(products: List[str], city: str, lenders: Optional[List[str]] = None,
              exclude: Optional[List[str]] = None, offset: int = 0, limit: int = PAGE) -> dict:
    """"Show more bankers": the same search as the answer (Match.more()), ranked again, and the bankers after the
    ones the answer showed, from offset. No model call. A knowledge-base sync since the answer can change the
    ranking; the page is always the current one."""
    found = [find(p, city, lenders or None, exclude or None) for p in (products or [""])]
    errors = [m.error for m in found if m.error]
    found = [m for m in found if m.top]
    if not found:
        return {"rows": [], "next": None, "remaining": 0, "error": "; ".join(errors)}
    m = combine(found)
    page = m.rest[offset:offset + limit]
    end = offset + len(page)
    return {"rows": [b.public() for b in page], "next": end if end < len(m.rest) else None,
            "remaining": len(m.rest), "error": m.error}


def answer(match: Match, pending: bool = False) -> str:
    """The reply to a question asking only for bankers ("Bajaj home loan RM in Pune"), written by the app from its
    own ranking: no answer-writing model call, so every name and number is exactly as listed. Call number() first:
    each banker cites its list [S#] (admins open it; partners never see it). The "Bankers" heading and the "Also
    check:" line are what followup.read_lenders reads back for "other than above". pending: a list is not yet
    approved by an admin."""
    if match.hidden or match.contacts_hidden:
        return HIDDEN
    cell = lambda s: str(s or "").replace("|", "/").replace("\n", " ").strip()
    what = f"{match.loan_type} bankers".capitalize() if match.loan_type else "Bankers"
    at = f" at {', '.join(match.lenders_filter)}" if match.lenders_filter else ""
    n, total = len(match.top), max(match.total, len(match.top) + len(match.rest))
    lines = [f"**{what}{at} in {match.city}**", ""]
    if match.listed_as and match.listed_as != match.loan_type:
        strong = any(b.match == "Strong" for b in match.top)
        lines += [f"The RM lists have no separate {match.loan_type} column: "
                  + (f"these are the bankers listed for **{match.listed_as}**, the closest loan type in the lists."
                     if strong else "these bankers are listed without a loan type."), ""]
    if match.order:
        lines.append(f"{n} matched banker{'' if n == 1 else 's'}: {match.order}"
                     + (" Select **Show more bankers** below for the rest." if match.rest else ""))
    elif total > n:
        lines.append(f"The best {n} of {total} matched bankers: newest RM lists first, one banker per lender before a "
                     "second." + (" Select **Show more bankers** below for the rest." if match.rest else ""))
    else:
        lines.append(f"{n} matched banker{'' if n == 1 else 's'}, newest RM lists first.")
    email = any(b.email for b in match.top)
    lines += ["", "### Bankers", "",
              "| # | Lender | Banker / RM | Phone | " + ("Email | " if email else "") + "Type of loan | Note |",
              "|---|---|---|---|" + ("---|" if email else "") + "---|---|"]
    for i, b in enumerate(match.top, 1):
        name = f"{b.name} ({b.designation})" if b.designation else b.name
        note = "; ".join(([f"Branch: {b.branch}"] if b.branch else []) + b.notes)
        lines.append(f"| {i} | {cell(b.lender)} | {cell(name)} {b.ref}".rstrip() + f" | {cell(b.phone)} | "
                     + (f"{cell(b.email)} | " if email else "") + f"{cell(b.loan_type) or 'Not stated'} | {cell(note)} |")
    if match.also:
        lines += ["", f"**Also check:** {', '.join(match.also)}"]
    lines += ["", ("These come from RM lists still pending admin approval. " if pending else "")
              + "Numbers are as listed in the RM lists; confirm with the banker before sharing them with a customer."]
    return "\n".join(lines)


def number(match: Match, refs: List[dict]) -> None:
    """Give each chosen banker the [S#] of its source list's passage."""
    by_source = {r.get("source"): r.get("ref") for r in refs if r.get("ref")}
    for b in match.top:
        b.ref = f"[{by_source[b.path]}]" if by_source.get(b.path) else ""


# ------------------------------------------------------------------ no city: where the lender has bankers
CITIES_SHOWN = 12                 # cities in the summary table
CITY_CHIPS = 4                    # cities offered as one-tap replies
MORE_CITIES_NAMED = 30            # further cities named in one line; beyond this only counted


@dataclass
class CitySummary:
    """"L&T personal loan RM" without a city: how many bankers the RM lists hold per city, and the question which
    city. Names and numbers are only shown once the city is known (the lists hold hundreds per lender)."""
    question: str
    counts: dict

    @property
    def cities(self) -> List[str]:
        return [c for c, _ in self.counts["cities"]]

    def text(self) -> str:
        c = self.counts
        what = f"{c['lender']} {c['product']}".strip()
        if not c["cities"]:
            other = ", ".join(f"{p} ({n})" for p, n in c["other_products"].items())
            return (f"The RM lists have no {what} RM. They list {c['lender']} RMs for: {other}.\n\n"
                    "Ask for one of these loan types with the city to see the RMs.")
        n_cities = len(c["cities"])
        rows = "\n".join(f"| {city} | {n} |" for city, n in c["cities"][:CITIES_SHOWN])
        rest = [city for city, _ in c["cities"][CITIES_SHOWN:]]
        more = ""
        if rest:
            more = (f"\n\nAlso listed: {', '.join(sorted(rest))}." if len(rest) <= MORE_CITIES_NAMED
                    else f"\n\nAnd {len(rest)} more cities.")
        general = ""
        if c["general"][0]:
            general = (f"\n\nAnother {c['general'][0]} {c['lender']} RM(s) in {c['general'][1]} cities are in lists "
                       "that name no loan type.")
        lists = f"{c['lists']} RM list{'' if c['lists'] == 1 else 's'}"
        return (f"The RM lists have **{c['bankers']} {what} RM{'' if c['bankers'] == 1 else 's'}** for "
                f"**{n_cities} cit{'y' if n_cities == 1 else 'ies'}** (one RM can cover several cities). "
                f"**Which city do you need?** I'll list the RMs there.\n\n"
                f"| City | RMs |\n|---|---:|\n{rows}{more}{general}\n\n"
                f"From {lists} in the knowledge base (newest: {c['newest']}).")

    def chips(self) -> List[dict]:
        from app.rag import states
        asked = self.question.rstrip(" ?.")
        if not self.cities:
            return []
        return ([states.action(city, f"{asked} in {city}") for city in self.cities[:CITY_CHIPS]]
                + [states.action("Other city", f"{asked} in ", send=False)])

    def trace(self) -> dict:
        return {**self.counts, "cities": self.counts["cities"][:CITIES_SHOWN], "city_count": len(self.counts["cities"])}


def city_summary(question: str, lender: str, loan_type: str = "") -> Optional[CitySummary]:
    """The summary for one lender (and loan type), or None when the directory is not built or the lender has no
    banker in it (the normal search then answers)."""
    from app.services import banker_directory
    from app.services.knowledge_base import _db
    with closing(_db()) as db:
        if not banker_directory.ready(db):
            return None
        counts = banker_directory.city_counts(db, lender, loan_type)
    if not counts["cities"] and not counts["other_products"]:
        return None
    return CitySummary(question=question, counts=counts)
