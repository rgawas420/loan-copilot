"""OTP sign-up and sign-in (OTP_AUTH.md; app/services/otp_auth.py, app/api/otp.py). Codes go through the test
sender (notify "mock"), which hands the code back as dev_code outside production. MSG91 is tested against a stand-in
for its HTTP API: no SMS is sent."""
import uuid

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app
from app.services import accounts, notify, otp_auth, verification
from app.services.db import transaction
from tests.test_google_auth import google  # noqa: F401  (the stand-in for Google's token check)

PASSWORD = "correct-horse"


def _email(tag="otp"):
    return f"{tag}-{uuid.uuid4().hex[:8]}@example.com"


def _mobile():
    return f"9{uuid.uuid4().int % 10**9:09d}"


@pytest.fixture(autouse=True)
def otp_on(monkeypatch):
    monkeypatch.setattr(get_settings(), "otp_auth", "on")
    monkeypatch.setattr(verification, "IP_SENDS_PER_HOUR", 10_000)     # every test client is one "network"
    accounts.register(_email("first"), "First", PASSWORD)                 # never the first-account admin


def _code(c, channel, target, purpose="signup"):
    r = c.post("/api/auth/otp/send", json={"channel": channel, "target": target, "purpose": purpose})
    assert r.status_code == 200, r.text
    return r.json()["dev_code"]


def _proof(c, channel, target):
    r = c.post("/api/auth/otp/verify", json={"channel": channel, "target": target, "code": _code(c, channel, target)})
    assert r.status_code == 200, r.text
    return r.json()["token"]


def _register(c, email, mobile, **more):
    return c.post("/api/auth/register", json={"email": email, "name": "Ravi Kumar", "password": PASSWORD,
                                              "mobile": mobile, **more})


# ------------------------------------------------------------------ switch
def test_everything_is_closed_while_the_switch_is_off(monkeypatch):
    monkeypatch.setattr(get_settings(), "otp_auth", "off")
    c = TestClient(app)
    assert c.get("/api/auth/config").json()["otp_auth"] is False
    for path in ("send", "verify", "login"):
        assert c.post(f"/api/auth/otp/{path}", json={}).status_code == 404
    assert _register(c, _email(), _mobile()).status_code == 200           # sign-up as before, no codes


def test_config_tells_the_screen():
    assert TestClient(app).get("/api/auth/config").json()["otp_auth"] is True


# ------------------------------------------------------------------ sign-up
@pytest.mark.no_auto_mobile
def test_sign_up_with_both_proofs_makes_a_verified_account():
    c = TestClient(app)
    email, mobile = _email(), _mobile()
    r = _register(c, email, "+91 " + mobile, email_token=_proof(c, "email", email.upper()),
                  mobile_token=_proof(c, "sms", mobile))
    assert r.status_code == 200, r.text
    u = r.json()["user"]
    assert u["email"] == email and u["mobile"] == mobile and u["email_verified"] and u["mobile_verified"]
    assert c.get("/api/auth/me").status_code == 200


@pytest.mark.no_auto_mobile
def test_sign_up_without_proofs_is_refused_and_an_old_app_is_told_to_update():
    c = TestClient(app)
    r = _register(c, _email(), _mobile())
    assert r.status_code == 422 and r.json()["detail"]["code"] == "email_not_verified"
    assert "Update it to the latest version" in r.json()["detail"]["message"]
    email = _email()
    r = _register(c, email, _mobile(), email_token=_proof(c, "email", email))
    assert r.status_code == 422 and r.json()["detail"]["code"] == "mobile_not_verified"


@pytest.mark.no_auto_mobile
def test_a_proof_is_for_its_own_contact_and_works_once():
    c = TestClient(app)
    email, mobile = _email(), _mobile()
    et, mt = _proof(c, "email", email), _proof(c, "sms", mobile)
    other = _register(c, email, _mobile(), email_token=et, mobile_token=mt)      # the mobile proof is for another number
    assert other.status_code == 422 and other.json()["detail"]["code"] == "mobile_not_verified"
    swapped = _register(c, email, mobile, email_token=mt, mobile_token=et)       # proofs swapped between channels
    assert swapped.status_code == 422
    assert _register(c, email, mobile, email_token=et, mobile_token=mt).status_code == 200
    again = _register(TestClient(app), _email(), mobile, email_token=et, mobile_token=mt)
    assert again.status_code == 422                                              # spent


@pytest.mark.no_auto_mobile
def test_an_expired_proof_is_refused():
    c = TestClient(app)
    email, mobile = _email(), _mobile()
    et, mt = _proof(c, "email", email), _proof(c, "sms", mobile)
    with transaction() as db:
        db.execute("UPDATE otp_proofs SET expires='2020-01-01T00:00:00+00:00'")
    assert _register(c, email, mobile, email_token=et, mobile_token=mt).status_code == 422


def test_a_code_is_not_sent_for_a_contact_that_already_has_an_account():
    c = TestClient(app)
    u = accounts.register(_email(), "Taken", PASSWORD, mobile=_mobile())
    for channel, target in (("email", u["email"]), ("sms", u["mobile"])):
        r = c.post("/api/auth/otp/send", json={"channel": channel, "target": target, "purpose": "signup"})
        assert r.status_code == 409 and "Log in instead" in r.json()["detail"]["message"]


def test_wrong_codes_count_down_then_stop():
    c = TestClient(app)
    mobile = _mobile()
    good = _code(c, "sms", mobile)
    bad = "000000" if good != "000000" else "111111"
    for left in (4, 3, 2, 1):
        r = c.post("/api/auth/otp/verify", json={"channel": "sms", "target": mobile, "code": bad})
        assert r.status_code == 422 and f"{left} tries left" in r.json()["detail"]["message"]
    assert c.post("/api/auth/otp/verify", json={"channel": "sms", "target": mobile, "code": bad}).status_code == 422
    r = c.post("/api/auth/otp/verify", json={"channel": "sms", "target": mobile, "code": good})
    assert r.status_code == 429                                                   # five wrong: a new code is needed


def test_a_bad_contact_is_refused_before_anything_is_sent():
    notify.clear_outbox()
    c = TestClient(app)
    assert c.post("/api/auth/otp/send", json={"channel": "sms", "target": "12345", "purpose": "signup"}).status_code == 422
    assert c.post("/api/auth/otp/send", json={"channel": "email", "target": "not-an-email", "purpose": "signup"}).status_code == 422
    assert notify.outbox() == []


def test_the_code_never_reaches_the_logs(caplog):
    c = TestClient(app)
    mobile = _mobile()
    code = _code(c, "sms", mobile)
    assert code not in caplog.text and mobile not in caplog.text


# ------------------------------------------------------------------ sign-in
def test_sign_in_with_a_code_to_the_email_or_the_mobile():
    u = accounts.register(_email(), "Ravi", PASSWORD, mobile=_mobile())
    for channel, target in (("email", u["email"]), ("sms", "+91" + u["mobile"])):
        c = TestClient(app)
        code = _code(c, channel, target, "login")
        r = c.post("/api/auth/otp/login", json={"channel": channel, "target": target, "code": code})
        assert r.status_code == 200, r.text
        assert c.get("/api/auth/me").json()["user"]["id"] == u["id"]
    got = accounts.get_user(u["id"])
    assert got["email_verified"] and got["mobile_verified"]


def test_a_sign_up_code_cannot_sign_in_and_a_sign_in_code_cannot_sign_up():
    u = accounts.register(_email(), "Ravi", PASSWORD, mobile=_mobile())
    c = TestClient(app)
    code = _code(c, "sms", u["mobile"], "login")
    r = c.post("/api/auth/otp/verify", json={"channel": "sms", "target": u["mobile"], "code": code})
    assert r.status_code == 422                                                   # a login code is not a sign-up proof


def test_sign_in_refuses_unknown_and_deactivated_accounts():
    c = TestClient(app)
    r = c.post("/api/auth/otp/send", json={"channel": "sms", "target": _mobile(), "purpose": "login"})
    assert r.status_code == 404 and "Sign up first" in r.json()["detail"]["message"]
    u = accounts.register(_email(), "Off", PASSWORD, mobile=_mobile())
    code = _code(c, "sms", u["mobile"], "login")
    accounts.update_user(u["id"], -1, active=False)                               # deactivated after the code was sent
    r = c.post("/api/auth/otp/login", json={"channel": "sms", "target": u["mobile"], "code": code})
    assert r.status_code == 403 and "Contact the 9paisa team" in r.json()["detail"]["message"]
    r = c.post("/api/auth/otp/send", json={"channel": "sms", "target": u["mobile"], "purpose": "login"})
    assert r.status_code == 403


def test_three_codes_an_hour_per_contact():
    c = TestClient(app)
    mobile = _mobile()
    for _ in range(verification.SENDS_PER_HOUR):
        _code(c, "sms", mobile)
    r = c.post("/api/auth/otp/send", json={"channel": "sms", "target": mobile, "purpose": "signup"})
    assert r.status_code == 429


# ------------------------------------------------------------------ Google
@pytest.mark.no_auto_mobile
def test_a_new_google_account_proves_its_mobile_but_not_its_email(google):  # noqa: F811
    c = TestClient(app)
    email, mobile = _email("g"), _mobile()
    tok = google(email)
    r = c.post("/api/auth/google", json={"credential": tok, "mobile": mobile})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "mobile_not_verified"
    r = c.post("/api/auth/google", json={"credential": tok, "mobile": mobile, "mobile_token": _proof(c, "sms", mobile)})
    assert r.status_code == 200, r.text
    u = r.json()["user"]
    assert u["mobile_verified"] and u["email_verified"]                           # Google proved the email
    again = TestClient(app).post("/api/auth/google", json={"credential": tok})   # an existing account just signs in
    assert again.status_code == 200 and again.json()["created"] is False


# ------------------------------------------------------------------ MSG91
@pytest.fixture
def msg91(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "notify_sms_provider", "msg91")
    monkeypatch.setattr(s, "sms_api_key", "test-authkey")
    monkeypatch.setattr(s, "sms_otp_template_id", "flow-123")
    calls = []

    def post(url, json=None, headers=None, timeout=None):
        calls.append({"url": url, "json": json, "headers": headers})
        return httpx.Response(200, json={"type": "success", "message": "ok"})
    monkeypatch.setattr(httpx, "post", post)
    return calls


def test_msg91_sends_only_the_values_of_the_registered_template(msg91):
    out = notify.send_sms("9876543210", "verify_code", {"code": "123456", "minutes": 10})
    assert out == {"provider": "msg91"} and notify.ready()["sms"] is True
    call = msg91[0]
    assert call["url"] == notify.MSG91_FLOW_URL and call["headers"]["authkey"] == "test-authkey"
    assert call["json"]["template_id"] == "flow-123"
    assert call["json"]["recipients"] == [{"mobiles": "919876543210", "otp": "123456", "minutes": "10"}]
    with pytest.raises(notify.NotifyError):                                       # no DLT template for other texts
        notify.send_sms("9876543210", "banker_approved", {"name": "A"})


def test_a_send_through_msg91_gives_no_test_code(msg91):
    r = TestClient(app).post("/api/auth/otp/send", json={"channel": "sms", "target": _mobile(), "purpose": "signup"})
    assert r.status_code == 200 and "dev_code" not in r.json() and len(msg91) == 1


def test_msg91_refusing_is_a_clear_error(msg91, monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda *a, **k: httpx.Response(401, json={"type": "error", "message": "bad key"}))
    r = TestClient(app).post("/api/auth/otp/send", json={"channel": "sms", "target": _mobile(), "purpose": "signup"})
    assert r.status_code == 503 and "could not be sent" in r.json()["detail"]["message"]
    monkeypatch.setattr(httpx, "post", lambda *a, **k: (_ for _ in ()).throw(httpx.ConnectError("down")))
    with pytest.raises(notify.NotifyError):
        notify.send_sms("9876543210", "verify_code", {"code": "1", "minutes": 10})


def test_msg91_without_its_keys_is_not_ready(msg91, monkeypatch):
    monkeypatch.setattr(get_settings(), "sms_api_key", "")
    assert notify.ready()["sms"] is False
    with pytest.raises(notify.NotifyError):
        notify.send_sms("9876543210", "verify_code", {"code": "1", "minutes": 10})
