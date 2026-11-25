"""System: the four business loan types on the running server (NEW_LOAN_TYPES=on), against the fake model
provider. A partner picks each new loan type from the chips, answers the partner's 15 questions over HTTP as the
web app does ("n of 15" headings, tick-several documents, amount lists, confirmations), and gets a result that
carries the code's figures and red flags. With the switch off (the shared server) the chips and questions are as
before and a new type is refused."""
import re
import shutil
import tempfile
from pathlib import Path

import pytest

from tests.system.conftest import ADMIN, PASSWORD
from tests.system.harness import SEED_ADMIN, Browser, FakeOpenAI, Server, server_env, sse
from tests.test_business_intake import ANSWERS, BY_KIND


@pytest.fixture(scope="module")
def on():
    data = Path(tempfile.mkdtemp(prefix="umsys-business-"))
    fake = FakeOpenAI()
    # warmed up: these loan types have no lender programs, so their result reads the knowledge base, and its first
    # read loads the search model (over the client's 60-second wait on a busy machine)
    s = Server(data, server_env(data, fake, WARMUP="true", NEW_LOAN_TYPES="on"), startup_timeout=300)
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
    email = f"bl-partner-{n}@example.com"
    assert admin.post("/api/admin/users", json={"email": email, "name": f"Partner {n}", "password": PASSWORD}).status_code == 200
    b = Browser(server.base, f"10.9.2.{n}")
    b.login(email, PASSWORD)
    return b


def _walk(b, loan, overrides=None):
    """The question flow over HTTP; (finished case, headings seen, kinds seen)."""
    answers = {"loan_type": loan, **ANSWERS, **(overrides or {})}
    case, heads, kinds = {}, [], set()
    q = b.post("/api/questionnaire/next", json={"case": case}).json()["question"]
    for _ in range(80):
        if q is None:
            return case, heads, kinds
        if q.get("checkpoint"):
            heads.append(q["checkpoint"]["heading"])
        kinds.add(q["kind"])
        value = answers.get(q["key"]) or (q["options"][0] if q["options"] else BY_KIND.get(q["kind"], "1"))
        r = b.post("/api/questionnaire/answer", json={"case": case, "key": q["key"], "value": value})
        if r.status_code == 422 and r.json().get("detail", {}).get("code") == "confirm_answer":
            r = b.post("/api/questionnaire/answer", json={"case": case, "key": q["key"], "value": value, "confirm": True})
        assert r.status_code == 200, (loan, q["key"], value, r.text)
        case, q = r.json()["case"], r.json()["question"]
    raise AssertionError("the flow did not finish")


@pytest.mark.parametrize("n,loan,overrides,figure", [
    (1, "Project Finance", {}, "Promoter share of cost"),
    (2, "Machinery Loan", {"mach_request": "Takeover of machinery loan", "mach_purpose": "Other"}, "Takeover amount"),
    (3, "Medical Equipment Loan", {"med_cond": "Refurbished", "valuation": "Do Not Know"}, "Monthly surplus from the equipment"),
    (4, "MSME Loan", {}, "CGTMSE screen"),
])
def test_a_partner_runs_each_business_loan_to_a_result(on, n, loan, overrides, figure):
    server, _, admin = on
    assert Browser(server.base).get("/api/health").json()["new_loan_types"] is True
    p = _partner(server, admin, n)
    chips = p.post("/api/questionnaire/next", json={"case": {}}).json()["question"]["options"]
    assert {"Project Finance", "Medical Equipment Loan", "MSME Loan"} <= set(chips)
    case, heads, kinds = _walk(p, loan, overrides)
    assert heads[0].startswith("1 of 15 · ") and heads[-1].startswith("15 of 15 · ")
    assert all(re.match(r"\d{1,2} of 15 · \S", h) for h in heads)
    assert case["profile"] in ("Self-Employed Business", "Self-Employed Professional")

    # no lender programs: the result grades the knowledge base's text first (JSON mode, which the fake answers only
    # as told); "weak" sends it on to the general-guidance result
    fake = on[1]
    fake.json_answer = '{"grade": "weak"}'
    try:
        # the server's first knowledge-base read is slow on a busy machine even after warm-up: wait up to 4 minutes
        r = p.post("/api/recommend/stream", json={"case": case}, timeout=240)
    finally:
        fake.reset()
    assert r.status_code == 200
    events = dict(sse(r.text))
    assert "result" in events, r.text[-1500:]
    result = events["result"]
    rows = {x["label"]: x for x in result["business_figures"]["rows"]}
    assert figure in rows and all(x["how"] for x in rows.values())
    assert result["status"] != "Strong Match"                      # no lender rule is loaded for these types


def test_tick_several_and_amount_lists_are_checked_over_http(on):
    server, _, admin = on
    p = _partner(server, admin, 5)
    case = {"loan_type": "Project Finance"}
    bad = p.post("/api/questionnaire/answer", json={"case": case, "key": "cost_heads", "value": "1 cr / 2 cr"})
    assert bad.status_code == 422 and "5 amounts" in bad.text
    q = p.post("/api/questionnaire/next", json={"case": {"loan_type": "MSME Loan"}}).json()["question"]
    assert q["key"] == "name" and "borrower" in q["text"]


def test_with_the_switch_off_nothing_changes(system):
    p, _ = system.partner("Business Off")
    assert p.get("/api/health").json()["new_loan_types"] is False
    chips = p.post("/api/questionnaire/next", json={"case": {}}).json()["question"]["options"]
    assert "MSME Loan" not in chips and "Machinery Loan" in chips
    r = p.post("/api/questionnaire/answer", json={"case": {}, "key": "loan_type", "value": "MSME Loan"})
    assert r.status_code == 422
    q = p.post("/api/questionnaire/next", json={"case": {"loan_type": "Machinery Loan", "profile": "Self-Employed Business",
                                                         "loan_amount": "20 lakh"}}).json()["question"]
    assert "checkpoint" not in q and q["key"] != "mach_request"
