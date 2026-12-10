"""AI answer monitoring: a redacted record of each New Chat and Document Chat answer, for admins to review answer
quality, find unanswered questions and turn mistakes into golden tests or knowledge-base tasks.

Off until an admin switches it on (Admin › Answer quality › Settings). Even then a partner's answers are recorded
only after that partner has acknowledged the current notice. Editing the notice creates a new version that
partners acknowledge again.

What is stored: the question and answer with personal data redacted (phone numbers, emails, PAN, Aadhaar, GSTIN,
IFSC, account numbers and the case's personal fields), signals (not found, unchecked figures, confidence, state,
error), loan type, lenders named, model provider (plan or own key), and for Document Chat only the cited file
names, page labels and short excerpts, never the documents. Rows are deleted after the retention period
(default 90 days); the daily counts in answer_daily carry no user or text and are kept. Recording never affects
the answer: it runs after the reply is sent, and any failure is logged and ignored.

AI-graded spot checks (judge) are off by default. When an admin enables them (acknowledging that redacted text is
sent to the app's AI provider), a sample of new answers is checked against their sources, up to a monthly limit
and the app's spend cap; answers made with a partner's own key and (by default) Document Chat answers are never
sent. No chat data is used to train models.
"""
import json
import logging
import random
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from typing import Iterable, List, Optional

from app.services.db import iso, now, read, transaction

log = logging.getLogger(__name__)

PROPOSED_NOTICE = (
    "To improve the accuracy and reliability of 9paisa Loan Copilot, your questions and AI-generated responses may "
    "be stored for a limited period and reviewed by authorized 9paisa administrators for quality assurance, "
    "troubleshooting, and customer support. Document Chat content may also be reviewed when this feature is "
    "enabled. Access is restricted to authorized personnel, and data is handled according to our applicable Privacy "
    "Policy and data-retention practices. Please avoid sharing unnecessary sensitive personal or financial "
    "information.")

DEFAULTS = {"enabled": False, "doc_chat": True, "retention_days": 90, "notice_text": PROPOSED_NOTICE,
            "notice_version": 1, "notice_approved_by": "", "notice_approved_at": "",
            "judge_enabled": False, "judge_sample_pct": 0, "judge_monthly_limit": 200, "judge_doc_chat": False,
            "judge_provider_ack": False}
LIMITS = {"retention_days": (7, 365), "judge_sample_pct": (0, 20), "judge_monthly_limit": (0, 5000)}
EDITABLE = ("enabled", "doc_chat", "retention_days", "notice_text", "judge_enabled", "judge_sample_pct",
            "judge_monthly_limit", "judge_doc_chat", "judge_provider_ack")
REVIEW = {"unreviewed": "Not reviewed", "correct": "Correct", "incorrect": "Incorrect", "incomplete": "Incomplete",
          "misleading": "Misleading", "irrelevant": "Irrelevant"}
TASK_KINDS = {"kb": "Knowledge-base fix", "policy": "Policy gap"}
SOURCES = {"chat": "New Chat", "doc": "Document Chat"}
KINDS = ("answer", "result", "error")
SIGNALS = ("not_found", "flagged", "error", "thumbs_down", "support", "low_confidence", "regenerated", "judge_fail")
CACHE_S = 30                                     # settings and acknowledgements are read once per this per process
EXCERPT_CHARS = 300
TEXT_CHARS = 8000

SCHEMA = """
CREATE TABLE IF NOT EXISTS answer_log(id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, user_id INTEGER,
    source TEXT NOT NULL, kind TEXT NOT NULL, mode TEXT, question TEXT NOT NULL DEFAULT '', answer TEXT NOT NULL DEFAULT '',
    group_key TEXT NOT NULL DEFAULT '', loan_type TEXT NOT NULL DEFAULT '', lenders TEXT NOT NULL DEFAULT '',
    language TEXT NOT NULL DEFAULT '', conversation_id TEXT, message_id TEXT, doc_session_id TEXT, doc_message_id INTEGER,
    sources TEXT NOT NULL DEFAULT '[]', not_found INTEGER NOT NULL DEFAULT 0, flagged INTEGER NOT NULL DEFAULT 0,
    unsupported TEXT NOT NULL DEFAULT '', confidence TEXT NOT NULL DEFAULT '', state TEXT NOT NULL DEFAULT '',
    error_state TEXT NOT NULL DEFAULT '', regenerated INTEGER NOT NULL DEFAULT 0, provider TEXT NOT NULL DEFAULT 'plan',
    latency_ms INTEGER, rating TEXT, rating_reason TEXT, review_status TEXT NOT NULL DEFAULT 'unreviewed',
    reviewer TEXT, review_note TEXT, corrected_answer TEXT, reviewed_at TEXT, judge_verdict TEXT, judge_detail TEXT,
    judge_at TEXT);
CREATE INDEX IF NOT EXISTS answer_log_ts ON answer_log(ts);
CREATE INDEX IF NOT EXISTS answer_log_source ON answer_log(source, ts);
CREATE INDEX IF NOT EXISTS answer_log_user ON answer_log(user_id, ts);
CREATE INDEX IF NOT EXISTS answer_log_review ON answer_log(review_status, ts);
CREATE INDEX IF NOT EXISTS answer_log_signals ON answer_log(not_found, flagged, ts);
CREATE INDEX IF NOT EXISTS answer_log_group ON answer_log(group_key, ts);
CREATE INDEX IF NOT EXISTS answer_log_chat ON answer_log(user_id, conversation_id, message_id);
CREATE INDEX IF NOT EXISTS answer_log_doc ON answer_log(user_id, doc_session_id, doc_message_id);
CREATE TABLE IF NOT EXISTS answer_daily(day TEXT NOT NULL, source TEXT NOT NULL, kind TEXT NOT NULL,
    loan_type TEXT NOT NULL DEFAULT '', answers INTEGER NOT NULL DEFAULT 0, not_found INTEGER NOT NULL DEFAULT 0,
    flagged INTEGER NOT NULL DEFAULT 0, errors INTEGER NOT NULL DEFAULT 0, regenerated INTEGER NOT NULL DEFAULT 0,
    thumbs_up INTEGER NOT NULL DEFAULT 0, thumbs_down INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(day, source, kind, loan_type));
CREATE TABLE IF NOT EXISTS answer_log_settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS monitoring_ack(user_id INTEGER NOT NULL, version INTEGER NOT NULL, at TEXT NOT NULL,
    PRIMARY KEY(user_id, version));
CREATE TABLE IF NOT EXISTS quality_tasks(id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, title TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '', lender TEXT NOT NULL DEFAULT '', loan_type TEXT NOT NULL DEFAULT '',
    kb_path TEXT NOT NULL DEFAULT '', answer_id INTEGER, status TEXT NOT NULL DEFAULT 'open', created_by TEXT,
    created TEXT NOT NULL, done_by TEXT, done_at TEXT);
CREATE INDEX IF NOT EXISTS quality_tasks_status ON quality_tasks(status, kind, created);
CREATE TABLE IF NOT EXISTS answer_gap_fixed(group_key TEXT PRIMARY KEY, note TEXT NOT NULL DEFAULT '',
    kb_path TEXT NOT NULL DEFAULT '', fixed_by TEXT, fixed_at TEXT NOT NULL);
"""


class QualityError(Exception):
    def __init__(self, message: str, code: int = 400):
        super().__init__(message)
        self.code = code


def init_db():
    with read() as c:
        c.executescript(SCHEMA)
        # the report blueprint a New Chat answer followed, "<id> v<version>" (REPORT_PATTERNS=on); added later
        cols = {r["name"] for r in c.execute("PRAGMA table_info(answer_log)")}
        if "report_pattern" not in cols:
            c.execute("ALTER TABLE answer_log ADD COLUMN report_pattern TEXT NOT NULL DEFAULT ''")
        if "via" not in cols:            # "voice": the question was spoken (VOICE_ASSISTANT); empty = typed
            c.execute("ALTER TABLE answer_log ADD COLUMN via TEXT NOT NULL DEFAULT ''")
        # MULTILINGUAL: the language the answer was written in, the English the app worked from (a translation), and
        # why that language ("message", "conversation", "asked", "preference"); empty for answers before
        for col in ("answer_language", "working_text", "language_source"):
            if col not in cols:
                c.execute(f"ALTER TABLE answer_log ADD COLUMN {col} TEXT NOT NULL DEFAULT ''")


def _now() -> str:
    return iso(now())


# ------------------------------------------------------------------ settings and the partner notice
_cache: dict = {"at": 0.0, "settings": None, "acks": {}}
_cache_lock = threading.Lock()


def _forget_cache():
    with _cache_lock:
        _cache.update({"at": 0.0, "settings": None, "acks": {}})


def settings() -> dict:
    with _cache_lock:
        if _cache["settings"] is not None and time.monotonic() - _cache["at"] < CACHE_S:
            return dict(_cache["settings"])
    with read() as c:
        stored = {r["key"]: json.loads(r["value"]) for r in c.execute("SELECT key, value FROM answer_log_settings")}
    s = {**DEFAULTS, **{k: v for k, v in stored.items() if k in DEFAULTS}}
    with _cache_lock:
        _cache.update({"at": time.monotonic(), "settings": s, "acks": {}})
    return dict(s)


def notice_approved(s: Optional[dict] = None) -> bool:
    s = s or settings()
    return bool(s["notice_approved_at"])


def active(s: Optional[dict] = None) -> bool:
    """Monitoring records answers: switched on (the admin who switches it on, or edits the notice, is recorded as
    having approved the current wording)."""
    s = s or settings()
    return bool(s["enabled"])


def _save(c, changes: dict):
    for k, v in changes.items():
        c.execute("INSERT INTO answer_log_settings(key, value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                  (k, json.dumps(v)))


def update_settings(admin: dict, values: dict) -> dict:
    """Change settings. Switching monitoring on, or editing the notice, records this admin as approving the current
    wording; a new wording is a new version that partners acknowledge again. Spot checks need the acknowledgement
    that redacted text goes to the app's AI provider, and a sample rate above 0."""
    from app.services import accounts
    unknown = set(values) - set(EDITABLE)
    if unknown:
        raise QualityError(f"Unknown setting: {', '.join(sorted(unknown))}.")
    s = settings()
    new = dict(s)
    for k, v in values.items():
        if isinstance(DEFAULTS[k], bool):
            v = bool(v)
        elif isinstance(DEFAULTS[k], int):
            lo, hi = LIMITS[k]
            if not isinstance(v, int) or not lo <= v <= hi:
                raise QualityError(f"{k.replace('_', ' ').capitalize()} must be between {lo} and {hi}.")
        else:
            v = str(v or "").strip()
            if k == "notice_text" and not 40 <= len(v) <= 3000:
                raise QualityError("Write the notice (40 to 3000 characters).")
        new[k] = v
    if new["notice_text"] != s["notice_text"]:                      # a new wording: partners acknowledge it again
        new.update({"notice_version": s["notice_version"] + 1, "notice_approved_by": admin["name"],
                    "notice_approved_at": _now()})
    elif new["enabled"] and not notice_approved(new):                # switched on: this admin approves the wording
        new.update({"notice_approved_by": admin["name"], "notice_approved_at": _now()})
    if new["judge_enabled"] and not new["judge_provider_ack"]:
        raise QualityError("Confirm that redacted questions and answers will be sent to the app's AI provider "
                           "before switching spot checks on.", 409)
    if new["judge_enabled"] and not new["judge_sample_pct"]:
        raise QualityError("Set a sample rate above 0% to switch spot checks on.")
    changed = {k: v for k, v in new.items() if v != s[k]}
    if changed:
        with transaction() as c:
            _save(c, changed)
        _forget_cache()
        accounts.log(admin["id"], "monitoring_settings", "; ".join(
            f"{k}={'(new wording)' if k == 'notice_text' else v}" for k, v in changed.items())[:300])
    return settings()


def notice_for(user_id: int) -> dict:
    """What a partner sees: the notice while monitoring is on, and whether they have acknowledged this version."""
    s = settings()
    if not active(s):
        return {"active": False}
    return {"active": True, "text": s["notice_text"], "version": s["notice_version"],
            "doc_chat": bool(s["doc_chat"]), "acknowledged": acknowledged(user_id, s)}


def acknowledge(user_id: int, version: int) -> dict:
    s = settings()
    if not active(s) or version != s["notice_version"]:
        raise QualityError("This notice is no longer current; reload the page.", 409)
    with transaction() as c:
        c.execute("INSERT INTO monitoring_ack(user_id, version, at) VALUES (?,?,?) ON CONFLICT(user_id, version) "
                  "DO NOTHING", (user_id, version, _now()))
    with _cache_lock:
        _cache["acks"][(user_id, version)] = True
    return notice_for(user_id)


def acknowledged(user_id: int, s: Optional[dict] = None) -> bool:
    s = s or settings()
    key = (user_id, s["notice_version"])
    with _cache_lock:
        if key in _cache["acks"]:
            return _cache["acks"][key]
    with read() as c:
        ok = c.execute("SELECT 1 FROM monitoring_ack WHERE user_id=? AND version=?", key).fetchone() is not None
    with _cache_lock:
        _cache["acks"][key] = ok
    return ok


def should_log(user_id: Optional[int], source: str) -> bool:
    if not user_id:
        return False
    s = settings()
    return active(s) and (source != "doc" or bool(s["doc_chat"])) and acknowledged(user_id, s)


# ------------------------------------------------------------------ redaction
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_GSTIN = re.compile(r"\b\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]\b", re.I)
_PAN = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b", re.I)
_IFSC = re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b")
# Whole numbers only: not part of a longer number, nor of an amount or decimal ("1,23,45,678", "12.5"), but a full
# stop or comma after the number ends the sentence or list and is fine.
_EDGE_L, _EDGE_R = r"(?<!\d)(?<!\d[.,])", r"(?!\d)(?![.,]\d)"
_AADHAAR = re.compile(_EDGE_L + r"\d{4}[ -]?\d{4}[ -]?\d{4}" + _EDGE_R)
_MOBILE = re.compile(_EDGE_L + r"(?:\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}" + _EDGE_R)
_ACCOUNT = re.compile(_EDGE_L + r"\d{9,18}" + _EDGE_R)
_PATTERNS = ((_EMAIL, "[email]"), (_GSTIN, "[GSTIN]"), (_PAN, "[PAN]"), (_IFSC, "[IFSC]"), (_AADHAAR, "[Aadhaar]"),
             (_MOBILE, "[phone]"), (_ACCOUNT, "[account no.]"))


def personal_values(case: Optional[dict]) -> List[str]:
    """The case's personal answers (customer name, employer, builder...): removed wherever they appear."""
    if not case:
        return []
    from app.rag.questionnaire import PERSONAL_KEYS
    return sorted({str(v).strip() for k, v in case.items() if k in PERSONAL_KEYS and len(str(v or "").strip()) >= 3},
                  key=len, reverse=True)


def redact(text: Optional[str], personal: Iterable[str] = ()) -> str:
    out = str(text or "")
    for value in personal:
        out = re.sub(re.escape(value), "[personal detail]", out, flags=re.I)
    for pattern, label in _PATTERNS:
        out = pattern.sub(label, out)
    return out


def group_key(question: str) -> str:
    """Questions that differ only in case, punctuation, spacing, figures or redacted details count as the same
    question."""
    q = re.sub(r"\[[a-z. ]+\]", " ", (question or "").lower())      # [phone], [personal detail], ...
    q = re.sub(r"\b(?:customer|mobile|phone|for|of|the|a|an)\b", " ", q)
    q = re.sub(r"\d+", "#", q)
    q = re.sub(r"[^\w#\s]", " ", q)
    return re.sub(r"\s+", " ", q).strip()[:200]


# ------------------------------------------------------------------ recording
_pool = ThreadPoolExecutor(1, thread_name_prefix="answer-judge")


def record(user: Optional[dict], source: str, kind: str, question: str, answer: str = "", *, mode: str = "",
           case: Optional[dict] = None, loan_type: str = "", lenders: Iterable[str] = (), conversation_id=None,
           message_id=None, doc_session_id=None, doc_message_id=None, sources: Optional[list] = None,
           unsupported: Iterable[str] = (), confidence=None, state: str = "", error_state: str = "",
           regenerated: bool = False, provider: str = "plan", latency_ms: Optional[int] = None,
           report_pattern: str = "", via: str = "") -> Optional[int]:
    """Record one answer when monitoring applies to this user. Never raises: an answer is never affected.
    report_pattern: the report blueprint the answer followed ("home_loan v2"), so a reported answer can be traced.
    via: "voice" when the question was spoken (the answer was also read aloud)."""
    try:
        uid = (user or {}).get("id")
        if not should_log(uid, source):
            return None
        with transaction() as c:
            if conversation_id and message_id and not regenerated:      # the same chat message answered again
                regenerated = c.execute("SELECT 1 FROM answer_log WHERE user_id=? AND conversation_id=? AND message_id=?",
                                        (uid, conversation_id, message_id)).fetchone() is not None
            rid = _insert(c, uid, now(), source, kind, question, answer, mode=mode, case=case, loan_type=loan_type,
                          lenders=lenders, conversation_id=conversation_id, message_id=message_id,
                          doc_session_id=doc_session_id, doc_message_id=doc_message_id, sources=sources,
                          unsupported=unsupported, confidence=confidence, state=state, error_state=error_state,
                          regenerated=regenerated, provider=provider, latency_ms=latency_ms)
            if report_pattern:
                c.execute("UPDATE answer_log SET report_pattern=? WHERE id=?", (report_pattern[:80], rid))
            if via == "voice":
                c.execute("UPDATE answer_log SET via='voice' WHERE id=?", (rid,))
            from app.services import multilingual          # the language answered in, and the English worked from
            from app.services.loan_cases import doc_scope            # a Document Chat turn is kept by session
            lang = multilingual.logged(uid, conversation_id or (doc_scope(doc_session_id) if doc_session_id else None),
                                       question)
            if lang:
                c.execute("UPDATE answer_log SET answer_language=?, working_text=?, language_source=? WHERE id=?",
                          (lang["answer_language"], redact(lang["working_text"], personal_values(case))[:TEXT_CHARS],
                           lang["language_source"], rid))
        _maybe_judge(rid, source, provider)
        return rid
    except Exception:
        log.exception("Could not record the answer for monitoring")
        return None


def _insert(c, uid, t, source, kind, question, answer, *, mode="", case=None, loan_type="", lenders=(),
            conversation_id=None, message_id=None, doc_session_id=None, doc_message_id=None, sources=None,
            unsupported=(), confidence=None, state="", error_state="", regenerated=False, provider="plan",
            latency_ms=None, rating=None, rating_reason=None) -> int:
    """Redact and store one answer at time t, and add it to that day's counts (inside the caller's transaction)."""
    from app.rag import entities, grounding, language, states
    personal = personal_values(case)
    q = redact(question, personal)[:TEXT_CHARS]
    a = redact(answer, personal)[:TEXT_CHARS]
    loan_type = (loan_type or (case or {}).get("loan_type") or "")[:60]
    named = list(dict.fromkeys([*lenders, *entities.find_banks(question or "")]))[:8]
    not_found = bool(answer) and kind == "answer" and (
        state in (states.KNOWLEDGE_BASE_GAP, states.RETRIEVAL_FAILURE) or grounding.is_not_found(answer))
    unsupported = [redact(u, personal)[:120] for u in unsupported][:20]
    conf = (confidence.get("level") if isinstance(confidence, dict) else confidence) or ""
    kept_sources = [_source_view(s_, personal, source) for s_ in (sources or [])[:12] if isinstance(s_, dict)]
    rating = rating if rating in ("up", "down") else None
    rid = c.execute(
        "INSERT INTO answer_log(ts, user_id, source, kind, mode, question, answer, group_key, loan_type, lenders, "
        "language, conversation_id, message_id, doc_session_id, doc_message_id, sources, not_found, flagged, "
        "unsupported, confidence, state, error_state, regenerated, provider, latency_ms, rating, rating_reason) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) RETURNING id",
        (iso(t), uid, source, kind, mode, q, a, group_key(q), loan_type, ", ".join(named),
         language.detect(question or "") or "en", conversation_id, message_id, doc_session_id, doc_message_id,
         json.dumps(kept_sources, ensure_ascii=False), int(not_found), int(bool(unsupported)),
         "; ".join(unsupported), str(conf)[:20], state or "", error_state or "", int(bool(regenerated)),
         provider or "plan", latency_ms, rating, rating_reason if rating else None)).fetchone()[0]
    _bump(c, t.date().isoformat(), source, kind, loan_type, answers=1, not_found=int(not_found),
          flagged=int(bool(unsupported)), errors=int(kind == "error"), regenerated=int(bool(regenerated)),
          thumbs_up=int(rating == "up"), thumbs_down=int(rating == "down"))
    return rid


def import_saved_chats(admin: dict) -> dict:
    """Copy the answers in partners' saved New Chat conversations into the log (redacted like new ones), dated by
    when they were given; older than the retention period are left out, and answers already in the log are
    skipped, so it can be run again. Document Chat history cannot be imported: those chats are deleted after a day."""
    from datetime import datetime, timezone
    from app.services import accounts
    cutoff = now() - timedelta(days=settings()["retention_days"])
    imported = skipped = old = 0
    with read() as c:
        convs = [dict(r) for r in c.execute("SELECT id, user_id, title, data, updated FROM conversations")]
    for conv in convs:
        try:
            data = json.loads(conv["data"] or "{}")
        except ValueError:
            continue
        msgs = data.get("messages") or []
        case = data.get("case") or {}
        fallback = datetime.fromisoformat(conv["updated"]) if conv["updated"] else now()
        if fallback.tzinfo is None:
            fallback = fallback.replace(tzinfo=timezone.utc)
        with transaction() as c:
            have = {r["message_id"] for r in c.execute(
                "SELECT message_id FROM answer_log WHERE user_id=? AND conversation_id=?", (conv["user_id"], conv["id"]))}
            for i, m in enumerate(msgs):
                kind = m.get("kind") or "answer"
                if m.get("role") != "assistant" or kind not in KINDS or not m.get("id"):
                    continue
                if (m.get("streaming") or m.get("stopped")) and not m.get("text"):
                    continue
                if str(m["id"]) in have:
                    skipped += 1
                    continue
                ts = (datetime.fromtimestamp(m["ts"] / 1000, timezone.utc).replace(microsecond=0)
                      if isinstance(m.get("ts"), (int, float)) and m["ts"] > 0 else fallback)
                if ts < cutoff:
                    old += 1
                    continue
                question = next((x.get("text") or "" for x in reversed(msgs[:i]) if x.get("role") == "user"), "")
                result = m.get("result") or {}
                if kind == "result":
                    amount = case.get("loan_amount")
                    question = "Lender recommendation" + (f": {case.get('loan_type')}" if case.get("loan_type") else "") + \
                        (f", amount {amount}" if amount else "")
                state = (m.get("state") or {}).get("state", "") if isinstance(m.get("state"), dict) else ""
                _insert(c, conv["user_id"], ts, "chat", kind, question, m.get("text") or m.get("error") or "",
                        mode=m.get("mode") or ("recommend" if kind == "result" else ""), case=case,
                        lenders=[result["top_lender"]] if result.get("top_lender") else [],
                        conversation_id=conv["id"], message_id=str(m["id"]), sources=m.get("sources") or [],
                        unsupported=(m.get("verification") or {}).get("unsupported") or [],
                        confidence=m.get("confidence"), state=state, error_state=m.get("errorState") or "",
                        rating=m.get("feedback"), rating_reason=m.get("feedbackReason"))
                imported += 1
    accounts.log(admin["id"], "answer_log_import", f"{imported} imported, {skipped} already there, {old} too old")
    return {"imported": imported, "skipped": skipped, "too_old": old, "conversations": len(convs)}


def _source_view(s_: dict, personal, source: str) -> dict:
    """Names only, and for Document Chat a short redacted excerpt: never whole passages or files."""
    out = {"ref": s_.get("ref"), "file": s_.get("file") or s_.get("title") or s_.get("source") or "",
           "label": s_.get("label") or s_.get("page") or ""}
    if source == "doc" and s_.get("excerpt"):
        out["excerpt"] = redact(s_["excerpt"], personal)[:EXCERPT_CHARS]
    return {k: (str(v)[:200] if isinstance(v, str) else v) for k, v in out.items() if v not in (None, "")}


def _bump(c, day: str, source: str, kind: str, loan_type: str, **counts):
    cols = ", ".join(counts)
    c.execute(f"INSERT INTO answer_daily(day, source, kind, loan_type, {cols}) VALUES (?,?,?,?,{','.join('?' * len(counts))}) "
              f"ON CONFLICT(day, source, kind, loan_type) DO UPDATE SET "
              + ", ".join(f"{k}=answer_daily.{k}+excluded.{k}" for k in counts),
              (day, source, kind, loan_type or "", *counts.values()))


def rate(user_id: int, rating: Optional[str], reason: Optional[str] = None, *, conversation_id=None, message_id=None,
         doc_session_id=None, doc_message_id=None):
    """A partner's thumbs up / down (or cleared) on an answer that is being monitored. Never raises."""
    try:
        if conversation_id and message_id:
            where, args = "conversation_id=? AND message_id=?", (conversation_id, message_id)
        elif doc_session_id and doc_message_id is not None:
            where, args = "doc_session_id=? AND doc_message_id=?", (doc_session_id, doc_message_id)
        else:
            return
        with transaction() as c:
            row = c.execute(f"SELECT id, ts, source, kind, loan_type, rating FROM answer_log WHERE user_id=? AND {where} "
                            "ORDER BY id DESC LIMIT 1", (user_id, *args)).fetchone()
            if row is None or row["rating"] == rating:
                return
            c.execute("UPDATE answer_log SET rating=?, rating_reason=? WHERE id=?", (rating, reason, row["id"]))
            delta = {"thumbs_up": 0, "thumbs_down": 0}
            if row["rating"] in ("up", "down"):
                delta[f"thumbs_{row['rating']}"] -= 1
            if rating in ("up", "down"):
                delta[f"thumbs_{rating}"] += 1
            _bump(c, row["ts"][:10], row["source"], row["kind"], row["loan_type"], **delta)
    except Exception:
        log.exception("Could not record the rating for monitoring")


# ------------------------------------------------------------------ AI-graded spot checks (off by default)
def _maybe_judge(rid: int, source: str, provider: str):
    s = settings()
    if not s["judge_enabled"] or not s["judge_provider_ack"] or provider != "plan":
        return
    if source == "doc" and not s["judge_doc_chat"]:
        return
    if random.random() * 100 >= s["judge_sample_pct"]:
        return
    _pool.submit(_judge_safely, rid)


def _judge_safely(rid: int):
    try:
        judge_one(rid)
    except Exception:
        log.exception("Answer spot check failed")


def judged_this_month() -> int:
    start = date.today().replace(day=1).isoformat()
    with read() as c:
        return c.execute("SELECT COUNT(*) FROM answer_log WHERE judge_at >= ?", (start,)).fetchone()[0]


def judge_one(rid: int) -> Optional[dict]:
    """Check one recorded answer's claims against what it was given, with redacted text only."""
    from app.rag import judge
    from app.services import rag_debug
    s = settings()
    if judged_this_month() >= s["judge_monthly_limit"]:
        return None
    with read() as c:
        row = c.execute("SELECT * FROM answer_log WHERE id=?", (rid,)).fetchone()
    if row is None or row["kind"] == "error" or not row["answer"]:
        return None
    if row["source"] == "chat" and row["conversation_id"]:
        t = rag_debug.trace_for_message(row["user_id"], row["conversation_id"], row["message_id"])
        context = redact(judge.sources_text((t or {}).get("data") or t or {}))
    else:
        context = "\n\n".join(f"[{x.get('ref', '')}] {x.get('file', '')} {x.get('label', '')}: {x.get('excerpt', '')}"
                              for x in json.loads(row["sources"] or "[]")) or "(no sources were given)"
    result = judge.judge(row["question"], row["answer"], {"prompt": {"context": context[:30000]}},
                         label="answer_spot_check")
    if result is None:
        return None
    with transaction() as c:
        c.execute("UPDATE answer_log SET judge_verdict=?, judge_detail=?, judge_at=? WHERE id=?",
                  (str(result.get("verdict") or "")[:20], json.dumps(result, default=str)[:20000], _now(), rid))
    return result


# ------------------------------------------------------------------ retention and account deletion
def purge() -> dict:
    """Rows older than the retention period are deleted (the daily counts stay; they carry no user or text)."""
    cutoff = iso(now() - timedelta(days=settings()["retention_days"]))
    with transaction() as c:
        n = c.execute("DELETE FROM answer_log WHERE ts < ?", (cutoff,)).rowcount
    from app.services import knowledge_gaps          # knowledge gap hits keep the same retention period
    try:
        gaps = knowledge_gaps.purge(settings()["retention_days"])
    except Exception:
        log.exception("Knowledge gap purge failed")
        gaps = 0
    return {"deleted": n, "gap_hits_deleted": gaps}


def forget_user(user_id: int):
    with transaction() as c:
        c.execute("DELETE FROM answer_log WHERE user_id=?", (user_id,))
        c.execute("DELETE FROM monitoring_ack WHERE user_id=?", (user_id,))
    _forget_cache()


_sweeper = None
_sweeper_lock = threading.Lock()


def ensure_sweeper():
    """Purge once now and every 6 hours (from the app's start-up warm-up, app/main.py)."""
    global _sweeper
    with _sweeper_lock:
        if _sweeper is not None and _sweeper.is_alive():
            return

        def run():
            while True:
                try:
                    purge()
                except Exception:
                    log.exception("Answer log purge failed")
                time.sleep(6 * 3600)

        _sweeper = threading.Thread(target=run, name="answer-log-purge", daemon=True)
        _sweeper.start()


# ------------------------------------------------------------------ admin: overview
def _days(days: int) -> str:
    return (date.today() - timedelta(days=max(1, min(days, 365)) - 1)).isoformat()


def overview(days: int = 30) -> dict:
    """Totals, rates and a daily series from the daily counts (they outlive the rows), plus breakdowns and the
    support conversations raised about answers."""
    since = _days(days)
    with read() as c:
        tot = c.execute("SELECT COALESCE(SUM(answers),0) AS answers, COALESCE(SUM(not_found),0) AS not_found, "
                        "COALESCE(SUM(flagged),0) AS flagged, COALESCE(SUM(errors),0) AS errors, "
                        "COALESCE(SUM(regenerated),0) AS regenerated, COALESCE(SUM(thumbs_up),0) AS thumbs_up, "
                        "COALESCE(SUM(thumbs_down),0) AS thumbs_down FROM answer_daily WHERE day >= ?", (since,)).fetchone()
        daily = [dict(r) for r in c.execute(
            "SELECT day, SUM(answers) AS answers, SUM(not_found) AS not_found, SUM(flagged) AS flagged, "
            "SUM(errors) AS errors, SUM(thumbs_down) AS thumbs_down FROM answer_daily WHERE day >= ? GROUP BY day "
            "ORDER BY day", (since,))]
        by = {}
        for col in ("source", "kind", "loan_type"):
            by[col] = [dict(r) for r in c.execute(
                f"SELECT {col} AS name, SUM(answers) AS answers, SUM(not_found) AS not_found, SUM(flagged) AS flagged, "
                f"SUM(errors) AS errors, SUM(thumbs_down) AS thumbs_down FROM answer_daily WHERE day >= ? "
                f"GROUP BY {col} ORDER BY SUM(answers) DESC LIMIT 15", (since,))]
        for col in ("provider", "language", "answer_language"):
            by[col] = [dict(r) for r in c.execute(
                f"SELECT {col} AS name, COUNT(*) AS answers, SUM(not_found) AS not_found, SUM(flagged) AS flagged, "
                f"SUM(CASE WHEN kind='error' THEN 1 ELSE 0 END) AS errors, "
                f"SUM(CASE WHEN rating='down' THEN 1 ELSE 0 END) AS thumbs_down FROM answer_log WHERE ts >= ? "
                f"GROUP BY {col} ORDER BY COUNT(*) DESC LIMIT 15", (since,))]
        lenders: dict = {}
        for r in c.execute("SELECT lenders, not_found, flagged FROM answer_log WHERE ts >= ? AND lenders != ''", (since,)):
            for name in r["lenders"].split(", "):
                x = lenders.setdefault(name, {"name": name, "answers": 0, "not_found": 0, "flagged": 0})
                x["answers"] += 1
                x["not_found"] += r["not_found"]
                x["flagged"] += r["flagged"]
        support = c.execute("SELECT COUNT(*) FROM support_conversations WHERE created >= ? AND "
                            "(ai_message_id IS NOT NULL OR doc_message_id IS NOT NULL)", (since,)).fetchone()[0]
        review = {r["review_status"]: r["n"] for r in c.execute(
            "SELECT review_status, COUNT(*) AS n FROM answer_log WHERE ts >= ? GROUP BY review_status", (since,))}
        open_tasks = c.execute("SELECT COUNT(*) FROM quality_tasks WHERE status='open'").fetchone()[0]
    t = {k: int(tot[k] or 0) for k in tot.keys()}
    rate_of = lambda n: round(100 * n / t["answers"], 1) if t["answers"] else 0.0
    by["lender"] = sorted(lenders.values(), key=lambda x: -x["answers"])[:15]
    return {"days": days, "since": since, "totals": {**t, "support": support},
            "rates": {k: rate_of(t[k]) for k in ("not_found", "flagged", "errors", "regenerated", "thumbs_down")}
                     | {"support": rate_of(support)},
            "daily": daily, "by": by, "review": review, "open_tasks": open_tasks}


# ------------------------------------------------------------------ admin: the answer list
def _filters(f: dict):
    where, args = ["1=1"], []
    if f.get("date_from"):
        where.append("a.ts >= ?"); args.append(_day(f["date_from"]).isoformat())
    if f.get("date_to"):
        where.append("a.ts < ?"); args.append((_day(f["date_to"]) + timedelta(days=1)).isoformat())
    for col in ("source", "kind", "loan_type", "review_status", "provider", "language", "answer_language"):
        if f.get(col):
            where.append(f"a.{col} = ?"); args.append(f[col])
    if f.get("user_id"):
        where.append("a.user_id = ?"); args.append(int(f["user_id"]))
    if f.get("lender"):
        where.append("a.lenders LIKE ?"); args.append(f"%{f['lender']}%")
    if f.get("q"):            # also the English the app worked from, so an English search finds Hindi / Marathi questions
        like = "%" + f["q"].strip().lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        where.append("(LOWER(a.question) LIKE ? ESCAPE '\\' OR LOWER(a.answer) LIKE ? ESCAPE '\\' "
                     "OR LOWER(a.working_text) LIKE ? ESCAPE '\\')"); args += [like, like, like]
    sig = f.get("signal")
    if sig:
        if sig not in _SIGNAL_SQL:
            raise QualityError("Unknown signal.")
        where.append(_SIGNAL_SQL[sig])
    return " AND ".join(where), args


_SIGNAL_SQL = {"not_found": "a.not_found = 1", "flagged": "a.flagged = 1", "error": "a.kind = 'error'",
               "thumbs_down": "a.rating = 'down'", "regenerated": "a.regenerated = 1",
               "low_confidence": "a.confidence = 'low'", "judge_fail": "a.judge_verdict = 'FAIL'",
               "support": "s.id IS NOT NULL"}


def _day(s: str) -> date:
    try:
        return date.fromisoformat(s)
    except ValueError:
        raise QualityError("Use dates like 2026-10-29.")


# the support conversation a partner raised about this answer, if any
_SUPPORT_JOIN = ("LEFT JOIN support_conversations s ON s.id = (SELECT MAX(x.id) FROM support_conversations x "
                 "WHERE x.user_id = a.user_id AND ((a.conversation_id IS NOT NULL AND x.ai_conversation_id = a.conversation_id "
                 "AND x.ai_message_id = a.message_id) OR (a.doc_session_id IS NOT NULL AND x.doc_session_id = a.doc_session_id "
                 "AND x.doc_message_id = a.doc_message_id)))")


def answers(f: dict, offset: int = 0, limit: int = 50) -> dict:
    where, args = _filters(f)
    limit, offset = max(1, min(int(limit), 200)), max(0, int(offset))
    sql = (f"SELECT a.id, a.ts, a.user_id, a.source, a.kind, a.mode, a.question, a.loan_type, a.lenders, a.not_found, "
           f"a.flagged, a.confidence, a.state, a.error_state, a.regenerated, a.provider, a.rating, a.review_status, "
           f"a.judge_verdict, a.report_pattern, a.via, a.language, a.answer_language, u.name AS user_name, u.email AS user_email, s.id AS support_id, "
           f"COUNT(*) OVER () AS total FROM answer_log a LEFT JOIN users u ON u.id = a.user_id {_SUPPORT_JOIN} "
           f"WHERE {where} ORDER BY a.ts DESC, a.id DESC LIMIT ? OFFSET ?")
    with read() as c:
        rows = [dict(r) for r in c.execute(sql, args + [limit, offset])]
    total = rows[0]["total"] if rows else 0
    for r in rows:
        r.pop("total", None)
        r["question"] = r["question"][:240]
        r["signals"] = _signals(r)
    return {"items": rows, "total": total, "offset": offset, "limit": limit}


def _signals(r: dict) -> List[str]:
    out = []
    if r.get("not_found"):
        out.append("not_found")
    if r.get("flagged"):
        out.append("flagged")
    if r.get("kind") == "error":
        out.append("error")
    if r.get("rating") == "down":
        out.append("thumbs_down")
    if r.get("support_id"):
        out.append("support")
    if r.get("confidence") == "low":
        out.append("low_confidence")
    if r.get("regenerated"):
        out.append("regenerated")
    if r.get("judge_verdict") == "FAIL":
        out.append("judge_fail")
    return out


def answer(rid: int, admin: dict) -> dict:
    """One answer in full (redacted as stored). Each opening is written to the activity log."""
    from app.services import accounts, rag_debug
    with read() as c:
        r = c.execute(f"SELECT a.*, u.name AS user_name, u.email AS user_email, s.id AS support_id "
                      f"FROM answer_log a LEFT JOIN users u ON u.id = a.user_id {_SUPPORT_JOIN} WHERE a.id=?",
                      (rid,)).fetchone()
        tasks = [dict(t) for t in c.execute("SELECT * FROM quality_tasks WHERE answer_id=? ORDER BY id", (rid,))] if r else []
    if r is None:
        raise QualityError("Answer not found.", 404)
    out = dict(r)
    out["sources"] = json.loads(out["sources"] or "[]")
    out["judge_detail"] = json.loads(out["judge_detail"]) if out.get("judge_detail") else None
    out["signals"] = _signals(out)
    out["tasks"] = tasks
    trace = None
    if out["source"] == "chat" and out["conversation_id"] and out["user_id"]:
        t = rag_debug.trace_for_message(out["user_id"], out["conversation_id"], out["message_id"])
        trace = (t or {}).get("id")
    out["trace_id"] = trace
    accounts.log(admin["id"], "answer_log_view", f"answer #{rid}")
    return out


# ------------------------------------------------------------------ admin: review and corrections
def review(ids: List[int], admin: dict, status: str, note: str = "", corrected: Optional[str] = None) -> int:
    from app.services import accounts
    if status not in REVIEW:
        raise QualityError("Unknown review status.")
    ids = [int(i) for i in ids][:500]
    if not ids:
        return 0
    with transaction() as c:
        n = c.execute(f"UPDATE answer_log SET review_status=?, reviewer=?, review_note=?, "
                      f"corrected_answer=COALESCE(?, corrected_answer), reviewed_at=? WHERE id IN ({','.join('?' * len(ids))})",
                      (status, admin["name"], (note or "").strip()[:2000],
                       (corrected or "").strip()[:8000] or None, _now(), *ids)).rowcount
    accounts.log(admin["id"], "answer_review", f"{status}: {n} answer(s) " + ", ".join(f"#{i}" for i in ids[:20]))
    return n


def to_golden(rid: int, admin: dict, item: dict) -> dict:
    """The reviewed question as a golden test (the reviewer supplies the reference answer)."""
    from app.services import accounts, rag_debug
    with read() as c:
        r = c.execute("SELECT * FROM answer_log WHERE id=?", (rid,)).fetchone()
    if r is None:
        raise QualityError("Answer not found.", 404)
    reference = (item.get("reference_answer") or r["corrected_answer"] or "").strip()
    if not reference:
        raise QualityError("Write the correct answer first.")
    g = rag_debug.golden_save({"question": r["question"], "reference_answer": reference, "approved_by": admin["name"],
                               "loan_type": item.get("loan_type") or r["loan_type"] or None,
                               **{k: item[k] for k in ("expected_answer", "expected_document", "expected_page", "category")
                                  if item.get(k) not in (None, "")},
                               "notes": f"from answer log #{rid}"})
    accounts.log(admin["id"], "answer_golden", f"answer #{rid} -> golden #{g['id']}")
    return g


def create_task(admin: dict, kind: str, title: str, detail: str = "", lender: str = "", loan_type: str = "",
                kb_path: str = "", answer_id: Optional[int] = None) -> dict:
    from app.services import accounts
    if kind not in TASK_KINDS:
        raise QualityError("Unknown task type.")
    title = (title or "").strip()[:200]
    if not title:
        raise QualityError("Give the task a title.")
    with transaction() as c:
        if answer_id is not None and not c.execute("SELECT 1 FROM answer_log WHERE id=?", (answer_id,)).fetchone():
            raise QualityError("Answer not found.", 404)
        tid = c.execute("INSERT INTO quality_tasks(kind, title, detail, lender, loan_type, kb_path, answer_id, created_by, "
                        "created) VALUES (?,?,?,?,?,?,?,?,?) RETURNING id",
                        (kind, title, (detail or "").strip()[:4000], (lender or "").strip()[:80],
                         (loan_type or "").strip()[:60], (kb_path or "").strip()[:500], answer_id, admin["name"],
                         _now())).fetchone()[0]
        row = dict(c.execute("SELECT * FROM quality_tasks WHERE id=?", (tid,)).fetchone())
    accounts.log(admin["id"], "quality_task_created", f"{kind} task #{tid}" + (f" from answer #{answer_id}" if answer_id else ""))
    return row


def tasks(status: str = "", kind: str = "") -> List[dict]:
    sql, args = "SELECT * FROM quality_tasks WHERE 1=1", []
    if status:
        sql += " AND status=?"; args.append(status)
    if kind:
        sql += " AND kind=?"; args.append(kind)
    with read() as c:
        return [dict(r) for r in c.execute(sql + " ORDER BY CASE status WHEN 'open' THEN 0 ELSE 1 END, id DESC LIMIT 500", args)]


def set_task(tid: int, admin: dict, status: str) -> dict:
    from app.services import accounts
    if status not in ("open", "done"):
        raise QualityError("Unknown task status.")
    with transaction() as c:
        n = c.execute("UPDATE quality_tasks SET status=?, done_by=?, done_at=? WHERE id=?",
                      (status, admin["name"] if status == "done" else None, _now() if status == "done" else None, tid)).rowcount
        if not n:
            raise QualityError("Task not found.", 404)
        row = dict(c.execute("SELECT * FROM quality_tasks WHERE id=?", (tid,)).fetchone())
    accounts.log(admin["id"], "quality_task_updated", f"task #{tid} {status}")
    return row


# ------------------------------------------------------------------ admin: grouped questions
def groups(kind: str = "unanswered", days: int = 30, limit: int = 50, show_fixed: bool = False) -> List[dict]:
    """The same question asked again and again: all of them (top), or those that went unanswered (not found or an
    error), each with how often, by how many partners, when last, and an example."""
    if kind not in ("unanswered", "top"):
        raise QualityError("Unknown list.")
    since = iso(now() - timedelta(days=max(1, min(days, 365))))
    extra = " AND (a.not_found = 1 OR a.kind = 'error')" if kind == "unanswered" else ""
    with read() as c:
        rows = [dict(r) for r in c.execute(
            f"SELECT a.group_key, COUNT(*) AS asked, COUNT(DISTINCT a.user_id) AS partners, MAX(a.ts) AS last_seen, "
            f"MAX(a.id) AS example_id, SUM(a.not_found) AS not_found, SUM(CASE WHEN a.kind='error' THEN 1 ELSE 0 END) AS errors, "
            f"SUM(CASE WHEN a.rating='down' THEN 1 ELSE 0 END) AS thumbs_down, MAX(a.loan_type) AS loan_type, "
            f"MAX(a.lenders) AS lenders, f.fixed_at, f.fixed_by, f.note AS fixed_note, f.kb_path AS fixed_kb_path "
            f"FROM answer_log a LEFT JOIN answer_gap_fixed f ON f.group_key = a.group_key "
            f"WHERE a.ts >= ? AND a.group_key != ''{extra} GROUP BY a.group_key, f.fixed_at, f.fixed_by, f.note, f.kb_path "
            f"ORDER BY COUNT(*) DESC, MAX(a.ts) DESC LIMIT ?", (since, max(1, min(limit, 200))))]
        examples = {r["id"]: r["question"] for r in c.execute(
            f"SELECT id, question FROM answer_log WHERE id IN ({','.join('?' * len(rows)) or 'NULL'})",
            [r["example_id"] for r in rows])}
    for r in rows:
        r["example"] = examples.get(r["example_id"], "")[:240]
        r["fixed"] = bool(r["fixed_at"]) and r["fixed_at"] >= r["last_seen"]    # asked again after the fix: open again
    return [r for r in rows if show_fixed or not r["fixed"]] if kind == "unanswered" else rows


def mark_fixed(group: str, admin: dict, note: str = "", kb_path: str = "", fixed: bool = True) -> dict:
    from app.services import accounts
    group = (group or "").strip()[:200]
    if not group:
        raise QualityError("Name the question group.")
    with transaction() as c:
        if fixed:
            c.execute("INSERT INTO answer_gap_fixed(group_key, note, kb_path, fixed_by, fixed_at) VALUES (?,?,?,?,?) "
                      "ON CONFLICT(group_key) DO UPDATE SET note=excluded.note, kb_path=excluded.kb_path, "
                      "fixed_by=excluded.fixed_by, fixed_at=excluded.fixed_at",
                      (group, (note or "").strip()[:1000], (kb_path or "").strip()[:500], admin["name"], _now()))
        else:
            c.execute("DELETE FROM answer_gap_fixed WHERE group_key=?", (group,))
    accounts.log(admin["id"], "answer_gap_fixed" if fixed else "answer_gap_reopened", group[:200])
    return {"ok": True}


# ------------------------------------------------------------------ admin: export
EXPORT_COLUMNS = ("id", "ts", "user_email", "source", "kind", "loan_type", "lenders", "answer_language", "question",
                  "signals", "rating", "review_status", "judge_verdict")


def export_csv(f: dict, admin: dict) -> str:
    """The filtered list as CSV (redacted text only; up to 5000 rows). Each export is written to the activity log."""
    import csv
    import io
    from app.services import accounts
    data = answers(f, 0, 200)
    rows, offset = list(data["items"]), 200
    while offset < min(data["total"], 5000):
        rows += answers(f, offset, 200)["items"]
        offset += 200
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(EXPORT_COLUMNS)
    for r in rows:
        w.writerow([", ".join(r["signals"]) if k == "signals" else r.get(k, "") for k in EXPORT_COLUMNS])
    accounts.log(admin["id"], "answer_log_export", f"{len(rows)} rows; filters "
                 + json.dumps({k: v for k, v in f.items() if v}, ensure_ascii=False)[:200])
    return buf.getvalue()
