"""The Support Manager role: a whole ticket can be worked from first reply to resolved, and nothing else opens. The
route walk goes over every registered route, so a new admin route is covered without anyone remembering to add it."""
import re
from datetime import timedelta

import pytest
from fastapi.routing import APIRoute

from app.api import deps
from app.main import app
from app.services import accounts, admin_push, source_policy, support
from app.services.db import iso, now, transaction
from tests.test_support import PDF, _admin, _new, _upload, _user


def _manager(name="Priya Sharma"):
    _admin()                                                       # the first account of a fresh database is the admin
    c, u = _user(name)
    return c, accounts.update_user(u["id"], -1, role="support_manager")


def _guards(route) -> set:
    found, todo = set(), [route.dependant]
    while todo:
        d = todo.pop()
        found.add(getattr(d.call, "__name__", ""))
        todo += d.dependencies
    return found


def _walk(routes, prefix=""):
    """(full path, route) of every API route; included routers are wrapped, and may nest."""
    for r in routes:
        if isinstance(r, APIRoute):
            yield prefix + r.path, r
        elif hasattr(r, "original_router"):
            yield from _walk(r.original_router.routes, prefix + (getattr(r.include_context, "prefix", "") or ""))


def _api_routes():
    return list(_walk(app.routes))


def test_the_walk_really_sees_every_route():
    assert set(app.openapi()["paths"]) <= {path for path, _ in _api_routes()}


def test_a_ticket_can_be_worked_from_first_reply_to_resolved():
    m, mu = _manager()
    p, _ = _user("Asha")
    conv = _new(p, "Which bank funds schools?", "other")
    cid = conv["id"]
    base = f"/api/admin/support/conversations/{cid}"

    assert any(x["id"] == cid for x in m.get("/api/admin/support/conversations").json()["items"])
    assert m.get(base).json()["subject"]
    assert m.post(f"{base}/read").status_code == 200
    assert m.post(f"{base}/messages", json={"text": "Checking this for you"}).status_code == 200
    assert m.post(f"{base}/messages", json={"text": "looks like a follow-up", "internal": True}).status_code == 200
    assert m.patch(base, json={"priority": "high", "category": "ai_answer", "assigned_admin_id": mu["id"]}).status_code == 200
    file = _upload(m, cid, "note.pdf", PDF, admin=True).json()
    assert m.post(f"{base}/messages", json={"text": "", "attachment_ids": [file["id"]]}).status_code == 200
    assert m.get(f"/api/support/attachments/{file['id']}/download").status_code == 200
    assert m.patch(base, json={"status": "resolved"}).status_code == 200

    done = m.get(base).json()
    assert done["status"] == "resolved" and done["assigned_admin_id"] == mu["id"] and done["first_response_at"]
    assert any(x["id"] == cid for x in m.get("/api/admin/support/conversations", params={"status": "resolved"}).json()["items"])
    assert any(x["action"] == "support_reply" and conv["number"] in x["detail"] for x in accounts.recent_activity(50, mu["id"]))
    assert any(x["action"] == "support_update" and conv["number"] in x["detail"] for x in accounts.recent_activity(50, mu["id"]))


def test_response_times_are_tracked():
    m, _ = _manager()
    p, _ = _user()
    conv = _new(p, "timing", "other")
    start = now() - timedelta(hours=3)
    with transaction() as c:
        c.execute("UPDATE support_conversations SET created=?, first_response_at=?, resolved_at=? WHERE id=?",
                  (iso(start), iso(start + timedelta(minutes=30)), iso(start + timedelta(hours=2)), conv["id"]))
        c.execute("UPDATE support_conversations SET created=? WHERE id != ?", (iso(now() - timedelta(days=90)), conv["id"]))
    s = m.get("/api/admin/support/summary").json()
    assert s["timing"]["first_response_minutes"] == 30 and s["timing"]["resolution_minutes"] == 120
    assert s["timing"]["resolved"] == 1 and s["timing"]["tickets"] == 1
    assert {"waiting_admin", "waiting_user", "unassigned", "mine"} <= set(s["counts"])


# Answer feedback (FEEDBACK_REVIEW.md): Support Managers read the queue, write notes and message the partner; every
# other feedback route (status, triage, re-run, bulk, golden) stays admin-only.
FEEDBACK_STAFF = {("GET", "/api/admin/rag/feedback"), ("GET", "/api/admin/rag/feedback/meta"),
                  ("GET", "/api/admin/rag/feedback/summary"), ("GET", "/api/admin/rag/feedback/export.csv"),
                  ("GET", "/api/admin/rag/feedback/insights"), ("GET", "/api/admin/rag/feedback/{fid}"),
                  ("POST", "/api/admin/rag/feedback/{fid}/note"), ("GET", "/api/admin/rag/feedback/{fid}/notify-text"),
                  ("POST", "/api/admin/rag/feedback/{fid}/ask"), ("POST", "/api/admin/rag/feedback/{fid}/notify")}
# Banking Partners (BANKING_PARTNER_AUDIT.md decision 7): Support Managers view the queue and an application (contacts
# masked); the file, decisions and the Knowledge Base step stay admin-only.
FEEDBACK_STAFF |= {("GET", "/api/admin/bankers"), ("GET", "/api/admin/bankers/{app_id}"),
                   ("GET", "/api/admin/banker-updates")}
# Channel Partners (CHANNEL_PARTNER_AUDIT.md decision D7): the same, view only and masked; decisions stay admin-only.
FEEDBACK_STAFF |= {("GET", "/api/admin/partners"), ("GET", "/api/admin/partners/{user_id}")}
# Verification requests (KNOWLEDGE_GAPS_AUDIT.md decision 9): Support Managers create, assign, record replies and
# evidence; the status route refuses them verify / publish / reject / expire inside (tests/test_verification_requests.py).
FEEDBACK_STAFF |= {("GET", "/api/admin/kg/requests"), ("GET", "/api/admin/kg/requests/meta"),
                   ("POST", "/api/admin/kg/requests"), ("GET", "/api/admin/kg/requests/{rid}"),
                   ("POST", "/api/admin/kg/requests/{rid}/assign"), ("POST", "/api/admin/kg/requests/{rid}/response"),
                   ("POST", "/api/admin/kg/requests/{rid}/files"), ("GET", "/api/admin/kg/requests/{rid}/files/{fid}"),
                   ("POST", "/api/admin/kg/requests/{rid}/status")}


def test_the_support_guard_is_on_the_support_routes_and_nowhere_else():
    routes = _api_routes()
    assert sum(path.startswith("/api/admin/support") for path, _ in routes) >= 10
    for path, r in routes:
        guards = _guards(r)
        inbox = path.startswith("/api/admin/support") or any((m, path) in FEEDBACK_STAFF for m in r.methods)
        assert ("support_staff" in guards) == inbox, path
        if inbox:
            assert not {"admin_user", "require_admin"} & guards, path
        elif path.startswith("/api/admin/leads"):          # Leads CRM: admins; Support Managers with LEADS_CRM=on
            assert "lead_staff" in guards, path           # (their own and unassigned leads: tests/test_leads.py)
        elif "/admin" in path:
            assert {"admin_user", "require_admin"} & guards, f"{path} has no admin guard"


def test_every_admin_route_refuses_a_support_manager():
    m, _ = _manager()
    checked = 0
    for full, r in _api_routes():
        if not {"admin_user", "require_admin"} & _guards(r):
            continue
        path = re.sub(r"\{[^}]+\}", "1", full)
        for method in r.methods - {"HEAD", "OPTIONS"}:
            res = m.request(method, path, json={})
            assert res.status_code in (401, 403), f"{method} {path} answered {res.status_code}"
            checked += 1
    assert checked > 50                                            # the walk really covered the admin areas
    for area in ("/api/admin/users", "/api/admin/stats"):          # and the header key is not theirs either
        assert m.get(area).status_code in (401, 403)


def test_a_normal_user_gets_nothing_from_the_support_routes():
    p, _ = _user()
    checked = 0
    for full, r in _api_routes():
        if full.startswith("/api/admin/support"):
            path = re.sub(r"\{[^}]+\}", "1", full)
            for method in r.methods - {"HEAD", "OPTIONS"}:
                assert p.request(method, path, json={}).status_code == 403, f"{method} {path}"
                checked += 1
    assert checked >= 10


def test_the_admin_key_does_not_open_the_support_routes(monkeypatch):
    from fastapi.testclient import TestClient
    from app.core.config import get_settings
    monkeypatch.setattr(get_settings(), "admin_api_key", "a-real-key")
    assert TestClient(app).get("/api/admin/support/summary", headers={"X-Admin-Key": "a-real-key"}).status_code == 401


def test_a_support_manager_cannot_change_roles():
    m, mu = _manager()
    _, other = _user("Other")
    for target in (mu["id"], other["id"]):
        for role in ("admin", "support_manager", "user"):
            assert m.patch(f"/api/admin/users/{target}", json={"role": role}).status_code == 403
    assert accounts.get_user(mu["id"])["role"] == "support_manager"
    assert accounts.get_user(other["id"])["role"] == "user"


def test_an_admin_sets_the_role_and_a_made_up_role_is_refused():
    a, _ = _admin()
    _, u = _user("New staff")
    assert a.patch(f"/api/admin/users/{u['id']}", json={"role": "support_manager"}).json()["user"]["role"] == "support_manager"
    assert a.patch(f"/api/admin/users/{u['id']}", json={"role": "superuser"}).status_code in (400, 422)


def test_the_last_admin_cannot_become_a_support_manager(monkeypatch):
    _, au = _admin()
    with pytest.raises(accounts.AccountError, match="your own admin access"):
        accounts.update_user(au["id"], au["id"], role="support_manager")
    monkeypatch.setattr(accounts, "_admin_count", lambda c: 1)
    with pytest.raises(accounts.AccountError, match="at least one active admin"):
        accounts.update_user(au["id"], -1, role="support_manager")
    assert accounts.get_user(au["id"])["role"] == "admin"


def test_the_answer_trace_is_for_admins_only():
    a, _ = _admin()
    m, _ = _manager()
    p, _ = _user()
    data = {"messages": [{"id": "q1", "role": "user", "text": "Axis code?"}, {"id": "a1", "role": "assistant", "text": "6159MUM"}]}
    chat = p.post("/api/conversations", json={"title": "Axis", "data": data}).json()
    conv = _new(p, "Is this right?", "ai_answer", ai_conversation_id=chat["id"], ai_message_id="a1")
    base = f"/api/admin/support/conversations/{conv['id']}"
    assert "trace_id" in a.get(base).json()["context"]
    seen = m.get(base).json()
    assert "trace_id" not in seen["context"] and seen["context"]["answer"] == "6159MUM"
    after = m.patch(base, json={"priority": "high"}).json()        # the reply to a change is the same view
    assert "trace_id" not in after["context"]


def test_answer_sources_stay_hidden_in_their_own_chats():
    _, mu = _manager()
    assert source_policy.sources_for(mu, [{"ref": "S1", "file": "policy.pdf"}]) == []


def test_a_partner_sees_only_the_team_and_never_a_note():
    m, mu = _manager("Priya Sharma")
    p, _ = _user("Asha")
    conv = _new(p, "hello", "other")
    base = f"/api/admin/support/conversations/{conv['id']}"
    m.post(f"{base}/messages", json={"text": "Hi there"})
    m.post(f"{base}/messages", json={"text": "secret note", "internal": True})
    m.patch(base, json={"assigned_admin_id": mu["id"]})
    res = p.get(f"/api/support/conversations/{conv['id']}")
    text = res.text
    assert "Priya" not in text and "Sharma" not in text and mu["email"] not in text and "secret note" not in text
    reply = next(x for x in res.json()["messages"] if x["text"] == "Hi there")
    assert reply["sender_name"] == "9paisa Support"
    accounts.update_user(mu["id"], -1, role="user")                # also after leaving the team
    assert "Priya" not in p.get(f"/api/support/conversations/{conv['id']}").text


def test_only_support_staff_can_be_assigned():
    m, mu = _manager()
    _, au = _admin()
    p, pu = _user()
    conv = _new(p, "hello", "other")
    base = f"/api/admin/support/conversations/{conv['id']}"
    assert m.patch(base, json={"assigned_admin_id": pu["id"]}).status_code == 400
    assert m.patch(base, json={"assigned_admin_id": au["id"]}).status_code == 200
    assert m.patch(base, json={"assigned_admin_id": mu["id"]}).status_code == 200
    staff = {x["id"] for x in m.get("/api/admin/support/summary").json()["admins"]}
    assert {mu["id"], au["id"]} <= staff and pu["id"] not in staff


def test_leaving_the_team_ends_access_and_alerts_and_frees_the_tickets():
    m, mu = _manager()
    p, _ = _user()
    conv = _new(p, "hello", "other")
    base = f"/api/admin/support/conversations/{conv['id']}"
    m.patch(base, json={"assigned_admin_id": mu["id"]})
    with admin_push.transaction() as c:
        c.execute("DELETE FROM admin_push_subscriptions")
    admin_push.subscribe(mu["id"], "https://fcm.googleapis.com/fcm/send/x", "key", "secret")
    assert [r["user_id"] for r in admin_push._rows()] == [mu["id"]]

    accounts.update_user(mu["id"], -1, role="user")
    assert m.get(base).status_code == 403 and m.get("/api/admin/support/summary").status_code == 403
    assert admin_push._rows() == []
    a, _ = _admin()
    freed = a.get(base).json()
    assert freed["assigned_admin_id"] is None
    assert any("no longer on the support team" in x["text"] for x in freed["messages"])
    assert "no longer on the support team" not in p.get(f"/api/support/conversations/{conv['id']}").text


def test_changing_between_staff_roles_keeps_the_tickets():
    m, mu = _manager()
    p, _ = _user()
    conv = _new(p, "hello", "other")
    m.patch(f"/api/admin/support/conversations/{conv['id']}", json={"assigned_admin_id": mu["id"]})
    accounts.update_user(mu["id"], -1, role="admin")
    assert m.get(f"/api/admin/support/conversations/{conv['id']}").json()["assigned_admin_id"] == mu["id"]


def test_the_guard_refuses_without_a_role():
    with pytest.raises(deps.HTTPException):
        deps.support_staff({"role": "user"})
    assert deps.support_staff({"role": "support_manager"})["role"] == "support_manager"
    assert support.STAFF_ROLES == ("admin", "support_manager")
