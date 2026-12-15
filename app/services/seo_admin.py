"""Admin > SEO: edits to the public Marketplace pages' search text (SEO_ADMIN_PROMPT.md stage 1).

An edit ("override") changes only the fields an admin filled in; everything else stays the page's own text from the
code (frontend/dist/seo-pages.json). Fields:
  title, description, h1     replace the page's own when not empty
  faq                        list of [question, answer]; faq_mode "append" adds them after the page's own FAQs,
                             "replace" shows only these
  noindex                    keep the page out of search results and the sitemap
  og_image                   the picture link previews show (https:// or a path on this site)
  canonical                  the page's canonical address when it is not the page itself (a path on this site or an
                             https:// link); empty = the page's own address, the right choice for almost every page
  blocks                     stage 2: rewritten page sections, {name: {title, text, html}}; html is made here from
                             the text (app/services/seo_blocks.py), never taken from the browser
  texts                      stage 2: {"intro": plain text} for the paragraph under the H1

Each page has at most one draft and one published edit. Publishing makes the draft live at once (the server applies
it to the HTML it sends: app/services/marketplace_seo.py) and keeps a copy in the version history; a version can be
restored into the draft. Reset removes the page's edits, so it shows the code's text again.
The merge rules are the same as withOverrides() in frontend/src/marketplace/seo.js and useFaq() in seoContent.jsx.
"""
import json
import re
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timezone
from typing import Dict, List, Optional

from app.core.config import get_settings
from app.services import db, seo_blocks

LIMITS = {"title": 120, "description": 320, "h1": 150, "og_image": 500, "canonical": 500}
FAQ_MAX, QUESTION_MAX, ANSWER_MAX = 30, 200, 1500
BLOCKS_MAX, INTRO_MAX = 60, 600
# What search engines show, for the warnings (not enforced).
TITLE_RANGE, DESCRIPTION_RANGE, THIN_WORDS = (30, 60), (70, 160), 300

_published_cache: Dict[str, object] = {"at": 0.0, "data": None}
CACHE_SECONDS = 5          # other server workers see a publish within this time; this worker at once


class SeoError(Exception):
    def __init__(self, message: str, code: int = 400):
        super().__init__(message)
        self.code = code


def _iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _conn():
    pg = db.postgres()                           # DATABASE_URL set
    if pg is not None:
        return pg
    c = sqlite3.connect(get_settings().audit_db, timeout=db.BUSY_TIMEOUT_S)
    c.row_factory = sqlite3.Row
    return db.tune(c)


def init_db():
    with closing(_conn()) as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS seo_pages(path TEXT PRIMARY KEY, draft TEXT, published TEXT,
            draft_updated TEXT, draft_by INTEGER, published_at TEXT, published_by INTEGER);
        CREATE TABLE IF NOT EXISTS seo_versions(id INTEGER PRIMARY KEY AUTOINCREMENT, path TEXT NOT NULL, ts TEXT,
            user_id INTEGER, data TEXT NOT NULL, note TEXT NOT NULL DEFAULT '');
        CREATE INDEX IF NOT EXISTS seo_versions_path ON seo_versions(path, id);
        CREATE TABLE IF NOT EXISTS seo_settings(key TEXT PRIMARY KEY, value TEXT NOT NULL, updated TEXT, updated_by INTEGER);
        """)
        c.commit()


# ------------------------------------------------------------------ the edit itself
def clean(data: dict) -> dict:
    """Only the filled-in fields, trimmed and checked. Raises SeoError for a value that cannot be used."""
    out: dict = {}
    for key, limit in LIMITS.items():
        value = " ".join(str(data.get(key) or "").split())
        if len(value) > limit:
            raise SeoError(f"{key.replace('_', ' ').capitalize()} is longer than {limit} characters.")
        if value:
            out[key] = value
    if out.get("og_image") and not (out["og_image"].startswith("https://") or out["og_image"].startswith("/")):
        raise SeoError("The preview image must be an https:// link or a path on this site.")
    if out.get("canonical"):
        out["canonical"] = clean_canonical(out["canonical"])
        if not out["canonical"]:
            del out["canonical"]
    faq = []
    for item in data.get("faq") or []:
        if not isinstance(item, (list, tuple)) or len(item) != 2:
            raise SeoError("Each FAQ needs a question and an answer.")
        question, answer = (" ".join(str(x or "").split()) for x in item)
        if not question and not answer:
            continue
        if not question or not answer:
            raise SeoError("Each FAQ needs both a question and an answer.")
        if len(question) > QUESTION_MAX or len(answer) > ANSWER_MAX:
            raise SeoError(f"An FAQ question can have {QUESTION_MAX} characters and an answer {ANSWER_MAX}.")
        faq.append([question, answer])
    if len(faq) > FAQ_MAX:
        raise SeoError(f"At most {FAQ_MAX} FAQs.")
    if len({q.lower() for q, _ in faq}) != len(faq):
        raise SeoError("Two FAQs have the same question.")
    if faq:
        out["faq"] = faq
        out["faq_mode"] = "replace" if data.get("faq_mode") == "replace" else "append"
    if data.get("noindex"):
        out["noindex"] = True
    blocks = {}
    for name, block in (data.get("blocks") or {}).items():
        if not isinstance(name, str) or not re.fullmatch(r"[a-z0-9-]{1,80}", name) or not isinstance(block, dict):
            raise SeoError("Unknown page section.")
        title, text = " ".join(str(block.get("title") or "").split()), str(block.get("text") or "").strip()
        try:
            blocks[name] = {"title": title, "text": text, "html": seo_blocks.to_html(title, text)}
        except seo_blocks.BlockError as e:
            raise SeoError(f"Section \"{title or name}\": {e}")
    if len(blocks) > BLOCKS_MAX:
        raise SeoError(f"At most {BLOCKS_MAX} rewritten sections.")
    if blocks:
        out["blocks"] = blocks
    intro = " ".join(str((data.get("texts") or {}).get("intro") or "").split())
    if len(intro) > INTRO_MAX:
        raise SeoError(f"The intro paragraph can have {INTRO_MAX} characters.")
    if intro:
        out["texts"] = {"intro": intro}
    return out


def clean_canonical(value: str) -> str:
    """A canonical address: a path on this site ("/marketplace/...") or an https:// link, without #fragment.
    Returns "" for the page's own address written out (nothing to store). Raises SeoError for anything else."""
    value = value.strip()
    if not re.fullmatch(r"(https://[A-Za-z0-9.\-]+(:\d+)?|)(/(?!/)[^\s\"'<>#]*)?", value) or not value:
        raise SeoError("The canonical URL must be a path on this site (starting with /) or an https:// link, "
                       "without spaces or #.")
    if value.startswith("/") and len(value) > 1:
        value = value.rstrip("/")
    return value


def canonical_path(value: str, site_hosts: tuple = ()) -> Optional[str]:
    """The path a canonical address points to on this site (None when it is another site)."""
    if not value:
        return None
    if value.startswith("/"):
        return value.rstrip("/") or "/"
    m = re.match(r"https://([^/]+)(/[^?#]*)?", value)
    if m and m.group(1).lower() in {h.lower() for h in site_hosts}:
        return (m.group(2) or "/").rstrip("/") or "/"
    return None


def site_hosts() -> tuple:
    """This site's own host names (PUBLIC_BASE_URL's, with and without www.), for full canonical links."""
    host = re.sub(r"^https?://", "", (get_settings().public_base_url or "").strip()).split("/")[0].lower()
    if not host:
        return ()
    bare = host[4:] if host.startswith("www.") else host
    return (bare, "www." + bare)


def merged(page: dict, overrides: Optional[dict]) -> dict:
    """The page's metadata with the edits applied (as withOverrides() in seo.js)."""
    if not overrides:
        return {**page, "noindex": False, "og_image": "", "canonical": ""}
    faq = page.get("faq") or []
    if overrides.get("faq"):
        faq = overrides["faq"] if overrides.get("faq_mode") == "replace" else [*faq, *overrides["faq"]]
    return {**page, "title": overrides.get("title") or page["title"],
            "description": overrides.get("description") or page["description"],
            "h1": overrides.get("h1") or page.get("h1", ""), "faq": faq,
            "noindex": bool(overrides.get("noindex")), "og_image": overrides.get("og_image") or "",
            "canonical": overrides.get("canonical") or ""}


# ------------------------------------------------------------------ reading
def _load(value) -> Optional[dict]:
    return json.loads(value) if value else None


def _row(c, path: str):
    return c.execute("SELECT * FROM seo_pages WHERE path=?", (path,)).fetchone()


def published_all() -> Dict[str, dict]:
    """Every page's published edit, by path (cached for a few seconds: read on every page request)."""
    now = time.monotonic()
    if _published_cache["data"] is None or now - float(_published_cache["at"]) > CACHE_SECONDS:
        with closing(_conn()) as c:
            rows = c.execute("SELECT path, published FROM seo_pages WHERE published IS NOT NULL").fetchall()
        _published_cache.update(at=now, data={r["path"]: json.loads(r["published"]) for r in rows})
    return _published_cache["data"]          # type: ignore[return-value]


def published(path: str) -> Optional[dict]:
    return published_all().get(path)


def _forget():
    _published_cache.update(at=0.0, data=None)


def state(path: str) -> dict:
    with closing(_conn()) as c:
        r = _row(c, path)
    if not r:
        return {"draft": None, "published": None, "draft_updated": None, "published_at": None}
    return {"draft": _load(r["draft"]), "published": _load(r["published"]),
            "draft_updated": r["draft_updated"], "published_at": r["published_at"]}


def versions(path: str, limit: int = 30) -> List[dict]:
    with closing(_conn()) as c:
        rows = c.execute("""SELECT v.id, v.ts, v.note, v.data, v.user_id, u.email FROM seo_versions v
                            LEFT JOIN users u ON u.id = v.user_id WHERE v.path=? ORDER BY v.id DESC LIMIT ?""",
                         (path, limit)).fetchall()
    return [{"id": r["id"], "ts": r["ts"], "note": r["note"], "data": json.loads(r["data"]), "by": r["email"] or ""}
            for r in rows]


# ------------------------------------------------------------------ changing
def save_draft(path: str, data: dict, user_id: int) -> dict:
    draft = clean(data)
    with closing(_conn()) as c:
        c.execute("""INSERT INTO seo_pages(path, draft, draft_updated, draft_by) VALUES (?,?,?,?)
                     ON CONFLICT(path) DO UPDATE SET draft=excluded.draft, draft_updated=excluded.draft_updated,
                     draft_by=excluded.draft_by""", (path, json.dumps(draft), _iso(), user_id))
        c.commit()
    return draft


def publish(path: str, user_id: int) -> dict:
    """Make the draft live. An empty draft publishes "no edits" (the code's text), with a version to restore."""
    with closing(_conn()) as c:
        r = _row(c, path)
        if not r or r["draft"] is None:
            raise SeoError("There is no draft to publish.", 409)
        data = json.loads(r["draft"])
        live = json.dumps(data) if data else None
        c.execute("UPDATE seo_pages SET published=?, published_at=?, published_by=?, draft=NULL, draft_updated=NULL "
                  "WHERE path=?", (live, _iso(), user_id, path))
        c.execute("INSERT INTO seo_versions(path, ts, user_id, data, note) VALUES (?,?,?,?,?)",
                  (path, _iso(), user_id, json.dumps(data), "published"))
        c.commit()
    _forget()
    return data


def discard(path: str) -> None:
    with closing(_conn()) as c:
        c.execute("UPDATE seo_pages SET draft=NULL, draft_updated=NULL WHERE path=?", (path,))
        c.commit()


def reset(path: str, user_id: int) -> None:
    """Remove the page's draft and published edits: it shows the code's text again (kept in the history)."""
    with closing(_conn()) as c:
        r = _row(c, path)
        if not r or (r["draft"] is None and r["published"] is None):
            raise SeoError("This page has no edits.", 409)
        c.execute("DELETE FROM seo_pages WHERE path=?", (path,))
        c.execute("INSERT INTO seo_versions(path, ts, user_id, data, note) VALUES (?,?,?,?,?)",
                  (path, _iso(), user_id, "{}", "reset to the page's own text"))
        c.commit()
    _forget()


def restore(path: str, version_id: int, user_id: int) -> dict:
    """Put an earlier version into the draft (publish it to make it live)."""
    with closing(_conn()) as c:
        r = c.execute("SELECT data FROM seo_versions WHERE id=? AND path=?", (version_id, path)).fetchone()
    if not r:
        raise SeoError("Version not found.", 404)
    return save_draft(path, json.loads(r["data"]), user_id)


# ------------------------------------------------------------------ the page list and its warnings
def warnings(page: dict, others: List[dict]) -> List[str]:
    """What to look at on one page (already merged), compared with every other page (merged)."""
    found = []
    title, description = page["title"], page["description"]
    if not TITLE_RANGE[0] <= len(title) <= TITLE_RANGE[1]:
        found.append(f"Title is {len(title)} characters; search results show about {TITLE_RANGE[1]}.")
    if not DESCRIPTION_RANGE[0] <= len(description) <= DESCRIPTION_RANGE[1]:
        found.append(f"Description is {len(description)} characters; aim for {DESCRIPTION_RANGE[0]} to "
                     f"{DESCRIPTION_RANGE[1]}.")
    same_title = [o["path"] for o in others if o["path"] != page["path"] and o["title"].lower() == title.lower()]
    if same_title:
        found.append(f"Same title as {same_title[0]}.")
    same_description = [o["path"] for o in others
                        if o["path"] != page["path"] and o["description"].lower() == description.lower()]
    if same_description:
        found.append(f"Same description as {same_description[0]}.")
    if page.get("words") is not None and page["words"] < THIN_WORDS:
        found.append(f"Only {page['words']} words on the page; pages under {THIN_WORDS} rarely rank.")
    if not page.get("h1"):
        found.append("The page has no H1 heading.")
    target = canonical_path(page.get("canonical") or "", site_hosts())
    if page.get("canonical") and target != page["path"]:
        found.append(f"Canonical points to {page['canonical']}: search engines index that address instead, "
                     "and this page is left out of the sitemap.")
    if page["noindex"] and page.get("canonical"):
        found.append("The page is both noindex and has a canonical URL: use one or the other.")
    return found


def page_list(pages: List[dict]) -> List[dict]:
    """Every public page with its live text, its edit status and warnings."""
    with closing(_conn()) as c:
        rows = {r["path"]: r for r in c.execute("SELECT path, draft, published FROM seo_pages").fetchall()}
    live = [merged(p, _load(rows[p["path"]]["published"]) if p["path"] in rows else None) for p in pages]
    out = []
    for page in live:
        r = rows.get(page["path"])
        status = "default"
        if r is not None:
            status = ("published + draft" if r["published"] and r["draft"] is not None
                      else "draft" if r["draft"] is not None else "published")
        out.append({"path": page["path"], "title": page["title"], "description": page["description"],
                    "h1": page.get("h1", ""), "words": page.get("words"), "status": status,
                    "noindex": page["noindex"], "canonical": page.get("canonical") or "",
                    "warnings": warnings(page, live)})
    return out


# ------------------------------------------------------------------ site settings (stage 5)
# google_verification / bing_verification: the codes Google Search Console and Bing Webmaster Tools give for the
# "HTML tag" method (the content="..." part); default_og_image: the picture link previews show for pages without
# their own; twitter_card: "summary_large_image" or "summary"; twitter_site: the site's own @handle on X, if it has one.
SETTINGS = ("google_verification", "bing_verification", "default_og_image", "twitter_card", "twitter_site")
_settings_cache: Dict[str, object] = {"at": 0.0, "data": None}


def clean_settings(data: dict) -> dict:
    out = {}
    for key in ("google_verification", "bing_verification"):
        value = str(data.get(key) or "").strip()
        m = re.search(r'content="([^"]+)"', value)            # a whole pasted <meta ...> tag is fine too
        value = m.group(1) if m else value
        if value and not re.fullmatch(r"[A-Za-z0-9_\-]{8,100}", value):
            raise SeoError("A verification code is the content=\"...\" part of the tag: letters, digits, - and _.")
        out[key] = value
    image = str(data.get("default_og_image") or "").strip()
    if image and (len(image) > LIMITS["og_image"] or not re.fullmatch(r"(https://|/(?!/))[^\s\"'<>]+", image)):
        raise SeoError("The default preview image must be an https:// link or a path on this site.")
    out["default_og_image"] = image
    card = str(data.get("twitter_card") or "summary_large_image")
    if card not in ("summary_large_image", "summary"):
        raise SeoError("Unknown card type.")
    out["twitter_card"] = card
    handle = str(data.get("twitter_site") or "").strip()
    if handle and not re.fullmatch(r"@[A-Za-z0-9_]{1,15}", handle):
        raise SeoError("The X handle looks like @name (up to 15 letters, digits or _).")
    out["twitter_site"] = handle
    return out


def settings() -> dict:
    """The site settings (cached for a few seconds: read on every page request)."""
    now = time.monotonic()
    if _settings_cache["data"] is None or now - float(_settings_cache["at"]) > CACHE_SECONDS:
        with closing(_conn()) as c:
            rows = {r["key"]: r["value"] for r in c.execute("SELECT key, value FROM seo_settings").fetchall()}
        data = {key: rows.get(key, "") for key in SETTINGS}
        data["twitter_card"] = data["twitter_card"] or "summary_large_image"
        _settings_cache.update(at=now, data=data)
    return dict(_settings_cache["data"])    # type: ignore[arg-type]


def save_settings(data: dict, user_id: int) -> dict:
    values = clean_settings(data)
    with closing(_conn()) as c:
        for key, value in values.items():
            c.execute("""INSERT INTO seo_settings(key, value, updated, updated_by) VALUES (?,?,?,?)
                         ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated=excluded.updated,
                         updated_by=excluded.updated_by""", (key, value, _iso(), user_id))
        c.commit()
    _settings_cache.update(at=0.0, data=None)
    return settings()


def published_dates() -> Dict[str, str]:
    """When each path's edits were last published (for the sitemap's lastmod and the health report)."""
    with closing(_conn()) as c:
        rows = c.execute("SELECT path, published_at FROM seo_pages WHERE published_at IS NOT NULL").fetchall()
    return {r["path"]: r["published_at"] for r in rows}
