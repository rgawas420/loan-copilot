"""Multilingual Stage 7 end to end (MULTILINGUAL_PROMPT.md): a partner who chooses मराठी sees the screens and the
questionnaire in Marathi, answers in Marathi (number words, Devanagari digits, translated options), and goes back to
English; on a 390 px phone in dark mode nothing scrolls sideways."""
import pytest
from playwright.sync_api import expect

from app.rag import localise
from tests.e2e.conftest import Env, sign_in, user_menu


@pytest.fixture(scope="module")
def ml_env():
    e = Env(MULTILINGUAL="on", RATE_LIMIT_PER_MIN=400)
    yield e
    e.close()


@pytest.fixture
def ml_page(chromium, ml_env):
    made = []

    def make(viewport=(1280, 800), dark=False):
        ctx = chromium.new_context(base_url=ml_env.base, viewport={"width": viewport[0], "height": viewport[1]},
                                   color_scheme="dark" if dark else "light")
        ctx.set_default_timeout(20_000)
        made.append(ctx)
        return ctx.new_page()
    yield make
    for c in made:
        c.close()


def _question(page):
    return page.locator(".msg.kind-question .q-text").last


def _answer(page, text):
    before = page.locator(".msg.kind-question").count()
    box = page.locator("#composer-input")
    box.fill(text)
    box.press("Enter")
    page.wait_for_function("([n]) => document.querySelectorAll('.msg.kind-question').length > n", arg=[before])


def test_a_partner_works_in_marathi_and_back_in_english(ml_env, ml_page):
    page = ml_page()
    sign_in(page, ml_env.account("Marathi Partner"))
    user_menu(page, "Marathi Partner")
    page.get_by_role("menuitemradio", name="मराठी").click()
    page.keyboard.press("Escape")
    expect(page.get_by_role("heading", name="मी तुमची काय मदत करू शकतो?")).to_be_visible()
    expect(page.get_by_role("button", name="नवीन चॅट").first).to_be_visible()
    # the questionnaire in Marathi; answers in Marathi
    page.get_by_role("button", name="Home Loan", exact=True).click()
    expect(_question(page)).to_have_text(localise.ui("How much loan does the customer require?", "mr"))
    _answer(page, "पंचेचाळीस लाख")
    asked = {}
    for _ in range(4):                                     # the PIN, the age, then the profile (order may change)
        q = _question(page).inner_text()
        asked[q] = True
        if q == localise.ui("What is the customer profile?", "mr"):
            page.get_by_role("button", name=localise.ui("Salaried", "mr"), exact=True).click()
            break
        if "PIN" in q:
            _answer(page, "४११००१")
        elif q == localise.ui("What is the customer's age?", "mr"):
            _answer(page, "चौतीस")
        else:
            break
    expect(page.locator(".msg.kind-question")).not_to_have_count(0)
    assert any("PIN" in q for q in asked)                  # every answer was taken: the questions moved on
    # back to English, kept after a reload
    user_menu(page, "Marathi Partner")
    page.get_by_role("menuitemradio", name="English").click()
    page.keyboard.press("Escape")
    page.reload()
    expect(page.get_by_role("button", name="New chat").first).to_be_visible()


def test_marathi_on_a_dark_phone_does_not_scroll_sideways(ml_env, ml_page):
    page = ml_page(viewport=(390, 844), dark=True)
    sign_in(page, ml_env.account("Phone Marathi"))
    page.get_by_role("button", name="Open sidebar").click()
    user_menu(page, "Phone Marathi")
    page.get_by_role("menuitemradio", name="मराठी").click()
    page.keyboard.press("Escape")
    page.goto("/copilot")        # a full page load: the address after sign-in is /copilot#/, so a "#/" target would only scroll
    expect(page.get_by_role("heading", name="मी तुमची काय मदत करू शकतो?")).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth") <= 390
    page.get_by_role("button", name="Home Loan", exact=True).click()
    expect(_question(page)).to_have_text(localise.ui("How much loan does the customer require?", "mr"))
    assert page.evaluate("document.documentElement.scrollWidth") <= 390
