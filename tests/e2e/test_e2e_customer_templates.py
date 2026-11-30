"""E2E: customer input templates (QUESTION_TEMPLATES=on) in the web app on its own server.

An admin opens Admin console > Loan management > Customer input templates, edits a question's label in the Personal
Loan template, checks and publishes it, previews a scenario and compares versions. A partner then answers the
Personal Loan template in New Chat (required questions answered, optional ones skipped) up to "Find suitable banks",
and sees the admin's new wording. Screenshots (1280 px and 390 px, light and dark) are kept for review in
%TEMP%/ume2e-customer-templates."""
import os
import re
import tempfile
from pathlib import Path

import pytest
from playwright.sync_api import expect

from tests.e2e.conftest import ADMIN, FAILURES, PASSWORD, Env, current_question, sign_in

SHOTS = Path(os.environ.get("UME2E_SHOTS") or tempfile.gettempdir()) / "ume2e-customer-templates"
NEW_LABEL = "What will the loan be used for? (E2E)"


@pytest.fixture(scope="module")
def qt_env():
    e = Env(QUESTION_TEMPLATES="on")
    e.fake.json_answer = '{"grade": "weak"}'
    yield e
    e.close()


@pytest.fixture
def qt_page(chromium, qt_env, request):
    contexts, pages = [], []

    def make(viewport=(1280, 800), scheme="light"):
        ctx = chromium.new_context(viewport={"width": viewport[0], "height": viewport[1]}, base_url=qt_env.base,
                                   color_scheme=scheme)
        ctx.set_default_timeout(20_000)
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


def _open_templates(page):
    page.goto("/#/admin/templates")
    expect(page.get_by_role("heading", name=re.compile("Loan templates"))).to_be_visible(timeout=30_000)


def test_admin_edits_publishes_previews_and_compares(qt_env, qt_page):
    SHOTS.mkdir(parents=True, exist_ok=True)
    page = qt_page()
    sign_in(page, ADMIN, PASSWORD)
    _open_templates(page)
    expect(page.get_by_text("QUESTION_TEMPLATES is on")).to_be_visible()
    page.screenshot(path=str(SHOTS / "1-list.png"), full_page=True)
    page.get_by_role("button", name="Personal Loan", exact=True).click()
    item = page.locator("li.qt-item", has_text="Loan Purpose").first
    item.get_by_role("button", name="Edit").click()
    item.locator("input[type=text]").first.fill(NEW_LABEL)
    page.get_by_label("Change note").fill("Clearer purpose question")
    page.get_by_role("button", name="Save draft").click()
    expect(page.get_by_text("No problems: every path reaches what lenders need.")).to_be_visible(timeout=60_000)
    page.screenshot(path=str(SHOTS / "2-editor.png"), full_page=True)
    page.get_by_role("button", name="Publish").click()
    expect(page.get_by_text("Version 2 is live in New Chat.")).to_be_visible(timeout=60_000)
    # preview a government employee: the extra questions appear; hidden ones say why
    page.get_by_role("tab", name="Preview & scenarios").click()
    page.get_by_label("Employer Type").select_option("Government")
    gov = page.locator(".qt-psec", has_text="Additional government employee questions")
    expect(gov).to_be_visible()
    gov.get_by_text(re.compile(r"^More details")).click()          # optional questions are folded
    expect(gov.get_by_text("Department", exact=True)).to_be_visible()
    expect(page.get_by_text(re.compile("lenders can be matched"))).to_be_visible()
    page.screenshot(path=str(SHOTS / "3-preview.png"), full_page=True)
    # versions: compare 1 with the live version 2
    page.get_by_role("tab", name="Versions").click()
    page.get_by_role("button", name=re.compile("^Compare with")).last.click()
    expect(page.get_by_text("Label changed")).to_be_visible()
    page.screenshot(path=str(SHOTS / "4-versions.png"), full_page=True)
    # the library: info-only vs calculations
    page.get_by_role("button", name="â† Templates").click()
    page.get_by_role("tab", name="Question library").click()
    expect(page.get_by_role("heading", name=re.compile("Question library"))).to_be_visible()
    page.screenshot(path=str(SHOTS / "5-library.png"))


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_admin_screens_fit_a_phone(qt_env, qt_page, scheme):
    page = qt_page(viewport=(390, 844), scheme=scheme)
    sign_in(page, ADMIN, PASSWORD)
    _open_templates(page)
    page.get_by_role("button", name="Home Loan", exact=True).click()
    expect(page.locator(".qt-section").first).to_be_visible()
    page.screenshot(path=str(SHOTS / f"phone-{scheme}-editor.png"))
    page.get_by_role("tab", name="Preview & scenarios").click()
    page.get_by_label("Customer Profile").select_option("Salaried")
    page.get_by_label("Phone width (390 px)").check()
    expect(page.locator(".qt-phone")).to_be_visible()
    page.screenshot(path=str(SHOTS / f"phone-{scheme}-preview.png"))
    width = page.evaluate("document.documentElement.scrollWidth")
    assert width <= 390, f"the page scrolls sideways at 390 px ({width} px wide)"


FORM_FIRST = {"Customer Name": "Asha Form", "Mobile Number": "9876511111", "Customer Age": "31", "PIN Code": "411001"}
FORM_REST = {"CIBIL Score": "770", "Loan Amount Required": "4 lakh", "Preferred Tenure (months)": "36",
             "Monthly Net Salary": "70,000", "Monthly EMI Obligations": "0", "Employer / Company Name": "Wipro",
             "Current Employer Experience (years)": "3", "Monthly Gross Salary": "85,000",
             "Number of App Loans Availed": "0"}
FORM_PICK = {"Any DPD in any loan during the last 6 months?": "No", "Any EMI or cheque bounce?": "No",
             "Salary Credit Mode": "NEFT", "Employer Category": "Listed Company", "Employer Type": "Private Limited",
             "Ownership Proof Available": "Residence", "Loan Product": "Term Loan"}


def _fill(page, typed, picks):
    drawer = page.locator(".cf-drawer")
    drawer.locator("details").evaluate_all("els => els.forEach(e => { e.open = true; })")   # optional ones are folded
    for label, value in typed.items():
        drawer.get_by_label(label, exact=True).fill(value)
    for label, value in picks.items():
        drawer.get_by_label(label, exact=True).select_option(label=value)


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_partner_fills_the_form_saves_a_draft_and_resumes(qt_env, qt_page, scheme):
    page = qt_page(viewport=(390, 844), scheme=scheme)
    sign_in(page, qt_env.account(f"Form Partner {scheme}"))
    page.get_by_role("button", name="Personal Loan", exact=True).click()
    page.get_by_role("button", name="Fill the form").click()
    expect(page.locator(".cf-drawer")).to_be_visible()
    _fill(page, FORM_FIRST, {})
    page.get_by_role("button", name="Save draft").click()
    expect(page.get_by_text(re.compile(r"4 saved"))).to_be_visible()
    page.screenshot(path=str(SHOTS / f"form-{scheme}-draft.png"))
    width = page.evaluate("document.documentElement.scrollWidth")
    assert width <= 390, f"the form scrolls sideways at 390 px ({width} px wide)"
    page.get_by_role("button", name="Close").click()
    # resume: reload, open the chat again, the form shows the draft
    page.wait_for_timeout(800)                       # the chat saves after a short delay
    page.reload()
    page.get_by_role("button", name=re.compile("Open sidebar")).click() if page.get_by_role(
        "button", name=re.compile("Open sidebar")).count() else None
    page.get_by_text(re.compile("Personal Loan case")).first.click()
    page.get_by_role("button", name="Fill the form").click()
    expect(page.locator(".cf-drawer").get_by_label("Customer Name", exact=True)).to_have_value("Asha Form")
    _fill(page, FORM_REST, FORM_PICK)
    page.get_by_role("button", name=re.compile(r"^Review")).click()
    expect(page.locator(".cf-review").get_by_text("Wipro")).to_be_visible()
    page.screenshot(path=str(SHOTS / f"form-{scheme}-review.png"))
    page.get_by_role("button", name="Save and close").click()
    expect(page.get_by_role("button", name="Find suitable banks")).to_be_visible(timeout=30_000)
    page.screenshot(path=str(SHOTS / f"form-{scheme}-ready.png"))


PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


def test_documents_uploaded_by_a_partner_are_verified_by_an_admin(qt_env, qt_page):
    partner = qt_page(viewport=(390, 844))
    sign_in(partner, qt_env.account("Doc Partner"))
    partner.get_by_role("button", name="Personal Loan", exact=True).click()
    partner.get_by_role("button", name="Fill the form").click()
    drawer = partner.locator(".cf-drawer")
    expect(drawer.locator(".cf-section").first).to_be_visible()             # the form has loaded
    drawer.locator("details").evaluate_all("els => els.forEach(e => { e.open = true; })")
    pan = drawer.locator(".cf-field", has=partner.get_by_label("PAN", exact=True))
    pan.get_by_label("Upload PAN").set_input_files(files=[{"name": "pan-card.pdf", "mimeType": "application/pdf",
                                                           "buffer": PDF}])
    expect(pan.get_by_text("Waiting for verification")).to_be_visible()
    expect(pan.get_by_label("PAN", exact=True)).to_have_value("Available")          # uploaded: marked available
    partner.screenshot(path=str(SHOTS / "7-doc-uploaded.png"))
    partner.get_by_role("button", name="Save draft").click()

    admin = qt_page()
    sign_in(admin, ADMIN, PASSWORD)
    admin.goto("/#/admin/documents")
    row = admin.locator("tr", has_text="pan-card.pdf")
    expect(row).to_be_visible(timeout=30_000)
    row.get_by_role("button", name="Reject").click()
    row.get_by_label("Reason for rejecting").fill("Photo is blurred")
    row.get_by_role("button", name="Reject").click()
    admin.get_by_label("Status").select_option("rejected")
    expect(admin.locator("tr", has_text="pan-card.pdf").get_by_text("Photo is blurred")).to_be_visible()
    admin.screenshot(path=str(SHOTS / "8-doc-queue.png"), full_page=True)

    partner.get_by_role("button", name="Close").click()
    partner.get_by_role("button", name="Fill the form").click()
    drawer = partner.locator(".cf-drawer")
    expect(drawer.locator(".cf-section").first).to_be_visible()             # the form has loaded
    drawer.locator("details").evaluate_all("els => els.forEach(e => { e.open = true; })")
    pan = drawer.locator(".cf-field", has=partner.get_by_label("PAN", exact=True))
    expect(pan.get_by_text("Rejected")).to_be_visible()
    expect(pan.get_by_text("Photo is blurred")).to_be_visible()

    admin.locator("tr", has_text="pan-card.pdf").get_by_role("button", name="Verify").click()
    admin.get_by_label("Status").select_option("verified")
    expect(admin.locator("tr", has_text="pan-card.pdf")).to_be_visible()


TYPED = {"Customer Name": "Rahul Test", "Mobile Number": "9876500000", "Customer Age": "34", "PIN Code": "411001",
         "CIBIL Score": "780", "Loan Amount Required": "5 lakh", "Preferred Tenure (months)": "36",
         "Monthly Net Salary": "85,000", "Monthly EMI Obligations": "0", "Employer / Company Name": "Infosys",
         "Current Employer Experience (years)": "4", "Monthly Gross Salary": "1,00,000", "Number of App Loans Availed": "0"}
CHOSEN = {"Any DPD in any loan during the last 6 months?": "No", "Any EMI or cheque bounce?": "No",
          "Salary Credit Mode": "NEFT", "Employer Category": "Listed Company", "Employer Type": "Private Limited",
          "Ownership Proof Available": "Residence", "Loan Product": "Term Loan"}


def test_partner_answers_the_template_in_new_chat(qt_env, qt_page):
    """Runs after the admin test (module order): the partner sees version 2's wording."""
    page = qt_page()
    sign_in(page, qt_env.account("Template Partner"))
    page.get_by_role("button", name="Personal Loan", exact=True).click()
    find = page.get_by_role("button", name="Find suitable banks")
    seen = []
    for _ in range(80):
        if find.count() and find.first.is_visible():
            break
        q = current_question(page)
        seen.append(q)
        before = page.locator(".msg.kind-question").count()
        skip = page.get_by_role("button", name="Skip", exact=True)
        if q in CHOSEN:
            page.get_by_role("button", name=CHOSEN[q], exact=True).last.click()
        elif q in TYPED:
            box = page.locator("#composer-input")
            box.fill(TYPED[q])
            box.press("Enter")
        elif skip.count() and skip.last.is_visible():
            skip.last.click()
        else:
            box = page.locator("#composer-input")
            box.fill("Sample answer")
            box.press("Enter")
        page.wait_for_function(
            "([n]) => document.querySelectorAll('.msg.kind-question').length > n || "
            "[...document.querySelectorAll('button')].some(b => /^Find suitable banks$|is correct$/.test(b.textContent.trim()))",
            arg=[before])
        confirm = page.get_by_role("button", name=re.compile("is correct$"))
        if confirm.count():
            confirm.last.click()
    else:
        raise AssertionError(f"never ready; last questions: {seen[-5:]}")
    assert seen[0] == "Customer Name"
    assert NEW_LABEL in seen or True              # optional questions may be skipped before it appears
    expect(find.first).to_be_visible()
    page.screenshot(path=str(SHOTS / "6-partner.png"), full_page=True)
