"""E2E: the design refresh's switch (DESIGN_REFRESH_PROMPT.md Stage 1). With DESIGN_SKIN=on the new colours apply on
the sign-in page, the sidebar and the other pages, and never on New Chat or Document Chat; with it off (the default)
no element carries the skin and the new fonts are not even fetched."""
import pytest
from playwright.sync_api import expect

from tests.e2e.conftest import PASSWORD, Env

TODAY_ACCENT = {"light": "#5b45e0", "dark": "#a294ff"}       # styles.css :root, the chats' look
SKIN_ACCENT = {"light": "#0066ff", "dark": "#5c9dff"}        # skin-pb.css
TODAY_BG = {"light": "#ffffff", "dark": "#212121"}
SKIN_BG = {"light": "#ffffff", "dark": "#0e0f20"}
CTA_BG = {"light": "rgb(122, 28, 255)", "dark": "rgb(143, 69, 255)"}            # --cta: #7a1cff / #8f45ff
TODAY_CHIP_LINE = {"light": "rgb(227, 227, 227)", "dark": "rgb(59, 59, 59)"}   # --line in styles.css


def var(page, selector, name):
    """A custom property's value, as #rrggbb (the build writes #0066ff as #06f)."""
    v = page.locator(selector).first.evaluate(f"e => getComputedStyle(e).getPropertyValue('{name}').trim()")
    return "#" + "".join(c * 2 for c in v[1:]) if len(v) == 4 and v.startswith("#") else v


def sign_in(page, email):
    # "/#/" opens the app wherever "/" itself leads (a landing page may take "/")
    page.goto("/#/", wait_until="domcontentloaded", timeout=60_000)
    page.get_by_label("Email address").fill(email)
    page.get_by_label("Password").fill(PASSWORD)
    page.get_by_role("button", name="Continue").click()
    expect(page.get_by_role("heading", name="How can I help you?")).to_be_visible(timeout=30_000)


@pytest.fixture(scope="module")
def skin_env():
    e = Env(DESIGN_SKIN="on")
    yield e
    e.close()


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_skin_on_everywhere_but_the_two_chats(skin_env, chromium, theme):
    ctx = chromium.new_context(viewport={"width": 1280, "height": 800}, color_scheme=theme, base_url=skin_env.base)
    ctx.set_default_timeout(15_000)
    page = ctx.new_page()
    try:
        page.goto("/#/", wait_until="domcontentloaded", timeout=60_000)
        expect(page.locator('main.auth[data-skin="pb"]')).to_be_visible()                   # sign-in page
        assert var(page, "main.auth", "--accent") == SKIN_ACCENT[theme]
        sign_in(page, skin_env.account(f"Skin {theme}"))
        expect(page.locator("#skin-pb-fonts")).to_have_count(1)                             # Poppins + Roboto Serif

        # New Chat: today's values on the page, the new look on the sidebar
        expect(page.locator(".main-slot")).not_to_have_attribute("data-skin", "pb")
        assert var(page, ".chat-main", "--accent") == TODAY_ACCENT[theme]
        assert var(page, ".chat-main", "--bg") == TODAY_BG[theme]
        assert var(page, "nav.sidebar", "--accent") == SKIN_ACCENT[theme]
        assert "Poppins" in page.locator("nav.sidebar").evaluate("e => getComputedStyle(e).fontFamily")
        assert "Poppins" not in page.locator(".chat-main").first.evaluate("e => getComputedStyle(e).fontFamily")
        chip = page.locator(".chat-main .chip").first                                       # Stage 2 controls: not here
        assert chip.evaluate("e => getComputedStyle(e).borderTopColor") == TODAY_CHIP_LINE[theme]
        assert chip.evaluate("e => getComputedStyle(e).borderRadius") == "99px"

        page.goto("/#/docs")                                                                  # Document Chat: today's
        expect(page.get_by_role("heading", name="Chat with your documents")).to_be_visible()
        expect(page.locator(".main-slot")).not_to_have_attribute("data-skin", "pb")
        assert var(page, ".chat-main", "--accent") == TODAY_ACCENT[theme]

        page.goto("/#/support")                                                               # any other page: new
        expect(page.locator('.main-slot[data-skin="pb"]')).to_have_count(1)
        assert var(page, ".chat-main", "--accent") == SKIN_ACCENT[theme]
        assert var(page, ".chat-main", "--bg") == SKIN_BG[theme]
        btn = page.locator(".chat-main .btn-ghost").first                                    # Stage 2: 4px buttons
        assert btn.evaluate("e => getComputedStyle(e).borderRadius") == "4px"
        assert btn.evaluate("e => getComputedStyle(e).fontFamily").startswith("Poppins")
        cta = page.get_by_role("button", name="Start a conversation")                          # Stage 3: the main action
        assert cta.evaluate("e => getComputedStyle(e).borderRadius") == "8px"
        assert cta.evaluate("e => getComputedStyle(e).backgroundColor") == CTA_BG[theme]

        page.goto("/#/")                                                                      # and back: today's
        expect(page.get_by_role("heading", name="How can I help you?")).to_be_visible()
        expect(page.locator(".main-slot")).not_to_have_attribute("data-skin", "pb")
    finally:
        ctx.close()


def test_skin_off_changes_nothing(env, new_page):
    page = new_page()
    page.goto("/#/", wait_until="domcontentloaded", timeout=60_000)
    expect(page.locator("main.auth")).to_be_visible()
    sign_in(page, env.account("No Skin"))
    page.goto("/#/support")
    expect(page.locator(".main-slot")).to_be_attached()
    expect(page.locator("[data-skin]")).to_have_count(0)
    expect(page.locator("#skin-pb-fonts")).to_have_count(0)
    assert var(page, ".chat-main", "--accent") == TODAY_ACCENT["light"]
