"""E2E: lender screening on the result card (LENDER_RULES, Stage 4), in the web app on its own server. The seeded rules
and lists are approved by script (Stage 5 brings the admin screen). A Home Loan case with CIBIL 780, a clean record
and a Home Loan OD request: the card shows the screening groups, each lender's "Why this lender matched", the HL OD
table, and the disclaimer. In admin mode partners do not get it; in on mode they do, without the admins-only list.
At 390 px, light and dark, the page does not scroll sideways; screenshots are kept for review."""
import os
import tempfile
from pathlib import Path

import pytest
from playwright.sync_api import expect

from tests.e2e.conftest import FAILURES, HOME_LOAN, Env, answer_all, sign_in

SHOTS = Path(os.environ.get("UME2E_SHOTS") or tempfile.gettempdir()) / "ume2e-screening"
ANSWERS = [("Apart from the last 6 months", "No"), ("Home Loan as an overdraft", "Yes")] + HOME_LOAN
APPROVE_ALL = """
from app.services import screening
screening.init_db()
screening.seed()
for kind in ("set", "rule"):
    for i in screening.list_items(kind, "draft"):
        screening.approve(i["id"], "e2e")
print(len(screening.active("rule")))
"""


def _env(mode):
    e = Env(LENDER_RULES=mode)
    try:
        assert int(e.server.run_script(APPROVE_ALL).strip()) > 0
    except BaseException:
        e.close()
        raise
    return e


@pytest.fixture(scope="module")
def admin_mode():
    e = _env("admin")
    yield e
    e.close()


@pytest.fixture(scope="module")
def on_mode():
    e = _env("on")
    yield e
    e.close()


@pytest.fixture
def pages(chromium, request):
    contexts, made = [], []

    def make(env, viewport=(1280, 800), scheme="light"):
        ctx = chromium.new_context(viewport={"width": viewport[0], "height": viewport[1]}, base_url=env.base,
                                   color_scheme=scheme)
        ctx.set_default_timeout(15_000)
        contexts.append(ctx)
        made.append(ctx.new_page())
        return made[-1]
    yield make
    if getattr(request.node, "e2e_failed", False):
        FAILURES.mkdir(exist_ok=True)
        for i, p in enumerate(made):
            try:
                p.screenshot(path=str(FAILURES / f"{request.node.name}-{i}.png"), full_page=True)
            except Exception:
                pass
    for c in contexts:
        c.close()


def _to_result(page, env, email):
    sign_in(page, email)
    page.get_by_role("button", name="Home Loan", exact=True).click()
    answer_all(page, ANSWERS)
    page.get_by_role("button", name="Find suitable banks").click()
    result = page.get_by_role("region", name="Recommendation")
    expect(result).to_be_visible(timeout=60_000)
    return result


def test_admin_mode_shows_admins_the_screening(admin_mode, pages):
    page = pages(admin_mode)
    result = _to_result(page, admin_mode, admin_mode.account("Screening Admin", role="admin"))
    scr = result.get_by_role("region", name="Lender screening")
    expect(scr).to_be_visible()
    expect(scr).to_contain_text("Admins only: partners do not see this yet.")
    expect(scr).to_contain_text("Home Loan overdraft")
    expect(scr).to_contain_text("Baroda Max Savings")
    expect(scr).to_contain_text("Verification required")
    expect(scr).to_contain_text("Indicative only. The lender makes the final decision.")
    first = scr.locator("details.scr-lender").first
    first.locator("summary").click()
    expect(first).to_contain_text("Why this lender matched")
    expect(first).to_contain_text("Home Loan overdraft wanted: Yes")
    expect(first).to_contain_text("Still to verify")
    # without the 21-point checklist the 6-month DPD count is not asked: the prime rule waits for it, never assumed
    expect(scr).to_contain_text("Answers that would decide more rules")
    expect(scr).to_contain_text("DPD in the credit history")


def test_admin_mode_hides_it_from_partners(admin_mode, pages):
    page = pages(admin_mode)
    result = _to_result(page, admin_mode, admin_mode.account("Screening Partner"))
    expect(result.get_by_role("region", name="Lender screening")).to_have_count(0)


def test_on_mode_shows_partners_without_the_admins_only_list(on_mode, pages):
    page = pages(on_mode)
    result = _to_result(page, on_mode, on_mode.account("Screening Partner On"))
    scr = result.get_by_role("region", name="Lender screening")
    expect(scr).to_be_visible()
    expect(scr).not_to_contain_text("Admins only")
    expect(scr).not_to_contain_text("admins only")


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_phone_width(on_mode, pages, scheme):
    SHOTS.mkdir(parents=True, exist_ok=True)
    page = pages(on_mode, viewport=(390, 844), scheme=scheme)
    result = _to_result(page, on_mode, on_mode.account(f"Screening Phone {scheme}"))
    scr = result.get_by_role("region", name="Lender screening")
    scr.locator("details.scr-lender").first.locator("summary").click()
    scr.scroll_into_view_if_needed()
    page.screenshot(path=str(SHOTS / f"{scheme}-screening.png"), full_page=True)
    width = page.evaluate("document.documentElement.scrollWidth")
    assert width <= 390, f"the page scrolls sideways at 390 px ({width} px wide)"


def test_the_cibil_call_panel(on_mode, pages):
    page = pages(on_mode)
    sign_in(page, on_mode.account("Screening CIBIL Call"))
    page.get_by_role("button", name="Home Loan", exact=True).click()
    answer_all(page, [("CIBIL score", "640"), ("settled or written off", "Yes")] + ANSWERS)
    page.get_by_role("button", name="Find suitable banks").click()
    result = page.get_by_role("region", name="Recommendation")
    expect(result).to_be_visible(timeout=60_000)
    panel = result.locator(".scr-panel").filter(has_text="CIBIL Call").first
    expect(panel).to_contain_text("Flexible-credit screening")
    expect(panel).to_contain_text("Settled or written-off account")
    expect(panel).to_contain_text("CIBIL 550+")                         # Muthoot Housing's screening floor
    expect(panel).to_contain_text("Credit deviation confirmation required")
