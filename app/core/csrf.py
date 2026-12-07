"""Cross-site request check for the cookie-authenticated API (AUTH_ROLES_AUDIT.md, stage 3).

The session cookie is SameSite=Lax, which already keeps it off most cross-site requests. This closes the rest: a
state-changing request (POST, PUT, PATCH, DELETE) to /api whose browser-sent Origin names another site is refused
before any route runs. Requests without an Origin header pass: browsers send one on every cross-site request of
these methods, and the mobile app (React Native), scripts and the payment provider's webhook send none.

Allowed: the request's own host (each domain of the app, e.g. 9paisa.com and loan-guide.e-gp.in, is its own
origin) and TRUSTED_ORIGINS (comma-separated, e.g. a separately hosted front end).
"""
from urllib.parse import urlsplit

from starlette.responses import JSONResponse

from app.core.config import get_settings

UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}
EXEMPT = ("/api/webhooks/",)          # server-to-server, signed by the payment provider


def _host(origin: str) -> str:
    try:
        return (urlsplit(origin).netloc or "").lower()
    except ValueError:
        return ""


def trusted(origin: str, host: str) -> bool:
    if not origin or origin == "null":
        return origin == ""            # "null" (sandboxed frames, file pages) is never trusted
    got = _host(origin)
    if got and got == (host or "").lower():
        return True
    s = get_settings()
    if s.app_env != "production" and got.split(":")[0] in ("localhost", "127.0.0.1"):
        return True                    # the Vite dev server's proxy rewrites Host (changeOrigin)
    extra = {o.strip().rstrip("/").lower() for o in s.trusted_origins.split(",") if o.strip()}
    return origin.rstrip("/").lower() in extra


class OriginCheck:
    """ASGI middleware (pure ASGI, so streamed answers are not buffered)."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["method"] in UNSAFE and scope["path"].startswith("/api/") \
                and not scope["path"].startswith(EXEMPT):
            headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope["headers"]}
            if "origin" in headers and not trusted(headers["origin"], headers.get("host", "")):
                resp = JSONResponse({"detail": "This request came from another website and was refused."}, 403)
                return await resp(scope, receive, send)
        return await self.app(scope, receive, send)
