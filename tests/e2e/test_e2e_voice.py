"""E2E voice (VOICE_ASSISTANT_PROMPT.md stage 3): the browser loop in Knowledge Base chat, with a fake microphone.

Chromium plays a WAV file as its microphone (--use-file-for-fake-audio-capture). The file holds bursts of speech-like
sound at set times; the server's (fake) speech-to-text returns the text the test chose for each burst, so what is
tested is the loop: the voice activity detection, the recording, sending it as a normal chat question, speaking the
finished answer, an interruption that stops the answer, and voice and typing in one conversation. Headless Chromium
has no voice of its own: speaking ends by the player's safety timer, as on a device whose voice never reports its end."""
import math
import struct
import tempfile
import wave
from pathlib import Path

import pytest
from playwright.sync_api import expect

from tests.e2e.conftest import Env, sign_in
from tests.system.harness import ANSWER

Q1 = "What LTV does Sample Lender A give for home loans?"
Q2 = "And what CIBIL does it need?"
Q3 = "Does it fund resale flats?"
RATE = 16_000


def _wav(path: Path, bursts, total: float):
    """Speech-like sound (two tones, rising and falling four times a second) during each (start, end) second, silence
    elsewhere: loud enough for the detector, like a voice."""
    frames = bytearray()
    for i in range(int(total * RATE)):
        t = i / RATE
        v = 0.0
        if any(a <= t < b for a, b in bursts):
            env = 0.55 + 0.45 * math.sin(2 * math.pi * 4 * t)
            v = 0.35 * env * (math.sin(2 * math.pi * 210 * t) + 0.6 * math.sin(2 * math.pi * 420 * t))
        frames += struct.pack("<h", int(max(-1, min(1, v)) * 30000))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(RATE)
        w.writeframes(bytes(frames))
    return path


@pytest.fixture(scope="module")
def voice_env():
    # the questionnaire is typed here in seconds (no person does): more requests a minute than the default 100
    e = Env(VOICE_ASSISTANT="on", RATE_LIMIT_PER_MIN=400)
    r = e.api.request("PUT", f"/api/admin/billing/plans/{e.plan_id}", json={"voice_minutes": 600})
    assert r.status_code == 200, r.text
    yield e
    e.close()


@pytest.fixture
def mic_page(playwright_driver, voice_env):
    """mic_page(bursts, total, viewport=..., dark=...): a signed-in partner whose microphone plays that sound once."""
    voice_env.fake.reset()
    made = []

    def make(bursts, total, viewport=(1280, 800), dark=False):
        wav = _wav(Path(tempfile.mkdtemp(prefix="ume2e-voice-")) / "mic.wav", bursts, total)
        browser = playwright_driver.chromium.launch(args=[
            "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
            f"--use-file-for-fake-audio-capture={wav}%noloop", "--autoplay-policy=no-user-gesture-required"])
        ctx = browser.new_context(base_url=voice_env.base, permissions=["microphone"],
                                  viewport={"width": viewport[0], "height": viewport[1]},
                                  color_scheme="dark" if dark else "light")
        ctx.set_default_timeout(20_000)
        made.append(browser)
        page = ctx.new_page()
        page._voice_logs = []
        page.on("console", lambda m: page._voice_logs.append(f"{m.type}: {m.text}"))
        page.on("pageerror", lambda e: page._voice_logs.append(f"pageerror: {e}"))
        sign_in(page, voice_env.account("Voice Partner"))
        return page
    yield make
    for b in made:
        b.close()


def _state(page):
    return page.locator(".voice-bar")


def test_voice_is_hidden_when_switched_off(env, new_page):
    page = new_page()
    sign_in(page, env.account("No Voice Partner"))
    expect(page.get_by_role("textbox", name="Ask anything")).to_be_visible()
    expect(page.get_by_role("button", name="Talk to 9paisa")).to_have_count(0)


def test_a_spoken_question_is_asked_answered_and_spoken(voice_env, mic_page):
    voice_env.fake.transcripts = [Q1]
    # a long file: Chromium's fake microphone may start the file again when it ends, and that burst would be heard
    # (rightly) as a second question
    page = mic_page([(3.0, 4.6)], total=120)          # time for the microphone to open, even on a busy machine
    page.get_by_role("button", name="Talk to 9paisa").click()
    expect(_state(page)).to_have_attribute("data-voice-state", "listening")
    expect(page.locator(".msg.user").last).to_have_text(Q1, timeout=30_000)       # sent as a normal question
    answer = page.locator(".msg.assistant").first
    # the server's first knowledge-base answer can take a while (search warm-up)
    expect(answer).to_contain_text("Sample Lender A offers home loans up to 80%", timeout=30_000)
    expect(_state(page)).to_have_attribute("data-voice-state", "speaking")         # only once the answer is complete
    expect(page.locator(".voice-caption")).to_contain_text("80 percent")          # spoken words, not "80%"
    expect(page.locator(".voice-caption")).not_to_contain_text("[S1]")
    expect(_state(page)).to_have_attribute("data-voice-state", "listening", timeout=30_000)
    assert [t["model"] for t in voice_env.fake.transcriptions] == ["whisper-large-v3"]
    page.get_by_role("button", name="End voice").first.click()
    expect(page.locator(".voice-bar")).to_have_count(0)
    expect(answer).to_contain_text("80%")                                         # the written answer is unchanged


def test_a_slow_answer_gets_a_short_spoken_cue_and_then_is_spoken(voice_env, mic_page):
    """Stage 4: answers are spoken only once checked (5-11 s measured), so the wait is filled: "One moment."."""
    voice_env.fake.transcripts = [Q1]
    voice_env.fake.delay = 4.0                        # the model takes a while
    page = mic_page([(1.0, 2.6)], total=40)
    page.get_by_role("button", name="Talk to 9paisa").click()
    expect(page.locator(".msg.user").last).to_have_text(Q1, timeout=30_000)
    expect(_state(page)).to_have_attribute("data-voice-state", "thinking")
    expect(page.locator(".voice-caption")).to_contain_text("9paisa: One moment.", timeout=10_000)
    expect(_state(page)).to_have_attribute("data-voice-state", "thinking")       # the cue does not end the wait
    expect(page.locator(".voice-caption")).to_contain_text("80 percent", timeout=60_000)   # then the answer itself
    expect(_state(page)).to_have_attribute("data-voice-state", "speaking")


def test_talking_over_an_answer_stops_it_and_asks_the_new_question(voice_env, mic_page):
    voice_env.fake.transcripts = [Q1, Q2]
    voice_env.fake.word_delay = 0.5                   # a slow answer: the second burst comes while it is written
    page = mic_page([(1.0, 2.6), (7.0, 8.6)], total=30)
    page.get_by_role("button", name="Talk to 9paisa").click()
    expect(page.locator(".msg.user").first).to_have_text(Q1, timeout=30_000)
    first = page.locator(".msg.assistant").first
    expect(first.locator(".msg-flag")).to_have_text("Stopped", timeout=30_000)    # the interruption pressed Stop
    # the delay stays: with none, the fake would write the rest of this short answer into the socket buffer before
    # the server closes the stream, and count it as finished
    expect(page.locator(".msg.user")).to_have_count(2, timeout=30_000)
    expect(page.locator(".msg.user").last).to_have_text(Q2)
    expect(page.locator(".msg.assistant").last).to_contain_text("Sample Lender A offers home loans up to 80%",
                                                                timeout=40_000)
    assert ANSWER not in first.inner_text()                                     # the stopped answer was cut short
    # and the provider stream with it: only the second answer's stream ran to the end. (The fake sees a cut on its
    # next write, so it may count it a moment later; a stop before the answer's stream began opened no stream.)
    fake, waited = voice_env.fake, 0
    streams = lambda: sum(1 for c in fake.calls if c.get("stream"))             # noqa: E731
    while fake.streams_cut + fake.streams_finished < streams() and waited < 40:
        page.wait_for_timeout(250)
        waited += 1
    assert fake.streams_finished == 1 and fake.streams_cut == streams() - 1, (fake.streams_finished, fake.streams_cut, streams())


def _say(page):
    """One hold-to-talk turn (the recording is silence; the fake speech-to-text supplies the words)."""
    hold = page.get_by_role("button", name="Hold to talk")
    hold.hover()
    page.mouse.down()
    page.wait_for_timeout(700)
    page.mouse.up()


def _hold_mode(page):
    """Switch the voice bar to hold-to-talk (it stays chosen for the page, so only when it is not already)."""
    bar = page.locator(".voice-bar")
    try:
        expect(bar).to_be_visible(timeout=15_000)      # the microphone can take a few seconds to open (an upload too)
    except AssertionError:
        print("\nDEBUG mic:", page.locator(".mic-btn").evaluate_all(
            "els => els.map(e => [e.getAttribute('aria-label'), e.disabled, e.getAttribute('aria-pressed')])"),
            "url:", page.url, "console:", getattr(page, "_voice_logs", [])[-10:])
        raise
    if not bar.get_by_role("button", name="Hands-free").count():
        bar.get_by_role("button", name="Hold to talk").click()
    expect(bar.get_by_role("button", name="Hands-free")).to_be_visible()


def test_questionnaire_answers_are_read_back_and_stored_only_after_yes(voice_env, mic_page):
    """Stage 5: the open question is spoken with the mic; a spoken amount is read back in lakh and sent (as exact
    Indian digits) only after "haan"; "Say it again" asks again; nothing is stored before the yes."""
    voice_env.fake.transcripts = ["pachchees lakh nahi, 45 lakh", "haan", "411 001", "411001"]
    page = mic_page([], total=120)
    page.get_by_role("button", name="Home Loan", exact=True).click()
    expect(page.locator(".msg.kind-question .q-text").last).to_have_text("How much loan does the customer require?")
    page.get_by_role("button", name="Talk to 9paisa").click()
    expect(page.locator(".voice-caption")).to_contain_text("How much loan does the customer require?")   # read out first
    _hold_mode(page)
    users = page.locator(".msg.user").count()

    _say(page)                                                        # "pachchees lakh nahi, 45 lakh"
    expect(page.locator(".voice-caption")).to_contain_text("I heard 45 lakh rupees. Correct?")
    expect(_state(page)).to_have_attribute("data-voice-state", "confirming", timeout=30_000)
    assert page.locator(".msg.user").count() == users                 # nothing stored before the yes
    _say(page)                                                        # "haan"
    expect(page.locator(".msg.user").last).to_have_text("45,00,000", timeout=30_000)
    expect(page.locator(".msg.kind-question .q-text").last).not_to_have_text("How much loan does the customer require?")
    q2 = page.locator(".msg.kind-question .q-text").last.inner_text()
    expect(page.locator(".voice-caption")).to_contain_text(q2[:30], timeout=30_000)                     # the next one is read

    if "PIN" in q2:                                                   # read-back, "Say it again", then "Yes, correct"
        _say(page)                                                    # "411 001"
        expect(page.locator(".voice-caption")).to_contain_text("I heard PIN code 4 1 1 0 0 1. Correct?")
        page.get_by_role("button", name="Say it again").click()
        expect(page.locator(".voice-caption")).to_contain_text("Okay. Say it again.")
        n = page.locator(".msg.user").count()
        _say(page)                                                    # "411001"
        expect(page.get_by_role("button", name="Yes, correct")).to_be_visible(timeout=30_000)
        assert page.locator(".msg.user").count() == n
        page.get_by_role("button", name="Yes, correct").click()
        expect(page.locator(".msg.user").last).to_have_text("411001", timeout=30_000)
    assert len(voice_env.fake.transcriptions) >= 2


def test_a_spoken_case_description_is_confirmed_and_the_result_is_spoken(voice_env, mic_page):
    """Stage 5: a whole case said in one go is read back before it is used; "find suitable banks" said aloud runs the
    match; the result is spoken from the card's own values, with the disclaimer."""
    from tests.e2e.conftest import answer_all
    voice_env.fake.transcripts = ["find suitable banks"]
    page = mic_page([], total=120)
    page.get_by_role("button", name="Home Loan", exact=True).click()
    assert answer_all(page) >= 20                                     # typed: the case is ready to match
    page.get_by_role("button", name="Talk to 9paisa").click()
    _hold_mode(page)
    _say(page)                                                        # "find suitable banks"
    result = page.get_by_role("region", name="Recommendation")
    expect(result).to_be_visible(timeout=60_000)
    cap = page.locator(".voice-caption")
    expect(cap).to_contain_text("Policy Match", timeout=60_000)
    expect(cap).to_contain_text("Sample Lender A")
    expect(cap).not_to_contain_text("UM-SAMPLE")                     # UM codes are never read aloud
    page.wait_for_function("() => document.querySelector('.voice-caption')?.textContent.includes('Say more') || "
                           "document.querySelector('.voice-caption')?.textContent.includes('final decision')")

    page.get_by_role("button", name="End voice").first.click()       # a new chat: describe the case by voice
    page.get_by_role("button", name="New chat").first.click()
    voice_env.fake.transcripts = ["Salaried, 34, takes home 1,50,000, wants 45 lakh for a resale flat in Pune", "yes"]
    page.locator(".composer .mode-btn").click()
    page.get_by_role("menuitemradio", name="Describe a loan case").click()
    page.get_by_role("button", name="Talk to 9paisa").click()
    _hold_mode(page)
    _say(page)
    expect(page.locator(".voice-caption")).to_contain_text(
        "I heard: Salaried, 34, takes home 1.5 lakh, wants 45 lakh for a resale flat in Pune. Correct?")
    assert page.locator(".msg.user").count() == 0                     # not used before the yes
    _say(page)                                                        # "yes"
    expect(page.locator(".msg.user").first).to_contain_text("Salaried, 34", timeout=30_000)


def test_document_chat_question_by_voice(voice_env, mic_page):
    """Stage 6: upload by tap, ask by voice. A question asked while the file is still being read waits (the partner
    is told once) and is asked when it is ready; the answer is spoken; the same question typed gets the same answer."""
    from tests.e2e.test_e2e_partner import SANCTION
    question = "What is the processing fee?"
    voice_env.fake.transcripts = [question]
    page = mic_page([], total=120)
    page.get_by_role("button", name="Document Chat").click()
    page.locator("input[type=file]").first.set_input_files(
        {"name": "sanction-letter-test.txt", "mimeType": "text/plain", "buffer": SANCTION.encode()})
    page.get_by_role("button", name="Talk to 9paisa").click()
    _hold_mode(page)
    _say(page)
    # Asked while the file may still be being read: the question must not be lost; it goes once a file is ready.
    # (Whether the "Still reading" note was needed depends on how fast the server read the file, so it is not
    # asserted here; the hold-and-send itself is what this checks.)
    expect(page.locator(".msg.user").last).to_have_text(question, timeout=60_000)
    spoken = page.locator(".msg.assistant").last
    expect(spoken).to_contain_text("Sample Lender A", timeout=30_000)
    expect(page.locator(".voice-caption")).to_contain_text("80 percent", timeout=30_000)
    expect(page.locator(".voice-caption")).not_to_contain_text("Rahul")             # the borrower's name is not read

    page.get_by_role("button", name="End voice").first.click()
    ask = page.get_by_role("textbox", name="Ask about your documents")             # the same question, typed
    ask.fill(question)
    ask.press("Enter")
    expect(page.locator(".msg.assistant")).to_have_count(2, timeout=30_000)
    expect(page.locator(".msg.assistant").last).to_contain_text("Sample Lender A", timeout=30_000)
    page.wait_for_timeout(500)
    typed = page.locator(".msg.assistant").last.locator(".md").first.inner_text()
    assert spoken.locator(".md").first.inner_text() == typed                        # voice asks exactly what typing asks


def test_full_voice_view_shortcut_and_a_dark_phone(voice_env, mic_page):
    """Stage 7: Ctrl+Shift+Space starts and ends voice; the full view (orb, large captions, the same buttons) opens
    from the bar and Esc goes back; on a 390 px phone in dark mode nothing scrolls sideways and the buttons are
    44 px touch targets where the pointer is coarse (here: fine, so only the width is checked)."""
    voice_env.fake.transcripts = [Q1]
    page = mic_page([(1.0, 2.6)], total=40, viewport=(390, 844), dark=True)
    # the shortcut works once voice is known to be available here, which is when the microphone button appears
    expect(page.get_by_role("button", name="Talk to 9paisa")).to_be_enabled()
    page.locator("body").click()
    page.keyboard.press("Control+Shift+Space")                      # the shortcut starts voice
    expect(_state(page)).to_be_visible(timeout=15_000)
    assert page.evaluate("document.documentElement.scrollWidth") <= 390
    page.locator(".voice-bar").get_by_role("button", name="Full screen").click()
    view = page.get_by_role("dialog", name="Voice")
    expect(view).to_be_visible()
    expect(view.locator(".voice-orb")).to_be_visible()
    expect(view.locator(".voice-caption.big")).to_contain_text("80 percent", timeout=40_000)   # captions in the view
    bg = page.evaluate("getComputedStyle(document.querySelector('.voice-full')).backgroundColor")
    assert bg not in ("rgb(255, 255, 255)", "rgba(0, 0, 0, 0)")    # the dark theme's background, not white
    assert page.evaluate("document.documentElement.scrollWidth") <= 390
    page.keyboard.press("Escape")                                   # back to the bar, still talking
    expect(view).to_have_count(0)
    expect(_state(page)).to_be_visible()
    page.keyboard.press("Control+Shift+Space")                      # the shortcut ends voice
    expect(page.locator(".voice-bar")).to_have_count(0)
    expect(page.locator(".msg.user").last).to_have_text(Q1)


def test_voice_and_typing_share_one_conversation(voice_env, mic_page):
    voice_env.fake.transcripts = [Q1, Q3]
    page = mic_page([(1.0, 2.6)], total=90)
    page.get_by_role("button", name="Talk to 9paisa").click()
    expect(page.locator(".msg.user").last).to_have_text(Q1, timeout=30_000)
    expect(_state(page)).to_have_attribute("data-voice-state", "listening", timeout=40_000)

    box = page.get_by_role("textbox", name="Ask anything")                    # typing while voice is on
    box.fill(Q2)
    box.press("Enter")
    expect(page.locator(".msg.user")).to_have_count(2)
    expect(_state(page)).to_have_attribute("data-voice-state", "speaking", timeout=30_000)    # its answer is spoken
    expect(_state(page)).to_have_attribute("data-voice-state", "listening", timeout=40_000)

    page.get_by_role("button", name="Hold to talk").click()                    # noisy room: hold to talk
    hold = page.get_by_role("button", name="Hold to talk")
    hold.hover()
    page.mouse.down()
    page.wait_for_timeout(1200)
    page.mouse.up()
    expect(page.locator(".msg.user")).to_have_count(3, timeout=30_000)
    expect(page.locator(".msg.user").last).to_have_text(Q3)
    chats = page.get_by_role("navigation", name="Chats")
    expect(chats.get_by_text(Q1)).to_have_count(1)                            # one conversation, titled by the first
    assert len(voice_env.fake.transcriptions) == 2
