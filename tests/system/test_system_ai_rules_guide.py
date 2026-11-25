"""System: the improved Response instructions on the running server (AI_ENGINE=on, RESPONSE_RULES_V2=on), over HTTP
as the admin screens use it (RESPONSE_INSTRUCTIONS_PROMPT.md stage 6): a rule from a template, the live check with
its sentence, outcome and preview, the filtering refusal, publish and roll back, shadow, and the quality figures."""
import shutil
import tempfile
from pathlib import Path

import pytest

from tests.system.conftest import ADMIN, PASSWORD
from tests.system.harness import SEED_ADMIN, Browser, FakeOpenAI, Server, server_env

BASE = "/api/admin/ai-rules"


@pytest.fixture(scope="module")
def admin():
    data = Path(tempfile.mkdtemp(prefix="umsys-rules-"))
    fake = FakeOpenAI()
    s = Server(data, server_env(data, fake, AI_ENGINE="on", RESPONSE_RULES_V2="on"))
    try:
        s.start(kb=False)
        s.run_script(SEED_ADMIN.format(email=ADMIN, password=PASSWORD))
        b = Browser(s.base, "10.9.4.1")
        b.login(ADMIN, PASSWORD)
        yield b
    finally:
        s.stop()
        fake.close()
        shutil.rmtree(data, ignore_errors=True)


def test_a_rule_from_a_template_to_publish_and_back(admin):
    cat = admin.get(f"{BASE}/catalogue").json()
    assert cat["response_rules_v2"] is True and cat["labels"]["intents"]["customer_case"]["example"]
    t = next(x for x in admin.get(f"{BASE}/templates").json()["templates"] if x["id"] == "eligibility_first")
    spec = {**t["spec"], "conditions": {**t["spec"]["conditions"], "products": ["Home Loan"]}}
    check = admin.post(f"{BASE}/check", json={"kind": "response", "spec": spec, "name": t["name"]}).json()
    assert check["ok"] and check["applies_to"].endswith("for Home Loan.")
    assert check["outcome"]["summary"] == ["No live rule overlaps it."]
    assert check["preview"]["sections"][0]["name"] == "Eligibility calculation"
    r = admin.post(BASE, json={"kind": "response", "name": t["name"], "spec": spec})
    assert r.status_code == 200
    rid, v1 = r.json()["id"], r.json()["versions"][0]
    assert admin.post(f"{BASE}/{rid}/publish", json={"version": 1, "revision": v1["revision"]}).status_code == 200
    # a second version, then back to the first
    spec2 = {**spec, "instructions": "Open with the EMI."}
    d = admin.request("PUT", f"{BASE}/{rid}/draft", json={"spec": spec2, "name": t["name"]}).json()
    v2 = next(v for v in d["versions"] if v["state"] == "draft")
    assert admin.post(f"{BASE}/{rid}/publish", json={"version": 2, "revision": v2["revision"]}).status_code == 200
    back = admin.post(f"{BASE}/{rid}/rollback", json={"version": 1}).json()
    live = next(v for v in back["versions"] if v["version"] == back["live_version"])
    assert live["spec"]["instructions"] == spec["instructions"]
    q = admin.get(f"{BASE}/quality?kind=response").json()
    assert rid in q["rules"] and q["rules"][rid]["rule"]["answers"] == 0


def test_filtering_is_refused_with_what_to_write_instead(admin):
    r = admin.post(BASE, json={"kind": "response", "name": "Only PSU",
                               "spec": {"conditions": {}, "instructions": "Show only public sector banks"}})
    assert r.status_code == 400
    assert any("use Lender preferences" in e for e in r.json()["detail"]["errors"])


def test_a_draft_runs_in_shadow(admin):
    r = admin.post(BASE, json={"kind": "response", "name": "Shadow trial",
                               "spec": {"conditions": {"intents": ["calculation"]}, "instructions": "Table first."}})
    rid = r.json()["id"]
    s = admin.post(f"{BASE}/{rid}/shadow", json={"days": 7}).json()
    assert s["shadow_until"]
    listed = next(x for x in admin.get(f"{BASE}?kind=response").json()["rules"] if x["id"] == rid)
    assert listed["shadow_until"] == s["shadow_until"] and listed["applies_to"].startswith("Applies to calculation")
    assert admin.request("DELETE", f"{BASE}/{rid}/shadow").json()["shadow_until"] is None


def test_lender_preferences_flag_unknown_names(admin):
    r = admin.post(BASE, json={"kind": "lender", "name": "insurance nil", "spec": {
        "conditions": {"products": ["Home Loan"]}, "lender_types": ["Public Bank"], "lenders": ["HDFC HL"]}})
    assert r.status_code == 200
    listed = next(x for x in admin.get(f"{BASE}?kind=lender").json()["rules"] if x["name"] == "insurance nil")
    warnings = " ".join(listed["warnings"])
    assert '"HDFC HL"' in warnings and "Policy facts" in warnings
