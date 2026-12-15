"""Banking Partner, stage 1 (BANKING_PARTNER_PROMPT.md; BANKING_PARTNER_AUDIT.md): the banker type, its review status,
the permissions (never a partner's, nothing before approval), the application record, its status moves and history,
and retention."""
import sqlite3
import uuid
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.core import permissions
from app.core.config import get_settings
from app.main import app
from app.services import accounts
from app.services import banker_applications as ba
from app.services.db import iso, now, read, transaction

# Since 2026-12-15 an approved banker also has a General User's New Chat and Document Chat (with General User answers).
APPROVED = {"application_status", "banker_portal", "support", "tools_calculators", "tools_knowledge",
            "new_chat", "doc_chat", "case_documents", "voice", "templates_form",
            "tools_company", "tools_pincode", "tools_cibil"}                  # every tool for every type (2026-12-15)


def _email(tag="b"):
    return f"{tag}-{uuid.uuid4().hex[:8]}@example.com"


@pytest.fixture
def on(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "account_types", "on")
    monkeypatch.setattr(s, "banking_partner", "on")
    return s


def _ordinary():
    """A non-admin account first, so a fresh database's first-account admin rule never decides a test."""
    accounts.register(_email("first"), "First", "correct-horse")


def _banker(status="pending"):
    _ordinary()
    u = accounts.create_banker(_email(), "Bina Banker", "correct-horse")
    return accounts.set_review_status(u["id"], status) if status != "pending" else u


def _application(user_id=None, mobile=None, email=None, status="draft"):
    app_id, token = ba.new_draft()
    with transaction() as c:
        c.execute("UPDATE ba_applications SET user_id=?, full_name=?, mobile=?, personal_email=?, lender=?, status=? "
                  "WHERE id=?", (user_id, "Bina Banker", mobile or f"9{uuid.uuid4().int % 10**9:09d}",
                                 email or _email("app"), "HDFC Bank", status, app_id))
    return app_id, token


# ------------------------------------------------------------------ data
def test_old_database_gets_review_status_and_nothing_else_changes(tmp_path, monkeypatch):
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as c:
        c.executescript("""
            CREATE TABLE users(id INTEGER PRIMARY KEY AUTOINCREMENT, email TEXT UNIQUE NOT NULL, name TEXT NOT NULL,
                password_hash TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'user', active INTEGER NOT NULL DEFAULT 1,
                created TEXT, last_login TEXT, google_sub TEXT, account_type TEXT NOT NULL DEFAULT 'partner');
            INSERT INTO users(email,name,password_hash,account_type) VALUES ('a@x.in','A','h','partner'),
                ('b@x.in','B','h','customer');
        """)

    def conn():
        c = sqlite3.connect(path)
        c.row_factory = sqlite3.Row
        return c
    monkeypatch.setattr(accounts, "_conn", conn)
    accounts.init_db()
    accounts.init_db()                            # every start-up runs it
    with conn() as c:
        rows = c.execute("SELECT account_type, review_status FROM users ORDER BY id").fetchall()
    assert [(r["account_type"], r["review_status"]) for r in rows] == [("partner", None), ("customer", None)]


def test_a_banker_is_made_only_by_its_registration_and_never_an_admin(monkeypatch):
    monkeypatch.setattr(get_settings(), "admin_emails", "boss-bank@example.com")
    u = accounts.create_banker("boss-bank@example.com", "Boss", "correct-horse")      # a listed admin email
    assert u["account_type"] == "banker" and u["role"] == "user" and u["review_status"] == "pending"
    with pytest.raises(accounts.AccountError, match="registration"):
        accounts.register(_email(), "X", "correct-horse", "banker")
    with pytest.raises(accounts.AccountError, match="registration"):
        accounts.update_user(accounts.register(_email(), "Y", "correct-horse")["id"], -1, kind="banker")
    with pytest.raises(accounts.AccountError, match="cannot be changed"):
        accounts.update_user(u["id"], -1, kind="partner")              # a bank employee never becomes a partner
    assert accounts.get_user(u["id"])["account_type"] == "banker"
    with pytest.raises(accounts.AccountError, match="already exists"):
        accounts.create_banker("boss-bank@example.com", "Again", "correct-horse")
    with pytest.raises(accounts.AccountError, match="password"):
        accounts.create_banker(_email(), "No way in")                  # neither a password nor Google
    g = accounts.create_banker(_email(), "Google Banker", google_sub=uuid.uuid4().hex)
    assert g["google"] and not g["has_password"]


def test_the_sign_up_and_admin_api_refuse_the_banker_type():
    _ordinary()
    r = TestClient(app).post("/api/auth/register", json={"email": _email(), "name": "Z", "password": "correct-horse",
                                                         "account_type": "banker"})
    assert r.status_code == 422


def test_review_status_only_for_bankers_and_partners_and_only_known_values():
    b = _banker()
    with pytest.raises(accounts.AccountError, match="Review status"):
        accounts.set_review_status(b["id"], "maybe")
    # Channel Partner approval (tests/test_partner_approval.py) gives partners a review status too; a customer none
    cust = accounts.register(_email(), "C", "correct-horse", "customer")
    with pytest.raises(accounts.AccountError, match="Not a Banking Partner or Channel Partner"):
        accounts.set_review_status(cust["id"], "approved")


# ------------------------------------------------------------------ permissions
def test_a_banker_is_never_a_partner_whatever_the_switches_say(monkeypatch):
    b = _banker("approved")
    s = get_settings()
    for types in ("off", "on"):
        for banking in ("off", "admin", "on"):
            monkeypatch.setattr(s, "account_types", types)
            monkeypatch.setattr(s, "banking_partner", banking)
            assert permissions.effective_type(b) == "banker"
            got = set(permissions.features(b))
            for f, kinds in permissions.FEATURES.items():
                if kinds == permissions.PARTNER_ONLY:
                    assert f not in got, (types, banking, f)


def test_an_unknown_type_gets_nothing(on):
    ghost = {"id": 1, "role": "user", "account_type": "auditor"}
    assert permissions.effective_type(ghost) == permissions.NO_TYPE
    assert permissions.features(ghost) == []
    assert permissions.effective_type({"id": 2, "role": "admin", "account_type": "auditor"}) == "partner"   # staff


def test_pending_changes_and_rejected_bankers_see_only_their_application(on):
    for status in ("pending", "changes_requested", "rejected"):
        assert permissions.features(_banker(status)) == ["application_status"], status


def test_an_approved_banker_gets_the_decided_set(on):
    assert set(permissions.features(_banker("approved"))) == APPROVED       # decision 4


def test_with_the_switches_off_a_banker_gets_nothing(monkeypatch):
    b = _banker("approved")
    s = get_settings()
    monkeypatch.setattr(s, "account_types", "on")
    monkeypatch.setattr(s, "banking_partner", "off")
    assert permissions.features(b) == []
    monkeypatch.setattr(s, "banking_partner", "on")
    monkeypatch.setattr(s, "account_types", "off")
    assert permissions.features(b) == []


def test_partners_and_customers_are_unchanged(on):
    p = accounts.register(_email(), "P", "correct-horse", "partner")
    c = accounts.register(_email(), "C", "correct-horse", "customer")
    assert "application_status" not in permissions.features(p) and "banker_portal" not in permissions.features(c)
    assert set(permissions.features(c)) == {"new_chat", "doc_chat", "case_documents", "voice", "support", "templates_form",
                                            "tools_calculators", "tools_knowledge", "tools_cibil",
                                            "tools_company", "tools_pincode"}


def test_me_tells_the_screens_the_kind(on):
    _ordinary()
    c = TestClient(app)
    email = _email()
    accounts.create_banker(email, "Bina", "correct-horse")
    assert c.post("/api/auth/login", json={"email": email, "password": "correct-horse"}).status_code == 200
    me = c.get("/api/auth/me").json()
    assert me["kind"] == "banker" and me["features"] == ["application_status"]
    assert me["user"]["review_status"] == "pending"


def test_an_approved_banker_has_new_chat_and_document_chat_but_no_partner_routes(on):
    from tests.test_account_permissions import PARTNER_ONLY, _call
    _ordinary()
    c, email = TestClient(app), _email()
    b = accounts.create_banker(email, "Bina", "correct-horse")
    accounts.set_review_status(b["id"], "approved")
    assert c.post("/api/auth/login", json={"email": email, "password": "correct-horse"}).status_code == 200
    for method, path, body in PARTNER_ONLY:                         # payout, RM lists, billing, team...: never
        r = _call(c, method, path, body)
        assert r.status_code == 403, (path, r.status_code, r.text[:200])
    opens = [("POST", "/api/questionnaire/next", {"case": {}}), ("GET", "/api/doc-chat/config", None),
             ("GET", "/api/case-documents?case_ref=abc123", None)]
    for method, path, body in opens:                                # a General User's New Chat and Document Chat
        r = _call(c, method, path, body)
        assert r.status_code != 403, (path, r.status_code, r.text[:200])
    assert c.get("/api/support/config").status_code == 200          # Help & Support: decision 4


def test_a_banker_gets_general_user_answers(on):
    from app.core import permissions as p
    b = _banker("approved")
    assert p.general_style(p.effective_type(b)) and p.general_style(p.CUSTOMER)
    assert not p.general_style(p.PARTNER) and not p.allowed(b, "rm_contacts") and not p.allowed(b, "partner_documents")


def test_a_banker_under_review_cannot_reach_help_and_support(on):
    _ordinary()
    c, email = TestClient(app), _email()
    accounts.create_banker(email, "Bina", "correct-horse")
    assert c.post("/api/auth/login", json={"email": email, "password": "correct-horse"}).status_code == 200
    assert c.get("/api/support/config").status_code == 403


def test_admin_tools_access_can_include_bankers():
    from app.services import tool_settings
    assert "banker" in tool_settings.ACCOUNT_TYPES


# ------------------------------------------------------------------ applications
def test_lists_for_the_screens():
    o = ba.options()
    assert o["products"][:8] == ba.DESIGN_PRODUCTS[:8] and o["products"][-1] == "Other"
    assert len(o["products"]) == len(set(o["products"]))
    assert len(o["states"]) == 36 and "Maharashtra" in o["states"] and "Delhi" in o["states"]
    assert len(o["lenders"]) >= 100 and "HDFC Bank" in o["lenders"]
    assert o["upload_types"] == ["pdf", "xlsx", "xls", "docx", "doc"] and o["max_upload_mb"] == 10
    assert ba.mask_mobile("9876543210") == "98xxxxx210" and ba.mask_email("rahul.k@gmail.com") == "r***@gmail.com"


def test_the_application_moves_and_every_move_is_recorded():
    b = _banker()
    app_id, token = _application(b["id"])
    assert ba.by_draft_token(token)["id"] == app_id and ba.by_draft_token("wrong") is None
    v = ba.set_status(app_id, "pending", b, applicant=True)                      # submitted
    assert v["status"] == "pending" and v["submitted_at"]
    admin = {"id": -7}
    with pytest.raises(ba.ApplicationError, match="reason"):
        ba.set_status(app_id, "changes_requested", admin)
    ba.set_status(app_id, "changes_requested", admin, "Upload the current policy, not the 2023 one.")
    assert accounts.get_user(b["id"])["review_status"] == "changes_requested"
    assert ba.for_user(b["id"])["reason"] == "Upload the current policy, not the 2023 one."
    ba.set_status(app_id, "pending", b, applicant=True)                          # resubmitted
    assert ba.for_user(b["id"])["reason"] is None
    with pytest.raises(ba.ApplicationError, match="cannot become"):
        ba.set_status(app_id, "approved", b, applicant=True)                     # the banker cannot approve
    ba.set_status(app_id, "approved", admin)
    assert accounts.get_user(b["id"])["review_status"] == "approved"
    with pytest.raises(ba.ApplicationError, match="cannot become"):
        ba.set_status(app_id, "changes_requested", admin, "late")
    ba.set_status(app_id, "rejected", admin, "Not a current employee.")           # approval withdrawn
    assert accounts.get_user(b["id"])["review_status"] == "rejected"
    moves = [(e["from_status"], e["to_status"]) for e in ba.history(app_id)]
    assert moves == [("draft", "pending"), ("pending", "changes_requested"), ("changes_requested", "pending"),
                     ("pending", "approved"), ("approved", "rejected")]
    with pytest.raises(ba.ApplicationError, match="cannot become"):
        ba.set_status(app_id, "approved", admin)                                 # rejected is final


def test_another_bankers_application_cannot_be_submitted():
    owner, other = _banker(), _banker()
    app_id, _ = _application(owner["id"])
    with pytest.raises(ba.ApplicationError, match="not found"):
        ba.set_status(app_id, "pending", other, applicant=True)


def test_queue_is_masked_and_pending_first():
    a1, _ = _application(status="pending")
    a2, _ = _application(status="changes_requested")
    q = ba.queue(None)
    ids = [x["id"] for x in q]
    assert ids.index(a1) < ids.index(a2)
    row = next(x for x in q if x["id"] == a1)
    assert "xxxxx" in row["mobile"] and "***@" in row["personal_email"]
    assert ba.counts()["pending"] >= 1


def test_a_live_application_holds_its_mobile_and_email():
    mobile, email = f"9{uuid.uuid4().int % 10**9:09d}", _email("held")
    a, _ = _application(mobile=mobile, email=email, status="pending")
    assert ba.contact_taken(mobile=mobile) == "mobile"
    assert ba.contact_taken(email=email.upper()) == "email"
    assert ba.contact_taken(mobile=mobile, except_id=a) is None                  # its own
    with transaction() as c:
        c.execute("UPDATE ba_applications SET status='rejected' WHERE id=?", (a,))
    assert ba.contact_taken(mobile=mobile) is None                               # rejected: may apply again
    taken = accounts.register(_email("acct"), "Has account", "correct-horse")["email"]
    assert ba.contact_taken(email=taken) == "email"


# ------------------------------------------------------------------ retention
def test_rejected_applications_and_old_drafts_are_purged_after_retention(on):
    b = _banker("rejected")
    old, _ = _application(b["id"], status="rejected")
    fresh_b = _banker("rejected")
    fresh, _ = _application(fresh_b["id"], status="rejected")
    draft, token = _application()
    long_ago = iso(now() - timedelta(days=get_settings().banker_retention_days + 1))
    with transaction() as c:
        c.execute("INSERT INTO ba_events(application_id, ts, actor_id, from_status, to_status, note) "
                  "VALUES (?,?,?,?,?,?)", (old, long_ago, -7, "pending", "rejected", "Not a bank employee."))
        c.execute("UPDATE ba_applications SET reviewed_at=? WHERE id=?", (long_ago, old))
        c.execute("UPDATE ba_applications SET reviewed_at=? WHERE id=?", (iso(now()), fresh))
        c.execute("UPDATE ba_applications SET updated=? WHERE id=?", (long_ago, draft))
    assert ba.sweep() >= 2
    with read() as c:
        r = dict(c.execute("SELECT * FROM ba_applications WHERE id=?", (old,)).fetchone())
    assert r["purged_at"] and r["full_name"] is None and r["mobile"] is None and r["personal_email"] is None
    assert r["status"] == "rejected" and r["lender"] == "HDFC Bank"               # the decision record stays
    assert ba.history(old)[0]["note"] == "Not a bank employee."
    assert accounts.get_user(b["id"]) is None                                    # the account is gone
    assert ba.by_draft_token(token) is None                                      # the old draft too
    assert accounts.get_user(fresh_b["id"]) is not None and not ba.get(fresh)["purged"]


def test_deleting_the_account_removes_the_application_details():
    b = _banker()
    app_id, _ = _application(b["id"])
    accounts.delete_user(b["id"], -1)
    v = ba.get(app_id)
    assert v["purged"] and v["full_name"] is None and v["user_id"] is None
