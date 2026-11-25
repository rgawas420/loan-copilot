"""E2E: the four business loan types in the web app (NEW_LOAN_TYPES=on), on their own server: each loan type picked
from its chip, every question answered on screen under its "n of 15" heading (the document question with the
tick-several chips and Done), and the result's figures table. The shared E2E server has the switch off: there the
chips are as before."""
import re

import pytest
from playwright.sync_api import expect

from app.rag import business_intake as bi
from app.rag import questionnaire as qn
from tests.e2e.conftest import FAILURES, Env, current_question, sign_in
from tests.test_business_intake import ANSWERS, BY_KIND


def _answers_by_text(loan, overrides=None):
    """Question text on screen -> what the partner types, from this loan type's own questions (two types can ask
    the same words, e.g. "What supports that estimate?")."""
    answers = {"loan_type": loan, **ANSWERS, **(overrides or {})}
    out = {}
    for q in [*qn.COMMON, *(q for _, _, qs in bi.STEPS[loan] for q in qs)]:
        text = bi.COMMON_TEXT.get(q.key, q.text) if q in qn.COMMON else q.text
        out.setdefault(text, answers.get(q.key) or (q.options[0] if q.options else BY_KIND.get(qn.kind_of(q), "1")))
    return out


@pytest.fixture(scope="module")
def bl_env():
    e = Env(NEW_LOAN_TYPES="on")
    # no lender programs: the result grades the knowledge base's text in JSON mode first; "weak" leads to the
    # general-guidance result (tests/system/test_system_business_loans.py)
    e.fake.json_answer = '{"grade": "weak"}'
    yield e
    e.close()


@pytest.fixture
def bl_page(chromium, bl_env, request):
    contexts, pages = [], []

    def make(viewport=(1280, 800)):
        ctx = chromium.new_context(viewport={"width": viewport[0], "height": viewport[1]}, base_url=bl_env.base)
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


def _answer_all(page, by_text, limit=70):
    """Answer what is on screen until "Find suitable banks"; tick the document chips for the tick-several question.
    Returns the headings seen."""
    find = page.get_by_role("button", name="Find suitable banks")
    heads = []
    for _ in range(limit):
        if find.count() and find.first.is_visible():
            return heads
        q = current_question(page)
        assert q in by_text, f"no answer prepared for: {q}"
        head = page.locator(".q-heading")
        if head.count():
            heads.append(head.last.inner_text())
        before = page.locator(".msg.kind-question").count()
        done = page.get_by_role("button", name=re.compile(r"^Done"))
        if done.count() and done.last.is_visible():                    # tick-several: tick, then Done
            for name in by_text[q].split(", "):
                page.get_by_role("button", name=name, exact=True).last.click()
            done.last.click()
        else:
            box = page.locator("#composer-input")
            box.fill(by_text[q])
            box.press("Enter")
        page.wait_for_function(
            "([n]) => document.querySelectorAll('.msg.kind-question').length > n || "
            "[...document.querySelectorAll('button')].some(b => /^Find suitable banks$|is correct$/.test(b.textContent.trim()))",
            arg=[before])
        confirm = page.get_by_role("button", name=re.compile("is correct$"))
        if confirm.count():
            confirm.last.click()
    raise AssertionError(f"still asking after {limit} answers")


@pytest.mark.parametrize("loan,overrides,figure", [
    ("Project Finance", {}, "Promoter share of cost"),
    ("Machinery Loan", {"mach_request": "Refinance of owned machine", "mach_purpose": "Other"}, "Eligible asset value"),
    ("Medical Equipment Loan", {}, "Monthly surplus from the equipment"),
    ("MSME Loan", {}, "CGTMSE screen"),
])
def test_each_business_loan_from_its_chip_to_the_result(bl_env, bl_page, loan, overrides, figure):
    page = bl_page()
    sign_in(page, bl_env.account(f"{loan} Partner"))
    page.get_by_role("button", name=loan, exact=True).click()
    heads = [h.lower() for h in _answer_all(page, _answers_by_text(loan, overrides))]   # shown in capitals by the CSS
    assert heads[0].startswith("1 of 15 · ") and any(h.startswith("15 of 15 · ") for h in heads)
    page.get_by_role("button", name="Find suitable banks").click()
    result = page.get_by_role("region", name="Recommendation")
    expect(result).to_be_visible(timeout=240_000)         # the server's first knowledge-base read can be slow
    expect(result).to_contain_text(f"{loan}: figures from the answers")
    expect(result.get_by_role("cell", name=figure, exact=True)).to_be_visible()


def test_with_the_switch_off_the_chips_are_as_before(env, new_page):
    page = new_page()
    sign_in(page, env.account("No Business Partner"))
    expect(page.get_by_role("button", name="Machinery Loan", exact=True)).to_be_visible()
    for name in ("MSME Loan", "Project Finance", "Medical Equipment Loan"):
        expect(page.get_by_role("button", name=name, exact=True)).to_have_count(0)
