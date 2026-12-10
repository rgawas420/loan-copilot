"""Who is calling: the logged-in user from the session cookie, and admin access (admin user or admin key)."""
import secrets

from fastapi import Cookie, Depends, Header, HTTPException

from app.core import permissions
from app.core.config import get_settings
from app.services import accounts
from app.services.support import STAFF_ROLES

SESSION_COOKIE = "um_session"


def optional_user(um_session: str | None = Cookie(default=None)):
    return accounts.session_user(um_session)


def current_user(user=Depends(optional_user)):
    if user is None:
        raise HTTPException(401, "Log in to continue.")
    return user


def require_feature(feature: str):
    """A dependency: the signed-in account may use this feature (app/core/permissions.py), else 403. Returns the
    user, like current_user. The feature name is checked now, so a typo fails at start-up, not in a request."""
    if feature not in permissions.FEATURES:
        raise KeyError(f"Unknown feature: {feature}")

    def check(user=Depends(current_user)):
        if not permissions.allowed(user, feature):
            raise HTTPException(403, {"code": "not_for_account", "feature": feature,
                                      "message": permissions.NOT_FOR_CUSTOMERS})
        return user
    return check


def feature_caller(feature: str):
    """For the AI routes that also served visitors (the anonymous daily allowance): with ACCOUNT_TYPES=on a login is
    required (a visitor has no account type) and the account must be allowed the feature; off, anyone, as before.
    Returns the user or None."""
    if feature not in permissions.FEATURES:
        raise KeyError(f"Unknown feature: {feature}")

    def check(user=Depends(optional_user)):
        if permissions.enabled():
            if user is None:
                raise HTTPException(401, "Log in to continue.")
            if not permissions.allowed(user, feature):
                raise HTTPException(403, {"code": "not_for_account", "feature": feature,
                                          "message": permissions.NOT_FOR_CUSTOMERS})
        return user
    return check


def admin_user(user=Depends(current_user)):
    if user["role"] != "admin":
        raise HTTPException(403, "Admins only.")
    return user


def support_staff(user=Depends(current_user)):
    """Help & Support only: admins and Support Managers. Use it on /api/admin/support routes, the answer feedback
    queue and the Banking Partners queue (view only), and nowhere else (tests/test_support_manager.py lists them);
    a signed-in person only, never ADMIN_API_KEY."""
    if user["role"] not in STAFF_ROLES:
        raise HTTPException(403, "Support staff only.")
    return user


def require_admin(x_admin_key: str | None = Header(default=None), user=Depends(optional_user)):
    """Staff endpoints accept a logged-in admin, or the shared ADMIN_API_KEY (scripts and the classic page)."""
    if user is not None and user["role"] == "admin":
        return
    s = get_settings()
    if s.app_env == "production" and s.admin_api_key in ("change-me", "change-me-in-production"):
        raise HTTPException(503, "Set a real ADMIN_API_KEY before using admin endpoints in production.")
    if not x_admin_key or not secrets.compare_digest(x_admin_key, s.admin_api_key):
        raise HTTPException(401, "Invalid admin key.")
