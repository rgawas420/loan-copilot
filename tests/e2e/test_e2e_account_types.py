"""E2E: account types (ACCOUNT_TYPES=on, AUTH_ROLES_AUDIT.md) on their own server. A customer signs up as one and
lands on their Home; partner-only pages and menu items are not there for them; a partner's Home has the partner tools;
an admin switches a customer to partner in Admin > Users and the next page load follows. The shared E2E server has
the switch off: there everyone lands in New Chat as before (tests/e2e/conftest.sign_in)."""
import re
import uuid

import pytest
from playwright.sync_api import expect

from tests.e2e.conftest import ADMIN, FAILURES, PASSWORD, Env


@pytest.fixture(scope="module")
def at_env():
    # sign-up is closed in the production settings; Channel Partners apply (CHANNEL_PARTNER_APPROVAL_PROMPT.md)
    e = Env(ACCOUNT_TYPES="on", ALLOW_REGISTRATION="true", PARTNER_APPROVAL="on")
    yield e
    e.close()


@pytest.fixture
def at_page(chromium, at_env, request):
    """Like new_page, on this server; a failing test's pages are saved as screenshots."""
    contexts, pages = [], []

    def make(viewport=(1280, 800)):
        ctx = chromium.new_context(viewport={"width": viewport[0], "height": viewport[1]}, base_url=at_env.base)
        ctx.set_default_timeout(15_000)
        contexts.append(ctx)
        pages.append(ctx.new_page())
        return pages[-1]
    yield make
    if getattr(request.node, "e2e_failed", False):
        FAILURES.mkdir(exist_ok=True)
        for i, p in enumerate(pages):
            try:
                p.screenshot(path=str(FAILURES / f"{request.node.name}-{i}.png"), full_page=True)
            except Exception:
                pass
    for c in contexts:
        c.close()


def _mobile():
    return f"9{uuid.uuid4().int % 10**9:09d}"


def _account(env, name, kind):
    email = f"{name.split()[0].lower()}-{uuid.uuid4().hex[:6]}@example.com"
    r = env.api.post("/api/admin/users", json={"email": email, "name": name, "password": PASSWORD, "account_type": kind})
    assert r.status_code == 200, r.text
    return email, r.json()["user"]["id"]


def _sign_in_home(page, email):
    page.goto("/sign-in", wait_until="domcontentloaded", timeout=60_000)
    page.get_by_label("Email address").fill(email)
    page.get_by_label("Password").fill(PASSWORD)
    page.get_by_role("button", name="Continue").click()
    expect(page.get_by_role("heading", name=re.compile("^Hello"))).to_be_visible(timeout=30_000)


def _menu_items(page, name):
    page.locator(".user-btn").click()
    items = page.locator(".user-menu [role=menuitem]").all_inner_texts()
    page.keyboard.press("Escape")
    return [i.strip() for i in items]


def test_a_customer_signs_up_as_one_and_gets_the_customer_home(at_page):
    page = at_page()
    page.goto("/sign-in", wait_until="domcontentloaded", timeout=60_000)
    page.get_by_role("button", name="Sign up").click()
    email = f"meena-{uuid.uuid4().hex[:6]}@example.com"
    page.get_by_label("Name").fill("Meena Kulkarni")
    page.get_by_label("10-digit mobile number").fill(_mobile())
    page.get_by_label("Email address").fill(email)
    page.get_by_label("Password").fill(PASSWORD)
    page.get_by_role("button", name="Create account").click()
    expect(page.get_by_role("alert")).to_contain_text("General User or Channel Partner")    # the choice is required
    page.get_by_text("General User", exact=True).click()
    expect(page.get_by_label("PIN code")).to_have_count(0)            # only a Channel Partner applicant is asked
    page.get_by_role("button", name="Create account").click()

    expect(page.get_by_role("heading", name="Hello, Meena")).to_be_visible(timeout=30_000)
    expect(page).to_have_url(re.compile("#/home$"))
    expect(page.get_by_role("button", name=re.compile("Ask about my loan"))).to_be_visible()
    expect(page.get_by_role("button", name=re.compile("Team and plan"))).to_have_count(0)
    expect(page.locator(".user-name small")).to_have_text("General User")
    items = _menu_items(page, "Meena")
    assert "Usage & billing" not in items and "AI provider keys" not in items

    page.goto("/#/billing")                                    # a partner-only page opens New Chat instead
    expect(page.get_by_role("heading", name="How can I help you?")).to_be_visible()
    status = page.evaluate("fetch('/api/plans').then(r => r.status)")
    assert status == 403


def test_a_partner_gets_the_partner_home_and_their_tools(at_env, at_page):
    email, _ = _account(at_env, "Ravi Partner", "partner")
    page = at_page()
    _sign_in_home(page, email)
    expect(page.get_by_text("Your customers' cases, documents and your team, in one place.")).to_be_visible()
    expect(page.locator(".user-name small")).to_have_text("Channel Partner")
    assert "Usage & billing" in _menu_items(page, "Ravi")
    page.get_by_role("button", name=re.compile("Team and plan")).click()
    expect(page.get_by_role("heading", name="Usage & billing")).to_be_visible()
    page.get_by_role("button", name="Home").click()
    page.get_by_role("button", name=re.compile("New case")).click()
    expect(page.get_by_role("heading", name="How can I help you?")).to_be_visible()


def test_an_admin_switches_a_customer_to_partner(at_env, at_page):
    email, uid = _account(at_env, "Sunil Customer", "customer")
    person = at_page()
    _sign_in_home(person, email)
    expect(person.get_by_role("button", name=re.compile("Ask about my loan"))).to_be_visible()

    admin = at_page()
    _sign_in_home(admin, ADMIN)
    admin.goto("/#/admin/users")
    row = admin.locator("tr", has_text=email)
    row.get_by_label(f"Account type for {email}").select_option("partner")
    expect(row.get_by_label(f"Account type for {email}")).to_have_value("partner")
    admin.get_by_label("Account type", exact=True).select_option("customer")       # the filter
    expect(admin.locator("tr", has_text=email)).to_have_count(0)

    person.goto("/#/home")
    person.reload()
    expect(person.get_by_role("button", name=re.compile("Team and plan"))).to_be_visible()
    expect(person.locator(".user-name small")).to_have_text("Channel Partner")


@pytest.mark.parametrize("width", [1280, 390])
def test_a_channel_partner_applies_with_mobile_and_pin(at_page, width):
    """Stage 2: the Channel Partner form asks the mobile and, as an applicant, the PIN (city and state can be typed
    when the India Post lookup is not reachable), firm and referrer; the account is made pending. The pending
    screen itself is stage 4. At phone width the form fits without sideways scrolling."""
    page = at_page(viewport=(width, 860))
    page.goto("/sign-in", wait_until="domcontentloaded", timeout=60_000)
    page.get_by_role("button", name="Sign up").click()
    page.get_by_text("Channel Partner", exact=True).click()
    expect(page.get_by_text("checks every Channel Partner")).to_be_visible()
    page.get_by_label("Name", exact=True).fill("Prakash Agent")
    page.get_by_label("10-digit mobile number").fill("+91 " + _mobile())
    page.get_by_label("Email address").fill(f"prakash-{uuid.uuid4().hex[:6]}@example.com")
    page.get_by_label("Password").fill(PASSWORD)
    page.get_by_role("button", name="Create account").click()
    expect(page.get_by_role("alert")).to_contain_text("PIN code")     # required for an applicant
    page.get_by_label("PIN code").fill("411001")
    page.get_by_label("City", exact=True).fill("Pune")
    page.get_by_label("State", exact=True).fill("Maharashtra")
    page.get_by_label(re.compile("Firm or business name")).fill("Shree Finserv")
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")
    page.get_by_role("button", name="Create account").click()
    me = {}
    for _ in range(60):                                               # until the sign-up has signed them in
        me = page.evaluate("fetch('/api/auth/me').then(r => r.json())")
        if "kind" in me:
            break
        page.wait_for_timeout(500)
    assert "kind" in me, page.locator("#auth-error").inner_text()
    assert me["kind"] == "partner_pending" and me["user"]["review_status"] == "pending"
    assert me["features"] == ["partner_application", "support"]


def test_an_admin_approves_a_channel_partner_in_the_console(at_env, at_page):
    """Stage 3: the applicant waits in Admin > Channel Partners (also reached from their Admin > Users row), the
    admin approves, and the applicant's very next request has the partner features."""
    from tests.system.harness import Browser
    name = f"Kavita {uuid.uuid4().hex[:5]}"
    applicant = Browser(at_env.base)
    r = applicant.post("/api/auth/register", json={
        "email": f"kavita-{uuid.uuid4().hex[:6]}@example.com", "name": name, "password": PASSWORD,
        "account_type": "partner", "mobile": _mobile(), "pin": "411001", "city": "Pune", "state": "Maharashtra",
        "firm_name": "Kavita Associates"})
    assert r.status_code == 200, r.text
    assert applicant.get("/api/auth/me").json()["kind"] == "partner_pending"

    admin = at_page()
    _sign_in_home(admin, ADMIN)
    admin.goto("/#/admin/users")
    admin.locator("tr", has_text=name).get_by_role("button", name="Under review: review").click()
    detail = admin.locator(".ba-detail")
    expect(detail.get_by_role("heading", name=re.compile(name))).to_be_visible()
    expect(detail.get_by_text("Kavita Associates")).to_be_visible()
    detail.get_by_role("button", name="Approve").click()
    detail.get_by_role("button", name="Confirm: approve").click()
    # this test server sends no email (the mock is refused like production): the admin is told plainly
    expect(detail.get_by_role("status")).to_contain_text(re.compile(r"^Approved\. Email (sent|not sent: .+)$"))
    expect(detail.locator(".tag.ok")).to_have_text("Approved")
    me = applicant.get("/api/auth/me").json()
    assert me["kind"] == "partner" and "rm_contacts" in me["features"]
