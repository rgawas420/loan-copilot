"""Knowledge gaps Stage 5: lender policy verification requests (app/services/verification_requests.py,
app/api/kg_admin.py; KNOWLEDGE_GAPS_PROMPT.md phase 6, acceptance 6, 7 and 8).

Admins and Support Managers work a request; only admins verify, publish, reject or expire; an RM's reply is never
policy; publishing needs the existing approval for that lender; a conflict opens a request by itself; publishing
or approving facts starts the rules regression suite."""
import uuid
from contextlib import closing
from datetime import timedelta

import pytest

from app.core.config import get_settings
from app.services import accounts, policy_facts, rules_regression
from app.services import knowledge_gaps as kg
from app.services import verification_requests as vr
from app.services.db import iso, now, read, transaction
from tests.test_support import PDF, _admin, _user

BASE = "/api/admin/kg/requests"


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setattr(get_settings(), "knowledge_gaps", "on")
    kg.init_db()
    started = []
    monkeypatch.setattr(rules_regression, "start", lambda trigger: started.append(trigger) or True)
    yield started


@pytest.fixture
def lender():
    name = f"Verico {uuid.uuid4().hex[:6]}"
    yield name
    with closing(policy_facts._db()) as db:
        db.execute("DELETE FROM policy_facts WHERE source='kg-request-test'")
        db.commit()


def _manager():
    _admin()                                        # a fresh database's first account is the admin
    c, u = _user("Priya Sharma")
    return c, accounts.update_user(u["id"], -1, role="support_manager")


def _fact(lender, status="pending", value="80%"):
    from app.services.banker_directory import key
    with closing(policy_facts._db()) as db:
        cur = db.execute("INSERT INTO policy_facts(lender, lender_key, product, fact, value, status, source) "
                         "VALUES (?,?,?,?,?,?, 'kg-request-test')", (lender, key(lender), "Home Loan", "ltv", value, status))
        db.commit()
        return cur.lastrowid


def _gap(lender, gap_type=kg.LENDER_POLICY_MISSING, fields=("ltv",)):
    items = kg.begin()
    kg._note(gap_type, lender, "Home Loan", list(fields), "test", items=items)
    kg.flush({"id": 1}, items, "chat")
    with read() as c:
        return c.execute("SELECT * FROM kg_gaps WHERE lender=? AND gap_type=?", (lender, gap_type)).fetchone()


def test_a_request_is_worked_by_staff_and_published_by_an_admin(on, lender):
    a, au = _admin()
    m, mu = _manager()
    gap = _gap(lender)
    r = m.post(BASE, json={"lender": lender, "loan_type": "Home Loan", "fields": ["ltv", "foir"],
                           "context": "Salaried case in Pune", "gap_ids": [gap["id"]]}).json()
    rid = r["id"]
    assert r["status"] == vr.PENDING and r["number"].startswith("PVR-") and r["fields"] == ["ltv", "foir"]
    assert r["gaps"][0]["status"] == "in_progress"

    r = m.post(f"{BASE}/{rid}/assign", json={"owner_id": mu["id"], "rm_name": "R. Kulkarni", "rm_contact": "98xxxxxx10"}).json()
    assert r["status"] == vr.UNDER_REVIEW and r["owner_id"] == mu["id"]
    assert m.post(f"{BASE}/{rid}/status", json={"status": vr.ADMIN_VERIFICATION}).status_code == 409   # nothing yet
    r = m.post(f"{BASE}/{rid}/response", json={"response": "Max LTV 80% up to 75 lakh"}).json()
    assert r["status"] == vr.EVIDENCE_RECEIVED
    assert m.post(f"{BASE}/{rid}/status", json={"status": vr.ADMIN_VERIFICATION}).json()["status"] == vr.ADMIN_VERIFICATION

    # waiting for an admin: a Support Manager can neither verify nor keep changing it
    res = m.post(f"{BASE}/{rid}/status", json={"status": vr.VERIFIED})
    assert res.status_code == 403 and res.json()["detail"]["code"] == "admin_only"
    assert m.post(f"{BASE}/{rid}/response", json={"response": "changed"}).status_code == 403
    assert m.get(f"{BASE}/{rid}").json()["moves"] == []

    assert a.post(f"{BASE}/{rid}/status", json={"status": vr.VERIFIED}).json()["status"] == vr.VERIFIED
    # publish only through the existing approval: a pending fact is refused, an approved one for this lender is taken
    fid = _fact(lender)
    res = a.post(f"{BASE}/{rid}/status", json={"status": vr.PUBLISHED, "via": "policy_facts", "ref": str(fid)})
    assert res.status_code == 409 and res.json()["detail"]["code"] == "not_approved"
    policy_facts.approve([fid], "admin@example.com")
    r = a.post(f"{BASE}/{rid}/status", json={"status": vr.PUBLISHED, "via": "policy_facts", "ref": str(fid)}).json()
    assert r["status"] == vr.PUBLISHED and r["published_via"] == "policy_facts" and r["published_by"] == au["id"]
    assert r["gaps"][0]["status"] == "resolved"
    assert on == [f"request {r['number']} published"]                 # the rules suite runs (decision 7)
    actions = [e["to_status"] for e in r["events"] if e["action"] == "status"]
    assert actions == [vr.ADMIN_VERIFICATION, vr.VERIFIED, vr.PUBLISHED]
    assert any(x["action"] == "kg_request_published" for x in accounts.recent_activity(50, au["id"]))


def test_an_rm_reply_never_becomes_policy(on, lender):
    a, _ = _admin()
    rid = a.post(BASE, json={"lender": lender, "loan_type": "Home Loan"}).json()["id"]
    a.post(f"{BASE}/{rid}/response", json={"response": "FOIR 70% for everyone"})
    with closing(policy_facts._db()) as db:
        assert db.execute("SELECT COUNT(*) FROM policy_facts WHERE lender=?", (lender,)).fetchone()[0] == 0
    a.post(f"{BASE}/{rid}/status", json={"status": vr.ADMIN_VERIFICATION})
    a.post(f"{BASE}/{rid}/status", json={"status": vr.VERIFIED})
    res = a.post(f"{BASE}/{rid}/status", json={"status": vr.PUBLISHED, "via": "policy_facts", "ref": ""})
    assert res.status_code == 422                                     # no approval named: not published


def test_publishing_with_another_lenders_fact_is_refused(on, lender):
    a, _ = _admin()
    rid = a.post(BASE, json={"lender": lender, "loan_type": "Home Loan"}).json()["id"]
    a.post(f"{BASE}/{rid}/response", json={"response": "see circular"})
    a.post(f"{BASE}/{rid}/status", json={"status": vr.ADMIN_VERIFICATION})
    a.post(f"{BASE}/{rid}/status", json={"status": vr.VERIFIED})
    other = _fact(f"Otherbank {uuid.uuid4().hex[:6]}", status="approved")
    res = a.post(f"{BASE}/{rid}/status", json={"status": vr.PUBLISHED, "via": "policy_facts", "ref": str(other)})
    assert res.status_code == 422 and res.json()["detail"]["code"] == "other_lender"


def test_reject_needs_a_reason_and_reopens_the_gaps(on, lender):
    a, _ = _admin()
    gap = _gap(lender)
    rid = a.post(BASE, json={"lender": lender, "gap_ids": [gap["id"]]}).json()["id"]
    assert a.post(f"{BASE}/{rid}/status", json={"status": vr.REJECTED}).status_code == 422
    r = a.post(f"{BASE}/{rid}/status", json={"status": vr.REJECTED, "note": "Lender does not do this product"}).json()
    assert r["status"] == vr.REJECTED and r["gaps"][0]["status"] == "open" and r["reason"]
    assert a.post(f"{BASE}/{rid}/response", json={"response": "late"}).status_code == 409   # closed


def test_a_support_manager_cannot_reject_or_expire(on, lender):
    m, _ = _manager()
    rid = m.post(BASE, json={"lender": lender}).json()["id"]
    for to in (vr.REJECTED, vr.EXPIRED):
        assert m.post(f"{BASE}/{rid}/status", json={"status": to, "note": "x"}).status_code == 403
    assert m.post(f"{BASE}/{rid}/status", json={"status": vr.NEEDS_MORE_INFORMATION, "note": "x"}).status_code == 409


def test_a_conflict_opens_a_request_by_itself_once(on, lender):
    gap = _gap(lender, kg.POLICY_CONFLICT, ("foir",))
    with read() as c:
        reqs = c.execute("SELECT * FROM kg_requests WHERE lender=?", (lender,)).fetchall()
    assert len(reqs) == 1 and reqs[0]["origin"] == "conflict" and gap["status"] == "in_progress"
    assert gap["request_id"] == reqs[0]["id"]
    _gap(lender, kg.POLICY_CONFLICT, ("foir",))                       # met again: still one request
    _gap(lender, kg.POLICY_CONFLICT, ("ltv",))                        # another field: joins the open request
    with read() as c:
        assert c.execute("SELECT COUNT(*) FROM kg_requests WHERE lender=?", (lender,)).fetchone()[0] == 1


def test_evidence_files(on, lender):
    a, au = _admin()
    rid = a.post(BASE, json={"lender": lender}).json()["id"]
    bad = a.post(f"{BASE}/{rid}/files", files={"file": ("x.exe", b"MZ", "application/octet-stream")})
    assert bad.status_code == 415
    r = a.post(f"{BASE}/{rid}/files", files={"file": ("rm-email.pdf", PDF, "application/pdf")}).json()
    assert r["status"] == vr.EVIDENCE_RECEIVED and r["files"][0]["file_name"] == "rm-email.pdf"
    got = a.get(f"{BASE}/{rid}/files/{r['files'][0]['id']}")
    assert got.status_code == 200 and got.content == PDF
    assert any(x["action"] == "kg_evidence_opened" for x in accounts.recent_activity(50, au["id"]))


def test_the_switch(monkeypatch, lender):
    kg.init_db()
    a, _ = _admin()
    m, _ = _manager()
    monkeypatch.setattr(get_settings(), "knowledge_gaps", "off")
    assert a.get(BASE).status_code == 404
    monkeypatch.setattr(get_settings(), "knowledge_gaps", "admin")
    assert a.get(BASE).status_code == 200 and m.get(BASE).status_code == 404
    p, _ = _user()
    monkeypatch.setattr(get_settings(), "knowledge_gaps", "on")
    assert m.get(BASE).status_code == 200 and p.get(BASE).status_code == 403
    assert m.get("/api/admin/kg/regression").status_code == 403         # the suite's runs: admins only


def test_stale_requests_expire_and_reopen_their_gaps(on, lender):
    a, _ = _admin()
    gap = _gap(lender)
    rid = a.post(BASE, json={"lender": lender, "gap_ids": [gap["id"]]}).json()["id"]
    with transaction() as c:
        c.execute("UPDATE kg_requests SET updated=? WHERE id=?", (iso(now() - timedelta(days=vr.STALE_DAYS + 1)), rid))
    assert vr.expire_stale() >= 1
    r = a.get(f"{BASE}/{rid}").json()
    assert r["status"] == vr.EXPIRED and r["gaps"][0]["status"] == "open"


# ------------------------------------------------------------------ the rules regression suite (decision 7)
def test_regression_does_nothing_when_off(monkeypatch):
    monkeypatch.setattr(get_settings(), "knowledge_gaps", "off")
    assert rules_regression.start("x") is False


def test_regression_records_a_skipped_run_without_the_tests(monkeypatch, tmp_path):
    kg.init_db()
    monkeypatch.setattr(rules_regression, "ROOT", tmp_path)
    run = rules_regression.run("facts approved")
    assert run["status"] == "skipped" and run["trigger"] == "facts approved" and run["finished"]
    assert rules_regression._parse("3 failed, 197 passed in 4s") == (197, 3)


def test_approving_facts_starts_the_suite(on, lender):
    a, _ = _admin()
    fid = _fact(lender)
    assert a.post("/api/admin/kb/facts/approve", json={"ids": [fid]}).status_code == 200
    assert on == ["1 policy fact(s) approved"]
