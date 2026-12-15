"""Integration: who may call what, across the whole API.

Walks every route the app really serves (not a hand-kept list), so a new admin route is checked the day it is added:
- every route that needs an admin, admin key or support staff refuses a visitor and an ordinary signed-in user;
- no route under /api/admin is reachable without one of those checks.
Nothing is changed: each call is refused before the route body runs (FastAPI resolves the access dependency before
path, query or body validation)."""
import re
import uuid

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app.api import deps
from app.api import leads as leads_api
from app.main import app

GUARDS = {deps.admin_user, deps.require_admin, deps.support_staff, leads_api.lead_staff}


def _guards(dependant) -> set:
    found = set()
    for d in dependant.dependencies:
        if d.call in GUARDS:
            found.add(d.call.__name__)
        found |= _guards(d)
    return found


def _served(routes):
    """APIRoutes, and the routes inside included routers (FastAPI 0.14x wraps each include_router in an
    _IncludedRouter whose effective_candidates() carry the full path and dependency tree)."""
    for r in routes:
        if isinstance(r, APIRoute):
            yield r
        for name in ("effective_candidates", "effective_low_priority_routes"):
            fn = getattr(r, name, None)
            if callable(fn):
                yield from fn()


def _routes():
    out = set()
    for r in _served(app.routes):
        if r.path.startswith("/api/") and getattr(r, "methods", None):
            for m in r.methods - {"HEAD", "OPTIONS"}:
                out.add((m, r.path, frozenset(_guards(r.dependant))))
    return sorted(out)


ROUTES = _routes()
GUARDED = [(m, p) for m, p, g in ROUTES if g]


def _concrete(path: str) -> str:
    return re.sub(r"\{[^}]+\}", "1", path)


def _user_client():
    """A signed-in ordinary user. The first account on an empty database becomes the admin, so when this run's
    first registration lands here, register again."""
    for _ in range(2):
        c = TestClient(app)
        r = c.post("/api/auth/register", json={"email": f"plain-{uuid.uuid4().hex[:8]}@example.com",
                                               "name": "Plain User", "password": "correct-horse"})
        assert r.status_code == 200, r.text
        if r.json()["user"]["role"] != "admin":
            return c
    raise AssertionError("every new account became an admin")


@pytest.fixture(scope="module")
def plain():
    return _user_client()


def test_the_walk_finds_the_admin_api():
    assert len(ROUTES) >= 280                     # 287 decorated routes when this was written
    assert len(GUARDED) > 150                     # most of them staff-only
    assert ("GET", "/api/admin/billing/overview") in GUARDED


def test_every_admin_path_has_an_access_check():
    open_admin = [f"{m} {p}" for m, p, g in ROUTES if p.startswith("/api/admin") and not g]
    assert open_admin == []


@pytest.mark.parametrize("method,path", GUARDED, ids=[f"{m} {p}" for m, p in GUARDED])
def test_visitor_is_refused(method, path):
    r = TestClient(app).request(method, _concrete(path), json={})
    assert r.status_code in (401, 403), f"{method} {path} -> {r.status_code}: {r.text[:200]}"


@pytest.mark.parametrize("method,path", GUARDED, ids=[f"{m} {p}" for m, p in GUARDED])
def test_ordinary_user_is_refused(plain, method, path):
    r = plain.request(method, _concrete(path), json={})
    assert r.status_code in (401, 403), f"{method} {path} -> {r.status_code}: {r.text[:200]}"


KEY_ROUTES = [(m, p) for m, p, g in ROUTES if "require_admin" in g]     # /api/policies, /api/ingest, /api/kb/sync ...


def test_admin_key_routes_are_found():
    assert ("POST", "/api/ingest") in KEY_ROUTES


@pytest.mark.parametrize("method,path", KEY_ROUTES, ids=[f"{m} {p}" for m, p in KEY_ROUTES])
def test_wrong_admin_key_is_refused(method, path):
    r = TestClient(app).request(method, _concrete(path), json={}, headers={"X-Admin-Key": "not-the-key"})
    assert r.status_code == 401
