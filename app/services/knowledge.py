"""9paisa Knowledge Series (PARTNER_TOOLS_PROMPT.md Stage 2): short loan lessons, written and approved by admins.

Tables (main database: SQLite file or Postgres, additive only):
  kn_lessons    one row per lesson: slug, topic, level, calculator links, order, status, the published snapshot
  kn_texts      the working text per language (en, hi, mr): title, summary, body (Markdown)
  kn_versions   every approval: an immutable snapshot of the lesson as it was published

Admins edit the working text; readers only ever see the last approved snapshot, so an edit is invisible until it is
approved again. Status: draft (never published), published, hidden (withdrawn; its last snapshot is kept), deleted
(a draft removed by an admin: kept as a marker so the starter set does not bring it back). The
starter lessons (app/rag/knowledge_seed.py) are loaded once as drafts; a stored lesson is never overwritten.

TOOL_KNOWLEDGE: off (nothing here is read), admin (admins write and preview), on (everyone reads published lessons).
No model call anywhere: the lessons are written by people."""
import json
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from typing import Dict, List, Optional

from app.core.config import get_settings
from app.services import db

SCHEMA = """
CREATE TABLE IF NOT EXISTS kn_lessons(id INTEGER PRIMARY KEY AUTOINCREMENT, slug TEXT NOT NULL UNIQUE,
    topic TEXT NOT NULL, level TEXT NOT NULL, tools TEXT NOT NULL DEFAULT '[]', sort INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'draft', version INTEGER NOT NULL DEFAULT 0, published TEXT,
    created TEXT NOT NULL, created_by TEXT, updated TEXT NOT NULL, updated_by TEXT,
    published_at TEXT, published_by TEXT);
CREATE TABLE IF NOT EXISTS kn_texts(lesson_id INTEGER NOT NULL, lang TEXT NOT NULL, title TEXT NOT NULL,
    summary TEXT NOT NULL DEFAULT '', body TEXT NOT NULL, updated TEXT NOT NULL, updated_by TEXT,
    PRIMARY KEY(lesson_id, lang));
CREATE TABLE IF NOT EXISTS kn_versions(id INTEGER PRIMARY KEY AUTOINCREMENT, lesson_id INTEGER NOT NULL,
    version INTEGER NOT NULL, snapshot TEXT NOT NULL, published_at TEXT NOT NULL, published_by TEXT,
    UNIQUE(lesson_id, version));
"""
LANGS = ("en", "hi", "mr")
LEVELS = ("Basic", "Advanced")
STATUSES = ("draft", "published", "hidden", "deleted")
CALCULATORS = ("emi", "foir", "ltv", "dscr")
LOANS_ONLY = "This series covers loans only."
# Searches for these are outside the series (it is about loans): shown the notice when nothing matches.
_OFF_TOPIC = re.compile(r"\b(stocks?|share market|shares|equity|mutual funds?|sip|crypto\w*|bitcoin|forex|trading|"
                        r"insurance (polic\w*|plans?)|life insurance|term plan|itr filing|file (my |an )?itr|"
                        r"tax filing|gst filing)\b", re.I)


class LessonError(ValueError):
    """The lesson cannot be saved: problems is one sentence per field."""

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
    """off / admin / on (TOOL_KNOWLEDGE)."""
    from app.services import tool_settings
    v = (tool_settings.get("tool_knowledge") or "off").strip().lower()
    return v if v in ("off", "admin", "on") else "off"


def init_db(seed: bool = True):
    get_settings().audit_db.parent.mkdir(parents=True, exist_ok=True)
    with closing(_conn()) as c:
        c.executescript(SCHEMA)
        c.commit()
    if seed:
        load_seed()


def load_seed(actor: str = "seed") -> int:
    """Store the starter lessons that are not stored yet, as drafts (English only). Returns how many were added."""
    from app.rag import knowledge_seed
    t, added = _now(), 0
    with closing(_conn()) as c:
        have = {r["slug"] for r in c.execute("SELECT slug FROM kn_lessons")}
        top = c.execute("SELECT MAX(sort) AS m FROM kn_lessons").fetchone()["m"] or 0
        for i, l in enumerate(knowledge_seed.LESSONS, 1):
            if l["slug"] in have:
                continue
            row = c.execute("INSERT INTO kn_lessons(slug, topic, level, tools, sort, status, created, created_by, updated,"
                            " updated_by) VALUES (?,?,?,?,?,?,?,?,?,?) RETURNING id",
                            (l["slug"], l["topic"], l["level"], json.dumps(l["tools"]), top + i * 10, "draft", t, actor,
                             t, actor)).fetchone()
            c.execute("INSERT INTO kn_texts(lesson_id, lang, title, summary, body, updated, updated_by) "
                      "VALUES (?,?,?,?,?,?,?)", (row["id"], "en", l["title"], l["summary"], l["body"], t, actor))
            added += 1
        c.commit()
    return added


# ------------------------------------------------------------------ reading
def _texts(c, lesson_id: int) -> Dict[str, dict]:
    return {r["lang"]: {"title": r["title"], "summary": r["summary"], "body": r["body"], "updated": r["updated"],
                        "updated_by": r["updated_by"]}
            for r in c.execute("SELECT * FROM kn_texts WHERE lesson_id=?", (lesson_id,))}


def _snapshot(row, texts: Dict[str, dict]) -> dict:
    return {"slug": row["slug"], "topic": row["topic"], "level": row["level"], "tools": json.loads(row["tools"] or "[]"),
            "texts": {lang: {k: v[k] for k in ("title", "summary", "body")} for lang, v in texts.items()}}


def _admin_view(c, row) -> dict:
    texts = _texts(c, row["id"])
    published = json.loads(row["published"]) if row["published"] else None
    working = _snapshot(row, texts)
    changed = published is not None and {k: working[k] for k in ("topic", "level", "tools", "texts")} != \
        {k: published[k] for k in ("topic", "level", "tools", "texts")}
    return {"id": row["id"], "slug": row["slug"], "topic": row["topic"], "level": row["level"],
            "tools": working["tools"], "sort": row["sort"], "status": row["status"], "version": row["version"],
            "changed": changed, "texts": texts, "languages": sorted(texts),
            "created": row["created"], "created_by": row["created_by"], "updated": row["updated"],
            "updated_by": row["updated_by"], "published_at": row["published_at"], "published_by": row["published_by"]}


def list_admin() -> List[dict]:
    with closing(_conn()) as c:
        return [_admin_view(c, r) for r in c.execute("SELECT * FROM kn_lessons WHERE status <> 'deleted' "
                                                      "ORDER BY sort, id").fetchall()]


def get_admin(lesson_id: int) -> Optional[dict]:
    with closing(_conn()) as c:
        row = c.execute("SELECT * FROM kn_lessons WHERE id=? AND status <> 'deleted'", (lesson_id,)).fetchone()
        return _admin_view(c, row) if row else None


def versions(lesson_id: int) -> List[dict]:
    with closing(_conn()) as c:
        return [{"version": r["version"], "published_at": r["published_at"], "published_by": r["published_by"],
                 "snapshot": json.loads(r["snapshot"])}
                for r in c.execute("SELECT * FROM kn_versions WHERE lesson_id=? ORDER BY version DESC", (lesson_id,))]


def _in_lang(snap: dict, lang: Optional[str]) -> dict:
    """The snapshot's text in the reader's language when it has one, else English (never half of each)."""
    texts = snap["texts"]
    use = lang if lang in texts and texts[lang].get("title") and texts[lang].get("body") else "en"
    t = texts.get(use) or next(iter(texts.values()))
    return {"slug": snap["slug"], "topic": snap["topic"], "level": snap["level"], "tools": snap["tools"],
            "title": t["title"], "summary": t.get("summary", ""), "body": t["body"], "lang": use}


def public_list(lang: Optional[str] = None, q: str = "") -> dict:
    """Published lessons, in order, in the reader's language (without bodies); q filters by words in any language."""
    from app.rag import knowledge_seed
    q = " ".join((q or "").split())[:100]
    words = [w.lower() for w in q.split()]
    out = []
    with closing(_conn()) as c:
        for r in c.execute("SELECT published FROM kn_lessons WHERE status='published' ORDER BY sort, id").fetchall():
            snap = json.loads(r["published"])
            if words:
                hay = " ".join(" ".join(t.values()) for t in snap["texts"].values()).lower() + " " + snap["topic"].lower()
                if not all(w in hay for w in words):
                    continue
            item = _in_lang(snap, lang)
            item.pop("body")
            out.append(item)
    topics = [t for t in knowledge_seed.TOPICS if any(x["topic"] == t for x in out)]
    topics += sorted({x["topic"] for x in out} - set(topics))
    notice = LOANS_ONLY if q and not out and _OFF_TOPIC.search(q) else ""
    return {"lessons": out, "topics": topics, "query": q, "notice": notice}


def public_get(slug: str, lang: Optional[str] = None) -> Optional[dict]:
    with closing(_conn()) as c:
        r = c.execute("SELECT published FROM kn_lessons WHERE slug=? AND status='published'", (slug,)).fetchone()
    return _in_lang(json.loads(r["published"]), lang) if r else None


def preview(lesson_id: int, lang: Optional[str] = None) -> Optional[dict]:
    """The working (unapproved) text as a reader would see it: admins only."""
    with closing(_conn()) as c:
        row = c.execute("SELECT * FROM kn_lessons WHERE id=? AND status <> 'deleted'", (lesson_id,)).fetchone()
        return _in_lang(_snapshot(row, _texts(c, row["id"])), lang) if row else None


# ------------------------------------------------------------------ writing (admins)
def _slug(title: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (title or "").lower()).strip("-")[:60].strip("-")
    return s or "lesson"


def _check(data: dict, creating: bool) -> List[str]:
    from app.rag import knowledge_seed
    p = []
    if creating or "topic" in data:
        if data.get("topic") not in knowledge_seed.TOPICS:
            p.append("Topic: choose one of " + ", ".join(knowledge_seed.TOPICS))
    if creating or "level" in data:
        if data.get("level") not in LEVELS:
            p.append("Level: Basic or Advanced")
    if "tools" in data:
        tools = data.get("tools")
        if not isinstance(tools, list) or any(t not in CALCULATORS for t in tools) or len(set(tools)) != len(tools):
            p.append("Calculators: any of " + ", ".join(CALCULATORS))
    texts = data.get("texts") or {}
    if not isinstance(texts, dict) or any(lang not in LANGS for lang in texts):
        p.append("Languages: en, hi or mr")
        return p
    if creating and "en" not in texts:
        p.append("English text: required")
    for lang, t in texts.items():
        if t is None:
            if lang == "en":
                p.append("English text cannot be removed")
            continue
        name = {"en": "English", "hi": "Hindi", "mr": "Marathi"}[lang]
        title, body, summary = (t.get("title") or "").strip(), (t.get("body") or "").strip(), (t.get("summary") or "").strip()
        if not 3 <= len(title) <= 120:
            p.append(f"{name} title: 3 to 120 characters")
        if len(summary) > 300:
            p.append(f"{name} summary: up to 300 characters")
        if not 20 <= len(body) <= 20000:
            p.append(f"{name} text: 20 to 20,000 characters")
    return p


def _write_texts(c, lesson_id: int, texts: dict, actor: str, t: str):
    for lang, v in texts.items():
        if v is None:                                  # remove a translation (English cannot be removed: checked)
            c.execute("DELETE FROM kn_texts WHERE lesson_id=? AND lang=?", (lesson_id, lang))
            continue
        vals = ((v.get("title") or "").strip(), (v.get("summary") or "").strip(), (v.get("body") or "").strip())
        if c.execute("SELECT 1 FROM kn_texts WHERE lesson_id=? AND lang=?", (lesson_id, lang)).fetchone():
            c.execute("UPDATE kn_texts SET title=?, summary=?, body=?, updated=?, updated_by=? WHERE lesson_id=? AND lang=?",
                      (*vals, t, actor, lesson_id, lang))
        else:
            c.execute("INSERT INTO kn_texts(lesson_id, lang, title, summary, body, updated, updated_by) "
                      "VALUES (?,?,?,?,?,?,?)", (lesson_id, lang, *vals, t, actor))


def create(data: dict, actor: str) -> dict:
    if p := _check(data, creating=True):
        raise LessonError(p)
    t = _now()
    with closing(_conn()) as c:
        base = _slug(data["texts"]["en"]["title"])
        slug, n = base, 2
        while c.execute("SELECT 1 FROM kn_lessons WHERE slug=?", (slug,)).fetchone():
            slug, n = f"{base}-{n}", n + 1
        top = c.execute("SELECT MAX(sort) AS m FROM kn_lessons").fetchone()["m"] or 0
        row = c.execute("INSERT INTO kn_lessons(slug, topic, level, tools, sort, status, created, created_by, updated, "
                        "updated_by) VALUES (?,?,?,?,?,?,?,?,?,?) RETURNING id",
                        (slug, data["topic"], data["level"], json.dumps(data.get("tools") or []), top + 10, "draft",
                         t, actor, t, actor)).fetchone()
        _write_texts(c, row["id"], data["texts"], actor, t)
        c.commit()
    return get_admin(row["id"])


def update(lesson_id: int, data: dict, actor: str) -> Optional[dict]:
    """Change the working copy (topic, level, calculators, texts per language). Readers keep the approved version."""
    if p := _check(data, creating=False):
        raise LessonError(p)
    t = _now()
    with closing(_conn()) as c:
        if not c.execute("SELECT 1 FROM kn_lessons WHERE id=? AND status <> 'deleted'", (lesson_id,)).fetchone():
            return None
        sets = {k: data[k] for k in ("topic", "level") if k in data}
        if "tools" in data:
            sets["tools"] = json.dumps(data["tools"])
        cols = "".join(f"{k}=?, " for k in sets)
        c.execute(f"UPDATE kn_lessons SET {cols}updated=?, updated_by=? WHERE id=?", (*sets.values(), t, actor, lesson_id))
        _write_texts(c, lesson_id, data.get("texts") or {}, actor, t)
        c.commit()
    return get_admin(lesson_id)


def approve(lesson_id: int, actor: str) -> Optional[dict]:
    """Publish the working copy as the next version: readers see it from now on."""
    t = _now()
    with closing(_conn()) as c:
        row = c.execute("SELECT * FROM kn_lessons WHERE id=? AND status <> 'deleted'", (lesson_id,)).fetchone()
        if not row:
            return None
        snap = _snapshot(row, _texts(c, lesson_id))
        version = row["version"] + 1
        c.execute("INSERT INTO kn_versions(lesson_id, version, snapshot, published_at, published_by) VALUES (?,?,?,?,?)",
                  (lesson_id, version, json.dumps(snap, ensure_ascii=False), t, actor))
        c.execute("UPDATE kn_lessons SET status='published', version=?, published=?, published_at=?, published_by=? "
                  "WHERE id=?", (version, json.dumps(snap, ensure_ascii=False), t, actor, lesson_id))
        c.commit()
    return get_admin(lesson_id)


def set_visible(lesson_id: int, visible: bool, actor: str) -> Optional[dict]:
    """Hide a published lesson from readers, or show its last approved version again (no new version)."""
    with closing(_conn()) as c:
        row = c.execute("SELECT status, published FROM kn_lessons WHERE id=? AND status <> 'deleted'", (lesson_id,)).fetchone()
        if not row:
            return None
        if visible and not row["published"]:
            raise LessonError(["This lesson has never been approved: approve it to publish it"])
        c.execute("UPDATE kn_lessons SET status=?, updated=?, updated_by=? WHERE id=?",
                  ("published" if visible else ("hidden" if row["published"] else "draft"), _now(), actor, lesson_id))
        c.commit()
    return get_admin(lesson_id)


def reorder(ids: List[int], actor: str) -> List[dict]:
    """The lessons in this order (ids not listed keep their place after them)."""
    with closing(_conn()) as c:
        known = [r["id"] for r in c.execute("SELECT id FROM kn_lessons WHERE status <> 'deleted' ORDER BY sort, id")]
        if len(set(ids)) != len(ids) or any(i not in known for i in ids):
            raise LessonError(["The order must list each lesson once"])
        order = ids + [i for i in known if i not in ids]
        t = _now()
        for n, i in enumerate(order, 1):
            c.execute("UPDATE kn_lessons SET sort=?, updated=?, updated_by=? WHERE id=?", (n * 10, t, actor, i))
        c.commit()
    return list_admin()


def delete_draft(lesson_id: int) -> bool:
    """Delete a lesson that was never approved (a published one is hidden instead, so its history stays)."""
    with closing(_conn()) as c:
        row = c.execute("SELECT version FROM kn_lessons WHERE id=? AND status <> 'deleted'", (lesson_id,)).fetchone()
        if not row:
            return False
        if row["version"]:
            raise LessonError(["A lesson that was published cannot be deleted: hide it instead"])
        c.execute("DELETE FROM kn_texts WHERE lesson_id=?", (lesson_id,))
        # the row stays as a marker, so the starter set (load_seed) does not add the lesson back
        c.execute("UPDATE kn_lessons SET status='deleted', updated=? WHERE id=?", (_now(), lesson_id))
        c.commit()
    return True
