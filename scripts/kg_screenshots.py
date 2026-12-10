"""Before / after screenshots of the knowledge-gap screens (KNOWLEDGE_GAPS_AUDIT.md decision 14).

    python scripts/kg_screenshots.py [output folder]          # default: %TEMP%/kg-screenshots

Starts the real server twice on a temporary data folder with the fake model (tests/e2e, tests/system/harness.py),
as production runs it (AI_ENGINE=on, BANK_COMPARE=on): once with KNOWLEDGE_GAPS=off (before) and once with it on
(after). At 1280 px and 390 px it saves:
  1-new-chat      a typed customer case in New Chat. The next-step card under it needs the customer profile read by
                  a real model; the fake model cannot, so here before and after look alike (the same card is on the
                  questionnaire result below)
  2-result        the Home Loan questionnaire's result (compact comparison and next step)
  3-dashboard     Admin console: Knowledge gaps dashboard (before: Answer quality, where gaps were not shown)
  4-gap           a gap with "Why is it missing?" checked (after only)
The lenders are the fictitious sample lenders, so every lender is "policy not available". Screenshots are kept
outside the repository. Needs Playwright and a current frontend build (npm run build in frontend/)."""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from playwright.sync_api import expect, sync_playwright  # noqa: E402

from tests.e2e.conftest import Env, answer_all, sign_in  # noqa: E402

OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(tempfile.gettempdir()) / "kg-screenshots"
CASE = ("Salaried customer, home loan of 40 lakh, net salary 85,000 a month, age 32, property in Pune, "
        "agreement value 60 lakh. Which banks?")
SIZES = {"desktop": (1280, 800), "phone": (390, 844)}


def _new_chat(page, shot):
    box = page.locator("#composer-input")
    box.fill(CASE)
    box.press("Enter")
    stop = page.get_by_role("button", name="Stop generating")
    expect(stop).to_be_visible(timeout=20_000)
    expect(stop).to_have_count(0, timeout=90_000)                    # the answer is finished
    page.wait_for_timeout(1000)
    card = page.locator(".next-action")
    if card.count():
        card.first.scroll_into_view_if_needed()
    shot("1-new-chat")


def _result(page, shot):
    page.goto("/")
    page.get_by_role("button", name="Home Loan", exact=True).click()
    answer_all(page)
    page.get_by_role("button", name="Find suitable banks").click()
    result = page.get_by_role("region", name="Recommendation")
    expect(result).to_be_visible(timeout=60_000)
    page.wait_for_timeout(800)
    target = page.locator(".next-action, .bank-compare").first
    if target.count():
        target.scroll_into_view_if_needed()
    shot("2-result")


def _admin(page, shot, on: bool):
    if not on:
        page.goto("/#/admin/quality")
        page.wait_for_timeout(1500)
        shot("3-dashboard")
        return
    page.goto("/#/admin/knowledge_gaps")
    expect(page.locator(".kpi", has_text="Knowledge gaps")).to_be_visible()
    page.wait_for_timeout(800)
    shot("3-dashboard")
    page.get_by_role("tab", name="Gaps").click()
    first = page.locator(".kg-page tbody tr").first
    expect(first).to_be_visible()
    first.get_by_role("button").first.click()
    box = page.locator(".kg-detail")
    box.get_by_role("button", name="Why is it missing?").or_(box.get_by_role("button", name="Check again")).click()
    expect(box.locator(".kg-diagnosis")).to_be_visible()
    box.scroll_into_view_if_needed()
    shot("4-gap")


def run(mode: str, browser):
    env = Env(AI_ENGINE="on", BANK_COMPARE="on", KNOWLEDGE_GAPS=mode)
    when = "after" if mode == "on" else "before"
    try:
        admin = env.account("Screens Admin", role="admin")          # on the e2e plan: no question limit
        for size, (w, h) in SIZES.items():
            ctx = browser.new_context(viewport={"width": w, "height": h}, base_url=env.base)
            ctx.set_default_timeout(20_000)
            page = ctx.new_page()

            def shot(name):
                path = OUT / f"{name}-{size}-{when}.png"
                page.screenshot(path=str(path), full_page=False)
                print(path)
            sign_in(page, admin)
            for step in (lambda: _new_chat(page, shot), lambda: _result(page, shot),
                         lambda: _admin(page, shot, mode == "on")):
                try:
                    step()
                except Exception as e:                       # one screen failing never loses the others
                    print(f"  {when} {size}: {type(e).__name__}: {str(e)[:200]}")
                    shot("error-" + str(abs(hash(str(e))) % 1000))
            ctx.close()
    finally:
        env.close()


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        b = p.chromium.launch()
        try:
            for m in ("off", "on"):
                run(m, b)
        finally:
            b.close()
    print("saved in", OUT)
