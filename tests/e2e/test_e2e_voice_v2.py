"""E2E voice v2 stage 1 (VOICE_V2_PLAN.md): with VOICE_V2=on the voice screen opens on start, and every control on it
does what it says. Same fake microphone and fake speech-to-text as tests/e2e/test_e2e_voice.py."""
import tempfile
from pathlib import Path

import pytest
from playwright.sync_api import expect

from tests.e2e.conftest import Env, sign_in
from tests.e2e.test_e2e_voice import Q1, Q2, _wav


@pytest.fixture(scope="module")
def v2_env():
    e = Env(VOICE_ASSISTANT="on", VOICE_V2="on", RATE_LIMIT_PER_MIN=400)
    r = e.api.request("PUT", f"/api/admin/billing/plans/{e.plan_id}", json={"voice_minutes": 600})
    assert r.status_code == 200, r.text
    yield e
    e.close()


@pytest.fixture
def v2_page(playwright_driver, v2_env):
    v2_env.fake.reset()
    made = []

    def make(bursts, total, viewport=(1280, 800)):
        wav = _wav(Path(tempfile.mkdtemp(prefix="ume2e-voice2-")) / "mic.wav", bursts, total)
        browser = playwright_driver.chromium.launch(args=[
            "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
            f"--use-file-for-fake-audio-capture={wav}%noloop", "--autoplay-policy=no-user-gesture-required"])
        ctx = browser.new_context(base_url=v2_env.base, permissions=["microphone"],
                                  viewport={"width": viewport[0], "height": viewport[1]})
        ctx.set_default_timeout(20_000)
        made.append(browser)
        page = ctx.new_page()
        sign_in(page, v2_env.account("Voice Two Partner"))
        return page
    yield make
    for b in made:
        b.close()


def _screen(page):
    return page.get_by_role("dialog", name="Voice")


def test_the_screen_opens_and_every_control_works(v2_env, v2_page):
    v2_env.fake.transcripts = [Q1]
    page = v2_page([(3.0, 4.6)], total=120)
    page.get_by_role("button", name="Talk to 9paisa").click()
    screen = _screen(page)
    expect(screen).to_be_visible()                                          # opens straight away
    expect(screen.locator(".voice-orb")).to_be_visible()
    expect(screen.locator(".voice-tag").first).to_have_text("Hands-free")
    expect(screen.locator(".voice-tag").nth(1)).to_have_text("English")
    expect(screen).to_have_attribute("data-voice-state", "listening", timeout=15_000)

    # the spoken question and the spoken answer, in the transcript
    tr = screen.locator(".voice-transcript")
    expect(tr.locator(".vt-you").first).to_contain_text(Q1, timeout=30_000)
    expect(tr.locator(".vt-ai").first).to_contain_text("80 percent", timeout=40_000)
    expect(screen).to_have_attribute("data-voice-state", "listening", timeout=30_000)
    expect(page.locator(".msg.user").last).to_have_text(Q1)                 # the chat behind has it too

    # Replay says the last answer again (not added to the transcript a second time)
    answers = tr.locator(".vt-ai").count()
    screen.get_by_role("button", name="Replay").click()
    expect(screen).to_have_attribute("data-voice-state", "speaking")
    screen.get_by_role("button", name="Stop speaking").click()
    expect(screen).to_have_attribute("data-voice-state", "listening")
    assert tr.locator(".vt-ai").count() == answers

    # Pause / Resume
    screen.get_by_role("button", name="Pause").click()
    expect(screen).to_have_attribute("data-voice-state", "paused")
    expect(screen.locator(".voice-status")).to_have_text("Paused")
    expect(screen.get_by_role("button", name="Replay")).to_be_disabled()
    screen.get_by_role("button", name="Resume").click()
    expect(screen).to_have_attribute("data-voice-state", "listening")

    # microphone and sound mute
    screen.get_by_role("button", name="Mute microphone").click()
    expect(screen.locator(".voice-status")).to_have_text("Microphone off")
    screen.get_by_role("button", name="Microphone on").click()
    expect(screen.locator(".voice-status")).to_have_text("Listening…")
    screen.get_by_role("button", name="Mute sound").click()
    expect(screen.get_by_role("button", name="Sound on")).to_have_attribute("aria-pressed", "true")
    screen.get_by_role("button", name="Replay").click()                     # muted: nothing played, straight back
    expect(screen).to_have_attribute("data-voice-state", "listening")
    screen.get_by_role("button", name="Sound on").click()

    # talking mode and transcript visibility
    screen.get_by_role("button", name="Switch to hold-to-talk").click()
    expect(screen.locator(".voice-tag").first).to_have_text("Hold to talk")
    expect(screen.locator(".voice-status")).to_have_text("Hold the button to talk")
    expect(screen.get_by_role("button", name="Hold to talk")).to_be_visible()
    screen.get_by_role("button", name="Switch to hands-free").click()
    screen.get_by_role("button", name="Hide transcript").click()
    expect(tr).to_have_count(0)
    screen.get_by_role("button", name="Show transcript").click()
    expect(screen.locator(".voice-transcript")).to_be_visible()

    # Type instead: back to the chat, still talking, the box focused; Full screen returns
    screen.get_by_role("button", name="Type instead").click()
    expect(_screen(page)).to_have_count(0)
    expect(page.locator(".voice-bar")).to_be_visible()
    page.locator(".voice-bar").get_by_role("button", name="Full screen").click()
    expect(_screen(page)).to_be_visible()

    # End: a short summary of the session stays until dismissed
    _screen(page).get_by_role("button", name="End voice").click()
    done = page.locator(".voice-bar.ended")
    expect(done).to_contain_text("Voice conversation ended · 1 question")
    done.get_by_role("button", name="Dismiss").click()
    expect(done).to_have_count(0)


def test_talking_over_an_answer_shows_the_interruption(v2_env, v2_page):
    v2_env.fake.transcripts = [Q1, Q2]
    v2_env.fake.word_delay = 0.5                                            # the second burst lands mid-answer
    page = v2_page([(1.0, 2.6), (7.0, 8.6)], total=30)
    page.get_by_role("button", name="Talk to 9paisa").click()
    screen = _screen(page)
    seen = []
    for _ in range(120):                                                    # record the states the screen passes
        s = screen.get_attribute("data-voice-state")
        if not seen or seen[-1] != s:
            seen.append(s)
        if "interrupted" in seen and s in ("thinking", "speaking", "listening") and page.locator(".msg.user").count() == 2:
            break
        page.wait_for_timeout(100)
    assert "interrupted" in seen, seen
    expect(page.locator(".msg.user").last).to_have_text(Q2, timeout=30_000)
    expect(screen.locator(".voice-transcript .vt-you")).to_have_count(2)
