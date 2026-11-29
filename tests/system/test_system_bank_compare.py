"""System: the bank recommendation on the running server (AI_ENGINE=on, BANK_COMPARE=on), against the fake model
provider. A partner walks the question flow over HTTP and gets a result that carries the Bank Fit Scores, the ranked
comparison and the app's recommendation, worked out from the loaded lender rules (the sample lenders); payout is
nowhere. With the switch off (the shared server) the result is as before."""
import shutil
import tempfile
from pathlib import Path

import pytest

from tests.system.conftest import ADMIN, PASSWORD
from tests.system.harness import SEED_ADMIN, Browser, FakeOpenAI, Server, server_env, sse

ANSWERS = {"loan_type": "Home Loan", "profile": "Salaried", "loan_amount": "40 lakh", "age": "34", "cibil": "760",
           "pin": "411001", "prop_pin": "411038", "agreement_value": "60 lakh", "market_value": "60 lakh",
           "net_salary": "95000", "existing_emi": "0", "current_job_years": "3", "total_exp_years": "6",
           "tenure_months": "240", "own_contribution": "20 lakh", "name": "Rahul Test", "mobile": "9876500000"}
PREFER = ["Resale", "Ready Possession", "Flat", "Residential", "Bank Transfer", "No", "NA", "Individual"]


@pytest.fixture(scope="module")
def on():
    data = Path(tempfile.mkdtemp(prefix="umsys-bank-"))
    fake = FakeOpenAI()
    s = Server(data, server_env(data, fake, WARMUP="false", AI_ENGINE="on", BANK_COMPARE="on"), startup_timeout=180)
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
    email = f"bank-partner-{n}@example.com"
    assert admin.post("/api/admin/users", json={"email": email, "name": f"Partner {n}", "password": PASSWORD}).status_code == 200
    b = Browser(server.base, f"10.9.3.{n}")
    b.login(email, PASSWORD)
    return b


def _walk(b) -> dict:
    case = {}
    q = b.post("/api/questionnaire/next", json={"case": case}).json()["question"]
    for _ in range(80):
        if q is None:
            return case
        value = ANSWERS.get(q["key"]) or (next((o for o in PREFER if o in (q["options"] or [])), None)
                                          if q["options"] else None) or (q["options"][0] if q["options"] else
                                                                         "Infosys" if q.get("kind") == "text" else "1")
        r = b.post("/api/questionnaire/answer", json={"case": case, "key": q["key"], "value": value})
        detail = r.json().get("detail") if r.status_code == 422 else None
        assert not isinstance(detail, str), (q["key"], value, detail)
        if r.status_code == 422 and (detail or {}).get("code") == "confirm_answer":
            r = b.post("/api/questionnaire/answer", json={"case": case, "key": q["key"], "value": value, "confirm": True})
        assert r.status_code == 200, (q["key"], value, r.text)
        case, q = r.json()["case"], r.json()["question"]
    raise AssertionError("the flow did not finish")


def _result(p, case):
    r = p.post("/api/recommend/stream", json={"case": case}, timeout=240)
    assert r.status_code == 200
    events = dict(sse(r.text))
    assert "result" in events, r.text[-1500:]
    return events["result"]


def test_a_partner_gets_scored_and_compared_lenders(on):
    server, _, admin = on
    p = _partner(server, admin, 1)
    case = _walk(p)
    b = _result(p, case)["bank_comparison"]
    lenders = [r["lender"] for r in b["rows"]]
    assert lenders and all(l.startswith("Sample Lender") for l in lenders)
    assert b["subcategory"] == "Resale"
    assert b["table"].startswith("| # | Lender | Fit |")
    assert b["recommendation"].splitlines()[-1] == "Indicative only. Not a sanction. The lender makes the final decision."
    for s in b["scores"]:                                   # every score is 0-100 and capped by its band
        if s["score"] is not None:
            assert 0 <= s["score"] <= {"Eligible": 100, "Conditional": 79, "Not verified": 79, "Not eligible": 39}[s["band"]]
    ranks = [r["rank"] for r in b["rows"]]
    assert ranks == sorted(ranks)
    assert "payout" not in str(b).lower()


def test_without_lender_rules_nothing_is_scored(on):
    server, _, admin = on
    p = _partner(server, admin, 2)
    b = _result(p, {**_walk(p), "loan_type": "Education Loan"}).get("bank_comparison")
    if b:                    # no sample program for this loan type (the gate may stop first: then no comparison)
        assert all(s["score"] is None for s in b["scores"])
        assert b["recommendation"].startswith("**No lender can be recommended on the rules loaded in the app**")


def test_with_the_switch_off_the_result_is_as_before(system):
    p, _ = system.partner("Bank Off")
    case = _walk(p)
    r = p.post("/api/recommend/stream", json={"case": case}, timeout=240)
    assert r.status_code == 200
    result = dict(sse(r.text)).get("result") or {}
    assert "bank_comparison" not in result
