"""New Chat settings an admin can change in the console (Admin > New Chat), over the .env defaults, and the metrics
shown beside them.

The settings are fields of app.core.config.Settings (RAG_MAX_TOKENS, RAG_TOP_K, CHAT_HISTORY_TURNS, ...). Every
reader already calls get_settings() each time, so refresh() writes the stored values onto that object and every
reader sees them, with no change at each call site. The .env values are remembered first and are the "defaults".

refresh() runs at the start of each New Chat answer and reads the database at most once per CONF_TTL_S, so a change
made in another process applies there within that time; a change made here applies at once. It never runs at startup,
so the golden-test autorun (which compares the startup configuration) is not triggered by a console change.

Some of these are shared: the answer model settings (output tokens, temperature, reasoning effort) are also used by
Document Chat's answers, and OPENAI_MAX_OUTPUT_TOKENS by every OpenAI call. A plan's max_output_tokens still caps a
partner's answer on top of these."""
import json
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Optional

from app.core.config import get_settings
from app.services.db import iso, read, transaction

# key: (type, lowest, highest) for numbers; (str, choices) for choices
SETTINGS = {
    "rag_max_tokens": (int, 200, 32000),
    "openai_max_output_tokens": (int, 1000, 128000),
    "rag_temperature": (float, 0.0, 1.0),
    "rag_reasoning_effort": (str, ("", "low", "medium", "high")),
    "openai_reasoning_effort": (str, ("minimal", "low", "medium", "high")),
    "rag_top_k": (int, 1, 20),
    "rag_candidates": (int, 5, 200),
    "rag_min_relevance": (float, 0.0, 1.0),
    "chat_history_turns": (int, 0, 30),
    "chat_history_chars": (int, 100, 10000),
    "chat_attachment_chars": (int, 2000, 200000),
    "live_check": (bool,),
    "rag_query_rewrite": (bool,),
    "chat_followup_router": (bool,),
}

CONF_TTL_S = 5.0
_SCHEMA = "CREATE TABLE IF NOT EXISTS chat_settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);"

_lock = threading.Lock()
# The value each key had before refresh() first wrote an admin value over it, for the Settings object in use. Only the
# keys an admin saved are ever touched, so a value set some other way (tests, a later .env reload) is left alone.
_owner: list = [None]           # id() of the Settings object _env belongs to
_env: dict = {}
_read_at = 0.0


class ChatSettingsError(Exception):
    pass


def _init(c) -> None:
    """Create the table (on a plain connection: executescript would end a write transaction). Cheap, and read at most
    once per CONF_TTL_S, so it is not cached (tests switch databases)."""
    c.executescript(_SCHEMA)


def init_db() -> None:
    with read() as c:
        _init(c)


def _snapshot(s) -> dict:
    if _owner[0] != id(s):                                   # a new Settings object (get_settings.cache_clear())
        _env.clear()
        _owner[0] = id(s)
    return _env


def defaults() -> dict:
    """The .env values: as they were before refresh() wrote the admin's over them."""
    s = get_settings()
    with _lock:
        env = _snapshot(s)
        return {k: env[k] if k in env else getattr(s, k) for k in SETTINGS}


def stored() -> dict:
    with read() as c:
        _init(c)
        return {r["key"]: json.loads(r["value"]) for r in c.execute("SELECT key, value FROM chat_settings")
                if r["key"] in SETTINGS}


def conf() -> dict:
    """The settings in force: the admin's values over the .env defaults."""
    return {**defaults(), **stored()}


def _apply(values: dict) -> None:
    """Write the admin's values onto the Settings object; put back the .env value of a key no longer stored."""
    s = get_settings()
    with _lock:
        env = _snapshot(s)
        for k in [k for k in env if k not in values]:
            object.__setattr__(s, k, env.pop(k))
        for k, v in values.items():
            if k not in env:
                env[k] = getattr(s, k)
            object.__setattr__(s, k, v)


def refresh(force: bool = False) -> None:
    """Write the stored values onto the shared Settings object (at most once per CONF_TTL_S). Never raises: a
    database problem leaves the settings as they were."""
    global _read_at
    if not force and time.monotonic() - _read_at < CONF_TTL_S and _owner[0] == id(get_settings()):
        return
    try:
        _apply(stored())
    except Exception:                                        # noqa: BLE001 - an answer must not fail over this
        import logging
        logging.getLogger(__name__).exception("New Chat settings could not be read")
    _read_at = time.monotonic()


def _clean(k: str, v):
    spec = SETTINGS[k]
    kind = spec[0]
    if kind is bool:
        if not isinstance(v, bool):
            raise ChatSettingsError(f"{k} must be true or false.")
        return v
    if kind is str:
        v = "" if v is None else str(v).strip().lower()
        if v not in spec[1]:
            raise ChatSettingsError(f"{k} must be one of: {', '.join(x or '(model default)' for x in spec[1])}.")
        return v
    try:
        v = kind(v)
    except (TypeError, ValueError):
        raise ChatSettingsError(f"{k} must be a {'whole number' if kind is int else 'number'}.")
    if kind is float and v != v:                             # NaN
        raise ChatSettingsError(f"{k} must be a number.")
    lo, hi = spec[1], spec[2]
    if not lo <= v <= hi:
        raise ChatSettingsError(f"{k} must be between {lo} and {hi}.")
    return v


def update(values: dict) -> dict:
    """Validate and store an admin's changes (all or nothing), then apply them in this process at once. A value equal
    to the .env default is stored too, so it stays fixed if .env changes later."""
    clean = {k: _clean(k, v) for k, v in values.items() if k in SETTINGS}
    if clean:
        init_db()
        with transaction() as c:
            for k, v in clean.items():
                c.execute("INSERT INTO chat_settings(key, value) VALUES (?,?) "
                          "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (k, json.dumps(v)))
    refresh(force=True)
    return conf()


def reset() -> dict:
    """Forget every stored value: the .env defaults apply again."""
    init_db()
    with transaction() as c:
        c.execute("DELETE FROM chat_settings")
    refresh(force=True)
    return conf()


def limits() -> dict:
    out = {}
    for k, spec in SETTINGS.items():
        if spec[0] in (int, float):
            out[k] = {"min": spec[1], "max": spec[2], "step": 1 if spec[0] is int else 0.01}
        elif spec[0] is str:
            out[k] = {"choices": list(spec[1])}
    return out


# ------------------------------------------------------------------ metrics
FEATURES = ("chat", "recommend")             # New Chat questions and lender matches (app/services/usage.py)


def _pct(xs: list, p: float) -> Optional[float]:
    if not xs:
        return None
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(p * (len(xs) - 1))))]


def metrics(hours: int = 24) -> dict:
    """Requests, input / output tokens (with where the input went), models, costs and answer quality for New Chat."""
    from app.services.usage import PURPOSES
    since = iso(datetime.now(timezone.utc) - timedelta(hours=hours))
    marks = ",".join("?" * len(FEATURES))
    with read() as c:
        per_req = c.execute(f"""SELECT request_id, SUM(input_tokens) i, SUM(output_tokens) o, SUM(total_tokens) t,
                                SUM(total_cost) cost, COUNT(*) calls FROM usage_ledger
                                WHERE feature IN ({marks}) AND created>=? AND request_id IS NOT NULL
                                GROUP BY request_id""", (*FEATURES, since)).fetchall()
        tot = c.execute(f"""SELECT COUNT(*) calls, COALESCE(SUM(input_tokens),0) i, COALESCE(SUM(output_tokens),0) o,
                            COALESCE(SUM(total_tokens),0) t, COALESCE(SUM(total_cost),0) cost,
                            COALESCE(SUM(system_tokens),0) sys, COALESCE(SUM(history_tokens),0) hist,
                            COALESCE(SUM(context_tokens),0) ctx, COALESCE(SUM(question_tokens),0) q,
                            COALESCE(SUM(other_tokens),0) other,
                            COUNT(DISTINCT CASE WHEN billed_to='user_key' THEN request_id END) own
                            FROM usage_ledger WHERE feature IN ({marks}) AND created>=?""", (*FEATURES, since)).fetchone()
        answers = c.execute(f"""SELECT COUNT(*) n, COALESCE(MAX(output_tokens),0) max_o, COALESCE(MAX(input_tokens),0) max_i
                                FROM usage_ledger WHERE feature IN ({marks}) AND created>=? AND purpose='answer'""",
                            (*FEATURES, since)).fetchone()
        models = c.execute(f"""SELECT provider, model, COUNT(*) calls, SUM(input_tokens) i, SUM(output_tokens) o,
                               SUM(total_cost) cost FROM usage_ledger WHERE feature IN ({marks}) AND created>=?
                               GROUP BY provider, model ORDER BY SUM(total_tokens) DESC LIMIT 12""",
                           (*FEATURES, since)).fetchall()
        purposes = c.execute(f"""SELECT COALESCE(purpose,'') purpose, COUNT(*) calls, SUM(input_tokens) i,
                                 SUM(output_tokens) o FROM usage_ledger WHERE feature IN ({marks}) AND created>=?
                                 GROUP BY COALESCE(purpose,'') ORDER BY SUM(total_tokens) DESC""",
                             (*FEATURES, since)).fetchall()
        status = {r["status"]: r["n"] for r in c.execute(
            f"SELECT status, COUNT(*) n FROM ai_requests WHERE feature IN ({marks}) AND created>=? GROUP BY status",
            (*FEATURES, since))}
        by_feature = {r["feature"]: r["n"] for r in c.execute(
            f"SELECT feature, COUNT(*) n FROM ai_requests WHERE feature IN ({marks}) AND created>=? GROUP BY feature",
            (*FEATURES, since))}
        quality = None
        try:                                                  # only when answer monitoring is on (answer_log)
            q = c.execute("""SELECT COUNT(*) n, SUM(not_found) nf, SUM(flagged) fl,
                             SUM(CASE WHEN kind='error' THEN 1 ELSE 0 END) err, SUM(regenerated) regen,
                             SUM(CASE WHEN rating='up' THEN 1 ELSE 0 END) up,
                             SUM(CASE WHEN rating='down' THEN 1 ELSE 0 END) down
                             FROM answer_log WHERE source='chat' AND ts>=?""", (since,)).fetchone()
            lat = [r["latency_ms"] for r in c.execute(
                "SELECT latency_ms FROM answer_log WHERE source='chat' AND ts>=? AND latency_ms IS NOT NULL", (since,))]
            quality = {"logged": q["n"] or 0, "not_found": q["nf"] or 0, "flagged": q["fl"] or 0, "errors": q["err"] or 0,
                       "regenerated": q["regen"] or 0, "rated_up": q["up"] or 0, "rated_down": q["down"] or 0,
                       "seconds_p50": round(_pct(lat, 0.5) / 1000, 1) if lat else None,
                       "seconds_p95": round(_pct(lat, 0.95) / 1000, 1) if lat else None}
        except Exception:                                     # noqa: BLE001 - table not there yet
            quality = None
    n = len(per_req)
    ins = [r["i"] or 0 for r in per_req]
    outs = [r["o"] or 0 for r in per_req]
    return {
        "hours": hours,
        "requests": {"total": sum(status.values()), "questions": by_feature.get("chat", 0),
                     "lender_matches": by_feature.get("recommend", 0), "completed": status.get("completed", 0),
                     "failed": status.get("failed", 0), "stopped": status.get("stopped", 0),
                     "refused": status.get("refused", 0), "own_key": tot["own"]},
        "tokens": {"input": tot["i"], "output": tot["o"], "total": tot["t"], "calls": tot["calls"],
                   "cost": round(tot["cost"] or 0, 4),
                   "input_per_request": round(sum(ins) / n) if n else None,
                   "output_per_request": round(sum(outs) / n) if n else None,
                   "input_p95": _pct(ins, 0.95), "output_p95": _pct(outs, 0.95),
                   "cost_per_request": round(sum((r["cost"] or 0) for r in per_req) / n, 5) if n else None,
                   "calls_per_request": round(sum(r["calls"] for r in per_req) / n, 1) if n else None,
                   "largest_answer_output": answers["max_o"], "largest_answer_input": answers["max_i"]},
        "input_breakdown": {"system": tot["sys"], "history": tot["hist"], "context": tot["ctx"],
                            "question": tot["q"], "other": tot["other"]},
        "models": [{"provider": r["provider"], "model": r["model"], "calls": r["calls"], "input": r["i"] or 0,
                    "output": r["o"] or 0, "cost": round(r["cost"] or 0, 4)} for r in models],
        "purposes": [{"purpose": r["purpose"], "label": PURPOSES.get(r["purpose"], r["purpose"] or "AI call"),
                      "calls": r["calls"], "input": r["i"] or 0, "output": r["o"] or 0} for r in purposes],
        "quality": quality,
    }
