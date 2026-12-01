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
    # opens as soon as the microphone is open (a newly launched browser's first one can take ~10 s on a busy machine)
    expect(screen).to_be_visible(timeout=40_000)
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


def test_voice_settings_apply_at_once_and_are_saved_on_the_account(v2_env, v2_page):
    """Stage 2: the settings panel; "Listen again after each answer" off pauses after the answer; hands-free off
    switches to hold-to-talk; the choices are on the account (the server has them), the microphone list is this
    device's."""
    v2_env.fake.transcripts = [Q1]
    page = v2_page([(9.0, 10.6)], total=120)                                 # time to change settings first
    page.get_by_role("button", name="Talk to 9paisa").click()
    screen = _screen(page)
    expect(screen).to_have_attribute("data-voice-state", "listening", timeout=15_000)
    screen.get_by_role("button", name="Settings").click()
    panel = page.get_by_role("dialog", name="Voice settings")
    expect(panel).to_be_visible()
    expect(panel.get_by_label("Microphone")).to_be_visible()                 # this device's microphones
    assert panel.get_by_label("Microphone").locator("option").count() >= 1
    expect(panel.get_by_role("button", name="Preview")).to_be_enabled()
    panel.get_by_label("Listen again after each answer").uncheck()
    page.wait_for_timeout(500)                                                # the save is a request
    settings = page.request.get("/api/voice/settings").json()["settings"]
    assert settings["auto_listen"] is False                                  # saved on the account
    panel.get_by_role("button", name="Done").click()
    expect(panel).to_have_count(0)

    expect(screen.locator(".voice-transcript .vt-ai").first).to_contain_text("80 percent", timeout=60_000)
    expect(screen).to_have_attribute("data-voice-state", "paused", timeout=30_000)   # not listening again
    screen.get_by_role("button", name="Resume").click()
    expect(screen).to_have_attribute("data-voice-state", "listening")

    screen.get_by_role("button", name="Settings").click()
    panel.get_by_label("Hands-free").uncheck()
    expect(screen.locator(".voice-tag").first).to_have_text("Hold to talk")
    panel.get_by_label("Listen again after each answer").check()
    page.wait_for_timeout(500)
    s = page.request.get("/api/voice/settings").json()["settings"]
    assert s["hands_free"] is False and s["auto_listen"] is True


def test_a_blocked_microphone_says_how_to_allow_it(v2_env, playwright_driver):
    """Stage 2: the browser blocks the microphone: voice does not start, and the partner is told how to allow it.
    Headless Chromium has no permission prompt to refuse, so a blocked site is simulated: first one the browser
    reports as "denied" (not asked again: getUserMedia is never called), then a refusal at the request itself."""
    browser = playwright_driver.chromium.launch(args=["--use-fake-device-for-media-stream"])
    try:
        for script, asked in (
            ("const q = navigator.permissions.query.bind(navigator.permissions);"
             "navigator.permissions.query = (d) => d && d.name === 'microphone' ? Promise.resolve({state: 'denied'}) : q(d);"
             "window.__gum = 0; navigator.mediaDevices.getUserMedia = () => { window.__gum += 1;"
             " return Promise.reject(new DOMException('blocked', 'NotAllowedError')); };", 0),
            ("window.__gum = 0; navigator.mediaDevices.getUserMedia = () => { window.__gum += 1;"
             " return Promise.reject(new DOMException('blocked', 'NotAllowedError')); };", 1),
        ):
            ctx = browser.new_context(base_url=v2_env.base)
            ctx.set_default_timeout(20_000)
            ctx.add_init_script(script)
            page = ctx.new_page()
            sign_in(page, v2_env.account("Blocked Mic Partner"))
            page.get_by_role("button", name="Talk to 9paisa").click()
            expect(page.locator(".voice-bar.error")).to_contain_text("microphone is blocked", timeout=15_000)
            expect(page.locator(".voice-bar.error")).to_contain_text("Allow")
            expect(_screen(page)).to_have_count(0)
            assert page.evaluate("window.__gum") == asked              # a known block is not asked for again
            ctx.close()
    finally:
        browser.close()


def _wait_state(screen, state, timeout=40_000):
    expect(screen).to_have_attribute("data-voice-state", state, timeout=timeout)


def test_a_question_is_acknowledged_at_once_and_the_checked_answer_follows(v2_env, v2_page):
    """Stage 3 (D2): the moment the question goes to the answer engine, a short phrase for its route is said; the
    answer itself only after its checks; "One moment." is not said on top of the acknowledgement."""
    v2_env.fake.transcripts = [Q1]
    v2_env.fake.delay = 4.0                                                  # the model takes a while
    page = v2_page([(4.0, 5.6)], total=60)
    page.get_by_role("button", name="Talk to 9paisa").click()
    screen = _screen(page)
    _wait_state(screen, "listening")
    screen.get_by_role("button", name="Hide transcript").click()            # captions: what is said right now
    expect(page.locator(".msg.user").last).to_have_text(Q1, timeout=30_000)
    cap = screen.locator(".voice-caption").first
    expect(cap).to_contain_text("9paisa: Checking the policies.", timeout=2_500)
    said = set()
    for _ in range(600):
        if cap.count():
            said.add(cap.inner_text())
        if any("80 percent" in s for s in said):
            break
        page.wait_for_timeout(100)
    assert any("80 percent" in s for s in said), said                       # then the checked answer
    assert not any("One moment" in s for s in said), said


def test_a_question_still_being_transcribed_when_voice_ends_is_never_sent(v2_env, v2_page):
    """Stage 3 response ids: before, a transcript that came back after End was held and sent on the next start."""
    v2_env.fake.transcripts = [Q1, Q2, Q2]
    page = v2_page([(4.0, 5.6)], total=60)
    held = []
    page.route("**/api/voice/transcribe", lambda route: held.append(route))
    page.get_by_role("button", name="Talk to 9paisa").click()
    screen = _screen(page)
    _wait_state(screen, "transcribing")
    screen.get_by_role("button", name="End voice").click()
    expect(page.locator(".voice-bar.ended")).to_be_visible()
    for _ in range(50):
        if held:
            break
        page.wait_for_timeout(100)
    assert held
    held[0].continue_()                                                      # the late transcript (Q1) arrives
    page.unroute("**/api/voice/transcribe")
    page.wait_for_timeout(2_000)
    expect(page.locator(".msg.user")).to_have_count(0)
    page.locator(".voice-bar.ended").get_by_role("button", name="Dismiss").click()
    page.get_by_role("button", name="Talk to 9paisa").click()                # a new session: Q1 is not sent now
    _wait_state(_screen(page), "listening")
    page.wait_for_timeout(2_500)
    expect(page.locator(".msg.user", has_text=Q1)).to_have_count(0)


def test_a_recording_lost_to_the_network_is_sent_once_it_is_back(v2_env, v2_page):
    v2_env.fake.transcripts = [Q1]
    page = v2_page([(4.0, 5.6)], total=120)
    held = []
    page.route("**/api/voice/transcribe", lambda route: held.append(route))
    page.get_by_role("button", name="Talk to 9paisa").click()
    screen = _screen(page)
    _wait_state(screen, "transcribing")
    for _ in range(50):
        if held:
            break
        page.wait_for_timeout(100)
    page.context.set_offline(True)                                          # the browser reports "offline"
    held[0].abort("internetdisconnected")                                   # and the upload fails with it
    _wait_state(screen, "reconnecting", timeout=10_000)
    expect(screen.locator(".voice-status")).to_have_text("Reconnecting…")
    page.wait_for_timeout(1_000)
    assert page.locator(".msg.user").count() == 0
    page.unroute("**/api/voice/transcribe")
    page.context.set_offline(False)                                         # back: the same recording again
    expect(page.locator(".msg.user").last).to_have_text(Q1, timeout=30_000)
    expect(screen.locator(".voice-transcript .vt-ai").first).to_contain_text("80 percent", timeout=60_000)
    expect(page.locator(".msg.user")).to_have_count(1)                      # sent once
    assert len(v2_env.fake.transcriptions) == 1                             # the lost upload never reached it


STREAMS = """() => {
  const g = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
  window.__streams = [];
  navigator.mediaDevices.getUserMedia = async (c) => { const s = await g(c); window.__streams.push(s); return s; };
}"""
LIVE_TRACKS = "() => window.__streams.flatMap((s) => s.getTracks()).filter((t) => t.readyState === 'live').length"


def _visibility(page, state):
    page.evaluate("(s) => { Object.defineProperty(document, 'visibilityState', {configurable: true, get: () => s});"
                  " document.dispatchEvent(new Event('visibilitychange')); }", state)


def test_hidden_tab_unplugged_microphone_and_end_leave_nothing_open(v2_env, v2_page):
    page = v2_page([], total=60)                                             # nobody talks
    page.evaluate(STREAMS)
    page.get_by_role("button", name="Talk to 9paisa").click()
    screen = _screen(page)
    _wait_state(screen, "listening")
    assert page.evaluate(LIVE_TRACKS) == 1

    _visibility(page, "hidden")                                              # another tab: paused
    _wait_state(screen, "paused", timeout=5_000)
    _visibility(page, "visible")                                             # back: listening again by itself
    _wait_state(screen, "listening", timeout=5_000)

    # the microphone is unplugged: the default one is opened instead, and the partner is told
    page.evaluate("() => { const t = window.__streams.at(-1).getAudioTracks()[0]; t.stop();"
                  " t.dispatchEvent(new Event('ended')); }")
    expect(screen.locator(".voice-notice")).to_contain_text("default microphone", timeout=10_000)
    _wait_state(screen, "listening")
    assert page.evaluate("() => window.__streams.length") == 2
    assert page.evaluate(LIVE_TRACKS) == 1

    screen.get_by_role("button", name="End voice").click()                   # End: no microphone left open
    expect(page.locator(".voice-bar.ended")).to_be_visible()
    assert page.evaluate(LIVE_TRACKS) == 0
    _visibility(page, "hidden")                                              # and no listener left behind
    _visibility(page, "visible")
    page.wait_for_timeout(500)
    expect(_screen(page)).to_have_count(0)
    assert page.evaluate(LIVE_TRACKS) == 0


def test_a_long_comparison_is_summarised_and_yes_goes_through_it(v2_env, v2_page):
    """Stage 4: a long structured answer is first said as a short summary; "yes" (said over it) reads it in full."""
    from tests.test_voice_v2_summary import ANSWERS
    v2_env.fake.answer = ANSWERS["home loan comparison"][0]
    v2_env.fake.transcripts = [Q1, "yes"]
    page = v2_page([(4.0, 5.6), (24.0, 25.0)], total=120)
    page.get_by_role("button", name="Talk to 9paisa").click()
    screen = _screen(page)
    said = screen.locator(".voice-transcript .vt-ai")
    expect(said.first).to_contain_text("I compared 4 lenders.", timeout=60_000)
    expect(said.first).to_contain_text("HDFC Bank is the strongest fit: Eligible, 82 out of 100.")
    expect(said.first).to_contain_text("Shall I go through it?")
    expect(said.first).not_to_contain_text("9822012345")
    expect(screen.locator(".voice-transcript .vt-you:not(.partial)").nth(1).locator("span")).to_have_text(
        "yes", timeout=40_000)
    expect(said.nth(1)).to_contain_text("Case summary.", timeout=30_000)       # the full answer, from its start
    expect(said.nth(1)).to_contain_text("fixed obligations to income ratio, FOIR")
    expect(page.locator(".msg.user")).to_have_count(1)                         # "yes" was not sent as a question


def test_a_voice_chat_is_marked_filtered_and_continued_in_voice(v2_env, v2_page):
    """Stage 5: after a voice session the chat is marked in the history, the Voice filter lists only voice chats,
    and opening it again offers "Continue in voice"."""
    v2_env.fake.transcripts = [Q1]
    page = v2_page([(4.0, 5.6)], total=120)
    page.get_by_role("textbox", name="Ask anything").fill(Q2)                # a typed chat first
    page.keyboard.press("Enter")
    expect(page.locator(".msg.assistant").first.get_by_role("button", name="Copy")).to_be_visible(timeout=60_000)
    page.get_by_role("button", name="New chat").first.click()

    page.get_by_role("button", name="Talk to 9paisa").click()
    screen = _screen(page)
    expect(screen.locator(".voice-transcript .vt-ai").first).to_contain_text("80 percent", timeout=60_000)
    screen.get_by_role("button", name="End voice").click()
    page.locator(".voice-bar.ended").get_by_role("button", name="Dismiss").click()

    side = page.get_by_role("navigation", name="Chats")
    if not side.is_visible():
        page.get_by_role("button", name="Open sidebar").click()
    items = side.locator(".chat-item")
    expect(items).to_have_count(2, timeout=15_000)
    voice_item = items.filter(has=page.get_by_role("img", name="Voice chat"))
    expect(voice_item).to_have_count(1, timeout=15_000)                     # marked once the session is recorded
    assert "Voice · 1 question" in voice_item.locator("a").get_attribute("title")

    side.get_by_role("button", name="Voice chats only").click()             # the filter: only the voice chat
    expect(items).to_have_count(1)
    expect(side.get_by_role("button", name="Voice chats only")).to_have_attribute("aria-pressed", "true")

    page.get_by_role("button", name="New chat").first.click()               # leave it, then open it again
    voice_item.locator("a").click()
    bar = page.locator(".voice-bar.resume")
    expect(bar).to_contain_text("Voice · 1 question")
    bar.get_by_role("button", name="Continue in voice").click()
    expect(_screen(page)).to_be_visible(timeout=40_000)                      # voice again, in the same chat
    expect(page.locator(".msg.user").first).to_have_text(Q1)


def test_admin_voice_management_shows_the_session_and_saves_settings(v2_env, v2_page, playwright_driver):
    """Stage 6: a partner's voice session reaches the admin's audit and usage; a saved setting is audited and applies."""
    v2_env.fake.transcripts = [Q1]
    page = v2_page([(4.0, 5.6)], total=60)
    page.get_by_role("button", name="Talk to 9paisa").click()
    screen = _screen(page)
    expect(screen.locator(".voice-transcript .vt-ai").first).to_contain_text("80 percent", timeout=60_000)
    screen.get_by_role("button", name="End voice").click()
    expect(page.locator(".voice-bar.ended")).to_be_visible()

    browser = playwright_driver.chromium.launch()
    try:
        admin = browser.new_context(base_url=v2_env.base).new_page()
        admin.set_default_timeout(20_000)
        sign_in(admin, v2_env.account("Voice Admin", role="admin"))
        admin.goto("/#/admin/ai_voice")
        audit = admin.get_by_role("region", name="Voice audit")
        expect(audit).to_contain_text("Session ended", timeout=20_000)
        expect(audit).to_contain_text("Speech to text")                   # the provider call, with its latency
        expect(audit).to_contain_text("Voice Two Partner")
        usage = admin.get_by_role("region", name="Voice usage")
        calls = usage.locator(".stat", has_text="Calls (heard / spoken)")      # other tests share this server
        expect(calls).to_contain_text(" /")
        expect(calls).not_to_contain_text("spoken)0 /")
        providers = admin.get_by_role("region", name="Voice providers")
        expect(providers.locator("tr", has_text="Groq Whisper")).to_contain_text("primary")

        form = admin.get_by_role("form", name="Voice settings")
        form.get_by_label("Longest session (minutes, 0 = no limit)").fill("12")
        form.get_by_role("button", name="Save settings").click()
        expect(form.get_by_role("status")).to_contain_text("Saved")
        expect(audit).to_contain_text("voice_max_session_min")              # saving reloads the audit
        cfg = page.request.get("/api/voice/config").json()                 # the partner's app gets it
        assert cfg["max_session_s"] == 12 * 60
    finally:
        admin.request.delete("/api/voice-admin/settings")
        browser.close()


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
