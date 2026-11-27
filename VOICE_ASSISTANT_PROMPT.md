# 9paisa Loan Copilot: voice assistant for New Chat, Knowledge Base Chat and Document Chat (staged build prompt)

Act as a principal SaaS architect, senior full-stack developer, real-time audio / speech engineer, AI/RAG engineer
and Indian retail, MSME and project credit expert. You are working in the existing 9paisa Loan Copilot repo
(FastAPI + React/Vite, branch `byok`).

**Goal.** A channel partner can talk to 9paisa and hear it answer, much like ChatGPT Advanced Voice Mode:
- speak a question and hear the answer in natural speech;
- interrupt while it is speaking, and it stops at once and listens;
- keep the conversation going and ask follow-ups without repeating earlier details;
- switch between voice and typing in the same conversation, at any turn;
- see the live transcript while speaking, and the finished text afterwards;
- upload documents and ask about them by voice;
- give a customer's loan details by answering spoken questions;
- hear an eligibility assessment and lender recommendations drawn from verified lender policies;
- use voice in New Chat, Knowledge Base Chat and Document Chat.

**Voice is a way in and a way out. It is not a new brain.** Speech is turned into text, the text goes through the
existing endpoints exactly as a typed message does, and the answer that comes back is spoken. The existing
pipeline does all the work: routing, the questionnaire, case memory, RAG, the rules engine, the formula code, lender
policies, the AI intelligence layer, permissions, billing, BYOK and logging. There is no voice-only prompt that
answers questions, no second retrieval path and no speech-to-speech model choosing what to say.

This is an upgrade of the existing application, not a rewrite. Work one stage at a time. After each stage, stop and
report what changed, the test results and anything you found. Do not start the next stage until the user says so.

---

## 1. Rules that cannot be broken

**Accuracy**
- The rules engine decides; the model explains. A lender is a match only when code has compared the case with a
  loaded lender rule. A rule not loaded is "Unverified / lender rule not loaded", spoken as such, never a match from
  general knowledge.
- Figures (FOIR, EMI, LTV, DSCR, eligibility, funding gap, ABB) come from the formula code, never from the model and
  never from the speech layer. The spoken version reads the same figures the screen shows.
- Unknown stays unknown. A silent, unclear or cut-off answer is never filled in. "I don't know" said aloud maps to
  the existing "Do Not Know" value where that option exists, and nowhere else.
- **Spoken figures are confirmed before they are stored.** Speech recognition mishears numbers ("fifteen" /
  "fifty", "1.5 lakh" / "15 lakh", PIN codes, CIBIL). Every amount, PIN, age, score, count and tenure taken from
  speech is read back ("I heard net salary 45,000 a month. Correct?") and is stored only after a yes, a typed
  correction or a tap. This is on top of the existing unusual-answer confirmations, not instead of them.
- "Indicative only. Not a sanction. The lender makes the final decision." is spoken once per result and stays on
  screen.

**Process**
- Do not run golden tests, golden seeds or the release gate without the user's explicit OK. A full run costs about
  Rs 420 and takes about 1.5 hours.
- Do not deploy, change a server `.env`, or touch production data without the user's explicit OK.
- Do not commit unless asked. Check `git status` first and leave unrelated changes alone.
- Add no new model call to the answer path without asking first (Rs 50,000/month cap; per-user token allowance).
  Speech-to-text and text-to-speech are new paid calls: Stage 0 prices them and the user approves the provider and
  the limits before any is wired in.
- Release behind a switch: `VOICE_ASSISTANT=off|on`, default `off`. With it off, no microphone button, no voice
  route and no voice cost exist, and every screen is exactly as today.

**Decisions the user already made: do not reopen or undo these**
- Every intake question is mandatory: no skips, unusual answers are confirmed, red flags are raised (2026-11-04).
  Voice asks the same questions in the same order (`NEW_QUESTIONNAIRE`, `LOAN_CHECKLIST`, `NEW_LOAN_TYPES`, car
  intake: whichever is live) through `/api/questionnaire/next` and `/answer`.
- Screen status names: Policy Match, Conditional Match, Not Suitable, Unverified.
- Customer-case answers keep the approved 7-section layout with the "UM codes" heading; Construction Equipment keeps
  its 8-section credit report; Document Chat keeps its ChatGPT-style bank, GST, financials and income layouts. Voice
  never changes what is written on screen: it speaks a short version of it (section 3d).
- Personal and commercial names in `PERSONAL_KEYS` / `NAME_KEYS` never reach a model or a web query. Spoken
  transcripts go through the same redaction as typed text before any model call.
- Lender facts are approved only by admins. Sources and file names are shown to admins only, and are never read
  aloud to partners.
- Question edit and case memory rewind (2026-11-05) work the same for a spoken question as for a typed one.
- Document Chat stays separate from New Chat; KB Chat stays KB-only (official web fallback rules unchanged).
- Login is Google-only; Free plan limits, seat allowances and the monthly spend cap apply to voice turns.

---

## 2. What exists today: where voice plugs in

Stage 0 confirms this list with a code search and adds anything missing.

**Backend endpoints that voice must call unchanged (request and response shapes kept)**

| Mode | Endpoint | File |
|---|---|---|
| New Chat answer | `POST /api/chat`, `POST /api/chat/stream` | `app/api/routes.py` |
| New Chat recommendation | `POST /api/recommend`, `POST /api/recommend/stream` | `app/api/routes.py` |
| Questionnaire | `POST /api/questionnaire/next`, `/answer`; case save / load | `app/api/routes.py` |
| Knowledge Base Chat | `POST /api/kb/ask` | `app/api/routes.py` |
| Document Chat | `POST /api/doc-chat/sessions/{sid}/ask`, uploads, sessions | `app/api/doc_chat.py` |

**What they already handle, which voice must reuse rather than copy**
- Routing, Hinglish and spelling handling: `app/rag/workflow.py`, `app/rag/chat.py`, `app/rag/intake.py`,
  `app/rag/case_memory.py`.
- Case memory, case sheet, question edit: `app/rag/case_sheet.py`, `app/services/loan_cases.py`,
  `app/services/question_edit.py`, `app/services/chat_history.py`.
- RAG and policies: `app/rag/retrieval.py`, `app/services/policy_facts.py`, `app/rag/rules.py`,
  `app/rag/eligibility.py`, `app/rag/lender_eligibility.py`, `app/rag/calc_masters.py`.
- Document Chat processing and answers: `app/services/doc_chat_*`.
- AI intelligence layer (`AI_ENGINE=on` in prod): `app/intelligence/*`.
- Model calls, provider fallback, BYOK: `LLM_PROVIDER` (Groq, OpenAI fallback), `app/services/byok.py`.
- Access and money: `app/api/deps.py` (`rate_limited`, roles), `app/services/usage.py`, `app/services/spend.py`,
  `app/services/billing.py`, `app/services/teams.py`.
- Logging and monitoring: `app/services/answer_log.py`, Answer quality tab, `app/services/audit.py`.

**Frontend**
- `frontend/src/components/Composer.jsx` (the input box: the mic and voice-mode buttons go here),
  `ChatView.jsx`, `ResultView.jsx`, `DocumentChat.jsx`, `KnowledgeBase.jsx`, `Markdown.jsx`.
- `frontend/src/useConversation.js`, `frontend/src/api.js` (streaming), `frontend/src/theme.js`, `frontend/src/pwa.js`.
- Admin: `AdminConsole.jsx`, `Usage.jsx`, `AdminBilling.jsx` (voice minutes and cost must show here).
- `mobile/` (Expo app): out of scope until Stage 7 unless the user says otherwise.

---

## 3. What to build

### 3a. The voice loop

```
mic -> voice activity detection -> speech-to-text (streaming, partial + final)
    -> [read back numbers if this is an intake answer] -> existing endpoint (same as typed)
    -> streamed answer text -> speech version (3d) -> text-to-speech (streamed, sentence by sentence) -> speaker
```

- **Turn taking.** Voice activity detection ends the turn after a short silence (tunable, about 700-900 ms);
  a "hold to talk" mode and a tap-to-send mode are also offered for noisy offices.
- **Barge-in.** When the partner starts speaking while 9paisa is talking: playback stops within about 200 ms, the
  queued speech is dropped, the in-flight answer stream is cancelled (`AbortController` on the client, and the
  server stops generating and stops billing for the rest), and the new speech becomes the next turn. Echo
  cancellation must stop the assistant's own voice from triggering barge-in.
- **Latency target.** First spoken word under about 1.5 s after the partner stops talking for KB and simple New
  Chat turns, measured and reported. Speak the first sentence as soon as it is complete; do not wait for the whole
  answer.
- **Failures.** No mic permission, no network, speech service down, spend cap reached, Free plan exhausted: each has a
  plain spoken and written message and falls back to typing. Nothing is lost from the conversation.

### 3b. One conversation, two ways in

- A voice turn and a typed turn are the same kind of message in the same conversation id and the same case. History,
  case memory and the case sheet do not know or care which way a message came in, except for a `via: "voice"` flag
  kept for logs and billing.
- The partner can switch mid-conversation: tap the keyboard to type, tap the mic to talk. Chips (options, tick-
  several) stay tappable during voice mode, and saying the option works too ("salaried", "the second one").
- Follow-ups work because the existing conversation memory is used: "what about Bajaj?", "and if the tenure is 20
  years?" are sent as normal follow-ups, never re-explained by the voice layer.
- The transcript shows the partner's words live (partial results greyed, then final) and 9paisa's answer as the
  normal written answer. A conversation held by voice reads back later like any typed chat, and opens and continues
  on another device.

### 3c. Voice in each mode

- **New Chat.** The questionnaire is spoken: the question text from `/api/questionnaire/next` is read aloud with
  its options; the reply is matched with the existing `match_option` / `validate` / `kind_of`; numbers are read back
  (section 1); unusual-answer confirmations and red flags are spoken. A partner can also describe the whole case in
  one go ("salaried, 38, takes home 85 thousand, wants 40 lakh for a resale flat in Thane") and only what is missing
  is then asked, through the existing free-text intake. The result (eligibility, FOIR, EMI, LTV, lender results) is
  spoken as a summary; the full 7-section answer is on screen.
- **Knowledge Base Chat.** Spoken question to `/api/kb/ask`; the answer is spoken; source names are not read.
- **Document Chat.** Files are uploaded with the existing picker (tap or drag); the partner then asks by voice ("what
  is the average bank balance?", "any cheque bounces in March?", "compare ITR income with the bank credits"). The
  existing bank / GST / financials / income answers are used; voice speaks the headline figures and flags and points
  to the tables on screen. Processing status ("still reading page 40 of 120") is spoken once, not repeatedly.

### 3d. The speech version of an answer

The written answer is not read word for word. A deterministic formatter (no model call) turns it into speech:
- Indian money read properly: Rs 12,50,000 -> "12.5 lakh rupees", 1.2 cr -> "1.2 crore", 85k -> "85 thousand";
  percentages, months, PIN codes digit by digit, dates in a natural way.
- Tables are not read cell by cell. Lender tables become "3 lenders match: A, B and C. 2 are conditional. Details are
  on screen." Bank / GST tables are summarised by their headline rows.
- Markdown, symbols, UM codes, emoji and links are dropped or turned into words.
- Length cap: by default about 30-45 seconds of speech, then "Say 'more' for the rest" or "the full report is on
  screen". "Read it all" reads the rest.
- Red flags, "lender rule not loaded" and the disclaimer are never dropped from the speech version.
- English and Hinglish answers are spoken in a voice that pronounces Indian names and Hindi words acceptably.
  Stage 0 tests Hindi and Marathi input and output and reports what works.

### 3e. Providers, cost and privacy (Stage 0 proposes; the user decides)

- Compare, with real prices in rupees per minute and latency: browser Web Speech API (free, uneven on mobile
  browsers and Hinglish), Groq Whisper speech-to-text (fits `LLM_PROVIDER=groq`), OpenAI speech-to-text and
  text-to-speech (fits the existing fallback), and one Indian-language provider. Recommend one pair plus a
  fallback, behind `VOICE_STT_PROVIDER` / `VOICE_TTS_PROVIDER`.
- A realtime speech-to-speech model may be used **only** as a transport (speech in, speech out) if the words it
  speaks are exactly the text the existing pipeline returned. It must not answer on its own. If that cannot be
  guaranteed, do not use it.
- **Cost controls:** voice minutes metered per user and team in `usage.py`, counted inside the Rs 50,000/month cap
  in `spend.py`, a per-plan voice minute allowance, and a per-turn maximum length. Show voice minutes and cost in the
  admin Usage and Billing screens.
- **BYOK:** say whether a BYOK user's key is used for speech too, or speech always runs on 9paisa's key, and how it
  is billed.
- **Privacy:** audio contains customer names, mobile numbers and amounts. Audio is not stored by default; only the
  final transcript is kept, like a typed message. The speech provider's data retention terms are stated. Names in
  transcripts are redacted before any model call exactly as typed text is.

### 3f. Screens

- A mic button in the composer of all three chats; a full voice-mode view (large animated orb or waveform,
  listening / thinking / speaking states, a stop button, a mute button, a keyboard button, a captions toggle).
- Works on desktop Chrome, Edge, Safari and on Android Chrome and iOS Safari (autoplay and mic permission rules,
  screen-lock, Bluetooth headsets). HTTPS only.
- Accessibility: keyboard shortcut to start and stop, screen reader labels, captions always available.
- Light, dark and 390 px checked.

---

## 4. Constraints in this codebase

- No new answer logic in the voice layer. If voice needs something the text endpoints do not give, add it to the
  shared path so typed chat gets it too, and tell the user.
- Existing endpoints keep their shapes. Adding optional fields (`via`, `speech_text`) is fine.
- The speech formatter is plain code with unit tests, in English and Hinglish, covering lakh/crore, tables, red
  flags and the disclaimer.
- Money parsing stays `eligibility.num`; option matching stays `questionnaire.match_option`.
- Streaming answers already exist (`/chat/stream`, `/recommend/stream`); reuse them and their cancel handling.
- Rate limits and roles from `app/api/deps.py` apply to every voice route.

---

## 5. Stages

### Stage 0: Audit, prices and decisions (no product code)
- Confirm section 2 with a code search: every endpoint, stream and state each mode uses; how cancellation works
  today; where usage and spend are counted.
- Price and test the providers in 3e with ten real partner phrases (English, Hinglish, numbers, PIN codes, lender
  names). Report accuracy, latency and rupees per minute.
- Write `VOICE_ASSISTANT_AUDIT.md`. Ask the user, in one message:
  1. Speech providers: which pair, and which fallback?
  2. Voice minute allowance per plan, and whether Free plan users get voice.
  3. BYOK: their key for speech, or always 9paisa's?
  4. Keep audio recordings (for quality review) or transcripts only (proposed)?
  5. Languages at launch: English + Hinglish (proposed), add Hindi / Marathi?
  6. Number read-back: every number (proposed), or only numbers that feed a rule or formula?
  7. Spoken answer length cap (proposed 30-45 s), and whether the voice is male, female or a choice.
  8. Mobile app (`mobile/`) in this project, or web first?
- Run the non-golden suites and record the baseline.

### Stage 1: Voice service, behind the switch
- `VOICE_ASSISTANT` switch; provider adapters (STT streaming with partials, TTS streaming); short-lived tokens so
  the browser never holds a provider key; metering into `usage.py` and `spend.py`.
- Tests: switch off gives no route and no button; metering counts; spend cap and Free plan limits block voice with
  the right message; provider failure falls back.

### Stage 2: Speech formatter and number read-back
- The deterministic speech version (3d) and the read-back / confirm step for spoken values (section 1).
- Tests: lakh / crore / PIN / percentage cases; lender table and bank table summaries; red flags and the
  disclaimer always present; misheard-number confirmation flow.

### Stage 3: Voice loop in the browser
- Mic capture, VAD, partial transcripts, sentence-by-sentence playback, barge-in with stream cancel, echo
  cancellation, hold-to-talk and tap-to-send, all failure messages.
- Tests: barge-in stops playback and cancels the stream; a cancelled answer is not billed past the cancel; switching
  voice -> text -> voice keeps one conversation.

### Stage 4: Knowledge Base Chat by voice
- The simplest mode first, end to end. Measure and report latency.

### Stage 5: New Chat by voice
- Spoken questionnaire with options, read-back and confirmations; one-go case description; spoken result summary;
  question edit and case memory rewind on spoken turns.
- Tests: a full case per main loan family reaches a recommendation by voice turns only (fake speech, no live
  model), with the same case sheet and result as the typed path.

### Stage 6: Document Chat by voice
- Upload by tap, ask by voice, spoken headline figures and flags, processing status.
- Tests: bank statement and GST questions by voice give the same figures as typed.

### Stage 7: Screens, admin, mobile, documents and release plan
- Voice-mode view, captions, accessibility, light / dark / 390 px, iOS Safari and Android Chrome checks.
- Admin: voice minutes and cost in Usage and Billing; voice turns marked in Answer quality.
- `mobile/` only if the user chose it in Stage 0.
- System tests over HTTP, an E2E test per mode with fake audio, `VOICE_ASSISTANT.md` (guide, release plan: off,
  admins only, one team, everyone), a README section and `.env.example` lines.
- Golden tests only with the user's OK.

---

## 6. Wording

- Spoken questions are the questionnaire's own words, shortened only where a sentence is too long to say.
- Short, plain spoken replies; no "As an AI" filler; no reading of internal codes.
- On screen and in speech: "Indicative only. Not a sanction. The lender makes the final decision."

---

## 7. Final acceptance

- With `VOICE_ASSISTANT=off`, every existing test passes unchanged and no screen changes.
- With it on:
  - New Chat, KB Chat and Document Chat each work by voice from first question to final answer;
  - a voice answer and a typed answer to the same question give the same figures, statuses and lenders;
  - every spoken number is confirmed before it is stored;
  - barge-in stops speech at once and cancels the answer;
  - voice and text mix in one conversation, with one history and one case;
  - voice minutes are metered, capped and shown to admins;
  - no names reach a model; no audio is kept unless the user chose to keep it.
- No answering model call is added, and the full non-golden test run passes.

---

## 8. Where things go

| Need | Use |
|---|---|
| Answers | existing endpoints in `app/api/routes.py`, `app/api/doc_chat.py` (do not fork) |
| Questions and checks | `/api/questionnaire/*`, `questionnaire.match_option`, `validate`, `kind_of` |
| Memory and history | `case_memory.py`, `case_sheet.py`, `chat_history.py`, `question_edit.py` |
| Money, limits, keys | `usage.py`, `spend.py`, `billing.py`, `byok.py`, `deps.py` |
| New voice code | `app/services/voice.py` (adapters, metering), `app/api/voice.py` (tokens, config), `app/rag/speech_text.py` (formatter), `frontend/src/voice/` (capture, VAD, playback, voice-mode view) |
