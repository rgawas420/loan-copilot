"""Report patterns: the approved blueprints a New Chat customer-case report follows (REPORT_PATTERNS_PROMPT.md).

Two kinds, as YAML files in app/report_patterns/:
  product   one per loan family: the section plan, the calculations to show, the lender table, document categories,
            the points that decide a case, cautions, at most two abstracted exemplars
  module    one per issue (balance transfer, adverse credit, card utilisation, income mismatch, property legal,
            co-borrower income, related-party income, retired borrower): added to any product's report when the
            case shows the issue, as one short "why it matters" block

A blueprint holds presentation and reasoning only. Its text may not hold a figure (no ₹ amount, no percentage, no
lakh / crore), a lender's name, or anything from the deny list of the example cases; figures come from the formula
code and lenders from the rules engine (checked by tests/test_report_blueprints.py).

Approval works like KB import approval, per version. sync() copies each file into the store as a numbered version
(a changed file needs a higher version number). An admin approves a version; in_force() returns only the approved
version's stored copy, so editing a file changes nothing until the new version is approved. Every action is logged.
"""
import hashlib
import json
import re
from pathlib import Path
from typing import Dict, List, Literal, Optional, Union

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from app.core.config import BASE_DIR
from app.rag.questionnaire import LOAN_TYPES
from app.services import db
from app.services import report_cases as rc
from app.services.report_patterns_build import MODULES, SECTIONS

FOLDER = BASE_DIR / "app" / "report_patterns"
PRODUCT, MODULE = "product", "module"
DRAFT, APPROVED, RETIRED = "draft", "approved", "retired"
MAX_REPORT_TOKENS = 1500              # decision 6: up to about 1,500 tokens, 2,000 with two or more modules
MAX_REPORT_TOKENS_MODULES = 2000
EXEMPLAR_WORDS = 250

# Calculations a blueprint may ask for: the formula catalogue's ids (app/rag/formulas.py), and the ones Stage 3 adds.
# The catalogue already has most of what the examples calculate (loan.required_income, loan.stress_emi / stress_foir,
# loan.bt_savings, loan.top_up, loan.tenure_by_age, loan.indicative, education.moratorium_interest, loan.lrd …).
# Stage 3 added the four that were missing (loan.foir_grid, loan.dscr_required_cash, loan.min_property_value,
# card.utilisation) to the catalogue; a calculation planned for a later version goes here until it is built.
PLANNED_CALCS: Dict[str, str] = {}
_LOAN_TYPES = set(LOAN_TYPES) | {"Car Loan"}
_FIGURE = re.compile(r"₹|\brs\.?\s?\d|\d\s*%|\d+(?:\.\d+)?\s*(?:lakh|lac|crore|cr)\b", re.I)
_CASE_RULE = re.compile(r"^[a-z_][a-z0-9_]*\s*(?:==|!=|>=|<=|>|<|in|present|absent)\s*.*$")

Str = Field(min_length=2, max_length=320)


def _calc_ids() -> set:
    from app.rag.formulas import FORMULAS
    return set(FORMULAS) | set(PLANNED_CALCS)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Calc(_Strict):
    id: str
    show: str = Field(min_length=2, max_length=220)              # what the report shows from it
    when: str = Field(default="", max_length=180)                # when it applies (empty: always)

    @field_validator("id")
    @classmethod
    def known(cls, v):
        if v not in _calc_ids():
            raise ValueError(f"unknown calculation {v!r}: use a formula id or one of PLANNED_CALCS")
        return v


class Section(_Strict):
    id: Literal[SECTIONS]
    blocks: List[str] = Field(min_length=1, max_length=8)

    @field_validator("blocks")
    @classmethod
    def short(cls, v):
        for b in v:
            if not 2 <= len(b) <= 320:
                raise ValueError("a block is 2-320 characters")
        return v


class DocCategory(_Strict):
    category: str = Field(min_length=2, max_length=60)
    items: List[str] = Field(min_length=1, max_length=10)


class Exemplar(_Strict):
    section: Literal[SECTIONS]
    text: str = Field(min_length=20, max_length=2200)

    @field_validator("text")
    @classmethod
    def words(cls, v):
        if len(v.split()) > EXEMPLAR_WORDS:
            raise ValueError(f"an exemplar is at most {EXEMPLAR_WORDS} words")
        return v


class Tat(_Strict):
    low: int = Field(ge=1, le=180)
    high: int = Field(ge=1, le=180)
    unit: Literal["working days", "weeks"]
    note: str = Field(default="planning estimate after a complete file, not a lender SLA", max_length=160)

    @model_validator(mode="after")
    def ordered(self):
        if self.low > self.high:
            raise ValueError("tat low is above high")
        return self


class _Base(_Strict):
    id: str
    version: int = Field(ge=1)
    title: str = Field(min_length=3, max_length=80)
    source_cases: List[int] = Field(min_length=1)
    calculations: List[Calc] = Field(default_factory=list)

    @field_validator("source_cases")
    @classmethod
    def build_only(cls, v):
        bad = [n for n in v if rc.split_of(n) != rc.BUILD]
        if bad:
            raise ValueError(f"source cases must be from the build split, not held-out or left-out: {bad}")
        return v


class Product(_Base):
    kind: Literal["product"]
    loan_types: List[str] = Field(min_length=1)
    profiles: List[str] = Field(default_factory=list)
    target_tokens: int = Field(ge=600, le=MAX_REPORT_TOKENS)
    opening: List[str] = Field(min_length=1, max_length=6)
    sections: List[Section] = Field(min_length=4)
    lender_table_columns: List[str] = Field(min_length=3, max_length=6)
    placement_notes: List[str] = Field(default_factory=list, max_length=8)
    decisive_points: List[str] = Field(min_length=1, max_length=12)
    red_flags: List[str] = Field(default_factory=list, max_length=12)
    cautions: List[str] = Field(default_factory=list, max_length=8)
    document_categories: List[DocCategory] = Field(min_length=2, max_length=10)
    exemplars: List[Exemplar] = Field(default_factory=list, max_length=2)
    tat: Optional[Tat] = None

    @field_validator("id")
    @classmethod
    def family(cls, v):
        if v not in rc.FAMILIES:
            raise ValueError(f"a product blueprint id is a loan family: {sorted(rc.FAMILIES)}")
        return v

    @field_validator("loan_types")
    @classmethod
    def types(cls, v):
        bad = [t for t in v if t not in _LOAN_TYPES]
        if bad:
            raise ValueError(f"unknown loan types {bad}")
        return v

    @field_validator("sections")
    @classmethod
    def order(cls, v):
        ids = [s.id for s in v]
        if len(set(ids)) != len(ids) or ids != sorted(ids, key=SECTIONS.index):
            raise ValueError(f"sections once each, in this order: {SECTIONS}")
        for must in ("case_summary", "eligibility_calculation", "suitable_lenders", "bankers", "sources"):
            if must not in ids:
                raise ValueError(f"the approved layout keeps the {must} section")
        return v


class Module(_Base):
    kind: Literal["module"]
    applies_to: List[str] = Field(min_length=1)                 # loan families, or ["all"]
    triggers: List[str] = Field(min_length=1, max_length=12)    # regex on the case as typed / answered
    case_rules: List[str] = Field(default_factory=list, max_length=12)   # "bounces_6m > 0", "card_limit present"
    heading: str = Field(min_length=3, max_length=70)           # the block's title in "What decides this case"
    why_it_matters: List[str] = Field(min_length=1, max_length=5)
    lender_checks: List[str] = Field(min_length=1, max_length=8)
    evidence: List[str] = Field(min_length=1, max_length=10)
    effect: List[str] = Field(min_length=1, max_length=5)       # on the amount, the structure or the lender choice
    structuring_options: List[str] = Field(default_factory=list, max_length=6)
    documents: List[str] = Field(default_factory=list, max_length=10)
    exemplar: Optional[Exemplar] = None

    @field_validator("id")
    @classmethod
    def module(cls, v):
        if v not in MODULES:
            raise ValueError(f"a module id is one of {sorted(MODULES)}")
        return v

    @field_validator("applies_to")
    @classmethod
    def families(cls, v):
        bad = [f for f in v if f != "all" and f not in rc.FAMILIES]
        if bad:
            raise ValueError(f"unknown families {bad}")
        return v

    @field_validator("triggers")
    @classmethod
    def compiles(cls, v):
        for t in v:
            re.compile(t)
        return v

    @field_validator("case_rules")
    @classmethod
    def rules(cls, v):
        bad = [r for r in v if not _CASE_RULE.match(r)]
        if bad:
            raise ValueError(f"case rules are 'key op value': {bad}")
        return v


def strings(spec: dict) -> List[str]:
    """Every text in a blueprint (for the figure, lender and leak checks)."""
    out = []

    def walk(x):
        if isinstance(x, str):
            out.append(x)
        elif isinstance(x, dict):
            for k, v in x.items():
                if k not in ("id", "kind", "triggers", "case_rules", "loan_types", "applies_to", "section"):
                    walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(spec)
    return out


def figures(spec: dict) -> List[str]:
    """Figures written into a blueprint's text (there must be none)."""
    return [s for s in strings(spec) if _FIGURE.search(s)]


def parse(spec: dict):
    """The validated blueprint; raises ValueError with every problem."""
    try:
        model = (Product if spec.get("kind") == PRODUCT else Module).model_validate(spec)
    except ValidationError as e:
        raise ValueError("; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors())) from None
    bad = figures(spec)
    if bad:
        raise ValueError(f"figures belong to the formula code, not a blueprint: {bad[:3]}")
    return model


def load_files(folder: Path = FOLDER) -> Dict[str, dict]:
    """The blueprint files, validated, by id."""
    out = {}
    for p in sorted(folder.glob("*.yaml")):
        spec = yaml.safe_load(p.read_text(encoding="utf-8"))
        parse(spec)
        if spec["id"] in out:
            raise ValueError(f"two files have id {spec['id']}")
        out[spec["id"]] = spec
    return out


def digest(spec: dict) -> str:
    return hashlib.sha256(json.dumps(spec, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def planned_calcs(specs: Dict[str, dict]) -> List[str]:
    """Stage 3's work list: the planned calculations some blueprint asks for."""
    used = {c["id"] for s in specs.values() for c in s.get("calculations", [])}
    return sorted(used & set(PLANNED_CALCS))


# ------------------------------------------------------------------ the store (approval per version)
_ready = False


def init_db():
    global _ready
    with db.read() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS report_pattern_versions(id TEXT NOT NULL, version INTEGER NOT NULL,
            kind TEXT NOT NULL, digest TEXT NOT NULL, spec TEXT NOT NULL, state TEXT NOT NULL, created TEXT NOT NULL,
            approved_by TEXT, approved_at TEXT, PRIMARY KEY (id, version));
        CREATE TABLE IF NOT EXISTS report_pattern_events(seq INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL,
            id TEXT NOT NULL, version INTEGER, action TEXT NOT NULL, by TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '');
        """)
        if "last_used" not in {r["name"] for r in c.execute("PRAGMA table_info(report_pattern_versions)")}:
            c.execute("ALTER TABLE report_pattern_versions ADD COLUMN last_used TEXT")      # Stage 6
    _ready = True


def _ensure():
    if not _ready:
        init_db()


def _event(c, bid: str, version: Optional[int], action: str, by: str, detail: str = ""):
    c.execute("INSERT INTO report_pattern_events(at, id, version, action, by, detail) VALUES (?,?,?,?,?,?)",
              (db.iso(db.now()), bid, version, action, by, detail[:500]))


def sync(by: str = "system", folder: Path = FOLDER) -> List[dict]:
    """Copy new blueprint file versions into the store as drafts. A file whose version is already stored with other
    content is refused: change the version number. Returns what was added."""
    _ensure()
    added = []
    specs = load_files(folder)
    with db.transaction() as c:
        for bid, spec in specs.items():
            d = digest(spec)
            row = c.execute("SELECT digest FROM report_pattern_versions WHERE id=? AND version=?",
                            (bid, spec["version"])).fetchone()
            if row:
                if row["digest"] != d:
                    raise ValueError(f"{bid} version {spec['version']} was changed after it was stored: "
                                     "raise its version number")
                continue
            top = c.execute("SELECT MAX(version) v FROM report_pattern_versions WHERE id=?", (bid,)).fetchone()["v"]
            if top is not None and spec["version"] < top:
                raise ValueError(f"{bid} version {spec['version']} is older than the stored version {top}")
            c.execute("INSERT INTO report_pattern_versions(id, version, kind, digest, spec, state, created) "
                      "VALUES (?,?,?,?,?,?,?)", (bid, spec["version"], spec["kind"], d,
                                                 json.dumps(spec, ensure_ascii=False), DRAFT, db.iso(db.now())))
            _event(c, bid, spec["version"], "stored", by, d)
            added.append({"id": bid, "version": spec["version"], "digest": d})
    return added


def approve(bid: str, version: int, by: str) -> dict:
    """An admin approves one stored version; the version approved before it is retired."""
    _ensure()
    if not by or by == "system":
        raise ValueError("an admin approves a blueprint")
    with db.transaction() as c:
        row = c.execute("SELECT * FROM report_pattern_versions WHERE id=? AND version=?", (bid, version)).fetchone()
        if row is None:
            raise KeyError(f"{bid} version {version} is not stored")
        parse(json.loads(row["spec"]))                                  # still valid under today's rules
        c.execute("UPDATE report_pattern_versions SET state=? WHERE id=? AND state=?", (RETIRED, bid, APPROVED))
        c.execute("UPDATE report_pattern_versions SET state=?, approved_by=?, approved_at=? WHERE id=? AND version=?",
                  (APPROVED, by, db.iso(db.now()), bid, version))
        _event(c, bid, version, "approved", by)
    return status(bid)


def withdraw(bid: str, by: str) -> dict:
    """Take a blueprint out of use (its approved version is retired); answers fall back to today's layout."""
    _ensure()
    with db.transaction() as c:
        c.execute("UPDATE report_pattern_versions SET state=? WHERE id=? AND state=?", (RETIRED, bid, APPROVED))
        _event(c, bid, None, "withdrawn", by)
    return status(bid)


def in_force(bid: str) -> Optional[dict]:
    """The approved version's stored copy (with its version and digest), or None: nothing unapproved is ever used."""
    _ensure()
    with db.read() as c:
        row = c.execute("SELECT spec, version, digest FROM report_pattern_versions WHERE id=? AND state=?",
                        (bid, APPROVED)).fetchone()
    if row is None:
        return None
    spec = json.loads(row["spec"])
    spec["_version"], spec["_digest"] = row["version"], row["digest"]
    return spec


def rollback(bid: str, version: int, by: str) -> dict:
    """Put an earlier stored version back in force (the one in force now is retired). Same checks as approve."""
    _ensure()
    with db.read() as c:
        cur = c.execute("SELECT version FROM report_pattern_versions WHERE id=? AND state=?", (bid, APPROVED)).fetchone()
    if cur is not None and cur["version"] == version:
        raise ValueError(f"{bid} version {version} is already in force")
    out = approve(bid, version, by)
    with db.transaction() as c:
        _event(c, bid, version, "rolled back", by, f"from version {cur['version']}" if cur else "from none in force")
    return out


def mark_used(bid: str, version: Optional[int]):
    """An answer used this version today (the admin list shows the last date). One write per answer."""
    if version is None:
        return
    _ensure()
    with db.transaction() as c:
        c.execute("UPDATE report_pattern_versions SET last_used=? WHERE id=? AND version=?",
                  (db.iso(db.now()), bid, version))


def stored(bid: str, version: int) -> Optional[dict]:
    """One stored version's copy (any state), with its version and digest; None when not stored."""
    _ensure()
    with db.read() as c:
        row = c.execute("SELECT spec, version, digest FROM report_pattern_versions WHERE id=? AND version=?",
                        (bid, version)).fetchone()
    if row is None:
        return None
    spec = json.loads(row["spec"])
    spec["_version"], spec["_digest"] = row["version"], row["digest"]
    return spec


def listing(folder: Path = FOLDER) -> dict:
    """Every blueprint, for the admin list: its file, the version in force, the newest stored version, the source
    case count and the last time an answer used it. A file whose version is not stored yet says so (sync). A file
    that does not validate is reported in file_error (the stored versions are still listed)."""
    _ensure()
    try:
        files = load_files(folder)
        error = ""
    except ValueError as e:
        files, error = {}, str(e)
    rows = status()
    by: Dict[str, List[dict]] = {}
    for r in rows:
        by.setdefault(r["id"], []).append(r)
    with db.read() as c:
        used = {(r["id"], r["version"]): r["last_used"]
                for r in c.execute("SELECT id, version, last_used FROM report_pattern_versions")}
    out = []
    for bid in sorted(set(files) | set(by)):
        spec = files.get(bid) or {}
        versions = by.get(bid, [])
        live = next((v for v in versions if v["state"] == APPROVED), None)
        newest = max((v["version"] for v in versions), default=None)
        last = max((u for (i, _), u in used.items() if i == bid and u), default=None)
        out.append({"id": bid, "kind": spec.get("kind") or (versions[0]["kind"] if versions else ""),
                    "title": spec.get("title", bid), "family": bid if spec.get("kind") == PRODUCT else "",
                    "loan_types": spec.get("loan_types", []), "applies_to": spec.get("applies_to", []),
                    "file_version": spec.get("version"), "newest_stored": newest,
                    "in_force": live["version"] if live else None,
                    "approved_by": live["approved_by"] if live else None,
                    "approved_at": live["approved_at"] if live else None,
                    "state": APPROVED if live else (DRAFT if versions else "not stored"),
                    "unsynced": bool(spec) and spec.get("version") != newest,
                    "source_cases": len(spec.get("source_cases", [])), "last_used": last,
                    "versions": [{**v, "last_used": used.get((bid, v["version"]))} for v in versions]})
    return {"blueprints": out, "file_error": error}


def status(bid: Optional[str] = None) -> Union[List[dict], dict]:
    """Every stored version (or one blueprint's), with its state and approval."""
    _ensure()
    with db.read() as c:
        rows = c.execute("SELECT id, version, kind, digest, state, created, approved_by, approved_at "
                         "FROM report_pattern_versions" + (" WHERE id=?" if bid else "") + " ORDER BY id, version",
                         (bid,) if bid else ()).fetchall()
    out = [dict(r) for r in rows]
    return {"id": bid, "versions": out} if bid else out


def history(bid: str) -> List[dict]:
    _ensure()
    with db.read() as c:
        return [dict(r) for r in c.execute("SELECT * FROM report_pattern_events WHERE id=? ORDER BY seq", (bid,))]
