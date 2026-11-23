"""E2E: the 21-point loan checklist in the web app (LOAN_CHECKLIST=on), on its own server: the start-screen card, a
case begun from it reaching a recommendation, the Checklist tab from the header and from the result link, switching
lenders, Compare lenders, a "Details to ask" item put in the chat box and answered, the bottom sheet at phone width,
and another partner's chat refused. The shared E2E server has the switch off: there the card and tab do not show."""
import re

import pytest
from playwright.sync_api import expect

from tests.e2e.conftest import FAILURES, Env, current_question, sign_in

# question fragment -> answer, for the checklist flow (read from the screen one question at a time)
CHECKLIST_HOME_LOAN = [
    ("customer profile", "Salaried"), ("customer's age", "34"), ("For how many months", "240"),
    ("How much loan", "45 lakh"), ("purpose of the Home Loan", "Resale"), ("residential PIN", "411001"),
    ("property PIN", "411001"), ("ownership proof", "Residence"), ("CIBIL score", "780"),
    ("current overdue or DPD", "No"), ("settled or written off", "No"), ("overdue or bounced", "0"),
    ("enquiries", "Do Not Know"), ("total monthly EMI", "0"), ("monthly gross salary", "1,80,000"),
    ("net/in-hand salary", "1,50,000"), ("towards credit cards", "0"), ("current company (years)", "5"),
    ("total work experience", "6"), ("months of salary credits", "6"), ("salary paid", "Bank Transfer"),
    ("type of property", "Flat"), ("Ready Possession or Under", "Ready Possession"), ("RERA", "No"),
    ("legal category", "NA"), ("self-occupied, rented or vacant", "Self-occupied"),
    ("agreement/purchase value", "70 lakh"), ("own contribution", "25 lakh"), ("market value", "Do Not Know"),
    ("company/employer", "Infosys"), ("kind of company", "Listed company"),
]


@pytest.fixture(scope="module")
def cl_env():
    e = Env(LOAN_CHECKLIST="on")
    yield e
    e.close()


@pytest.fixture
def cl_page(chromium, cl_env, request):
    """Like new_page, on the checklist server; a failing test's pages are saved as screenshots."""
    contexts, pages = [], []

    def make(viewport=(1280, 800)):
        ctx = chromium.new_context(viewport={"width": viewport[0], "height": viewport[1]}, base_url=cl_env.base)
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


def _answer_all(page, limit=60):
    find = page.get_by_role("button", name="Find suitable banks")
    for _ in range(limit):
        if find.count() and find.first.is_visible():
            return
        q = current_question(page)
        value = next((v for frag, v in CHECKLIST_HOME_LOAN if frag.lower() in q.lower()), None)
        assert value is not None, f"no answer prepared for: {q}"
        before = page.locator(".msg.kind-question").count()
        box = page.locator("#composer-input")
        box.fill(value)
        box.press("Enter")
        confirm = page.get_by_role("button", name=re.compile("is correct$"))
        page.wait_for_function(
            "([n]) => document.querySelectorAll('.msg.kind-question').length > n || "
            "[...document.querySelectorAll('button')].some(b => /^Find suitable banks$|is correct$/.test(b.textContent.trim()))",
            arg=[before])
        if confirm.count():
            confirm.last.click()
    raise AssertionError(f"still asking after {limit} answers")


def test_a_case_from_the_start_card_to_the_checklist_tab(cl_env, cl_page):
    page = cl_page()
    sign_in(page, cl_env.account("Checklist Partner"))
    card = page.get_by_role("button", name=re.compile("^Loan checklist"))
    expect(card).to_be_visible()
    card.click()
    panel = page.get_by_role("complementary", name="Loan checklist")
    expect(panel).to_contain_text("Pick the loan type in the chat")
    expect(page.get_by_role("button", name="Home Loan", exact=True)).to_be_focused()
    page.keyboard.press("Enter")
    expect(page.locator(".q-heading").last).to_have_text(re.compile(r"^\d+ of 21 · ", re.I))
    expect(panel.get_by_role("tab", name="Checklist")).to_have_attribute("aria-selected", "true")

    _answer_all(page)
    expect(panel.get_by_role("region", name="Details to ask")).to_be_visible()      # once every question is answered
    page.get_by_role("button", name="Find suitable banks").click()
    result = page.get_by_role("region", name="Recommendation")
    expect(result).to_be_visible(timeout=30_000)
    expect(result).to_contain_text("Indicative only. Not a sanction.")

    page.get_by_role("button", name="Close checklist").click()
    link = page.get_by_role("button", name=re.compile(r"^Open the (21-point )?checklist"))
    link.click()                                                                    # from the result link
    expect(panel).to_be_visible()
    expect(panel.get_by_text(re.compile(r"\d+ of \d+ met"))).to_be_visible()
    header = page.get_by_role("button", name=re.compile(r"^Checklist"))             # the header button's count
    expect(header.first).to_contain_text(re.compile(r"\d+/\d+"))

    picker = panel.get_by_label("Lender")                                           # switching lenders
    names = picker.locator("option").all_inner_texts()
    if len(names) > 1:
        picker.select_option(index=1)
        panel.get_by_role("button", name="Compare lenders").click()
        expect(panel.get_by_role("region", name="Compare lenders")).to_be_visible()
        panel.get_by_role("button", name="One lender").click()

    tablist = panel.get_by_role("tablist", name="Case panel")                       # keyboard: arrow keys
    tablist.get_by_role("tab", name=re.compile("^Checklist")).focus()
    page.keyboard.press("ArrowLeft")
    expect(page.get_by_role("complementary", name="Case sheet")).to_be_visible()
    expect(page.get_by_role("tab", name="Case sheet")).to_be_focused()


def test_details_to_ask_go_into_the_chat_box_and_are_answered(cl_env, cl_page):
    page = cl_page()
    sign_in(page, cl_env.account("Ask Partner"))
    page.get_by_role("button", name="Home Loan", exact=True).click()
    _answer_all(page)
    page.get_by_role("button", name=re.compile(r"^Checklist")).first.click()
    panel = page.get_by_role("complementary", name="Loan checklist")
    asks = panel.get_by_role("region", name="Details to ask").get_by_role("button")
    expect(asks.first).to_be_visible()
    text = asks.first.inner_text()
    asks.first.click()
    expect(page.locator("#composer-input")).to_have_value(text)
    cl_env.fake.calls.clear()
    page.locator("#composer-input").fill("What is still pending?")
    page.locator("#composer-input").press("Enter")
    expect(page.locator(".msg.assistant").last).to_contain_text("Still to confirm for this case")
    assert not [c for c in cl_env.fake.calls if c.get("stream")]                   # answered without the model


def test_the_checklist_is_a_bottom_sheet_on_a_phone(cl_env, cl_page):
    page = cl_page(viewport=(390, 844))
    sign_in(page, cl_env.account("Phone Partner"))
    page.get_by_role("button", name="Home Loan", exact=True).click()
    expect(page.locator(".q-heading").last).to_be_visible()
    page.get_by_role("button", name="Chat options").click()
    page.get_by_role("menuitem", name=re.compile("^Checklist")).click()
    panel = page.get_by_role("complementary", name="Loan checklist")
    expect(panel).to_be_visible()
    box = panel.bounding_box()
    assert box["width"] >= 380 and box["y"] > 0 and box["y"] + box["height"] >= 840     # full width, from the bottom
    expect(page.get_by_role("button", name="Close checklist")).to_be_focused()


def test_another_partners_case_checklist_is_refused(cl_env, cl_page):
    owner, other = cl_page(), cl_page()
    sign_in(owner, cl_env.account("Owner Partner"))
    owner.get_by_role("button", name="Home Loan", exact=True).click()
    expect(owner).to_have_url(re.compile(r"#/c/"))
    cid = owner.url.split("#/c/")[1]
    sign_in(other, cl_env.account("Other Partner"))
    r = other.request.get(f"/api/conversations/{cid}/cases/any/checklist")
    assert r.status == 404


def test_with_the_switch_off_there_is_no_card_or_tab(env, new_page):
    page = new_page()
    sign_in(page, env.account("No Checklist Partner"))
    expect(page.get_by_role("button", name=re.compile("^Loan checklist"))).to_have_count(0)
    page.get_by_role("button", name="Home Loan", exact=True).click()
    expect(page.locator(".msg.kind-question .q-text").last).to_be_visible()
    expect(page.get_by_role("button", name=re.compile(r"^Checklist"))).to_have_count(0)
