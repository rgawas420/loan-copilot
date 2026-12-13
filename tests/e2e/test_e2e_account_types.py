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


# ------------------------------------------------------------------ stage 4: the applicant's side
def _applicant(env, name, firm="Shree Finserv"):
    """A Channel Partner who signed up and waits for review; returns (email, user id)."""
    from tests.system.harness import Browser
    email = f"{name.split()[0].lower()}-{uuid.uuid4().hex[:6]}@example.com"
    r = Browser(env.base).post("/api/auth/register", json={
        "email": email, "name": name, "password": PASSWORD, "account_type": "partner", "mobile": _mobile(),
        "pin": "411001", "city": "Pune", "state": "Maharashtra", "firm_name": firm})
    assert r.status_code == 200, r.text
    return email, r.json()["user"]["id"]


def _decide(env, uid, status, note=""):
    r = env.api.post(f"/api/admin/partners/{uid}/decision", json={"status": status, "note": note})
    assert r.status_code == 200, r.text


@pytest.mark.parametrize("width", [1280, 390])
def test_an_applicant_home_is_the_status_of_their_application(at_env, at_page, width):
    """Stage 4: a waiting applicant's Home says Under review, what happens next and their details; no partner
    page opens for them, and at phone width nothing scrolls sideways."""
    email, _ = _applicant(at_env, "Meena Agent")
    page = at_page(viewport=(width, 860))
    _sign_in_home(page, email)
    status = page.locator(".cp-status")
    expect(status.locator(".tag")).to_have_text("Under review")
    expect(status).to_contain_text("We will email you when your account is approved")
    expect(page.get_by_text("Shree Finserv")).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")
    for partner_page in ("/#/billing", "/#/docs"):                     # partner pages: back to the application
        page.goto(partner_page)
        expect(status.locator(".tag")).to_have_text("Under review")
        expect(page.get_by_role("heading", name="Usage & billing")).to_have_count(0)
    expect(page.get_by_text("Your Channel Partner account is active.")).to_have_count(0)


def test_an_applicant_makes_the_changes_asked_and_sends_again(at_env, at_page):
    email, uid = _applicant(at_env, "Sunil Agent")
    _decide(at_env, uid, "changes_requested", "Add your firm's GST number.")
    page = at_page()
    _sign_in_home(page, email)
    status = page.locator(".cp-status")
    expect(status.locator(".tag")).to_have_text("Changes requested")
    expect(status).to_contain_text("Add your firm's GST number.")
    page.get_by_role("button", name="Edit").click()
    page.get_by_label(re.compile("Firm or business name")).fill("Sunil Finserv 27ABCDE1234F1Z5")
    page.get_by_role("button", name="Save details").click()
    expect(page.get_by_role("status").filter(has_text="Details saved.")).to_be_visible()
    expect(page.get_by_text("Sunil Finserv 27ABCDE1234F1Z5")).to_be_visible()
    page.get_by_role("button", name="Send again").click()
    expect(page.get_by_role("status").filter(has_text="Sent again.")).to_be_visible()
    expect(status.locator(".tag")).to_have_text("Under review")
    assert at_env.api.get(f"/api/admin/partners/{uid}").json()["application"]["status"] == "pending"


def test_a_rejected_applicant_sees_the_reason_and_when_to_apply_again(at_env, at_page):
    email, uid = _applicant(at_env, "Rakesh Agent")
    _decide(at_env, uid, "rejected", "We could not verify your firm.")
    page = at_page()
    _sign_in_home(page, email)
    status = page.locator(".cp-status")
    expect(status.locator(".tag")).to_have_text("Rejected")
    expect(status).to_contain_text("We could not verify your firm.")
    expect(status).to_contain_text("You can apply again from")
    expect(page.get_by_role("button", name="Apply again")).to_have_count(0)
    expect(page.get_by_role("button", name="Edit")).to_have_count(0)


def test_a_deactivated_account_is_told_to_contact_the_team(at_env, at_page):
    email, uid = _applicant(at_env, "Dinesh Agent")
    r = at_env.api.post(f"/api/admin/partners/{uid}/active", json={"active": False, "note": "Duplicate"})
    assert r.status_code == 200, r.text
    page = at_page()
    page.goto("/sign-in", wait_until="domcontentloaded", timeout=60_000)
    page.get_by_label("Email address").fill(email)
    page.get_by_label("Password").fill(PASSWORD)
    page.get_by_role("button", name="Continue").click()
    expect(page.locator("#auth-error")).to_contain_text("Contact the 9paisa team")


@pytest.mark.parametrize("width", [1280, 390])
def test_a_general_user_applies_to_be_a_channel_partner(at_env, at_page, width):
    """A General User's Home no longer offers Become a Channel Partner; applying at #/partner-apply still makes the
    account an applicant at once."""
    from tests.system.harness import Browser
    email = f"geeta-{uuid.uuid4().hex[:6]}@example.com"
    r = Browser(at_env.base).post("/api/auth/register", json={
        "email": email, "name": "Geeta User", "password": PASSWORD, "account_type": "customer", "mobile": _mobile()})
    assert r.status_code == 200, r.text
    page = at_page(viewport=(width, 860))
    _sign_in_home(page, email)
    expect(page.get_by_role("button", name=re.compile("Become a Channel Partner"))).to_have_count(0)
    page.evaluate("location.hash = '#/partner-apply'")
    page.get_by_role("button", name="Apply to be a Channel Partner").click()
    expect(page.get_by_role("alert").filter(has_text="PIN code")).to_be_visible()
    page.get_by_label("PIN code").fill("411001")
    page.get_by_label("City", exact=True).fill("Pune")
    page.get_by_label("State", exact=True).fill("Maharashtra")
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")
    page.get_by_role("button", name="Apply to be a Channel Partner").click()
    expect(page.locator(".cp-status .tag")).to_have_text("Under review", timeout=20_000)
    assert page.evaluate("fetch('/api/auth/me').then(r => r.json())")["kind"] == "partner_pending"


def test_an_approved_partner_is_told_once_and_an_account_without_a_mobile_adds_one(at_env, at_page):
    email, uid = _applicant(at_env, "Anil Agent")
    _decide(at_env, uid, "approved")
    page = at_page()
    _sign_in_home(page, email)
    banner = page.get_by_text("Your Channel Partner account is active.")
    expect(banner).to_be_visible()
    page.get_by_role("button", name="Dismiss").click()
    page.reload()
    expect(page.get_by_role("heading", name=re.compile("^Hello"))).to_be_visible(timeout=30_000)
    expect(banner).to_have_count(0)                                   # once per approval

    old, _ = _account(at_env, "Old Customer", "customer")             # made by an admin with no mobile
    page2 = at_page(viewport=(390, 860))
    _sign_in_home(page2, old)
    prompt = page2.locator("form.acct-notice")
    expect(prompt).to_contain_text("Add your mobile number")
    prompt.get_by_label("10-digit mobile number").fill("12345")
    prompt.get_by_role("button", name="Save").click()
    expect(prompt.get_by_role("alert")).to_contain_text("10-digit")
    prompt.get_by_label("10-digit mobile number").fill(_mobile())
    prompt.get_by_role("button", name="Save").click()
    expect(prompt).to_have_count(0)
    assert page2.evaluate("fetch('/api/auth/me').then(r => r.json())")["user"]["mobile"]


def test_a_team_owner_adds_a_waiting_partner_who_joins_on_approval(at_env, at_page):
    """Decision D6: the owner's Team panel keeps the seat as "Waiting for 9paisa approval"; the admin queue shows who
    they want to join; the admin's approval seats them."""
    r = at_env.api.post("/api/admin/billing/plans", json={"name": f"E2E Team {uuid.uuid4().hex[:4]}", "price": 0,
                                                          "token_limit": 50_000_000, "requests_per_minute": 1000,
                                                          "max_concurrent": 20, "seats": 3})
    assert r.status_code == 200, r.text
    owner_email, owner_id = _account(at_env, "Tara Owner", "partner")
    assert at_env.api.post(f"/api/admin/billing/users/{owner_id}/plan", json={"plan_id": r.json()["plan"]["id"]}).status_code == 200
    email, uid = _applicant(at_env, "Vikram Agent", firm="Vikram Associates")

    page = at_page()
    _sign_in_home(page, owner_email)
    page.goto("/#/billing")
    page.get_by_label("Email of the member to add").fill(email)
    page.get_by_role("button", name="Add member").click()
    row = page.locator("tr", has_text="Vikram Agent")
    expect(row.get_by_text("Waiting for 9paisa approval")).to_be_visible()
    expect(page.get_by_text("1 kept for approval")).to_be_visible()

    admin = at_page()
    _sign_in_home(admin, ADMIN)
    admin.goto("/#/admin/partners")
    expect(admin.locator("tr", has_text="Vikram Agent")).to_contain_text("Wants to join team")
    _decide(at_env, uid, "approved")

    page.reload()
    row = page.locator("tr", has_text="Vikram Agent")
    expect(row).to_be_visible(timeout=20_000)
    expect(row.get_by_text("Waiting for 9paisa approval")).to_have_count(0)
    expect(row.get_by_role("button", name="Remove")).to_be_visible()
