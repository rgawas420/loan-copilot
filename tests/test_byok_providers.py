"""BYOK provider registry: error classification and messages, structured output per provider, custom base URLs,
and the redaction of keys from logs and error text."""
import logging
import socket

import pytest

from app.core import logging as applog
from app.rag import providers
from tests.byok_fakes import KEY, OTHER, ProviderError, _creds


@pytest.mark.parametrize("error,status,reason", [
    ("Error code: 401 - invalid x-api-key", 401, providers.INVALID_KEY),
    ("Incorrect API key provided: sk-...abcd", 401, providers.INVALID_KEY),
    ("API key not valid. Please pass a valid API key.", 400, providers.INVALID_KEY),
    ("Your credit balance is too low to access the Anthropic API.", 400, providers.NO_CREDIT),
    ("Error code: 429 - insufficient_quota", 429, providers.NO_CREDIT),
    ("Insufficient credits", 402, providers.NO_CREDIT),
    ("The model `gpt-9` does not exist or you do not have access to it.", 404, providers.MODEL_DENIED),
    ("permission_error: not allowed", 403, providers.MODEL_DENIED),
    ("Rate limit reached for requests", 429, providers.RATE_LIMIT),
    ("429 RESOURCE_EXHAUSTED", None, providers.RATE_LIMIT),
    ("Overloaded", 529, providers.UNAVAILABLE),
    ("Internal server error", 500, providers.UNAVAILABLE),
    ("Bad request: messages malformed", 400, providers.ERROR),
])
def test_provider_errors_are_classified(error, status, reason):
    assert providers.classify(ProviderError(error, status)) == reason
    assert providers.message("anthropic", reason).startswith(("Anthropic", "Your Anthropic"))

def test_structured_output_uses_the_providers_method():
    seen = []

    class Recorder:
        def with_structured_output(self, schema, method=None, **kw):
            seen.append(method)
            return self
    chat = providers.ByokChat(_creds(), Recorder())
    chat.with_structured_output(dict, method="json_mode")            # what llm.structured() would ask for
    assert seen == ["function_calling"]
    assert providers.structured_method(chat) == "function_calling"
    assert providers.structured_method(object()) == "json_mode"       # the app's own models: unchanged

def test_redaction_of_keys_in_text():
    for secret in (KEY, OTHER, "gsk_" + "a1" * 12, "sk-proj-" + "x" * 30, "sk-or-v1-" + "f" * 40):
        out = applog.redact(f"error: {secret} rejected")
        assert secret not in out and applog.MASK in out
    assert applog.redact("Authorization: Bearer abcdefghijklmnop") == "Authorization: " + applog.MASK
    assert applog.redact('{"api_key": "abcdefghijklmnop"}') == '{"api_key": "' + applog.MASK + '"}'
    custom = "custom-provider-key-123456"
    applog.remember_secret(custom)
    assert custom not in applog.redact(f"bad key {custom}")
    assert applog.redact("nothing secret here, 6159MUM") == "nothing secret here, 6159MUM"

def test_custom_base_urls_must_be_https_public_and_allowed(monkeypatch):
    def resolve(ip):
        return lambda host, port, **kw: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port))]
    hosts = ["openrouter.ai"]
    monkeypatch.setattr(socket, "getaddrinfo", resolve("104.18.2.3"))
    assert providers.check_base_url("https://openrouter.ai/api/v1/", hosts) == "https://openrouter.ai/api/v1"
    for url in ("http://openrouter.ai/api/v1", "https://evil.example/api", "https://user:pw@openrouter.ai/",
                "ftp://openrouter.ai"):
        with pytest.raises(providers.UnsafeURL):
            providers.check_base_url(url, hosts)
    for ip in ("127.0.0.1", "10.1.2.3", "169.254.169.254", "192.168.1.1", "::1"):
        monkeypatch.setattr(socket, "getaddrinfo", resolve(ip))
        with pytest.raises(providers.UnsafeURL, match="private or reserved"):
            providers.check_base_url("https://openrouter.ai/api/v1", hosts)

def test_log_records_are_redacted(caplog):
    applog.install_redaction()
    caplog.set_level(logging.DEBUG)
    logging.getLogger("app.test").warning("provider said: Incorrect API key provided: %s", KEY)
    try:
        raise ProviderError(f"401 invalid x-api-key {OTHER}", 401)
    except ProviderError:
        logging.getLogger("app.test").exception("call failed")
    for rec in caplog.records:
        assert KEY not in rec.getMessage() and OTHER not in (rec.exc_text or "")
    assert KEY not in repr(_creds())
