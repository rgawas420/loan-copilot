"""E2E: what a partner does in the web app, from sign-in to a lender result, chat, Document Chat, themes, a phone and
the Free-plan limit. Includes the UAT findings of 2026-11-23 (status names, follow-ups, the estimate step, the
Document Chat note) so they stay fixed."""
import re

from playwright.sync_api import expect

from tests.e2e.conftest import PASSWORD, answer_all, sign_in, user_menu

SANCTION = ("SANCTION LETTER (TEST)\nBorrower: Rahul Test\nLender: Sample Lender A\nLoan amount: Rs 45,00,000\n"
            "Rate of interest: 8.75% p.a. floating\nTenure: 240 months\nProcessing fee: 0.5% of the loan amount plus GST\n")


def test_sign_in_page(env, new_page):
    page = new_page()
    page.goto("/sign-in")
    expect(page.get_by_text("Sign-up is closed. Ask an administrator for an account.")).to_be_visible()
    page.get_by_label("Email address").fill(env.account("Wrong Password"))
    page.get_by_label("Password").fill("not-the-password")
    page.get_by_role("button", name="Continue").click()
    expect(page.get_by_role("alert")).not_to_be_empty()
    expect(page.get_by_role("heading", name="How can I help you?")).to_have_count(0)


def test_a_home_loan_case_from_questions_to_lender_result(env, new_page):
    page = new_page()
    sign_in(page, env.account("Case Partner"))
    page.get_by_role("button", name="Home Loan", exact=True).click()
    expect(page.locator(".msg.kind-question .q-text").last).to_have_text("How much loan does the customer require?")
    expect(page.get_by_text("Needed to match lenders").last).to_be_visible()

    box = page.locator("#composer-input")                                    # a wrong answer is explained, inline
    box.fill("a lot")
    box.press("Enter")
    expect(page.get_by_text("This answer needs a change.")).to_be_visible()
    expect(page.get_by_text("Enter an amount, e.g. 12.5 lakh, 1.2 cr or 45,000.")).to_be_visible()

    assert answer_all(page) >= 25
    page.get_by_role("button", name=re.compile("^Case sheet")).click()
    expect(page.get_by_text(re.compile(r"(\d+) of \1 answered"))).to_be_visible()
    page.keyboard.press("Escape")

    page.get_by_role("button", name="Find suitable banks").click()
    result = page.get_by_role("region", name="Recommendation")
    expect(result).to_be_visible(timeout=30_000)
    expect(result.get_by_text("Policy Match: meets the lender's loaded rules")).to_be_visible()
    expect(result).to_contain_text("is the best fit under the structured rules: Policy Match.")
    expect(result).to_contain_text("UM-SAMPLE-A01")
    expect(result).to_contain_text("₹1,09,46,992")
    expect(result).to_contain_text("Indicative only. Not a sanction.")
    expect(page.get_by_role("heading", name="Home Loan · Sample Lender A")).to_be_visible()

    result.get_by_text("How I decided").click()
    expect(result).to_contain_text("General eligibility estimate (FOIR 55%, 8.75% for 25 yrs, app assumptions)")
    expect(result).to_contain_text("each lender's maximum below uses its own rules")
    assert "Strong Match" not in result.inner_text()                        # one name per status (UAT issue 1)

    expect(page.get_by_role("button", name="What could change this result?")).to_be_visible()     # UAT issue 2
    expect(page.get_by_role("button", name="What would make this a Policy Match?")).to_have_count(0)


def test_a_question_is_answered_edited_and_the_chat_managed(env, new_page):
    page = new_page()
    sign_in(page, env.account("Chat Partner"))
    box = page.get_by_role("textbox", name="Ask anything")
    box.fill("What LTV does Sample Lender A give for home loans?")
    box.press("Enter")
    answer = page.locator(".msg.assistant").last
    expect(answer).to_contain_text("Sample Lender A offers home loans up to 80%")
    expect(answer).not_to_contain_text("[S1]")                               # source markers are for admins only
    expect(page.get_by_role("heading", name="What LTV does Sample Lender A give for home loans?")).to_be_visible()

    page.locator(".msg.user").last.hover()
    page.get_by_role("button", name="Edit question").click()
    page.keyboard.press("Control+A")
    page.keyboard.type("What CIBIL does Sample Lender A need?")
    page.locator(".msg.user").get_by_role("button", name="Send").click()
    expect(page.get_by_role("heading", name="What CIBIL does Sample Lender A need?")).to_be_visible()
    expect(page.locator(".msg.user")).to_have_count(1)                       # the question was replaced, not added

    title = "What CIBIL does Sample Lender A need?"
    nav = page.get_by_role("navigation", name="Chats")
    nav.get_by_role("button", name=f"Options for {title}").click()
    page.get_by_role("menuitem", name="Pin").click()
    expect(nav.get_by_text("Pinned")).to_be_visible()

    nav.get_by_role("button", name=f"Options for {title}").click()
    page.get_by_role("menuitem", name="Rename").click()
    page.keyboard.press("Control+A")
    page.keyboard.type("CIBIL question")
    page.keyboard.press("Enter")
    expect(nav.get_by_role("link", name="CIBIL question")).to_be_visible()

    nav.get_by_role("button", name="Options for CIBIL question").click()
    page.get_by_role("menuitem", name="Archive").click()
    expect(nav.get_by_role("link", name="CIBIL question")).to_have_count(0)
    nav.get_by_role("button", name="Archived chats").click()
    expect(nav.get_by_role("link", name="CIBIL question")).to_be_visible()
    nav.get_by_role("button", name="Options for CIBIL question").click()
    page.get_by_role("menuitem", name="Unarchive").click()
    nav.get_by_role("button", name="Archived chats").click()
    expect(nav.get_by_role("link", name="CIBIL question")).to_be_visible()

    nav.get_by_role("button", name="Options for CIBIL question").click()
    page.get_by_role("menuitem", name="Delete").click()
    expect(nav.get_by_text('Delete “CIBIL question”?')).to_be_visible()      # asked in the page, not a pop-up
    nav.get_by_role("button", name="Delete", exact=True).click()
    expect(nav.get_by_role("link", name="CIBIL question")).to_have_count(0)


def test_document_chat_answers_from_an_upload_and_gives_a_pdf_report(env, new_page):
    page = new_page()
    sign_in(page, env.account("Doc Partner"))
    page.get_by_role("button", name="Document Chat").click()
    note = page.locator(".doc-privacy")
    expect(note).to_contain_text("Files are read on our server and are temporary")
    assert note.locator(":scope > span").count() == 1                       # one sentence, not columns (UAT issue 4)
    box = note.bounding_box()
    assert box["height"] < 80, box                                           # three columns made it ~4 lines tall

    page.locator("input[type=file]").first.set_input_files(
        {"name": "sanction-letter-test.txt", "mimeType": "text/plain", "buffer": SANCTION.encode()})
    # the file is read by the server's worker first; the question can be sent once it is ready
    expect(page.get_by_role("button", name="sanction-letter-test.txt, ready: show details")).to_be_visible(timeout=60_000)
    ask = page.get_by_role("textbox", name="Ask about your documents")
    ask.fill("What is the processing fee?")
    ask.press("Enter")
    answer = page.locator(".msg.assistant").last
    expect(answer).to_contain_text("Sample Lender A", timeout=30_000)
    # the fake model's figures are not in the letter: the app says so under the answer
    expect(page.get_by_text(re.compile("Check these figures against the document"))).to_be_visible()

    with page.expect_download() as d:
        page.get_by_role("button", name="Download as PDF report").last.click()
    pdf = d.value
    assert pdf.suggested_filename.lower().endswith(".pdf")
    with open(pdf.path(), "rb") as f:
        assert f.read(5) == b"%PDF-"


def test_the_theme_choice_is_kept_after_a_reload(env, new_page):
    page = new_page()
    sign_in(page, env.account("Theme Partner"))
    user_menu(page, "Theme Partner")
    page.get_by_role("menuitemradio", name="Dark theme").click()
    expect(page.locator("html")).to_have_attribute("data-theme", "dark")
    page.reload()
    expect(page.locator("html")).to_have_attribute("data-theme", "dark")
    user_menu(page, "Theme Partner")
    page.get_by_role("menuitemradio", name="System theme").click()
    expect(page.locator("html")).not_to_have_attribute("data-theme", "dark")


def test_on_a_phone_nothing_scrolls_sideways(env, new_page):
    page = new_page(viewport=(390, 844))
    sign_in(page, env.account("Phone Partner"))
    assert page.evaluate("document.documentElement.scrollWidth") <= 390
    expect(page.get_by_role("button", name="Open sidebar")).to_be_visible()
    page.get_by_role("button", name="Home Loan", exact=True).click()
    answer_all(page)
    page.get_by_role("button", name="Find suitable banks").click()
    expect(page.get_by_role("region", name="Recommendation")).to_be_visible(timeout=30_000)
    page.get_by_text("Compare all 2 programs checked").click()
    assert page.evaluate("document.documentElement.scrollWidth") <= 390


def test_the_free_plan_limit_is_explained(env, new_page):
    page = new_page()
    sign_in(page, env.account("Free Partner", free=True))
    box = page.get_by_role("textbox", name="Ask anything")
    box.fill("What LTV does Sample Lender A give?")
    box.press("Enter")
    expect(page.locator(".msg.assistant").last).to_contain_text("Sample Lender A")
    # Free allows 10,000 tokens: the card says the allowance is used up, or that this request would not fit in what is
    # left (which one depends on how much the earlier answers used)
    limit = page.get_by_text(re.compile("You've reached your AI usage limit for this billing period"
                                        "|Not enough of your AI allowance is left for this request"))

    def finished():          # the answer's actions appear when it is complete; until then Enter does not send
        expect(page.locator(".msg.assistant").last.get_by_role("button", name="Copy")
               .or_(limit)).to_be_visible(timeout=30_000)
    composer = page.locator("#composer-input")
    finished()
    for q in ("And what CIBIL does it need?", "What is its processing fee?", "What tenure does it allow?"):
        if limit.count():
            break
        users = page.locator(".msg.user").count()
        composer.fill(q)
        composer.press("Enter")
        expect(page.locator(".msg.user")).to_have_count(users + 1)           # it was sent
        finished()
    expect(limit).to_be_visible()
    expect(page.get_by_role("button", name="View usage")).to_be_visible()
    expect(page.get_by_role("button", name=re.compile("Free .*%"))).to_be_visible()   # the meter shows the plan
