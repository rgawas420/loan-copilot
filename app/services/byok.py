"""Bring your own key (BYOK): partners connect their own AI provider API key, and their requests then run on their
provider account instead of the plan's token allowance (app/rag/providers.py builds the models; the usage ledger
records those calls as billed_to='user_key').

Storage. One key per user and provider (byok_keys), encrypted at rest with AES-GCM under BYOK_ENCRYPTION_KEY; the
user id and provider are bound to each ciphertext as associated data, so a ciphertext copied into another row
does not decrypt. BYOK_ENCRYPTION_KEY can list several master keys (comma-separated): the first encrypts, any of
them decrypts, and `python -m app.services.byok rotate` re-encrypts every key under the first. A key saved "for
this session only" lives in this process's memory, tied to the login session, and is never written to disk (it
is gone on logout, session expiry or restart; the app runs one worker, see the Dockerfile).

A key is stored only after a minimal call on the chosen models succeeded. After that it never leaves the server:
the browser sees the provider, the last 4 characters, the dates and the status. Deleting a key (or the account)
overwrites and removes the ciphertext at once. Each add / remove / test is written to the activity log, without
key material.

Routing. credentials_for() decides, per request, whether the user's key answers: BYOK enabled, the provider
enabled by the admin, the plan allows BYOK, and the user chose "Use my key". A key that cannot be used then
(unreadable, or saved in another session) raises ByokError: the app's keys are never used instead unless the user
retries on their plan."""
import base64
import dataclasses
import hashlib
import logging
import os
import threading
import time
from typing import Optional

from app.core.config import get_settings
from app.core.logging import remember_secret
from app.rag import providers
from app.rag.providers import ByokError, Credentials
from app.services import sqldb
from app.services.db import iso, now, read, transaction

log = logging.getLogger(__name__)

MODES = ("plan", "user_key")
KEY_UNREADABLE, KEY_MISSING = providers.KEY_UNREADABLE, providers.KEY_MISSING
_TRANSIENT = (providers.RATE_LIMIT, providers.UNAVAILABLE, providers.ERROR)   # not worth a status change
_TOUCH_S = 300                                    # last_used is written at most this often per key


class ByokKeyError(Exception):
    """A key could not be saved or used as asked; message is safe to show, reason is machine-readable."""

    def __init__(self, message: str, reason: str = "invalid", status: int = 400):
        super().__init__(message)
        self.reason, self.status = reason, status


# ------------------------------------------------------------------ schema
def init_db():
    with read() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS byok_keys(id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, provider TEXT NOT NULL,
            ciphertext TEXT NOT NULL, key_last4 TEXT NOT NULL, fingerprint TEXT NOT NULL, fast_model TEXT NOT NULL,
            answer_model TEXT NOT NULL, base_url TEXT, status TEXT NOT NULL DEFAULT 'ok', created TEXT NOT NULL,
            last_used TEXT, last_tested TEXT, UNIQUE(user_id, provider));
        CREATE TABLE IF NOT EXISTS byok_prefs(user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
            mode TEXT NOT NULL DEFAULT 'plan', active_provider TEXT, own_failover INTEGER NOT NULL DEFAULT 0,
            updated TEXT);
        """)


def check_startup():
    """BYOK on in production needs a valid master key: refuse to start without one (keys would be unreadable)."""
    s = get_settings()
    if not s.byok_enabled:
        return
    try:
        masters = _masters()
    except ValueError as e:
        raise RuntimeError(f"BYOK_ENCRYPTION_KEY is invalid: {e}")
    if not masters:
        if s.app_env == "production":
            raise RuntimeError("BYOK_ENABLED is on but BYOK_ENCRYPTION_KEY is empty. Generate one with "
                               "`python -m app.services.byok generate-key`, or set BYOK_ENABLED=false.")
        log.warning("BYOK_ENCRYPTION_KEY is empty: partners can connect keys for one session only")


# ------------------------------------------------------------------ encryption
def generate_key() -> str:
    return base64.urlsafe_b64encode(os.urandom(32)).decode()


def _masters() -> list:
    """[(key id, 32-byte key)], the first one encrypting."""
    out = []
    for part in (get_settings().byok_encryption_key or "").split(","):
        part = part.strip()
        if not part:
            continue
        try:
            raw = base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))
        except Exception:
            raise ValueError("each key must be url-safe base64")
        if len(raw) != 32:
            raise ValueError("each key must be 32 bytes (generate one with `python -m app.services.byok generate-key`)")
        out.append((hashlib.sha256(raw).hexdigest()[:8], raw))
    return out


def can_store() -> bool:
    try:
        return bool(_masters())
    except ValueError:
        return False


def _aad(user_id: int, provider: str) -> bytes:
    return f"byok:{user_id}:{provider}".encode()


def encrypt(user_id: int, provider: str, plaintext: str) -> str:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    masters = _masters()
    if not masters:
        raise ByokKeyError("Saving keys is not set up on this server. Use \"this session only\", or ask an admin.",
                        "not_configured", 503)
    kid, key = masters[0]
    nonce = os.urandom(12)
    ct = AESGCM(key).encrypt(nonce, plaintext.encode(), _aad(user_id, provider))
    return f"v1:{kid}:{base64.urlsafe_b64encode(nonce + ct).decode()}"


def decrypt(user_id: int, provider: str, token: str) -> str:
    """The key, or ValueError when no master key opens it (wrong row, rotated away, corrupted)."""
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    try:
        version, kid, body = token.split(":", 2)
        blob = base64.urlsafe_b64decode(body)
    except Exception:
        raise ValueError("malformed ciphertext")
    if version != "v1":
        raise ValueError("unknown ciphertext version")
    for k, key in sorted(_masters(), key=lambda m: m[0] != kid):      # the named master key first
        try:
            return AESGCM(key).decrypt(blob[:12], blob[12:], _aad(user_id, provider)).decode()
        except InvalidTag:
            continue
    raise ValueError("no master key opens this ciphertext")


def rotate() -> int:
    """Re-encrypt every stored key under the first master key. Returns the number of keys rewritten."""
    n = 0
    with transaction() as c:
        for r in c.execute("SELECT id, user_id, provider, ciphertext FROM byok_keys").fetchall():
            plain = decrypt(r["user_id"], r["provider"], r["ciphertext"])
            c.execute("UPDATE byok_keys SET ciphertext=? WHERE id=?", (encrypt(r["user_id"], r["provider"], plain), r["id"]))
            n += 1
    return n


# ------------------------------------------------------------------ session-only keys (memory)
_lock = threading.Lock()
_sessions: dict = {}                  # session token hash -> {"user_id", "expires" (monotonic), "keys": {provider: {...}}}
_touched: dict = {}                   # (user id, provider) -> monotonic time last_used was written


def _sid(token: Optional[str]) -> Optional[str]:
    return hashlib.sha256(token.encode()).hexdigest() if token else None


def _session_keys(user_id: int, token: Optional[str]) -> dict:
    sid = _sid(token)
    with _lock:
        t = time.monotonic()
        for k in [k for k, v in _sessions.items() if v["expires"] < t]:
            del _sessions[k]
        entry = _sessions.get(sid) if sid else None
        return dict(entry["keys"]) if entry and entry["user_id"] == user_id else {}


def forget_session(token: Optional[str]):
    """Logout: the session's keys are gone."""
    sid = _sid(token)
    if sid:
        with _lock:
            _sessions.pop(sid, None)


def _forget_user_sessions(user_id: int, provider: Optional[str] = None):
    with _lock:
        for sid, entry in list(_sessions.items()):
            if entry["user_id"] != user_id:
                continue
            if provider is None:
                del _sessions[sid]
            else:
                entry["keys"].pop(provider, None)


# ------------------------------------------------------------------ views
def _key_view(provider: str, d: dict, session_only: bool) -> dict:
    return {"provider": provider, "label": providers.REGISTRY[provider].label, "last4": d["key_last4"],
            "fast_model": d["fast_model"], "answer_model": d["answer_model"], "base_url": d.get("base_url"),
            "status": d.get("status") or "ok", "status_message": _status_message(provider, d.get("status")),
            "created": d.get("created"), "last_used": d.get("last_used"), "last_tested": d.get("last_tested"),
            "session_only": session_only}


def _status_message(provider: str, status: Optional[str]) -> Optional[str]:
    return None if status in (None, "ok") else providers.message(provider, status)


def get_prefs(user_id: int) -> dict:
    with read() as c:
        r = c.execute("SELECT * FROM byok_prefs WHERE user_id=?", (user_id,)).fetchone()
    return {"mode": r["mode"], "active_provider": r["active_provider"], "own_failover": bool(r["own_failover"])} \
        if r else {"mode": "plan", "active_provider": None, "own_failover": False}


def _put_prefs(c, user_id: int, mode: str, active: Optional[str], own_failover: bool):
    c.execute("""INSERT INTO byok_prefs(user_id, mode, active_provider, own_failover, updated) VALUES (?,?,?,?,?)
                 ON CONFLICT(user_id) DO UPDATE SET mode=excluded.mode, active_provider=excluded.active_provider,
                 own_failover=excluded.own_failover, updated=excluded.updated""",
              (user_id, mode, active, int(own_failover), iso(now())))


def _stored(user_id: int) -> dict:
    with read() as c:
        return {r["provider"]: dict(r) for r in c.execute(
            """SELECT provider, key_last4, fast_model, answer_model, base_url, status, created, last_used, last_tested
               FROM byok_keys WHERE user_id=?""", (user_id,))}


def keys(user_id: int, token: Optional[str]) -> list:
    """The user's keys (session-only ones first: they replace a stored key of the same provider in this session)."""
    out = {p: _key_view(p, d, True) for p, d in _session_keys(user_id, token).items()}
    for p, d in _stored(user_id).items():
        out.setdefault(p, _key_view(p, d, False))
    return [out[p] for p in providers.REGISTRY if p in out]


def plan_allows(user_id: int) -> bool:
    from app.services import usage
    return bool(usage.plan_for(user_id).get("byok_allowed", True))


def overview(user: dict, token: Optional[str]) -> dict:
    """Everything the settings screen shows (never a key)."""
    s = get_settings()
    from app.services import billing
    cfg = billing.get_settings_all()
    conf = providers.admin_config(cfg)
    avail = [{"name": n, "label": p.label, "models": conf[n]["models"], "default_fast": p.fast,
              "default_answer": p.answer, "vision": p.vision, "needs_base_url": n == "openai_compatible",
              "hosts": conf[n].get("hosts")}
             for n, p in providers.REGISTRY.items() if providers.enabled(n, cfg)]
    return {"enabled": s.byok_enabled, "plan_allows": plan_allows(user["id"]), "can_store": can_store(),
            "providers": avail, "keys": keys(user["id"], token), "prefs": get_prefs(user["id"]),
            "notice": "Answer quality and speed depend on the provider and model you pick. Your provider bills "
                      "you for these requests under its own pricing; they do not use your plan's tokens."}


def admin_view(user_id: int) -> dict:
    """For the admin's user detail: provider, last 4 and status of each stored key (never the key)."""
    with _lock:
        live = sum(1 for e in _sessions.values() if e["user_id"] == user_id and e["keys"])
    return {"keys": [_key_view(p, d, False) for p, d in _stored(user_id).items()], "session_keys": live,
            **get_prefs(user_id)}


# ------------------------------------------------------------------ changes
def _audit(user_id: int, action: str, detail: str):
    from app.services import accounts
    try:
        accounts.log(user_id, action, detail)
    except Exception:
        log.exception("Could not write the activity log")


def _check_models(provider: str, fast: str, answer: str, cfg: Optional[dict] = None) -> tuple:
    p = providers.REGISTRY[provider]
    fast, answer = (fast or p.fast).strip(), (answer or p.answer).strip()
    if not fast or not answer:
        raise ByokKeyError("Choose a fast model and an answer model.", "model_required")
    allowed = providers.admin_config(cfg)[provider]["models"]
    if provider != "openai_compatible" or allowed:     # an empty OpenAI-compatible list: any model the host offers
        for m in {fast, answer}:
            if m not in allowed:
                raise ByokKeyError(f"{m} is not one of the models allowed for {p.label}.", "model_not_allowed")
    if len(fast) > 120 or len(answer) > 120:
        raise ByokKeyError("Model names are at most 120 characters.", "model_not_allowed")
    return fast, answer


def _test(user_id: int, provider: str, api_key: str, fast: str, answer: str, base_url: Optional[str]) -> Optional[str]:
    """None when the key works with both models, else the reason (see providers.test_key)."""
    for m in dict.fromkeys([answer, fast]):
        why = providers.test_key(provider, api_key, m, base_url, user_id=user_id)
        if why:
            return why
    return None


def save_key(user: dict, token: Optional[str], provider: str, api_key: str, fast_model: str = "",
             answer_model: str = "", base_url: Optional[str] = None, session_only: bool = False) -> dict:
    """Check the key with a minimal call and store it only when the call works. Raises ByokKeyError."""
    from app.services import billing
    uid = user["id"]
    cfg = billing.get_settings_all()
    if not providers.enabled(provider, cfg):
        raise ByokKeyError("This provider is not available.", "provider_disabled")
    if not plan_allows(uid):
        raise ByokKeyError("Your plan does not include using your own API key.", "plan_disallows", 403)
    api_key = (api_key or "").strip()
    if not 8 <= len(api_key) <= 500 or any(ch.isspace() for ch in api_key):
        raise ByokKeyError("That does not look like an API key. Paste the whole key, without spaces.", "malformed")
    fast, answer = _check_models(provider, fast_model, answer_model, cfg)
    if provider == "openai_compatible":
        try:
            base_url = providers.check_base_url(base_url or "", providers.admin_config(cfg)["openai_compatible"]["hosts"])
        except providers.UnsafeURL as e:
            raise ByokKeyError(str(e), "bad_base_url")
    else:
        base_url = None
    if not session_only and not can_store():
        raise ByokKeyError("Saving keys is not set up on this server. Use \"this session only\", or ask an admin.",
                        "not_configured", 503)
    remember_secret(api_key)
    why = _test(uid, provider, api_key, fast, answer, base_url)
    _audit(uid, "byok_key_tested", f"{provider}: {why or 'ok'}")
    if why:
        raise ByokKeyError(providers.message(provider, why), why, 422)
    t = iso(now())
    row = {"key_last4": providers.last4(api_key), "fast_model": fast, "answer_model": answer, "base_url": base_url,
           "status": "ok", "created": t, "last_used": None, "last_tested": t}
    if session_only:
        sid = _sid(token)
        if not sid:
            raise ByokKeyError("Log in again to add a key for this session.", "no_session", 401)
        with _lock:
            entry = _sessions.setdefault(sid, {"user_id": uid, "keys": {}, "expires": 0})
            entry["expires"] = time.monotonic() + get_settings().session_days * 86400
            entry["keys"][provider] = {**row, "api_key": api_key}
    else:
        with transaction() as c:
            c.execute("""INSERT INTO byok_keys(user_id, provider, ciphertext, key_last4, fingerprint, fast_model,
                         answer_model, base_url, status, created, last_tested) VALUES (?,?,?,?,?,?,?,?,?,?,?)
                         ON CONFLICT(user_id, provider) DO UPDATE SET ciphertext=excluded.ciphertext,
                         key_last4=excluded.key_last4, fingerprint=excluded.fingerprint, fast_model=excluded.fast_model,
                         answer_model=excluded.answer_model, base_url=excluded.base_url, status='ok',
                         created=excluded.created, last_used=NULL, last_tested=excluded.last_tested""",
                      (uid, provider, encrypt(uid, provider, api_key), row["key_last4"],
                       providers.fingerprint(api_key), fast, answer, base_url, "ok", t, t))
        _forget_user_sessions(uid, provider)          # the stored key replaces a session-only one
    with transaction() as c:
        prefs = get_prefs(uid)
        if not prefs["active_provider"]:
            _put_prefs(c, uid, prefs["mode"], provider, prefs["own_failover"])
    _audit(uid, "byok_key_added", provider + (" (this session only)" if session_only else ""))
    return _key_view(provider, row, session_only)


def _plain(uid: int, token: Optional[str], provider: str) -> tuple:
    """(key, row, session_only) of the user's key for a provider; ByokKeyError when there is none."""
    sess = _session_keys(uid, token).get(provider)
    if sess:
        return sess["api_key"], sess, True
    with read() as c:
        r = c.execute("SELECT * FROM byok_keys WHERE user_id=? AND provider=?", (uid, provider)).fetchone()
    if r is None:
        raise ByokKeyError("No key saved for this provider.", "not_found", 404)
    try:
        key = decrypt(uid, provider, r["ciphertext"])
    except ValueError:
        raise ByokKeyError(providers.message(provider, KEY_UNREADABLE), KEY_UNREADABLE, 409)
    remember_secret(key)
    return key, dict(r), False


def _set_status(uid: int, provider: str, status: str, tested: bool = False):
    with _lock:
        for entry in _sessions.values():
            if entry["user_id"] == uid and provider in entry["keys"]:
                entry["keys"][provider]["status"] = status
                if tested:
                    entry["keys"][provider]["last_tested"] = iso(now())
    with transaction() as c:
        c.execute("UPDATE byok_keys SET status=?" + (", last_tested=?" if tested else "") + " WHERE user_id=? AND provider=?",
                  (status, iso(now()), uid, provider) if tested else (status, uid, provider))


def test_saved(user: dict, token: Optional[str], provider: str) -> dict:
    uid = user["id"]
    key, row, session_only = _plain(uid, token, provider)
    why = _test(uid, provider, key, row["fast_model"], row["answer_model"], row.get("base_url"))
    _set_status(uid, provider, why or "ok", tested=True)
    _audit(uid, "byok_key_tested", f"{provider}: {why or 'ok'}")
    view = next(k for k in keys(uid, token) if k["provider"] == provider)
    return {**view, "ok": why is None, "message": providers.message(provider, why) if why else "The key works."}


def update_models(user: dict, token: Optional[str], provider: str, fast_model: str, answer_model: str) -> dict:
    """Change the models of a saved key (checked with the key before they are kept)."""
    uid = user["id"]
    fast, answer = _check_models(provider, fast_model, answer_model)
    key, row, session_only = _plain(uid, token, provider)
    why = _test(uid, provider, key, fast, answer, row.get("base_url"))
    _audit(uid, "byok_key_tested", f"{provider}: {why or 'ok'}")
    if why:
        raise ByokKeyError(providers.message(provider, why), why, 422)
    if session_only:
        with _lock:
            for entry in _sessions.values():
                if entry["user_id"] == uid and provider in entry["keys"]:
                    entry["keys"][provider].update(fast_model=fast, answer_model=answer, status="ok")
    else:
        with transaction() as c:
            c.execute("""UPDATE byok_keys SET fast_model=?, answer_model=?, status='ok', last_tested=?
                         WHERE user_id=? AND provider=?""", (fast, answer, iso(now()), uid, provider))
    return next(k for k in keys(uid, token) if k["provider"] == provider)


def _erase(c, where: str, args: tuple):
    """Overwrite, then delete (secure_delete zeroes the freed pages; the WAL is checkpointed so no copy stays).
    On Postgres the old row version stays on disk until VACUUM reclaims it (the key in it is still encrypted)."""
    c.execute("PRAGMA secure_delete = ON")
    zeros = "repeat('0', length(ciphertext))" if isinstance(c, sqldb.PgConnection) else "zeroblob(length(ciphertext))"
    c.execute(f"UPDATE byok_keys SET ciphertext={zeros}, key_last4='', fingerprint='' WHERE {where}", args)
    c.execute(f"DELETE FROM byok_keys WHERE {where}", args)


def _checkpoint():
    try:
        with read() as c:
            c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    except Exception:
        log.warning("Could not checkpoint the database after removing a key")


def delete_key(user: dict, token: Optional[str], provider: str) -> bool:
    uid = user["id"]
    found = bool(_session_keys(uid, token).get(provider))
    _forget_user_sessions(uid, provider)
    with transaction() as c:
        found = bool(c.execute("SELECT 1 FROM byok_keys WHERE user_id=? AND provider=?", (uid, provider)).fetchone()) or found
        _erase(c, "user_id=? AND provider=?", (uid, provider))
        prefs = get_prefs(uid)
        if prefs["active_provider"] == provider:       # nothing to answer with: back to the plan
            _put_prefs(c, uid, "plan", None, prefs["own_failover"])
    _checkpoint()
    if found:
        _audit(uid, "byok_key_removed", provider)
    return found


def forget_user(user_id: int):
    """Account deletion: every key of the user, stored or in memory, removed at once."""
    _forget_user_sessions(user_id)
    with transaction() as c:
        _erase(c, "user_id=?", (user_id,))
        c.execute("DELETE FROM byok_prefs WHERE user_id=?", (user_id,))
    _checkpoint()


def set_prefs(user: dict, token: Optional[str], mode: str, active_provider: Optional[str] = None,
              own_failover: Optional[bool] = None) -> dict:
    uid = user["id"]
    if mode not in MODES:
        raise ByokKeyError("Mode must be plan or user_key.", "bad_mode")
    prefs = get_prefs(uid)
    active = active_provider or prefs["active_provider"]
    if mode == "user_key":
        if not get_settings().byok_enabled:
            raise ByokKeyError("Using your own API key is not available.", "disabled", 403)
        if not plan_allows(uid):
            raise ByokKeyError("Your plan does not include using your own API key.", "plan_disallows", 403)
        if not active or active not in {k["provider"] for k in keys(uid, token)}:
            raise ByokKeyError("Add a key for this provider first.", "not_found", 404)
        if not providers.enabled(active):
            raise ByokKeyError("This provider is not available.", "provider_disabled")
    elif active and active not in {k["provider"] for k in keys(uid, token)}:
        active = None
    with transaction() as c:
        _put_prefs(c, uid, mode, active, prefs["own_failover"] if own_failover is None else own_failover)
    _audit(uid, "byok_mode", f"{mode}" + (f": {active}" if mode == "user_key" else ""))
    return get_prefs(uid)


# ------------------------------------------------------------------ per request
def _creds(uid: int, token: Optional[str], provider: str) -> Credentials:
    try:
        key, row, _ = _plain(uid, token, provider)
    except ByokKeyError as e:
        raise ByokError(provider, KEY_UNREADABLE if e.reason == KEY_UNREADABLE else KEY_MISSING)
    return Credentials(uid, provider, key, row["fast_model"], row["answer_model"], row.get("base_url"))


def credentials_for(user: Optional[dict], token: Optional[str], use_plan: bool = False) -> Optional[Credentials]:
    """The credentials this request runs on, or None for the app's keys (the plan). Raises ByokError when the
    user chose their key but it cannot be used now (the route offers a retry on the plan)."""
    s = get_settings()
    if use_plan or user is None or not s.byok_enabled:
        return None
    uid = user["id"]
    prefs = get_prefs(uid)
    provider = prefs["active_provider"]
    if prefs["mode"] != "user_key" or not provider:
        return None
    from app.services import billing
    cfg = billing.get_settings_all()
    if not providers.enabled(provider, cfg) or not plan_allows(uid):
        return None                                   # BYOK not offered to this user now: they are a plan user
    creds = _creds(uid, token, provider)
    if prefs["own_failover"]:
        for k in keys(uid, token):
            if k["provider"] != provider and providers.enabled(k["provider"], cfg):
                try:
                    creds = dataclasses.replace(creds, backup=_creds(uid, token, k["provider"]))
                except ByokError:
                    continue
                break
    _touch(uid, provider)
    return creds


def _touch(uid: int, provider: str):
    t = time.monotonic()
    if t - _touched.get((uid, provider), -_TOUCH_S) < _TOUCH_S:
        return
    _touched[(uid, provider)] = t
    stamp = iso(now())
    with _lock:
        for entry in _sessions.values():
            if entry["user_id"] == uid and provider in entry["keys"]:
                entry["keys"][provider]["last_used"] = stamp
    try:
        with transaction() as c:
            c.execute("UPDATE byok_keys SET last_used=? WHERE user_id=? AND provider=?", (stamp, uid, provider))
    except Exception:
        log.exception("Could not note the key's last use")


def note_failure(creds: Credentials, reason: str):
    """A call on the user's key failed: keep a lasting reason (bad key, no credit, model refused) as its status."""
    if reason not in _TRANSIENT:
        _set_status(creds.user_id, creds.provider, reason)


def plan_has_quota(user_id: int) -> bool:
    """Whether a retry on the plan could be answered (offered with a failed own-key request)."""
    from app.services import usage
    try:
        u = usage.current_usage(user_id)
    except Exception:
        return False
    return not u.get("blocked") and u.get("remaining", 0) > 0


if __name__ == "__main__":                            # python -m app.services.byok generate-key | rotate
    import sys
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "generate-key":
        print(generate_key())
    elif cmd == "rotate":
        init_db()
        print(f"Re-encrypted {rotate()} key(s) under the first BYOK_ENCRYPTION_KEY.")
    else:
        print("usage: python -m app.services.byok generate-key | rotate")
        sys.exit(2)
