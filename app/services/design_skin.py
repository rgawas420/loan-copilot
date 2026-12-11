"""DESIGN_SKIN: who sees the Paisabazaar-style look (DESIGN_REFRESH_PROMPT.md). The look itself is all in the browser
(frontend/src/skin-pb.css); the server only says whether to switch it on, in /api/auth/me and /api/auth/config."""
from typing import Optional

from app.core.config import get_settings


def mode() -> str:
    m = (get_settings().design_skin or "off").strip().lower()
    return m if m in ("off", "admin", "on") else "off"


def allowed(user: Optional[dict]) -> bool:
    """This signed-in account sees the new look: on = everyone; admin = admins only."""
    m = mode()
    return m == "on" or (m == "admin" and bool(user) and user.get("role") == "admin")


def for_everyone() -> bool:
    """The sign-in and sign-up pages (no account yet) show the new look only when it is on for everyone."""
    return mode() == "on"
