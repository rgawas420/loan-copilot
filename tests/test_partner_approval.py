"""Channel Partner approval, stage 1 (CHANNEL_PARTNER_APPROVAL_PROMPT.md; CHANNEL_PARTNER_AUDIT.md): the mobile
column and its one-account-per-mobile rule, a self-registered Channel Partner starting as 'pending', and the
permissions that keep an applicant away from every partner feature, in routes and in answers, whatever the
switches say. The route walk covers every registered route, so a new route needs a decision here."""
import re
import sqlite3
import uuid
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.core import permissions
from app.core.config import get_settings
from app.main import app
from app.rag import metering
from app.services import accounts, contacts, teams
from app.services import banker_applications as ba
from tests.test_support_manager import _api_routes, _guards

PENDING_ONLY = ["partner_application", "support"]


def _email(tag="cp"):
    return f"{tag}-{uuid.uuid4().hex[:8]}@example.com"


def _mobile():
    return f"9{uuid.uuid4().int % 10**9:09d}"


@pytest.fixture
def types_on(monkeypatch):
    monkeypatch.setattr(get_settings(), "account_types", "on")


@pytest.fixture
def approval_on(monkeypatch, types_on):
    monkeypatch.setattr(get_settings(), "partner_approval", "on")


def _ordinary():
    """A non-admin account first, so a fresh database's first-account admin rule never decides a test."""
    accounts.register(_email("first"), "First", "correct-horse")


def _client(kind="partner", **extra):
    """A signed-in browser after its own sign-up (a partner gives the applicant's details, needed when approval is on)."""
    c = TestClient(app)
    more = DETAILS if kind == "partner" else {}
    r = c.post("/api/auth/register", json={"email": _email(), "name": "Prakash Partner", "password": "correct-horse",
                                           "account_type": kind, **more, **extra})
    assert r.status_code == 200, r.text
    return c, r.json()["user"]


# ------------------------------------------------------------------ contacts
@pytest.mark.parametrize("raw", ["9876543210", "+91 98765 43210", "91-9876543210", "098765 43210", " 98765-43210 "])
def test_every_way_of_writing_a_mobile_is_the_same_number(raw):
    assert contacts.clean_mobile(raw) == "9876543210"


@pytest.mark.parametrize("raw", ["", "12345", "5876543210", "98765432101", "abcdefghij", "+44 7911 123456"])
def test_a_wrong_mobile_is_refused(raw):
    with pytest.raises(contacts.ContactError):
        contacts.clean_mobile(raw)


def test_masks_hide_the_contact():
    assert contacts.mask_mobile("9876543210") == "98xxxxx210"
    assert contacts.mask_email("ravi@gmail.com") == "r***@gmail.com"
    assert ba.mask_mobile is contacts.mask_mobile                    # the banker queue uses the same masks


# ------------------------------------------------------------------ data
def test_old_database_gets_the_mobile_and_existing_partners_stay_approved(tmp_path, monkeypatch):
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as c:
        c.executescript("""
            CREATE TABLE users(id INTEGER PRIMARY KEY AUTOINCREMENT, email TEXT UNIQUE NOT NULL, name TEXT NOT NULL,
                password_hash TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'user', active INTEGER NOT NULL DEFAULT 1,
                created TEXT, last_login TEXT, google_sub TEXT, account_type TEXT NOT NULL DEFAULT 'partner',
                review_status TEXT);
            INSERT INTO users(email,name,password_hash,account_type) VALUES ('a@x.in','A','h','partner'),
                ('b@x.in','B','h','customer');
        """)

    def conn():
        c = sqlite3.connect(path)
        c.row_factory = sqlite3.Row
        return c
    monkeypatch.setattr(accounts, "_conn", conn)
    accounts.init_db()
    accounts.init_db()                                               # every start-up runs it
    with conn() as c:
        rows = c.execute("SELECT account_type, review_status, mobile FROM users ORDER BY id").fetchall()
        indexes = {r["name"] for r in c.execute("PRAGMA index_list(users)")}
    assert [tuple(r) for r in rows] == [("partner", None, None), ("customer", None, None)]
    assert "users_mobile" in indexes
    partner = {"role": "user", "account_type": rows[0]["account_type"], "review_status": rows[0]["review_status"]}
    assert permissions.effective_type(partner) == permissions.PARTNER     # no review status = approved (D2)


def test_the_mobile_is_stored_as_ten_digits_and_is_one_per_account():
    _ordinary()
    u = accounts.register(_email(), "Meera", "correct-horse", "customer", mobile="+91 98111 22334")
    assert u["mobile"] == "9811122334"
    for same in ("9811122334", "+91-98111-22334"):
        with pytest.raises(accounts.AccountError, match="mobile number already exists"):
            accounts.register(_email(), "Other", "correct-horse", "partner", mobile=same)
    assert accounts.mobile_taken("+91 98111 22334") and not accounts.mobile_taken("9811122334", u["id"])
    with pytest.raises(accounts.AccountError, match="10-digit"):
        accounts.register(_email(), "Bad", "correct-horse", mobile="12345")


def test_set_mobile_changes_or_clears_and_refuses_another_accounts_number():
    _ordinary()
    a = accounts.register(_email(), "A", "correct-horse", mobile=_mobile())
    b = accounts.register(_email(), "B", "correct-horse")
    with pytest.raises(accounts.AccountError):
        accounts.set_mobile(b["id"], a["mobile"])
    new = _mobile()
    assert accounts.set_mobile(b["id"], new)["mobile"] == new
    assert accounts.set_mobile(b["id"], "")["mobile"] is None


def test_a_banker_cannot_take_an_accounts_mobile_and_keeps_its_own_on_the_account():
    _ordinary()
    taken = accounts.register(_email(), "Has it", "correct-horse", mobile=_mobile())["mobile"]
    with pytest.raises(accounts.AccountError, match="mobile"):
        accounts.create_banker(_email("bk"), "Bina", "correct-horse", mobile=taken)
    assert ba.contact_taken(mobile=taken) == "mobile"
    own = _mobile()
    assert accounts.create_banker(_email("bk"), "Bina", "correct-horse", mobile=own)["mobile"] == own


def test_a_rejected_banker_gives_the_mobile_back(monkeypatch):
    monkeypatch.setattr(get_settings(), "account_types", "on")
    monkeypatch.setattr(get_settings(), "banking_partner", "on")
    _ordinary()
    mob = _mobile()
    u = accounts.create_banker(_email("bk"), "Bina", "correct-horse", mobile=mob)
    app_id, _ = ba.new_draft()
    from app.services.db import transaction
    with transaction() as c:
        c.execute("UPDATE ba_applications SET user_id=?, mobile=?, status='pending' WHERE id=?", (u["id"], mob, app_id))
    ba.set_status(app_id, "rejected", {"id": -1}, note="Not verifiable.")
    assert accounts.get_user(u["id"])["mobile"] is None and not accounts.mobile_taken(mob)


# ------------------------------------------------------------------ who starts pending
def test_a_self_registered_partner_waits_only_when_approval_is_on(monkeypatch, types_on):
    _ordinary()
    assert accounts.register(_email(), "P", "correct-horse", "partner", self_signup=True)["review_status"] is None
    monkeypatch.setattr(get_settings(), "partner_approval", "on")
    assert accounts.register(_email(), "P", "correct-horse", "partner", self_signup=True)["review_status"] == "pending"
    assert accounts.register(_email(), "C", "correct-horse", "customer", self_signup=True)["review_status"] is None
    # Admin > Add user (no self_signup): the admin's act is the approval
    assert accounts.register(_email(), "A", "correct-horse", "partner")["review_status"] is None


def test_approval_needs_account_types(monkeypatch):
    monkeypatch.setattr(get_settings(), "account_types", "off")
    monkeypatch.setattr(get_settings(), "partner_approval", "on")
    assert not permissions.partner_approval_on()
    _ordinary()
    assert accounts.register(_email(), "P", "correct-horse", "partner", self_signup=True)["review_status"] is None


def test_an_admin_email_never_waits(monkeypatch, approval_on):
    monkeypatch.setattr(get_settings(), "admin_emails", "boss-cp@example.com")
    u = accounts.register("boss-cp@example.com", "Boss", "correct-horse", "partner", self_signup=True)
    assert u["role"] == "admin" and u["review_status"] is None


def test_a_new_google_partner_waits_and_a_linked_account_keeps_its_state(approval_on):
    _ordinary()
    u, created = accounts.google_login("g-" + uuid.uuid4().hex, _email("g"), "Gita", True, kind="partner",
                                       mobile=_mobile(), partner_details=True)
    assert created and u["review_status"] == "pending" and u["mobile"]
    old = accounts.register(_email("old"), "Old", "correct-horse", "partner")          # approved partner
    linked, created = accounts.google_login("g-" + uuid.uuid4().hex, old["email"], "Old", True)
    assert not created and linked["review_status"] is None


def test_an_admin_switching_a_type_approves_and_a_customer_has_no_review(approval_on):
    _ordinary()
    p = accounts.register(_email(), "P", "correct-horse", "partner", self_signup=True)
    assert p["review_status"] == "pending"
    c = accounts.update_user(p["id"], -1, kind="customer")
    assert c["review_status"] is None
    assert accounts.update_user(p["id"], -1, kind="partner")["review_status"] is None
    customer = accounts.register(_email(), "C", "correct-horse", "customer")
    with pytest.raises(accounts.AccountError):
        accounts.set_review_status(customer["id"], "approved")         # a General User has no review
    assert accounts.set_review_status(p["id"], "rejected")["review_status"] == "rejected"


# ------------------------------------------------------------------ permissions
@pytest.mark.parametrize("status", ["pending", "changes_requested", "rejected"])
@pytest.mark.parametrize("types,approval", [("on", "on"), ("on", "off"), ("off", "on"), ("off", "off")])
def test_an_applicant_gets_only_the_status_page_and_support_whatever_the_switches(monkeypatch, status, types, approval):
    monkeypatch.setattr(get_settings(), "account_types", types)
    monkeypatch.setattr(get_settings(), "partner_approval", approval)
    user = {"role": "user", "account_type": "partner", "review_status": status}
    assert permissions.effective_type(user) == permissions.PARTNER_PENDING
    assert permissions.features(user) == PENDING_ONLY


@pytest.mark.parametrize("status", [None, "approved"])
def test_an_approved_partner_keeps_every_partner_feature(types_on, status):
    user = {"role": "user", "account_type": "partner", "review_status": status}
    got = set(permissions.features(user))
    assert {"rm_contacts", "partner_documents", "billing", "team", "byok", "new_chat"} <= got
    assert "partner_application" not in got


def test_staff_never_count_as_applicants():
    for role in ("admin", "support_manager"):
        user = {"role": role, "account_type": "partner", "review_status": "pending"}
        assert permissions.effective_type(user) == permissions.PARTNER


@pytest.mark.parametrize("types", ["on", "off"])
def test_answers_never_show_partner_material_to_an_applicant(monkeypatch, types):
    monkeypatch.setattr(get_settings(), "account_types", types)
    _ordinary()
    pending = accounts.register(_email(), "P", "correct-horse", "partner")
    accounts.set_review_status(pending["id"], "pending")
    approved = accounts.register(_email(), "Q", "correct-horse", "partner")
    for user, expected in ((pending, False), (approved, True)):
        with metering.metered(metering.Meter(SimpleNamespace(user_id=user["id"], plan={}))):
            for feature in ("rm_contacts", "partner_documents", "bank_compare"):
                assert metering.shows(feature) is expected, (user["name"], feature)


def test_a_team_cannot_seat_an_applicant(approval_on):
    """Decision D6: adding a waiting applicant makes a seat request (tests/test_partner_team_requests.py), never a
    seat: no membership, and the applicant stays limited to the application page."""
    _ordinary()
    owner = accounts.register(_email("own"), "Owner", "correct-horse", "partner")
    applicant = accounts.register(_email(), "Waiting", "correct-horse", "partner", self_signup=True)
    try:
        teams.add_member(owner["id"], applicant["email"])
    except teams.TeamError:
        pass                                                          # a one-seat plan: no room even for a request
    from app.services.db import read
    with read() as c:
        assert teams.membership(c, applicant["id"]) is None
    assert permissions.effective_type(accounts.get_user(applicant["id"])) == permissions.PARTNER_PENDING


# ------------------------------------------------------------------ API
def test_sign_up_needs_a_type_when_types_are_on(types_on):
    r = TestClient(app).post("/api/auth/register", json={"email": _email(), "name": "Old App",
                                                         "password": "correct-horse"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "account_type_needed"
    assert "Update it" in r.json()["detail"]["message"]


def test_sign_up_without_a_type_is_unchanged_when_types_are_off(monkeypatch):
    monkeypatch.setattr(get_settings(), "account_types", "off")
    r = TestClient(app).post("/api/auth/register", json={"email": _email(), "name": "A", "password": "correct-horse"})
    assert r.status_code == 200 and r.json()["user"]["account_type"] == "partner"


def test_a_partner_who_signs_up_lands_pending_and_me_says_so(approval_on):
    _ordinary()
    c, u = _client("partner")
    assert u["review_status"] == "pending"
    me = c.get("/api/auth/me").json()
    assert me["kind"] == "partner_pending" and me["features"] == PENDING_ONLY
    _, cust = _client("customer")
    assert cust["review_status"] is None


# Routes with no feature guard that an applicant may still open: their own account, chats and settings, public
# lookups, and sign-in itself. None of them answers a question or shows partner material. A new unguarded route
# fails test_the_route_walk until it is added here (or given a feature guard).
APPLICANT_MAY_OPEN = {
    "/api/auth/me", "/api/auth/config", "/api/auth/register", "/api/auth/login", "/api/auth/google",
    "/api/conversations", "/api/conversations/1", "/api/conversations/1/cases", "/api/feedback",
    "/api/usage/current", "/api/language", "/api/monitoring/notice", "/api/monitoring/notice/ack",
    "/api/tools", "/api/health", "/api/pin/1", "/api/case/save", "/api/case/1",
    "/api/partner/application",                 # stage 4: the applicant's own status page (feature partner_application)
    "/api/leads/mine", "/api/leads/consent",    # the account's own loan requests (none for a partner) and the consent text
    "/api/enquiries/me", "/api/enquiries/topics",   # the account's own enquiries and the form's topic list
}
SKIP = {"/api/auth/logout", "/api/auth/password"}       # would end or change the walking session


def test_the_route_walk_gives_an_applicant_nothing_else(approval_on):
    _ordinary()
    c, _ = _client("partner")
    opened, guarded = set(), 0
    for full, r in _api_routes():
        if not full.startswith("/api/") or "/admin" in full or full in SKIP:
            continue
        if {"admin_user", "require_admin", "support_staff", "admin_access"} & _guards(r):
            continue
        path = re.sub(r"\{[^}]+\}", "1", full)
        feature_guard = "check" in _guards(r)
        for method in sorted(r.methods - {"HEAD", "OPTIONS"}):
            res = c.request(method, path, json={})
            if feature_guard and not path.startswith(("/api/support", "/api/partner/application")):
                assert res.status_code in (401, 403, 404), f"{method} {path} answered {res.status_code}"
                guarded += 1
            elif res.status_code < 300:
                opened.add(path)
    assert guarded > 60                                               # the walk really reached the feature routes
    support_paths = {p for p in opened if p.startswith("/api/support")}
    banker_paths = {p for p in opened if p.startswith("/api/banker")}
    assert opened - support_paths - banker_paths <= APPLICANT_MAY_OPEN, sorted(opened - APPLICANT_MAY_OPEN)
    for p in banker_paths:                                            # the public Banking Partner registration only
        assert not p.startswith("/api/banker/portal"), p


# ------------------------------------------------------------------ stage 2: the sign-up forms
from tests.test_google_auth import google  # noqa: E402,F401  (the stand-in for Google's token check)

DETAILS = {"pin": "411001", "city": "Pune City", "district": "Pune", "state": "Maharashtra",
           "firm_name": "Shree Finserv", "referred_by": "Anil (HDFC Pune)"}


def _sign_up(c=None, **body):
    c = c or TestClient(app)
    base = {"email": _email(), "name": "Prakash Partner", "password": "correct-horse", "mobile": _mobile()}
    return c, c.post("/api/auth/register", json={**base, **body})


@pytest.mark.no_auto_mobile
@pytest.mark.parametrize("types", ["on", "off"])
def test_every_sign_up_needs_a_mobile(monkeypatch, types):
    monkeypatch.setattr(get_settings(), "account_types", types)
    r = TestClient(app).post("/api/auth/register", json={"email": _email(), "name": "A", "password": "correct-horse",
                                                         "account_type": "customer"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "mobile_needed"
    assert "Update it" in r.json()["detail"]["message"]                # what an older app shows


def test_the_mobile_is_checked_and_one_per_account_through_the_api(types_on):
    _ordinary()
    _, r = _sign_up(account_type="customer", mobile="12345")
    assert r.status_code == 422 and "10-digit" in r.json()["detail"]
    _, r = _sign_up(account_type="customer", mobile="+91 99887 76655")
    if r.status_code == 200:                                          # a random earlier test may hold it: rarely
        assert r.json()["user"]["mobile"] == "9988776655"
        _, again = _sign_up(account_type="partner", mobile="9988776655")
        assert again.status_code == 422 and "mobile number already exists" in again.json()["detail"]


def test_an_applicant_must_give_a_pin_and_their_details_are_kept(approval_on):
    from app.services import partner_review
    _ordinary()
    _, r = _sign_up(account_type="partner")
    assert r.status_code == 422 and r.json()["detail"]["code"] == "bad_pin"
    _, r = _sign_up(account_type="partner", pin="011001")             # an Indian PIN never starts with 0
    assert r.status_code == 422
    c, r = _sign_up(account_type="partner", **DETAILS)
    u = r.json()["user"]
    assert r.status_code == 200 and u["review_status"] == "pending"
    assert partner_review.profile(u["id"]) == {**DETAILS}
    assert c.get("/api/auth/me").json()["kind"] == "partner_pending"
    accounts.delete_user(u["id"], -1)
    assert partner_review.profile(u["id"]) is None                    # deleting the account deletes the details


def test_a_general_user_or_an_approved_partner_is_never_asked_for_partner_details(monkeypatch, types_on):
    from app.services import partner_review
    _ordinary()
    _, r = _sign_up(account_type="customer", **DETAILS)               # sent anyway: ignored, never stored
    assert r.status_code == 200 and partner_review.profile(r.json()["user"]["id"]) is None
    _, r = _sign_up(account_type="partner")                           # approval off: a partner straight away
    assert r.status_code == 200 and r.json()["user"]["review_status"] is None


def test_the_sign_in_page_knows_when_partners_apply(monkeypatch, types_on):
    assert TestClient(app).get("/api/auth/config").json()["partner_approval"] is False
    monkeypatch.setattr(get_settings(), "partner_approval", "on")
    assert TestClient(app).get("/api/auth/config").json()["partner_approval"] is True


def test_admin_add_user_takes_an_optional_mobile(types_on):
    boss = accounts.register(_email("boss"), "Asha Admin", "correct-horse", "partner")
    accounts.update_user(boss["id"], -1, role="admin")
    admin = TestClient(app)
    assert admin.post("/api/auth/login", json={"email": boss["email"], "password": "correct-horse"}).status_code == 200
    r = admin.post("/api/admin/users", json={"email": _email(), "name": "No Mobile", "password": "correct-horse",
                                             "account_type": "partner", "mobile": ""})
    assert r.status_code == 200 and r.json()["user"]["mobile"] is None
    m = _mobile()
    r = admin.post("/api/admin/users", json={"email": _email(), "name": "With", "password": "correct-horse",
                                             "account_type": "partner", "mobile": m})
    assert r.json()["user"]["mobile"] == m and r.json()["user"]["review_status"] is None


@pytest.mark.no_auto_mobile
def test_a_new_google_account_gives_its_mobile_and_an_applicant_its_pin_before_anything_is_made(google, approval_on):
    from app.services import partner_review
    _ordinary()
    email = _email("gg")
    tok = google(email)
    c = TestClient(app)

    def go(**body):
        return c.post("/api/auth/google", json={"credential": tok, **body})
    assert go().json()["detail"]["code"] == "account_type_needed"
    assert go(account_type="partner").json()["detail"]["code"] == "mobile_needed"
    m = _mobile()
    assert go(account_type="partner", mobile=m).json()["detail"]["code"] == "partner_details_needed"
    assert go(account_type="partner", mobile=m, pin="12").status_code == 422          # checked before anything
    assert not accounts.email_exists(email)                                           # nothing made so far
    r = go(account_type="partner", mobile=m, **DETAILS)
    u = r.json()["user"]
    assert r.status_code == 200 and r.json()["created"] and u["review_status"] == "pending" and u["mobile"] == m
    assert partner_review.profile(u["id"])["pin"] == "411001"
    again = TestClient(app).post("/api/auth/google", json={"credential": tok})        # signing in again: no questions
    assert again.status_code == 200 and not again.json()["created"]


@pytest.mark.no_auto_mobile
def test_a_new_google_general_user_needs_only_type_and_mobile(google, approval_on):
    _ordinary()
    tok = google(_email("gu"))
    c = TestClient(app)
    r = c.post("/api/auth/google", json={"credential": tok, "account_type": "customer", "mobile": _mobile()})
    assert r.status_code == 200 and r.json()["user"]["review_status"] is None
