"""Logging setup, with API keys removed from every log record.

Partners can connect their own AI provider keys (app/services/byok.py), and provider SDKs sometimes repeat part of
a key in an error ("Incorrect API key provided: sk-proj-..."). A log record factory redacts every record when it
is created, whichever logger or handler it goes to (uvicorn's included), traceback text too. redact() is also
used on provider error text before it is shown, traced or stored."""
import logging
import re
import threading
from collections import OrderedDict

_PATTERN = re.compile(
    r"sk-ant-[A-Za-z0-9_\-]{8,}"                       # Anthropic
    r"|sk-(?:proj-|or-v1-|svcacct-)?[A-Za-z0-9_\-]{16,}"  # OpenAI, OpenRouter
    r"|gsk_[A-Za-z0-9]{16,}"                           # Groq
    r"|AIza[0-9A-Za-z_\-]{20,}"                        # Google
    r"|(?i:bearer)\s+[A-Za-z0-9._\-]{12,}"
    r"|(?i:x-api-key|x-goog-api-key|api[_-]?key)([\"']?\s*[:=]\s*[\"']?)[A-Za-z0-9._\-]{12,}")
_secrets: "OrderedDict[str, None]" = OrderedDict()     # keys in use that match no known pattern (custom providers)
_lock = threading.Lock()
_MAX_SECRETS = 256
MASK = "[redacted]"


def remember_secret(value: str):
    """Redact this exact value too (bounded: the oldest are forgotten first)."""
    if value and len(value) >= 12 and not _PATTERN.fullmatch(value):
        with _lock:
            _secrets[value] = None
            _secrets.move_to_end(value)
            while len(_secrets) > _MAX_SECRETS:
                _secrets.popitem(last=False)


def redact(text: str) -> str:
    if not text:
        return text
    out = _PATTERN.sub(lambda m: (m.group(0)[:m.start(1) - m.start(0)] + m.group(1) + MASK) if m.group(1) is not None
                       else MASK, text)
    with _lock:
        known = list(_secrets)
    for s in known:
        if s in out:
            out = out.replace(s, MASK)
    return out


_base_factory = logging.getLogRecordFactory()


def _factory(*args, **kwargs) -> logging.LogRecord:
    record = _base_factory(*args, **kwargs)
    try:
        msg = record.getMessage()
        clean = redact(msg)
        if clean != msg:
            record.msg, record.args = clean, None
        if record.exc_info and record.exc_info[1] is not None:
            text = logging.Formatter().formatException(record.exc_info)
            clean = redact(text)
            if clean != text:
                record.exc_text = clean            # formatters print exc_text as it is
    except Exception:                              # a bad format string: logging reports it as usual
        pass
    return record


def install_redaction():
    if logging.getLogRecordFactory() is not _factory:
        logging.setLogRecordFactory(_factory)


def setup_logging(level: int = logging.INFO) -> None:
    install_redaction()
    logging.basicConfig(level=level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
