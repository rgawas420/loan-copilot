"""System: the category-wise questionnaire on the running server (NEW_QUESTIONNAIRE=on with NEW_LOAN_TYPES=on, as the
release plan turns them on), against the fake model provider. A partner answers whole categories over HTTP as the
web app does ("Section · n of N" headings, tick-several, confirmations) and gets a result. With the switch off (the
shared server) the old flows are served."""
import re
import shutil
import tempfile
from pathlib import Path

import pytest

from tests.system.conftest import ADMIN, PASSWORD
from tests.system.harness import SEED_ADMIN, Browser, FakeOpenAI, Server, server_env, sse


@pytest.fixture(scope="module")
def on():
    data = Path(tempfile.mkdtemp(prefix="umsys-nq-"))
    fake = FakeOpenAI()
    s = Server(data, server_env(data, fake, WARMUP="true", NEW_QUESTIONNAIRE="on", NEW_LOAN_TYPES="on"),
               startup_timeout=300)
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
    email = f"nq-partner-{n}@example.com"
    assert admin.post("/api/admin/users", json={"email": email, "name": f"Partner {n}", "password": PASSWORD}).status_code == 200
    b = Browser(server.base, f"10.9.3.{n}")
    b.login(email, PASSWORD)
    return b


def _answers(loan, overrides):
    """key -> answer, from the same flow walked in code with the switches on."""
    from app.core.config import get_settings
    from tests.test_categories_stage2 import walk
    s = get_settings()
    before = (s.new_questionnaire, s.new_loan_types)
    s.new_questionnaire, s.new_loan_types = "on", "on"
    try:
        case, asked, _ = walk(loan, overrides)
    finally:
        s.new_questionnaire, s.new_loan_types = before
    return {**{k: case[k] for k in asked if k in case}, "loan_type": loan}, len(asked)


def _walk_http(b, answers):
    case, heads, n = {}, [], 0
    q = b.post("/api/questionnaire/next", json={"case": case}).json()["question"]
    for _ in range(120):
        if q is None:
            return case, heads, n
        if q.get("checkpoint"):
            heads.append(q["checkpoint"]["heading"])
        r = b.post("/api/questionnaire/answer", json={"case": case, "key": q["key"], "value": answers[q["key"]]})
        if r.status_code == 422 and r.json().get("detail", {}).get("code") == "confirm_answer":
            r = b.post("/api/questionnaire/answer", json={"case": case, "key": q["key"], "value": answers[q["key"]],
                                                          "confirm": True})
        assert r.status_code == 200, (q["key"], answers[q["key"]], r.text)
        case, q, n = r.json()["case"], r.json()["question"], n + 1
    raise AssertionError("the flow did not finish")


@pytest.mark.parametrize("n,loan,overrides", [
    (1, "LAP", {"profile": "Self-Employed Business", "facility": "Overdraft (OD)"}),
    (2, "Education Loan", {"edu_path": "Study abroad", "cost_currency": "USD"}),
    (3, "MSME Loan", {}),
])
def test_a_partner_answers_a_whole_category_over_http(on, n, loan, overrides):
    server, fake, admin = on
    health = Browser(server.base).get("/api/health").json()
    assert health["new_questionnaire"] is True and health["new_loan_types"] is True
    p = _partner(server, admin, n)
    if loan == "MSME Loan":
        from tests.test_business_intake import ANSWERS
        overrides = ANSWERS
    answers, expected = _answers(loan, overrides)
    case, heads, asked = _walk_http(p, answers)
    assert asked == expected                                             # the same flow as in code
    assert heads and all(re.match(r".+ · \d{1,2} of \d{1,2} · \S", h) for h in heads)
    nxt = p.post("/api/questionnaire/next", json={"case": case}).json()
    assert nxt["ready"] is True and nxt["question"] is None
    fake.json_answer = '{"grade": "weak"}'
    try:
        r = p.post("/api/recommend/stream", json={"case": case}, timeout=240)
    finally:
        fake.reset()
    assert r.status_code == 200 and "result" in dict(sse(r.text)), r.text[-1500:]


def test_with_the_switch_off_the_old_flows_are_served(system):
    p, _ = system.partner("NQ Off")
    assert p.get("/api/health").json()["new_questionnaire"] is False
    q = p.post("/api/questionnaire/next", json={"case": {"loan_type": "Personal Loan"}}).json()["question"]
    assert q["key"] == "loan_amount" and not (q.get("checkpoint") or {}).get("id", "").startswith("customer")
