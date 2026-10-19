"""Automatic switch to a second AI provider (LLM_FALLBACK_PROVIDER) when the main one (LLM_PROVIDER) cannot answer.

A call goes to the main provider. When it reports that a limit was reached (429 rate / daily / token limit, 413
request over the per-minute token limit, no credit) or does not respond (timeout, connection error, 5xx), the same
call (the same messages, retrieved passages, history and output format) is made on the fallback, and everything
after it (source check, claim check, citations, rules) runs unchanged. Invalid requests, authentication failures
and malformed output are not outages: they are raised and never sent to the other provider. The size of an answer
never causes a switch, only the provider's own refusal.

Recovery: after a limit or an outage the main provider is paused for the wait it suggested (LLM_FALLBACK_COOLDOWN_S
when it gave none, at most LLM_FALLBACK_MAX_COOLDOWN_S; the longest for no credit). Calls in the pause go to the
fallback first; the first call after it tries the main provider again, and a success ends the pause.

Only partners' requests (a metered request) switch, within a daily token budget on the fallback
(LLM_FALLBACK_DAILY_TOKENS). Golden tests and the admin bench stay on the main provider, so their scores measure one
model. A stream switches only before its first token: a partly written answer is never restarted on another model.
If every provider fails, the main provider's error is raised, and the caller shows its usual message; no answer is
written without a model.

Usage is metered per provider by each model's own callback (app/rag/metering.py); a call that failed before
producing output is not billed. Logs name the provider, model, reason and latency, never keys or prompts."""
import contextvars
import itertools
import logging
import threading
import time
from typing import Iterator, List, Optional, Tuple

from langchain_core.runnables import Runnable

from app.core.config import get_settings

log = logging.getLogger(__name__)

RATE_LIMIT, TOO_LARGE, NO_CREDIT, UNAVAILABLE = "rate_limit", "request_too_large", "no_credit", "unavailable"
_NOT_RECOVERABLE = {400, 401, 403, 404, 409, 422}
_BUDGET_CACHE_S = 30

_served: contextvars.ContextVar = contextvars.ContextVar("llm_served", default=None)   # (chat key, provider, model)
_keys = itertools.count(1)            # a key per FailoverChat: id() is reused once an object is collected
_lock = threading.Lock()
_paused: dict = {}                    # provider -> {"until": monotonic, "reason", "seconds", "since": wall clock}
_budget: dict = {}                    # provider -> (checked at, tokens used today)
_stats = {"fallback_calls": 0, "last_fallback": None}


def reason(e: BaseException) -> Optional[str]:
    """Why a provider could not answer, when another provider could; None for errors a switch would not fix."""
    from app.rag import llm
    status = getattr(e, "status_code", None)
    if llm.is_out_of_credit(e):
        return NO_CREDIT
    text = str(e)
    if status == 413 and ("rate_limit_exceeded" in text or "tokens per minute" in text.lower()):
        return TOO_LARGE
    if status in _NOT_RECOVERABLE:
        return None
    if status == 429 or llm.is_rate_limit(e):
        return RATE_LIMIT
    if status is not None:
        return UNAVAILABLE if status >= 500 or status in (408, 498) else None
    name = type(e).__name__.lower()
    if isinstance(e, (TimeoutError, ConnectionError)) or "timeout" in name or "connection" in name:
        return UNAVAILABLE
    return None


def _pause(provider: str, why: str, e: BaseException):
    if why == TOO_LARGE:              # this request is over the limit, not the provider: others still fit
        return
    from app.rag import llm
    s = get_settings()
    wait = llm.rate_limit_wait_s(e) if why == RATE_LIMIT else None
    secs = s.llm_fallback_max_cooldown_s if why == NO_CREDIT else (wait or s.llm_fallback_cooldown_s)
    secs = max(1.0, min(float(secs), float(s.llm_fallback_max_cooldown_s)))
    with _lock:
        _paused[provider] = {"until": time.monotonic() + secs, "reason": why, "seconds": round(secs), "since": time.time()}


def _resume(provider: str):
    with _lock:
        was = _paused.pop(provider, None)
    if was:
        log.info("AI provider %s answering again (paused %.0fs for %s)", provider, time.time() - was["since"], was["reason"])


def _is_paused(provider: str) -> bool:
    with _lock:
        p = _paused.get(provider)
        return bool(p and p["until"] > time.monotonic())


def _within_budget(provider: str) -> bool:
    cap = get_settings().llm_fallback_daily_tokens
    if cap <= 0:
        return True
    at, used = _budget.get(provider, (0.0, 0))
    if time.monotonic() - at > _BUDGET_CACHE_S:
        from app.services import usage
        try:
            used = usage.provider_tokens_today(provider)
        except Exception:
            log.exception("Could not read the fallback budget; not switching")
            return False
        _budget[provider] = (time.monotonic(), used)
        if used >= cap:
            log.warning("Fallback provider %s has used its daily budget (%s of %s tokens); not switching to it",
                        provider, f"{used:,}", f"{cap:,}")
    return used < cap


def _short(e: BaseException) -> str:
    return f"{type(e).__name__}: {str(e)[:200]}"


class FailoverChat(Runnable):
    """A chat model answered by the first available provider; callers use it as the model itself (invoke, stream,
    with_structured_output, model_name). models: (provider, model, model name), main provider first. solo: the main
    model with its normal retries, for calls that never switch (no partner request: golden tests, the admin bench,
    scripts); models[0] has few retries so a partner's request switches fast."""

    def __init__(self, models: List[Tuple[str, Runnable, Optional[str]]], solo: Optional[Runnable] = None):
        self.models, self.solo, self.key = models, solo, next(_keys)

    @property
    def model_name(self) -> Optional[str]:
        """The model that answered the last call in this context (the main one before any call)."""
        served = _served.get()
        return served[2] if served and served[0] == self.key else self.models[0][2]

    def __getattr__(self, name):      # max_tokens, temperature, ...: the main provider's settings
        models = self.__dict__.get("models")      # (__dict__: no recursion before __init__ ran)
        if not models or name.startswith("__"):
            raise AttributeError(name)
        return getattr(models[0][1], name)

    def with_structured_output(self, *args, **kwargs) -> "FailoverChat":
        return FailoverChat([(p, m.with_structured_output(*args, **kwargs), n) for p, m, n in self.models],
                            self.solo.with_structured_output(*args, **kwargs) if self.solo is not None else None)

    def _candidates(self) -> List[Tuple[str, Runnable, Optional[str]]]:
        from app.rag import metering
        main = self.models[0][0]
        switch = metering.current() is not None
        if not switch:                # never switches: the main model with its normal retries
            return [(main, self.solo if self.solo is not None else self.models[0][1], self.models[0][2])]
        usable = [x for x in self.models if x[0] == main or (switch and _within_budget(x[0]))]
        return sorted(usable, key=lambda x: _is_paused(x[0]))         # paused providers last (stable order)

    def _failed(self, provider: str, name: Optional[str], e: Exception, first: Optional[Exception], t0: float,
                more: bool) -> Exception:
        """Note a failed attempt and return the error to raise if nothing else answers; raise when not to go on."""
        why = reason(e)
        if why is None:
            if first is None:
                raise e
            log.error("AI provider %s (%s) failed too and was not retried: %s", provider, name, _short(e))
            raise first
        _pause(provider, why, e)
        log.warning("AI provider %s (%s) could not answer after %.1fs (%s)%s: %s", provider, name,
                    time.perf_counter() - t0, why, "; trying the next provider" if more else "", _short(e))
        if provider == self.models[0][0]:
            return e              # if nothing answers, report the main provider's error, even when it was paused and
        return first or e         # tried last (e.g. its account is out of credit, not the fallback's size limit)

    def _answered(self, provider: str, name: Optional[str], t0: float):
        _served.set((self.key, provider, name))
        _resume(provider)
        if provider != self.models[0][0]:
            with _lock:
                _stats["fallback_calls"] += 1
                _stats["last_fallback"] = time.time()
            log.info("Answered on fallback provider %s (%s) in %.1fs", provider, name, time.perf_counter() - t0)

    def invoke(self, input, config=None, **kwargs):
        first, tries = None, self._candidates()
        for i, (provider, model, name) in enumerate(tries):
            t0 = time.perf_counter()
            try:
                out = model.invoke(input, config, **kwargs)
            except Exception as e:
                first = self._failed(provider, name, e, first, t0, i + 1 < len(tries))
                continue
            self._answered(provider, name, t0)
            return out
        raise first

    def stream(self, input, config=None, **kwargs) -> Iterator:
        first, tries = None, self._candidates()
        for i, (provider, model, name) in enumerate(tries):
            t0, started = time.perf_counter(), False
            try:
                for chunk in model.stream(input, config, **kwargs):
                    started = True
                    yield chunk
            except Exception as e:
                if started:           # tokens already reached the partner: never restart elsewhere
                    raise
                first = self._failed(provider, name, e, first, t0, i + 1 < len(tries))
                continue
            self._answered(provider, name, t0)
            return
        raise first


def status() -> dict:
    """For /api/health and the logs: the providers, any pause, and fallback use (no database access)."""
    from app.rag import llm
    s = get_settings()
    now = time.monotonic()
    with _lock:
        paused = {p: {"reason": v["reason"], "seconds_left": round(v["until"] - now)}
                  for p, v in _paused.items() if v["until"] > now}
        stats = dict(_stats)
    fb = llm.fallback_provider()
    return {"provider": llm.provider(), "fallback": fb, "paused": paused, **stats,
            "fallback_tokens_today": _budget.get(fb, (0, None))[1] if fb else None,
            "fallback_daily_tokens": s.llm_fallback_daily_tokens if fb else None}


def reset():
    """Forget pauses, budget readings and counts (tests)."""
    with _lock:
        _paused.clear()
        _budget.clear()
        _stats.update(fallback_calls=0, last_fallback=None)
