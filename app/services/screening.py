"""Lender screening rules and lender lists, stored and versioned (LENDER_RULES_PROMPT.md Stage 1).

Two item types in one table, each with its own key:
    rule  {"name", "loan_types", "priority", "conditions", "actions"}: when the conditions are true for a case, the
          actions name a category (PRIME, CIBIL_CALL, AFFORDABLE, SPECIAL, WARNING, PROPERTY), the lender lists to
          show, and any warning
    set   a named lender list {"type": "lenders" | "property", "name", "loan_types", "when", "rows", "note"}; each
          row {"lender", "program", "min_cibil", "profiles", "products", "tier", "deviation", "condition", "note"}

Lifecycle, as for lenders' own lists (app/services/lender_lists.py): every change is a DRAFT -> an admin APPROVES it
(ACTIVE; the version it replaces is ARCHIVED, kept, and can be RESTORED) or REJECTS it. Only active items are read.

The first rules and lists come from the user's 9paisa documents (app/rag/screening_seed.py). `seed()` adds each one
as a draft ONCE, the first time its key is seen: run it again and nothing changes; an admin's edits are never
overwritten. Each item carries its source, the date it was checked, and how sure it is (SCREENING_LIST,
POLICY_VERIFIED, NEEDS_CONFIRMATION).

LENDER_RULES: off (nothing read or run), shadow (the screen runs and is logged, nobody sees it), admin (admins see
it), on (partners see it). No model call anywhere. sr_runs keeps which rules fired and how many lenders came out,
never a case's answers.

Tables (main database: SQLite file or Postgres, additive only):
  sr_items  one row per version of a rule or list
  sr_runs   one row per screening run: when, mode, loan type, rule keys that matched, lender count, and details:
            each rule's outcome, each lender's class, and the checks (by name) a lender was not shown for"""
import json
import logging
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from typing import Dict, List, Optional

from app.core.config import get_settings
from app.rag import screening_eval, screening_seed
from app.services import db

log = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS sr_items(id INTEGER PRIMARY KEY AUTOINCREMENT, item_type TEXT NOT NULL, key TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'draft', version INTEGER NOT NULL DEFAULT 0, body TEXT NOT NULL DEFAULT '{}',
    source TEXT NOT NULL DEFAULT '', verification TEXT NOT NULL DEFAULT 'SCREENING_LIST', verified_on TEXT,
    note TEXT NOT NULL DEFAULT '', seeded INTEGER NOT NULL DEFAULT 0, created TEXT NOT NULL, created_by TEXT,
    decided TEXT, decided_by TEXT);
CREATE INDEX IF NOT EXISTS sr_items_key ON sr_items(item_type, key, status);
CREATE TABLE IF NOT EXISTS sr_runs(id INTEGER PRIMARY KEY AUTOINCREMENT, created TEXT NOT NULL, mode TEXT NOT NULL,
    loan_type TEXT NOT NULL DEFAULT '', matched TEXT NOT NULL DEFAULT '[]', lenders INTEGER NOT NULL DEFAULT 0,
    details TEXT NOT NULL DEFAULT '{}');
"""
RULE, SET = "rule", "set"
ITEM_TYPES = (RULE, SET)
DRAFT, ACTIVE, ARCHIVED, REJECTED = "draft", "active", "archived", "rejected"
VERIFICATIONS = (screening_seed.SCREENING_LIST, screening_seed.POLICY_VERIFIED, screening_seed.NEEDS_CONFIRMATION)
MODES = ("off", "shadow", "admin", "on")
SET_TYPES = ("lenders", "property")
CATEGORIES = ("PRIME", "STANDARD", "CIBIL_CALL", "AFFORDABLE", "SPECIAL", "WARNING", "PROPERTY")
DEVIATIONS = ("always", "if_adverse")


class ScreeningError(ValueError):
    """The rule or list cannot be saved or changed: problems is one sentence each."""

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


def mode() -> str:
    """off / shadow / admin / on (LENDER_RULES)."""
    v = (get_settings().lender_rules or "off").strip().lower()
    return v if v in MODES else "off"


def init_db():
    get_settings().audit_db.parent.mkdir(parents=True, exist_ok=True)
    with closing(_conn()) as c:
        c.executescript(SCHEMA)
        cols = {r["name"] for r in c.execute("PRAGMA table_info(sr_runs)")}
        if "details" not in cols:                # a database from before Stage 3
            c.execute("ALTER TABLE sr_runs ADD COLUMN details TEXT NOT NULL DEFAULT '{}'")
        c.commit()


# ---------------------------------------------------------------------------------------------- checking
def validate(item_type: str, body: dict, verification: str = screening_seed.SCREENING_LIST) -> List[str]:
    """Problems with a rule or list body ([] when it can be saved)."""
    if item_type not in ITEM_TYPES:
        return [f"Unknown item type {item_type!r}."]
    if not isinstance(body, dict):
        return ["The body must be an object."]
    out = []
    if verification not in VERIFICATIONS:
        out.append(f"Verification must be one of {', '.join(VERIFICATIONS)}.")
    if not str(body.get("name") or "").strip():
        out.append("Give it a name.")
    lts = body.get("loan_types", [])
    if not isinstance(lts, list) or not all(isinstance(x, str) for x in lts):
        out.append("loan_types must be a list of loan type names ([] for every loan type).")
    if item_type == RULE:
        out += screening_eval.validate(body.get("conditions"))
        acts = body.get("actions")
        if not isinstance(acts, dict) or not acts:
            out.append("A rule needs actions (a category, lender lists or a warning).")
        else:
            if not isinstance(acts.get("sets", []), list) or not all(isinstance(k, str) for k in acts.get("sets", [])):
                out.append("actions.sets must be a list of list keys.")
            if acts.get("category") and acts["category"] not in CATEGORIES:
                out.append(f"The category must be one of {', '.join(CATEGORIES)}.")
            if acts.get("warning") is not None and not isinstance(acts["warning"], str):
                out.append("The warning must be text.")
            if not (acts.get("sets") or acts.get("warning") or acts.get("cibil_call") or acts.get("standard_matching")
                    or acts.get("bands")):
                out.append("A rule must do something: name a lender list, give a warning, open the CIBIL Call module "
                           "or start standard matching.")
        if not isinstance(body.get("priority", 0), int):
            out.append("priority must be a whole number.")
    else:
        if body.get("type") not in SET_TYPES:
            out.append(f"A list's type must be one of {', '.join(SET_TYPES)}.")
        rows = body.get("rows")
        if not isinstance(rows, list) or not rows:
            out.append("A list needs at least one row.")
        else:
            for i, r in enumerate(rows):
                if not isinstance(r, dict) or not str(r.get("lender") or "").strip():
                    out.append(f"Row {i + 1}: a lender name is needed.")
                elif r.get("min_cibil") is not None and not (isinstance(r["min_cibil"], int)
                                                              and not isinstance(r["min_cibil"], bool)
                                                              and 300 <= r["min_cibil"] <= 900):
                    out.append(f"Row {i + 1}: min_cibil must be a whole number from 300 to 900.")
                elif r.get("deviation") not in (None, "", *DEVIATIONS):
                    out.append(f"Row {i + 1}: deviation must be blank, always or if_adverse.")
        out += screening_eval.validate(body.get("when"), "when")
    return out


# ---------------------------------------------------------------------------------------------- reading
def _item(row) -> dict:
    d = dict(row)
    d["body"] = json.loads(d.get("body") or "{}")
    return d


def get_item(item_id: int) -> Optional[dict]:
    with closing(_conn()) as c:
        row = c.execute("SELECT * FROM sr_items WHERE id=?", (item_id,)).fetchone()
    return _item(row) if row else None


def list_items(item_type: Optional[str] = None, status: Optional[str] = None) -> List[dict]:
    sql, args = "SELECT * FROM sr_items WHERE 1=1", []
    if item_type:
        sql += " AND item_type=?"
        args.append(item_type)
    if status:
        sql += " AND status=?"
        args.append(status)
    with closing(_conn()) as c:
        rows = c.execute(sql + " ORDER BY item_type, key, id DESC", args).fetchall()
    return [_item(r) for r in rows]


def active(item_type: str) -> Dict[str, dict]:
    """{key: item} of the active rules or lists."""
    return {i["key"]: i for i in list_items(item_type, ACTIVE)}


# ---------------------------------------------------------------------------------------------- changing
def create_draft(item_type: str, key: str, body: dict, source: str = "", verification: str = "SCREENING_LIST",
                 verified_on: Optional[str] = None, note: str = "", by: str = "", seeded: bool = False) -> dict:
    key = " ".join((key or "").split()).upper().replace(" ", "_")
    problems = ([] if key else ["Give it a key."]) + validate(item_type, body, verification)
    if problems:
        raise ScreeningError(problems)
    with closing(_conn()) as c:
        new = c.execute("INSERT INTO sr_items(item_type, key, status, version, body, source, verification, verified_on, "
                        "note, seeded, created, created_by) VALUES (?,?,?,?,?,?,?,?,?,?,?,?) RETURNING id",
                        (item_type, key, DRAFT, 0, json.dumps(body, ensure_ascii=False), source, verification,
                         verified_on, note, 1 if seeded else 0, _now(), by)).fetchone()["id"]
        c.commit()
    return get_item(new)


def update_draft(item_id: int, body: dict, source: Optional[str] = None, verification: Optional[str] = None,
                 verified_on: Optional[str] = None, note: Optional[str] = None) -> Optional[dict]:
    """Only a draft is changed in place; an approved version is copied first (copy_as_draft)."""
    cur = get_item(item_id)
    if cur is None:
        return None
    if cur["status"] != DRAFT:
        raise ScreeningError(["Only a draft can be changed: copy the approved version as a new draft."])
    verification = verification or cur["verification"]
    problems = validate(cur["item_type"], body, verification)
    if problems:
        raise ScreeningError(problems)
    with closing(_conn()) as c:
        c.execute("UPDATE sr_items SET body=?, source=?, verification=?, verified_on=?, note=? WHERE id=?",
                  (json.dumps(body, ensure_ascii=False), cur["source"] if source is None else source, verification,
                   cur["verified_on"] if verified_on is None else verified_on, cur["note"] if note is None else note,
                   item_id))
        c.commit()
    return get_item(item_id)


def _slot(cur: dict):
    return "item_type=? AND key=?", (cur["item_type"], cur["key"])


def approve(item_id: int, by: str = "") -> Optional[dict]:
    """The draft becomes the active version of its key; the one it replaces is archived."""
    cur = get_item(item_id)
    if cur is None:
        return None
    if cur["status"] != DRAFT:
        raise ScreeningError(["Only a draft can be approved."])
    problems = validate(cur["item_type"], cur["body"], cur["verification"])
    if cur["item_type"] == RULE:
        known = {i["key"] for i in list_items(SET)}
        problems += [f"It names the list {k}, which does not exist." for k in (cur["body"].get("actions") or {})
                     .get("sets", []) if k not in known]
    if problems:
        raise ScreeningError(problems)
    t = _now()
    slot, args = _slot(cur)
    with closing(_conn()) as c:
        top = c.execute(f"SELECT MAX(version) AS v FROM sr_items WHERE {slot}", args).fetchone()["v"] or 0
        c.execute(f"UPDATE sr_items SET status=?, decided=?, decided_by=? WHERE {slot} AND status=?",
                  (ARCHIVED, t, by, *args, ACTIVE))
        c.execute("UPDATE sr_items SET status=?, version=?, decided=?, decided_by=? WHERE id=?",
                  (ACTIVE, top + 1, t, by, item_id))
        c.commit()
    return get_item(item_id)


def restore(item_id: int, by: str = "") -> Optional[dict]:
    """An archived version is made active again (the active one is archived): a rollback."""
    cur = get_item(item_id)
    if cur is None:
        return None
    if cur["status"] != ARCHIVED:
        raise ScreeningError(["Only an archived version can be restored."])
    t = _now()
    slot, args = _slot(cur)
    with closing(_conn()) as c:
        c.execute(f"UPDATE sr_items SET status=?, decided=?, decided_by=? WHERE {slot} AND status=?",
                  (ARCHIVED, t, by, *args, ACTIVE))
        c.execute("UPDATE sr_items SET status=?, decided=?, decided_by=? WHERE id=?", (ACTIVE, t, by, item_id))
        c.commit()
    return get_item(item_id)


def withdraw(item_id: int, by: str = "") -> Optional[dict]:
    """The active version stops being used (archived)."""
    cur = get_item(item_id)
    if cur is None:
        return None
    if cur["status"] != ACTIVE:
        raise ScreeningError(["Only the active version can be withdrawn."])
    with closing(_conn()) as c:
        c.execute("UPDATE sr_items SET status=?, decided=?, decided_by=? WHERE id=?", (ARCHIVED, _now(), by, item_id))
        c.commit()
    return get_item(item_id)


def reject(item_id: int, by: str = "") -> Optional[dict]:
    cur = get_item(item_id)
    if cur is None:
        return None
    if cur["status"] != DRAFT:
        raise ScreeningError(["Only a draft can be rejected."])
    with closing(_conn()) as c:
        c.execute("UPDATE sr_items SET status=?, decided=?, decided_by=? WHERE id=?", (REJECTED, _now(), by, item_id))
        c.commit()
    return get_item(item_id)


def copy_as_draft(item_id: int, by: str = "") -> Optional[dict]:
    """A new draft with the same body: change it, then approve it as the next version."""
    cur = get_item(item_id)
    if cur is None:
        return None
    if cur["status"] not in (ACTIVE, ARCHIVED):
        raise ScreeningError(["Only an approved version can be copied."])
    return create_draft(cur["item_type"], cur["key"], cur["body"], cur["source"], cur["verification"],
                        cur["verified_on"], f"Copy of v{cur['version']}", by)


def seed(by: str = "seed") -> dict:
    """Add each seeded rule and list as a draft the first time its key is seen. Returns {"added": [...]}. Never
    changes an existing key's versions, whoever made them."""
    with closing(_conn()) as c:
        have = {(r["item_type"], r["key"]) for r in c.execute("SELECT DISTINCT item_type, key FROM sr_items")}
    added = []
    for item_type, items in ((SET, screening_seed.all_sets()), (RULE, screening_seed.RULES)):
        for it in items:
            if (item_type, it["key"]) in have:
                continue
            create_draft(item_type, it["key"], it["body"], it["source"], it["verification"],
                         screening_seed.VERIFIED_ON, "Seeded from the 9paisa documents", by, seeded=True)
            added.append(f"{item_type}:{it['key']}")
    return {"added": added}


# ---------------------------------------------------------------------------------------------- running
SCREENING_OPTION = "Screening option"
VERIFY = "Verification required"
DEVIATION = "Credit deviation confirmation required"
NOT_SHOWN = "Not shown"
CLASSES = (SCREENING_OPTION, VERIFY, DEVIATION)          # in the order shown; NOT_SHOWN is for admins only
STRONG, NOT_SUITABLE = "Strong Match", "Not Suitable"


def screen(case: dict, loan_type: str = "", use_drafts: bool = False, comparison: Optional[List[dict]] = None,
           log_run: bool = True) -> dict:
    """Screen a case with the active rules and lists (an admin's preview may use the drafts instead: the newest
    draft of each key, else its active version), then give each lender its class against the hard checks
    (classify). Logs the run without any of the case's answers."""
    if use_drafts:
        rules, sets = _preview(RULE), _preview(SET)
    else:
        rules, sets = active(RULE), active(SET)
    res = classify(screening_eval.screen(case, list(rules.values()), sets, loan_type), case, comparison)
    if log_run:
        _log_run(res)
    return res


def _program_results(case: dict, loan_type: str, comparison: Optional[List[dict]]) -> Dict[str, List[dict]]:
    """The rules engine's result for every loaded program of the loan type, by lender key."""
    if comparison is None:
        from app.rag import rules
        comparison = rules.match({**case, "loan_type": case.get("loan_type") or loan_type}) if loan_type else []
    out: Dict[str, List[dict]] = {}
    for r in comparison or []:
        out.setdefault(screening_eval._key(r.get("lender") or "")[0], []).append(r)
    return out


def _facts_lenders(loan_type: str) -> set:
    try:
        from app.services import policy_facts
        return {screening_eval._key(n)[0] for n in policy_facts.lenders_for(loan_type)}
    except Exception:                            # facts are optional here: unknown stays "verify"
        return set()


def classify(res: dict, case: dict, comparison: Optional[List[dict]] = None) -> dict:
    """Each screened lender's class (LENDER_RULES_PROMPT.md section 1), from the hard checks that already exist:
        Not shown            every loaded program of the lender failed a check (rules.py, incl. the checklist's,
                             company and PIN checks): the screening list never overrides the lender's own policy
        Credit deviation confirmation required   the list says the lender takes the profile only as a deviation
        Verification required  a check is unknown, the lender's policy is not loaded, the list needs confirmation,
                             or the property is not confirmed by the lender's property list
        Screening option     a loaded program passed every check and nothing is left to verify
    and "Why this lender matched": the rules behind it, the conditions met (with the case's value), those still
    unknown, and the checks still to verify. A screening match never lifts a lender above its own failed checks."""
    lt = res.get("loan_type") or ""
    programs = _program_results(case, lt, comparison)
    facts = _facts_lenders(lt) if lt else set()
    rules_by_key = {r["key"]: r for r in res.get("rules") or []}
    shown, not_shown = [], []
    for e in res.get("lenders") or []:
        key = e.get("key") or screening_eval._key(e["lender"])[0]
        why = [{"rule": rules_by_key[k]["name"], "met": rules_by_key[k].get("met", []),
                "unknown": rules_by_key[k].get("unknown", [])} for k in e.get("rule_keys", []) if k in rules_by_key]
        to_verify: List[str] = []
        progs = programs.get(key, [])
        cls = VERIFY
        if progs:
            ok = [p for p in progs if p.get("status") != NOT_SUITABLE]
            if not ok:
                reasons = []
                for p in progs:
                    for c in p.get("checks") or []:
                        if c.get("result") == "fail" and c["criterion"] not in reasons:
                            reasons.append(c["criterion"])
                not_shown.append({"lender": e["lender"], "rules": e.get("why", []),
                                  "reasons": [f"{p.get('program')}: failed {', '.join(reasons)}" for p in progs][:1]
                                  if reasons else ["Every loaded program failed a check"],
                                  "checks": reasons})
                continue
            best = sorted(ok, key=lambda p: p.get("status") != STRONG)[0]
            for c in best.get("checks") or []:
                if c.get("result") in ("unknown", "deviation"):
                    to_verify.append(f"{c['criterion']}: {c.get('detail', '')}".rstrip(": "))
            cls = SCREENING_OPTION if best.get("status") == STRONG else VERIFY
        elif key in facts:
            to_verify.append(f"Approved policy facts are loaded for this lender's {lt}, but no rules to check the "
                             "case against: verify with the lender")
        else:
            to_verify.append(f"This lender's {lt} policy is not loaded in the app: verify with the lender"
                             if lt else "Lender policy not loaded: verify with the lender")
        if not progs and key not in facts and not e.get("product_listed"):
            to_verify.append(f"Product and lender-code availability for {lt or 'this loan'} to confirm")
        if e.get("needs_confirmation"):
            to_verify.append("The lender list marks availability or the product code as needing confirmation")
        prop = e.get("property")
        if prop and prop.get("status") != "listed":
            to_verify.append(prop["text"])
        if to_verify and cls == SCREENING_OPTION:
            cls = VERIFY
        if e.get("deviation"):
            cls = DEVIATION
            to_verify.append("Credit deviation approval from the lender")
        shown.append({"lender": e["lender"], "class": cls, "categories": e.get("categories", []),
                      "programs": e.get("programs", []), "lists": e.get("lists", []), "why": why,
                      "met_property": prop["text"] if prop and prop.get("status") == "listed" else "",
                      "to_verify": list(dict.fromkeys(to_verify)), "notes": e.get("notes", []),
                      "by_list": e.get("by_list", {}), "rule_lists": e.get("rule_lists", {}),
                      "loaded": bool(progs)})
    shown.sort(key=lambda l: (CLASSES.index(l["class"]), -len(l["why"]), l["lender"].lower()))
    out = {k: v for k, v in res.items() if k not in ("lenders",)}
    out["lenders"] = shown
    out["groups"] = {c: [l["lender"] for l in shown if l["class"] == c] for c in CLASSES}
    out["not_shown"] = not_shown + [{"lender": x["lender"], "rules": [], "reasons": x["reasons"], "checks": []}
                                    for x in res.get("excluded") or []]
    out.pop("excluded", None)
    out.update(panels(out, case))
    return out


# ---------------------------------------------------------------------------------------------- what partners see
FOUND, CLEAR, NOT_KNOWN = "Found", "None found", "Not known"


def _yn_status(v) -> str:
    return FOUND if v is True else CLEAR if v is False else NOT_KNOWN


def panels(block: dict, case: dict) -> dict:
    """The parts of the screening card built from the block and the case (LENDER_RULES_PROMPT.md Stage 4), in code:
        cibil_call_panel  when the CIBIL Call rules matched: the band, the adverse issues found, six checks with their
                    status, and the CIBIL Call lenders with their floors
        special     each special requirement rule that matched (BT, OD): its lenders, product names and conditions
        age         the applicant's and co-applicant's age warnings, and each loaded program's longest tenure"""
    from app.rag.eligibility import num, unknown_answer
    fact = screening_eval.facts(case, block.get("loan_type") or "")
    rules = {r["key"]: r for r in block.get("rules") or []}
    out = {}
    if block.get("cibil_call"):
        od6 = screening_eval._count(case.get("overdue_6m"))
        dpd6 = None if unknown_answer(case.get("max_dpd_6m")) else num(case.get("max_dpd_6m"))
        checks = [
            {"name": "DPD history", "status": _yn_status(fact["has_dpd"]),
             "detail": "Last 6 months and earlier" if "dpd_older" in case else "Last 6 months only (earlier not asked)"},
            {"name": "Highest DPD (last 6 months)", "status": NOT_KNOWN if dpd6 is None and od6 != 0 else
             CLEAR if not dpd6 else FOUND, "detail": f"{int(dpd6)} days" if dpd6 else ""},
            {"name": "Date of the last DPD", "status": NOT_KNOWN, "detail": "From the CIBIL report"},
            {"name": "Active overdue", "status": _yn_status(fact["active_overdue"]), "detail": ""},
            {"name": "Settlement / write-off", "status": _yn_status(fact["settled_or_written_off"]), "detail": ""},
            {"name": "Repayment track (6 / 12 months)",
             "status": NOT_KNOWN if od6 is None else FOUND if od6 > 0 else CLEAR,
             "detail": (f"{int(od6)} late or bounced in 6 months; " if od6 else "") + "12 months from the CIBIL report"},
        ]
        issues = [label for key, label in (("has_dpd", "DPD in the credit history"), ("active_overdue", "Active overdue"),
                                            ("settled_or_written_off", "Settled or written-off account"),
                                            ("emi_bounce", "EMI or cheque bounce")) if fact.get(key) is True]
        call = []
        for l in block.get("lenders") or []:
            row = next((v for k, v in (l.get("by_list") or {}).items() if k.startswith("CIBIL Call")), None)
            if row is not None:
                call.append({"lender": l["lender"], "class": l["class"], "program": row["program"],
                             "floor": f"CIBIL {row['min_cibil']}+" if row.get("min_cibil") else
                             "No floor in the source list", "note": row["note"]})
        out["cibil_call_panel"] = {"band": block.get("band"), "issues": issues, "checks": checks, "lenders": call}
    special = []
    for key, r in rules.items():
        if r.get("category") != "SPECIAL" or r.get("outcome") != "match":
            continue
        rows = []
        for l in block.get("lenders") or []:
            for name in (l.get("rule_lists") or {}).get(key, []):
                d = (l.get("by_list") or {}).get(name) or {}
                parts = [d.get("condition"), d.get("note"),
                         f"CIBIL {d['min_cibil']}+" if d.get("min_cibil") else "",
                         "Availability requires confirmation" if d.get("confirm") and
                         "requires confirmation" not in (d.get("condition") or "") else ""]
                rows.append({"lender": l["lender"], "class": l["class"], "product": d.get("program", ""),
                             "condition": "; ".join(x for x in parts if x)})
        special.append({"rule": r["name"], "lenders": rows})
    if special:
        out["special"] = special
    warnings = {k: rules[k]["met"] for k in ("AGE_APPLICANT", "AGE_COAPPLICANT") if rules.get(k, {}).get("outcome") == "match"}
    if warnings:
        out["age"] = {"applicant": bool(warnings.get("AGE_APPLICANT")),
                      "coapplicant": bool(warnings.get("AGE_COAPPLICANT")),
                      "tenure": longest_tenures(block.get("loan_type") or "", fact.get("applicant_age"))}
    return out


def longest_tenures(loan_type: str, age) -> List[dict]:
    """Each loaded program's longest tenure at this age: its maximum age at maturity less the age, capped by the
    program's own longest tenure. Only programs that state a maximum age at maturity (nothing is assumed)."""
    if not loan_type or age is None:
        return []
    from app.rag.policies import programs_for
    out = []
    for p in programs_for(loan_type):
        if p.age_max_at_maturity is None:
            continue
        years = p.age_max_at_maturity - age
        cap = p.tenure_max_months / 12 if p.tenure_max_months else p.tenure_years
        if cap:
            years = min(years, cap)
        out.append({"lender": p.lender, "program": p.name, "years": max(0, int(years)),
                    "basis": f"age {p.age_max_at_maturity:g} at maturity" + (f", up to {cap:g} years" if cap else "")})
    return sorted(out, key=lambda x: -x["years"])


def for_result(case: dict, comparison: Optional[List[dict]] = None) -> Optional[dict]:
    """The screening block for a New Chat recommendation (workflow._finish). off: None and nothing runs; shadow: it
    runs and is logged, and None comes back (nothing on screen changes); admin / on: the block, which the way out
    (for_user) gives to the right people. Never breaks a recommendation."""
    m = mode()
    if m == "off" or not case.get("loan_type"):
        return None
    try:
        res = screen(case, comparison=comparison)
    except Exception:
        log.exception("Lender screening failed; the recommendation goes without it")
        return None
    return None if m == "shadow" else {**res, "mode": m}


def for_user(user: Optional[dict], block: Optional[dict]) -> Optional[dict]:
    """The block this user may see: admins see it in admin and on modes (with the lenders not shown and why);
    partners only in on mode and without the not-shown list; customers never (decision 11)."""
    if not isinstance(block, dict):
        return None
    from app.core import permissions
    from app.services.source_policy import is_admin
    if is_admin(user):
        return block
    if mode() != "on" or not permissions.allowed(user, "lender_screening"):
        return None
    return {k: v for k, v in block.items() if k != "not_shown"}


def _preview(item_type: str) -> Dict[str, dict]:
    out = active(item_type)
    for i in sorted(list_items(item_type, DRAFT), key=lambda i: i["id"]):
        out[i["key"]] = i
    return out


# ---------------------------------------------------------------------------------------------- Admin > Lender rules
def rule_activity(limit: int = 5000) -> Dict[str, dict]:
    """{rule key: {"last": when it last matched, "count": matches}} over the newest `limit` runs."""
    out: Dict[str, dict] = {}
    with closing(_conn()) as c:
        rows = c.execute("SELECT created, matched FROM sr_runs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    for r in rows:
        try:
            keys = json.loads(r["matched"] or "[]")
        except ValueError:
            continue
        for k in keys:
            a = out.setdefault(k, {"last": r["created"], "count": 0})
            a["count"] += 1
    return out


def name_check(body: dict) -> List[dict]:
    """Each row's lender name as the app reads it (canonical_lender): {"row", "written", "read_as", "known",
    "repeat_of"}. An unknown name still screens, under the name as written, but never meets that lender's loaded
    policy or bankers: the admin fixes the spelling or confirms it is a lender the app does not know yet."""
    from app.services.banker_directory import canonical_lender
    out, seen = [], {}
    for i, row in enumerate((body or {}).get("rows") or []):
        written = str((row or {}).get("lender") or "").strip()
        if not written:
            continue
        key, shown = screening_eval._key(written)
        known = canonical_lender(written)[1]
        product = (row or {}).get("product") or ""
        slot = (key, product)
        out.append({"row": i + 1, "written": written, "read_as": shown, "known": known,
                    "repeat_of": seen.get(slot)})
        seen.setdefault(slot, i + 1)
    return out


def recent_runs(limit: int = 50, offset: int = 0) -> List[dict]:
    """The newest screening runs (no case answers are stored, so none are shown)."""
    with closing(_conn()) as c:
        rows = c.execute("SELECT * FROM sr_runs ORDER BY id DESC LIMIT ? OFFSET ?", (limit, offset)).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        for k, empty in (("matched", []), ("details", {})):
            try:
                d[k] = json.loads(d.get(k) or json.dumps(empty))
            except ValueError:
                d[k] = empty
        out.append(d)
    return out


def _log_run(res: dict) -> None:
    """Rule keys, lender names, classes and the names of failed checks: never a case's answers."""
    details = {"rules": {r["key"]: r["outcome"] for r in res.get("rules") or []},
               "classes": {l["lender"]: l["class"] for l in res.get("lenders") or []},
               "not_shown": {n["lender"]: n.get("checks") or [] for n in res.get("not_shown") or []}}
    try:
        with closing(_conn()) as c:
            c.execute("INSERT INTO sr_runs(created, mode, loan_type, matched, lenders, details) VALUES (?,?,?,?,?,?)",
                      (_now(), mode(), res.get("loan_type") or "",
                       json.dumps([r["key"] for r in res["rules"] if r["outcome"] == "match"]), len(res["lenders"]),
                       json.dumps(details, ensure_ascii=False)))
            c.commit()
    except Exception as e:                       # the log never stops a screen
        log.warning("screening run not logged: %s", e)
