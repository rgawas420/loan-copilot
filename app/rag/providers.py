"""The AI providers a partner can connect their own API key for (BYOK), and how to talk to each one.

One entry per provider: its LangChain client, the default fast / answer models, the models admins allow by
default, whether it reads images, the structured-output method that works on it, the generation parameters it
accepts, and how to recognise its invalid-key, no-credit, model-not-allowed and rate-limit errors. Everything
provider-specific lives here, so the RAG prompts, citation format and checks stay the same on every provider:

    groq / openai       JSON mode (the app's own path); OpenAI reasoning models take reasoning_effort, no temperature
    anthropic           no JSON mode: structured output goes through tool calling; temperature but never top_p
                        with it; a single leading system message (grounding already builds exactly that)
    gemini              JSON mode (response_mime_type), which also accepts free-form dict fields; 2.5 models
                        count their thinking as output, so the output cap is generous
    openai_compatible   (BYOK_OPENAI_COMPATIBLE) OpenRouter and similar: a custom https base URL on an admin-allowed
                        host; tool calling, because JSON mode depends on the model behind it

A user's key never reaches the lru_cache'd builders in app/rag/llm.py: user_model() builds a client for one
request and keeps it on that request's Meter, so it is gone when the request ends and can never serve another
user. A failing user model raises ByokError naming the provider and the reason; it is never retried on the app's
keys (see app/services/byok.py and the routes for the partner's one-click retry on their plan).

No heavy imports at module level: billing reads the defaults below at import time."""
import hashlib
import ipaddress
import logging
import socket
from dataclasses import dataclass, field
from typing import Iterator, List, Optional
from urllib.parse import urlparse

log = logging.getLogger(__name__)

INVALID_KEY, NO_CREDIT, MODEL_DENIED, RATE_LIMIT, UNAVAILABLE, ERROR = (
    "invalid_key", "no_credit", "model_denied", "rate_limited", "unavailable", "error")
KEY_UNREADABLE, KEY_MISSING = "key_unreadable", "key_missing"     # the user's saved key cannot be used now


@dataclass(frozen=True)
class Provider:
    name: str
    label: str
    fast: str                          # default fast model (rewrites, routing, intake, claim check)
    answer: str                        # default answer model (grounded answers, explanations)
    models: tuple                      # models admins allow by default (they edit the list in Billing settings)
    vision: bool                       # reads images with the user's fast model
    structured: str                    # with_structured_output method
    max_output: int                    # output cap for answers (reasoning / thinking counts as output)
    package: str                       # pip package of the client


REGISTRY = {
    "groq": Provider("groq", "Groq", "openai/gpt-oss-20b", "openai/gpt-oss-120b",
                     ("openai/gpt-oss-20b", "openai/gpt-oss-120b"), False, "json_mode", 4000, "langchain-groq"),
    "openai": Provider("openai", "OpenAI", "gpt-5.4-mini", "gpt-5.5", ("gpt-5.4-mini", "gpt-5.5"), True, "json_mode",
                       8000, "langchain-openai"),
    "anthropic": Provider("anthropic", "Anthropic", "claude-haiku-5-5", "claude-sonnet-5-5",
                          ("claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5-5"), True, "function_calling",
                          4000, "langchain-anthropic"),
    "gemini": Provider("gemini", "Google Gemini", "gemini-2.5-flash", "gemini-2.5-flash",
                       ("gemini-2.5-flash", "gemini-2.5-pro"), True, "json_mode", 8000, "langchain-google-genai"),
    "openai_compatible": Provider("openai_compatible", "OpenAI-compatible", "", "", (), False, "function_calling",
                                  4000, "langchain-openai"),
}
COMPATIBLE_HOSTS = ("openrouter.ai",)              # default allowlist for openai_compatible base URLs


def default_admin_config() -> dict:
    """The admin-editable part (Billing settings: byok_providers): enabled flag and model allowlist per provider."""
    out = {n: {"enabled": n != "openai_compatible", "models": list(p.models)} for n, p in REGISTRY.items()}
    out["openai_compatible"]["hosts"] = list(COMPATIBLE_HOSTS)
    return out


def admin_config(cfg: Optional[dict] = None) -> dict:
    """The stored admin settings merged over the defaults, provider by provider."""
    if cfg is None:
        from app.services import billing
        cfg = billing.get_settings_all()
    stored = cfg.get("byok_providers") or {}
    return {n: {**d, **(stored.get(n) or {})} for n, d in default_admin_config().items()}


def enabled(name: str, cfg: Optional[dict] = None) -> bool:
    """A provider partners can use now: the global switch, the admin's per-provider switch, and its client."""
    from app.core.config import get_settings
    s = get_settings()
    if not s.byok_enabled or name not in REGISTRY:
        return False
    if name == "openai_compatible" and not s.byok_openai_compatible:
        return False
    return bool(admin_config(cfg)[name].get("enabled"))


# ------------------------------------------------------------------ credentials
@dataclass(frozen=True)
class Credentials:
    """One user's key for one provider, for the length of a request. The key is left out of repr() so it never
    shows up in a log line, a trace or an error message that prints the object."""
    user_id: int
    provider: str
    api_key: str = field(repr=False)
    fast_model: str = ""
    answer_model: str = ""
    base_url: Optional[str] = None
    backup: Optional["Credentials"] = None         # the user's second key, when they turned on their own failover

    @property
    def fingerprint(self) -> str:
        return fingerprint(self.api_key)

    @property
    def label(self) -> str:
        return REGISTRY[self.provider].label


def fingerprint(key: str) -> str:
    """A short one-way id of a key (for de-duplication and per-request caching; never shown)."""
    return hashlib.sha256(key.encode()).hexdigest()[:16]


def last4(key: str) -> str:
    return key.strip()[-4:]


# ------------------------------------------------------------------ base URLs (openai_compatible)
class UnsafeURL(ValueError):
    pass


def check_base_url(url: str, hosts: Optional[List[str]] = None) -> str:
    """An https URL on an allowed host that resolves only to public addresses (no SSRF into the server's network).
    Checked when the key is saved and again every time a client is built (DNS can change in between)."""
    u = urlparse((url or "").strip())
    if u.scheme != "https" or not u.hostname or u.username or u.password:
        raise UnsafeURL("The base URL must be an https:// address.")
    host = u.hostname.lower().rstrip(".")
    allowed = [h.lower() for h in (hosts if hosts is not None else admin_config()["openai_compatible"].get("hosts") or [])]
    if not any(host == h or host.endswith("." + h) for h in allowed):
        raise UnsafeURL(f"{host} is not an allowed provider host. Ask an admin to allow it.")
    try:
        infos = socket.getaddrinfo(host, u.port or 443, proto=socket.IPPROTO_TCP)
    except OSError:
        raise UnsafeURL(f"{host} could not be resolved.")
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if not ip.is_global or ip.is_multicast:
            raise UnsafeURL(f"{host} resolves to a private or reserved address.")
    return url.strip().rstrip("/")


# ------------------------------------------------------------------ errors
class ByokError(Exception):
    """The user's own provider could not answer. The message is safe to show: it never carries provider text."""

    def __init__(self, provider: str, reason: str, detail: str = ""):
        self.provider, self.reason = provider, reason
        self.detail = detail                      # scrubbed provider text, for logs and the key's status
        super().__init__(message(provider, reason))

    def payload(self, can_use_plan: bool = False) -> dict:
        return {"code": "byok_failed", "provider": self.provider, "provider_label": REGISTRY[self.provider].label,
                "reason": self.reason, "message": str(self), "can_use_plan": can_use_plan}


_MESSAGES = {
    INVALID_KEY: "{p} rejected your API key (invalid, revoked or mistyped). Update it under AI provider keys.",
    NO_CREDIT: "Your {p} account has no credit left, so this answer could not be written. Add credit with {p}.",
    MODEL_DENIED: "Your {p} key cannot use the model you chose (not available to this key or account). Pick "
                  "another model under AI provider keys.",
    RATE_LIMIT: "Your {p} account's rate limit was reached. Wait a moment and try again.",
    UNAVAILABLE: "{p} did not respond (a timeout or an outage on their side). Try again in a moment.",
    ERROR: "{p} returned an error for this request.",
    KEY_UNREADABLE: "Your saved {p} key can no longer be read on the server. Enter it again under AI provider keys.",
    KEY_MISSING: "Your {p} key was saved for one session only and is not available in this session. Add it again "
                 "under AI provider keys, or use your 9paisa plan.",
}


def message(provider: str, reason: str) -> str:
    label = REGISTRY[provider].label if provider in REGISTRY else provider
    return _MESSAGES.get(reason, _MESSAGES[ERROR]).format(p=label)


def classify(e: BaseException) -> str:
    """Why a provider call failed, for any supported provider (their SDKs name and word errors differently)."""
    from app.rag import llm
    status = getattr(e, "status_code", None) or getattr(e, "code", None) or getattr(getattr(e, "response", None),
                                                                                       "status_code", None)
    status = status if isinstance(status, int) else None
    name, text = type(e).__name__, str(e)
    low = text.lower()
    if llm.is_out_of_credit(e) or status == 402 or "credit balance is too low" in low or "insufficient credits" in low \
            or "billing" in low and status in (400, 403, 429):
        return NO_CREDIT
    if status == 401 or "Authentication" in name or any(w in low for w in (
            "invalid api key", "incorrect api key", "invalid x-api-key", "api key not valid", "invalid_api_key",
            "api_key_invalid")):
        return INVALID_KEY
    if status in (403, 404) or "PermissionDenied" in name or "NotFound" in name or any(w in low for w in (
            "model_not_found", "does not exist", "not found for api version", "do not have access", "permission_denied",
            "not have access to model", "model is not available")):
        return MODEL_DENIED
    if status == 429 or "RateLimit" in name or llm.is_rate_limit(e) or "resource_exhausted" in low:
        return RATE_LIMIT
    if (status is not None and status >= 500) or status in (408, 529) or "overloaded" in low or \
            isinstance(e, (TimeoutError, ConnectionError)) or "timeout" in name.lower() or "connection" in name.lower():
        return UNAVAILABLE
    return ERROR


def to_byok_error(provider: str, e: BaseException) -> ByokError:
    from app.core.logging import redact
    return ByokError(provider, classify(e), redact(f"{type(e).__name__}: {e}")[:300])


# ------------------------------------------------------------------ models
def _params(p: Provider, kind: str, model: str, max_tokens: Optional[int]) -> dict:
    """Generation parameters this provider accepts, for one kind of call. The answer settings (temperature, top_p,
    reasoning effort) follow the app's RAG_* settings where the provider takes them; plan caps never apply."""
    from app.core.config import get_settings
    s = get_settings()
    answer = kind in ("rag", "smart")
    temp = s.rag_temperature if kind == "rag" else 0
    cap = max(p.max_output, s.rag_max_tokens) if answer else max(2000, p.max_output // 2)
    if max_tokens:
        cap = max(cap, max_tokens)
    if p.name == "openai" or (p.name == "openai_compatible" and model.startswith(("openai/gpt-5", "openai/gpt-6", "openai/o"))):
        if model.startswith(("gpt-5", "gpt-6", "o1", "o3", "o4", "openai/gpt-5", "openai/gpt-6", "openai/o")):
            return {"model": model, "max_tokens": cap,
                    "reasoning_effort": (s.rag_reasoning_effort if kind == "rag" else "") or s.openai_reasoning_effort}
        return {"model": model, "max_tokens": cap, "temperature": temp}
    if p.name == "groq":
        out = {"model": model, "temperature": temp, "max_tokens": cap}
        if kind == "rag":
            out["model_kwargs"] = {"top_p": s.rag_top_p}
            if s.rag_reasoning_effort:
                out["reasoning_effort"] = s.rag_reasoning_effort
        return out
    return {"model": model, "temperature": temp, "max_tokens": cap}      # anthropic, gemini, compatible: no top_p


def model_for(creds: Credentials, kind: str) -> str:
    return creds.answer_model if kind in ("rag", "smart") else creds.fast_model


def _client(creds: Credentials, kind: str, max_tokens: Optional[int], cap: Optional[int] = None):
    """A new LangChain chat model on the user's key (never cached across requests; see the module docstring).
    cap: a fixed output cap instead of the provider's (the key check's one-word reply)."""
    from app.core.config import get_settings
    from app.rag import metering
    s = get_settings()
    p = REGISTRY[creds.provider]
    params = _params(p, kind, model_for(creds, kind), max_tokens)
    if cap:
        params["max_tokens"] = cap
    timeout = max(s.llm_timeout_s, 60)
    cb = [metering.user_key_callback(creds.provider)]
    if p.name == "groq":
        from langchain_groq import ChatGroq
        return ChatGroq(**params, api_key=creds.api_key, timeout=timeout, max_retries=1, callbacks=cb)
    if p.name in ("openai", "openai_compatible"):
        from langchain_openai import ChatOpenAI
        extra = {"base_url": check_base_url(creds.base_url or "")} if p.name == "openai_compatible" else {}
        return ChatOpenAI(**params, **extra, api_key=creds.api_key, timeout=timeout, max_retries=1, stream_usage=True,
                          callbacks=cb)
    if p.name == "anthropic":
        from langchain_anthropic import ChatAnthropic
        return ChatAnthropic(**params, api_key=creds.api_key, timeout=timeout, max_retries=1, stream_usage=True,
                             callbacks=cb)
    if p.name == "gemini":
        from langchain_google_genai import ChatGoogleGenerativeAI
        return ChatGoogleGenerativeAI(**params, api_key=creds.api_key, timeout=timeout, max_retries=1, callbacks=cb)
    raise ValueError(f"Unknown provider {creds.provider}")


def user_model(creds: Credentials, kind: str, max_tokens: Optional[int] = None):
    """The chat model for one kind of call on the user's key, or None for vision on a provider that reads no
    images. Built once per request and kind (kept on the request's Meter)."""
    from app.rag import metering
    if kind == "vision" and not REGISTRY[creds.provider].vision:
        return None
    meter = metering.current()
    cache = getattr(meter, "models", None)
    key = (creds.user_id, creds.provider, creds.fingerprint, kind, max_tokens)
    if cache is not None and key in cache:
        return cache[key]
    call = "fast" if kind == "vision" else kind
    model = ByokChat(creds, _client(creds, call, max_tokens))
    backup = creds.backup
    if backup is not None and (kind != "vision" or REGISTRY[backup.provider].vision):
        model = ByokFailover([model, ByokChat(backup, _client(backup, call, max_tokens))])
    if cache is not None:
        cache[key] = model
    return model


def structured_method(llm) -> str:
    """The with_structured_output method for a model (the app's own models keep JSON mode)."""
    method = getattr(llm, "structured_method", None)
    return method if isinstance(method, str) else "json_mode"


from langchain_core.runnables import Runnable  # noqa: E402  (after the light helpers billing imports)


class ByokChat(Runnable):
    """A chat model on the user's key. Any provider error becomes a ByokError (the reason is noted on the key);
    callers use it as the model itself (invoke, stream, with_structured_output, model_name)."""

    def __init__(self, creds: Credentials, model, method: Optional[str] = None):
        self.creds, self.model = creds, model
        self.structured_method = method or REGISTRY[creds.provider].structured
        self.billed_to = "user_key"

    def __repr__(self):
        return f"ByokChat({self.creds.provider}, {self.model_name})"

    @property
    def model_name(self) -> Optional[str]:
        return getattr(self.model, "model_name", None) or getattr(self.model, "model", None)

    def __getattr__(self, name):                  # max_tokens, temperature, ...: the client's settings
        model = self.__dict__.get("model")
        if model is None or name.startswith("__"):
            raise AttributeError(name)
        return getattr(model, name)

    def with_structured_output(self, schema, method: Optional[str] = None, **kwargs) -> "ByokChat":
        m = method or self.structured_method
        if m == "json_mode" and REGISTRY[self.creds.provider].structured != "json_mode":
            m = REGISTRY[self.creds.provider].structured           # e.g. Anthropic has no JSON mode
        return ByokChat(self.creds, self.model.with_structured_output(schema, method=m, **kwargs), m)

    def _fail(self, e: BaseException) -> ByokError:
        err = e if isinstance(e, ByokError) else to_byok_error(self.creds.provider, e)
        log.warning("User key on %s (%s) failed: %s %s", self.creds.provider, self.model_name, err.reason, err.detail)
        try:
            from app.services import byok
            byok.note_failure(self.creds, err.reason)
        except Exception:
            log.exception("Could not note the key's status")
        return err

    def invoke(self, input, config=None, **kwargs):
        try:
            return self.model.invoke(input, config, **kwargs)
        except Exception as e:
            raise self._fail(e) from None

    def stream(self, input, config=None, **kwargs) -> Iterator:
        try:
            yield from self.model.stream(input, config, **kwargs)
        except GeneratorExit:
            raise
        except Exception as e:
            raise self._fail(e) from None


class ByokFailover(Runnable):
    """The user's own failover: their second key answers when the first cannot (limit, no credit, outage). Never
    the app's keys. A stream switches only before its first token, as in app/rag/failover.py."""

    SWITCH = (NO_CREDIT, RATE_LIMIT, UNAVAILABLE)

    def __init__(self, models: List[ByokChat]):
        self.models = models
        self.structured_method = models[0].structured_method
        self.billed_to = "user_key"

    @property
    def model_name(self) -> Optional[str]:
        return self.models[0].model_name

    def __getattr__(self, name):
        models = self.__dict__.get("models")
        if not models or name.startswith("__"):
            raise AttributeError(name)
        return getattr(models[0], name)

    def with_structured_output(self, *args, **kwargs) -> "ByokFailover":
        return ByokFailover([m.with_structured_output(*args, **kwargs) for m in self.models])

    def invoke(self, input, config=None, **kwargs):
        first = None
        for m in self.models:
            try:
                return m.invoke(input, config, **kwargs)
            except ByokError as e:
                first = first or e
                if e.reason not in self.SWITCH:
                    raise first
        raise first

    def stream(self, input, config=None, **kwargs) -> Iterator:
        first = None
        for m in self.models:
            started = False
            try:
                for chunk in m.stream(input, config, **kwargs):
                    started = True
                    yield chunk
                return
            except ByokError as e:
                if started:
                    raise
                first = first or e
                if e.reason not in self.SWITCH:
                    raise first
        raise first


# ------------------------------------------------------------------ key check
def test_key(provider: str, api_key: str, model: str, base_url: Optional[str] = None,
             user_id: int = 0) -> Optional[str]:
    """One minimal call (a one-word reply) on the chosen model: None when the key works, else the reason
    (invalid key, no credit, model not allowed for this key, rate limited, unavailable). Recorded in the ledger as
    the user's own-key usage."""
    from app.rag import metering
    creds = Credentials(user_id, provider, api_key, model, model, base_url)
    try:
        llm = _client(creds, "fast", None, cap=64)        # reasoning models may use it all thinking: still a pass
        with metering.metered(metering.Meter(None, creds)), metering.purpose("key_test"):
            llm.invoke("Reply with the single word OK.")
    except UnsafeURL:
        return ERROR
    except Exception as e:
        err = to_byok_error(provider, e)
        log.info("Key check on %s (%s) failed: %s %s", provider, model, err.reason, err.detail)
        return err.reason
    return None
