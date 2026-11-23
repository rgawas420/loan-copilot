"""System: the running server as production runs it. Startup, the web app's files, the login cookie, production
safety switches, limits and error responses, over real HTTP to a real uvicorn process."""
import re
import shutil
import tempfile
from pathlib import Path

import httpx
import pytest

from tests.system.harness import Server, server_env


def test_health_reports_the_production_setup(system):
    h = httpx.get(system.base + "/api/health").json()
    assert h["status"] == "ok" and h["vector_store"] == "local"
    assert h["llm_provider"] == "openai" and h["llm_configured"] is True and h["byok_enabled"] is False
    log = system.server.text()
    assert "KB sync: 3 indexed" in log and "Traceback" not in log.split("Knowledge base ready")[0]


def test_the_web_app_and_its_files_are_served(system):
    page = httpx.get(system.base + "/")
    assert page.status_code == 200 and "text/html" in page.headers["content-type"]
    assert page.headers["cache-control"] == "no-cache"                     # a deploy reaches every browser
    assets = re.findall(r'(?:src|href)="(/assets/[^"]+)"', page.text)
    assert assets, "index.html names no built assets"
    for a in assets:
        r = httpx.get(system.base + a)
        assert r.status_code == 200 and len(r.content) > 100, a
    sw = httpx.get(system.base + "/sw.js")
    assert sw.status_code == 200 and "javascript" in sw.headers["content-type"] and sw.headers["cache-control"] == "no-cache"
    assert httpx.get(system.base + "/manifest.webmanifest").headers["content-type"].startswith("application/manifest+json")
    assert httpx.get(system.base + "/offline.html").status_code == 200
    assert httpx.get(system.base + "/classic").status_code == 200
    assert httpx.get(system.base + "/not-a-page").status_code == 404
    missing = httpx.get(system.base + "/api/not-a-route")
    assert missing.status_code == 404 and missing.headers["content-type"].startswith("application/json")


def test_the_login_cookie_is_locked_down(system):
    b, _ = system.partner("Cookie Check")
    raw = b.set_cookie_header.lower()
    for flag in ("httponly", "secure", "samesite=lax", "path=/", "max-age=604800"):
        assert flag in raw, (flag, b.set_cookie_header)
    assert b.get("/api/auth/me").status_code == 200
    stolen = b.cookie
    assert b.post("/api/auth/logout").status_code == 200 and b.cookie is None
    b.cookie = stolen                                                       # the old cookie, replayed
    assert b.get("/api/auth/me").status_code == 401                         # the session ended on the server


def test_production_switches(system):
    anon = system.browser()
    r = anon.post("/api/auth/register", json={"email": "walkin@example.com", "name": "W", "password": "correct-horse"})
    assert r.status_code == 403                                             # accounts come from the Admin console
    p, _ = system.partner("Prod Switch")
    plans = p.get("/api/plans").json()
    assert plans["provider"] == "mock"
    assert p.post("/api/subscription/mock/complete", json={"checkout_id": "x"}).status_code == 404   # dev-only route
    key = system.server.env["ADMIN_API_KEY"]
    assert anon.get("/api/policies", headers={"X-Admin-Key": key}).status_code == 200
    assert anon.get("/api/policies", headers={"X-Admin-Key": key + "x"}).status_code == 401
    assert p.get("/api/admin/billing/overview").status_code == 403


def test_bad_requests_get_clean_errors(system):
    p, _ = system.partner("Bad Input")
    r = p.post("/api/conversations", content=b"{not json", headers={"Content-Type": "application/json"})
    assert r.status_code == 422 and "Traceback" not in r.text
    big = b"0" * (11 * 1024 * 1024)                                         # MAX_UPLOAD_MB is 10
    r = p.post("/api/attachments", files={"file": ("big.txt", big)})
    assert r.status_code == 413 and "MB" in r.json()["detail"]
    assert httpx.get(system.base + "/api/health").status_code == 200        # still serving


@pytest.mark.xfail(strict=True, reason="FINDING 2026-11-23: FastAPI's /docs, /redoc and /openapi.json are on in "
                                       "production; they describe every route, admin ones included.")
def test_the_api_description_is_not_public_in_production(system):
    """/docs and /openapi.json list every route, admin ones included, with their parameters."""
    for path in ("/docs", "/redoc", "/openapi.json"):
        r = httpx.get(system.base + path)
        assert r.status_code == 404, f"{path} is public in production ({r.status_code})"


# ------------------------------------------------------------------ servers with other settings (short-lived)
def _short(**overrides):
    data = Path(tempfile.mkdtemp(prefix="umsys-cfg-"))
    return Server(data, server_env(data, None, WARMUP="false", **overrides), startup_timeout=120)


def test_production_refuses_to_start_with_own_keys_and_no_master_key():
    s = _short(BYOK_ENABLED="true", BYOK_ENCRYPTION_KEY="")
    try:
        with pytest.raises(RuntimeError) as e:
            s.start(kb=False)
        assert "BYOK_ENCRYPTION_KEY" in str(e.value)
    finally:
        s.stop()
        shutil.rmtree(s.data, ignore_errors=True)


def test_the_placeholder_admin_key_is_refused_in_production():
    s = _short(ADMIN_API_KEY="change-me")
    try:
        s.start(kb=False)
        r = httpx.get(s.base + "/api/policies", headers={"X-Admin-Key": "change-me"})
        assert r.status_code == 503 and "ADMIN_API_KEY" in r.text
    finally:
        s.stop()
        shutil.rmtree(s.data, ignore_errors=True)
