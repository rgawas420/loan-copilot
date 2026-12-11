"""Screenshots of New Chat and Document Chat, the two screens the design refresh (DESIGN_REFRESH_PROMPT.md) must leave
unchanged. Stage 0 saves them as the reference; Stage 5 takes them again with the new look switched on and compares.

Run from the project root, after `npm run build` in frontend/:
    python tests/e2e/capture_chat_look.py [--skin] [out_dir]
Default out_dir: tests/e2e/baselines/chat-look. --skin runs the server with DESIGN_SKIN=on: the shots must still
match the baselines (compare_chat_look.py). Takes about a minute (most of it the server's start-up).

Each shot is the whole viewport with the sidebar painted over (magenta), so the sidebar's account e-mail (random per
run) and the conversation list do not count; the sidebar's own look is decision 1 of the prompt. The New Chat answer is a fixed fake-model reply."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from playwright.sync_api import expect, sync_playwright  # noqa: E402

from tests.e2e.conftest import PASSWORD, Env  # noqa: E402

ANSWER = """**MAS Financial Services** and **Axis Bank** fit this Business Loan case on their approved criteria [S1].

### Shortlist
Lender | Product | Key criteria | Customer meets?
|-|-|-|-|
MAS Financial Services [S1] | Business Loan | Minimum CIBIL 650 | **Yes**
Axis Bank [S1] | Business Loan | Minimum income ₹3 lakh a year | **Yes**

### Next steps
1. Confirm the property type with each lender.
2. Share the city to get the RM contacts.

> **Note:** Final approval rests with the lender's underwriting."""

SIZES = {"desktop": (1440, 900), "mobile": (390, 844)}
THEMES = ("light", "dark")


def sign_in(page, email):
    # "/#/" opens the app wherever "/" itself leads (a landing page may take "/")
    page.goto("/#/", wait_until="domcontentloaded", timeout=60_000)
    page.get_by_label("Email address").fill(email)
    page.get_by_label("Password").fill(PASSWORD)
    page.get_by_role("button", name="Continue").click()
    expect(page.get_by_role("heading", name="How can I help you?")).to_be_visible(timeout=30_000)


def settle(page):
    page.mouse.move(0, 0)                          # no hover colour left over from the last click
    page.evaluate("document.fonts.ready")
    page.wait_for_timeout(1500)                    # the answer's fade-in and any late layout
    # The thread scrolls smoothly to the newest answer; a shot taken mid-scroll lands the text on another sub-pixel
    # offset (anti-aliasing then differs all over the answer). Wait until every scroll position and the answer's
    # place hold still.
    probe = """() => JSON.stringify([[...document.querySelectorAll('*')].filter(e => e.scrollHeight > e.clientHeight)
                 .map(e => e.scrollTop), document.querySelector('.msg.assistant:last-of-type')?.getBoundingClientRect()])"""
    last = None
    for _ in range(40):
        now = page.evaluate(probe)
        if now == last:
            break
        last = now
        page.wait_for_timeout(250)
    # Even settled, a smooth scroll can stop on a fractional offset that differs between runs: jump every scrolled
    # area to its very end (instantly), which is a whole-pixel position and the same every time.
    page.evaluate("""() => { for (const e of document.querySelectorAll('*'))
        if (e.scrollHeight > e.clientHeight && e.scrollTop > 0) e.scrollTo({top: e.scrollHeight, behavior: 'instant'}); }""")
    page.wait_for_timeout(300)


def shoot(page, path: Path):
    settle(page)
    page.screenshot(path=str(path), animations="disabled", caret="hide", mask=[page.locator("nav.sidebar")],
                    mask_color="#ff00ff")
    print(path)


def main(out: Path, skin: bool = False):
    out.mkdir(parents=True, exist_ok=True)
    env = Env(**({"DESIGN_SKIN": "on"} if skin else {}))
    try:
        env.fake.answer = ANSWER
        email = env.account("Baseline Partner")
        with sync_playwright() as p:
            # software rendering, fixed text smoothing: GPU glyph rasterising varied between runs
            browser = p.chromium.launch(args=["--disable-gpu", "--font-render-hinting=none", "--disable-lcd-text"])
            for theme in THEMES:
                for size, (w, h) in SIZES.items():
                    ctx = browser.new_context(viewport={"width": w, "height": h}, color_scheme=theme,
                                              base_url=env.base)
                    ctx.set_default_timeout(30_000)
                    page = ctx.new_page()
                    sign_in(page, email)
                    shoot(page, out / f"new-chat-empty-{theme}-{size}.png")

                    box = page.get_by_role("textbox", name="Ask anything")
                    box.fill("Which Sample Lender A business loan criteria apply?")
                    box.press("Enter")
                    answer = page.locator(".msg.assistant").last
                    expect(answer.get_by_role("heading", name="Shortlist")).to_be_visible(timeout=60_000)
                    shoot(page, out / f"new-chat-answer-{theme}-{size}.png")

                    page.goto("/#/docs")
                    page.wait_for_load_state("networkidle")
                    # Document Chat loads lazily: a busy machine once shot the page before it was drawn (blank)
                    expect(page.get_by_role("heading", name="Chat with your documents")).to_be_visible()
                    shoot(page, out / f"doc-chat-empty-{theme}-{size}.png")
                    ctx.close()
            browser.close()
    finally:
        env.close()


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--skin"]
    main(Path(args[0]) if args else ROOT / "tests" / "e2e" / "baselines" / "chat-look", skin="--skin" in sys.argv)
