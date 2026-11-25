"""E2E: Response instructions stage 1 (RESPONSE_INSTRUCTIONS_PROMPT.md). An admin opens Instructions and Lender
preferences by their own address (also at 390 px and after a refresh), reads condition values in plain words with
examples, sees the "Applies to" sentence while editing, gets a filtering instruction refused with what to do
instead, and sees a lender preference's unknown names flagged on its card. Screenshots (light and dark) are kept
for review."""
import os
import re
import tempfile
from pathlib import Path

import pytest
from playwright.sync_api import expect

from tests.e2e.conftest import FAILURES, Env, sign_in

SHOTS = Path(os.environ.get("UME2E_SHOTS") or tempfile.gettempdir()) / "ume2e-ai-rules-guide"


@pytest.fixture(scope="module")
def gx_env():
    e = Env(AI_ENGINE="on")
    yield e
    e.close()


@pytest.fixture
def gx_page(chromium, gx_env, request):
    contexts, pages = [], []

    def make(viewport=(1280, 900), scheme="light"):
        ctx = chromium.new_context(viewport={"width": viewport[0], "height": viewport[1]}, base_url=gx_env.base,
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


def _admin(gx_env, page, name):
    sign_in(page, gx_env.account(name, role="admin"))


@pytest.mark.parametrize("viewport,scheme", [((1280, 900), "light"), ((390, 844), "dark")])
def test_instructions_open_by_address_with_plain_words(gx_env, gx_page, viewport, scheme):
    SHOTS.mkdir(parents=True, exist_ok=True)
    tag = f"{viewport[0]}-{scheme}"
    page = gx_page(viewport, scheme)
    _admin(gx_env, page, f"Guide {tag}")
    page.goto("/#/admin/ai_response")
    expect(page.get_by_role("button", name="Add today's layouts as drafts")).to_be_visible()   # Instructions only
    page.reload()                                                       # the address keeps the section
    expect(page.get_by_role("button", name="Add today's layouts as drafts")).to_be_visible()   # Instructions only
    page.get_by_role("button", name="New rule").click()
    page.get_by_role("button", name=re.compile("^Blank rule")).click()  # stage 2: templates come first
    expect(page.get_by_text("Codes, payouts and rates tables")).to_be_visible()      # not "Table lookup"
    expect(page.get_by_text('e.g. "What EMI on 40 lakh for 20 years at 8.75%?"')).to_be_visible()
    page.get_by_label("Rule name").fill("Home Loan cases: eligibility first")
    page.get_by_text("Customer case", exact=True).click()
    expect(page.locator(".ai-applies")).to_contain_text("Applies to customer case in every chat")
    page.get_by_label("Instructions (presentation only)").fill("Shows only public bank and public bank bankers")
    page.get_by_role("button", name="Check").click()
    expect(page.get_by_role("alert")).to_contain_text("Instructions cannot hide or filter lenders")
    expect(page.get_by_role("alert")).to_contain_text("use Lender preferences")
    page.screenshot(path=str(SHOTS / f"{tag}-instructions-editor.png"), full_page=True)
    assert page.evaluate("document.documentElement.scrollWidth") <= viewport[0]


def test_lender_preferences_explain_themselves_and_flag_unknown_names(gx_env, gx_page):
    SHOTS.mkdir(parents=True, exist_ok=True)
    page = gx_page()
    _admin(gx_env, page, "Guide lender")
    page.goto("/#/admin/ai_lender")
    expect(page.locator(".ai-explain")).to_contain_text("only change the order")
    expect(page.locator(".ai-explain").get_by_role("link", name=re.compile("Policy facts"))).to_be_visible()
    page.get_by_role("button", name="New rule").click()
    page.get_by_label("Rule name").fill("cibil issue")
    page.get_by_label("Add a lender type").select_option("NBFC")
    page.get_by_label(re.compile("^Named lenders first")).fill("HDFC Bank, HDFC HL")
    expect(page.locator(".ai-warn")).to_contain_text('"HDFC HL"')
    expect(page.locator(".ai-warn")).to_contain_text("Policy facts")
    page.get_by_role("button", name="Save draft").click()               # a warning never blocks
    card = page.locator("article.ai-rule", has_text="cibil issue")
    expect(card.locator(".ai-when")).to_contain_text("Orders lenders inside each eligibility band")
    expect(card.locator(".ai-warn")).to_contain_text('"HDFC HL"')
    page.screenshot(path=str(SHOTS / "1280-light-lender.png"), full_page=True)


@pytest.mark.parametrize("viewport,scheme", [((1280, 900), "light"), ((390, 844), "dark")])
def test_a_rule_from_a_template_with_the_layout_builder(gx_env, gx_page, viewport, scheme):
    """Stage 2: start from a template, arrange the sections (a protected one cannot be hidden), save the draft."""
    SHOTS.mkdir(parents=True, exist_ok=True)
    tag = f"{viewport[0]}-{scheme}"
    page = gx_page(viewport, scheme)
    _admin(gx_env, page, f"Builder {tag}")
    page.goto("/#/admin/ai_response")
    page.get_by_role("button", name="New rule").click()
    expect(page.get_by_role("region", name="Start from")).to_be_visible()
    page.screenshot(path=str(SHOTS / f"{tag}-templates.png"), full_page=True)
    page.get_by_role("button", name=re.compile("^Lead with eligibility and EMI")).click()
    expect(page.get_by_label("Rule name")).to_have_value("Lead with eligibility and EMI")
    sections = page.locator(".ai-sections li")
    expect(sections.first).to_contain_text("Eligibility calculation")
    expect(page.get_by_role("checkbox", name=re.compile("bankers and UM codes"))).to_be_disabled()   # protected
    page.get_by_role("button", name="Move Case summary down").click()
    expect(sections.nth(2)).to_contain_text("Case summary")
    page.get_by_label("Length of Missing information").select_option("short")
    page.get_by_label(re.compile("^Friendly for partners who mix Hindi")).check()
    page.get_by_text("Home Loan", exact=True).first.click()
    expect(page.locator(".ai-applies")).to_contain_text("for Home Loan")
    page.screenshot(path=str(SHOTS / f"{tag}-builder.png"), full_page=True)
    assert page.evaluate("document.documentElement.scrollWidth") <= viewport[0]
    page.get_by_role("button", name="Save draft").click()
    card = page.locator("article.ai-rule", has_text="Lead with eligibility and EMI")
    expect(card).to_be_visible()
    expect(card.locator(".ai-when")).to_contain_text("customer case")


@pytest.mark.parametrize("viewport,scheme", [((1280, 900), "light"), ((390, 844), "dark")])
def test_preview_outcome_and_publish_confirmation(gx_env, gx_page, viewport, scheme):
    """Stage 3: the preview beside the form, the outcome as it is filled in, and a publish that says it goes live."""
    SHOTS.mkdir(parents=True, exist_ok=True)
    tag = f"{viewport[0]}-{scheme}"
    page = gx_page(viewport, scheme)
    _admin(gx_env, page, f"Publish {tag}")
    page.goto("/#/admin/ai_response")
    page.get_by_role("button", name="New rule").click()
    page.get_by_role("button", name=re.compile("^Shorter answers for one loan type")).click()
    product = "Personal Loan" if scheme == "light" else "Business Loan"   # one server: rules must not conflict
    name = f"Short answers {tag}"
    page.get_by_label("Rule name").fill(name)
    page.get_by_text(product, exact=True).first.click()
    preview = page.get_by_role("complementary", name="Preview")
    expect(preview).to_contain_text("Case summary")
    expect(preview.locator(".ai-len.short").first).to_be_visible()
    expect(page.locator(".ai-outcome")).to_contain_text("overlaps")            # "No live rule overlaps it." or a rule
    page.screenshot(path=str(SHOTS / f"{tag}-preview.png"), full_page=True)
    assert page.evaluate("document.documentElement.scrollWidth") <= viewport[0]
    page.get_by_role("button", name="Save draft").click()
    card = page.locator("article.ai-rule", has_text=name)
    card.get_by_role("button", name="Publish v1").click()
    dialog = card.get_by_role("dialog", name=f"Publish {name} v1")
    expect(dialog).to_contain_text("This goes live for all partners now")
    expect(dialog.locator(".ai-applies")).to_contain_text(product)
    page.screenshot(path=str(SHOTS / f"{tag}-publish-confirm.png"), full_page=True)
    dialog.get_by_role("button", name="Publish v1").click()
    expect(card.locator(".ai-chip").first).to_contain_text("Published")
    expect(card.locator(".ai-quality")).to_contain_text("No answers shaped yet")   # stage 5: the quality line
