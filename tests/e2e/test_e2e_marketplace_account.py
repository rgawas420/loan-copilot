"""E2E: the Marketplace account button. Signed out it reads "Sign In" and opens /sign-in; signed in it reads
"Sign Out" (header, phone menu, footer) and signs the user out, while the page buttons still continue in Loan Copilot."""
from playwright.sync_api import expect

from tests.e2e.conftest import PASSWORD


def sign_in(page, email):
    page.goto("/#/", wait_until="domcontentloaded", timeout=60_000)
    page.get_by_label("Email address").fill(email)
    page.get_by_label("Password").fill(PASSWORD)
    page.get_by_role("button", name="Continue").click()
    expect(page.get_by_role("heading", name="How can I help you?")).to_be_visible(timeout=30_000)


def signed_in(page):
    return page.evaluate("fetch('/api/auth/me').then(r => r.ok)")


def test_header_sign_out(env, new_page):
    page = new_page()
    page.goto("/marketplace/personal-loan", wait_until="domcontentloaded")
    expect(page.locator(".mp-sign-in")).to_have_text("Sign In")
    expect(page.locator(".mp-sign-in")).to_have_attribute("href", "/sign-in")

    sign_in(page, env.account("Marketplace Account"))
    page.goto("/marketplace/calculators/personal-loan-emi", wait_until="networkidle")
    expect(page.locator(".mp-sign-in")).to_have_text("Sign Out")
    expect(page.locator(".mp-footer-account-link")).to_contain_text("Sign Out")
    expect(page.get_by_text("Open Copilot")).to_have_count(0)
    # the calculator's own button still continues in Loan Copilot
    expect(page.locator('main a[href="/copilot"]').first).to_be_attached()

    page.locator(".mp-sign-in").click()
    page.wait_for_url("**/")
    expect(page.locator(".mp-sign-in")).to_have_text("Sign In")
    assert not signed_in(page)


def test_phone_menu_sign_out(env, new_page):
    page = new_page()
    page.set_viewport_size({"width": 390, "height": 800})
    sign_in(page, env.account("Marketplace Phone"))
    page.goto("/", wait_until="networkidle")
    page.locator(".mpm-toggle").click()
    button = page.locator("#mpm-panel .mpm-foot a")
    expect(button).to_have_text("Sign Out")
    button.click()
    expect(page.locator(".mp-sign-in")).to_have_text("Sign In")
    assert not signed_in(page)
