"""E2E: lender policy verification requests (KNOWLEDGE_GAPS_PROMPT.md phase 6) on their own server with
KNOWLEDGE_GAPS=on. A Support Manager opens a request on the Support desk, names the RM, records the reply and sends it
for verification; the request then waits for an admin, who verifies it in Admin console > Knowledge gaps. Also at
390 px, with no sideways scrolling."""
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
    admin.get_by_role("row", name=lender).get_by_role("button").click()
    box = admin.locator(".kg-detail")
    expect(box).to_contain_text("Max LTV 80% up to 75 lakh")
    box.get_by_role("button", name="Verify", exact=True).click()
    box.get_by_role("button", name="Confirm: verify").click()
    expect(box.locator(".tag")).to_have_text("Verified")
    expect(box.get_by_role("button", name="Publish")).to_be_visible()
    if narrow:
        _no_sideways(admin, "the admin's request")
