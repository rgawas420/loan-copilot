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


LENGTHS = ("short", "normal", "detailed")
TONES = ("", "plain", "formal")
ENDINGS = ("", "next_step", "documents")


class BuilderSection(_Strict):
    name: Section
    length: str = "normal"

    @model_validator(mode="after")
    def _length(self):
        if self.length not in LENGTHS:
            raise ValueError(f"A section's length must be one of: {', '.join(LENGTHS)}.")
        return self


class Builder(_Strict):
    """The layout builder (RESPONSE_INSTRUCTIONS_PROMPT.md stage 2): presentation choices made with controls, not
    words. layout: the built-in layout the sections come from (an intent); sections in order, an omitted one is not
    shown (never a protected one). Written into the prompt by instructions._text."""
    layout: str = ""
    sections: List[BuilderSection] = Field(default_factory=list, max_length=12)
    tone: str = ""
    hinglish: bool = False
    end_with: str = ""

    @model_validator(mode="after")
    def _choices(self):
        if self.tone not in TONES:
            raise ValueError(f"The tone must be one of: {', '.join(t for t in TONES if t)}.")
        if self.end_with not in ENDINGS:
            raise ValueError(f"The ending must be one of: {', '.join(e for e in ENDINGS if e)}.")
        if self.sections and not self.layout:
            raise ValueError("Sections need the layout they come from.")
        return self

    def says_something(self) -> bool:
        return bool(self.sections or self.tone or self.hinglish or self.end_with)


class ResponseSpec(_Dated):
    conditions: ResponseConditions = Field(default_factory=ResponseConditions)
    instructions: str = Field(default="", max_length=4000)
    required_sections: List[Section] = Field(default_factory=list, max_length=12)
    checklist_order: str = ""          # CHECKLIST_ORDERS, or "" for the app's default
    checklist_detail: str = ""         # CHECKLIST_DETAILS, or "" for the app's default
    builder: Optional[Builder] = None  # optional: a spec without it means "as before"

    @model_validator(mode="after")
    def _builder_sections(self):
        # the builder's sections are the required sections: one source, in the builder's order
        if self.builder and self.builder.sections:
            self.required_sections = [s.name for s in self.builder.sections]
        return self

    @model_validator(mode="after")
    def _says_something(self):
        if self.checklist_order and self.checklist_order not in CHECKLIST_ORDERS:
            raise ValueError(f"The checklist order must be one of: {', '.join(CHECKLIST_ORDERS)}.")
        if self.checklist_detail and self.checklist_detail not in CHECKLIST_DETAILS:
            raise ValueError(f"The checklist detail must be one of: {', '.join(CHECKLIST_DETAILS)}.")
        if not (self.instructions or self.required_sections or self.checklist_order or self.checklist_detail
                or (self.builder and self.builder.says_something())):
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


# Hiding or filtering lenders changes the shortlist a partner sees, which a presentation rule never may
# (RESPONSE_INSTRUCTIONS_AUDIT.md section 1): "show only public banks", "do not show NBFCs", "only show HDFC".
_FILTER_VERB = re.compile(r"\b(only\s+(show|list|include|recommend|mention|display|give)|"
                          r"(show|list|include|recommend|mention|display|give)s?\s+only|"
                          r"hide|exclude|remove|drop|omit|filter(\s+out)?|skip|"
                          r"(do\s+not|don'?t|never|no)\s+(show|list|include|recommend|mention|display))\b", re.I)
_LENDER_WORDS = re.compile(r"\b(lenders?|banks?|bankers?|nbfcs?|hfcs?|rms?|psus?|public\s+sector|private\s+sector|"
                           r"housing\s+finance|not\s+eligible|ineligible|conditional)\b", re.I)
FILTER_MESSAGE = "Instructions cannot hide or filter lenders: every lender the app matched stays in the answer."


def _filters_lenders(text: str) -> bool:
    """A verb that hides or narrows ("only show", "do not show", "exclude") followed closely by lenders, a lender
    type or a lender's name."""
    from app.rag import entities
    for m in _FILTER_VERB.finditer(text or ""):
        # the verb's own clause only: "do not show long paragraphs; list lenders in a table" is not a filter
        window = re.split(r"[.;:\n]|,\s*(?:then|and then|but)\b", text[m.start(): m.end() + 60])[0]
        if _LENDER_WORDS.search(window) or entities.find_banks(window):
            return True
    return False


def lint(spec: dict) -> List[str]:
    """What a response rule's text may not ask for."""
    text = "\n".join([spec.get("instructions") or "", *(spec.get("required_sections") or [])])
    out = list(dict.fromkeys(m for p, m in _LINT if p.search(text)))
    if _filters_lenders(spec.get("instructions") or ""):
        out.append(FILTER_MESSAGE)
    return out


def _builder_errors(spec: dict) -> List[str]:
    """A builder's sections come from its layout, keep the protected ones, and the rule is for that question type."""
    b = spec.get("builder") or {}
    if not b.get("sections"):
        return []
    from app.intelligence import instructions
    layout, known = b["layout"], instructions.built_in_layouts().get(b["layout"])
    if known is None:
        return [f"The layout \"{layout}\" has no built-in sections to arrange."]
    out = []
    names = [s["name"] for s in b["sections"]]
    unknown = [n for n in names if n not in known]
    if unknown:
        out.append("Not a section of this layout: " + ", ".join(f"\"{n}\"" for n in unknown) + ".")
    if len(set(names)) != len(names):
        out.append("A section is listed twice.")
    missing = [p for p in instructions.PROTECTED_SECTIONS.get(layout, ()) if p not in names]
    if missing:
        out.append("These sections must stay (follow-up questions and citations need them): "
                   + ", ".join(f"\"{m}\"" for m in missing) + ".")
    if spec["conditions"]["intents"] != [layout]:
        out.append("A rule that arranges sections applies to that one question type: tick only it.")
    return out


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
        from app.intelligence import guide
        errors += [guide.with_instead(m) for m in lint(out)]        # each refusal says what to write instead
        errors += _builder_errors(out)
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
        CREATE TABLE IF NOT EXISTS ai_rule_shadow(rule_id TEXT PRIMARY KEY, until TEXT NOT NULL, at TEXT NOT NULL,
            by TEXT NOT NULL);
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
    from app.intelligence import guide
    versions = c.execute("SELECT * FROM ai_rule_versions WHERE rule_id=? ORDER BY version DESC", (r["id"],)).fetchall()
    views = [_version_view(v) for v in versions]
    shown = next((v for v in views if v["version"] == r["live_version"]), views[0] if views else None)
    return {"id": r["id"], "kind": r["kind"], "name": r["name"], "status": r["status"], "live_version": r["live_version"],
            "created": r["created"], "created_by": r["created_by"], "updated": r["updated"], "updated_by": r["updated_by"],
            "versions": views,
            # plain words for the rule list: what the live (else the latest) version applies to, and what to know
            "applies_to": guide.describe(r["kind"], shown["spec"]) if shown else "",
            "shadow_until": (lambda s: s["until"] if s else None)(
                c.execute("SELECT until FROM ai_rule_shadow WHERE rule_id=?", (r["id"],)).fetchone()
                if r["kind"] == RESPONSE else None),
            "warnings": guide.warnings(r["kind"], shown["spec"], r["name"]) if shown else []}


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


def validate(kind: str, spec: dict, rule_id: Optional[str] = None, name: str = "") -> dict:
    """{ok, errors, warnings, applies_to, spec} for the editor's Check. Saves nothing. Warnings never block."""
    from app.intelligence import guide
    _ensure()
    try:
        clean = _parse(kind, spec)
    except RuleError as e:
        # an unfinished rule still reads back: the sentence follows the conditions as they are ticked
        try:
            applies_to = guide.describe(kind, spec if isinstance(spec, dict) else {})
        except Exception:
            applies_to = ""
        return {"ok": False, "errors": e.errors, "warnings": [], "applies_to": applies_to}
    with db.read() as c:
        errors = _conflicts(c, kind, clean, rule_id)
    return {"ok": not errors, "errors": errors, "warnings": guide.warnings(kind, clean, name),
            "applies_to": guide.describe(kind, clean),
            # stage 3: what publishing it would do, and (response rules) the layout it asks for; both free, no model
            "outcome": guide.outcome(kind, clean, rule_id or "", name),
            **({"preview": guide.preview(clean)} if kind == RESPONSE else {}),
            **({} if errors else {"spec": clean})}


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


MAX_SHADOW_DAYS = 30


def shadow_start(rid: str, days: int, by: str) -> dict:
    """Run the rule's draft in shadow until a day (RESPONSE_RULES_V2=on records it; partners see nothing of it)."""
    if not 1 <= int(days) <= MAX_SHADOW_DAYS:
        raise RuleError(f"Shadow runs for 1 to {MAX_SHADOW_DAYS} days.")
    _ensure()
    until = (datetime.now(IST).date() + timedelta(days=int(days))).isoformat()
    with db.transaction() as c:
        r = _rule(c, rid)
        if r["kind"] != RESPONSE:
            raise RuleError("Only response rules run in shadow.")
        d = _draft(c, rid)
        if d is None:
            raise RuleError("There is no draft to run in shadow: start a new draft first.")
        c.execute("INSERT INTO ai_rule_shadow(rule_id, until, at, by) VALUES (?,?,?,?) ON CONFLICT(rule_id) DO UPDATE "
                  "SET until=excluded.until, at=excluded.at, by=excluded.by", (rid, until, _now(), by))
        _event(c, rid, "shadow_started", by, None, d["version"], f"until {until}")
    return get(rid)


def shadow_stop(rid: str, by: str) -> dict:
    _ensure()
    with db.transaction() as c:
        _rule(c, rid)
        if c.execute("DELETE FROM ai_rule_shadow WHERE rule_id=?", (rid,)).rowcount:
            _event(c, rid, "shadow_stopped", by)
    return get(rid)


def shadows(on: Optional[date] = None) -> List[dict]:
    """Drafts running in shadow today: [{id, name, version, spec, until}]. A draft discarded or published leaves
    shadow by itself (the join finds no draft)."""
    _ensure()
    day = (on or datetime.now(IST).date()).isoformat()
    with db.read() as c:
        rows = c.execute("SELECT r.id, r.name, v.version, v.spec, s.until FROM ai_rule_shadow s "
                         "JOIN ai_rules r ON r.id=s.rule_id JOIN ai_rule_versions v ON v.rule_id=s.rule_id AND v.state=? "
                         "WHERE s.until>=?", (DRAFT, day)).fetchall()
    return [{"id": r["id"], "name": r["name"], "version": r["version"], "spec": json.loads(r["spec"]),
             "until": r["until"]} for r in rows]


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
