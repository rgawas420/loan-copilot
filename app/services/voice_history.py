"""Voice history (VOICE_V2_PLAN.md stage 5): which New Chat conversations were held by voice.

A voice chat is an ordinary chat: its spoken questions and the answers are the chat's own messages (spoken ones carry
via "voice"), so search, rename, archive and delete work as for any chat, and resuming it in text is just typing.
What voice adds is kept here, one row per voice session in a chat: when it started, how long it ran, how many
questions were spoken, the language and the loan type. No audio and no words are stored here.

Every row belongs to the chat's owner: a session is recorded only for a chat the caller owns, read back only for the
caller's own chats, and deleted with the chat (accounts.delete_conversation) or the account. Document Chat sessions
are not recorded: they are temporary (deleted within hours when unused) and are not in the chat history."""
from typing import Dict, Iterable, Optional

from app.services import sqldb
from app.services.db import iso, now, read, transaction

SCHEMA = """
CREATE TABLE IF NOT EXISTS voice_sessions(id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, conversation_id TEXT NOT NULL,
    started TEXT NOT NULL, seconds REAL NOT NULL DEFAULT 0, turns INTEGER NOT NULL DEFAULT 0,
    language TEXT NOT NULL DEFAULT '', loan_type TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS voice_sessions_conv ON voice_sessions(user_id, conversation_id);
"""
LANGUAGES = ("", "en", "hi", "hi-latn", "mr", "mr-latn")
MAX_SECONDS = 4 * 3600                                    # one session: longer is a forgotten tab, kept as 4 h


class HistoryError(ValueError):
    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


def init_db() -> None:
    with read() as c:
        c.executescript(SCHEMA)


def record(user_id: int, conversation_id: str, seconds: float, turns: int, language: Optional[str] = None,
           loan_type: Optional[str] = None) -> Optional[dict]:
    """A voice session in one of the caller's chats has ended. Nothing is kept when nothing was said (turns 0)."""
    from app.services import accounts
    if not conversation_id or not accounts.owns_conversation(user_id, conversation_id):
        raise HistoryError("Conversation not found.", 404)       # another user's chat is "not found", never "forbidden"
    try:
        seconds = float(seconds)
        turns = int(turns)
    except (TypeError, ValueError):
        raise HistoryError("seconds and turns must be numbers.")
    if seconds != seconds or seconds < 0 or turns < 0 or turns > 10_000:
        raise HistoryError("seconds and turns must be zero or more.")
    language = (language or "").strip().lower()
    if language not in LANGUAGES:
        raise HistoryError("Unknown language.")
    if not turns:
        return None
    row = (user_id, conversation_id, iso(now()), round(min(seconds, MAX_SECONDS), 1), turns, language,
           (loan_type or "").strip()[:80])
    init_db()
    with transaction() as c:
        c.execute("INSERT INTO voice_sessions(user_id, conversation_id, started, seconds, turns, language, loan_type) "
                  "VALUES (?,?,?,?,?,?,?)", row)
    return summary(user_id, [conversation_id]).get(conversation_id)


def _fold(rows) -> Dict[str, dict]:
    out: Dict[str, dict] = {}
    for r in rows:                                        # oldest first: the latest language / loan type wins
        v = out.setdefault(r["conversation_id"], {"sessions": 0, "seconds": 0.0, "turns": 0, "language": "",
                                                  "loan_type": "", "last": ""})
        v["sessions"] += 1
        v["seconds"] = round(v["seconds"] + r["seconds"], 1)
        v["turns"] += r["turns"]
        v["language"] = r["language"] or v["language"]
        v["loan_type"] = r["loan_type"] or v["loan_type"]
        v["last"] = r["started"]
    return out


def summary(user_id: int, conversation_ids: Iterable[str]) -> Dict[str, dict]:
    """For the caller's chats among these: {conversation id: {sessions, seconds, turns, language, loan_type, last}}.
    Chats without a voice session are left out."""
    ids = [i for i in dict.fromkeys(conversation_ids) if i]
    if not ids:
        return {}
    init_db()
    out: Dict[str, dict] = {}
    with read() as c:
        for k in range(0, len(ids), 400):
            part = ids[k:k + 400]
            rows = c.execute(f"SELECT * FROM voice_sessions WHERE user_id=? AND conversation_id IN "
                             f"({','.join('?' * len(part))}) ORDER BY id", (user_id, *part)).fetchall()
            out.update(_fold(rows))
    return out


def voice_chat_ids(user_id: int) -> set:
    """The caller's chats that have a voice session (the history's "Voice" filter)."""
    init_db()
    with read() as c:
        return {r["conversation_id"] for r in
                c.execute("SELECT DISTINCT conversation_id FROM voice_sessions WHERE user_id=?", (user_id,))}


def forget(user_id: int, conversation_id: str, c=None):
    """Delete a chat's voice sessions (when the chat is deleted). c: the caller's open connection."""
    def run(conn):
        if sqldb.table_exists(conn, "voice_sessions"):
            conn.execute("DELETE FROM voice_sessions WHERE user_id=? AND conversation_id=?", (user_id, conversation_id))
    if c is not None:
        run(c)
        return
    with transaction() as conn:
        run(conn)


def forget_user(user_id: int, c=None):
    """Account deletion: the account's voice sessions and voice settings."""
    def run(conn):
        for table in ("voice_sessions", "voice_prefs"):
            if sqldb.table_exists(conn, table):
                conn.execute(f"DELETE FROM {table} WHERE user_id=?", (user_id,))
    if c is not None:
        run(c)
        return
    with transaction() as conn:
        run(conn)
