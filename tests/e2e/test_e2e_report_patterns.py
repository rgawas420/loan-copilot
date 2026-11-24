"""E2E: report patterns in the web app (REPORT_PATTERNS_PROMPT.md, Stage 7). The server runs with REPORT_PATTERNS=on
and the blueprints approved over the admin API; the fake model answers like a model that follows its prompt (it writes
the seven sections and copies the app's tables and REPORT FIGURES). One customer case per main family is asked in New
Chat, and the partner sees the approved layout (including "What decides this case") and the figures the app filled.
An admin opens the Report patterns tab and previews a blueprint."""
import json
import re

import pytest
from playwright.sync_api import expect

from tests.e2e.conftest import ADMIN, Env, sign_in
from tests.system.harness import FakeOpenAI

# family -> (what the partner types, the profile a model reads from it)
CASES = {
    "home_loan": ("Salaried customer, monthly salary ₹1,45,000, needs a home loan of ₹98,00,000 for a flat in Pune. "
                  "CIBIL 845. Existing EMIs: None. Which banks should I approach?",
                  {"loan_type": "Home Loan", "employment": "Salaried", "monthly_income": "₹1,45,000",
                   "loan_amount": "₹98,00,000", "property_location": "Pune", "cibil": "845", "existing_emi": "None"}),
    "personal_loan": ("Salaried customer, monthly salary ₹85,000, needs a personal loan of ₹8,00,000 in Mumbai. CIBIL "
                      "760. Existing EMIs ₹12,000. Which banks should I approach?",
                      {"loan_type": "Personal Loan", "employment": "Salaried", "monthly_income": "₹85,000",
                       "loan_amount": "₹8,00,000", "job_location": "Mumbai", "cibil": "760", "existing_emi": "₹12,000"}),
    "lap": ("Self-employed business owner, monthly income ₹1,50,000, needs LAP of ₹60,00,000 against a property worth "
            "₹1,20,00,000 in Pune. CIBIL 750. Existing EMIs ₹20,000. Suggest lenders.",
            {"loan_type": "LAP", "employment": "Self-Employed Business", "monthly_income": "₹1,50,000",
             "loan_amount": "₹60,00,000", "property_value": "₹1,20,00,000", "property_location": "Pune", "cibil": "750",
             "existing_emi": "₹20,000"}),
    "business_loan": ("Self-employed trader, monthly income ₹2,00,000, needs a business loan of ₹30,00,000 in Nashik. "
                      "CIBIL 740. Existing EMIs: None. Which lenders should I approach?",
                      {"loan_type": "Business Loan", "employment": "Self-Employed Business", "monthly_income": "₹2,00,000",
                       "loan_amount": "₹30,00,000", "property_location": "Nashik", "cibil": "740", "existing_emi": "None"}),
    "vehicle": ("Salaried customer, salary ₹90,000 a month, wants a new car loan of ₹9,00,000 in Pune. CIBIL 780. "
                "Existing EMIs: None. Which banks should I approach?",
                {"loan_type": "New Car", "employment": "Salaried", "monthly_income": "₹90,000", "loan_amount": "₹9,00,000",
                 "property_location": "Pune", "cibil": "780", "existing_emi": "None"}),
}
HEADINGS = ("Case summary", "What decides this case", "Eligibility calculation", "Suitable lenders",
            "Documents required", "bankers", "Sources and verification status")


def _block(text: str, title: str) -> str:
    """A section of the prompt the app built: the text after its title line, up to the next section."""
    i = text.find(title)
    if i < 0:
        return ""
    body = text[text.index("\n", i) + 1:]
    return re.split(r"\n\n(?=[A-Z][A-Z ,'()/-]{6,}[:(])", body, maxsplit=1)[0].strip()


class ReportFake(FakeOpenAI):
    """Reads the profile out of the question, and writes the answer the prompt asks for: the seven sections, the
    profile table and the REPORT FIGURES copied exactly."""

    def reply(self, body) -> str:
        text = json.dumps(body.get("messages", []))
        if "structured customer profile" in text:
            question = body["messages"][-1]["content"]
            profile = next(p for q, p in CASES.values() if q[:40] in question)
            return json.dumps({**profile, "other": []})
        if body.get("stream") and "REPORT BLUEPRINT" in body["messages"][0]["content"]:
            user = body["messages"][-1]["content"]
            figures = _block(user, "REPORT FIGURES")
            table = _block(user, "CUSTOMER PROFILE TABLE")
            return "\n\n".join([
                "### Case summary", "**Indicative eligibility: see the calculation below**",
                "**Customer Profile**", table,
                "### What decides this case", "- Income proof: the latest statements settle it.",
                "- Property and credit checks: the lender's own checks settle them.",
                "### Eligibility calculation", figures,
                "### Suitable lenders", "The lenders below are matched by the app; each confirms its own policy.",
                "### Documents required", "- KYC: PAN, Aadhaar", "- Income: latest proofs",
                "### Pune bankers", "No RM is listed for this city yet.",
                "### Sources and verification status", "| Source | Used for | Status |\n|---|---|---|\n"
                "| Customer details | Profile | As stated by the partner, not yet verified with documents |"])
        return super().reply(body)


@pytest.fixture(scope="module")
def report_env():
    from tests.e2e import conftest
    real, conftest.FakeOpenAI = conftest.FakeOpenAI, ReportFake       # this server's model is the report writer
    try:
        e = Env(REPORT_PATTERNS="on")
    finally:
        conftest.FakeOpenAI = real
    try:
        assert e.api.post("/api/admin/report-patterns/sync").json()["added"]
        for b in e.api.get("/api/admin/report-patterns").json()["blueprints"]:
            assert e.api.post(f"/api/admin/report-patterns/{b['id']}/approve", json={"version": 1}).status_code == 200
        yield e
    finally:
        e.close()


@pytest.fixture
def report_page(chromium, report_env):
    """A fresh browser on this module's server (the shared new_page fixture is bound to the suite's default one)."""
    contexts = []

    def make():
        ctx = chromium.new_context(viewport={"width": 1280, "height": 800}, base_url=report_env.base)
        ctx.set_default_timeout(15_000)
        contexts.append(ctx)
        return ctx.new_page()
    yield make
    for c in contexts:
        c.close()


@pytest.mark.parametrize("family", sorted(CASES))
def test_a_customer_case_shows_the_approved_layout_and_the_apps_figures(report_env, report_page, family):
    page = report_page()
    sign_in(page, report_env.account(f"Report {family}"))
    report_env.fake.calls.clear()
    box = page.get_by_role("textbox", name="Ask anything")
    box.fill(CASES[family][0])
    box.press("Enter")
    answer = page.locator(".msg.assistant").last
    expect(answer).to_contain_text("Sources and verification status", timeout=60_000)
    for h in HEADINGS:
        expect(answer.get_by_role("heading", name=re.compile(re.escape(h), re.I)).first).to_be_visible()
    expect(answer.get_by_role("heading", name="Missing information")).to_have_count(0)
    prompt = next(c for c in reversed(report_env.fake.calls) if c.get("stream"))["messages"]
    assert "REPORT BLUEPRINT" in prompt[0]["content"]
    figures = _block(prompt[-1]["content"], "REPORT FIGURES")
    first = next(re.search(r"₹[\d,]+", l).group(0) for l in figures.splitlines() if re.search(r"₹[\d,]+", l))
    expect(answer).to_contain_text(first)                                # a figure the app filled, on screen
    expect(answer).not_to_contain_text("line the app could not confirm")  # the guards passed a compliant answer


def test_an_admin_previews_a_blueprint(report_env, report_page):
    page = report_page()
    sign_in(page, ADMIN)
    page.get_by_role("button", name="Admin console").first.click()
    page.get_by_role("button", name="Report patterns").click()
    expect(page.get_by_text("REPORT_PATTERNS:")).to_be_visible()
    expect(page.get_by_text("Home loan assessment report").first).to_be_visible()
    form = page.locator("form", has=page.get_by_role("heading", name="Preview on a made-up case"))
    form.get_by_label("Monthly income").fill("1,20,000")
    form.get_by_label("Loan amount").fill("50 lakh")
    form.get_by_role("button", name="Preview").click()
    expect(form.get_by_text(re.compile(r"about \d+ of \d+ tokens"))).to_be_visible()
    expect(form.get_by_text("FOIR at assumed limits", exact=True)).to_be_visible()
