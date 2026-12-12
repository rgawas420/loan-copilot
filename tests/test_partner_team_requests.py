"""Channel Partner approval, decision D6 (CHANNEL_PARTNER_AUDIT.md): a team owner adds a Channel Partner who is still
waiting for 9paisa approval. That makes a seat request, never a seat: it reserves the seat, the team page shows
"waiting for 9paisa approval", the admin queue shows "wants to join team X", approval seats them, a rejection drops
it, and the owner can cancel it."""
import uuid

import pytest
from fastapi.testclient import TestClient

from app.core import permissions
from app.core.config import get_settings
from app.main import app
from app.services import accounts, billing, teams
from app.services import partner_review as pr
from app.services.db import read

PASSWORD = "correct-horse"
DETAILS = {"pin": "411001", "city": "Pune City", "state": "Maharashtra", "firm_name": "Shree Finserv"}


def _email(tag="tr"):
    return f"{tag}-{uuid.uuid4().hex[:8]}@example.com"


@pytest.fixture(autouse=True)
def approval_on(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "account_types", "on")
    monkeypatch.setattr(s, "partner_approval", "on")
    accounts.register(_email("first"), "First", PASSWORD, "customer")   # never the first-account admin


@pytest.fixture
def admin():
    u = accounts.register(_email("admin"), "Asha Admin", PASSWORD, "partner")
    return accounts.update_user(u["id"], -1, role="admin")


def _owner(seats=3, name="Owner"):
    o = accounts.register(_email("own"), name, PASSWORD, "partner")
    plan = billing.save_plan({"name": f"T{uuid.uuid4().hex[:6]}", "price_minor": 199_900, "token_limit": 1,
                              "allowed_models": [], "requests_per_minute": 1000, "max_concurrent": 100,
                              "max_output_tokens": 1000, "max_context_tokens": 50_000, "seats": seats,
                              "ai_allowance_minor": 1000})
    billing.assign_plan(o["id"], plan["id"])
    return o


def _applicant(name="Waiting Agent"):
    u = accounts.register(_email(), name, PASSWORD, "partner", self_signup=True)
    pr.save(u["id"], pr.clean(DETAILS))
    return u


def _member_of(user_id):
    with read() as c:
        return teams.membership(c, user_id)


def test_adding_a_waiting_partner_reserves_a_seat_and_gives_nothing():
    owner, u = _owner(), _applicant()
    view = teams.add_member(owner["id"], u["email"])
    assert [w["user_id"] for w in view["waiting"]] == [u["id"]] and view["reserved_seats"] == 1
    assert view["used_seats"] == 1 and _member_of(u["id"]) is None              # no seat, no team
    assert permissions.effective_type(accounts.get_user(u["id"])) == permissions.PARTNER_PENDING
    assert pr.application_view(u["id"])["team"] == view["org"]["name"]
    row = next(q for q in pr.queue("pending") if q["user_id"] == u["id"])
    assert row["team"] == view["org"]["name"]                                     # "wants to join team X"
    assert pr.detail(u["id"], as_admin=True)["application"]["team"] == view["org"]["name"]


def test_approval_seats_them_in_the_team(admin):
    owner, u = _owner(), _applicant()
    teams.add_member(owner["id"], u["email"], "admin")
    out = pr.decide(u["id"], "approved", admin)
    org = teams.team_view(owner["id"])["org"]
    assert out["joined_team"] == org["name"]
    m = _member_of(u["id"])
    assert m["org_id"] == org["id"] and m["role"] == "admin" and m["added_by"] == owner["id"]
    view = teams.team_view(owner["id"])
    assert view["waiting"] == [] and view["used_seats"] == 2
    assert pr.queue(None) and all(q["team"] is None for q in pr.queue(None) if q["user_id"] == u["id"])


def test_a_rejection_drops_the_request_and_changes_keep_it(admin):
    owner, a, b = _owner(), _applicant("Asked Agent"), _applicant("Rejected Agent")
    teams.add_member(owner["id"], a["email"])
    teams.add_member(owner["id"], b["email"])
    pr.decide(a["id"], "changes_requested", admin, "Add your GST number.")
    pr.decide(b["id"], "rejected", admin, "Not verified.")
    waiting = [w["user_id"] for w in teams.team_view(owner["id"])["waiting"]]
    assert waiting == [a["id"]] and _member_of(b["id"]) is None
    with pytest.raises(teams.TeamError, match="not approved"):                    # and cannot be asked for again
        teams.add_member(owner["id"], b["email"])


def test_requests_count_against_the_seats():
    owner, u = _owner(seats=2), _applicant()
    teams.add_member(owner["id"], u["email"])
    other = accounts.register(_email("ok"), "Approved Partner", PASSWORD, "partner")
    with pytest.raises(teams.TeamError, match="seats"):
        teams.add_member(owner["id"], other["email"])


def test_one_request_per_person():
    owner, rival, u = _owner(), _owner(name="Rival"), _applicant()
    teams.add_member(owner["id"], u["email"])
    with pytest.raises(teams.TeamError, match="already waiting to join your team"):
        teams.add_member(owner["id"], u["email"])
    with pytest.raises(teams.TeamError, match="another team"):
        teams.add_member(rival["id"], u["email"])


def test_the_owner_cancels_a_request_through_the_api_and_a_member_cannot():
    owner, u = _owner(), _applicant()
    teams.add_member(owner["id"], u["email"])
    member = accounts.register(_email("mem"), "Plain Member", PASSWORD, "partner")
    teams.add_member(owner["id"], member["email"])
    with pytest.raises(teams.TeamError, match="owner or an admin"):
        teams.cancel_request(member["id"], u["id"])
    c = TestClient(app)
    assert c.post("/api/auth/login", json={"email": owner["email"], "password": PASSWORD}).status_code == 200
    r = c.delete(f"/api/team/requests/{u['id']}")
    assert r.status_code == 200, r.text
    assert r.json()["waiting"] == [] and r.json()["reserved_seats"] == 0
    assert c.delete(f"/api/team/requests/{u['id']}").status_code == 404


def test_deleting_the_applicant_drops_the_request():
    owner, u = _owner(), _applicant()
    teams.add_member(owner["id"], u["email"])
    accounts.delete_user(u["id"], -1)
    assert teams.team_view(owner["id"])["waiting"] == []
