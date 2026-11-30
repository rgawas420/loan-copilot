"""Storage of the editable customer input templates (CUSTOMER_TEMPLATES_PROMPT.md sections 2-3).

Tables (main database: SQLite file or Postgres, additive only):
  qt_questions          the library: one row per key (type, label, options, validation, personal, active)
  qt_translations       hi / mr labels per key (one key for every language)
  qt_templates          one row per loan category: status, current published version
  qt_template_versions  an immutable JSON snapshot per version (sections, items, conditions, min keys, derive steps)
  qt_answer_history     who changed which answer of a case, when (personal keys masked)
  qt_scenarios          saved preview scenarios: re-run before every publish (must ask / must stay hidden)

The seed (app/rag/qtemplates/seed.py, from 9PAISA.pdf) is loaded once as version 1 of every template; running it
again changes nothing (a published version is never rewritten). QUESTION_TEMPLATES (off / on) decides whether New
Chat uses these templates; with off, nothing here is read by the chat.
"""
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from typing import Dict, List, Optional

from app.core.config import get_settings
from app.services import db

SCHEMA = """
CREATE TABLE IF NOT EXISTS qt_questions(key TEXT PRIMARY KEY, type TEXT NOT NULL, label TEXT NOT NULL,
    help TEXT, placeholder TEXT, options TEXT, validation TEXT, period TEXT, personal INTEGER NOT NULL DEFAULT 0,
    active INTEGER NOT NULL DEFAULT 1, created TEXT NOT NULL, updated TEXT NOT NULL, updated_by TEXT);
CREATE TABLE IF NOT EXISTS qt_translations(key TEXT NOT NULL, lang TEXT NOT NULL, label TEXT, help TEXT,
    option_labels TEXT, updated TEXT NOT NULL, updated_by TEXT, PRIMARY KEY(key, lang));
CREATE TABLE IF NOT EXISTS qt_templates(category TEXT PRIMARY KEY, loan_type TEXT NOT NULL, title TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'published', current_version INTEGER, created TEXT NOT NULL, updated TEXT NOT NULL,
    updated_by TEXT);
CREATE TABLE IF NOT EXISTS qt_template_versions(id INTEGER PRIMARY KEY AUTOINCREMENT, category TEXT NOT NULL,
    version INTEGER NOT NULL, snapshot TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'published', change_note TEXT,
    source TEXT, created TEXT NOT NULL, created_by TEXT, published TEXT, published_by TEXT,
    UNIQUE(category, version));
CREATE TABLE IF NOT EXISTS qt_answer_history(id INTEGER PRIMARY KEY AUTOINCREMENT, case_ref TEXT NOT NULL,
    user_id INTEGER, key TEXT NOT NULL, old_value TEXT, new_value TEXT, original TEXT, source TEXT, at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS qt_answer_history_case ON qt_answer_history(case_ref, id);
CREATE TABLE IF NOT EXISTS qt_scenarios(id INTEGER PRIMARY KEY AUTOINCREMENT, category TEXT NOT NULL, name TEXT NOT NULL,
    answers TEXT NOT NULL, must_ask TEXT, must_hide TEXT, created TEXT NOT NULL, created_by TEXT);
CREATE INDEX IF NOT EXISTS qt_scenarios_category ON qt_scenarios(category, id);
"""
STATUSES = ("draft", "published", "inactive")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _conn():
    pg = db.postgres()
    if pg is not None:
        return pg
    c = sqlite3.connect(get_settings().audit_db, timeout=db.BUSY_TIMEOUT_S)
    c.row_factory = sqlite3.Row
    return db.tune(c)


def is_on() -> bool:
    return str(get_settings().question_templates).strip().lower() in ("on", "true", "1", "yes")


def init_db(seed: bool = True):
    get_settings().audit_db.parent.mkdir(parents=True, exist_ok=True)
    with closing(_conn()) as c:
        c.executescript(SCHEMA)
        c.commit()
    if seed:
        load_seed()


def load_seed(actor: str = "seed") -> dict:
    """Store seed.build() as version 1 of each template and the library, where they do not exist yet. Returns
    {"questions": n added, "templates": n added}. Never changes a stored question or version."""
    from app.rag.qtemplates import seed
    data = seed.build()
    t, added_q, added_t = _now(), 0, 0
    with closing(_conn()) as c:
        have = {r["key"] for r in c.execute("SELECT key FROM qt_questions")}
        for key, q in data["library"].items():
            if key in have:
                continue
            c.execute("INSERT INTO qt_questions(key, type, label, help, placeholder, options, validation, period, "
                      "personal, active, created, updated, updated_by) VALUES (?,?,?,?,?,?,?,?,?,1,?,?,?)",
                      (key, q["type"], q["label"], q.get("help"), q.get("placeholder"),
                       json.dumps(q["options"], ensure_ascii=False) if q.get("options") else None,
                       json.dumps(q["validation"]) if q.get("validation") else None, q.get("period"),
                       1 if q.get("personal") else 0, t, t, actor))
            added_q += 1
        cats = {r["category"] for r in c.execute("SELECT category FROM qt_templates")}
        for tpl in data["templates"]:
            if tpl["category"] in cats:
                continue
            snap = {k: tpl[k] for k in ("category", "loan_type", "title", "profile", "sections", "min_keys", "derive")}
            c.execute("INSERT INTO qt_template_versions(category, version, snapshot, status, change_note, source, "
                      "created, created_by, published, published_by) VALUES (?,?,?,?,?,?,?,?,?,?)",
                      (tpl["category"], 1, json.dumps(snap, ensure_ascii=False), "published",
                       "Version 1 from 9PAISA.pdf", data["version"], t, actor, t, actor))
            c.execute("INSERT INTO qt_templates(category, loan_type, title, status, current_version, created, updated, "
                      "updated_by) VALUES (?,?,?,?,?,?,?,?)",
                      (tpl["category"], tpl["loan_type"], tpl["title"], "published", 1, t, t, actor))
            added_t += 1
        c.commit()
    return {"questions": added_q, "templates": added_t}


def _row_question(r) -> dict:
    d = dict(r)
    for k in ("options", "validation"):
        d[k] = json.loads(d[k]) if d.get(k) else None
    d["personal"], d["active"] = bool(d["personal"]), bool(d["active"])
    return d


def library(include_inactive: bool = True) -> Dict[str, dict]:
    with closing(_conn()) as c:
        rows = c.execute("SELECT * FROM qt_questions" + ("" if include_inactive else " WHERE active=1")).fetchall()
    return {r["key"]: _row_question(r) for r in rows}


def templates() -> List[dict]:
    with closing(_conn()) as c:
        return [dict(r) for r in c.execute("SELECT * FROM qt_templates ORDER BY title")]


def version(category: str, ver: Optional[int] = None) -> Optional[dict]:
    """A template version's snapshot (the published current one when ver is None), with its version number."""
    with closing(_conn()) as c:
        if ver is None:
            t = c.execute("SELECT current_version, status FROM qt_templates WHERE category=?", (category,)).fetchone()
            if t is None or t["current_version"] is None:
                return None
            ver = t["current_version"]
        r = c.execute("SELECT * FROM qt_template_versions WHERE category=? AND version=?", (category, ver)).fetchone()
    if r is None:
        return None
    snap = json.loads(r["snapshot"])
    snap["version"] = r["version"]
    return snap


def for_loan_type(loan_type: str) -> Optional[dict]:
    """The published template of a loan type (New Car / Used Car are the Car Loan template)."""
    lt = {"New Car": "Car Loan", "Used Car": "Car Loan"}.get(loan_type, loan_type)
    with closing(_conn()) as c:
        r = c.execute("SELECT category FROM qt_templates WHERE loan_type=? AND status='published'", (lt,)).fetchone()
    return version(r["category"]) if r else None


def translations_index() -> Dict[str, Dict[str, str]]:
    """{lang: {English text: translated text}} from the admins' Hindi / Marathi wording (Question library): each
    question's label and help, and its options in order. Read by app/rag/localise.py before the app's own catalogue,
    so an admin's wording wins. Template overrides of a label are translated through the library's own label only."""
    out: Dict[str, Dict[str, str]] = {"hi": {}, "mr": {}}
    lib = library()
    with closing(_conn()) as c:
        rows = c.execute("SELECT * FROM qt_translations").fetchall()
    for r in rows:
        q = lib.get(r["key"])
        if not q or r["lang"] not in out:
            continue
        m = out[r["lang"]]
        if r["label"]:
            m[q["label"].strip()] = r["label"]
        if r["help"] and q.get("help"):
            m[q["help"].strip()] = r["help"]
        labels = json.loads(r["option_labels"]) if r["option_labels"] else []
        for o, t in zip(q.get("options") or [], labels):
            if t:
                m.setdefault(o["label"].strip(), t)
    return out


def record_answer(case_ref: str, user_id: Optional[int], key: str, old, new, original=None, source: str = "form"):
    """One line of a case's answer history. Personal keys are stored masked (the case itself keeps the value)."""
    lib = library()
    personal = bool(lib.get(key, {}).get("personal"))
    mask = lambda v: None if v in (None, "") else ("•••" if personal else str(v)[:500])      # noqa: E731
    with closing(_conn()) as c:
        c.execute("INSERT INTO qt_answer_history(case_ref, user_id, key, old_value, new_value, original, source, at) "
                  "VALUES (?,?,?,?,?,?,?,?)", (case_ref, user_id, key, mask(old), mask(new),
                                               None if personal else (str(original)[:500] if original else None),
                                               source, _now()))
        c.commit()


def answer_history(case_ref: str) -> List[dict]:
    with closing(_conn()) as c:
        return [dict(r) for r in c.execute("SELECT * FROM qt_answer_history WHERE case_ref=? ORDER BY id", (case_ref,))]
