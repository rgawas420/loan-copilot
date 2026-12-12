"""Token metering for every LLM call.

A LangChain callback (UsageCallback) is attached to every chat model built in app/rag/llm.py. When a call ends,
it records the token usage the provider reported (Groq returns it with the response and, when streaming, in
the last chunk) in the usage ledger, under the request's reservation (the Meter in context). Calls made outside
a request (golden tests, the admin test bench) are recorded as system usage.

If the provider returned no usage, e.g. the user stopped a stream before the last chunk, the call is recorded
as estimated from the prompt and the text received, so stopped answers still count.

Context: the Meter lives in a context variable. A streaming response is consumed one step at a time from
different worker threads, so streamed generators are wrapped with bind(), which runs every step in one
persistent context.

Own API keys (BYOK): the Meter also carries the request's credentials (the partner's key, provider and models,
app/rag/providers.py), so bind() carries them into streamed steps too, and the models built on that key for this
request (Meter.models), which end with it. Models on a user's key report to user_key_callback(): their rows are
billed_to='user_key' and never count toward the plan.
"""
import contextvars
import logging
import threading
from contextlib import contextmanager
from typing import Dict, Iterator, Optional

from langchain_core.callbacks import BaseCallbackHandler

from app.services import usage

log = logging.getLogger(__name__)

_meter: contextvars.ContextVar = contextvars.ContextVar("usage_meter", default=None)
_call: contextvars.ContextVar = contextvars.ContextVar("usage_call", default=("", None))


class Meter:
    """One metered request: its quota reservation, the LLM calls recorded under it, and (BYOK) the user's
    credentials with the models built on them. credentials default to the reservation's."""

    def __init__(self, reservation: Optional[usage.Reservation], credentials=None):
        self.reservation = reservation
        self.credentials = credentials if credentials is not None else getattr(reservation, "credentials", None)
        self.calls = []
        self.models: dict = {}

    def __repr__(self):
        return f"Meter({getattr(self.reservation, 'id', None)}, own_key={self.credentials is not None})"

    @property
    def plan(self) -> dict:
        return (self.reservation.plan if self.reservation else None) or {}


def current() -> Optional[Meter]:
    return _meter.get()


def account_type() -> str:
    """The account type of the request in context (app/core/permissions.py): what the answer may show, such as
    RM contacts. Read once per request from its reservation's account; a partner when there is no account
    (visitors, which ACCOUNT_TYPES=on refuses) or no metered request. The account is read in every mode, because
    a Channel Partner applicant (and a banker) keeps their own type even with ACCOUNT_TYPES=off: effective_type()
    turns everyone else into a partner when the switch is off, exactly as before."""
    from app.core import permissions
    m = _meter.get()
    if m is None:
        return permissions.PARTNER
    if not hasattr(m, "_account_type"):
        uid = getattr(m.reservation, "user_id", None)
        from app.services import accounts
        m._account_type = permissions.effective_type(accounts.get_user(uid) if uid else None)
    return m._account_type


def shows(feature: str) -> bool:
    """The request in context may show this feature's content (e.g. "rm_contacts"). A Channel Partner applicant
    sees only PENDING_FEATURES (app/core/permissions.py), like every route they call."""
    from app.core import permissions
    kind = account_type()
    if kind == permissions.PARTNER_PENDING:
        return feature in permissions.PENDING_FEATURES
    return kind in permissions.FEATURES[feature]


def is_channel_partner() -> bool:
    from app.core import permissions
    from app.services import accounts
    meter = current()
    uid = getattr(meter.reservation, "user_id", None) if meter else None
    return bool(uid and permissions.is_channel_partner(accounts.get_user(uid)))


def credentials():
    """The partner's own-key credentials for the request in context, or None (the app's keys)."""
    return getattr(_meter.get(), "credentials", None)


@contextmanager
def metered(meter: Meter):
    token = _meter.set(meter)
    try:
        yield meter
    finally:
        _meter.reset(token)


@contextmanager
def purpose(name: str, breakdown: Optional[Dict[str, int]] = None):
    """Label the LLM calls made inside this block (and give the prompt's component sizes, for the RAG split)."""
    token = _call.set((name, breakdown))
    try:
        yield
    finally:
        _call.reset(token)


def bind(meter: Meter, iterator) -> Iterator:
    """Run a generator's steps in one context holding the meter (see module docstring)."""
    ctx = contextvars.copy_context()
    ctx.run(_meter.set, meter)
    try:
        while True:
            try:
                item = ctx.run(next, iterator)
            except StopIteration:
                return
            yield item
    finally:
        close = getattr(iterator, "close", None)
        if close:
            ctx.run(close)


def _text(m) -> str:
    c = getattr(m, "content", "")
    return c if isinstance(c, str) else str(c)


def _usage_from(response) -> tuple:
    """(input, output, total, model, cached input) from an LLMResult, or Nones when the provider reported nothing.
    Cached input: the part of the input the provider served from its prompt cache (OpenAI), billed at a lower rate."""
    model = None
    try:
        gen = response.generations[0][0]
        msg = getattr(gen, "message", None)
        meta = getattr(msg, "response_metadata", None) or {}
        model = meta.get("model_name") or meta.get("model")
        um = getattr(msg, "usage_metadata", None)
        if um and (um.get("input_tokens") or um.get("output_tokens")):
            cached = (um.get("input_token_details") or {}).get("cache_read") or 0
            return um.get("input_tokens", 0), um.get("output_tokens", 0), um.get("total_tokens"), model, cached
    except (IndexError, AttributeError, TypeError):
        pass
    tu = ((getattr(response, "llm_output", None) or {}).get("token_usage")) or {}
    if tu.get("prompt_tokens") or tu.get("completion_tokens"):
        cached = (tu.get("prompt_tokens_details") or {}).get("cached_tokens") or 0
        return tu.get("prompt_tokens", 0), tu.get("completion_tokens", 0), tu.get("total_tokens"), model, cached
    return None, None, None, model, 0


def _generated_text(response) -> str:
    try:
        gen = response.generations[0][0]
        return getattr(gen, "text", "") or _text(getattr(gen, "message", None))
    except (IndexError, AttributeError, TypeError):
        return ""


class UsageCallback(BaseCallbackHandler):
    raise_error = False

    def __init__(self, provider: str = "groq", billed_to: str = usage.PLAN):
        self.provider, self.billed_to = provider, billed_to
        self._runs: dict = {}
        self._lock = threading.Lock()

    def on_chat_model_start(self, serialized, messages, *, run_id, invocation_params=None, **kwargs):
        prompt_chars = sum(len(_text(m)) for batch in messages for m in batch)
        params = invocation_params or kwargs.get("invocation_params") or {}
        name, breakdown = _call.get()
        name = name or (kwargs.get("metadata") or {}).get("langgraph_node") or ""
        with self._lock:
            self._runs[run_id] = {"meter": _meter.get(), "purpose": name, "breakdown": breakdown,
                                  "prompt_chars": prompt_chars, "out": [],
                                  "model": params.get("model") or params.get("model_name") or "unknown"}

    def on_llm_new_token(self, token, *, run_id, **kwargs):
        run = self._runs.get(run_id)
        if run is not None and token:
            run["out"].append(token if isinstance(token, str) else str(token))

    def on_llm_end(self, response, *, run_id, **kwargs):
        self._finish(run_id, response, "completed")

    def on_llm_error(self, error, *, run_id, response=None, **kwargs):
        self._finish(run_id, response, "stopped" if isinstance(error, GeneratorExit) else "failed")

    def _finish(self, run_id, response, status: str):
        with self._lock:
            run = self._runs.pop(run_id, None)
        if run is None:
            return
        i, o, total, model, cached = _usage_from(response) if response is not None else (None, None, None, None, 0)
        source = "provider"
        if i is None:
            out_text = "".join(run["out"]) or (_generated_text(response) if response is not None else "")
            if status != "completed" and not out_text:
                return                       # failed before the model produced anything: nothing to bill
            i, o, total = usage.estimate_tokens(run["prompt_chars"]), usage.estimate_tokens(len(out_text)), None
            source = "estimated"
        meter = run["meter"]
        res = getattr(meter, "reservation", None)
        own = self.billed_to == usage.USER_KEY
        creds = getattr(meter, "credentials", None)
        try:
            rec = usage.record(res, provider=self.provider,
                               model=model or run["model"], input_tokens=i, output_tokens=o, total_tokens=total,
                               source=source, purpose=run["purpose"], status=status, breakdown=run["breakdown"],
                               billed_to=self.billed_to, user_id=creds.user_id if own and creds is not None else None,
                               cached_input_tokens=cached)
            if meter is not None:
                meter.calls.append(rec)
        except Exception:
            log.exception("Could not record LLM usage")


class BudgetGuard(BaseCallbackHandler):
    """Before every call on the app's keys: the monthly AI budget (app/services/spend.py). raise_error: its
    SpendCapReached stops the call before anything is sent to the provider (and a fallback provider is never tried
    for it). Listed before the usage callback, so a refused call records nothing."""
    raise_error = True

    def on_chat_model_start(self, serialized, messages, **kwargs):
        from app.services import spend
        spend.guard(getattr(_meter.get(), "reservation", None))


guard = BudgetGuard()
callback = UsageCallback()
openai_callback = UsageCallback("openai")
_user_key_callbacks: Dict[str, UsageCallback] = {}


def user_key_callback(provider: str) -> UsageCallback:
    """The callback for models on a partner's own key (one per provider; it holds no key)."""
    cb = _user_key_callbacks.get(provider)
    if cb is None:
        cb = _user_key_callbacks.setdefault(provider, UsageCallback(provider, usage.USER_KEY))
    return cb
