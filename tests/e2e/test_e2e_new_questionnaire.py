"""E2E: the category-wise New Chat questionnaire (NEW_QUESTIONNAIRE=on, with NEW_LOAN_TYPES=on as the release plan
turns them on together), in the web app on its own server. A partner picks a loan type from its chip and answers
every question on screen under its "Section · n of N" heading (tick-several chips with Done, confirmations), up to
the result. The answers come from walking the same flow in code (tests/test_categories_stage2.walk), so the test
follows the categories as they are defined. Screenshots at 390 px, light and dark, are kept for review."""
import os
import re
import tempfile
from pathlib import Path

import pytest
from playwright.sync_api import expect

from tests.e2e.conftest import FAILURES, Env, current_question, sign_in

SHOTS = Path(os.environ.get("UME2E_SHOTS") or tempfile.gettempdir()) / "ume2e-new-questionnaire"


@pytest.fixture(scope="module")
def nq_env():
    e = Env(NEW_QUESTIONNAIRE="on", NEW_LOAN_TYPES="on")
    e.fake.json_answer = '{"grade": "weak"}'       # KB grading in JSON mode: "weak" leads to the general result
    yield e
    e.close()


@pytest.fixture
def nq_page(chromium, nq_env, request):
    contexts, pages = [], []

    def make(viewport=(1280, 800), scheme="light"):
        ctx = chromium.new_context(viewport={"width": viewport[0], "height": viewport[1]}, base_url=nq_env.base,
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


def _answers_by_text(loan, overrides):
    """Question text on screen -> the answer, from the same flow walked in code with the switch on."""
    from app.core.config import get_settings
    from app.rag import category_flow as cflow
    from app.rag import questionnaire as qn
    from tests.test_categories_stage2 import walk
    s = get_settings()
    before = (s.new_questionnaire, s.new_loan_types)
    s.new_questionnaire, s.new_loan_types = "on", "on"
    try:
        case, asked, _ = walk(loan, overrides)
        texts = {q.key: q.text for q in qn.applicable(case)}
    finally:
        s.new_questionnaire, s.new_loan_types = before
    out = {texts[k]: case.get(k) for k in asked if k in texts}
    out[texts["loan_type"]] = loan
    return out, len(asked)


def _answer_all(page, by_text, limit=90, shot=None):
    """Answer what is on screen until "Find suitable banks". Returns the headings seen."""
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
        if done.count() and done.last.is_visible():
            if shot:
                shot("tick-several")
            for name in str(by_text[q]).split(", "):
                page.get_by_role("button", name=name, exact=True).last.click()
            done.last.click()
        else:
            box = page.locator("#composer-input")
            box.fill(str(by_text[q]))
            box.press("Enter")
        page.wait_for_function(
            "([n]) => document.querySelectorAll('.msg.kind-question').length > n || "
            "[...document.querySelectorAll('button')].some(b => /^Find suitable banks$|is correct$/.test(b.textContent.trim()))",
            arg=[before])
        confirm = page.get_by_role("button", name=re.compile("is correct$"))
        if confirm.count():
            confirm.last.click()
    raise AssertionError(f"still asking after {limit} answers")


CASES = [
    ("Personal Loan", {}),
    ("Home Loan", {"profile": "Salaried", "hl_purpose": "Resale"}),
    ("Car Loan", {"car_txn": "New car purchase", "profile": "Self-Employed Business"}),
]


@pytest.mark.parametrize("loan,overrides", CASES, ids=[c[0] for c in CASES])
def test_a_partner_answers_a_category_on_screen_up_to_the_result(nq_env, nq_page, loan, overrides):
    by_text, n = _answers_by_text(loan, overrides)
    page = nq_page()
    sign_in(page, nq_env.account(f"{loan} NQ Partner"))
    page.get_by_role("button", name=loan, exact=True).click()
    heads = [h.lower() for h in _answer_all(page, by_text)]            # shown in capitals by the CSS
    assert heads and all(re.match(r".+ · \d{1,2} of \d{1,2} · \S", h) for h in heads), heads[:5]
    assert heads[0].startswith("customer · 1 of 3 · ") and heads[-1].startswith("checking points")
    page.get_by_role("button", name="Find suitable banks").click()
    expect(page.get_by_role("region", name="Recommendation")).to_be_visible(timeout=240_000)


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_phone_width_headings_and_tick_several(nq_env, nq_page, scheme):
    """390 px: a long heading wraps inside the bubble and the tick-several chips fit (screenshots for review)."""
    SHOTS.mkdir(parents=True, exist_ok=True)
    by_text, _ = _answers_by_text("Home Loan", {"profile": "Salaried", "hl_purpose": "New Purchase"})
    page = nq_page(viewport=(390, 844), scheme=scheme)
    sign_in(page, nq_env.account(f"Phone {scheme}"))
    page.get_by_role("button", name="Home Loan", exact=True).click()
    taken = []

    def shot(name):
        if name not in taken:
            taken.append(name)
            page.screenshot(path=str(SHOTS / f"{scheme}-{name}.png"))
    _answer_all(page, by_text, shot=shot)
    shot("end")
    assert "tick-several" in taken
    width = page.evaluate("document.documentElement.scrollWidth")
    assert width <= 390, f"the page scrolls sideways at 390 px ({width} px wide)"
