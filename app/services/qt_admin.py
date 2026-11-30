"""Admin Console > Loan management > Customer input templates (CUSTOMER_TEMPLATES_PROMPT.md section 4, stage 3).

What admins change without a code change: a question's wording, help, options, validation, translations and
whether it is active; a template's sections, their order, titles and conditions; each item's order, condition,
required flag and label / option overrides; new questions and new sections.

What stays code (shown read-only): the engine minimum (min_keys), the derive steps, the fixed profile, the loan type.

Edits go to a draft version (one per template); publishing makes it the current version. Published versions are
never changed, so a case keeps the version it started on. Every change is logged (accounts.log by the API).
"""
import json
import re
from contextlib import closing
from datetime import datetime, timezone
from typing import Dict, List, Optional

from app.rag.qtemplates import conditions, engine_keys, seed
from app.services import question_templates as qt

KEY_RE = re.compile(r"^[a-z][a-z0-9_]{1,59}$")
LANGS = ("hi", "mr")
MAX_SECTIONS, MAX_ITEMS = 60, 400


class TemplateError(Exception):
    def __init__(self, message: str, code: int = 400):
        super().__init__(message)
        self.code = code


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _clear():
    from app.rag.qtemplates import flow
    flow.clear_cache()


def _versions(c, category: str) -> List[dict]:
    return [dict(r) for r in c.execute("SELECT id, category, version, status, change_note, created, created_by, "
                                       "published, published_by FROM qt_template_versions WHERE category=? "
                                       "ORDER BY version DESC", (category,))]


def _snapshot(c, category: str, version: int) -> Optional[dict]:
    r = c.execute("SELECT snapshot FROM qt_template_versions WHERE category=? AND version=?",
                  (category, version)).fetchone()
    return json.loads(r["snapshot"]) if r else None


def _draft_row(c, category: str):
    return c.execute("SELECT * FROM qt_template_versions WHERE category=? AND status='draft'", (category,)).fetchone()


def _stats(snap: dict) -> dict:
    keys, cond = [], 0
    for s in snap.get("sections") or []:
        cond += 1 if s.get("when") else 0
        for it in s["items"]:
            keys.append(it["key"])
            cond += 1 if it.get("when") else 0
    uniq = set(keys)
    used = sum(1 for k in uniq if engine_keys.used_in_calculations(k))
    common = {it["key"] for s in snap.get("sections") or [] if s["key"] in ("customer", "salaried", "business",
                                                                            "professional", "documents")
              for it in s["items"]}
    return {"questions": len(uniq), "conditions": cond, "used_in_calculations": used,
            "information_only": len(uniq) - used, "common": len(common)}


# ------------------------------------------------------------------ templates
def overview() -> List[dict]:
    out = []
    with closing(qt._conn()) as c:
        for t in c.execute("SELECT * FROM qt_templates ORDER BY title").fetchall():
            t = dict(t)
            snap = _snapshot(c, t["category"], t["current_version"]) if t["current_version"] else None
            draft = _draft_row(c, t["category"])
            out.append({**t, **(_stats(snap) if snap else {}), "draft_version": draft["version"] if draft else None})
    return out


def template(category: str) -> dict:
    """The current published version, the draft (if any), the version list, and what is read-only."""
    with closing(qt._conn()) as c:
        t = c.execute("SELECT * FROM qt_templates WHERE category=?", (category,)).fetchone()
        if t is None:
            raise TemplateError("Template not found.", 404)
        t = dict(t)
        current = _snapshot(c, category, t["current_version"]) if t["current_version"] else None
        d = _draft_row(c, category)
        versions = _versions(c, category)
    from app.rag.qtemplates import derive
    base = current or (json.loads(d["snapshot"]) if d else {})
    return {**t, "current": current, "draft": json.loads(d["snapshot"]) if d else None,
            "draft_version": d["version"] if d else None, "versions": versions,
            "read_only": {"min_keys": base.get("min_keys"), "derive": base.get("derive"),
                          "derived_keys": sorted({k for n in base.get("derive") or [] for k in derive.PROVIDES.get(n, ())}),
                          "profile": base.get("profile"), "loan_type": t["loan_type"]}}


def _known_keys() -> set:
    return set(qt.library()) | engine_keys.derived_keys() | {"profile", "loan_type"}


def validate_sections(sections, library: Optional[Dict[str, dict]] = None) -> List[dict]:
    """Check an edited section list and return it cleaned. Raises TemplateError naming the problem."""
    lib = library if library is not None else qt.library()
    known = set(lib) | engine_keys.derived_keys() | {"profile", "loan_type"}
    if not isinstance(sections, list) or not sections:
        raise TemplateError("A template needs at least one section.")
    if len(sections) > MAX_SECTIONS:
        raise TemplateError(f"Up to {MAX_SECTIONS} sections.")
    out, skeys, total = [], set(), 0
    for i, s in enumerate(sections, 1):
        key = str(s.get("key") or "").strip()
        title = str(s.get("title") or "").strip()[:120]
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,40}", key):          # "customer", "A", "A_customer"
            raise TemplateError(f"Section {i}: give it a short id (letters, digits, _).")
        if key in skeys:
            raise TemplateError(f"Section id '{key}' is used twice.")
        if not title:
            raise TemplateError(f"Section '{key}': give it a title.")
        skeys.add(key)
        try:
            conditions.validate(s.get("when"), known)
        except conditions.ConditionError as e:
            raise TemplateError(f"Section '{title}': {e}")
        items = []
        for j, it in enumerate(s.get("items") or [], 1):
            k = str(it.get("key") or "")
            if k not in lib:
                raise TemplateError(f"Section '{title}', item {j}: no question with key '{k}' in the library.")
            try:
                conditions.validate(it.get("when"), known)
            except conditions.ConditionError as e:
                raise TemplateError(f"Section '{title}', '{lib[k]['label']}': {e}")
            clean = {"key": k, "when": it.get("when") or None, "required": bool(it.get("required"))}
            if it.get("label"):
                clean["label"] = str(it["label"]).strip()[:200]
            if it.get("options"):
                clean["options"] = _clean_options(it["options"])
            items.append(clean)
        total += len(items)
        out.append({"key": key, "title": title, "when": s.get("when") or None, "items": items})
    if total > MAX_ITEMS:
        raise TemplateError(f"Up to {MAX_ITEMS} questions in a template.")
    return out


def _clean_options(options) -> List[dict]:
    if not isinstance(options, list) or not options:
        raise TemplateError("Options must be a non-empty list.")
    out = []
    for o in options:
        if isinstance(o, str):
            o = {"label": o, "value": o}
        label, value = str(o.get("label") or "").strip()[:120], str(o.get("value") or o.get("label") or "").strip()[:120]
        if not label:
            raise TemplateError("Every option needs a label.")
        out.append({"label": label, "value": value})
    if len({o["label"] for o in out}) != len(out):
        raise TemplateError("Two options have the same label.")
    return out


def save_draft(category: str, sections, actor: str, note: str = "", title: Optional[str] = None) -> dict:
    """Create or update the template's draft from edited sections (min keys, derive steps and the profile are
    carried from the current version: they are code)."""
    clean = validate_sections(sections)
    with closing(qt._conn()) as c:
        t = c.execute("SELECT * FROM qt_templates WHERE category=?", (category,)).fetchone()
        if t is None:
            raise TemplateError("Template not found.", 404)
        base = _snapshot(c, category, t["current_version"]) if t["current_version"] else None
        d = _draft_row(c, category)
        if base is None and d is not None:
            base = json.loads(d["snapshot"])
        snap = {"category": category, "loan_type": t["loan_type"], "title": (title or base.get("title") or t["title"])[:120],
                "profile": base.get("profile"), "min_keys": base.get("min_keys") or [], "derive": base.get("derive") or [],
                "sections": clean}
        if d:
            c.execute("UPDATE qt_template_versions SET snapshot=?, change_note=?, created=?, created_by=? WHERE id=?",
                      (json.dumps(snap, ensure_ascii=False), (note or "")[:500], _now(), actor, d["id"]))
            ver = d["version"]
        else:
            ver = (c.execute("SELECT COALESCE(MAX(version), 0) FROM qt_template_versions WHERE category=?",
                             (category,)).fetchone()[0] or 0) + 1
            c.execute("INSERT INTO qt_template_versions(category, version, snapshot, status, change_note, source, "
                      "created, created_by) VALUES (?,?,?,?,?,?,?,?)",
                      (category, ver, json.dumps(snap, ensure_ascii=False), "draft", (note or "")[:500], "admin",
                       _now(), actor))
        c.commit()
    return {"version": ver, "draft": snap}


def discard_draft(category: str) -> bool:
    with closing(qt._conn()) as c:
        n = c.execute("DELETE FROM qt_template_versions WHERE category=? AND status='draft'", (category,)).rowcount
        c.commit()
    return bool(n)


def publish(category: str, actor: str, note: str = "") -> dict:
    """The draft becomes the current version. The publish checks (stage 4) run first and block a broken draft."""
    from app.services import qt_checks, qt_preview
    with closing(qt._conn()) as c:
        d = _draft_row(c, category)
        if d is None:
            raise TemplateError("There is no draft to publish.", 409)
        snap = json.loads(d["snapshot"])
    validate_sections(snap["sections"])
    lib = qt.library()
    problems = qt_checks.blocking(snap, lib) + qt_preview.blocking(snap, lib)     # paths, then saved scenarios
    if problems:
        raise TemplateError("Fix these before publishing: " + "; ".join(problems[:8]), 409)
    with closing(qt._conn()) as c:
        c.execute("UPDATE qt_template_versions SET status='published', published=?, published_by=?, "
                  "change_note=COALESCE(NULLIF(?, ''), change_note) WHERE id=?", (_now(), actor, note, d["id"]))
        c.execute("UPDATE qt_templates SET current_version=?, title=?, updated=?, updated_by=? WHERE category=?",
                  (d["version"], snap.get("title"), _now(), actor, category))
        c.commit()
    _clear()
    return {"category": category, "version": d["version"]}


def set_status(category: str, status: str, actor: str) -> dict:
    if status not in ("published", "inactive"):
        raise TemplateError("Status must be active (published) or inactive.")
    with closing(qt._conn()) as c:
        t = c.execute("SELECT current_version FROM qt_templates WHERE category=?", (category,)).fetchone()
        if t is None:
            raise TemplateError("Template not found.", 404)
        if status == "published" and not t["current_version"]:
            raise TemplateError("Publish a version before activating it.", 409)
        c.execute("UPDATE qt_templates SET status=?, updated=?, updated_by=? WHERE category=?",
                  (status, _now(), actor, category))
        c.commit()
    _clear()
    return {"category": category, "status": status}


def duplicate(category: str, new_category: str, title: str, loan_type: str, actor: str) -> dict:
    """A copy as a new, inactive template with its own loan type, as a draft to edit. Its answers are information
    only until the engine has rules for that loan type."""
    if not KEY_RE.match(new_category):
        raise TemplateError("Give the copy an id: lower-case letters, digits and _.")
    loan_type = (loan_type or "").strip()[:60]
    if not loan_type or not title.strip():
        raise TemplateError("Give the copy a title and a loan type.")
    with closing(qt._conn()) as c:
        t = c.execute("SELECT * FROM qt_templates WHERE category=?", (category,)).fetchone()
        if t is None:
            raise TemplateError("Template not found.", 404)
        if c.execute("SELECT 1 FROM qt_templates WHERE category=? OR loan_type=?", (new_category, loan_type)).fetchone():
            raise TemplateError("That id or loan type is already used.", 409)
        snap = _snapshot(c, category, t["current_version"])
        snap = {**snap, "category": new_category, "loan_type": loan_type, "title": title.strip()[:120]}
        now = _now()
        c.execute("INSERT INTO qt_templates(category, loan_type, title, status, current_version, created, updated, "
                  "updated_by) VALUES (?,?,?,?,?,?,?,?)", (new_category, loan_type, snap["title"], "inactive", None,
                                                           now, now, actor))
        c.execute("INSERT INTO qt_template_versions(category, version, snapshot, status, change_note, source, created, "
                  "created_by) VALUES (?,?,?,?,?,?,?,?)",
                  (new_category, 1, json.dumps(snap, ensure_ascii=False), "draft", f"Copy of {category}", "admin", now,
                   actor))
        c.commit()
    return {"category": new_category}


def delete(category: str) -> dict:
    """Only a template that was never published (a copy still in draft) can be deleted; others are deactivated."""
    with closing(qt._conn()) as c:
        if c.execute("SELECT 1 FROM qt_template_versions WHERE category=? AND status='published'",
                     (category,)).fetchone():
            raise TemplateError("A published template cannot be deleted (cases use it). Deactivate it instead.", 409)
        n = c.execute("DELETE FROM qt_templates WHERE category=?", (category,)).rowcount
        c.execute("DELETE FROM qt_template_versions WHERE category=?", (category,))
        c.commit()
    if not n:
        raise TemplateError("Template not found.", 404)
    return {"deleted": category}


# ------------------------------------------------------------------ the question library
def _usage(c) -> Dict[str, List[str]]:
    """{key: [template titles using it in their current or draft version]}."""
    out: Dict[str, set] = {}
    for r in c.execute("SELECT v.category, v.snapshot, t.title FROM qt_template_versions v JOIN qt_templates t "
                       "ON t.category=v.category WHERE v.status='draft' OR v.version=t.current_version"):
        snap = json.loads(r["snapshot"])
        for s in snap.get("sections") or []:
            for it in s["items"]:
                out.setdefault(it["key"], set()).add(r["title"])
    return {k: sorted(v) for k, v in out.items()}


def _answered_anywhere(c, key: str) -> bool:
    return c.execute("SELECT 1 FROM qt_answer_history WHERE key=? LIMIT 1", (key,)).fetchone() is not None


def library(q: str = "", include_inactive: bool = True) -> List[dict]:
    lib = qt.library(include_inactive)
    with closing(qt._conn()) as c:
        usage = _usage(c)
        tr: Dict[str, dict] = {}
        for r in c.execute("SELECT * FROM qt_translations"):
            tr.setdefault(r["key"], {})[r["lang"]] = {"label": r["label"], "help": r["help"],
                                                      "option_labels": json.loads(r["option_labels"]) if r["option_labels"] else None}
    feeds = engine_keys.feeds()
    ql = q.strip().lower()
    out = []
    for k, item in sorted(lib.items(), key=lambda x: x[1]["label"].lower()):
        if ql and ql not in k and ql not in item["label"].lower():
            continue
        out.append({**item, "used_in": usage.get(k, []), "translations": tr.get(k, {}),
                    "used_in_calculations": engine_keys.used_in_calculations(k), "feeds": feeds.get(k, [])})
    return out


def save_question(data: dict, actor: str, create: bool) -> dict:
    key = str(data.get("key") or "").strip()
    if not KEY_RE.match(key):
        raise TemplateError("The key must be lower-case letters, digits and _ (it can never change later).")
    type_ = data.get("type")
    if type_ not in seed.TYPES:
        raise TemplateError("Unknown question type.")
    label = str(data.get("label") or "").strip()[:200]
    if not label:
        raise TemplateError("Give the question a label.")
    options = data.get("options")
    if type_ in ("single", "multi"):
        options = _clean_options(options)
    elif type_ == "yes_no":
        options = [{"label": o, "value": o} for o in seed.YN]
    elif type_ == "ynd":
        options = [{"label": o, "value": o} for o in seed.YND]
    elif type_ == "doc":
        options = [{"label": o, "value": o} for o in seed.DOC]
    else:
        options = None
    validation = data.get("validation") or None
    if validation is not None and not isinstance(validation, dict):
        raise TemplateError("Validation must be an object (min, max, pattern, message).")
    if validation and validation.get("pattern"):
        try:
            re.compile(validation["pattern"])
        except re.error:
            raise TemplateError("The validation pattern is not a valid regular expression.")
    now = _now()
    with closing(qt._conn()) as c:
        row = c.execute("SELECT * FROM qt_questions WHERE key=?", (key,)).fetchone()
        if create and row is not None:
            raise TemplateError("A question with that key exists.", 409)
        if not create and row is None:
            raise TemplateError("Question not found.", 404)
        if row is not None and row["type"] != type_ and (_usage(c).get(key) or _answered_anywhere(c, key)):
            raise TemplateError("The type cannot change: templates or cases use this question. Add a new question.",
                                409)
        if row is not None and row["personal"] and not data.get("personal", True):
            raise TemplateError("A personal question stays personal (its answers must never reach a model).", 409)
        vals = (type_, label, (data.get("help") or None), (data.get("placeholder") or None),
                json.dumps(options, ensure_ascii=False) if options else None,
                json.dumps(validation) if validation else None, data.get("period") or None,
                1 if data.get("personal") else 0, 0 if data.get("active") is False else 1)
        if create:
            c.execute("INSERT INTO qt_questions(type, label, help, placeholder, options, validation, period, personal, "
                      "active, key, created, updated, updated_by) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      (*vals, key, now, now, actor))
        else:
            c.execute("UPDATE qt_questions SET type=?, label=?, help=?, placeholder=?, options=?, validation=?, period=?, "
                      "personal=?, active=?, updated=?, updated_by=? WHERE key=?", (*vals, now, actor, key))
        c.commit()
    _clear()
    return qt.library()[key]


def delete_question(key: str) -> dict:
    """Only a question no template uses and no case answered can be deleted; otherwise deactivate it."""
    with closing(qt._conn()) as c:
        if _usage(c).get(key) or _answered_anywhere(c, key) or key in seed.LIBRARY:
            raise TemplateError("This question is used (or part of the 9PAISA set): deactivate it instead.", 409)
        n = c.execute("DELETE FROM qt_questions WHERE key=?", (key,)).rowcount
        c.execute("DELETE FROM qt_translations WHERE key=?", (key,))
        c.commit()
    if not n:
        raise TemplateError("Question not found.", 404)
    _clear()
    return {"deleted": key}


def save_translation(key: str, lang: str, label: str, help: str, option_labels, actor: str) -> dict:
    if lang not in LANGS:
        raise TemplateError("Translations are Hindi (hi) or Marathi (mr).")
    lib = qt.library()
    if key not in lib:
        raise TemplateError("Question not found.", 404)
    if option_labels is not None:
        n = len(lib[key].get("options") or [])
        if not isinstance(option_labels, list) or len(option_labels) != n:
            raise TemplateError(f"Give one translated label per option ({n}).")
    with closing(qt._conn()) as c:
        c.execute("INSERT INTO qt_translations(key, lang, label, help, option_labels, updated, updated_by) "
                  "VALUES (?,?,?,?,?,?,?) ON CONFLICT(key, lang) DO UPDATE SET label=excluded.label, "
                  "help=excluded.help, option_labels=excluded.option_labels, updated=excluded.updated, "
                  "updated_by=excluded.updated_by",
                  (key, lang, (label or "").strip()[:200] or None, (help or "").strip()[:500] or None,
                   json.dumps(option_labels, ensure_ascii=False) if option_labels else None, _now(), actor))
        c.commit()
    _clear()
    return {"key": key, "lang": lang}
