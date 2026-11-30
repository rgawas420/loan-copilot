"""Preview, saved scenarios, version comparison and rollback for the customer input templates (stage 4;
CUSTOMER_TEMPLATES_PROMPT.md sections 4.4-4.5).

- preview(): for a scenario (fixed answers: profile, requirement, subcategory ...), the questions a partner is asked,
  in order, required first marked, and every question that is hidden with the reason (its section's condition, its
  own condition, asked earlier, inactive), plus whether lenders can be matched once the rest is answered.
- scenarios: an admin saves a scenario with the questions that must be asked and those that must stay hidden; every
  saved scenario is re-run on a draft before it is published, and a failure blocks the publish.
- diff(): what changed between two versions (sections and questions added, removed, moved, relabelled, required or
  condition changed).
- rollback(): an older version published again as a new version (history is never rewritten; cases keep theirs).
"""
import json
from contextlib import closing
from datetime import datetime, timezone
from typing import Dict, List, Optional

from app.rag.qtemplates import conditions as C
from app.rag.qtemplates import walk
from app.services import qt_checks
from app.services import question_templates as qt
from app.services.qt_admin import TemplateError


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def snapshot(category: str, version: Optional[int] = None, draft: bool = False) -> dict:
    """A version's snapshot: the draft (draft=True, falling back to current), a given version, or the current one."""
    with closing(qt._conn()) as c:
        r = None
        if draft:
            r = c.execute("SELECT snapshot, version FROM qt_template_versions WHERE category=? AND status='draft'",
                          (category,)).fetchone()
        if r is None and version is not None:
            r = c.execute("SELECT snapshot, version FROM qt_template_versions WHERE category=? AND version=?",
                          (category, version)).fetchone()
        if r is None and version is None:
            r = c.execute("SELECT v.snapshot, v.version FROM qt_template_versions v JOIN qt_templates t ON "
                          "t.category=v.category AND v.version=t.current_version WHERE v.category=?",
                          (category,)).fetchone()
    if r is None:
        raise TemplateError("Template version not found.", 404)
    snap = json.loads(r["snapshot"])
    snap["version"] = r["version"]
    return snap


def branch_choices(t: dict, library: Dict[str, dict]) -> List[dict]:
    """The questions a scenario is made of: every single-choice question a condition reads, with its options, in
    template order (profile first)."""
    keys = qt_checks.branch_keys(t)
    order = [it["key"] for s in t["sections"] for it in s["items"]]
    out, seen = [], set()
    for k in ["profile"] + order:
        if k in keys and k not in seen and (library.get(k) or {}).get("options"):
            seen.add(k)
            item = next((it for s in t["sections"] for it in s["items"] if it["key"] == k), {})
            opts = item.get("options") or library[k]["options"]
            out.append({"key": k, "label": item.get("label") or library[k]["label"],
                        "options": [{"label": o["label"], "value": o["value"]} for o in opts]})
    return out


def preview(t: dict, library: Dict[str, dict], answers: dict) -> dict:
    """What a partner with these answers is asked, what is hidden and why."""
    view = walk.prepare(t, answers)
    asked = walk.applicable(t, library, view)
    asked_keys = {q["key"] for q in asked}
    hidden, seen = [], set()
    for s in t["sections"]:
        s_on = C.evaluate(s.get("when"), view)
        for it in s["items"]:
            k = it["key"]
            if k in asked_keys and k not in seen:
                seen.add(k)
                continue
            q = library.get(k) or {}
            if not s_on:
                why = f"section '{s['title']}' is not shown for this case"
            elif q.get("active") is False:
                why = "the question is inactive"
            elif k in seen or k in asked_keys:
                why = "asked earlier"
            else:
                why = "its condition is not met"
            if k not in asked_keys:
                hidden.append({"key": k, "label": it.get("label") or q.get("label") or k, "section": s["title"],
                               "why": why, "when": it.get("when") if s_on else s.get("when")})
    # the rest of the path, answered with typical values (required only): can lenders be matched?
    done = qt_checks.paths(t, library, required_only=True, start=answers, limit=200)
    missing = sorted({k for a in done for k in walk.min_status(t, a)["missing"]})
    by_section: Dict[str, list] = {}
    for q in asked:
        by_section.setdefault(q["section_title"], []).append(
            {"key": q["key"], "label": q["label"], "type": q["type"], "required": q["required"],
             "options": [o["label"] for o in (q["options"] or [])], "personal": q["personal"]})
    return {"sections": [{"title": k, "questions": v} for k, v in by_section.items()],
            "asked": len(asked), "required": sum(1 for q in asked if q["required"]),
            "hidden": hidden, "lenders_can_be_matched": not missing, "missing_for_lenders": missing}


# ------------------------------------------------------------------ saved scenarios
def scenarios(category: str) -> List[dict]:
    with closing(qt._conn()) as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM qt_scenarios WHERE category=? ORDER BY id", (category,))]
    for r in rows:
        r["answers"] = json.loads(r["answers"])
        r["must_ask"] = json.loads(r["must_ask"]) if r.get("must_ask") else []
        r["must_hide"] = json.loads(r["must_hide"]) if r.get("must_hide") else []
    return rows


def save_scenario(category: str, name: str, answers: dict, must_ask: List[str], must_hide: List[str],
                  actor: str) -> dict:
    name = (name or "").strip()[:80]
    if not name:
        raise TemplateError("Give the scenario a name.")
    if not isinstance(answers, dict) or len(answers) > 40:
        raise TemplateError("A scenario is a set of answers (up to 40).")
    lib = qt.library()
    bad = [k for k in list(answers) + list(must_ask) + list(must_hide) if k not in lib and k != "profile"]
    if bad:
        raise TemplateError(f"Unknown question keys: {', '.join(bad[:5])}.")
    if set(must_ask) & set(must_hide):
        raise TemplateError("A question cannot be both 'must ask' and 'must stay hidden'.")
    with closing(qt._conn()) as c:
        if not c.execute("SELECT 1 FROM qt_templates WHERE category=?", (category,)).fetchone():
            raise TemplateError("Template not found.", 404)
        sid = c.execute("INSERT INTO qt_scenarios(category, name, answers, must_ask, must_hide, created, created_by) "
                        "VALUES (?,?,?,?,?,?,?) RETURNING id",
                        (category, name, json.dumps(answers, ensure_ascii=False), json.dumps(sorted(set(must_ask))),
                         json.dumps(sorted(set(must_hide))), _now(), actor)).fetchone()[0]
        c.commit()
    return {"id": sid}


def delete_scenario(category: str, sid: int) -> bool:
    with closing(qt._conn()) as c:
        n = c.execute("DELETE FROM qt_scenarios WHERE id=? AND category=?", (sid, category)).rowcount
        c.commit()
    return bool(n)


def run_scenarios(t: dict, library: Optional[Dict[str, dict]] = None) -> List[dict]:
    """Every saved scenario of the template on this version: [{id, name, ok, problems}]."""
    lib = library if library is not None else qt.library()
    out = []
    for sc in scenarios(t["category"]):
        p = preview(t, lib, sc["answers"])
        asked = {q["key"] for s in p["sections"] for q in s["questions"]}
        problems = [f"'{k}' is no longer asked" for k in sc["must_ask"] if k not in asked]
        problems += [f"'{k}' is now asked" for k in sc["must_hide"] if k in asked]
        if not p["lenders_can_be_matched"]:
            problems.append("lenders can no longer be matched (" + ", ".join(p["missing_for_lenders"][:4]) + ")")
        out.append({"id": sc["id"], "name": sc["name"], "ok": not problems, "problems": problems})
    return out


def blocking(t: dict, library: Optional[Dict[str, dict]] = None) -> List[str]:
    """The scenario failures that block a publish (qt_admin.publish adds these to the path checks)."""
    return [f"Scenario '{r['name']}': {p}" for r in run_scenarios(t, library) for p in r["problems"]]


# ------------------------------------------------------------------ version comparison and rollback
def _items(snap: dict) -> Dict[str, dict]:
    out = {}
    for si, s in enumerate(snap["sections"]):
        for ii, it in enumerate(s["items"]):
            out.setdefault(it["key"], {**it, "section": s["key"], "section_title": s["title"], "pos": (si, ii)})
    return out


def diff(a: dict, b: dict) -> dict:
    """What changed from version a to version b."""
    sa, sb = {s["key"]: s for s in a["sections"]}, {s["key"]: s for s in b["sections"]}
    sections = []
    for k in sb:
        if k not in sa:
            sections.append({"change": "added", "section": sb[k]["title"]})
        else:
            if sa[k]["title"] != sb[k]["title"]:
                sections.append({"change": "renamed", "section": sb[k]["title"], "from": sa[k]["title"]})
            if (sa[k].get("when") or None) != (sb[k].get("when") or None):
                sections.append({"change": "condition", "section": sb[k]["title"], "from": sa[k].get("when"),
                                 "to": sb[k].get("when")})
    sections += [{"change": "removed", "section": sa[k]["title"]} for k in sa if k not in sb]
    order_a, order_b = [s["key"] for s in a["sections"] if s["key"] in sb], [s["key"] for s in b["sections"] if s["key"] in sa]
    if order_a != order_b:
        sections.append({"change": "reordered", "section": "Sections", "from": order_a, "to": order_b})
    ia, ib = _items(a), _items(b)
    items = []
    for k, it in ib.items():
        if k not in ia:
            items.append({"change": "added", "key": k, "section": it["section_title"]})
            continue
        old = ia[k]
        if old["section"] != it["section"]:
            items.append({"change": "moved", "key": k, "from": old["section_title"], "to": it["section_title"]})
        elif old["pos"][1] != it["pos"][1]:
            items.append({"change": "reordered", "key": k, "section": it["section_title"]})
        if bool(old.get("required")) != bool(it.get("required")):
            items.append({"change": "required" if it.get("required") else "optional", "key": k,
                          "section": it["section_title"]})
        if (old.get("label") or None) != (it.get("label") or None):
            items.append({"change": "label", "key": k, "from": old.get("label"), "to": it.get("label"),
                          "section": it["section_title"]})
        if (old.get("when") or None) != (it.get("when") or None):
            items.append({"change": "condition", "key": k, "from": old.get("when"), "to": it.get("when"),
                          "section": it["section_title"]})
        if (old.get("options") or None) != (it.get("options") or None):
            items.append({"change": "options", "key": k, "section": it["section_title"]})
    items += [{"change": "removed", "key": k, "section": it["section_title"]} for k, it in ia.items() if k not in ib]
    return {"from": a.get("version"), "to": b.get("version"), "sections": sections, "items": items,
            "title": None if a.get("title") == b.get("title") else {"from": a.get("title"), "to": b.get("title")}}


def rollback(category: str, version: int, actor: str) -> dict:
    """Publish an older version again, as a new version (history and cases unchanged). The publish checks run."""
    from app.services import qt_admin
    old = snapshot(category, version)
    lib = qt.library()
    problems = qt_checks.blocking(old, lib) + blocking(old, lib)
    if problems:
        raise TemplateError("That version would not pass today's checks: " + "; ".join(problems[:6]), 409)
    snap = {k: v for k, v in old.items() if k != "version"}
    with closing(qt._conn()) as c:
        cur = c.execute("SELECT current_version FROM qt_templates WHERE category=?", (category,)).fetchone()
        if cur and cur["current_version"] == version:
            raise TemplateError("That version is already live.", 409)
        if c.execute("SELECT 1 FROM qt_template_versions WHERE category=? AND status='draft'", (category,)).fetchone():
            raise TemplateError("Publish or discard the open draft first.", 409)
        ver = (c.execute("SELECT COALESCE(MAX(version), 0) FROM qt_template_versions WHERE category=?",
                         (category,)).fetchone()[0] or 0) + 1
        now = _now()
        c.execute("INSERT INTO qt_template_versions(category, version, snapshot, status, change_note, source, created, "
                  "created_by, published, published_by) VALUES (?,?,?,?,?,?,?,?,?,?)",
                  (category, ver, json.dumps(snap, ensure_ascii=False), "published", f"Rollback to version {version}",
                   "rollback", now, actor, now, actor))
        c.execute("UPDATE qt_templates SET current_version=?, updated=?, updated_by=? WHERE category=?",
                  (ver, now, actor, category))
        c.commit()
    qt_admin._clear()
    return {"category": category, "version": ver, "from_version": version}
