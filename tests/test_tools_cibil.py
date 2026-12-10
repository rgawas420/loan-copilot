"""Tools > CIBIL Check (PARTNER_TOOLS_PROMPT.md Stage 5; decisions in TOOLS_AUDIT.md section 7): consent and OTP
before anything, a verified payment before the pull, the pull once, refunds with credit notes on no record / failure,
24-hour reuse without a second charge, masking and encryption at rest, who may open what, retention and deletion,
and the mock refused in production. Mock bureau and mock payments only: no network."""
import base64
import json
import os
import uuid
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.core import ratelimit
from app.core.config import get_settings
from app.main import app
from app.services import accounts, billing, cibil_check, credit_bureau, payments
from app.services.db import iso, now, read, transaction

GOOD = {"name": "Ravi Kumar Sharma", "dob": "1988-04-12", "mobile": "9876543210", "gender": "M", "pin": "411001"}


@pytest.fixture
def on(monkeypatch):
    s = get_settings()
    for k, v in {"tools_page": "on", "tool_cibil": "on", "cibil_provider": "mock", "payment_provider": "mock",
                 "app_env": "development", "cibil_price_minor": 10000, "cibil_retention_days": 30,
                 "byok_encryption_key": base64.urlsafe_b64encode(os.urandom(32)).decode()}.items():
        monkeypatch.setattr(s, k, v)
    ratelimit._hits.clear()
    yield s
    ratelimit._hits.clear()


def _client(kind="partner", role=None):
    c = TestClient(app)
    r = c.post("/api/auth/register", json={"email": f"cibil-{uuid.uuid4().hex[:8]}@example.com", "name": "C",
                                           "password": "correct-horse", "account_type": kind})
    assert r.status_code == 200, r.text
    user = r.json()["user"]
    if role:
        accounts.update_user(user["id"], -1, role=role)
    return c, user


def _pan(prefix="ABCDE"):
    return prefix + str(uuid.uuid4().int % 10000).zfill(4) + "F"


def _start(c, pan, **extra):
    r = c.post("/api/tools/cibil", json={**GOOD, "pan": pan, **extra})
    assert r.status_code == 200, r.text
    return r.json()


def _to_payment(c, pan):
    pid = _start(c, pan)["id"]
    r = c.post(f"/api/tools/cibil/{pid}/consent", json={"agree": True})
    assert r.status_code == 200, r.text
    r = c.post(f"/api/tools/cibil/{pid}/otp", json={"code": r.json()["dev_code"]})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "payment" and r.json()["checkout"]["provider"] == "mock"
    return pid


def _paid(c, pan):
    pid = _to_payment(c, pan)
    r = c.post(f"/api/tools/cibil/{pid}/pay/mock", json={"outcome": "success"})
    assert r.status_code == 200, r.text
    return pid, r.json()


def _raw(pid):
    with read() as c:
        return dict(c.execute("SELECT * FROM cc_pulls WHERE id=?", (pid,)).fetchone())


def _payments(user_id):
    with read() as c:
        return [dict(r) for r in c.execute("SELECT * FROM payments WHERE user_id=? AND kind='cibil_check'", (user_id,))]


def _invoices(payment_id):
    with read() as c:
        return [dict(r) for r in c.execute("SELECT * FROM invoices WHERE payment_id=? ORDER BY id", (payment_id,))]


# ------------------------------------------------------------------ switch and price
def test_off_hides_everything(monkeypatch, on):
    c, _ = _client()
    monkeypatch.setattr(on, "tool_cibil", "off")
    assert c.get("/api/tools/cibil").status_code == 404
    assert c.post("/api/tools/cibil", json={**GOOD, "pan": _pan()}).status_code == 404
    assert not any(t["id"] == "cibil" for t in c.get("/api/tools").json()["tools"])


def test_admin_mode_is_admins_only(monkeypatch, on):
    monkeypatch.setattr(on, "tool_cibil", "admin")
    partner, _ = _client()
    admin, _ = _client(role="admin")
    assert partner.get("/api/tools/cibil").status_code == 404
    tools = admin.get("/api/tools").json()["tools"]
    assert [t["preview"] for t in tools if t["id"] == "cibil"] == [True]


def test_price_is_100_plus_gst(on):
    c, _ = _client()
    p = c.get("/api/tools/cibil").json()["price"]
    assert (p["base_minor"], p["gst_minor"], p["total_minor"]) == (10000, 1800, 11800)


def test_details_are_checked(on):
    c, _ = _client()
    r = c.post("/api/tools/cibil", json={**GOOD, "pan": "ABC123", "mobile": "12345", "dob": "2015-01-01"})
    assert r.status_code == 422
    probs = " ".join(r.json()["detail"]["problems"])
    assert "PAN" in probs and "mobile" in probs and "18 or older" in probs


def test_no_encryption_key_refuses(monkeypatch, on):
    monkeypatch.setattr(on, "byok_encryption_key", "")
    c, _ = _client()
    r = c.post("/api/tools/cibil", json={**GOOD, "pan": _pan()})
    assert r.status_code == 503 and r.json()["detail"]["code"] == "not_configured"


# ------------------------------------------------------------------ consent and OTP
def test_consent_is_needed_before_the_otp(on):
    c, _ = _client()
    pid = _start(c, _pan())["id"]
    r = c.post(f"/api/tools/cibil/{pid}/consent", json={"agree": False})
    assert r.status_code == 422 and "consent" in r.json()["detail"]["message"]
    r = c.post(f"/api/tools/cibil/{pid}/otp", json={"code": "123456"})
    assert r.status_code == 422 and "Send the OTP first" in r.json()["detail"]["message"]


def test_consent_text_and_version_are_stored(on):
    c, _ = _client()
    v = _start(c, _pan())
    assert "XXXXXX3210" in v["consent_text"] and "30 days" in v["consent_text"]
    c.post(f"/api/tools/cibil/{v['id']}/consent", json={"agree": True})
    r = _raw(v["id"])
    assert r["consent_version"] == cibil_check.CONSENT_VERSION and r["consent_at"]
    assert r["consent_ip"] is None and r["consent_verified_at"] is None       # not given until the OTP is typed in


def test_the_consent_record_keeps_the_ip_the_otp_was_typed_from(on):
    c, _ = _client()
    pid = _to_payment(c, _pan())
    r = _raw(pid)
    assert r["consent_ip"] == "testclient" and r["consent_verified_at"]       # TestClient's address
    assert r["consent_verified_at"] >= r["consent_at"]


def test_wrong_otp_counts_tries(on):
    c, _ = _client()
    pid = _start(c, _pan())["id"]
    c.post(f"/api/tools/cibil/{pid}/consent", json={"agree": True})
    for i in range(cibil_check.OTP_TRIES):
        r = c.post(f"/api/tools/cibil/{pid}/otp", json={"code": "000000" if i % 2 else "111111"})
        assert r.status_code == 200 and r.json()["otp_error"]
    r = c.post(f"/api/tools/cibil/{pid}/otp", json={"code": "000000"})
    assert r.status_code == 429 and r.json()["detail"]["code"] == "otp_tries"


def test_otp_expires(on):
    c, _ = _client()
    pid = _start(c, _pan())["id"]
    code = c.post(f"/api/tools/cibil/{pid}/consent", json={"agree": True}).json()["dev_code"]
    with transaction() as db:
        db.execute("UPDATE cc_pulls SET otp_expires=? WHERE id=?", (iso(now() - timedelta(seconds=1)), pid))
    r = c.post(f"/api/tools/cibil/{pid}/otp", json={"code": code})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "otp_expired"


def test_otp_sends_are_limited(on):
    c, _ = _client()
    pid = _start(c, _pan())["id"]
    for _ in range(cibil_check.OTP_SENDS):
        assert c.post(f"/api/tools/cibil/{pid}/consent", json={"agree": True}).status_code == 200
    r = c.post(f"/api/tools/cibil/{pid}/consent", json={"agree": True})
    assert r.status_code == 429 and r.json()["detail"]["code"] == "otp_sends"


# ------------------------------------------------------------------ payment before the pull
def test_no_pull_before_payment(on):
    c, _ = _client()
    pid = _to_payment(c, _pan())
    v = c.get(f"/api/tools/cibil/{pid}").json()
    assert v["status"] == "payment" and "summary" not in v
    assert _raw(pid)["report_enc"] is None
    assert c.get(f"/api/tools/cibil/{pid}/pdf").status_code == 404
    r = c.post(f"/api/tools/cibil/{pid}/pay/mock", json={"outcome": "fail"})       # a failed payment moves nothing
    assert r.json()["status"] == "payment" and r.json()["payment_error"]
    r = c.post(f"/api/tools/cibil/{pid}/pay/verify", json={"razorpay_payment_id": "pay_fake"})
    assert r.status_code == 503 and _raw(pid)["status"] == "payment"                   # the mock is not verified from the browser


def test_paid_check_is_pulled_with_an_invoice(on):
    c, user = _client()
    pid, v = _paid(c, _pan())
    assert v["status"] == "done" and v["summary"]["score"] and v["summary"]["notices"]
    assert set(v["case_fields"]) == {"cibil", "overdue", "overdue_6m", "max_dpd_6m", "settled", "dpd_older",
                                     "enquiries_6m"}
    pays = _payments(user["id"])
    assert len(pays) == 1 and pays[0]["amount_minor"] == 11800 and pays[0]["status"] == "captured"
    inv = _invoices(pays[0]["id"])
    assert [(i["kind"], i["taxable_minor"], i["gst_minor"], i["description"]) for i in inv] == [
        ("invoice", 10000, 1800, cibil_check.DESCRIPTION)]
    pdf = c.get(f"/api/tools/cibil/{pid}/pdf")
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"


def test_webhook_replay_pulls_once(on, monkeypatch):
    c, user = _client()
    pid = _to_payment(c, _pan())
    calls = []
    real = credit_bureau.MockProvider.pull
    monkeypatch.setattr(credit_bureau.MockProvider, "pull", lambda self, a: calls.append(1) or real(self, a))
    mock = payments.get_provider("mock")
    order = _raw(pid)["order_id"]
    headers, body = mock.event("order.paid", order_id=order, payment_id="pay_mock_replay1", amount_minor=11800,
                               currency="INR")
    first = billing.handle_webhook("mock", headers, body)
    again = billing.handle_webhook("mock", headers, body)                              # the same delivery twice
    h2, b2 = mock.event("order.paid", order_id=order, payment_id="pay_mock_replay2", amount_minor=11800, currency="INR")
    other = billing.handle_webhook("mock", h2, b2)                                     # a second payment event
    assert first[0]["status"] == "processed" and again[0]["status"] == "duplicate"
    assert other[0]["status"] == "ignored"
    assert len(calls) == 1 and len(_payments(user["id"])) == 1 and _raw(pid)["status"] == "done"


def test_wrong_amount_is_ignored(on):
    c, _ = _client()
    pid = _to_payment(c, _pan())
    headers, body = payments.get_provider("mock").event("order.paid", order_id=_raw(pid)["order_id"],
                                                        payment_id="pay_mock_short", amount_minor=100, currency="INR")
    assert billing.handle_webhook("mock", headers, body)[0]["status"] == "ignored"
    assert _raw(pid)["status"] == "payment"


def test_bad_signature_is_refused(on):
    c, _ = _client()
    pid = _to_payment(c, _pan())
    body = json.dumps({"id": "evt_forged", "type": "order.paid", "order_id": _raw(pid)["order_id"],
                       "payment_id": "pay_forged", "amount_minor": 11800}).encode()
    with pytest.raises(payments.SignatureError):
        billing.handle_webhook("mock", {"x-mock-signature": "0" * 64}, body)
    assert _raw(pid)["status"] == "payment"


# ------------------------------------------------------------------ refunds (decision 4)
@pytest.mark.parametrize("prefix,status", [("NOHIT", "no_hit"), ("FAILS", "failed")])
def test_no_record_or_failure_is_refunded_with_a_credit_note(on, prefix, status):
    c, user = _client()
    pid, v = _paid(c, _pan(prefix))
    assert v["status"] == status and v["refund_status"] == "refunded" and "summary" not in v
    pay = _payments(user["id"])[0]
    assert pay["status"] == "refunded" and pay["refunded_minor"] == 11800
    kinds = [(i["kind"], i["total_minor"]) for i in _invoices(pay["id"])]
    assert kinds == [("invoice", 11800), ("credit_note", 11800)]


def test_refund_is_not_sent_twice(on):
    c, user = _client()
    pid, _ = _paid(c, _pan("NOHIT"))
    assert cibil_check.refund(pid) == "refunded"
    assert len([i for i in _invoices(_payments(user["id"])[0]["id"]) if i["kind"] == "credit_note"]) == 1


def test_admin_retries_a_failed_refund(on, monkeypatch):
    c, _ = _client()
    admin, _ = _client(role="admin")
    monkeypatch.setattr(payments.MockProvider, "refund", lambda self, pid, amount_minor=None: 1 / 0)
    pid, v = _paid(c, _pan("FAILS"))
    assert v["refund_status"] == "refund_failed"
    monkeypatch.undo()
    for k, val in {"tools_page": "on", "tool_cibil": "on", "payment_provider": "mock", "app_env": "development"}.items():
        monkeypatch.setattr(get_settings(), k, val)
    monkeypatch.setattr(get_settings(), "byok_encryption_key", on.byok_encryption_key)
    r = admin.post(f"/api/admin/cibil/{pid}/refund")
    assert r.status_code == 200, r.text
    assert r.json()["refund_status"] == "refunded"
    assert admin.post(f"/api/admin/cibil/{pid}/refund").status_code == 422          # nothing left to refund


# ------------------------------------------------------------------ reuse (no double charge)
def test_same_pan_within_24_hours_is_reused(on):
    c, user = _client()
    pan = _pan()
    pid, _ = _paid(c, pan)
    again = _start(c, pan, name="Ravi K Sharma")
    assert again["reused"] and again["id"] == pid and again["status"] == "done"
    assert len(_payments(user["id"])) == 1
    with transaction() as db:
        db.execute("UPDATE cc_pulls SET created=? WHERE id=?", (iso(now() - timedelta(hours=25)), pid))
    later = _start(c, pan)
    assert not later.get("reused") and later["status"] == "consent"


def test_reuse_is_per_account(on):
    a, _ = _client()
    b, _ = _client()
    pan = _pan()
    pid, _ = _paid(a, pan)
    other = _start(b, pan)
    assert not other.get("reused") and other["id"] != pid


# ------------------------------------------------------------------ privacy
def test_personal_data_is_masked_and_encrypted(on):
    c, _ = _client()
    pan = _pan()
    pid, v = _paid(c, pan)
    assert v["pan_mask"] == "XXXXXX" + pan[-4:] and v["name_mask"] == "R*** K*** S***"
    row = json.dumps(_raw(pid))
    for plain in (pan, GOOD["mobile"], "Ravi", GOOD["dob"], str(v["summary"]["score"]) + ","):
        assert plain not in row
    hist = c.get("/api/tools/cibil").json()["history"]
    assert hist[0]["id"] == pid and "summary" not in hist[0]
    assert pan not in json.dumps(hist)


def test_only_the_owner_and_admins_open_a_check(on):
    owner, _ = _client()
    other, _ = _client()
    admin, admin_user = _client(role="admin")
    pid, _ = _paid(owner, _pan())
    assert other.get(f"/api/tools/cibil/{pid}").status_code == 404
    assert other.get(f"/api/tools/cibil/{pid}/pdf").status_code == 404
    assert other.post(f"/api/tools/cibil/{pid}/consent", json={"agree": True}).status_code == 404
    assert admin.get(f"/api/tools/cibil/{pid}").status_code == 404              # the user route is the owner's only
    r = admin.get(f"/api/admin/cibil/{pid}")
    assert r.status_code == 200 and r.json()["summary"]
    with read() as db:
        logged = db.execute("SELECT 1 FROM activity WHERE user_id=? AND action='cibil_report_viewed'",
                            (admin_user["id"],)).fetchone()
    assert logged
    assert other.get("/api/admin/cibil").status_code == 403


def test_admin_list_is_masked_with_monthly_figures(on):
    c, _ = _client()
    admin, _ = _client(role="admin")
    pan = _pan()
    pid, _ = _paid(c, pan)
    data = admin.get("/api/admin/cibil").json()
    row = next(p for p in data["pulls"] if p["id"] == pid)
    assert row["pan_mask"].endswith(pan[-4:]) and pan not in json.dumps(data)
    assert data["months"][0]["done"] >= 1 and data["months"][0]["paid"] >= 118
    assert data["price"]["total_minor"] == 11800


def test_customer_always_checks_their_own_report(on, monkeypatch):
    monkeypatch.setattr(on, "account_types", "on")
    cust, _ = _client(kind="customer")
    partner, _ = _client()
    assert _start(cust, _pan(), for_self=False)["for_self"] is True
    v = _start(partner, _pan())
    assert v["for_self"] is False and "partner" in v["consent_text"]


# ------------------------------------------------------------------ retention (decision 5) and deletion
def test_reports_are_purged_after_30_days(on):
    c, user = _client()
    pid, _ = _paid(c, _pan())
    with transaction() as db:
        db.execute("UPDATE cc_pulls SET created=? WHERE id=?", (iso(now() - timedelta(days=31)), pid))
    assert cibil_check.purge() >= 1
    r = _raw(pid)
    assert r["purged_at"] and not (r["report_enc"] or r["summary_enc"] or r["applicant_enc"])
    v = c.get(f"/api/tools/cibil/{pid}").json()
    assert v["purged"] and "summary" not in v
    assert c.get(f"/api/tools/cibil/{pid}/pdf").status_code == 404
    assert len(_payments(user["id"])) == 1                                         # the accounts stay


def test_unfinished_checks_are_closed_after_a_day(on):
    c, _ = _client()
    pid = _start(c, _pan())["id"]
    with transaction() as db:
        db.execute("UPDATE cc_pulls SET created=? WHERE id=?", (iso(now() - timedelta(hours=25)), pid))
    cibil_check.purge()
    assert _raw(pid)["applicant_enc"] is None


def test_deleting_the_account_forgets_its_checks(on):
    c, user = _client()
    _, admin_user = _client(role="admin")
    pid, _ = _paid(c, _pan())
    accounts.delete_user(user["id"], admin_user["id"])
    r = _raw(pid)
    assert r["name_mask"] == "(deleted)" and r["report_enc"] is None and r["applicant_enc"] is None


# ------------------------------------------------------------------ production
def test_mock_bureau_and_test_payment_refused_in_production(on, monkeypatch):
    c, _ = _client()
    pid = _to_payment(c, _pan())
    monkeypatch.setattr(on, "app_env", "production")
    with pytest.raises(credit_bureau.BureauError):
        credit_bureau.get_provider()
    assert c.post(f"/api/tools/cibil/{pid}/pay/mock", json={"outcome": "success"}).status_code == 404


def test_no_dev_code_in_production(on, monkeypatch):
    c, _ = _client()
    pid = _start(c, _pan())["id"]

    class Bureau(credit_bureau.MockProvider):                                       # a real bureau stand-in
        pass
    monkeypatch.setattr(credit_bureau, "get_provider", lambda name=None: Bureau())
    monkeypatch.setattr(on, "app_env", "production")
    r = c.post(f"/api/tools/cibil/{pid}/consent", json={"agree": True})
    assert r.status_code == 200 and "dev_code" not in r.json()


# ------------------------------------------------------------------ the summary, by code
def test_summary_rules():
    rep = {"score": 640, "ntc": False, "report_date": "2026-12-01", "bureau": "T",
           "accounts": [{"type": "Credit Card", "lender": "X", "open": True, "limit": 100000, "balance": 70000,
                         "overdue": 5000, "dpd": [30] + [0] * 23, "settled": False, "written_off": False},
                        {"type": "Personal Loan", "lender": "Y", "open": False, "balance": 0, "overdue": 0,
                         "dpd": [0] * 10 + [60] + [0] * 13, "settled": True, "written_off": False}],
           "enquiries": [{"date": "2026-11-0%d" % d, "lender": "Z", "purpose": "PL", "amount": 1} for d in range(1, 6)]}
    s = cibil_check.summarize(rep)
    assert s["band"] == "Weak" and s["card_utilisation"] == 70 and s["max_dpd_6m"] == 30 and s["enquiries_6m"] == 5
    levels = [n["level"] for n in s["notices"]]
    assert levels.count("problem") >= 4 and "watch" in levels
    f = cibil_check.case_fields(s)
    assert f == {"cibil": "640", "overdue": "Yes", "overdue_6m": "1", "max_dpd_6m": "30", "settled": "Yes",
                 "dpd_older": "Yes", "enquiries_6m": "5"}


def test_new_to_credit(on):
    c, _ = _client()
    _, v = _paid(c, _pan("NTCXX"))
    assert v["status"] == "done" and v["summary"]["ntc"] and v["case_fields"]["cibil"] == "-1"
    assert v["summary"]["band"].startswith("New to credit")
