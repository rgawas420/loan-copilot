"""Admin > Traffic (TRAFFIC.md): page views counted on this server, and the Google Analytics setting.

Every page of the site (the Marketplace and the workspace) sends one small request when it opens
(frontend/src/traffic.js -> POST /api/traffic/hit). Nothing identifies an anonymous visitor: no cookie is set and
no IP address is stored. A visitor is sha256(today's random salt + IP + browser), so the same browser counts once
a day, and the salt is deleted after two days, so the hash cannot be traced back. Signed-in accounts are stored by
user id, so admins can see who visited and what they opened. Page views older than TRAFFIC_RETENTION_DAYS are
deleted.

Google Analytics: an admin saves a GA4 measurement ID (G-...) or a Google Tag Manager container ID (GTM-...); the
browser loads Google's script only after the visitor accepts the cookie banner (frontend/src/consent.jsx). Nothing
about it is stored here except the ID.
"""
import hashlib
import re
import secrets
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional
from urllib.parse import urlsplit

from app.core.config import get_settings
from app.services import db

LIVE_MINUTES = 5
PATH_MAX, CAMPAIGN_MAX = 200, 80
_pruned = {"at": 0.0}
_settings_cache: Dict[str, object] = {"at": 0.0, "data": None}
CACHE_SECONDS = 5

BOT = re.compile(r"bot|crawl|spider|slurp|preview|facebookexternalhit|whatsapp/|headless|lighthouse|pingdom|uptime|"
                 r"curl|wget|python|httpx|okhttp|java/|go-http|axios|node-fetch|scrapy|monitor", re.I)
# Where a visitor came from: the referring site's host (or utm_source), grouped by name.
SOURCES = [
    (re.compile(r"(^|\.)google\."), "Google"), (re.compile(r"(^|\.)bing\.com$"), "Bing"),
    (re.compile(r"(^|\.)(duckduckgo\.com|search\.yahoo\.com|yandex\.)"), "Other search"),
    (re.compile(r"(^|\.)(whatsapp\.com|wa\.me)$"), "WhatsApp"),
    (re.compile(r"(^|\.)(facebook\.com|fb\.com|fb\.me|m\.facebook\.com|l\.facebook\.com)$"), "Facebook"),
    (re.compile(r"(^|\.)instagram\.com$"), "Instagram"), (re.compile(r"(^|\.)(t\.co|twitter\.com|x\.com)$"), "X (Twitter)"),
    (re.compile(r"(^|\.)(linkedin\.com|lnkd\.in)$"), "LinkedIn"), (re.compile(r"(^|\.)(youtube\.com|youtu\.be)$"), "YouTube"),
    (re.compile(r"(^|\.)(t\.me|telegram\.org)$"), "Telegram"),
    (re.compile(r"(^|\.)(chatgpt\.com|openai\.com|perplexity\.ai|gemini\.google\.com|copilot\.microsoft\.com)$"), "AI assistants"),
]
UTM_NAMES = {"google": "Google", "whatsapp": "WhatsApp", "facebook": "Facebook", "fb": "Facebook", "instagram": "Instagram",
             "ig": "Instagram", "linkedin": "LinkedIn", "twitter": "X (Twitter)", "x": "X (Twitter)", "youtube": "YouTube",
             "telegram": "Telegram", "email": "Email", "newsletter": "Email", "sms": "SMS"}


class TrafficError(Exception):
    pass


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(d: Optional[datetime] = None) -> str:
    return (d or _now()).isoformat(timespec="seconds")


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
        CREATE TABLE IF NOT EXISTS traffic_hits(id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, day TEXT NOT NULL,
            visitor TEXT NOT NULL, path TEXT NOT NULL, source TEXT NOT NULL, ref_host TEXT, campaign TEXT,
            device TEXT, browser TEXT, os TEXT, tz TEXT, lang TEXT, user_id INTEGER, role TEXT);
        CREATE INDEX IF NOT EXISTS traffic_hits_day ON traffic_hits(day);
        CREATE INDEX IF NOT EXISTS traffic_hits_ts ON traffic_hits(ts);
        CREATE INDEX IF NOT EXISTS traffic_hits_user ON traffic_hits(user_id, ts);
        CREATE TABLE IF NOT EXISTS traffic_salts(day TEXT PRIMARY KEY, salt TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS traffic_settings(key TEXT PRIMARY KEY, value TEXT NOT NULL, updated TEXT, updated_by INTEGER);
        """)
        c.commit()


def enabled() -> bool:
    return (get_settings().traffic or "off").strip().lower() == "on"


# ------------------------------------------------------------------ settings
def settings() -> dict:
    """{"ga_id": "G-..." or ""} (cached for a few seconds: read on every page view)."""
    now = time.monotonic()
    if _settings_cache["data"] is None or now - float(_settings_cache["at"]) > CACHE_SECONDS:
        with closing(_conn()) as c:
            rows = {r["key"]: r["value"] for r in c.execute("SELECT key, value FROM traffic_settings").fetchall()}
        _settings_cache.update(at=now, data={"ga_id": rows.get("ga_id", "")})
    return dict(_settings_cache["data"])    # type: ignore[arg-type]


def save_settings(data: dict, user_id: int) -> dict:
    ga = str(data.get("ga_id") or "").strip().upper()
    found = re.search(r"\b(GTM-[A-Z0-9]{4,20}|G-[A-Z0-9]{4,20})\b", ga)     # a whole pasted snippet is fine too
    ga = found.group(1) if found else ga
    if ga and not re.fullmatch(r"(G|GTM)-[A-Z0-9]{4,20}", ga):
        raise TrafficError("Paste a Google Analytics 4 measurement ID (G-XXXXXXXXXX) or a Google Tag Manager container ID "
                           "(GTM-XXXXXXX). A whole pasted snippet is fine too.")
    with closing(_conn()) as c:
        c.execute("""INSERT INTO traffic_settings(key, value, updated, updated_by) VALUES (?,?,?,?)
                     ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated=excluded.updated,
                     updated_by=excluded.updated_by""", ("ga_id", ga, _iso(), user_id))
        c.commit()
    _settings_cache["data"] = None
    return settings()


# ------------------------------------------------------------------ recording
def is_bot(user_agent: str) -> bool:
    return not user_agent or bool(BOT.search(user_agent))


def device_of(user_agent: str, width: Optional[int] = None) -> Dict[str, str]:
    ua = user_agent or ""
    if re.search(r"iPad|Tablet|PlayBook|Silk|(Android(?!.*Mobile))", ua):
        device = "Tablet"
    elif re.search(r"Mobi|iPhone|iPod|Android.*Mobile|Windows Phone", ua):
        device = "Phone"
    else:
        device = "Desktop"
    if device == "Desktop" and width and width < 600:
        device = "Phone"
    browser = ("Edge" if "Edg/" in ua else "Samsung Internet" if "SamsungBrowser" in ua else "Opera" if re.search(r"OPR/|Opera", ua)
               else "Firefox" if re.search(r"Firefox|FxiOS", ua) else "Chrome" if re.search(r"Chrome|CriOS", ua)
               else "Safari" if "Safari" in ua else "Other")
    os_name = ("Android" if "Android" in ua else "iOS" if re.search(r"iPhone|iPad|iPod", ua) else "Windows" if "Windows" in ua
               else "macOS" if "Mac OS X" in ua else "Linux" if "Linux" in ua else "Other")
    return {"device": device, "browser": browser, "os": os_name}


def source_of(referrer: str, own_host: str, utm_source: str = "") -> Dict[str, str]:
    """{"source": a name ("Google", "Direct", "Internal" ...), "ref_host": the referring site or ""}."""
    utm = (utm_source or "").strip().lower()[:CAMPAIGN_MAX]
    if utm:
        return {"source": UTM_NAMES.get(utm, utm.title()), "ref_host": ""}
    host = (urlsplit(referrer).hostname or "").lower() if referrer else ""
    if host.startswith("www."):
        host = host[4:]
    own = (own_host or "").split(":")[0].lower().removeprefix("www.")
    if not host:
        return {"source": "Direct", "ref_host": ""}
    if host == own or host in ("localhost", "127.0.0.1"):
        return {"source": "Internal", "ref_host": ""}
    for pattern, name in SOURCES:
        if pattern.search(host):
            return {"source": name, "ref_host": host}
    return {"source": host, "ref_host": host}


def clean_path(path: str) -> Optional[str]:
    """The page, without its query string; "/copilot#/c/abc" keeps only the screen ("/copilot#/c")."""
    path = (path or "").strip()
    if not path.startswith("/") or path.startswith("//") or path.startswith("/api/"):
        return None
    base, _, fragment = path.partition("#")
    base = base.split("?")[0].rstrip("/") or "/"
    screen = fragment.split("/")[1] if fragment.startswith("/") and len(fragment.split("/")) > 1 else ""
    out = base + (f"#/{screen}" if screen else "")
    out = re.sub(r"[^\w\-/#.]", "", out)[:PATH_MAX]
    return out or None


def _salt(c, day: str) -> str:
    row = c.execute("SELECT salt FROM traffic_salts WHERE day=?", (day,)).fetchone()
    if row:
        return row["salt"]
    c.execute("INSERT INTO traffic_salts(day, salt) VALUES (?,?) ON CONFLICT(day) DO NOTHING", (day, secrets.token_hex(16)))
    c.execute("DELETE FROM traffic_salts WHERE day < ?", ((_now() - timedelta(days=2)).date().isoformat(),))
    return c.execute("SELECT salt FROM traffic_salts WHERE day=?", (day,)).fetchone()["salt"]


def record(*, path: str, referrer: str = "", utm_source: str = "", utm_campaign: str = "", tz: str = "", lang: str = "",
           width: Optional[int] = None, user_agent: str = "", ip: str = "", host: str = "",
           user: Optional[dict] = None) -> bool:
    """Count one page view. False when it is not counted (switch off, a bot, a bad path)."""
    if not enabled() or is_bot(user_agent):
        return False
    page = clean_path(path)
    if not page:
        return False
    now = _now()
    day = now.date().isoformat()
    kind = device_of(user_agent, width)
    origin = source_of(referrer, host, utm_source)
    with closing(_conn()) as c:
        visitor = hashlib.sha256(f"{_salt(c, day)}|{ip}|{user_agent}".encode()).hexdigest()[:20]
        c.execute("""INSERT INTO traffic_hits(ts, day, visitor, path, source, ref_host, campaign, device, browser, os, tz, lang,
                     user_id, role) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                  (_iso(now), day, visitor, page, origin["source"], origin["ref_host"] or None,
                   (utm_campaign or "").strip()[:CAMPAIGN_MAX] or None, kind["device"], kind["browser"], kind["os"],
                   re.sub(r"[^\w/+\-]", "", tz or "")[:60] or None, re.sub(r"[^\w\-]", "", lang or "")[:20] or None,
                   user["id"] if user else None, user["role"] if user else None))
        c.commit()
        _prune(c)
    return True


def _prune(c):
    """Delete page views past the retention period (at most once an hour per server process)."""
    if time.monotonic() - _pruned["at"] < 3600:
        return
    _pruned["at"] = time.monotonic()
    cutoff = (_now() - timedelta(days=max(1, get_settings().traffic_retention_days))).date().isoformat()
    c.execute("DELETE FROM traffic_hits WHERE day < ?", (cutoff,))
    c.commit()


# ------------------------------------------------------------------ reports
def _window(days: int, include_admins: bool):
    days = max(1, min(int(days), 400))
    start = (_now() - timedelta(days=days - 1)).date()
    where = "day >= ?" + ("" if include_admins else " AND (role IS NULL OR role != 'admin')")
    return days, start, where


def _top(c, column: str, where: str, args: tuple, limit: int = 10, exclude: tuple = ()) -> List[dict]:
    """Visitors (a visitor counts once a day) and page views for each value of column, most visitors first."""
    skip = "".join(f" AND {column} != ?" for _ in exclude)
    rows = c.execute(f"""SELECT {column} AS name, COUNT(DISTINCT day || visitor) AS visitors, COUNT(*) AS views
                         FROM traffic_hits WHERE {where} AND {column} IS NOT NULL{skip}
                         GROUP BY {column} ORDER BY visitors DESC, views DESC LIMIT ?""", (*args, *exclude, limit)).fetchall()
    return [dict(r) for r in rows]


def _first_sources(c, where: str, args: tuple) -> List[dict]:
    """Where each visitor came from that day: the source of their first page view that was not a click inside the site."""
    rows = c.execute(f"""SELECT h.source AS name, COUNT(*) AS visitors FROM traffic_hits h JOIN (
                           SELECT MIN(id) AS first FROM traffic_hits WHERE {where} AND source != 'Internal'
                           GROUP BY day, visitor) f ON h.id = f.first
                         GROUP BY h.source ORDER BY visitors DESC LIMIT 12""", args).fetchall()
    return [dict(r) for r in rows]


def summary(days: int = 30, include_admins: bool = False) -> dict:
    days, start, where = _window(days, include_admins)
    args = (start.isoformat(),)
    prev_start = start - timedelta(days=days)
    prev_where = where.replace("day >= ?", "day >= ? AND day < ?")
    prev_args = (prev_start.isoformat(), start.isoformat())
    live_since = _iso(_now() - timedelta(minutes=LIVE_MINUTES))
    with closing(_conn()) as c:
        totals = dict(c.execute(f"""SELECT COUNT(*) AS views, COUNT(DISTINCT day || visitor) AS visitors,
                                    COUNT(DISTINCT user_id) AS accounts FROM traffic_hits WHERE {where}""", args).fetchone())
        before = dict(c.execute(f"""SELECT COUNT(*) AS views, COUNT(DISTINCT day || visitor) AS visitors,
                                    COUNT(DISTINCT user_id) AS accounts FROM traffic_hits WHERE {prev_where}""", prev_args).fetchone())
        per_day = {r["day"]: dict(r) for r in c.execute(
            f"""SELECT day, COUNT(*) AS views, COUNT(DISTINCT visitor) AS visitors FROM traffic_hits
                WHERE {where} GROUP BY day""", args).fetchall()}
        signups = c.execute("SELECT COUNT(*) AS n FROM users WHERE created >= ?", (start.isoformat(),)).fetchone()["n"]
        live = c.execute(f"""SELECT path, COUNT(DISTINCT visitor) AS visitors FROM traffic_hits
                             WHERE ts >= ?{where[len('day >= ?'):]} GROUP BY path ORDER BY visitors DESC LIMIT 8""",
                         (live_since,)).fetchall()
        live_total = c.execute(f"SELECT COUNT(DISTINCT visitor) AS n FROM traffic_hits WHERE ts >= ?{where[len('day >= ?'):]}",
                               (live_since,)).fetchone()["n"]
        out = {
            "days": days, "since": start.isoformat(), "enabled": enabled(),
            "totals": {**totals, "signups": signups,
                       "views_per_visitor": round(totals["views"] / totals["visitors"], 1) if totals["visitors"] else 0},
            "previous": before,
            "series": [{"day": (start + timedelta(days=i)).isoformat(),
                        "views": per_day.get((start + timedelta(days=i)).isoformat(), {}).get("views", 0),
                        "visitors": per_day.get((start + timedelta(days=i)).isoformat(), {}).get("visitors", 0)}
                       for i in range(days)],
            "pages": _top(c, "path", where, args, 15),
            "sources": _first_sources(c, where, args),
            "referrers": _top(c, "ref_host", where, args, 10),
            "campaigns": _top(c, "campaign", where, args, 10),
            "devices": _top(c, "device", where, args, 5),
            "browsers": _top(c, "browser", where, args, 8),
            "os": _top(c, "os", where, args, 8),
            "regions": _top(c, "tz", where, args, 10),
            "languages": _top(c, "lang", where, args, 8),
            "live": {"visitors": live_total, "pages": [dict(r) for r in live]},
        }
    return out


def accounts(days: int = 30, include_admins: bool = False) -> List[dict]:
    """Signed-in accounts that visited: who, how often, and what they opened last."""
    days, start, where = _window(days, include_admins)
    with closing(_conn()) as c:
        rows = c.execute(f"""SELECT h.user_id, COUNT(*) AS views, COUNT(DISTINCT h.day) AS days_active, MAX(h.ts) AS last_seen,
                                    u.name, u.email, u.role, u.account_type, u.created
                             FROM traffic_hits h LEFT JOIN users u ON u.id = h.user_id
                             WHERE {where.replace('day', 'h.day').replace('role', 'h.role')} AND h.user_id IS NOT NULL
                             GROUP BY h.user_id, u.name, u.email, u.role, u.account_type, u.created ORDER BY last_seen DESC LIMIT 500""",
                         (start.isoformat(),)).fetchall()
        out = []
        for r in rows:
            last = c.execute("SELECT path FROM traffic_hits WHERE user_id=? ORDER BY id DESC LIMIT 1", (r["user_id"],)).fetchone()
            out.append({"id": r["user_id"], "name": r["name"] or "(deleted account)", "email": r["email"] or "", "role": r["role"] or "",
                        "account_type": r["account_type"] or "", "created": r["created"], "views": r["views"],
                        "days_active": r["days_active"], "last_seen": r["last_seen"], "last_page": last["path"] if last else ""})
    return out


def account_visits(user_id: int, limit: int = 200) -> dict:
    """One account's recent page views, newest first, with its most-opened pages."""
    with closing(_conn()) as c:
        user = c.execute("SELECT id, name, email, role, created, last_login FROM users WHERE id=?", (user_id,)).fetchone()
        hits = c.execute("""SELECT ts, path, source, device, browser, os FROM traffic_hits WHERE user_id=?
                            ORDER BY id DESC LIMIT ?""", (user_id, max(1, min(limit, 1000)))).fetchall()
        pages = c.execute("""SELECT path AS name, COUNT(*) AS views FROM traffic_hits WHERE user_id=?
                             GROUP BY path ORDER BY views DESC LIMIT 10""", (user_id,)).fetchall()
    if user is None and not hits:
        raise TrafficError("No such account.")
    return {"user": dict(user) if user else {"id": user_id, "name": "(deleted account)"},
            "visits": [dict(h) for h in hits], "pages": [dict(p) for p in pages]}
