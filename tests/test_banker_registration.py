"""Banking Partner, stage 3 (BANKING_PARTNER_PROMPT.md): the registration routes behind screens 1 to 7. The switch,
who may start, the draft cookie (never the URL), every screen's checks on the server, Google, the policy file,
submitting (the account is made, signed in, and sees only its application), and changes requested."""
import uuid

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app
from app.services import accounts
from app.services import banker_applications as ba
from app.services import notify

PDF = b"%PDF-1.4\n1 0 obj << >> endobj\ntrailer << >>\n%%EOF\n"


def _mobile():
    return f"9{uuid.uuid4().int % 10**9:09d}"


def _email(tag="r"):
    return f"{tag}-{uuid.uuid4().hex[:8]}@example.com"


@pytest.fixture
def on(monkeypatch):
    s = get_settings()
    for k, v in (("account_types", "on"), ("banking_partner", "on"), ("allow_registration", True),
                 ("app_env", "development"), ("notify_sms_provider", "mock"), ("notify_email_provider", "mock"),
                 ("auth_rate_limit_per_min", 10000), ("rate_limit_per_min", 10000), ("google_client_id", "")):
        monkeypatch.setattr(s, k, v)
    from app.services import verification
    monkeypatch.setattr(verification, "IP_SENDS_PER_HOUR", 10_000)     # every test request comes from one address
    notify.clear_outbox()
    accounts.register(_email("first"), "First", "correct-horse", "partner")   # the first-account admin rule aside
    return s


def _contacts(**over):
    body = {"full_name": "Bina Banker", "mobile": _mobile(), "personal_email": _email(), "work_email": "",
            "password": "correct-horse"}
    body.update(over)
    return body


PRO = {"lender": "HDFC Bank", "designation": "Sales Manager", "loan_category": "Home Loan", "branch_pin": "400001",
       "state": "Maharashtra", "district": "Mumbai", "city": "Mumbai", "branch": "Fort branch"}


def _verify(c, channel):
    code = c.post("/api/banker/code", json={"channel": channel}).json()["dev_code"]
    r = c.post("/api/banker/verify", json={"channel": channel, "code": code})
    assert r.status_code == 200, r.text
    return r.json()["application"]


def _filled(contacts=None):
    """A browser with a complete draft, ready for screen 6."""
    c = TestClient(app)
    assert c.post("/api/banker/start", json={}).status_code == 200
    body = contacts or _contacts()
    assert c.put("/api/banker/contacts", json=body).status_code == 200
    _verify(c, "sms")
    _verify(c, "email")
    assert c.put("/api/banker/professional", json=PRO).status_code == 200
    assert c.put("/api/banker/products", json={"products": ["Home Loan", "LAP"],
                                               "benefits": "Up to 80% LTV; salaried and self-employed."}).status_code == 200
    assert c.post("/api/banker/file", files={"file": ("policy.pdf", PDF, "application/pdf")}).status_code == 200
    return c, body


def test_credit_policy_answers_follow_selected_products_and_persist(on):
    c, _ = _filled()
    options = c.get("/api/banker/config").json()["options"]
    assert len(options["policy_questions"]) == 26
    assert "Gold Loan" in options["products"]
    path = "/api/banker/products"
    answers = {"1": {"response": "Test lender scheme"}, "H1": {"response": " 20% ", "exceptions": "By scheme"}}
    saved = c.put(path, json={"products": ["Home Loan"], "policy_answers": answers})
    assert saved.status_code == 200, saved.text
    assert saved.json()["application"]["policy_answers"]["H1"] == {"response": "20%", "exceptions": "By scheme"}
    assert c.put(path, json={"products": ["Home Loan"], "policy_answers": {"G1": {"response": "Wrong product"}}}).status_code == 422
    assert c.put(path, json={"products": ["Home Loan"], "policy_answers": {"1": {"response": "x" * 1501}}}).status_code == 422
    assert c.put(path, json={"products": ["Home Loan"]}).json()["application"]["policy_answers"]["H1"]["response"] == "20%"
    draft = c.get("/api/banker/application").json()["application"]
    assert [row["id"] for row in draft["answered_policy_questions"]] == ["1", "H1"]
    with ba.read() as connection:
        assert ba.masked_view(ba._row(connection, draft["id"]))["policy_answers"] == {}
    changed = c.put(path, json={"products": ["LAP"]}).json()["application"]
    assert set(changed["policy_answers"]) == {"1"}


# ------------------------------------------------------------------ the switch
def test_off_means_no_banking_partner_anywhere(on, monkeypatch):
    monkeypatch.setattr(on, "banking_partner", "off")
    c = TestClient(app)
    assert c.get("/api/auth/config").json()["banking_partner"] is False
    for method, path in (("get", "/api/banker/config"), ("get", "/api/banker/application"), ("post", "/api/banker/start"),
                         ("put", "/api/banker/contacts"), ("post", "/api/banker/submit")):
        r = getattr(c, method)(path, **({"json": {}} if method != "get" else {}))
        assert r.status_code in (404, 422), (path, r.status_code)
        assert r.status_code == 404 or path != "/api/banker/start"
    monkeypatch.setattr(on, "banking_partner", "on")
    monkeypatch.setattr(on, "account_types", "off")                       # needs ACCOUNT_TYPES=on too
    assert c.get("/api/banker/config").status_code == 404
    assert c.post("/api/banker/start", json={}).status_code == 404


def test_admin_mode_lets_only_admins_try_it(on, monkeypatch):
    monkeypatch.setattr(on, "banking_partner", "admin")
    anon = TestClient(app)
    assert anon.get("/api/auth/config").json()["banking_partner"] is False
    assert anon.get("/api/banker/config").json()["can_start"] is False
    assert anon.post("/api/banker/start", json={}).status_code == 403
    admin = TestClient(app)
    r = admin.post("/api/auth/register", json={"email": _email("adm"), "name": "A", "password": "correct-horse",
                                               "account_type": "partner"})
    accounts.update_user(r.json()["user"]["id"], -1, role="admin")
    assert admin.get("/api/banker/config").json()["can_start"] is True
    assert admin.post("/api/banker/start", json={}).status_code == 200


def test_on_offers_it_on_the_sign_up_screen_while_sign_up_is_open(on, monkeypatch):
    c = TestClient(app)
    assert c.get("/api/auth/config").json()["banking_partner"] is True
    cfg = c.get("/api/banker/config").json()
    assert cfg["can_start"] and cfg["options"]["designations"][0] == "Relationship Manager"
    assert cfg["notify"] == {"sms": True, "email": True, "test_mode": True} and cfg["code_minutes"] == 10
    monkeypatch.setattr(on, "allow_registration", False)
    assert c.get("/api/auth/config").json()["banking_partner"] is False
    assert c.post("/api/banker/start", json={}).status_code == 403


# ------------------------------------------------------------------ the draft
def test_the_draft_lives_in_an_http_only_cookie_and_survives_a_reload(on):
    c = TestClient(app)
    r = c.post("/api/banker/start", json={})
    assert r.status_code == 200
    cookie = r.headers["set-cookie"]
    assert "um_ba_draft=" in cookie and "HttpOnly" in cookie and "Path=/api/banker" in cookie
    a = r.json()["application"]
    assert a["status"] == "draft" and a["step"] == 1 and a["editable"] and a["missing"]["2"]
    assert c.post("/api/banker/start", json={}).json()["application"]["id"] == a["id"]   # a reload carries on
    assert c.get("/api/banker/application").json()["application"]["id"] == a["id"]
    other = TestClient(app)                                               # another browser sees nothing
    assert other.get("/api/banker/application").status_code == 404
    assert other.put("/api/banker/contacts", json=_contacts()).status_code == 404
    c.post("/api/banker/discard")
    assert c.get("/api/banker/application").status_code == 404


def test_every_screen_is_checked_on_the_server(on):
    c = TestClient(app)
    c.post("/api/banker/start", json={})
    for over, code in (({"mobile": "12345"}, "bad_mobile"), ({"personal_email": "x@"}, "bad_email"),
                       ({"work_email": "nope"}, "bad_email"), ({"full_name": "B"}, "bad_name"),
                       ({"password": ""}, "password_needed"), ({"password": "short"}, "bad_password")):
        r = c.put("/api/banker/contacts", json=_contacts(**over))
        assert r.status_code == 422 and r.json()["detail"]["code"] == code, (over, r.text)
    a = c.put("/api/banker/contacts", json=_contacts()).json()["application"]
    assert a["step"] == 3 and a["has_password"] and "password" not in str(a.get("pw_hash", ""))
    assert "pw_hash" not in a                                             # the hash never leaves the server
    for over in ({"lender": "Bank of Nowhere"}, {"designation": "Chief Dreamer"}, {"loan_category": "Gold Bars"},
                 {"state": "Atlantis"}, {"branch_pin": "12"}, {"city": ""}, {"branch": ""},
                 {"lender": "Other", "lender_other": ""}, {"designation": "Other", "designation_other": ""}):
        r = c.put("/api/banker/professional", json={**PRO, **over})
        assert r.status_code == 422, over
    for body in ({"products": []}, {"products": ["Home Loan", "Spaceships"]}, {"products": ["LAP"], "benefits": "x" * 3001}):
        assert c.put("/api/banker/products", json=body).status_code == 422, body


def test_a_typed_lender_is_filed_under_the_known_name_or_left_for_the_admin(on):
    c = TestClient(app)
    c.post("/api/banker/start", json={})
    a = c.put("/api/banker/professional", json={**PRO, "lender": "Other", "lender_other": "hdfc"}).json()["application"]
    assert a["lender"] == "HDFC Bank" and a["lender_other"] is None
    a = c.put("/api/banker/professional", json={**PRO, "lender": "Other",
                                                "lender_other": "Sahyadri Gramin Credit Co-op"}).json()["application"]
    assert a["lender"] == "Other" and a["lender_other"] == "Sahyadri Gramin Credit Co-op"
    a = c.put("/api/banker/professional", json={**PRO, "designation": "Other",
                                                "designation_other": "Cluster Head"}).json()["application"]
    assert a["designation"] == "Other" and a["designation_other"] == "Cluster Head"


def test_the_branch_pin_fills_the_place(on, monkeypatch):
    from app.services import places
    monkeypatch.setattr(places, "pin_place", lambda pin: {"city": "Fort", "district": "Mumbai", "state": "MAHARASHTRA"})
    c = TestClient(app)
    c.post("/api/banker/start", json={})
    assert c.get("/api/banker/pin/400001").json() == {"found": True, "city": "Fort", "district": "Mumbai",
                                                        "state": "Maharashtra"}
    assert c.get("/api/banker/pin/0400").status_code == 422
    monkeypatch.setattr(places, "pin_place", lambda pin: None)
    assert c.get("/api/banker/pin/999999").json()["found"] is False
    assert TestClient(app).get("/api/banker/pin/400001").status_code == 404     # only with a draft


# ------------------------------------------------------------------ the policy file
def test_the_policy_file_is_checked_replaced_removed_and_private(on, monkeypatch):
    c = TestClient(app)
    c.post("/api/banker/start", json={})
    bad = (("policy.exe", b"MZ...", 415), ("policy.pdf", b"MZ not a pdf", 415), ("policy.jpg", b"\xff\xd8\xff", 415),
           ("policy.pdf", b"", 422), ("policy.docx", b"PK\x03\x04 not a zip", 415))
    for name, data, status in bad:
        r = c.post("/api/banker/file", files={"file": (name, data)})
        assert r.status_code == status, (name, r.status_code, r.text)
    a = c.post("/api/banker/file", files={"file": ("Policy 2026.pdf", PDF)}).json()["application"]
    assert a["file_name"] == "Policy 2026.pdf" and a["file_size"] == len(PDF) and "file_path" not in a
    first = ba.file_path(a["id"])[0]
    a = c.post("/api/banker/file", files={"file": ("newer.pdf", PDF + b"%")}).json()["application"]
    assert a["file_name"] == "newer.pdf" and not first.exists()               # the earlier file is gone
    r = c.get("/api/banker/file")
    assert r.status_code == 200 and r.content == PDF + b"%" and r.headers["cache-control"] == "no-store"
    assert TestClient(app).get("/api/banker/file").status_code == 404        # nobody else
    path = ba.file_path(a["id"])[0]
    a = c.delete("/api/banker/file").json()["application"]
    assert a["file_name"] is None and not path.exists()
    monkeypatch.setattr(ba, "MAX_UPLOAD_MB", 0)
    assert c.post("/api/banker/file", files={"file": ("big.pdf", PDF)}).status_code == 413


# ------------------------------------------------------------------ submit
def test_submit_needs_every_screen_and_the_authorisation(on):
    c = TestClient(app)
    c.post("/api/banker/start", json={})
    c.put("/api/banker/contacts", json=_contacts())
    r = c.post("/api/banker/submit", json={"authorised": True})
    assert r.status_code == 422 and "Verify" in r.json()["detail"]["message"]
    c, _ = _filled()
    r = c.post("/api/banker/submit", json={"authorised": False})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "not_authorised"
    assert c.get("/api/banker/application").json()["application"]["missing"] == {}


def test_submitting_makes_a_pending_account_that_sees_only_its_application(on):
    c, body = _filled()
    r = c.post("/api/banker/submit", json={"authorised": True})
    assert r.status_code == 200, r.text
    a = r.json()["application"]
    assert a["status"] == "pending" and a["status_label"] == "Under review" and a["authorised"] and a["has_account"]
    assert not a["editable"]
    me = c.get("/api/auth/me").json()                                      # signed in to the new account
    assert me["kind"] == "banker" and me["user"]["review_status"] == "pending" and me["user"]["role"] == "user"
    assert me["user"]["email"] == body["personal_email"] and me["features"] == ["application_status"]
    assert c.get("/api/banker/application").json()["application"]["id"] == a["id"]   # by the account now
    assert c.put("/api/banker/contacts", json=body).status_code == 409                # nothing to edit while pending
    assert c.post("/api/banker/submit", json={"authorised": True}).status_code == 409
    fresh = TestClient(app)                                                # the password from screen 2 signs in
    assert fresh.post("/api/auth/login", json={"email": body["personal_email"],
                                               "password": "correct-horse"}).status_code == 200
    assert accounts.get_user(me["user"]["id"])["has_password"]
    acts = [x["action"] for x in accounts.recent_activity(20, user_id=me["user"]["id"])]
    assert "banker_application_submitted" in acts


def test_the_same_contacts_cannot_register_twice(on):
    c, body = _filled()
    c.post("/api/banker/submit", json={"authorised": True})
    again = TestClient(app)
    again.post("/api/banker/start", json={})
    r = again.put("/api/banker/contacts", json=_contacts(mobile=body["mobile"]))
    assert r.status_code == 409 and r.json()["detail"]["code"] == "already_registered"
    r = again.put("/api/banker/contacts", json=_contacts(personal_email=body["personal_email"]))
    assert r.status_code == 409


def test_an_admin_trying_it_stays_signed_in_as_the_admin(on, monkeypatch):
    monkeypatch.setattr(on, "banking_partner", "admin")
    c = TestClient(app)
    r = c.post("/api/auth/register", json={"email": _email("adm"), "name": "A", "password": "correct-horse",
                                           "account_type": "partner"})
    admin_id = r.json()["user"]["id"]
    accounts.update_user(admin_id, -1, role="admin")
    c.post("/api/banker/start", json={})
    c.put("/api/banker/contacts", json=_contacts())
    _verify(c, "sms"), _verify(c, "email")
    c.put("/api/banker/professional", json=PRO)
    c.put("/api/banker/products", json={"products": ["Car Loan"]})
    c.post("/api/banker/file", files={"file": ("p.pdf", PDF)})
    assert c.post("/api/banker/submit", json={"authorised": True}).status_code == 200
    assert c.get("/api/auth/me").json()["user"]["id"] == admin_id


# ------------------------------------------------------------------ changes requested
def test_changes_requested_then_edited_and_submitted_again(on):
    c, body = _filled()
    a = c.post("/api/banker/submit", json={"authorised": True}).json()["application"]
    ba.set_status(a["id"], "changes_requested", {"id": -7}, "Upload the 2026 policy, not 2024.")
    a = c.get("/api/banker/application").json()["application"]
    assert a["status"] == "changes_requested" and a["reason"] == "Upload the 2026 policy, not 2024." and a["editable"]
    assert c.get("/api/auth/me").json()["features"] == ["application_status"]
    r = c.put("/api/banker/contacts", json={**body, "personal_email": _email(), "password": ""})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "email_locked"    # the sign-in stays
    a = c.put("/api/banker/contacts", json={**body, "mobile": _mobile(), "password": ""}).json()["application"]
    assert not a["mobile_verified"] and a["email_verified"]                         # a new mobile needs its code
    assert c.post("/api/banker/submit", json={"authorised": True}).status_code == 422
    _verify(c, "sms")
    c.post("/api/banker/file", files={"file": ("policy-2026.pdf", PDF)})
    a = c.post("/api/banker/submit", json={"authorised": True}).json()["application"]
    assert a["status"] == "pending" and a["reason"] is None and a["file_name"] == "policy-2026.pdf"
    moves = [(h["from_status"], h["to_status"]) for h in ba.history(a["id"])]
    assert moves == [("draft", "pending"), ("pending", "changes_requested"), ("changes_requested", "pending")]


# ------------------------------------------------------------------ Google
def _google(monkeypatch, on, email, sub=None):
    from app.services import google_auth
    monkeypatch.setattr(on, "google_client_id", "test-client")
    ident = google_auth.GoogleIdentity(sub=sub or uuid.uuid4().hex, email=email, name="Bina Google")
    monkeypatch.setattr(google_auth, "verify", lambda credential: ident)
    return ident


def test_google_skips_the_email_code_and_the_password(on, monkeypatch):
    email = _email("g")
    ident = _google(monkeypatch, on, email)
    c = TestClient(app)
    assert c.get("/api/banker/config").json()["google_client_id"] == "test-client"
    a = c.post("/api/banker/start", json={"credential": "x" * 40}).json()["application"]
    assert a["google"] and a["personal_email"] == email and a["full_name"] == "Bina Google" and a["email_verified"]
    a = c.put("/api/banker/contacts", json=_contacts(personal_email=email, password="")).json()["application"]
    assert a["email_verified"] and not a["mobile_verified"] and not a["has_password"]
    _verify(c, "sms")
    c.put("/api/banker/professional", json=PRO)
    c.put("/api/banker/products", json={"products": ["Personal Loan"]})
    c.post("/api/banker/file", files={"file": ("p.pdf", PDF)})
    assert c.post("/api/banker/submit", json={"authorised": True}).status_code == 200
    u = c.get("/api/auth/me").json()["user"]
    assert u["google"] and not u["has_password"] and u["account_type"] == "banker"
    assert accounts.google_login(ident.sub, email, "x", allow_new=False)[0]["id"] == u["id"]   # Google signs in


def test_google_with_another_personal_email_still_needs_that_code(on, monkeypatch):
    _google(monkeypatch, on, _email("g"))
    c = TestClient(app)
    c.post("/api/banker/start", json={"credential": "x" * 40})
    a = c.put("/api/banker/contacts", json=_contacts(password="")).json()["application"]
    assert not a["email_verified"]


def test_google_account_already_here_is_sent_to_sign_in(on, monkeypatch):
    email = _email("g")
    accounts.register(email, "Existing", "correct-horse", "partner")
    _google(monkeypatch, on, email)
    r = TestClient(app).post("/api/banker/start", json={"credential": "x" * 40})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "already_registered"


def test_old_database_gets_the_new_columns(tmp_path, monkeypatch):
    import sqlite3
    from contextlib import contextmanager
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as c:
        c.executescript(ba.SCHEMA)                       # the stage 1 table: no sign-in columns yet
        c.execute("INSERT INTO ba_applications(id, created, updated) VALUES ('old', 'x', 'x')")

    @contextmanager
    def conn():
        c = sqlite3.connect(path)
        c.row_factory = sqlite3.Row
        try:
            yield c
            c.commit()
        finally:
            c.close()
    monkeypatch.setattr(ba, "read", conn)
    ba.init_db()
    ba.init_db()
    with sqlite3.connect(path) as c:
        cols = {r[1] for r in c.execute("PRAGMA table_info(ba_applications)")}
        rows = c.execute("SELECT id, status FROM ba_applications").fetchall()
    assert {"pw_hash", "google_sub", "google_email"} <= cols and rows == [("old", "draft")]
