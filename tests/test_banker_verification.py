"""Banking Partner, stage 2 (BANKING_PARTNER_PROMPT.md): verification codes for the mobile and the personal email,
the notify service (mock and SMTP), and the application's contact details (screen 3)."""
import logging
import smtplib
import uuid
from datetime import timedelta

import pytest

import app.main  # noqa: F401  (creates every table, as the server does at start-up)
from app.core.config import get_settings
from app.services import banker_applications as ba
from app.services import notify, verification
from app.services.db import now, read


def _mobile():
    return f"9{uuid.uuid4().int % 10**9:09d}"


def _email(tag="v"):
    return f"{tag}-{uuid.uuid4().hex[:8]}@example.com"


def _ip():
    return f"10.{uuid.uuid4().int % 250}.{uuid.uuid4().int % 250}.{uuid.uuid4().int % 250}"


@pytest.fixture(autouse=True)
def mock_senders(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "app_env", "development")
    monkeypatch.setattr(s, "notify_sms_provider", "mock")
    monkeypatch.setattr(s, "notify_email_provider", "mock")
    notify.clear_outbox()
    return s


def _draft(mobile=None, email=None):
    app_id, _ = ba.new_draft()
    ba.set_contacts(app_id, "Bina Banker", mobile or _mobile(), email or _email(), password="correct-horse")
    return app_id


def _later(monkeypatch, seconds):
    t = now() + timedelta(seconds=seconds)
    monkeypatch.setattr(verification, "now", lambda: t)


# ------------------------------------------------------------------ codes
def test_a_code_is_six_digits_stored_only_as_a_hash():
    m = _mobile()
    out = verification.send("sms", m, "t", "ref1", _ip())
    code = out["dev_code"]
    assert len(code) == 6 and code.isdigit() and out["expires_in"] == 600 and out["sends_left"] == 2
    assert notify.outbox()[-1]["to"] == m and code in notify.outbox()[-1]["text"]
    with read() as c:
        r = c.execute("SELECT * FROM vc_codes ORDER BY id DESC LIMIT 1").fetchone()
    row = " ".join(str(v) for v in dict(r).values())
    assert code not in row and m not in row                  # neither the code nor the mobile is stored
    assert verification.check("sms", m, "t", "ref1", code) is True
    with pytest.raises(verification.VerificationError, match="Send a code first"):
        verification.check("sms", m, "t", "ref1", code)          # used once


def test_a_code_works_only_for_its_contact_purpose_and_reference():
    m = _mobile()
    code = verification.send("sms", m, "t", "ref1")["dev_code"]
    for args in (("sms", _mobile(), "t", "ref1"), ("sms", m, "other", "ref1"), ("sms", m, "t", "ref2"),
                 ("email", m, "t", "ref1")):
        with pytest.raises(verification.VerificationError, match="Send a code first"):
            verification.check(*args, code)
    assert verification.check("sms", m, "t", "ref1", code)


def test_five_wrong_codes_then_a_new_code_is_needed():
    e = _email()
    code = verification.send("email", e, "t", "r")["dev_code"]
    wrong = "000000" if code != "000000" else "111111"
    for left in (4, 3, 2, 1):
        with pytest.raises(verification.VerificationError, match=f"{left} tries left"):
            verification.check("email", e, "t", "r", wrong)
    with pytest.raises(verification.VerificationError, match="Send a new one"):
        verification.check("email", e, "t", "r", wrong)
    with pytest.raises(verification.VerificationError) as err:
        verification.check("email", e, "t", "r", code)           # even the right code: too many tries
    assert err.value.code == "too_many_tries" and err.value.status == 429
    code2 = verification.send("email", e, "t", "r")["dev_code"]
    assert verification.check("email", e, "t", "r", code2)


def test_junk_input_counts_as_a_wrong_try():
    e = _email()
    verification.send("email", e, "t", "r")
    for junk in ("", "12345", "abcdef", "1234567", " 12 34 "):
        with pytest.raises(verification.VerificationError) as err:
            verification.check("email", e, "t", "r", junk)
        assert err.value.code in ("wrong_code", "too_many_tries")


def test_a_code_expires_after_ten_minutes(monkeypatch):
    m = _mobile()
    code = verification.send("sms", m, "t", "r")["dev_code"]
    _later(monkeypatch, 601)
    with pytest.raises(verification.VerificationError) as err:
        verification.check("sms", m, "t", "r", code)
    assert err.value.code == "expired"


def test_a_new_code_replaces_the_earlier_one():
    m = _mobile()
    first = verification.send("sms", m, "t", "r")["dev_code"]
    second = verification.send("sms", m, "t", "r")["dev_code"]
    if first != second:
        with pytest.raises(verification.VerificationError):
            verification.check("sms", m, "t", "r", first)
    assert verification.check("sms", m, "t", "r", second)


def test_three_sends_per_contact_per_hour(monkeypatch):
    m = _mobile()
    left = [verification.send("sms", m, "t", f"r{i}", _ip())["sends_left"] for i in range(3)]
    assert left == [2, 1, 0]
    with pytest.raises(verification.VerificationError) as err:
        verification.send("sms", m, "t", "another-application", _ip())   # per contact, whatever the reference
    assert err.value.status == 429 and err.value.code == "too_many_sends"
    assert len([x for x in notify.outbox() if x["to"] == m]) == 3       # the refused one was not sent
    _later(monkeypatch, 3601)
    assert verification.send("sms", m, "t", "r", _ip())["sent"]


def test_sends_per_network_are_limited():
    ip = _ip()
    for _ in range(verification.IP_SENDS_PER_HOUR):
        verification.send("email", _email(), "t", "r", ip)
    with pytest.raises(verification.VerificationError, match="this network"):
        verification.send("email", _email(), "t", "r", ip)
    assert verification.send("email", _email(), "t", "r", _ip())["sent"]   # another network is not held up


def test_no_dev_code_unless_the_test_sender_outside_production(monkeypatch, mock_senders):
    sent = {}
    monkeypatch.setattr(mock_senders, "notify_email_provider", "smtp")
    monkeypatch.setattr(notify, "_smtp", lambda to, subject, body, template: sent.update(body=body) or {"provider": "smtp"})
    out = verification.send("email", _email(), "t", "r")
    assert "dev_code" not in out and "code" not in out and sent["body"]


def test_old_codes_are_swept(monkeypatch):
    verification.send("sms", _mobile(), "t", "r")
    _later(monkeypatch, 3 * 86400)
    assert verification.sweep() >= 1


# ------------------------------------------------------------------ notify
def test_the_mock_is_refused_in_production(mock_senders, monkeypatch):
    monkeypatch.setattr(mock_senders, "app_env", "production")
    assert notify.ready() == {"sms": False, "email": False, "test_mode": False}
    for fn, to in ((notify.send_sms, _mobile()), (notify.send_email, _email())):
        with pytest.raises(notify.NotifyError, match="not set up"):
            fn(to, "verify_code", {"code": "123456", "minutes": 10})
    with pytest.raises(notify.NotifyError):
        verification.send("sms", _mobile(), "t", "r")
    assert notify.outbox() == []


def test_sms_has_no_real_gateway_yet(mock_senders, monkeypatch):
    monkeypatch.setattr(mock_senders, "notify_sms_provider", "msg91")
    with pytest.raises(notify.NotifyError, match="SMS sending is not set up"):
        notify.send_sms(_mobile(), "verify_code", {"code": "123456", "minutes": 10})
    assert notify.ready()["sms"] is False


def test_messages_come_only_from_templates():
    with pytest.raises(notify.NotifyError, match="Unknown message template"):
        notify.send_email(_email(), "anything you like", {})
    t = notify.TEMPLATES["verify_code"]
    assert t["version"] == 1 and "{code}" in t["sms"] and "{minutes}" in t["sms"]


class _FakeSMTP:
    sent, calls = [], []
    fail = None

    def __init__(self, host, port, timeout=None, context=None):
        self.calls.append(("connect", host, port))

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def starttls(self, context=None):
        self.calls.append(("starttls",))

    def login(self, user, password):
        self.calls.append(("login", user))

    def send_message(self, msg):
        if self.fail:
            raise self.fail
        self.sent.append(msg)


@pytest.fixture
def smtp(mock_senders, monkeypatch):
    _FakeSMTP.sent, _FakeSMTP.calls, _FakeSMTP.fail = [], [], None
    monkeypatch.setattr(smtplib, "SMTP", _FakeSMTP)
    monkeypatch.setattr(smtplib, "SMTP_SSL", _FakeSMTP)
    for k, v in (("notify_email_provider", "smtp"), ("smtp_host", "smtp.example.com"), ("smtp_port", 587),
                 ("smtp_security", "starttls"), ("smtp_user", "mailer"), ("smtp_password", "pw"),
                 ("smtp_from", "9paisa <no-reply@9paisa.com>")):
        monkeypatch.setattr(mock_senders, k, v)
    return mock_senders


def test_email_through_smtp(smtp):
    to = _email()
    assert notify.ready()["email"] is True
    assert notify.send_email(to, "verify_code", {"code": "482913", "minutes": 10}) == {"provider": "smtp"}
    msg = _FakeSMTP.sent[-1]
    assert msg["To"] == to and msg["Subject"] == "Your 9paisa verification code" and "482913" in msg.get_content()
    assert [c[0] for c in _FakeSMTP.calls] == ["connect", "starttls", "login"]
    assert notify.outbox() == []                                   # nothing kept in memory


def test_smtp_failure_is_a_plain_message(smtp):
    _FakeSMTP.fail = smtplib.SMTPRecipientsRefused({})
    with pytest.raises(notify.NotifyError, match="could not be sent"):
        notify.send_email(_email(), "verify_code", {"code": "482913", "minutes": 10})


def test_smtp_not_configured_is_not_ready(smtp, monkeypatch):
    monkeypatch.setattr(smtp, "smtp_host", "")
    assert notify.ready()["email"] is False
    with pytest.raises(notify.NotifyError, match="not set up"):
        notify.send_email(_email(), "verify_code", {"code": "1", "minutes": 10})


def test_no_code_or_contact_in_the_logs(caplog, smtp):
    caplog.set_level(logging.DEBUG)
    m, e = _mobile(), _email()
    _FakeSMTP.fail = OSError("connection refused for " + e)
    with pytest.raises(notify.NotifyError):
        verification.send("email", e, "t", "r")
    _FakeSMTP.fail = None
    smtp.notify_email_provider = "mock"
    codes = [verification.send("sms", m, "t", "r")["dev_code"], verification.send("email", e, "t", "r")["dev_code"]]
    text = caplog.text
    assert "notify: sms verify_code" in text
    for secret in (*codes, m, e):
        assert secret not in text


# ------------------------------------------------------------------ the application's contacts
def test_contacts_are_checked_and_saved():
    app_id, _ = ba.new_draft()
    for args, msg in ((("B", _mobile(), _email()), "full name"), (("Bina", "12345", _email()), "mobile"),
                      (("Bina", "5876543210", _email()), "mobile"), (("Bina", _mobile(), "bina@"), "personal email"),
                      (("Bina", _mobile(), _email(), "work@nowhere"), "official email")):
        with pytest.raises(ba.ApplicationError, match=msg):
            ba.set_contacts(app_id, *args)
    m = _mobile()
    with pytest.raises(ba.ApplicationError, match="Set a password"):
        ba.set_contacts(app_id, "Bina Banker", m, _email())
    with pytest.raises(ba.ApplicationError, match="8 characters"):
        ba.set_contacts(app_id, "Bina Banker", m, _email(), password="short")
    v = ba.set_contacts(app_id, "  Bina   Banker ", "+91 " + m, " Bina.K@Example.COM ", "bina@hdfcbank.com",
                        password="correct-horse")
    assert v["full_name"] == "Bina Banker" and v["mobile"] == m and v["personal_email"] == "bina.k@example.com"
    assert v["work_email"] == "bina@hdfcbank.com" and not v["mobile_verified"] and not v["email_verified"]


def test_both_contacts_are_verified_with_their_own_code():
    app_id = _draft()
    sms = ba.send_contact_code(app_id, "sms", _ip())["dev_code"]
    mail = ba.send_contact_code(app_id, "email", _ip())["dev_code"]
    if sms != mail:
        with pytest.raises(ba.ApplicationError):
            ba.verify_contact(app_id, "sms", mail)
    v = ba.verify_contact(app_id, "sms", sms)
    assert v["mobile_verified"] and not v["email_verified"]
    v = ba.verify_contact(app_id, "email", mail)
    assert v["mobile_verified"] and v["email_verified"]
    with read() as c:
        assert ba.contacts_verified(c.execute("SELECT * FROM ba_applications WHERE id=?", (app_id,)).fetchone())
    assert ba.send_contact_code(app_id, "sms") == {"sent": False, "verified": True}   # nothing more to send
    work = [x for x in notify.outbox() if x["to"].endswith("hdfcbank.com")]
    assert work == []                                              # the work email is never sent to


def test_editing_a_verified_contact_needs_a_new_code():
    m, e = _mobile(), _email()
    app_id = _draft(m, e)
    ba.verify_contact(app_id, "sms", ba.send_contact_code(app_id, "sms")["dev_code"])
    ba.verify_contact(app_id, "email", ba.send_contact_code(app_id, "email")["dev_code"])
    v = ba.set_contacts(app_id, "Bina B", m, e, "bina@hdfcbank.com")     # same contacts: still verified
    assert v["mobile_verified"] and v["email_verified"]
    v = ba.set_contacts(app_id, "Bina B", _mobile(), e)
    assert not v["mobile_verified"] and v["email_verified"]
    v = ba.set_contacts(app_id, "Bina B", m, _email())
    assert not v["mobile_verified"] and not v["email_verified"]       # back to the first mobile: verify again


def test_a_code_for_an_old_contact_does_not_verify_the_new_one():
    app_id = _draft()
    code = ba.send_contact_code(app_id, "sms")["dev_code"]
    ba.set_contacts(app_id, "Bina", _mobile(), _email())
    with pytest.raises(ba.ApplicationError, match="Send a code first"):
        ba.verify_contact(app_id, "sms", code)


def test_a_code_for_one_application_does_not_verify_another():
    m = _mobile()
    a1 = _draft(mobile=m)
    a2 = _draft(mobile=m)                                       # drafts do not hold a contact
    code = ba.send_contact_code(a1, "sms")["dev_code"]
    with pytest.raises(ba.ApplicationError, match="Send a code first"):
        ba.verify_contact(a2, "sms", code)


def test_contacts_already_registered_are_refused():
    from app.services import accounts
    from app.services.db import transaction
    m, e = _mobile(), _email()
    live = _draft(m, e)
    with transaction() as c:
        c.execute("UPDATE ba_applications SET status='pending' WHERE id=?", (live,))
    app_id, _ = ba.new_draft()
    with pytest.raises(ba.ApplicationError, match="mobile number is already registered") as err:
        ba.set_contacts(app_id, "Bina", m, _email())
    assert err.value.status == 409
    with pytest.raises(ba.ApplicationError, match="email is already registered"):
        ba.set_contacts(app_id, "Bina", _mobile(), e.upper())
    existing = _email("acct")
    accounts.register(existing, "Someone", "correct-horse")
    with pytest.raises(ba.ApplicationError, match="email is already registered"):
        ba.set_contacts(app_id, "Bina", _mobile(), existing)


def test_contacts_cannot_change_after_submitting():
    from app.services.db import transaction
    app_id = _draft()
    with transaction() as c:
        c.execute("UPDATE ba_applications SET status='pending' WHERE id=?", (app_id,))
    for call in (lambda: ba.set_contacts(app_id, "Bina", _mobile(), _email()),
                 lambda: ba.send_contact_code(app_id, "sms"), lambda: ba.verify_contact(app_id, "sms", "123456")):
        with pytest.raises(ba.ApplicationError) as err:
            call()
        assert err.value.code == "not_editable"


def test_limits_and_send_failures_reach_the_screen_as_application_errors(mock_senders, monkeypatch):
    app_id = _draft()
    for _ in range(3):
        ba.send_contact_code(app_id, "email")
    with pytest.raises(ba.ApplicationError) as err:
        ba.send_contact_code(app_id, "email")
    assert err.value.status == 429
    monkeypatch.setattr(mock_senders, "app_env", "production")
    with pytest.raises(ba.ApplicationError) as err:
        ba.send_contact_code(app_id, "sms")
    assert err.value.status == 503 and "not set up" in str(err.value)
    with pytest.raises(ba.ApplicationError, match="Enter your contact details"):
        ba.send_contact_code(ba.new_draft()[0], "sms")
