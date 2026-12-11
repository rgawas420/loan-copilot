"""E2E: the Marketplace on a phone (390px, MARKETPLACE_MOBILE_PROMPT.md). The menu drawer opens on the current
section with its levels and back button, the product page tab bar follows the scroll, calculators still calculate,
the bottom bar folds away for the session, footer groups open one at a time, and nothing scrolls sideways."""
from playwright.sync_api import expect

PHONE = (390, 800)


def no_sideways_scroll(page):
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "page scrolls sideways"


def test_menu_levels_and_back(env, new_page):
    page = new_page(PHONE)
    page.goto("/marketplace/personal-loan", wait_until="networkidle")
    page.locator(".mpm-toggle").click()
    panel = page.locator("#mpm-panel")
    expect(panel).to_be_visible()
    # opens on the current page's section, with the current page marked
    expect(panel.locator('a[aria-current="page"]').first).to_have_attribute("href", "/marketplace/personal-loan")
    panel.get_by_role("button", name="Back").click()
    expect(panel.get_by_role("button", name="Calculators")).to_be_visible()
    panel.get_by_role("button", name="Calculators").click()
    expect(panel.locator('.mpm-rail [aria-current="true"]')).to_have_attribute("aria-label", "Calculators")
    page.keyboard.press("Escape")
    expect(panel).to_be_hidden()
    expect(page.locator(".mpm-toggle")).to_be_focused()


def test_tab_bar_follows_scroll(env, new_page):
    page = new_page(PHONE)
    page.goto("/marketplace/personal-loan", wait_until="networkidle")
    tabs = page.locator(".pl-jump [data-tabs]")
    expect(tabs).to_be_visible()
    tabs.get_by_role("link", name="FAQs").click()
    expect(tabs.locator('a[aria-current="true"]')).to_have_text("FAQs")
    assert page.locator(".pl-jump").bounding_box()["y"] < 80, "tab bar is not sticky under the header"
    no_sideways_scroll(page)


def test_calculators_still_calculate(env, new_page):
    page = new_page(PHONE)
    page.goto("/marketplace/calculators/personal-loan-emi", wait_until="networkidle")
    emi = page.locator(".ple-emi-heading strong")
    before = emi.inner_text()
    page.locator(".ple-options button", has_text="₹10L").click()
    expect(emi).not_to_have_text(before)
    no_sideways_scroll(page)

    page.goto("/marketplace/calculators/car-loan-emi", wait_until="networkidle")
    result = page.locator(".mp-detail output strong")
    before = result.inner_text()
    page.get_by_label("Loan amount (₹)").fill("900000")
    expect(result).not_to_have_text(before)
    no_sideways_scroll(page)


def test_bottom_bar_folds_for_the_session(env, new_page):
    page = new_page(PHONE)
    page.goto("/marketplace/personal-loan", wait_until="networkidle")
    page.mouse.wheel(0, 2500)
    handle = page.locator(".pl-bottom-handle")
    content = page.locator("#pl-bottom-content")
    expect(content).to_be_visible()
    handle.click()
    expect(content).to_be_hidden()
    expect(handle).to_have_attribute("aria-expanded", "false")
    page.reload(wait_until="networkidle")
    expect(page.locator("#pl-bottom-content")).to_be_hidden()
    page.locator(".pl-bottom-handle").click()
    expect(page.locator("#pl-bottom-content")).to_be_visible()


def test_footer_groups_and_back_to_top(env, new_page):
    page = new_page(PHONE)
    page.goto("/marketplace/credit-score", wait_until="networkidle")
    loans = page.locator(".mp-footer-toggle", has_text="Loans")
    calculators = page.locator(".mp-footer-toggle", has_text="Calculators")
    loan_link = page.locator(".mp-footer a", has_text="Gold Loan")
    expect(loan_link).to_be_hidden()
    loans.click()
    expect(loan_link).to_be_visible()
    calculators.click()
    expect(loan_link).to_be_hidden()
    expect(calculators).to_have_attribute("aria-expanded", "true")

    top = page.locator(".mp-to-top")
    page.evaluate("scrollTo(0, 0)")  # opening the footer groups scrolled the page down
    expect(top).to_be_hidden()
    page.evaluate("scrollTo(0, document.body.scrollHeight)")
    expect(top).to_be_visible()
    top.click()
    page.wait_for_function("scrollY === 0")


def test_desktop_keeps_its_layout(env, new_page):
    """Above 760px none of the phone-only controls show."""
    page = new_page((1024, 800))
    page.goto("/marketplace/personal-loan", wait_until="networkidle")
    for selector in (".mpm-toggle", ".mp-footer-toggle", ".pl-bottom-handle", ".mp-tab-arrow"):
        expect(page.locator(selector).first).to_be_hidden()
    expect(page.locator(".mp-footer a", has_text="Gold Loan")).to_be_visible()
