"""Integration: one user can never read or change another user's records, through any route that takes an id.

The owner creates one of each private record through the real API (a chat, an attachment, a Document Chat session and
file, a support conversation and its attachment, a saved case). An intruder then calls every user route with an id in
its path, found from the app itself, with the owner's ids. Each call must be refused (403 or 404), and afterwards the
owner's records must be exactly as they were. A new route with an id fails test_every_id_route_is_checked until it is
added to PARAMS or SKIP below."""
import io
import uuid

import pytest
from fastapi.testclient import TestClient

from app.main import app
from tests.test_doc_chat_answer import isolated  # noqa: F401  (autouse: Document Chat on temp files, no models)
from tests.test_chat_stream import _png
from tests.test_integration_access import ROUTES

MARK = f"private-{uuid.uuid4().hex[:6]}"

# routes with an id that is not someone's private record
SKIP = {
    "/api/pin/{pin}": "public PIN code lookup",
    "/api/banker/pin/{pin}": "PIN code lookup for the registration's own draft: no record id in the path",
    "/api/banker/portal/policy/{uid}": "approved bankers only: tests/test_banker_portal.py checks another's update is 404",
    "/api/banker/portal/policy/{uid}/file": "approved bankers only: tests/test_banker_portal.py checks another's file is 404",
    "/api/ads/{ad_id}/click": "ads are shared, not owned",
    "/api/ads/{ad_id}/image": "ads are shared, not owned",
    "/api/ads/{ad_id}/hide": "hides the ad for the caller only",
    "/api/ads/{ad_id}/report": "reports the ad for the caller only",
    "/api/byok/keys/{provider}": "a provider name: always the caller's own key",
    "/api/byok/keys/{provider}/test": "a provider name: always the caller's own key",
    "/api/tools/calc/{tool}": "a calculator's name: nothing stored, nothing owned",
    "/api/tools/calc/{tool}/pdf": "a calculator's name: nothing stored, nothing owned",
    "/api/tools/knowledge/{slug}": "a published lesson: shared with every reader, not owned",
    "/api/enquiries/{token}": "a visitor's private status link: the secret token is the key (tests/test_enquiries.py)",
}

# a request body that passes validation, so the call reaches the ownership check
BODIES = {
    ("PATCH", "/api/conversations/{cid}"): {"title": "HACKED", "archived": True},
    ("POST", "/api/conversations/{cid}/edit"): {"message_id": "m1", "text": "HACKED"},
    ("POST", "/api/conversations/{cid}/cases/{case_id}/to-sheet"): {},
    ("PATCH", "/api/doc-chat/sessions/{sid}"): {"title": "HACKED"},
    ("POST", "/api/doc-chat/sessions/{sid}/ask"): {"question": "What is the fee?"},
    ("POST", "/api/doc-chat/sessions/{sid}/files/{fid}/keep-both"): {"other": "another-file"},
    ("POST", "/api/doc-chat/sessions/{sid}/files/{fid}/replaces"): {"other": "another-file"},
    ("POST", "/api/doc-chat/sessions/{sid}/files/{fid}/same-case"): {"other": "another-file"},
    ("POST", "/api/doc-chat/sessions/{sid}/files/{fid}/retain"): {"retain": False},
    ("POST", "/api/doc-chat/sessions/{sid}/messages/{mid}/feedback"): {"rating": "down"},
    ("POST", "/api/support/conversations/{cid}/messages"): {"text": "HACKED"},
    ("PATCH", "/api/team/members/{member_id}"): {"role": "admin"},
    ("POST", "/api/tools/cibil/{pid}/consent"): {"agree": True},
    ("POST", "/api/tools/cibil/{pid}/otp"): {"code": "000000"},
    ("POST", "/api/tools/cibil/{pid}/pay/verify"): {"razorpay_payment_id": "pay_x"},
    ("POST", "/api/tools/cibil/{pid}/pay/mock"): {"outcome": "success"},
    ("POST", "/api/leads/{lead_id}/contact"): {"mobile": "9876543210", "consent": True},
}


def _client(name):
    for _ in range(2):                              # the very first account is an admin: take another one
        c = TestClient(app)
        u = c.post("/api/auth/register", json={"email": f"{name}-{uuid.uuid4().hex[:8]}@example.com", "name": name,
                                               "password": "correct-horse"}).json()["user"]
        if u["role"] != "admin":
            return c, u
    raise AssertionError("no ordinary account")


@pytest.fixture
def owner(monkeypatch):
    import base64
    import os

    from app.core import ratelimit
    from app.core.config import get_settings
    from app.services import vision
    monkeypatch.setattr(vision, "read_image", lambda data: f"Salary slip {MARK}: net pay 90,000")   # no model call
    # Tools > CIBIL Check on, with the test bureau and test payments (no network), so its checks can be tried
    for k, v in {"tools_page": "on", "tool_cibil": "on", "leads_crm": "on", "cibil_provider": "mock", "payment_provider": "mock",
                 "app_env": "development", "byok_encryption_key": base64.urlsafe_b64encode(os.urandom(32)).decode()}.items():
        monkeypatch.setattr(get_settings(), k, v)
    ratelimit._hits.clear()
    c, u = _client("owner")
    ids = {"user_id": u["id"]}
    r = c.post("/api/conversations", json={"title": MARK, "data": {"note": MARK}})
    assert r.status_code == 200, r.text
    ids["conv"] = r.json()["id"]
    r = c.post("/api/attachments", files={"file": ("salary-slip.png", _png())})     # images are served back as files
    assert r.status_code == 200, r.text
    ids["att"] = r.json()["id"]
    ids["sid"] = c.post("/api/doc-chat/sessions", json={}).json()["id"]
    r = c.post(f"/api/doc-chat/sessions/{ids['sid']}/files", files={"file": ("bank.txt", io.BytesIO(MARK.encode()))})
    assert r.status_code == 200, r.text
    ids["fid"] = r.json()["id"]
    r = c.post("/api/support/conversations", json={"category": "eligibility", "text": MARK})
    assert r.status_code == 200, r.text
    ids["scid"] = r.json()["conversation"]["id"] if "conversation" in r.json() else r.json()["id"]
    r = c.post(f"/api/support/conversations/{ids['scid']}/attachments", files={"file": ("note.csv", f"note\n{MARK}\n".encode())})
    assert r.status_code == 200, r.text
    ids["satt"] = r.json()["id"] if "id" in r.json() else r.json()["attachment"]["id"]
    r = c.post("/api/case/save", json={"case": {"loan_type": "LAP", "name": MARK}})
    assert r.status_code == 200, r.text
    ids["case"] = r.json()["case_id"]
    ids["doc_ref"] = uuid.uuid4().hex                   # a loan case's uploaded document (KYC, statements)
    r = c.post("/api/case-documents", data={"case_ref": ids["doc_ref"], "doc_key": "doc_pan"},
               files={"file": ("pan.pdf", io.BytesIO(b"%PDF-1.4\n" + MARK.encode() + b"\n%%EOF\n"), "application/pdf")})
    assert r.status_code == 200, r.text
    ids["doc"] = r.json()["id"]
    r = c.post("/api/tools/cibil", json={"name": "Ravi Kumar Sharma", "pan": f"ABCDE{uuid.uuid4().int % 10000:04d}F",
                                         "dob": "1988-04-12", "mobile": "9876543210"})
    assert r.status_code == 200, r.text
    ids["pid"] = r.json()["id"]                         # a CIBIL Check: the customer's details, encrypted
    r = c.post(f"/api/tools/cibil/{ids['pid']}/consent", json={"agree": True})
    assert r.status_code == 200 and r.json()["status"] == "otp_sent", r.text
    from app.services import leads                      # a General User's loan request (Leads CRM)
    before = get_settings().account_types
    monkeypatch.setattr(get_settings(), "account_types", "on")   # only a General User's case becomes a lead
    ids["lead"] = leads.capture(u["id"], "new_chat", f"new_chat:{MARK}:k", {"loan_type": "Home Loan", "city": MARK},
                                user={**u, "account_type": "customer"})["id"]
    monkeypatch.setattr(get_settings(), "account_types", before)  # the intruder registers as the run's setting allows
    return c, ids


def _fill(path: str, ids: dict) -> str:
    support = path.startswith("/api/support/")
    values = {"cid": ids["scid"] if support else ids["conv"], "aid": ids["satt"] if support else ids["att"],
              "sid": ids["sid"], "fid": ids["fid"], "mid": "1", "case_id": ids["case"], "member_id": ids["user_id"],
              "invoice_id": "1", "did": ids["doc"], "pid": ids["pid"],
              "lead_id": ids.get("lead", 1)}
    for k, v in values.items():
        path = path.replace("{" + k + "}", str(v))
    return path


ID_ROUTES = [(m, p) for m, p, g in ROUTES if not g and "{" in p and p not in SKIP]


def test_every_id_route_is_checked():
    """Every id in a user route is one the owner fixture can fill: a new kind of id needs a record here."""
    o = {"user_id": 1, "conv": "c", "att": "a", "sid": "s", "fid": "f", "scid": 1, "satt": "sa", "case": "k", "doc": "d", "pid": "p",
         "lead": 1}
    assert [p for m, p in ID_ROUTES if "{" in _fill(p, o)] == []
    assert len(ID_ROUTES) >= 30


@pytest.mark.parametrize("method,path", ID_ROUTES, ids=[f"{m} {p}" for m, p in ID_ROUTES])
def test_another_users_record_is_refused(owner, method, path):
    oc, ids = owner
    intruder, _ = _client("intruder")
    body = BODIES.get((method, path))
    if body is not None:
        body = {k: _fill(v, ids) if isinstance(v, str) else v for k, v in body.items()}
    kw = {"json": body} if method in ("POST", "PUT", "PATCH") else {}
    if path.endswith("/attachments") or path.endswith("/files"):
        kw = {"files": {"file": ("x.csv", b"a\nintruder\n")}}
    url = _fill(path, ids) + ("?order=0" if path.endswith("/page") else "")
    r = intruder.request(method, url, **kw)
    assert r.status_code in (403, 404), f"{method} {path} -> {r.status_code}: {r.text[:300]}"
    assert MARK not in r.text

    # the owner's records are untouched
    conv = oc.get(f"/api/conversations/{ids['conv']}")
    assert conv.status_code == 200 and conv.json()["title"] == MARK and not conv.json().get("archived")
    assert oc.get(f"/api/attachments/{ids['att']}/file").status_code == 200
    s = oc.get(f"/api/doc-chat/sessions/{ids['sid']}")
    assert s.status_code == 200 and "HACKED" not in s.text
    assert any(f["id"] == ids["fid"] for f in s.json()["files"])
    sc = oc.get(f"/api/support/conversations/{ids['scid']}")
    assert sc.status_code == 200 and "HACKED" not in sc.text
    assert oc.get(f"/api/support/attachments/{ids['satt']}/download").status_code == 200
    docs = oc.get(f"/api/case-documents?case_ref={ids['doc_ref']}").json()["documents"]
    assert [d["id"] for d in docs] == [ids["doc"]] and oc.get(f"/api/case-documents/{ids['doc']}/file").status_code == 200
    pull = oc.get(f"/api/tools/cibil/{ids['pid']}")
    assert pull.status_code == 200 and pull.json()["status"] == "otp_sent"           # no OTP, no payment by the intruder
    from app.services import leads
    assert not leads.get(ids["lead"])["consented"]                                   # no consent given by the intruder


def test_a_saved_case_needs_its_token():
    c, _ = _client("caseowner")
    r = c.post("/api/case/save", json={"case": {"loan_type": "LAP", "name": MARK}}).json()
    other, _ = _client("caseintruder")
    assert other.get(f"/api/case/{r['case_id']}").status_code in (403, 404)
    assert other.get(f"/api/case/{r['case_id']}", headers={"X-Case-Token": "wrong"}).status_code in (403, 404)
    ok = other.get(f"/api/case/{r['case_id']}", headers={"X-Case-Token": r["token"]})
    assert ok.status_code == 200 and MARK in ok.text                    # the token is the key, by design
    hijack = other.post("/api/case/save", json={"case": {"loan_type": "PL"}, "case_id": r["case_id"]})
    assert hijack.status_code in (403, 404) or hijack.json()["case_id"] != r["case_id"]
    assert c.get(f"/api/case/{r['case_id']}", headers={"X-Case-Token": r["token"]}).json()["case"]["loan_type"] == "LAP"
