"""E2E: OTP sign-up and sign-in (OTP_AUTH.md) on their own server with OTP_AUTH=on. The server runs as development so
the test sender shows each code on screen ("Test code: 123456"), as a person would read it from their SMS or email.
Step 1 verifies the email and the mobile, step 2 asks the details; sign-in works with a code to the mobile."""
import re
import uuid

import pytest
from playwright.sync_api import expect

from tests.e2e.conftest import FAILURES, PASSWORD, Env


@pytest.fixture(scope="module")
def otp_env():
    e = Env(ACCOUNT_TYPES="on", ALLOW_REGISTRATION="true", OTP_AUTH="on", APP_ENV="development")
    yield e
    e.close()


@pytest.fixture
def otp_page(chromium, otp_env, request):
    contexts, pages = [], []

    def make(viewport=(1280, 860)):
        ctx = chromium.new_context(viewport={"width": viewport[0], "height": viewport[1]}, base_url=otp_env.base)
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


def _test_code(scope):
    """The code the test sender put on screen."""
    note = scope.get_by_role("status").filter(has_text="Test code:")
    expect(note).to_be_visible()
    return re.search(r"Test code: (\d{6})", note.inner_text()).group(1)


def _verify(page, field_id, value):
    box = page.locator(".otp-field", has=page.locator(f"#{field_id}"))
    page.locator(f"#{field_id}").fill(value)
    box.get_by_role("button", name="Get OTP").click()
    code = _test_code(box)
    page.locator(f"#{field_id}-code").fill(code)
    box.get_by_role("button", name="Verify").click()
    expect(box.get_by_text("Verified")).to_be_visible()


@pytest.mark.parametrize("width", [1280, 390])
def test_sign_up_verifies_email_and_mobile_then_asks_the_details(otp_page, width):
    page = otp_page(viewport=(width, 860))
    page.goto("/sign-in", wait_until="domcontentloaded", timeout=60_000)
    page.get_by_role("button", name="Sign up").click()
    expect(page.get_by_role("list", name="Sign-up steps")).to_contain_text("Verify email & mobile number")
    continue_btn = page.get_by_role("button", name="Continue")
    expect(continue_btn).to_be_disabled()
    page.get_by_text("General User", exact=True).click()
    email = f"neha-{uuid.uuid4().hex[:6]}@example.com"
    _verify(page, "su-email", email)
    # a wrong code first, on the mobile
    mobile = _mobile()
    box = page.locator(".otp-field", has=page.locator("#su-mobile"))
    page.locator("#su-mobile").fill(mobile)
    box.get_by_role("button", name="Get OTP").click()
    good = _test_code(box)
    page.locator("#su-mobile-code").fill("000000" if good != "000000" else "111111")
    box.get_by_role("button", name="Verify").click()
    expect(box.get_by_role("alert")).to_contain_text("tries left")
    page.locator("#su-mobile-code").fill(good)
    box.get_by_role("button", name="Verify").click()
    expect(box.get_by_text("Verified")).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")

    continue_btn.click()
    expect(page.locator(".otp-summary")).to_contain_text(email)
    expect(page.locator(".otp-summary")).to_contain_text(mobile)
    page.get_by_label("Name", exact=True).fill("Neha Shah")
    page.get_by_label("Password").fill(PASSWORD)
    page.get_by_role("button", name="Create account").click()
    me = {}
    for _ in range(60):
        me = page.evaluate("fetch('/api/auth/me').then(r => r.json())")
        if "kind" in me:
            break
        page.wait_for_timeout(500)
    assert me.get("kind") == "customer", page.locator("#auth-error").inner_text()
    assert me["user"]["email_verified"] and me["user"]["mobile_verified"] and me["user"]["mobile"] == mobile


def test_sign_in_with_a_code_to_the_mobile(otp_env, otp_page):
    from tests.system.harness import Browser
    mobile, email = _mobile(), f"om-{uuid.uuid4().hex[:6]}@example.com"
    b = Browser(otp_env.base)
    for ch, target in (("email", email), ("sms", mobile)):              # sign up through the API first
        code = b.post("/api/auth/otp/send", json={"channel": ch, "target": target, "purpose": "signup"}).json()["dev_code"]
        tok = b.post("/api/auth/otp/verify", json={"channel": ch, "target": target, "code": code}).json()["token"]
        if ch == "email":
            et = tok
        else:
            mt = tok
    r = b.post("/api/auth/register", json={"email": email, "name": "Om Prakash", "password": PASSWORD, "mobile": mobile,
                                           "account_type": "customer", "email_token": et, "mobile_token": mt})
    assert r.status_code == 200, r.text

    page = otp_page(viewport=(390, 860))
    page.goto("/sign-in", wait_until="domcontentloaded", timeout=60_000)
    page.get_by_role("button", name="Log in with a one-time code instead").click()
    page.locator("#li-otp").fill(mobile)
    box = page.locator(".otp-field")
    box.get_by_role("button", name="Get OTP").click()
    page.locator("#li-otp-code").fill(_test_code(box))
    box.get_by_role("button", name="Log in").click()
    expect(page.get_by_role("heading", name=re.compile("^Hello"))).to_be_visible(timeout=30_000)
