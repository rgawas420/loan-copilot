"""E2E: the bank recommendation on the result card (AI_ENGINE=on, BANK_COMPARE=on), in the web app on its own
server. A partner answers the Home Loan questions on screen and the result shows the app's recommendation ("Approach
first"), the ranked lender comparison with Bank Fit Scores and the why lines, worked out from the sample lenders'
rules. At 390 px, light and dark, the page does not scroll sideways (the table scrolls in its own box); screenshots
are kept for review."""
import os
import tempfile
from pathlib import Path

import pytest
from playwright.sync_api import expect

from tests.e2e.conftest import FAILURES, Env, answer_all, sign_in

SHOTS = Path(os.environ.get("UME2E_SHOTS") or tempfile.gettempdir()) / "ume2e-bank-compare"


@pytest.fixture(scope="module")
def bank_env():
    e = Env(AI_ENGINE="on", BANK_COMPARE="on")
    yield e
    e.close()


@pytest.fixture
def bank_page(chromium, bank_env, request):
    contexts, pages = [], []

    def make(viewport=(1280, 800), scheme="light"):
        ctx = chromium.new_context(viewport={"width": viewport[0], "height": viewport[1]}, base_url=bank_env.base,
                                   color_scheme=scheme)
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


def _to_result(page, env, who):
    sign_in(page, env.account(who))
    page.get_by_role("button", name="Home Loan", exact=True).click()
    answer_all(page)
    page.get_by_role("button", name="Find suitable banks").click()
    result = page.get_by_role("region", name="Recommendation")
    expect(result).to_be_visible(timeout=60_000)
    return result


def test_the_result_card_shows_the_scored_comparison(bank_env, bank_page):
    page = bank_page()
    result = _to_result(page, bank_env, "Bank Compare Partner")
    expect(result.get_by_text("Lender comparison", exact=True)).to_be_visible()
    expect(result).to_contain_text("Approach first: Sample Lender A")
    expect(result).to_contain_text("Bank Fit Score")
    table = result.locator(".bank-compare table")
    expect(table.locator("th").nth(2)).to_have_text("Fit")
    expect(table.locator("tbody tr").first).to_contain_text("Sample Lender A")
    expect(result).to_contain_text("Why and what to clear:")
    expect(result).to_contain_text("Indicative only. Not a sanction.")
    assert "payout" not in result.locator(".bank-compare").inner_text().lower()


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_phone_width(bank_env, bank_page, scheme):
    SHOTS.mkdir(parents=True, exist_ok=True)
    page = bank_page(viewport=(390, 844), scheme=scheme)
    result = _to_result(page, bank_env, f"Bank Phone {scheme}")
    box = result.locator(".bank-compare")
    box.scroll_into_view_if_needed()
    page.screenshot(path=str(SHOTS / f"{scheme}-comparison.png"))
    width = page.evaluate("document.documentElement.scrollWidth")
    assert width <= 390, f"the page scrolls sideways at 390 px ({width} px wide)"
