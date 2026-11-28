"""Which language a partner gets answers in (MULTILINGUAL_PROMPT.md section 3, Stage 1).

Switch      MULTILINGUAL=off|shadow|on, and MULTILINGUAL_ONLY (empty = everyone, "admins", or emails) for the rollout.
            off: as before 2026-11-28 (each message's own language, app/rag/language.detect).
            shadow: decided and logged as below, answers unchanged.
            on: the rules below.
Per message the partner's own writing decides (language.detect). A reply that says nothing about language ("25 lakh",
"780", "हो", "Salaried", a tapped option: language.is_neutral) keeps the conversation's language. "Answer in English",
"मराठीत सांगा", "Hindi mein batao" switch the conversation. With nothing to go on, the account's preference (Auto /
English / हिंदी / मराठी) starts the conversation. The script follows the partner: Devanagari in, Devanagari out;
English letters in, English letters out.

Language codes are those of app/rag/language.py: None (English), "hi", "hi-latn", "mr", "mr-latn".
Each conversation's language belongs to one user and one conversation; deleting either deletes it."""
import logging
import threading
from collections import OrderedDict
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

from app.core.config import get_settings
from app.rag import language
from app.services import accounts, sqldb

log = logging.getLogger(__name__)
_ready = False
PREFERENCES = ("auto", "en", "hi", "mr")
LABELS = {"auto": "Auto", "en": "English", "hi": "हिंदी", "mr": "मराठी"}


# ------------------------------------------------------------------ switch
def mode() -> str:
    m = (get_settings().multilingual or "off").strip().lower()
    return m if m in ("off", "shadow", "on") else "off"


def allowed(user: Optional[dict]) -> bool:
    """The switch is not off and MULTILINGUAL_ONLY lets this account in."""
    if mode() == "off" or not user:
        return False
    only = (get_settings().multilingual_only or "").strip().lower()
    if not only:
        return True
    if only == "admins":
        return user.get("role") == "admin"
    return (user.get("email") or "").strip().lower() in {e.strip() for e in only.split(",") if e.strip()}


def _user(user_id: Optional[int]) -> Optional[dict]:
    if not user_id:
        return None
    try:
        return accounts.get_user(user_id)
    except Exception:
        return None


# ------------------------------------------------------------------ storage
def init_db():
    global _ready
    with closing(accounts._conn()) as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS language_prefs(user_id INTEGER PRIMARY KEY, language TEXT NOT NULL,
            updated TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS conversation_language(user_id INTEGER NOT NULL, conversation_id TEXT NOT NULL,
            language TEXT NOT NULL, source TEXT NOT NULL, updated TEXT NOT NULL,
            PRIMARY KEY (user_id, conversation_id));
        """)
        c.commit()
    _ready = True


def _ensure():
    if not _ready:
        init_db()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def preference(user_id: Optional[int]) -> str:
    """"auto" (default), "en", "hi" or "mr"."""
    if not user_id:
        return "auto"
    _ensure()
    with closing(accounts._conn()) as c:
        row = c.execute("SELECT language FROM language_prefs WHERE user_id=?", (user_id,)).fetchone()
    return row["language"] if row and row["language"] in PREFERENCES else "auto"


def set_preference(user_id: int, value: str) -> str:
    value = (value or "").strip().lower()
    if value not in PREFERENCES:
        raise ValueError("Choose one of: " + ", ".join(PREFERENCES))
    _ensure()
    with closing(accounts._conn()) as c:
        c.execute("INSERT INTO language_prefs(user_id, language, updated) VALUES (?,?,?) ON CONFLICT(user_id) "
                  "DO UPDATE SET language=excluded.language, updated=excluded.updated", (user_id, value, _now()))
        c.commit()
    return value


def conversation_language(user_id: Optional[int], conversation_id: Optional[str]) -> Optional[dict]:
    """{"language": code or "en", "source": "message" | "asked", "updated"} or None when nothing is stored."""
    if not user_id or not conversation_id:
        return None
    _ensure()
    with closing(accounts._conn()) as c:
        row = c.execute("SELECT language, source, updated FROM conversation_language WHERE user_id=? AND "
                        "conversation_id=?", (user_id, conversation_id)).fetchone()
    return dict(row) if row else None


def _store(user_id: int, conversation_id: str, lang: Optional[str], source: str):
    _ensure()
    with closing(accounts._conn()) as c:
        c.execute("INSERT INTO conversation_language(user_id, conversation_id, language, source, updated) "
                  "VALUES (?,?,?,?,?) ON CONFLICT(user_id, conversation_id) DO UPDATE SET language=excluded.language, "
                  "source=excluded.source, updated=excluded.updated",
                  (user_id, conversation_id, lang or "en", source, _now()))
        c.commit()


def forget(user_id: int, conversation_id: str, c=None):
    """Delete a conversation's language (when the conversation is deleted). c: the caller's open connection."""
    def run(conn):
        if sqldb.table_exists(conn, "conversation_language"):
            conn.execute("DELETE FROM conversation_language WHERE user_id=? AND conversation_id=?",
                         (user_id, conversation_id))
    if c is not None:
        run(c)
        return
    with closing(accounts._conn()) as conn:
        run(conn)
        conn.commit()


def forget_user(user_id: int, c=None):
    def run(conn):
        for table in ("conversation_language", "language_prefs"):
            if sqldb.table_exists(conn, table):
                conn.execute(f"DELETE FROM {table} WHERE user_id=?", (user_id,))
    if c is not None:
        run(c)
        return
    with closing(accounts._conn()) as conn:
        run(conn)
        conn.commit()


# ------------------------------------------------------------------ the decision
@dataclass
class Decision:
    language: Optional[str]          # the answer's language (None = English)
    detected: Optional[str]          # this message's own language (what search translation follows)
    source: str                      # "message", "asked", "conversation", "preference", "default"
    switched: bool = False           # the conversation's language changed with this message
    previous: Optional[str] = None
    translate: bool = False          # the message needs an English version for routing and search
    notes: dict = field(default_factory=dict)


_PREF_CODE = {"en": None, "hi": "hi", "mr": "mr", "auto": None}


def decide(text: str, user_id: Optional[int] = None, conversation_id: Optional[str] = None,
           store: bool = True) -> Decision:
    """The language to answer this message in (section 3 of MULTILINGUAL_PROMPT.md); stores the conversation's
    language when the message says something about it."""
    asked = language.asked_for(text)
    detected = language.detect(text)
    stored = conversation_language(user_id, conversation_id)
    previous = None if not stored or stored["language"] == "en" else stored["language"]
    if asked:
        lang, source = (None if asked == "en" else asked), "asked"
        if asked in ("hi", "mr") and previous in (f"{asked}-latn",) and not language._DEVANAGARI.search(text or ""):
            lang = previous                  # "Marathi madhe sang" in English letters: keep English letters
    elif detected:
        lang, source = detected, "message"
    elif language.is_neutral(text):
        if stored:
            lang, source = previous, "conversation"
        else:
            pref = preference(user_id)
            lang, source = _PREF_CODE.get(pref), ("preference" if pref in ("hi", "mr") else "default")
    else:
        lang, source = None, "message"      # a sentence in English
    switched = bool(stored) and source in ("asked", "message") and lang != previous
    if store and user_id and conversation_id and source in ("asked", "message"):
        try:
            _store(user_id, conversation_id, lang, source)
        except Exception:
            log.exception("Could not store the conversation's language")
    return Decision(lang, detected, source, switched, previous, language.needs_translation(detected))


# the decisions of recent turns, for the answer log (written by the route after the stream, in another context)
_RECENT: "OrderedDict[tuple, Decision]" = OrderedDict()
_RECENT_MAX = 500
_lock = threading.Lock()


def _remember(user_id, conversation_id, text: str, d: Decision):
    with _lock:
        _RECENT[(user_id, conversation_id, text)] = d
        _RECENT.move_to_end((user_id, conversation_id, text))
        while len(_RECENT) > _RECENT_MAX:
            _RECENT.popitem(last=False)


def logged(user_id: Optional[int], conversation_id: Optional[str], question: str) -> dict:
    """For the answer log: {"answer_language", "working_text", "language_source"} of the turn that answered this
    question ({} when there is none)."""
    with _lock:
        d = _RECENT.pop((user_id, conversation_id, question), None)
    if d is None:
        return {}
    return {"answer_language": d.language or "en", "working_text": d.notes.get("english") or "",
            "language_source": d.source}


def _tag_request(d: Decision) -> Decision:
    """The answer's language on the request in context (usage and cost per language, admin Billing overview)."""
    try:
        from app.rag import metering
        from app.services import usage
        res = getattr(metering.current(), "reservation", None)
        if res is not None:
            usage.tag_language(res.id, d.language)
    except Exception:
        log.exception("Could not tag the request's language")
    return d


def for_answer(text: str, user_id: Optional[int], conversation_id: Optional[str]) -> Decision:
    """The decision the chat uses, per the switch: off -> the message's own language, as before; shadow -> as before,
    with the new decision logged; on (for an allowed account) -> the new decision. The answer's language is noted
    on the request being metered."""
    return _tag_request(_for_answer(text, user_id, conversation_id))


def _for_answer(text: str, user_id: Optional[int], conversation_id: Optional[str]) -> Decision:
    old = language.detect(text)
    before = Decision(old, old, "message", translate=language.needs_translation(old))
    _remember(user_id, conversation_id, text, before)
    m = mode()
    if m == "off" or not allowed(_user(user_id)):
        return before
    try:
        new = decide(text, user_id, conversation_id)
    except Exception:
        log.exception("Could not decide the answer language")
        return before
    if m == "shadow":
        if new.language != old:
            log.info("multilingual shadow: %s would answer in %s (now %s, %s)", conversation_id, new.language or "en",
                     old or "en", new.source)
        before.notes.update({"shadow": new.language or "en", "shadow_source": new.source})
        return before
    new.notes["on"] = True                 # the app's own answers are translated too (app/rag/localise.py)
    _remember(user_id, conversation_id, text, new)
    return new


def current(user_id: Optional[int], conversation_id: Optional[str]) -> Optional[str]:
    """The conversation's stored language when MULTILINGUAL is on for this account (None = English or off). For app
    replies sent before a message is read (the checklist's "what is still pending?")."""
    if mode() != "on" or not allowed(_user(user_id)):
        return None
    stored = conversation_language(user_id, conversation_id)
    return None if not stored or stored["language"] == "en" else stored["language"]
