"""E2E: admins and Support Managers in the web app. Disabling an account, the support conversation both ways, and
what a Support Manager can and cannot open."""
import re

from playwright.sync_api import expect

from tests.e2e.conftest import ADMIN, PASSWORD, sign_in


def test_an_admin_disables_and_enables_a_partner(env, new_page):
    email = env.account("Disabled Partner")
    admin = new_page()
    sign_in(admin, ADMIN)
    admin.get_by_role("button", name="Admin console").first.click()
    admin.get_by_role("button", name="Users", exact=True).click()
    row = admin.locator("tr", has_text=email)
    row.get_by_role("button", name="Disable").click()
    expect(row).to_contain_text("Disabled")

    partner = new_page()
    partner.goto("/sign-in")
    partner.get_by_label("Email address").fill(email)
    partner.get_by_label("Password").fill(PASSWORD)
    partner.get_by_role("button", name="Continue").click()
    expect(partner.get_by_role("alert")).to_contain_text("This account is deactivated. Contact the 9paisa team for help.")

    row.get_by_role("button", name="Enable").click()
    expect(row).to_contain_text("Active")
    sign_in(partner, email)


def test_a_support_request_is_answered_from_the_support_desk(env, new_page):
    partner_email = env.account("Helpdesk Partner")
    support_email = env.account("Desk Support", role="support_manager")
    partner = new_page()
    sign_in(partner, partner_email)
    partner.get_by_role("button", name="Help & Support").click()
    partner.get_by_role("button", name=re.compile("New conversation|Start a conversation")).first.click()
    partner.get_by_label("What is it about?").select_option(label="Loan eligibility")
    partner.get_by_label("Your message").fill("Does Sample Lender A accept a co-applicant's income?")
    partner.get_by_role("button", name="Send to support").click()
    expect(partner.get_by_text("Does Sample Lender A accept a co-applicant's income?").first).to_be_visible()

    desk = new_page()
    sign_in(desk, support_email)
    desk.get_by_role("button", name="Support desk").click()
    desk.get_by_text("Helpdesk Partner", exact=True).first.click()
    # the question shows in the list (hidden beside an open thread on this width) and in the thread
    expect(desk.locator("li", has_text="Does Sample Lender A accept a co-applicant's income?").last).to_be_visible()
    desk.get_by_role("textbox", name="Message").fill("Yes, when the co-applicant is a spouse or parent.")
    desk.get_by_role("button", name="Send", exact=True).click()
    expect(desk.locator("li", has_text="Yes, when the co-applicant is a spouse or parent.").last).to_be_visible()

    partner.reload()
    expect(partner.locator("li", has_text="Yes, when the co-applicant is a spouse or parent.").last).to_be_visible()


def test_a_support_manager_gets_the_desk_but_not_the_admin_console(env, new_page):
    page = new_page()
    sign_in(page, env.account("Only Support", role="support_manager"))
    expect(page.get_by_role("button", name="Support desk")).to_be_visible()
    expect(page.get_by_role("button", name="Admin console")).to_have_count(0)
    page.goto("/#/admin")
    expect(page.get_by_role("heading", name="How can I help you?")).to_be_visible()
    expect(page.get_by_text("Overview")).to_have_count(0)
