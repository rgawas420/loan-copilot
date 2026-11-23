"""System: the 21-point loan checklist on the running server (LOAN_CHECKLIST=on), against the fake model provider.
A partner walks the question flow over HTTP, gets a recommendation that carries the checklist summary, opens the
Checklist tab's data, asks "what is still pending?" (answered without any model call) and cannot read another
partner's case; an admin reads the coverage matrix and the fact template. With the switch off (the shared server)
none of it is served."""
import re
import shutil
import tempfile
from pathlib import Path

import pytest

from tests.system.conftest import ADMIN, PASSWORD
from tests.system.harness import SEED_ADMIN, Browser, FakeOpenAI, Server, server_env, sse

ANSWERS = {"loan_type": "Home Loan", "profile": "Salaried", "loan_amount": "40 lakh", "age": "34", "cibil": "760",
           "pin": "411001", "prop_pin": "411038", "agreement_value": "60 lakh", "market_value": "Do Not Know",
           "net_salary": "95000", "gross_salary": "110000", "existing_emi": "0", "card_dues": "0",
           "employer": "Acme Pvt Ltd", "current_job_years": "3", "total_exp_years": "6", "salary_credits": "6",
           "tenure_months": "240", "overdue_6m": "0", "enquiries_6m": "Do Not Know", "own_contribution": "20 lakh"}
PREFER = ["Resale", "Ready Possession", "Flat", "Residential", "Self-occupied", "Bank Transfer", "No", "NA",
          "Listed company", "Available", "Individual", "Purchase", "Normal", "Term loan (TL)"]


@pytest.fixture(scope="module")
def on():
    data = Path(tempfile.mkdtemp(prefix="umsys-checklist-"))
    fake = FakeOpenAI()
    s = Server(data, server_env(data, fake, WARMUP="false", LOAN_CHECKLIST="on"), startup_timeout=180)
    try:
        s.start(kb=False)
        s.run_script(SEED_ADMIN.format(email=ADMIN, password=PASSWORD))
        admin = Browser(s.base, "10.9.0.1")
        admin.login(ADMIN, PASSWORD)
        yield s, fake, admin
    finally:
        s.stop()
        fake.close()
        shutil.rmtree(data, ignore_errors=True)


def _partner(server, admin, n):
    email = f"cl-partner-{n}@example.com"
    assert admin.post("/api/admin/users", json={"email": email, "name": f"Partner {n}", "password": PASSWORD}).status_code == 200
    b = Browser(server.base, f"10.9.1.{n}")
    b.login(email, PASSWORD)
    return b


def _walk(b) -> dict:
    """The question flow over HTTP, as the web app drives it; the finished case."""
    case = {}
    q = b.post("/api/questionnaire/next", json={"case": case}).json()["question"]
    for _ in range(80):
        if q is None:
            return case
        assert re.match(r"\d{1,2} of 21 · \S", q["checkpoint"]["heading"]), q
        key = q["key"]
        value = ANSWERS.get(key) or (next((o for o in PREFER if o in (q["options"] or [])), None) if q["options"] else None) \
            or (q["options"][0] if q["options"] else "1")
        r = b.post("/api/questionnaire/answer", json={"case": case, "key": key, "value": value})
        if r.status_code == 422 and r.json().get("detail", {}).get("code") == "confirm_answer":
            r = b.post("/api/questionnaire/answer", json={"case": case, "key": key, "value": value, "confirm": True})
        assert r.status_code == 200, (key, value, r.text)
        case, q = r.json()["case"], r.json()["question"]
    raise AssertionError("the flow did not finish")


def test_a_partner_runs_a_case_through_the_checklist(on):
    server, fake, admin = on
    assert Browser(server.base).get("/api/health").json()["loan_checklist"] is True
    p = _partner(server, admin, 1)
    case = _walk(p)
    assert case["enquiries_6m"] == "Do Not Know"

    tab = p.post("/api/checklist", json={"case": case}).json()          # what the Checklist tab reads
    assert tab["ready"] and tab["lenders"] and tab["note"].startswith("Indicative only")
    for lender in tab["lenders"]:
        assert [r["id"] for r in lender["checkpoints"]] == list(range(1, 22))

    r = p.post("/api/recommend/stream", json={"case": case})
    assert r.status_code == 200
    result = dict(sse(r.text))["result"]
    if result.get("top_lender"):
        assert result["checklist"]["lender"] == result["top_lender"]
        assert result["checklist"]["summary"]["applicable"] > 0

    fake.calls.clear()                                                   # "what is still pending?": no model call
    conv = p.post("/api/conversations", json={"title": "Checklist case"}).json()
    ev = sse(p.post("/api/chat/stream", json={"mode": "kb", "question": "What is still pending?", "case": case,
                                              "conversation_id": conv["id"], "message_id": "m1"}).text)
    text = "".join(d for k, d in ev if k == "token")
    assert text.startswith("**Still to confirm for this case**") and "Indicative only" in text
    assert fake.calls == []


def test_a_typed_case_checklist_is_for_its_owner_only(on):
    server, _, admin = on
    p, other = _partner(server, admin, 2), _partner(server, admin, 3)
    conv = p.post("/api/conversations", json={"title": "Typed case"}).json()
    assert other.get(f"/api/conversations/{conv['id']}/cases/any/checklist").status_code == 404
    assert p.get(f"/api/conversations/{conv['id']}/cases/no-such-case/checklist").status_code == 404
    assert Browser(server.base).get(f"/api/conversations/{conv['id']}/cases/any/checklist").status_code == 401


def test_an_admin_reads_the_coverage_and_the_template(on):
    server, _, admin = on
    cov = admin.get("/api/admin/rag/checklist-coverage").json()
    assert cov["programs"] and len(cov["checkpoints"]) == 21
    csv_text = admin.get("/api/admin/rag/checklist-coverage?format=csv").text
    assert csv_text.lstrip("﻿").startswith("Loan type,Lender,Program")
    assert "age_at_maturity" in admin.get("/api/admin/kb/facts/template").text
    p = _partner(server, admin, 4)
    assert p.get("/api/admin/rag/checklist-coverage").status_code == 403


def test_with_the_switch_off_nothing_is_served(system):
    p, _ = system.partner("Checklist Off")
    assert p.get("/api/health").json()["loan_checklist"] is False
    assert p.post("/api/checklist", json={"case": {"loan_type": "Home Loan"}}).status_code == 404
    q = p.post("/api/questionnaire/next", json={"case": {"loan_type": "Home Loan"}}).json()["question"]
    assert "checkpoint" not in q
