"""E2E: how a New Chat answer looks (2026-11-24 redesign). A table written the way models write it (no outer pipes,
one-dash delimiter row) renders as a table; headings, a numbered list and a calculation render; and the answer's
checks show as one line under it, never a stack of cards."""
import os
import tempfile
from pathlib import Path

from playwright.sync_api import expect

from tests.e2e.conftest import sign_in

ANSWER = """**MAS Financial Services** and **Axis Bank** fit this Business Loan case on their approved criteria [S1].

### Shortlist
Lender | Product | Key criteria | Customer meets?
|-|-|-|-|
MAS Financial Services [S1] | Business Loan | Minimum CIBIL 650 | **Yes**
Axis Bank [S1] | Business Loan | Minimum income ₹3 lakh a year | **Yes**

### EMI check
EMI = P × r × (1 + r)^n ÷ ((1 + r)^n − 1) = **₹66,733** on ₹30 lakh at 12% for 5 years.

### Next steps
1. Confirm the property type with each lender.
2. Share the city to get the RM contacts.

> **Note:** Final approval rests with the lender's underwriting."""


def test_an_answer_renders_as_a_clean_assistant_reply(env, new_page):
    env.fake.answer = ANSWER
    page = new_page()
    sign_in(page, env.account("Format Partner"))
    box = page.get_by_role("textbox", name="Ask anything")
    box.fill("Which Sample Lender A business loan criteria apply?")
    box.press("Enter")
    answer = page.locator(".msg.assistant").last
    expect(answer.get_by_role("heading", name="Shortlist")).to_be_visible(timeout=30_000)
    table = answer.locator(".md-table table")
    expect(table).to_have_count(1)
    expect(table.locator("thead th")).to_have_count(4)
    expect(table.locator("tbody tr")).to_have_count(2)
    expect(table.locator("tbody tr").first.locator("td").first).to_contain_text("MAS Financial Services")
    expect(answer).not_to_contain_text("|-|")                                  # no raw table syntax on screen
    expect(answer.locator("ol li")).to_have_count(2)
    expect(answer.locator("strong", has_text="₹66,733")).to_be_visible()
    expect(answer.locator(".answer-checks")).to_have_count(1)                   # one line, not a stack of cards
    expect(answer.locator(".verify-status, .confidence, .verify-note")).to_have_count(0)
    shot = Path(os.environ.get("E2E_SHOTS", tempfile.gettempdir())) / "answer-format.png"
    answer.screenshot(path=str(shot))
    print(f"\nscreenshot: {shot}")
