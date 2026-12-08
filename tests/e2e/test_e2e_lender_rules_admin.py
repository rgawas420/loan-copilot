"""E2E: Admin > Lender rules (LENDER_RULES, Stage 5) in the web app on its own server. An admin loads the starter
drafts, approves the HL OD list and rule, tries a case against the active rules, edits a draft rule's condition and
reads the runs. At 390 px, light and dark, the rules list and an open rule do not scroll sideways; screenshots are
kept for review."""
import os
import re
import tempfile
from pathlib import Path

import pytest
from playwright.sync_api import expect

from tests.e2e.conftest import FAILURES, Env, sign_in

SHOTS = Path(os.environ.get("UME2E_SHOTS") or tempfile.gettempdir()) / "ume2e-lender-rules"


@pytest.fixture(scope="module")
def env():
    e = Env(LENDER_RULES="admin")
    yield e
    e.close()


@pytest.fixture
def pages(chromium, request):
    contexts, made = [], []

    def make(env, viewport=(1280, 900), scheme="light"):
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


def _open(page, env, name):
    sign_in(page, env.account(name, role="admin"))
    page.goto("/#/admin/lender_rules")
    expect(page.get_by_role("tab", name="Rules")).to_be_visible()


def _seeded(page):
    add = page.get_by_role("button", name="Add them as drafts")
    if add.count():
        add.click()
    expect(page.locator(".lr-table")).to_contain_text("HL_OD")


def _approve(page, key):
    page.locator(".lr-table tr", has_text=key).get_by_role("button", name="Open").click()
    detail = page.locator(".lr-detail")
    detail.get_by_role("button", name="Approve").click()
    page.get_by_role("alertdialog").get_by_role("button", name="Yes").click()
    expect(detail.locator(".ai-chip").first).to_have_text("Active")
    detail.get_by_role("button", name="Close").click()


def test_seed_approve_try_and_runs(env, pages):
    page = pages(env)
    _open(page, env, "Rules Admin")
    expect(page.get_by_text("Mode: admin.")).to_be_visible()
    _seeded(page)
    expect(page.get_by_text(re.compile(r"drafts? waiting for approval"))).to_be_visible()
    page.get_by_role("tab", name="Lender lists").click()
    _approve(page, "HL_OD")
    expect(page.locator(".lr-table tr", has_text="HL_OD")).to_contain_text("Active v1")
    page.get_by_role("tab", name="Rules").click()
    _approve(page, "HL_OD")
    page.get_by_role("tab", name="Try a case").click()
    page.get_by_label("Loan type", exact=True).select_option("Home Loan")
    page.get_by_label("Home Loan overdraft", exact=True).select_option("Yes")
    page.get_by_role("checkbox", name=re.compile("Use the drafts")).uncheck()
    page.get_by_role("button", name="Screen this case").click()
    res = page.get_by_role("region", name="Screening result")
    expect(res).to_contain_text("Result (active rules)")
    expect(res).to_contain_text("Matched")
    expect(res).to_contain_text("Bank of Baroda")
    res.locator("details.scr-lender", has_text="Bank of Baroda").locator("summary").click()
    expect(res).to_contain_text("Home Loan overdraft wanted: Yes")
    expect(res).to_contain_text("Indicative only. The lender makes the final decision.")
    page.get_by_role("tab", name="Runs").click()
    expect(page.get_by_text("No screenings yet")).to_be_visible()           # trying a case is never logged


def test_edit_a_draft_condition(env, pages):
    page = pages(env)
    _open(page, env, "Rules Editor")
    _seeded(page)
    page.locator(".lr-table tr", has_text="CIBIL_750_CLEAN").get_by_role("button", name="Open").click()
    detail = page.locator(".lr-detail")
    value = detail.locator(".lr-cond").first.get_by_label("Value")
    expect(value).to_have_value("750")
    value.fill("760")
    detail.get_by_role("button", name="Save draft").click()
    detail.locator("details.lr-json summary").click()
    expect(detail.locator("pre")).to_contain_text('"value": 760')
    # add a condition and save: it is kept in the group
    detail.get_by_role("button", name="Condition").first.click()
    detail.get_by_role("button", name="Save draft").click()
    expect(detail.get_by_role("alert")).to_have_count(0)


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_phone_width(env, pages, scheme):
    SHOTS.mkdir(parents=True, exist_ok=True)
    page = pages(env, viewport=(390, 844), scheme=scheme)
    _open(page, env, f"Rules Phone {scheme}")
    _seeded(page)
    page.screenshot(path=str(SHOTS / f"{scheme}-rules.png"), full_page=True)
    assert page.evaluate("document.documentElement.scrollWidth") <= 390
    page.locator(".lr-table tr", has_text="ADVERSE_CREDIT").get_by_role("button", name="Open").click()
    expect(page.locator(".lr-detail .lr-group").first).to_be_visible()
    page.locator(".lr-detail .lr-group").first.scroll_into_view_if_needed()
    page.screenshot(path=str(SHOTS / f"{scheme}-rule.png"), full_page=True)
    width = page.evaluate("document.documentElement.scrollWidth")
    assert width <= 390, f"the page scrolls sideways at 390 px ({width} px wide)"
