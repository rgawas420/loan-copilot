"""E2E: lender policy verification requests (KNOWLEDGE_GAPS_PROMPT.md phase 6) on their own server with
KNOWLEDGE_GAPS=on. A Support Manager opens a request on the Support desk, names the RM, records the reply and sends it
for verification; the request then waits for an admin, who verifies it in Admin console > Knowledge gaps. Also at
390 px, with no sideways scrolling."""
import re

import pytest
from playwright.sync_api import expect

from tests.e2e.conftest import ADMIN, Env, sign_in


@pytest.fixture(scope="module")
def kg_env():
    e = Env(KNOWLEDGE_GAPS="on")
    yield e
    e.close()


@pytest.fixture
def kg_page(chromium, kg_env):
    contexts, errors = [], []

    def make(viewport=(1280, 800)):
        ctx = chromium.new_context(viewport={"width": viewport[0], "height": viewport[1]}, base_url=kg_env.base)
        ctx.set_default_timeout(15_000)
        contexts.append(ctx)
        page = ctx.new_page()
        page.on("pageerror", lambda e: errors.append(str(e)))
        return page
    yield make
    for c in contexts:
        c.close()
    assert not errors, errors


def _no_sideways(page, where):
    w = page.evaluate("() => [document.documentElement.scrollWidth, window.innerWidth]")
    assert w[0] <= w[1], f"sideways scroll on {where}: {w}"


@pytest.mark.parametrize("viewport", [(1280, 800), (390, 844)])
def test_a_support_manager_works_a_request_and_an_admin_verifies_it(kg_env, kg_page, viewport):
    narrow = viewport[0] < 500
    desk = kg_page(viewport)
    sign_in(desk, kg_env.account("Desk Owner", role="support_manager"))
    desk.goto("/#/support-desk")
    desk.get_by_role("tab", name="Verification requests").click()
    desk.get_by_role("button", name="New request").click()
    lender = "Kestrel Housing" + (" M" if narrow else "")
    desk.get_by_label("Lender").fill(lender)
    desk.get_by_label("Loan type").select_option("Home Loan")
    desk.get_by_label("Policy fields missing (comma separated)").fill("ltv, foir")
    desk.get_by_role("button", name="Create request").click()
    detail = desk.locator(".kg-detail")
    expect(detail).to_contain_text("Pending")
    if narrow:
        _no_sideways(desk, "a new request")

    detail.get_by_label("RM name").fill("R. Kulkarni")
    detail.get_by_role("button", name="Save").click()
    expect(detail).to_contain_text("Under review")
    detail.get_by_label("RM's reply").fill("Max LTV 80% up to 75 lakh; FOIR 60% for salaried.")
    detail.get_by_role("button", name="Record the reply").click()
    expect(detail).to_contain_text("Evidence received")
    detail.get_by_role("button", name="Send for admin verification").click()
    detail.get_by_role("button", name="Confirm: send for admin verification").click()
    expect(detail).to_contain_text("Waiting for admin verification")
    expect(detail.get_by_role("button", name="Verify")).to_have_count(0)          # only an admin decides
    if narrow:
        _no_sideways(desk, "a request waiting for an admin")

    admin = kg_page(viewport)
    sign_in(admin, ADMIN)
    admin.goto("/#/admin/knowledge_gaps")
    admin.get_by_role("tab", name="Verification requests").click()
    admin.get_by_role("row", name=lender).get_by_role("button").click()
    box = admin.locator(".kg-detail")
    expect(box).to_contain_text("Max LTV 80% up to 75 lakh")
    box.get_by_role("button", name="Verify", exact=True).click()
    box.get_by_role("button", name="Confirm: verify").click()
    expect(box.locator(".tag")).to_have_text("Verified")
    expect(box.get_by_role("button", name="Publish")).to_be_visible()
    if narrow:
        _no_sideways(admin, "the admin's request")


CASE = {"loan_type": "Home Loan", "loan_amount": "40 lakh", "age": "32", "profile": "Salaried", "cibil": "760",
        "overdue": "No", "settled": "No", "existing_emi": "0", "pin": "411001", "hl_purpose": "Resale",
        "agreement_value": "60 lakh", "prop_pin": "411038", "possession": "Ready Possession", "legal_cat": "NA",
        "net_salary": "85000", "current_job_years": "3", "location": "Pune"}


@pytest.mark.parametrize("viewport", [(1280, 800), (390, 844)])
def test_the_dashboard_shows_gaps_and_turns_one_into_a_task(kg_env, kg_page, viewport):
    narrow = viewport[0] < 500
    r = kg_env.api.post("/api/recommend", json={"case": CASE})            # the sample lenders: policy not available
    assert r.status_code == 200, r.text
    admin = kg_page(viewport)
    sign_in(admin, ADMIN)
    admin.goto("/#/admin/knowledge_gaps")
    expect(admin.locator(".kpi", has_text="Knowledge gaps")).to_be_visible()
    expect(admin.get_by_text("Most-met missing lender policies")).to_be_visible()
    if narrow:
        _no_sideways(admin, "the dashboard")

    admin.get_by_role("tab", name="Gaps").click()
    admin.get_by_label("Gap type").select_option("LENDER_POLICY_MISSING")
    admin.get_by_role("button", name="Apply").click()
    first = admin.locator(".kg-page tbody tr").first
    expect(first).to_contain_text("Lender policy missing")
    first.get_by_role("button").first.click()
    box = admin.locator(".kg-detail")
    expect(box).to_contain_text("Lender policy missing")
    # stage 7: retrieval diagnosis (the server is shared, so an earlier viewport may have checked it already)
    box.get_by_role("button", name=re.compile(r"^(Why is it missing\?|Check again)$")).click()
    expect(box.locator(".kg-diagnosis")).to_contain_text("Why it is missing:")
    expect(box.locator(".kg-diagnosis li").first).to_be_visible()
    expect(box.get_by_role("button", name="Check again")).to_be_visible()
    box.get_by_role("button", name="Policy task").click()
    expect(box.get_by_role("status")).to_contain_text("Policy task: task #")
    expect(box).to_contain_text("Done: Policy task")
    if narrow:
        _no_sideways(admin, "a gap")
