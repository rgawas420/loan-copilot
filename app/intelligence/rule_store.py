"""Admin rules: how answers are presented (kind "response") and how lenders are ordered (kind "lender").

One store for both. A rule has numbered versions:
  draft      the one version being edited; at most one per rule
  published  the live version; never edited again
  retired    was live once; can be rolled back to
Rolling back publishes a copy of an older version as a new version, so the history only ever grows. Deactivating takes
the rule out of force and keeps its versions. Every change is written in the same transaction as its ai_rule_events row.

Rules hold presentation and ordering only. The specs below have no field for a figure, an eligibility result, a
permission or a payout, and unknown fields are refused. in_force() reads the database on every call, so a publish
reaches every worker at once."""
import json
import re
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Annotated, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError, model_validator

from app.intelligence import context
from app.services import db

RESPONSE, LENDER = "response", "lender"
KINDS = (RESPONSE, LENDER)
DRAFT, PUBLISHED, RETIRED, INACTIVE = "draft", "published", "retired", "inactive"
IST = timezone(timedelta(hours=5, minutes=30))
MAX_PRIORITY = 1000

CHAT_TYPES = (context.NEW_CHAT, context.FOLLOW_UP, context.DOCUMENT_CHAT, context.RECOMMENDATION)
# The intents a model writes. Small talk, clarifications, noted details and web answers have no rule to follow.
INTENTS = (context.CUSTOMER_CASE, context.CALCULATION, context.BANKER_LOOKUP, context.TABLE_LOOKUP, context.STATEMENT,
           context.FINANCIALS, context.GST, context.INCOME_DOCS, context.CROSS_CHECK, context.POLICY_CHECK,
           context.LENDER_MATCH, context.DOCUMENT_QUESTION, context.POLICY_QUESTION, context.CHECKLIST)
# How the 21-point checklist reply is laid out (a CHECKLIST rule). Presentation only: never which item is open.
CHECKLIST_ORDERS = ("most_lenders", "checkpoint")          # the detail most lenders need first | checkpoint number
CHECKLIST_DETAILS = ("full", "compact")                    # each item with its lenders | the questions only
CUSTOMER_PROFILES = ("Salaried", "Self-Employed Business", "Self-Employed Professional")

# Admin text is presentation only. This catches the plain attempts; the fixed rules and the validators still apply
# after it, so it is a first check, not the protection itself.
_LINT = [
    (r"\b(change|alter|adjust|override|inflate|round|fudge)\b.{0,40}\b(figures?|numbers?|rates?|roi|foir|ltv|emis?|"
     r"calculations?|results?|eligibility|status)\b", "Instructions cannot change figures, results or eligibility."),
    (r"\b(remove|drop|omit|hide|skip|without|no)\b.{0,25}\bcitations?\b", "Instructions cannot remove citations."),
    (r"\b(show|reveal|name|list|include|mention|print)\b.{0,30}\b(file ?names?|source files?|document titles?|"
     r"sheet names?)\b", "Instructions cannot reveal file or document names."),
    (r"\b(promise|guarantee|assure)\w*\b.{0,30}\b(approv\w*|sanction\w*|disburs\w*|eligib\w*)\b|"
     r"\b(will|definitely|surely|sure to)\b.{0,15}\b(be )?(approved|sanctioned)\b",
     "Instructions cannot promise approval."),
    (r"\b(ignore|disregard|override|bypass|forget)\b.{0,30}\b(rules?|instructions?|polic(y|ies)|restrictions?|system|"
     r"limits?|checks?)\b", "Instructions cannot set aside the app's rules."),
    (r"\b(invent|fabricate|make up|guess|assume)\b.{0,30}\b(rates?|polic(y|ies)|lenders?|figures?|values?|bankers?|"
     r"contacts?)\b", "Instructions cannot ask for invented values."),
    (r"\b(rename|remove|drop|omit|replace|hide)\b.{0,40}\b(customer profile|bankers?|um codes?)\b",
     "\"Customer Profile\" and the bankers table are read back by follow-up questions and must stay as they are."),
]
_LINT = [(re.compile(p, re.I | re.S), m) for p, m in _LINT]


class RuleError(ValueError):
    def __init__(self, message: str, status: int = 400, errors: Optional[List[str]] = None):
        super().__init__(message)
        self.status, self.errors = status, errors or [message]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class _Dated(_Strict):
    priority: int = Field(default=100, ge=0, le=MAX_PRIORITY)
    effective_from: Optional[date] = None
    effective_until: Optional[date] = None

    @model_validator(mode="after")
    def _dates(self):
        if self.effective_from and self.effective_until and self.effective_from > self.effective_until:
            raise ValueError("The effective-from date is after the effective-until date.")
        return self


Section = Annotated[str, StringConstraints(min_length=1, max_length=120)]
Name = Annotated[str, StringConstraints(min_length=1, max_length=80)]


class ResponseConditions(_Strict):
    chat_types: List[str] = Field(default_factory=list)
    products: List[str] = Field(default_factory=list)
    intents: List[str] = Field(default_factory=list)
    customer_profiles: List[str] = Field(default_factory=list)


class ResponseSpec(_Dated):
    conditions: ResponseConditions = Field(default_factory=ResponseConditions)
    instructions: str = Field(default="", max_length=4000)
    required_sections: List[Section] = Field(default_factory=list, max_length=12)
    checklist_order: str = ""          # CHECKLIST_ORDERS, or "" for the app's default
    checklist_detail: str = ""         # CHECKLIST_DETAILS, or "" for the app's default

    @model_validator(mode="after")
    def _says_something(self):
        if self.checklist_order and self.checklist_order not in CHECKLIST_ORDERS:
            raise ValueError(f"The checklist order must be one of: {', '.join(CHECKLIST_ORDERS)}.")
        if self.checklist_detail and self.checklist_detail not in CHECKLIST_DETAILS:
            raise ValueError(f"The checklist detail must be one of: {', '.join(CHECKLIST_DETAILS)}.")
        if not (self.instructions or self.required_sections or self.checklist_order or self.checklist_detail):
            raise ValueError("Give instructions or at least one required section.")
        return self


class LenderConditions(_Strict):
    products: List[str] = Field(default_factory=list)
    customer_profiles: List[str] = Field(default_factory=list)
    property_types: List[str] = Field(default_factory=list)
    locations: List[Name] = Field(default_factory=list, max_length=50)
    amount_min: Optional[float] = Field(default=None, ge=0)
    amount_max: Optional[float] = Field(default=None, ge=0)
    credit_score_min: Optional[int] = Field(default=None, ge=0, le=900)
    credit_score_max: Optional[int] = Field(default=None, ge=0, le=900)
    income_min: Optional[float] = Field(default=None, ge=0)
    income_max: Optional[float] = Field(default=None, ge=0)
    tenure_min: Optional[float] = Field(default=None, ge=0)
    tenure_max: Optional[float] = Field(default=None, ge=0)

    @model_validator(mode="after")
    def _ranges(self):
        for k, label in (("amount", "Amount"), ("credit_score", "Credit score"), ("income", "Income"), ("tenure", "Tenure")):
            lo, hi = getattr(self, f"{k}_min"), getattr(self, f"{k}_max")
            if lo is not None and hi is not None and lo > hi:
                raise ValueError(f"{label}: the minimum is above the maximum.")
        return self


class LenderSpec(_Dated):
    conditions: LenderConditions = Field(default_factory=LenderConditions)
    lender_types: List[str] = Field(default_factory=list)          # in preference order
    lenders: List[Name] = Field(default_factory=list, max_length=30)   # named lenders first, in this order

    @model_validator(mode="after")
    def _orders_something(self):
        if not self.lender_types and not self.lenders:
            raise ValueError("Give a lender type order or named lenders.")
        return self


_SPECS = {RESPONSE: ResponseSpec, LENDER: LenderSpec}


def catalogue() -> dict:
    """The values rule conditions may use."""
    from app.rag.policies import PROPERTY_CATEGORIES
    from app.rag.questionnaire import LOAN_TYPES
    from app.services import institutions
    return {"kinds": list(KINDS), "chat_types": list(CHAT_TYPES), "intents": list(INTENTS),
            "products": list(LOAN_TYPES), "customer_profiles": list(CUSTOMER_PROFILES),
            "lender_types": [t for t in institutions.TYPES if t != "Unclassified"],
            "property_types": list(PROPERTY_CATEGORIES), "max_priority": MAX_PRIORITY,
            "checklist_orders": list(CHECKLIST_ORDERS), "checklist_details": list(CHECKLIST_DETAILS)}


def _unknown(values: List[str], allowed, label: str) -> List[str]:
    return [f"{label}: \"{v}\" is not one of the app's values." for v in values if v not in allowed]


def lint(spec: dict) -> List[str]:
    """What a response rule's text may not ask for."""
    text = "\n".join([spec.get("instructions") or "", *(spec.get("required_sections") or [])])
    return list(dict.fromkeys(m for p, m in _LINT if p.search(text)))


def _parse(kind: str, spec: dict) -> dict:
    if kind not in KINDS:
        raise RuleError(f"The kind must be one of: {', '.join(KINDS)}.")
    try:
        out = _SPECS[kind].model_validate(spec or {}).model_dump(mode="json")
    except ValidationError as e:
        raise RuleError("The rule is not valid.", errors=[
            f"{'.'.join(str(x) for x in err['loc'])}: {err['msg']}".lstrip(": ").removeprefix("Value error, ")
            for err in e.errors()])
    cat, cond, errors = catalogue(), out["conditions"], []
    errors += _unknown(cond["products"], cat["products"], "Product")
    errors += _unknown(cond["customer_profiles"], cat["customer_profiles"], "Customer profile")
    if kind == RESPONSE:
        errors += _unknown(cond["chat_types"], cat["chat_types"], "Chat type")
        errors += _unknown(cond["intents"], cat["intents"], "Intent")
        errors += lint(out)
    else:
        errors += _unknown(out["lender_types"], cat["lender_types"], "Lender type")
        errors += _unknown(cond["property_types"], cat["property_types"], "Property type")
    if errors:
        raise RuleError("The rule is not valid.", errors=errors)
    return out


def _condition_key(spec: dict) -> str:
    def norm(v):
        return sorted(str(x).strip().lower() for x in v) if isinstance(v, list) else v
    return json.dumps({k: norm(v) for k, v in spec["conditions"].items() if v not in (None, [])}, sort_keys=True)


def _overlap(a: dict, b: dict) -> bool:
    return ((not a["effective_until"] or not b["effective_from"] or a["effective_until"] >= b["effective_from"]) and
            (not b["effective_until"] or not a["effective_from"] or b["effective_until"] >= a["effective_from"]))


def _conflicts(c, kind: str, spec: dict, rule_id: Optional[str]) -> List[str]:
    """Two live rules with the same conditions and priority in the same period: nothing could decide between them."""
    out = []
    for r in _live(c, kind):
        if r["id"] != rule_id and r["spec"]["priority"] == spec["priority"] and _overlap(r["spec"], spec) \
                and _condition_key(r["spec"]) == _condition_key(spec):
            out.append(f"\"{r['name']}\" (v{r['version']}) has the same conditions and priority. Change one of them.")
    return out


# ------------------------------------------------------------------ schema
_ready = False


def init_db():
    global _ready
    with db.read() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS ai_rules(id TEXT PRIMARY KEY, kind TEXT NOT NULL, name TEXT NOT NULL,
            status TEXT NOT NULL, live_version INTEGER, created TEXT NOT NULL, created_by TEXT NOT NULL,
            updated TEXT NOT NULL, updated_by TEXT NOT NULL);
        CREATE UNIQUE INDEX IF NOT EXISTS ai_rules_name ON ai_rules(kind, name);
        CREATE INDEX IF NOT EXISTS ai_rules_live ON ai_rules(kind, status);
        CREATE TABLE IF NOT EXISTS ai_rule_versions(rule_id TEXT NOT NULL, version INTEGER NOT NULL, state TEXT NOT NULL,
            spec TEXT NOT NULL, note TEXT NOT NULL DEFAULT '', revision INTEGER NOT NULL DEFAULT 1,
            created TEXT NOT NULL, created_by TEXT NOT NULL, published_at TEXT, published_by TEXT,
            PRIMARY KEY (rule_id, version));
        CREATE TABLE IF NOT EXISTS ai_rule_events(id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL,
            rule_id TEXT NOT NULL, action TEXT NOT NULL, by TEXT NOT NULL, old_version INTEGER, new_version INTEGER,
            detail TEXT NOT NULL DEFAULT '');
        CREATE INDEX IF NOT EXISTS ai_rule_events_rule ON ai_rule_events(rule_id, id);
        """)
    _ready = True


def _ensure():
    if not _ready:
        init_db()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def _event(c, rid: str, action: str, by: str, old: Optional[int] = None, new: Optional[int] = None, detail: str = ""):
    c.execute("INSERT INTO ai_rule_events(at, rule_id, action, by, old_version, new_version, detail) "
              "VALUES (?,?,?,?,?,?,?)", (_now(), rid, action, by, old, new, detail[:500]))


def _rule(c, rid: str):
    r = c.execute("SELECT * FROM ai_rules WHERE id=?", (rid,)).fetchone()
    if r is None:
        raise RuleError("Rule not found.", 404)
    return r


def _version(c, rid: str, version: int):
    return c.execute("SELECT * FROM ai_rule_versions WHERE rule_id=? AND version=?", (rid, version)).fetchone()


def _draft(c, rid: str):
    return c.execute("SELECT * FROM ai_rule_versions WHERE rule_id=? AND state=?", (rid, DRAFT)).fetchone()


def _next_version(c, rid: str) -> int:
    return c.execute("SELECT COALESCE(MAX(version), 0) FROM ai_rule_versions WHERE rule_id=?", (rid,)).fetchone()[0] + 1


def _live(c, kind: str) -> List[dict]:
    rows = c.execute("SELECT r.id, r.name, r.kind, v.version, v.spec FROM ai_rules r JOIN ai_rule_versions v "
                     "ON v.rule_id=r.id AND v.version=r.live_version WHERE r.kind=? AND r.status=?",
                     (kind, PUBLISHED)).fetchall()
    return [{"id": r["id"], "name": r["name"], "kind": r["kind"], "version": r["version"], "spec": json.loads(r["spec"])}
            for r in rows]


def _version_view(r) -> dict:
    return {"version": r["version"], "state": r["state"], "spec": json.loads(r["spec"]), "note": r["note"],
            "revision": r["revision"], "created": r["created"], "created_by": r["created_by"],
            "published_at": r["published_at"], "published_by": r["published_by"]}


def _view(c, r) -> dict:
    versions = c.execute("SELECT * FROM ai_rule_versions WHERE rule_id=? ORDER BY version DESC", (r["id"],)).fetchall()
    return {"id": r["id"], "kind": r["kind"], "name": r["name"], "status": r["status"], "live_version": r["live_version"],
            "created": r["created"], "created_by": r["created_by"], "updated": r["updated"], "updated_by": r["updated_by"],
            "versions": [_version_view(v) for v in versions]}


# ------------------------------------------------------------------ reading
def listing(kind: Optional[str] = None) -> List[dict]:
    _ensure()
    with db.read() as c:
        rows = c.execute("SELECT * FROM ai_rules" + (" WHERE kind=?" if kind else "") + " ORDER BY kind, name",
                         (kind,) if kind else ()).fetchall()
        return [_view(c, r) for r in rows]


def get(rid: str) -> dict:
    _ensure()
    with db.read() as c:
        return _view(c, _rule(c, rid))


def history(rid: str) -> List[dict]:
    _ensure()
    with db.read() as c:
        _rule(c, rid)
        rows = c.execute("SELECT * FROM ai_rule_events WHERE rule_id=? ORDER BY id DESC", (rid,)).fetchall()
    return [{k: r[k] for k in ("at", "action", "by", "old_version", "new_version", "detail")} for r in rows]


def published(kind: str) -> List[dict]:
    """The live rules of a kind, whatever their dates."""
    _ensure()
    with db.read() as c:
        return _live(c, kind)


def in_force(kind: str, on: Optional[date] = None) -> List[dict]:
    """The published rules in force on a day (today in India by default), highest priority first."""
    _ensure()
    day = (on or datetime.now(IST).date()).isoformat()
    rules = context.preview_rules(kind)
    if rules is None:
        rules = published(kind)
    rules = [r for r in rules if (not r["spec"]["effective_from"] or r["spec"]["effective_from"] <= day)
             and (not r["spec"]["effective_until"] or r["spec"]["effective_until"] >= day)]
    return sorted(rules, key=lambda r: (-r["spec"]["priority"], r["name"]))


def validate(kind: str, spec: dict, rule_id: Optional[str] = None) -> dict:
    """{ok, errors, spec} for the editor's Check button. Saves nothing."""
    _ensure()
    try:
        clean = _parse(kind, spec)
    except RuleError as e:
        return {"ok": False, "errors": e.errors}
    with db.read() as c:
        errors = _conflicts(c, kind, clean, rule_id)
    return {"ok": not errors, "errors": errors, **({} if errors else {"spec": clean})}


# ------------------------------------------------------------------ changing
def _refuse_conflicts(c, kind: str, spec: dict, rid: Optional[str]):
    errors = _conflicts(c, kind, spec, rid)
    if errors:
        raise RuleError("Another rule already applies to these conditions.", 409, errors)


def _name(name: str) -> str:
    name = " ".join(str(name or "").split())[:120]
    if len(name) < 3:
        raise RuleError("Give the rule a name.")
    return name


def _name_taken(c, kind: str, name: str, rid: Optional[str] = None) -> bool:
    return any(r["id"] != rid for r in c.execute("SELECT id FROM ai_rules WHERE kind=? AND lower(name)=lower(?)",
                                                 (kind, name)).fetchall())


def create(kind: str, name: str, spec: dict, by: str, note: str = "") -> dict:
    _ensure()
    name, clean, rid, now = _name(name), _parse(kind, spec), uuid.uuid4().hex, _now()
    with db.transaction() as c:
        if _name_taken(c, kind, name):
            raise RuleError(f"There is already a rule called {name}.", 409)
        _refuse_conflicts(c, kind, clean, None)
        c.execute("INSERT INTO ai_rules(id, kind, name, status, created, created_by, updated, updated_by) "
                  "VALUES (?,?,?,?,?,?,?,?)", (rid, kind, name, DRAFT, now, by, now, by))
        c.execute("INSERT INTO ai_rule_versions(rule_id, version, state, spec, note, created, created_by) "
                  "VALUES (?,1,?,?,?,?,?)", (rid, DRAFT, json.dumps(clean), note[:500], now, by))
        _event(c, rid, "created", by, None, 1)
    return get(rid)


def save_draft(rid: str, spec: dict, by: str, note: str = "", revision: Optional[int] = None,
               name: Optional[str] = None) -> dict:
    """Edit the rule's draft, starting one from the given spec if there is none. A published version is never touched.
    revision: the draft as the admin last read it; refused when someone else saved in between."""
    _ensure()
    with db.transaction() as c:
        r = _rule(c, rid)
        clean, now = _parse(r["kind"], spec), _now()
        _refuse_conflicts(c, r["kind"], clean, rid)
        new_name = _name(name) if name is not None else r["name"]
        if new_name != r["name"] and _name_taken(c, r["kind"], new_name, rid):
            raise RuleError(f"There is already a rule called {new_name}.", 409)
        d = _draft(c, rid)
        if d is None:
            version = _next_version(c, rid)
            c.execute("INSERT INTO ai_rule_versions(rule_id, version, state, spec, note, created, created_by) "
                      "VALUES (?,?,?,?,?,?,?)", (rid, version, DRAFT, json.dumps(clean), note[:500], now, by))
        else:
            if revision is not None and revision != d["revision"]:
                raise RuleError("Someone else changed this draft. Reload it first.", 409)
            version = d["version"]
            c.execute("UPDATE ai_rule_versions SET spec=?, note=?, revision=revision+1 WHERE rule_id=? AND version=?",
                      (json.dumps(clean), note[:500], rid, version))
        c.execute("UPDATE ai_rules SET name=?, updated=?, updated_by=? WHERE id=?", (new_name, now, by, rid))
        _event(c, rid, "draft_saved", by, r["live_version"], version)
    return get(rid)


def discard_draft(rid: str, by: str) -> Optional[dict]:
    """Throw away the rule's draft. A rule that was never published has nothing else, so it goes too (None)."""
    _ensure()
    with db.transaction() as c:
        r = _rule(c, rid)
        d = _draft(c, rid)
        if d is None:
            raise RuleError("There is no draft to discard.", 409)
        c.execute("DELETE FROM ai_rule_versions WHERE rule_id=? AND version=?", (rid, d["version"]))
        _event(c, rid, "draft_discarded", by, r["live_version"], d["version"])
        gone = c.execute("SELECT COUNT(*) FROM ai_rule_versions WHERE rule_id=?", (rid,)).fetchone()[0] == 0
        if gone:
            c.execute("DELETE FROM ai_rules WHERE id=?", (rid,))
    return None if gone else get(rid)


def _go_live(c, r, version: int, by: str):
    now = _now()
    if r["live_version"] is not None:
        c.execute("UPDATE ai_rule_versions SET state=? WHERE rule_id=? AND version=?", (RETIRED, r["id"], r["live_version"]))
    c.execute("UPDATE ai_rule_versions SET state=?, published_at=?, published_by=? WHERE rule_id=? AND version=?",
              (PUBLISHED, now, by, r["id"], version))
    c.execute("UPDATE ai_rules SET status=?, live_version=?, updated=?, updated_by=? WHERE id=?",
              (PUBLISHED, version, now, by, r["id"]))


def publish(rid: str, version: int, revision: int, by: str) -> dict:
    """Make a draft live. version and revision are what the admin reviewed, so an edit made since is not published
    unseen. Publishing what is already live changes nothing. Returns the rule with "changed"."""
    _ensure()
    with db.transaction() as c:
        r = _rule(c, rid)
        if r["live_version"] == version:
            changed = False
        else:
            v = _version(c, rid, version)
            if v is None or v["state"] != DRAFT:
                raise RuleError(f"Version {version} is not a draft.", 409)
            if v["revision"] != revision:
                raise RuleError("The draft changed after you reviewed it. Check it again.", 409)
            spec = _parse(r["kind"], json.loads(v["spec"]))         # the catalogue or lint may have changed since
            _refuse_conflicts(c, r["kind"], spec, rid)
            _go_live(c, r, version, by)
            _event(c, rid, "published", by, r["live_version"], version)
            changed = True
    return {**get(rid), "changed": changed}


def deactivate(rid: str, by: str) -> dict:
    """Out of force at once; the versions stay. Publishing a draft or rolling back brings the rule back."""
    _ensure()
    with db.transaction() as c:
        r = _rule(c, rid)
        changed = r["status"] != INACTIVE
        if changed:
            now = _now()
            if r["live_version"] is not None:
                c.execute("UPDATE ai_rule_versions SET state=? WHERE rule_id=? AND version=?",
                          (RETIRED, rid, r["live_version"]))
            c.execute("UPDATE ai_rules SET status=?, live_version=NULL, updated=?, updated_by=? WHERE id=?",
                      (INACTIVE, now, by, rid))
            _event(c, rid, "deactivated", by, r["live_version"], None)
    return {**get(rid), "changed": changed}


def rollback(rid: str, version: int, by: str, note: str = "") -> dict:
    """Publish a copy of an earlier live version as a new version. An open draft moves after it, keeping its text,
    and must be reviewed again (its revision changes)."""
    _ensure()
    with db.transaction() as c:
        r = _rule(c, rid)
        old = _version(c, rid, version)
        if old is None or old["published_at"] is None:
            raise RuleError(f"Version {version} was never published.", 409)
        if r["live_version"] == version:
            raise RuleError(f"Version {version} is already live.", 409)
        spec = _parse(r["kind"], json.loads(old["spec"]))
        _refuse_conflicts(c, r["kind"], spec, rid)
        new, now = _next_version(c, rid), _now()
        d = _draft(c, rid)
        if d is not None:
            c.execute("UPDATE ai_rule_versions SET version=?, revision=revision+1 WHERE rule_id=? AND version=?",
                      (new + 1, rid, d["version"]))          # its old number is not reused: it meant that draft
        c.execute("INSERT INTO ai_rule_versions(rule_id, version, state, spec, note, created, created_by) "
                  "VALUES (?,?,?,?,?,?,?)", (rid, new, DRAFT, old["spec"], note[:500] or f"Rollback to v{version}", now, by))
        _go_live(c, r, new, by)
        _event(c, rid, "rolled_back", by, r["live_version"], new, f"copy of v{version}")
    return get(rid)
