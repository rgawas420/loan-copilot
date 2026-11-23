"""The assumptions a customer-case report uses when the matched lender's rule does not give a value
(REPORT_PATTERNS_PROMPT.md Stage 3; owner's decision 2 of REPORT_PATTERNS_AUDIT.md).

One table, editable by admins: the FOIR limits and LTVs to show as a grid, the DSCR floor, the illustrative rate
and the default tenure, per loan family (with a "default" row every family falls back to). resolve() always prefers
the lender's own value; anything from this table is labelled an assumption in the report, and a value nobody has
saved yet says so ("default, not confirmed by an admin").

Nothing here is a lender's policy and nothing here decides eligibility: the rules engine does that. These values only
set the illustrations the report shows beside it."""
import json
from typing import Dict, List, Optional, Tuple

from app.services import db
from app.services import report_cases as rc

DEFAULT = "default"
FAMILIES = (DEFAULT,) + tuple(rc.FAMILIES)

# key -> (kind, low, high, max items for a list, what it is)
KEYS = {
    "foir_limits": ("list", 0.05, 1.0, 5, "FOIR limits shown as a grid (fractions)"),
    "ltv_grid": ("list", 0.05, 1.0, 5, "LTVs shown as a grid (fractions)"),
    "dscr_floor": ("number", 1.0, 3.0, 0, "DSCR floor"),
    "rate_pct": ("number", 0.0, 36.0, 0, "illustrative interest rate, % a year"),
    "tenure_years": ("number", 0.25, 30.0, 0, "tenure used when the partner gives none, years"),
}

# Set in Stage 3 for the owner to confirm (shown as "default, not confirmed by an admin" until an admin saves them).
DEFAULTS: Dict[str, Dict[str, object]] = {
    DEFAULT: {"foir_limits": [0.5, 0.6, 0.7], "ltv_grid": [0.6, 0.65, 0.7], "dscr_floor": 1.25, "rate_pct": 12.0,
              "tenure_years": 5},
    "home_loan": {"ltv_grid": [0.75, 0.8, 0.9], "rate_pct": 8.75, "tenure_years": 20},
    "lap": {"ltv_grid": [0.5, 0.6, 0.65], "rate_pct": 10.5, "tenure_years": 15},
    "business_loan": {"rate_pct": 16.0, "tenure_years": 5},
    "personal_loan": {"foir_limits": [0.5, 0.55, 0.6, 0.65], "rate_pct": 12.0, "tenure_years": 5},
    "vehicle": {"ltv_grid": [0.75, 0.8, 0.85], "rate_pct": 10.0, "tenure_years": 5},
    "education_domestic": {"foir_limits": [0.4, 0.5, 0.6], "rate_pct": 10.5, "tenure_years": 10},
    "education_abroad": {"foir_limits": [0.4, 0.5, 0.6], "rate_pct": 11.0, "tenure_years": 10},
    "working_capital": {"rate_pct": 11.0, "tenure_years": 1},
}

LENDER, ADMIN, BUILT_IN = "lender rule", "assumption (admin table)", "assumption (default, not confirmed by an admin)"

_ready = False


def init_db():
    global _ready
    with db.read() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS report_assumptions(family TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL,
            updated_by TEXT NOT NULL, updated_at TEXT NOT NULL, PRIMARY KEY (family, key));
        CREATE TABLE IF NOT EXISTS report_assumption_events(seq INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL,
            family TEXT NOT NULL, key TEXT NOT NULL, old TEXT, new TEXT, by TEXT NOT NULL);
        """)
    _ready = True


def _ensure():
    if not _ready:
        init_db()


def validate(key: str, value) -> object:
    """The value in its stored form; raises ValueError when it is not acceptable."""
    if key not in KEYS:
        raise ValueError(f"unknown assumption {key!r}: one of {sorted(KEYS)}")
    kind, low, high, most, what = KEYS[key]
    if kind == "list":
        if not isinstance(value, (list, tuple)) or not 1 <= len(value) <= most:
            raise ValueError(f"{what}: a list of 1 to {most} values")
        try:
            out = sorted({round(float(x), 4) for x in value})
        except (TypeError, ValueError):
            raise ValueError(f"{what}: numbers only") from None
        if not all(low <= x <= high for x in out):
            raise ValueError(f"{what}: each between {low} and {high}")
        return out
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{what}: a number")
    if not low <= float(value) <= high:
        raise ValueError(f"{what}: between {low} and {high}")
    return float(value)


def _stored() -> Dict[Tuple[str, str], dict]:
    _ensure()
    with db.read() as c:
        rows = c.execute("SELECT family, key, value, updated_by, updated_at FROM report_assumptions").fetchall()
    return {(r["family"], r["key"]): {"value": json.loads(r["value"]), "by": r["updated_by"], "at": r["updated_at"]}
            for r in rows}


def _lookup(family: str, key: str, stored: Dict[Tuple[str, str], dict]) -> dict:
    """The family's own value, else the default row's; stored (admin) before built-in."""
    for fam in (family, DEFAULT):
        if (fam, key) in stored:
            s = stored[(fam, key)]
            return {"value": s["value"], "source": ADMIN, "family": fam, "by": s["by"], "at": s["at"]}
        if key in DEFAULTS.get(fam, {}):
            return {"value": DEFAULTS[fam][key], "source": BUILT_IN, "family": fam, "by": None, "at": None}
    raise KeyError(key)


def table(family: str) -> Dict[str, dict]:
    """Every assumption for one family, with where each value comes from."""
    if family not in FAMILIES:
        raise ValueError(f"unknown family {family!r}")
    stored = _stored()
    return {k: _lookup(family, k, stored) for k in KEYS}


def resolve(family: str, key: str, lender_value=None) -> Tuple[object, str]:
    """The value a report uses and its label: the matched lender's own value when there is one, else this table."""
    if lender_value is not None:
        return lender_value, LENDER
    fam = family if family in FAMILIES else DEFAULT
    v = _lookup(fam, key, _stored())
    return v["value"], v["source"]


def save(family: str, key: str, value, by: str) -> dict:
    """An admin sets one value (for one family, or the default row)."""
    if family not in FAMILIES:
        raise ValueError(f"unknown family {family!r}")
    if not by or by == "system":
        raise ValueError("an admin sets an assumption")
    v = validate(key, value)
    _ensure()
    old = table(family)[key]
    with db.transaction() as c:
        c.execute("DELETE FROM report_assumptions WHERE family=? AND key=?", (family, key))
        c.execute("INSERT INTO report_assumptions(family, key, value, updated_by, updated_at) VALUES (?,?,?,?,?)",
                  (family, key, json.dumps(v), by, db.iso(db.now())))
        c.execute("INSERT INTO report_assumption_events(at, family, key, old, new, by) VALUES (?,?,?,?,?,?)",
                  (db.iso(db.now()), family, key, json.dumps(old["value"]), json.dumps(v), by))
    return table(family)[key]


def reset(family: str, key: str, by: str) -> dict:
    """Remove an admin's value: the family falls back to the default row or the built-in value."""
    _ensure()
    old = table(family)[key]
    with db.transaction() as c:
        c.execute("DELETE FROM report_assumptions WHERE family=? AND key=?", (family, key))
        c.execute("INSERT INTO report_assumption_events(at, family, key, old, new, by) VALUES (?,?,?,?,?,?)",
                  (db.iso(db.now()), family, key, json.dumps(old["value"]), None, by))
    return table(family)[key]


def history(family: Optional[str] = None) -> List[dict]:
    _ensure()
    with db.read() as c:
        q = "SELECT * FROM report_assumption_events" + (" WHERE family=?" if family else "") + " ORDER BY seq"
        return [dict(r) for r in c.execute(q, (family,) if family else ())]
