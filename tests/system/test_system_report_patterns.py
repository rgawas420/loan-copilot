"""System: report patterns on the running server, against the fake model provider (REPORT_PATTERNS_PROMPT.md,
Stage 7). An admin stores and approves the home-loan blueprint over HTTP; a partner asks a customer-case question.
With REPORT_PATTERNS=on the answer prompt carries the blueprint's guidance under the fixed layout and the figures the
app filled, and the blueprint's last use is recorded. With shadow, the prompt is today's and the shadow log holds ids
and sizes only, never a customer detail."""
import json
import shutil
import tempfile
from pathlib import Path

import pytest

from tests.system.conftest import ADMIN, PASSWORD
from tests.system.harness import SEED_ADMIN, Browser, FakeOpenAI, Server, server_env, sse

QUESTION = ("The customer is a salaried individual with a monthly salary of ₹1,45,000. He is looking for a home loan of "
            "₹98,00,000 for a property in Pune. CIBIL Score: 845. Existing EMIs: None. Give banker list in Pune")
PROFILE = {"employment": "Salaried", "monthly_income": "₹1,45,000", "loan_amount": "₹98,00,000", "loan_type": "Home Loan",
           "property_location": "Pune", "cibil": "845", "existing_emi": "None", "other": []}


class ProfileFake(FakeOpenAI):
    """The fake provider, reading the customer profile out of the question as a real model would."""

    def reply(self, body) -> str:
        text = json.dumps(body.get("messages", []))
        if "structured customer profile" in text:
            return json.dumps(PROFILE)
        return super().reply(body)


def _server(mode: str):
    data = Path(tempfile.mkdtemp(prefix=f"umsys-report-{mode}-"))
    fake = ProfileFake()
    s = Server(data, server_env(data, fake, WARMUP="false", REPORT_PATTERNS=mode), startup_timeout=180)
    s.start(kb=False)
    s.run_script(SEED_ADMIN.format(email=ADMIN, password=PASSWORD))
    admin = Browser(s.base, "10.9.2.1")
    admin.login(ADMIN, PASSWORD)
    assert admin.post("/api/admin/report-patterns/sync").json()["added"]
    assert admin.post("/api/admin/report-patterns/home_loan/approve", json={"version": 1}).status_code == 200
    return data, fake, s, admin


def _close(data, fake, s):
    s.stop()
    fake.close()
    shutil.rmtree(data, ignore_errors=True)


@pytest.fixture(scope="module")
def on():
    data, fake, s, admin = _server("on")
    try:
        yield s, fake, admin
    finally:
        _close(data, fake, s)


@pytest.fixture(scope="module")
def shadow():
    data, fake, s, admin = _server("shadow")
    try:
        yield s, fake, admin
    finally:
        _close(data, fake, s)


def _ask(server, admin, n):
    email = f"rp-partner-{n}@example.com"
    assert admin.post("/api/admin/users", json={"email": email, "name": f"Partner {n}", "password": PASSWORD}).status_code == 200
    p = Browser(server.base, f"10.9.3.{n}")
    p.login(email, PASSWORD)
    conv = p.post("/api/conversations", json={"title": "Report case"}).json()
    # the first question to a fresh server reads the knowledge base first: past 60 s when the full suite keeps the
    # machine busy (the e2e tests allow 240 s for the same thing)
    return sse(p.post("/api/chat/stream", json={"mode": "kb", "question": QUESTION, "conversation_id": conv["id"],
                                                "message_id": "m1"}, timeout=240).text)


def _answer_prompt(fake) -> tuple:
    """(system, user) of the call that wrote the answer (the streamed one)."""
    call = next(c for c in reversed(fake.calls) if c.get("stream"))
    msgs = call["messages"]
    return msgs[0]["content"], msgs[-1]["content"]


def test_on_the_answer_follows_the_approved_blueprint(on):
    server, fake, admin = on
    assert Browser(server.base).get("/api/health").json()["report_patterns"] == "on"
    fake.calls.clear()
    ev = _ask(server, admin, 1)
    assert [k for k, _ in ev][-1] == "done", ev[-3:]
    system, user = _answer_prompt(fake)
    assert "### Case summary" in system and "REPORT BLUEPRINT" in system
    assert system.index("### Case summary") < system.index("REPORT BLUEPRINT")        # under the fixed layout
    assert "REPORT FIGURES" in user and "FOIR at assumed limits" in user
    listed = admin.get("/api/admin/report-patterns").json()
    assert listed["mode"] == "on"
    assert next(b for b in listed["blueprints"] if b["id"] == "home_loan")["last_used"]


def test_shadow_sends_todays_prompt_and_logs_no_customer_detail(shadow):
    server, fake, admin = shadow
    fake.calls.clear()
    ev = _ask(server, admin, 2)
    assert [k for k, _ in ev][-1] == "done", ev[-3:]
    system, user = _answer_prompt(fake)
    assert "REPORT BLUEPRINT" not in system and "REPORT FIGURES" not in user
    listed = admin.get("/api/admin/report-patterns").json()
    assert listed["mode"] == "shadow" and listed["shadow"][0]["blueprint"] == "home_loan"
    flat = json.dumps(listed["shadow"])
    assert "1,45,000" not in flat and "Pune" not in flat and "845" not in flat
    assert next(b for b in listed["blueprints"] if b["id"] == "home_loan")["last_used"] is None
    assert "Report pattern shadow: home_loan v1" in server.text()
    assert "1,45,000" not in "\n".join(l for l in server.text().splitlines() if "Report pattern" in l)
