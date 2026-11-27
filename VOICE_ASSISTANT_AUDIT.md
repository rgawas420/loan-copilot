# Voice assistant: Stage 0 audit (2026-11-27)

Stage 0 of `VOICE_ASSISTANT_PROMPT.md`. No product code was changed. This file records what the code search found,
what speech would cost, what changes in the plan because of it, and the decisions needed before Stage 1.

---

## 1. Where voice plugs in (section 2 of the prompt, checked against the code)

| Mode | What the web app really calls | Notes |
|---|---|---|
| New Chat questions, free-text case, follow-ups | `Composer.jsx` `onSend(text, mode)` -> `useConversation.send` -> `/api/questionnaire/answer`, `/api/chat/stream` (`mode: "ask"`), the case intake | One entry point for all four composer modes (`kb`, `ask`, `answer`, `describe`). A transcript handed to `onSend` is indistinguishable from typing. |
| New Chat recommendation | `/api/recommend/stream` (`step` events, then one `result` object) | The result is structured (status, lender, programme, eligibility). The spoken summary can be built from that object, not from markdown. |
| **Knowledge Base Chat** | **`/api/chat/stream` with `mode: "kb"`**, not `/api/kb/ask` | Correction to the prompt: `/api/kb/ask` is the older non-streaming route. Voice uses the streaming one, like the screen. |
| Document Chat | `DocumentChat.jsx` `send(q)` -> `/api/doc-chat/sessions/{sid}/ask` | Its own composer and its own `send`. Voice needs a second, small hook-up here. |

**Questions and options.** `/api/questionnaire/next` returns `key`, `text`, `options`, `kind`, `placeholder`. That is
enough for voice to read a question aloud, offer its options and decide when to read a number back (`kind` is
`pin`, `amount`, ...). Matching a spoken option uses the existing `match_option` on the server, through the same
`/answer` call as a typed answer. `eligibility.num` already reads "85 thousand", "hazar", "1.2 cr" and mixed units
(fixed f624fd4).

**Stop and billing.** The Stop button already exists in both chats (`AbortController`: `useConversation.js` 239,
420; `DocumentChat.jsx` 533, 688). On the server, a stream that ends early is settled as `"stopped"`
(`routes.py` 405-472, `doc_chat.py` 238-282), and the usage it used is recorded. Barge-in can call this same stop.
One open point: `spend.py` says a model call already running is allowed to finish. An interrupted answer may still
cost its full model call. Stage 3 measures this with a test and does not assume it.

**Switches.** Feature switches are plain strings in `app/core/config.py` (`ai_engine`, `loan_checklist`,
`report_patterns`, `new_questionnaire`). `VOICE_ASSISTANT` follows the same pattern.

**Plans.** Plans have per-feature fields (`rag_enabled`, `max_file_mb`, `byok_allowed`, ...) in
`app/services/billing.py`. Voice needs `voice_enabled` and a voice allowance on the plan.

**Browser.** The main app sends no Content-Security-Policy or Permissions-Policy header that would block the
microphone (the only CSP is on support attachments). Production is HTTPS. iOS Safari and the installed PWA
(`pwa.js`) need a real-device check in Stage 7.

**Mobile.** `mobile/` is a separate Expo app (a git link, not files in this repo). It has no audio package yet.

---

## 2. Findings that change the plan

### 2a. Figures are rewritten after they stream (most important)
New Chat (`app/rag/chat.py` 1384-1397) and Document Chat (`app/rag/doc_chat_answer.py` 649-696) both send
`replace` after the text has streamed:
- New Chat runs "Double-checking figures against the sources", then a live check and an anchoring pass. Each can
  replace the answer.
- Document Chat swaps the model's figures for the calculation template, repairs lender issues, and may restart the
  answer (`replace ""`) after searching more of the documents.

**What this means:** if voice speaks tokens as they arrive, it can say a figure out loud that the screen corrects a
second later. Under rule 1 ("figures come from code"), that is not acceptable. **Proposal:** speak an answer only
after its checks finish (after `sources` / `verification` / `done`). Fill the wait with one short spoken cue
("Checking the figures"). Speak at once only replies that have no checks: chips, questionnaire questions, read-backs,
the checklist reply and small talk. The cost of this is latency: the first word comes when the answer is complete,
not 1.5 s after the partner stops talking. Stage 4 measures the real wait.

### 2b. Free-typed text is not name-redacted today
The structured case reaches the model without names (`llm_safe_case`). A case description has its mobile number
removed (`intake.redact`). A **free question typed in chat goes to the model as typed**, names included. Voice does
not make that worse at the model, because a transcript is treated exactly like typed text. But the prompt's line
"names in transcripts are redacted exactly as typed text is" would promise more than the app does today. It also
adds a new party: **the speech provider hears the raw audio**, including names, mobile numbers, PAN and account
numbers. This is a separate decision (question 4), and I am not widening redaction without your OK.

### 2c. Usage is counted in tokens; speech is counted in seconds and characters
`usage.record` prices LLM calls per million tokens and has a per-call price (the Tavily web-search precedent).
Speech needs a quantity per call (audio seconds for speech-to-text, characters for text-to-speech). Stage 1 adds
that to the ledger. Every rupee then flows through `spend.add`, so it counts inside the Rs 50,000/month cap and the
seat allowance automatically, and shows in the existing admin screens.

### 2d. Live word-by-word captions need a streaming speech-to-text service
The cheap option (Groq Whisper) transcribes one utterance after the partner stops talking. Captions then appear
about half a second after each sentence, not word by word. True live captions need a streaming service, which costs
more and is a new vendor, or the browser's own recogniser, which sends audio to Google and is Chrome-only.
**Proposal:** captions per utterance at launch.

### 2e. OpenAI's small speech models are being retired
Reported shutdown dates: `gpt-4o-mini-tts` on 6 Jan 2027 and `gpt-4o-mini-transcribe` on 26 Feb 2027. Building on
them now would mean a migration within weeks. They are fallback candidates at most.

---

## 3. Providers and cost

Rs 88/USD (the app's `usd_to_inr`). Prices were checked from public listings on 2026-11-27 and **must be confirmed on
each provider's own pricing page before Stage 1**. No live audio test was run: it needs recorded phrases and paid
API calls, so it waits for your OK (question 9).

**Assumed voice turn:** partner speaks about 10 s; the spoken reply is about 35 s, or roughly 450 characters.

| Provider | Kind | List price | Per voice turn | Notes |
|---|---|---|---|---|
| Groq Whisper large-v3-turbo | speech-to-text | $0.04 / audio hour, 10 s minimum per request | **about Rs 0.01** | Same Groq account as `LLM_PROVIDER=groq`; fast; one utterance at a time; handles Hindi and English; Hinglish quality to be tested |
| OpenAI gpt-4o-mini-transcribe | speech-to-text | about $0.003 / min | about Rs 0.04 | Retiring Feb 2027 |
| Sarvam Saarika / Saaras | speech-to-text | Rs 30 / audio hour | about Rs 0.08 | Indian provider, billed in rupees, built for Indian languages and code-mixed speech; new vendor account |
| Browser speech recognition | speech-to-text | free | Rs 0 | Chrome sends audio to Google; Firefox has none; iOS uneven; no control over Hinglish |
| Sarvam Bulbul v3 | text-to-speech | Rs 30 / 10,000 characters (v2: Rs 15) | **about Rs 1.35** (v2: Rs 0.68) | Indian English, Hindi, Marathi voices; pronounces Indian names and amounts |
| Groq Orpheus (English) | text-to-speech | $22 / 1M characters | about Rs 0.87 | English only, preview, 200 characters per request |
| OpenAI gpt-4o-mini-tts | text-to-speech | about $0.015 / min (estimate) | about Rs 0.77 | Retiring 6 Jan 2027 |
| Browser speech synthesis | text-to-speech | free | Rs 0 | Quality depends on the device; Indian English voices exist on most phones |

**What it adds up to:**
- Speaking the answer is the cost. Listening is almost free.
- With Groq speech-to-text + Sarvam Bulbul v3, a turn costs about **Rs 1.36** in speech, on top of the answer's model
  cost. Read-backs add about Rs 0.15 each.
- A partner using 20 voice turns a day for 25 days is about **Rs 680 a month** in speech alone. That is more than
  the Starter plan's price (Rs 299).
- The whole Rs 50,000 monthly cap would cover about **36,000 voice turns**, with nothing left for typed answers.
- Halving the spoken length (about 15-20 s) halves the main cost. Browser speech as the "standard voice" cuts it
  to almost zero.

**Recommendation:**
- Speech-to-text: **Groq Whisper**, with Sarvam as the fallback. **Superseded by the probe (3a): use full large-v3,
  not turbo.** That is about Rs 0.03 per turn instead of Rs 0.01.
- Text-to-speech: **Sarvam Bulbul** as the premium voice, with **browser speech** as the free voice and the fallback.
- Per-plan voice minutes, a short default spoken answer (about 20 s, "say 'more' for the rest"), and voice off on
  the Free plan.
- Speech always runs on 9paisa's keys, also for BYOK users. A BYOK key is an LLM key, and none of their providers
  covers Sarvam text-to-speech.
- No realtime speech-to-speech model.

### 3a. Live probe (2026-11-27, approved under decision 9)

**Method:** 10 made-up partner phrases (no customer data) were spoken by OpenAI `gpt-4o-mini-tts` with an Indian
English accent, then transcribed. Each transcript was checked for the facts that matter: numbers, PIN, lender
words, city. Script: scratchpad `voice_probe.py`. Total spend was under Rs 5. **Limit:** this is clean synthetic
audio. Real office audio (noise, phone microphones, accents) will do worse, so Stage 4 repeats the test with
recorded partner speech.

**First pass** (`language=en`, loan-terms hint):

| Model | Facts right | Median / max delay |
|---|---|---|
| Groq `whisper-large-v3-turbo` | 34/35 by the regex | 579 / 1,016 ms |
| OpenAI `gpt-4o-mini-transcribe` | 27/35 | 1,219 / 2,093 ms |

The regex score hides one dangerous result. In the Hinglish phrase "salary pachaas hazaar ... pachchees lakh", Groq
turbo returned **"$50,000,000 ... $25,000,000"**: it translated the sentence, added dollars and multiplied the
amounts. OpenAI wrote both Hinglish phrases in Devanagari, which the app's parsers cannot read.

**Retest of the Hinglish phrases** (Groq, both Whisper models, four settings each):

| Setting | "pachchees lakh" came out as | "Bajaj ka FOIR kitna..." | English phrase |
|---|---|---|---|
| turbo, any setting | **25,000,000** (2.5 crore: wrong in every setting) | right with hint; Devanagari without | right |
| large-v3, no language | 25,00,000 (right), in mixed Devanagari | Devanagari | "$85,000 ... $40,000", "Tane" |
| **large-v3, `language=en` + hint** | **"25 lakh"** (right, Roman script) | right | right amounts; "Thane" heard as "Dhane" |

**Conclusions:**
- Use **Groq `whisper-large-v3` (full), `language=en`, with a fixed loan-terms hint**. It costs $0.111/hour, about
  **Rs 0.03 per turn**, still negligible. Do **not** use turbo.
- No setting was perfect, so **read-back is required**, not optional:
  - for every spoken number (decision 6, now backed by evidence);
  - also for city and lender names that fill the case (Thane / Dhane).
- Stage 2 adds a deterministic **transcript clean-up** before text reaches the app:
  - drop `$`;
  - flag a transcript with Devanagari or Urdu script ("say it again, or type it");
  - turn "25,00,000" and "25 lakh" into the same value;
  - refuse amounts that grew by a factor of 10 or more against the question's `AMOUNT_RANGE`.
- Sarvam (built for code-mixed Indian speech) is the fallback. It is untested because there is no `SARVAM_API_KEY`;
  test it in Stage 1 once a key exists.

---

## 4. Decisions (answered 2026-11-27: "go with all recommendations")

| # | Decision |
|---|---|
| 1 | Speech-to-text: Groq Whisper (**large-v3, not turbo**: see 3a), Sarvam fallback. Text-to-speech: Sarvam Bulbul, with browser speech as the free voice and the fallback. |
| 2 | Voice off on Free. Monthly voice minutes per seat: Starter 60, Pro 300, Business 1,000. Counted inside the Rs 50,000 cap. |
| 3 | Speech always runs on 9paisa's keys, also for BYOK users, counted in the seat allowance. |
| 4 | Transcripts only, no audio kept. Raw audio goes to the chosen speech provider. **Name redaction of free-typed questions: not approved. No recommendation was given, and it changes today's typed chat. Today's behaviour is unchanged unless you say so.** |
| 5 | English + Hinglish at launch. |
| 6 | Every spoken number is read back (and city / lender names that fill the case: 3a). |
| 7 | Speak only after the figure checks finish. Default spoken length about 20 s ("say 'more'"). Voice: the partner chooses; default a female Indian-English voice. |
| 8 | Captions per utterance at launch. |
| 9 | Live probe: done (3a). |
| 10 | Web and the installed PWA first; `mobile/` later. |

**Still needed from you for Stage 1:** a Sarvam account and `SARVAM_API_KEY` (text-to-speech and fallback
speech-to-text). Until then, Stage 1 can build and test with Groq speech-to-text and browser speech, with the
Sarvam adapter behind a fake in tests.

---

## 4a. Original questions (as asked)

1. **Speech providers:** Groq Whisper for listening + Sarvam Bulbul for speaking, with browser speech as the free
   fallback (recommended)? Or browser speech only (free, uneven quality), or another pair?
2. **Voice and plans:** off on the Free plan (recommended); voice minutes per paid plan (proposal: Starter 60,
   Pro 300, Business 1,000 a month per seat); and should voice count inside the Rs 50,000 cap (recommended) or get
   its own cap?
3. **BYOK:** speech always on 9paisa's keys and counted in the seat allowance (recommended)?
4. **Privacy:** transcripts only, no audio kept (recommended)? Is sending raw audio to the chosen provider
   acceptable? And should free-typed questions (typed or spoken) get name and number redaction before the model?
   That is a change to today's typed chat as well (finding 2b).
5. **Languages at launch:** English + Hinglish (recommended), or also Hindi / Marathi?
6. **Number read-back:** every spoken number (recommended), or only numbers that feed a rule or formula?
7. **Spoken answers:** speak only after the figure checks finish (recommended, finding 2a), even though the first
   word comes later? Default length about 20 s (recommended for cost) or 30-45 s? Voice: male, female, or the
   partner's choice?
8. **Captions:** per utterance at launch (recommended, finding 2d), or pay for live word-by-word captions?
9. **Live provider test:** OK to spend about Rs 50 on API calls to test 10 real partner phrases on the shortlisted
   providers (accuracy and delay), using phrases I record with text-to-speech or that you record?
10. **Mobile app:** web (including the installed PWA) first, `mobile/` later (recommended)?

---

## 5. Test baseline (before any voice code)

All non-golden tests (golden files and `test_gate` excluded; e2e excluded): **3,401 passed, 1 xfailed** in 18 min
(2026-11-27, commit 4e52be6 plus the two untracked prompt files).

---

## 6. Stage 1 (2026-11-27): the voice service, behind the switch

**What was built:**
- `app/services/voice.py`: the switch, the rollout gate, admission, the providers, fallback and metering.
- `app/api/voice.py`: three routes.
  - `GET /api/voice/config`
  - `POST /api/voice/transcribe` (one utterance, multipart)
  - `POST /api/voice/speak` (MP3)
- **Plans:** a `voice_minutes` field (also in the admin plan API). When the column is first added, the seeded plans
  get Starter 60, Pro 300, Business 1,000. Free and every other plan get 0.
- **Ledger:** `usage.record(cost_usd=, units=, unit=)` adds calls priced by quantity, plus `units` / `unit` columns.
  Voice rows have feature `voice`, purposes `speech_to_text` / `text_to_speech`, and units `audio_s` / `chars`.
- **Settings:** `VOICE_ASSISTANT`, `VOICE_ASSISTANT_ONLY`, `SARVAM_API_KEY`, the provider, model and speaker
  settings, and the price settings. All are in `.env.example`.

**How it behaves:**
- **Off:** with the switch off, or for an account the rollout leaves out, every voice route answers 404. No other
  route, screen or answer changes. Nothing in the chats calls voice yet; the frontend comes in Stage 3.
- **Provider keys stay on the server:** the browser sends audio to our server, which calls the provider. No
  short-lived browser tokens are needed.
- **Admission:**
  - plan voice minutes (when plan limits are on);
  - the team seat;
  - the seat's rupee allowance (AI-allowance plans);
  - the monthly AI budget (`spend.admit`).
  All of these are checked before any provider call. Nothing is held, because a voice call costs paise. Calls in
  flight at the limit can end slightly over, as stated in `voice.py`.
- **Charges:** each provider call is one ledger row. It counts in the Rs 50,000 budget and in the seat's rupee
  allowance, and adds no tokens to a token plan.
  - Groq is charged its 10-second minimum.
  - Minutes count the audio's real length, plus speech in the paid voice (characters / 15).
  - The device's own voice costs nothing and uses no minutes.
- **Fallback:**
  - Listening: Groq, then Sarvam. Only providers with a key are tried. If none works: 503 `voice_unavailable`
    ("Type your message instead") and no charge.
  - Speaking: no Sarvam key, or a Sarvam failure, gives 503 `use_browser_voice` and no charge. The app then uses
    the device's voice.
- **Privacy:** audio is read into memory for the call only and never stored. Transcripts are never logged. A
  provider failure logs only the provider and the error type.

**Tests:** `tests/test_voice_service.py` has 23 tests, with fake providers (no network). They cover:
- the switch, logged out, rollout by admins and by email;
- the seeded minutes, admin editing, Free refused, minutes running out, limits off;
- the ledger and the budget figure, no tokens added, the seat allowance, the budget refusing before any provider
  call;
- Groq to Sarvam fallback billed once, clamped seconds, all providers down, no keys;
- upload type and size;
- the device voice, the paid voice metered, the speaker choice, the Sarvam failure, the length limit;
- no transcript in the logs.

**Live check of the real Groq adapter** (2 + 4 calls, about Rs 0.1):
- The request is accepted, and the audio length comes back for metering.
- Hinglish "pachchees lakh" came back as "25,00,000", which is correct (Indian grouping).
- "Thane" was again heard as "Dhane".
- Groq's delay was **1.0–7.3 s per utterance** from its Mumbai region (0.4–1.0 s this morning). It is not caused by
  the response format. The provider calls now reuse one open connection. This latency is the biggest risk to the
  "first word fast" goal. Stage 4 measures it end to end, and the fallback order can be swapped if Sarvam is faster.

**Not done in Stage 1:**
- The Sarvam adapters are written against Sarvam's public API docs (saaras:v4 with `mode=translit`, bulbul:v3 with
  MP3), but never called: there is no `SARVAM_API_KEY`. The first real call, and an ear-check that `priya` is
  female, wait for the key.
- The admin console screens for voice minutes and cost are Stage 7. The data is already in the ledger.

---

## 7. Stage 2 (2026-11-27): the spoken answer, transcript clean-up and read-back

Everything in `app/rag/speech_text.py` is plain code: no model and no cost.

**`speech(markdown, start, seconds=20)`: the part of a written answer to say now.**
- Amounts are said the Indian way: Rs 38,50,000 is "38.5 lakh rupees"; 1.2 cr is "1.2 crore".
- Percent, p.a., dates, PIN codes (digit by digit), "x" (times), "~" (about), ≤ and ≥ become words. Citations,
  links (their words are kept), emoji, markdown and code blocks are dropped.
- **Tables are never read cell by cell:**
  - lender tables become one line per status ("Policy Match: HDFC Bank. Conditional Match: Bajaj Housing.
    Unverified: ICICI Bank."), with 4 or more lenders in a status counted;
  - other tables become "The details are on screen."
- **Never spoken:** the bankers table (names and phone numbers: "Banker contacts are on screen."), UM codes,
  sources, and any 10-digit mobile number ("the number on screen").
- **Length:** about 20 s of whole sentences, then "Say more for the rest". `next` continues from where the last part
  stopped.
- **Never dropped:** red flags (the heading and every line under it), "lender rule not loaded" and "Unverified" are
  said in the first part even when the cut falls before them, and are not repeated later. The disclaimer is said
  once, at the end of the first part, and only when the answer carries it.

**`clean_transcript(text)`**
- Removes "$" and "USD" added to Indian amounts.
- Returns warning `"script"` when the speech came back in Devanagari or Urdu. `/api/voice/transcribe` now returns
  `warning`.

**`readback(text, question, loan_type)`: for a questionnaire answer.**
- Returns the value to send and the sentence to confirm it first ("I heard 25 lakh rupees. Correct?").
- **Covers:** amounts, amount lists, PIN, mobile, CIBIL ("not checked" too), age, years, months, percent, counts and
  dates.
- **"Do Not Know"** only where the question offers it (`*_dk` kinds), including Hinglish ("pata nahi").
- **Not confirmed:** options, tick-several and words go to the server unchanged, and the server matches and checks
  them as today.
- **Never sent:** unclear answers and the wrong script ("Say it again, or type it").
- **Range warning:** a loan amount ten times outside the category's `AMOUNT_RANGE` is called out ("far outside the
  usual range for a Personal Loan").
- The questionnaire's own checks and confirmations still run after the yes.

**Routes:** `POST /api/voice/speech` and `POST /api/voice/readback`. Both follow the switch and cost nothing.

**Tests:** `tests/test_voice_speech.py`, 49 tests. All 72 voice tests pass.

**Known limit:** Hindi number *words* ("pachchees lakh" written as words) are not parsed, and the partner is asked to
say it again. Whisper with the settings from 3a writes "25 lakh" in digits, so this shows up only if the speech
service writes the words out.

---

## 8. Stage 3 (2026-11-27): the voice loop in the browser, and a fix to Stop

### The loop (`frontend/src/voice/`)

- **`input.js`: the microphone and voice detection.**
  - **Recording:** the browser's echo cancellation, noise suppression and gain control are on. A noise floor adapts to
    the room. Recording starts on the first loud moment as a trial, so the first syllable is kept; a click or a cough
    is dropped.
  - **End of turn:** an utterance ends after 0.85 s of quiet, or at the 60 s limit.
  - **While 9paisa speaks,** a stricter threshold applies, so leftover echo is not taken as an interruption.
  - **Hold-to-talk** is offered for noisy rooms.
- **`output.js`: speaking.**
  - The paid voice (`/api/voice/speak`) is played sentence by sentence, with the next sentence fetched while one
    plays. Otherwise the device's own voice is used, preferring Indian English. Any failure of the paid voice switches
    to the device voice for the rest of the session.
  - `stop()` silences everything at once.
  - **iOS:** one audio element is started in the tap that turns voice on (a silent WAV built in code) and reused for
    every piece.
  - A safety timer covers device voices that never report their end.
- **`useVoice.js`: the loop.** Listen, then text, then **the chat's own `send`**, then the finished answer, then
  `/api/voice/speech`, then speak, then listen again.
  - **When it speaks:** only when the chat is no longer busy, so after the figure checks (finding 2a). Every new
    assistant message is spoken, typed turns included, so voice and typing share one conversation.
  - **Interrupting:** silence, plus the chat's own `stop()`. The new words are held and sent once the stopped answer
    has closed.
  - **Spoken commands:** "stop" / "bas" stop the voice; "more" / "aur batao" continue a long answer.
  - **A transcript in the wrong script** gets "say it again, or type it".
  - **Ending voice:** a plan refusal ends voice with the reason shown. Moving to another chat ends voice. A new chat
    getting its saved id does not.
- **`VoiceControls.jsx` and `voice.css`:**
  - a microphone next to Send;
  - a voice bar above the composer: status, level meter, captions ("You: ...", "9paisa: ..."), Stop speaking,
    Hold to talk / Hands-free, End voice;
  - light and dark tokens, 44 px touch targets, reduced motion.
- **Where it shows:** the microphone appears only in the **Knowledge Base mode** of the chat (`VOICE_MODES = ["kb"]`).
  New Chat's questions and follow-ups join in Stage 5, with read-back.

### A bug found and fixed: Stop did not stop the server (before voice; it affects the typed Stop too)

The test written for "an interrupted answer is not billed past the interruption" failed:
- 45 s after the browser hung up, the request was still `reserved`, and the provider's stream had run to the end.
- **Cause:** Starlette cancels the task reading the answer, but the plain generator behind `StreamingResponse` was
  never closed, so its `finally` (settle as "stopped", close the provider stream) never ran.
- **Effects:**
  - each Stop kept one of the plan's "requests at the same time" slots, plus its worst-case cost in the monthly
    budget, until the reservation expired (15 min). After two Stops, a Starter partner would be refused "You already
    have 2 AI requests running".
  - the provider kept generating the whole answer.

**Fix:** `app/core/streaming.py` `close_on_disconnect()` wraps the chat, recommendation and Document Chat streams. It
closes the generator in a worker thread when the stream ends for any reason, after any step in progress returns, and
shielded from the cancellation. **Now:** a stopped answer is settled `stopped` at once, the provider stream is cut,
and the ledger records only the words received (`estimated`).

### Tests

**`tests/system/test_system_voice.py` (real server, 3 tests):**
- voice is off and reaches no provider;
- a stream stopped after two words is settled `stopped`, the provider stream is cut, and fewer tokens are billed than
  the full answer;
- a server with voice on:
  - refuses the Free plan;
  - transcribes over HTTP through the fake Groq endpoint with `whisper-large-v3`;
  - meters 3 s on a plan with 5 minutes;
  - tells the app to use the device voice when there is no paid voice;
  - keeps the transcript out of the logs.

**`tests/e2e/test_e2e_voice.py` (Chromium with a fake microphone playing a generated WAV, 4 tests):**
- the microphone is hidden when voice is off;
- a spoken question becomes the chat's question:
  - its answer is spoken only once complete;
  - the captions say "80 percent" with no citation;
  - the written answer still says "80%";
- talking over a slow answer:
  - stops it ("Stopped"), and the provider stream is cut;
  - the new question is then asked and answered;
- voice, then typing (its answer is spoken), then hold-to-talk all land in one conversation.

**Harness:**
- the fake provider now answers `/audio/transcriptions` and has a per-word delay; a cut stream is counted;
- e2e has a shared `playwright_driver` fixture.

**Not covered here:** real devices (iOS Safari, Android Chrome, Bluetooth headsets) and real echo while the paid voice
plays. Headless Chromium has no audio output, so the echo threshold is untested. That check is Stage 7.

**Regression after stages 2-3:** 3,476 passed, 1 xfailed. That is the 3,401 baseline plus 75 voice tests, with the
Stop fix included.

---

## 9. Stage 4 (2026-11-27): Knowledge Base by voice, measured

### Measured latency

**Setup:** a real server with real Groq for listening (`whisper-large-v3`) and answering, the sample knowledge base,
and production's answer settings (live claim check on, `AI_ENGINE=on`). Fallback provider off, to measure Groq alone.
Questions were spoken by the Windows voice (WAV), 8 turns over two runs, a few rupees in all. Script: scratchpad
`voice_latency.py`.

| Step | Typical | Notes |
|---|---|---|
| End-of-speech wait (browser) | 0.85 s | `input.js` SILENCE_MS |
| Listening (upload + Groq) | 0.5–1.5 s | median 0.6 s |
| Answer complete, figures checked | 1–9 s | median about 4.5 s; **27–33 s twice**, see below |
| Spoken version (`/api/voice/speech`) | under 0.04 s | plain code |
| **First word heard** | **about 5–11 s** | plus the first sound of the voice |

**What this means:**
- **The slow answers were Groq rate limits** on this development key: `429 Too Many Requests`, then the SDK retries
  after 1–2 s, repeatedly. A Knowledge Base answer makes several model calls (rewrite, answer, live check), so a busy
  key hits the limit. In production `LLM_FALLBACK_PROVIDER=openai` takes over on a rate limit. This is not a voice
  problem, but voice makes the wait more noticeable.
- **"Speak only after the figure checks" (decision 7) costs most of the time.** Speaking while the answer streams
  would start at the first token (1–4.5 s) but could say figures that are then corrected. Decision 7 stands, so the
  wait is filled instead (below).

### Built

- **Spoken cues while waiting:** "One moment." at 2 s, and "Still checking the figures." at 10 s, at most two per
  turn. They show in the captions and stop the moment the answer is ready. With the paid voice, each phrase's audio is
  fetched once a session and replayed (`VoiceOutput.cue`).
- **Turn timings:** with `localStorage.voiceDebug = "1"`, the browser console logs listen / answer /
  first-word-after-speech times for each turn, with no words logged. This is for measuring on real devices.
- **Fix:** the model cites as 【S1】 (full-width brackets), which the spoken version would have read out. It is now
  removed (test added).

### Tests

- e2e: 5 voice tests, including a slow answer that gets "One moment." and is then spoken.
- The interruption test now proves that only the second answer's provider stream ran to the end. The first stream
  was cut. With no word delay, the fake can write a short answer into the socket buffer before the server closes it,
  so the test keeps the delay.
- `test_voice_speech.py` 50 tests.

### Not done: recorded partner speech

Stage 0 promised a repeat of the accuracy test with real partner voices: office noise, phone microphones, Marathi and
Hindi accents, real lender names. That needs recordings from you (see the report).

**Heard so far:** the Windows voice saying "Sample Lender B" came back as "sample lender be". Single letters are easy
to mishear; real lender names are longer, so this needs checking with real voices.

---

## 10. Stage 5 (2026-11-28): New Chat by voice

### Built

Voice now works in all four New Chat composer modes: Knowledge Base, follow-ups on a result, answering the
questionnaire, and describing a case. Everything goes through the chat's own actions: `send`, `choose` (the open
question), `confirm` (the questionnaire's "please check this answer"), and `find` (Find suitable banks).

- **The open question is spoken,** with its options ("Options: Salaried, Self-Employed or ..."). When there are more
  than 6 options, the partner is told to pick on screen. Tick-several questions say "tick them on screen".
- **Read-back before anything is stored** (decision 6):
  - **An answer to the open question:** "I heard 45 lakh rupees. Correct?" It is stored only after a yes ("yes",
    "haan", "ji", "theek hai", "sahi hai"...) or the **Yes, correct** button.
    - "no" / "nahi" asks again;
    - "no, 45 lakh" is taken as the correction;
    - the **Say it again** button also asks again.
  - **Amounts are sent exact, in Indian digits** ("45,00,000"). The rounded spoken form ("1.23 crore") is only ever
    said.
  - **Any other message holding a figure** (a whole case description, "what if CIBIL is 720") is read back whole
    first: "I heard: ... Correct?". A message with no figure is sent at once.
  - **The questionnaire's own checks still run after the yes.** Its "Please check this answer" is spoken, and "yes"
    confirms it exactly as its button does.
- **"Find suitable banks" / "lender dikhao" / "bank dhundo"** runs the match when the case is ready.
- **The result is spoken** from the card's own values (`ResultView.resultSpeechText`):
  - the status, the best fit, the indicative eligibility;
  - the other lenders by status, red flags and what is missing;
  - the disclaimer.
  - Never banker contacts or UM codes.
- **Voice started while a question is open** reads that question first.

### Fixes found by the new tests

- **Hold-to-talk dropped every recording** (`input.js`): `end()` cleared the hold flag before the recording's stop
  callback read it, so a short hold was taken as a click. Partners in noisy rooms would have been unable to talk.
- **A finishing "One moment." cue could blank the answer's caption** and switch off the echo guard while the answer
  was being spoken. The cue now tidies up only if nothing newer has started.
- **A failed spoken-version request left voice silent.** It now retries once after a 429, then says "The answer is on
  screen.".
- **The spoken version left "1,50,000," as digits** when a sentence comma followed. It now says "1.5 lakh".

### Tests

- **`tests/test_voice_newchat.py`, 32 tests:** every loan type, in today's questionnaire (15) **and** the new
  category-wise one (`NEW_QUESTIONNAIRE` + `NEW_LOAN_TYPES` on, 17), is walked twice through the real routes. Once with
  typed answers, once with what voice sends after read-back of spoken forms ("45,00,000", "411 001", "pata nahi",
  "98765 00000").
  - The same questions are asked, in the same order.
  - Every stored value is the same figure.
  - `/api/recommend` gives the same status, lender, programme, eligibility and missing fields.
  - Every spoken figure needed a yes.
- **e2e (7 voice tests in all):**
  - the questionnaire by voice: the question read out, "45 lakh" read back, nothing stored before "haan", then stored
    as "45,00,000"; the next question read out; the PIN read back, "Say it again", then "Yes, correct";
  - "find suitable banks" said aloud runs the match, and the result is spoken (Policy Match, the lender, no UM code,
    the disclaimer);
  - a spoken case description is read back whole ("takes home 1.5 lakh") and used only after "yes".
- **Unit:** `test_voice_speech.py` 59 tests (exact Indian digits, whole-sentence read-back, comma fix).

### Not covered

- **Question edit and case memory rewind on spoken turns:** a spoken message is an ordinary user message, so the
  existing edit and rewind apply to it unchanged. There is no voice-specific test.

---

## 11. Stage 6 (2026-11-28): Document Chat by voice

### Built

- **The microphone in Document Chat's composer,** enabled once a file is attached. Files are still uploaded by tap or
  drag.
- **Same path as typing:** a spoken question goes through Document Chat's own `send`, and its Stop is the chat's own
  abort. Answers are spoken once complete, as everywhere. A figure in the question is read back first, as in New Chat.
- **Asked while the documents are still being read:** the question is held, the partner is told once ("Still reading
  your document. I will ask as soon as it is ready."), and it is asked automatically when a file is ready. Before
  this, the existing `send()` simply refused while nothing was readable, so a spoken question would have been lost.
  The "One moment" cues are skipped while this note applies.
- **The first question of a new Document Chat creates its session,** which changes the chat's id from none to an id.
  Voice treats that as the same chat (as with New Chat's draft ids).

### Headline figures in the spoken answer (`speech_text`)

- **Short key-value tables are said** (two columns with a Value / Amount / Figure / Result header, up to 6 rows):
  "Average bank balance (daily): 2.45 lakh rupees. Total credits (6 months): 18.6 lakh rupees. Cheque bounces: 2."
  These are Document Chat's `| Metric | Value |` and the calculators' `| Item | Value |` tables.
  - **Never said:** rows whose label is a name, mobile, phone, e-mail, PAN, Aadhaar, account, address, IFSC, GSTIN or
    contact, and any table under a customer / profile heading.
  - Wider tables (month-wise banking, transaction lists) still say "The details are on screen."
- **"Points to check" and "Flags"** are must-keep like red flags: said even when the 20 s cut falls before them.

### Tests

- **`test_voice_speech.py` (61 tests):**
  - bank-summary figures said, while the account holder's name and account number are not;
  - the month-wise table pointed to the screen;
  - points to check never cut;
  - a customer profile table not read out.
- **e2e `test_document_chat_question_by_voice`:**
  - upload, then ask by voice at once; when the file was still being read, the waiting note is spoken;
  - the question is asked once the file is ready, the answer is spoken, and the borrower's name is not read out;
  - the same question typed gets the identical answer.
  - 3 of 3 runs passed.

**Same figures as typed:** voice sends the very same question text through the very same endpoint. Bank, GST,
financials and income figures therefore come from the same code. The test checks the answers are identical.

**Changed later:** the e2e "Still reading" note became an observation, not an assertion. Whether it is needed
depends on how fast the server reads the file, so asserting it was a race. The hold-and-send is what the test
checks; the note itself is not asserted.

---

## 12. Stage 7 (2026-11-28): screens, admin, guide

### Built

- **Admin:**
  - **Admin › Billing › Overview** shows "Voice (month)": minutes, cost, minutes heard, characters spoken, users. These
    come from `usage.admin_overview()["voice"]`. Voice cost is also in the per-feature breakdown, as "Voice".
  - **The plan form** has "Voice minutes per seat per period (0 = no voice)".
- **Answer quality:** an answer to a spoken question is marked "asked by voice (the answer was read aloud)".
  `via: "voice"` is sent by `/api/chat/stream` and `/api/doc-chat/.../ask` (only `""` or `"voice"` is accepted) and
  stored in the new column `answer_log.via`. A spoken user message keeps `via` in the chat.
- **Partners:**
  - **Minutes left** show in the voice bar when fewer than 10 remain. They start from `/api/voice/config` and go down
    with each utterance.
  - **The full voice view** (Full screen): a large orb (it swells with the voice and pulses while thinking or
    speaking), large captions, and the same buttons. Esc or "Keyboard" goes back.
  - **Ctrl+Shift+Space** (Cmd on a Mac) starts or ends voice.
  - Light and dark tokens; reduced motion; 44 px touch targets on coarse pointers.
- **`/api/health`** reports `voice_assistant`.
- **Docs:** [VOICE_ASSISTANT.md](VOICE_ASSISTANT.md) (guide, release plan, open points), a README section, and
  `.env.example` lines.

### Fixes found by the new tests

- **The full view closed itself on the first message of a new chat.** An empty chat's composer moves from the centre
  to the bottom, which remounted the bar and forgot the view. The view's state now lives in the voice hook.

### Tests

- **`test_voice_service.py` (26):**
  - the admin overview's voice minutes and cost;
  - `via` stored and shown in the answer detail;
  - unknown `via` values refused.
- **e2e `test_full_voice_view_shortcut_and_a_dark_phone`:** a 390 px phone in dark mode.
  - the shortcut starts voice;
  - the full view (orb and big captions) works, with no sideways scroll and a dark background;
  - Esc goes back, and the shortcut ends voice.

### Regression

- **After Stage 5:** 3,517 passed, 1 xfailed (non-golden).
- **The e2e run alongside it had 4 failures.** It was spoiled: the frontend was rebuilt several times during the run,
  and other browser tests ran at the same time. It is re-run on a quiet machine; the final numbers are in the stage
  report.

### Not done here

- **Real devices:** iPhone Safari, Android Chrome, the installed app, a Bluetooth headset, and echo from a phone
  loudspeaker. This needs a person with the phones (VOICE_ASSISTANT.md release step 3).
- **The `mobile/` Expo app** (decision 10: later).
