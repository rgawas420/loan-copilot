# Voice v2: ChatGPT-style voice on the existing voice module

Status: plan only, nothing built. Written 2026-11-30 against the "Master implementation prompt: 9PAISA ChatGPT-style
advanced real-time voice assistant".

Voice v1 (VOICE_ASSISTANT.md, commits f7bf4e8..b5865bf on `byok`) is built and tested but **not deployed** and not
checked on a real phone. v2 is the difference between that module and the master prompt. Nothing in v1 is replaced.
The answer engine, rules engine, formula masters, figure checks, RAG, case memory and permissions stay exactly as they
are. Voice remains an input and output for them.

---

## 1. What v1 already covers (no work needed)

| Prompt section | In v1 | Where |
|---|---|---|
| §3 pipeline | Speech to text, then the existing chat / Document Chat stream, then speech | `app/services/voice.py`, `app/api/voice.py`, `frontend/src/voice/` |
| §5 barge-in | Speaking stops playback at once and closes the answer stream (`close_on_disconnect`). Stricter threshold while speaking, so echo does not interrupt | `useVoice.js`, `input.js`, `app/core/streaming.py` |
| §6 VAD | Adaptive noise floor, start debounce, 850 ms end-of-speech, hands-free and hold-to-talk | `input.js` |
| §7 languages | Hindi / Marathi / Hinglish Whisper prompts, Sarvam fallback, read-back of every amount and city before it is used | `voice.py`, `app/rag/speech_text.py` |
| §9 numbers | Rupees, lakh and percent made speakable on the server | `speech_text.py` |
| §10 playback | Sentence-sized pieces, next one fetched while the current one plays, `stop()` silences everything | `output.js` |
| §11 to §13 | Voice in every New Chat mode, questionnaire, Find banks and Document Chat. One conversation for voice and text. Voice equals typed (test) | `test_voice_newchat.py` and others |
| §20 billing | Plan `voice_minutes`, ledger units and cost, minutes left | `voice.py`, `usage.py` |
| §15 (part) | Stop speaking, end, hold-to-talk / hands-free, full view, Ctrl+Shift+Space | `VoiceControls.jsx` |

## 2. What the prompt asks that is not feasible as written

These are not built. Each has the alternative v2 builds instead.

| Prompt asks | Why not | v2 does instead |
|---|---|---|
| §3 native real-time audio (OpenAI Realtime) | A real-time model writes its own answer. That bypasses the rules engine, formulas and figure checks, which §11 itself forbids. Groq has no real-time API | Keep speech to text, existing engine, speech. Make each step faster (stage 3) |
| §10 audio before the whole answer exists | Answers are spoken only after the figure checks, because the stream can `replace` the text. Speaking early would speak unchecked figures | A spoken acknowledgement at once ("Checking lenders for this case"), then the checked answer. Decision D2 |
| ChatGPT-level latency | Measured first word is 5 to 11 s, mostly answer generation plus checks, not audio | Target first sound under 1.5 s (acknowledgement) and answer audio within 1 s of the checked text |
| §16 speaker selection everywhere | `setSinkId` works only in Chromium. Not Safari, not most mobile browsers | Offer it only where the browser supports it. Hide otherwise |
| §22 background-tab tests | Mobile browsers suspend the microphone in a background tab | Detect it, pause cleanly, resume on return |
| §14 replay of stored audio by default | Conflicts with §18 "no raw audio stored by default" | Replay re-speaks the stored transcript. Audio storage only with D3 |
| §7 Marathi speech quality without Sarvam | Browser Marathi voices are poor or missing, Whisper Marathi is weak | Marathi voice output needs the Sarvam key (D1). Until then, Marathi text plus Hindi or English speech |

## 3. Decisions needed before stage 1

| # | Decision | Recommendation |
|---|---|---|
| D1 | Sarvam API key for Marathi / Hindi speech (paid, about Rs 15-30 per hour of speech) | Get the key. Without it Marathi is not good enough to promise |
| D2 | Keep figure-checked answers before speaking, or speak while generating | Keep the checks. Add the instant acknowledgement |
| D3 | Store raw audio for replay | No. Replay from the transcript |
| D4 | Order: new full-screen UI first or admin Voice Management first | Deploy v1 and test it on real phones first (stage 0), then UI |
| D5 | Neural VAD (Silero, about 2 MB model in the browser) | Yes, behind a switch, after the real-phone check shows it is needed |
| D6 | Real partner recordings (noise, Marathi, Hinglish numbers) for tests | 20 to 30 short clips from partners, with their consent |

**Decided 2026-11-30: all six recommendations accepted.** D1 get the Sarvam key; D2 keep the checks and add the
acknowledgement; D3 no raw audio; D4 stage 0 first; D5 Silero later, only if real phones show the need; D6 collect
20 to 30 consented partner clips. Stage 0's production deploy still needs its own go-ahead (it ships every commit not
yet live, not only voice).

## 4. Stages

Each stage is behind `VOICE_V2` (off / on). Off means v1 exactly as today. Each stage has its own tests and a commit,
and no stage is deployed without approval. Golden tests only with explicit permission.

### Stage 0: deploy v1 and check it on real devices (no new code)
- Deploy v1 with `VOICE_ASSISTANT_ONLY` set to admins, then test it on Android Chrome, iPhone Safari and desktop.
- Record what actually fails: echo, noise, numbers, Marathi, latency per step (`voiceDebug` timings).
- **Exit:** a short findings list that reorders stages 1 to 6 by real pain.

### Stage 1: voice screen and state machine — BUILT 2026-11-30 (local only, not deployed)
Built: `frontend/src/voice/states.js` (table, labels), `useVoice.js` (checked moves, pause / resume, mic and speaker
mute, replay, transcript, interrupted and error states, end summary), `VoiceControls.jsx` (`VoiceScreen`), `voice.css`,
`VOICE_V2` in config and `/api/voice/config` (`v2`). Not in stage 1: the Settings button and language choice (stage 2,
no button shown until it works) and RECONNECTING (stage 3). Tests: `tests/test_voice_v2.py` (switch, every v1 move
allowed, nonsense moves refused, via Node on the real `states.js`), `tests/e2e/test_e2e_voice_v2.py` (every control,
the interruption state).
- Full-screen voice view (back, title, mode, language, settings) with an animated orb driven by the mic level and
  playback level.
- One state machine with explicit allowed transitions. The 8 v1 states map onto the prompt's 15:
  `off`→IDLE, `starting`→INITIALIZING / REQUESTING_MIC_PERMISSION, `listening`→LISTENING, `hearing`→USER_SPEAKING,
  `transcribing`→PROCESSING_AUDIO / TRANSCRIBING, `thinking`→AI_THINKING, `speaking`→AI_SPEAKING,
  `confirming` stays (read-back). New: INTERRUPTED, WAITING_FOR_USER, RECONNECTING, PAUSED, COMPLETED, ERROR.
- Transcript panel (partial and final lines, show / hide), and the structured answer kept on screen.
- Controls, every one working: mic mute, speaker mute, pause / resume, replay last answer, stop speaking, end, type
  instead, language.
- **Tests:** a transition table test (every invalid transition refused), e2e for each control with the fake mic.

### Stage 2: voice settings — BUILT 2026-12-01 (local only, not deployed)
Built: `app/services/voice_prefs.py` (table `voice_prefs`, validated whole: speed 0.7-1.5, volume, the paid voice
only when offered, idle stop 0 or 30-900 s), `GET/PUT /api/voice/settings`, the settings ride on `/api/voice/config`
with VOICE_V2 on; `frontend/src/voice/VoiceSettings.jsx` (Settings on the voice screen), `devices.js` (this device's
microphone, speaker where `setSinkId` exists, device voice; how to allow a blocked microphone per browser, and a
known block is not asked again), `useVoice.js` (settings applied at once: speed / volume / voice, auto-play, hands-free,
interruptions off = microphone paused while 9paisa talks, listen-again off = pause after each answer, idle stop),
Preview in the chat's language. Language uses the account preference (`/api/language`), shown only when MULTILINGUAL
gives the account languages. Tests: `tests/test_voice_v2.py` (defaults, validation, per-account isolation, offered
voices only, login and switch), `tests/e2e/test_e2e_voice_v2.py` (panel applies and saves, blocked microphone).

Plan as written:
- Per-user settings stored on the account: voice (only those the provider offers), speed, volume, auto-play,
  transcript visibility, language and auto-detect, hands-free / push-to-talk, interruptions on / off, auto-listen
  after answer, stop after N seconds idle.
- Voice preview. Microphone choice (`enumerateDevices`). Speaker choice only where `setSinkId` exists.
- Permission denied: browser-specific instructions, asked once.
- **Tests:** settings saved and applied, unsupported options hidden.

### Stage 3: faster turns and reliability — BUILT 2026-12-01 (local only, not deployed)
Built: `frontend/src/voice/session.js` (response ids `Ids`: a session id and a turn id; `ackKey` for the route;
`networkFailed`; retry waits), `useVoice.js`, `states.js` (RECONNECTING), `phrases.js` (acknowledgements in all five
languages), `input.js` (audio woken on resume, `live`), `output.js` (`close()`), `VoiceControls.jsx` / `voice.css`.
- Acknowledgement the moment a question goes to the engine: policy, bankers, lenders (also "find suitable banks"),
  this result, case details, documents; none for a questionnaire answer. "One moment." is not said after it; the
  10 s "still checking" cue stays. The answer is still spoken only after its checks (D2).
- Response ids: a transcript, read-back or speech result for a turn that was talked over, or a session that ended,
  is dropped. **Fixes a v1 bug** (applies with VOICE_V2 off too): a question still being transcribed when End was
  pressed was held and sent on the next start. Also: End while the microphone opens leaves none open; a second tap
  while it opens does nothing; a device change after End does not reopen it.
- Network: `reconnecting` on the browser's offline or a failed upload; nothing heard or said meanwhile; back online,
  the same recording is sent again (online but server unreachable: tried again after 1.5 / 4 / 9 s, then Retry).
- Hidden tab pauses, return resumes (a microphone the browser took away is reopened). An unplugged microphone falls
  back to the default one with a note; none left: voice ends. A sign-in that ran out ends voice with a message.
- End: microphone tracks stopped, audio context closed, player and cue audio released, listeners removed.
- Also fixed (stage 1): Resume while a read-back waited for yes / no left the screen on "Paused".
- Not built: streaming speech to text (needs the Sarvam key, D1) and neural VAD (D5: only if real phones need it).
- Tests: `tests/test_voice_v2.py` (stale ids, route acknowledgements in every language, network errors only, the
  new moves), `tests/e2e/test_e2e_voice_v2.py` (acknowledgement then checked answer, End during transcription never
  sends it, offline recording sent once when back, hidden tab, unplugged microphone, no track live after End).

Plan as written:
- Instant spoken acknowledgement from the route already known (bankers, policy, case, document) (D2).
- Response ids on every answer and audio piece. A late piece from a cancelled answer is dropped, never played.
- Streaming speech to text where the provider supports it (Sarvam streaming), else v1 upload per utterance.
- Reconnect on network loss, tab-hidden pause, device unplugged, session timeout, all resources released at end.
- Optional neural VAD (D5).
- **Tests:** stale-chunk test, cancel during stream, reconnect, device change, no mic left open after end.

### Stage 4: spoken summaries for long answers — BUILT 2026-12-01 (local only, not deployed)
Built: `app/rag/speech_text.py` `summary()` and `v2_words()`, `/api/voice/speech` `summary` (VOICE_V2 only),
`useVoice.js` (summary first; "yes" or "more" then reads the whole answer), 10 catalogue sentences (DRAFT hi / mr).
- A bank comparison, a customer profile report or a CE credit report that would not fit in one 20 s part is first
  said as: its own first line (eligibility / verdict), "I compared N lenders", the top lender and its fit, the next
  two, how many details are still needed and the first one, every red flag / unverified line, "Shall I go through
  it? Say yes, or more.", and the disclaimer. Built only from the answer's text (no model): every figure in it is one
  the answer states. Never the profile table, bankers, phone numbers, UM codes or sources.
- FOIR, LTV and ABB said in full the first time in the answer (not again in a later part, not when the answer
  spells it out); "82/100" as "82 out of 100", "8.5-9.2" as "8.5 to 9.2"; Hindi and Marathi word order
  ("100 में से 82", "100 पैकी 82", "8.5 से 9.2", "8.5 ते 9.2").
- Also fixed for v1 (whole-answer reading): the disclaimer below the bankers table was dropped, and a profile table
  under a bold "**Customer Profile**" label (not a heading) had its rows read out.
- Tests: `tests/test_voice_v2_summary.py` (6 answer types: summary figures only from the answer, nothing private,
  Hindi / Marathi, terms, the endpoint with VOICE_V2 on and off), e2e "summary, then yes reads it all".

Plan as written:
- Bank comparison, profile and report answers: a short spoken summary ("I found three lenders. The first is the
  strongest policy match. The comparison is on screen. Shall I explain the differences?"), with the full answer
  on screen. Figures in the summary come only from the checked answer.
- First use of FOIR, LTV and ABB is spoken in full. Marathi and Hindi number wording.
- **Tests:** summary figures equal answer figures for every loan type, never a private row spoken.

### Stage 5: voice history — BUILT 2026-12-01 (local only, not deployed)
Built: `app/services/voice_history.py` (table `voice_sessions`: one row per voice session in a New Chat
conversation: started, seconds, spoken questions, language, loan type; no audio, no words), `POST /api/voice/sessions`
(VOICE_V2 only; the caller's own chat or 404), `GET /api/conversations` gives each chat `voice` (null or its summary)
and `voice=true` lists only voice chats; `useVoice.js` records the session when voice ends (nothing when nothing
was said; a new chat's saved id); sidebar mic mark with "Voice · 3 questions · 4:12 · हिंदी · Home Loan", a "Voice
chats only" filter by the search box; a voice chat reopened shows "Continue in voice" (typing continues it in text).
- Search, rename, pin, archive and delete are the chat's own (spoken questions are the chat's text, marked
  `via: "voice"`). Deleting the chat deletes its voice rows; deleting the account deletes them and the stage 2 voice
  settings (those were left behind before).
- Not recorded: Document Chat sessions (temporary, deleted within hours when unused, not in the chat history).
- Tests: `tests/test_voice_v2_history.py` (mark and totals, filter and search, nothing kept when nothing said, value
  checks, owner only, a teammate and another team refused, deletion, VOICE_V2 off), e2e mark / filter / continue.

Plan as written:
- Voice chats are ordinary chats: add `via voice` marking, duration, language and loan type. Filter, search the
  transcript, rename, delete (existing retention), resume in voice or text.
- **Tests:** owner-only access, cross-team refusal.

### Stage 6: Admin › AI Intelligence › Voice Management — BUILT 2026-12-01 (local only, not deployed)
Built: `app/services/voice_admin.py` (tables `voice_settings`, `voice_events`), `app/api/voice_admin.py`
(`/api/voice-admin/settings|providers|usage|audit`, admins only), `POST /api/voice/events` (VOICE_V2), new settings
VOICE_MAX_SESSION_MIN / VOICE_DEFAULT_HANDS_FREE / VOICE_HANDS_FREE_ALLOWED, `frontend/src/components/VoiceAdmin.jsx`
(Admin console › AI Intelligence › Voice).
- General: voice on / off, who gets it (everyone / admins / emails), v2 on / off, speech-to-text provider and
  fallback, voice output (Sarvam or device only), voices offered (first = default), longest utterance, longest
  session (voice then ends and says why), hands-free default for partners who never chose, hands-free allowed (off:
  hold-to-talk only). Saved over .env like Admin › New Chat: every process within 5 s; Reset goes back to .env.
  Warnings for a provider chosen without its key. The language stays per chat (the account's language setting);
  plan minutes stay in Billing.
- Providers: key set or not, what each is used for, languages, calls, errors, latency median / 95%, last error.
- Usage (24 h / 7 d / 30 d): sessions started / ended, active users, average / longest session, speech heard,
  paid voice spoken, calls, provider error rate, refusals (limits / microphone), cost at the configured prices
  (ledger), voice minutes by plan. Nothing estimated.
- Audit (90 days): session started / ended (from the app, v2), microphone refused, refused by a limit, provider
  error, each provider call with its latency, settings changed (which settings, never their values). No audio,
  no words. Settings changes also go to Activity.
- Tests: `tests/test_voice_v2_admin.py` (admins only, switch / rollout / v2 apply at once, session and talking
  settings reach the app, a partner's own hands-free choice kept, invalid values store nothing, audit rows for
  settings / sessions / refusals / provider errors, usage and providers from what was measured), e2e admin page.

Plan as written:
- General: on / off, default provider, voice and language, longest session, push-to-talk default, hands-free allowed.
- Providers: which are configured for speech to text and speech, languages, health (last error, latency).
- Usage: sessions, active users, average length, input / output seconds, error rate, cost from the ledger (real
  provider usage and configured prices, nothing invented). Per plan availability uses the existing plan fields.
- Audit: session starts / ends, permission failures, limit refusals, provider errors.
- **Tests:** admin-only, values applied, audit rows written.

## 5. Acceptance (from the prompt §24, as v2 will meet it)

Criteria 1, 2, 3, 4, 6, 7, 8, 10 to 20 are met by v1 plus stages 1 to 6. Criterion 5 (audio while generating) is met
by the acknowledgement plus fast checked-answer audio (D2), not by speaking unchecked text. Criterion 9 (languages)
is met to the level the chosen providers deliver, and Marathi voice output depends on D1.

## 6. Out of scope
A second AI engine; any change to eligibility, Bank Fit Score, formulas or figure checks; storing raw audio by default;
training on partner audio.
