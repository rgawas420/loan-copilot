# Voice: guide and release plan

Partners can talk to 9paisa and hear it answer, in New Chat, Knowledge Base questions and Document Chat.
- The build prompt is [VOICE_ASSISTANT_PROMPT.md](VOICE_ASSISTANT_PROMPT.md).
- The audit, prices, the owner's decisions, the live tests and each stage's findings are in
  [VOICE_ASSISTANT_AUDIT.md](VOICE_ASSISTANT_AUDIT.md).

**Voice is a way in and a way out, not a second brain.** What a partner says becomes text, and the text goes through
exactly the routes typing uses. The answer that comes back is read aloud, after its figure checks are done. Nothing
about the answers, the rules engine, the figures, the lender policies or the permissions changes.

## 1. The switch

| Setting (`.env`) | Default | Meaning |
|---|---|---|
| `VOICE_ASSISTANT` | `off` | `off`: no microphone, and every `/api/voice/*` route answers 404. `on`: voice for the accounts allowed below. |
| `VOICE_ASSISTANT_ONLY` | empty | With `on`: empty = everyone; `admins` = admin accounts only; or comma-separated emails. |
| `GROQ_API_KEY` (or `VOICE_GROQ_API_KEY`) | | Listening: Groq Whisper `whisper-large-v3`. **Never** `whisper-large-v3-turbo` (it turned "pachchees lakh" into 25,000,000). |
| `SARVAM_API_KEY` | empty | The paid Indian-English voice (Bulbul), and the backup listener. Empty = the device's own voice (free). |
| `VOICE_TTS_SPEAKERS` | `priya,rahul` | Paid voices offered; the first is the default. Confirm by ear once the Sarvam key is in. |
| `VOICE_GROQ_USD_PER_HOUR`, `VOICE_SARVAM_STT_INR_PER_HOUR`, `VOICE_SARVAM_TTS_INR_PER_10K_CHARS` | 0.111 / 30 / 30 | Prices used in the ledger. Check them on the providers' pages before release. |

- `/api/health` reports `"voice_assistant": true|false`.
- **Plans:** each plan has **voice minutes per seat per period** (Admin › Billing › Plans; 0 = no voice). When the
  column was added, the seeded plans got Starter 60, Pro 300 and Business 1,000; Free and every other plan got 0. With
  plan limits off, there is no minute limit.

## 2. What a partner gets

- **The microphone** next to Send (or **Ctrl+Shift+Space**). A bar above the composer shows:
  - what is happening (Listening, Thinking, Speaking, "Is that correct?");
  - captions of what the partner said and what 9paisa is saying;
  - Stop speaking, Hold to talk (for noisy rooms), **Full screen** (a large orb and large captions; Esc goes back) and
    End voice;
  - the minutes left, when fewer than 10 remain.
- **Talking:** recording ends after a short pause. Talking while 9paisa is speaking or still writing **interrupts**:
  it goes silent, the answer is stopped (the server stops it too, and bills only what was received), and the new
  question is asked.
- **What is spoken:** about 20 seconds, then "say more" / "aur batao".
  - Amounts are said in lakh and crore; tables are summed up (lenders by status, short key-value tables as
    "label: value").
  - **Never read aloud:** banker contacts, phone numbers, UM codes, names, PAN, account numbers.
  - **Always said:** red flags, "points to check", "lender rule not loaded" / Unverified, and the disclaimer.
  - "stop" / "bas" silences it.
- **While waiting** for an answer (5-11 s measured): "One moment.", and later "Still checking the figures.".
- **New Chat:**
  - the open question is read with its options;
  - **every spoken number is read back** ("I heard 45 lakh rupees. Correct?") and stored only after "yes" / "haan" /
    **Yes, correct**; "no, 45 lakh" corrects it;
  - a message with a figure (a whole case description, "what if CIBIL is 720") is read back whole first;
  - "find suitable banks" / "lender dikhao" runs the match, and the result is read from the result card itself.
- **Document Chat:** attach files as usual, then ask by voice. A question asked while the documents are still being
  read is held, the partner is told once, and it is asked when a file is ready.
- **Voice and typing mix** in one conversation. A spoken message is an ordinary message: it can be edited, saved and
  reopened like a typed one.

## 3. Money, privacy, monitoring

- **Cost:**
  - Listening is about Rs 0.03 an utterance (Groq, billed for at least 10 s).
  - The paid voice is about Rs 1.35 for a 450-character answer (Rs 30 / 10,000 characters). The device's voice is
    free.
  - Every call is a ledger row (feature **Voice**). It counts in the **Rs 50,000 monthly AI budget** and in a seat's
    rupee allowance, and adds no tokens.
- **Admin › Billing › Overview** shows the month's voice minutes, minutes heard, characters spoken, cost and users.
- **BYOK:** speech always runs on 9paisa's keys, also for partners on their own AI key.
- **Privacy:**
  - Audio is held in memory for the call only and never stored. Transcripts are kept only as the chat message itself,
    as typed text is, and are never written to logs.
  - The speech provider (Groq; Sarvam when its key is set) hears the audio, including any names and numbers the
    partner says.
  - **Free-typed and spoken questions are not name-redacted before the model** (this is how typed chat works today).
    That is open decision 4 in the audit.
- **Answer quality:** answers to spoken questions are marked "asked by voice (the answer was read aloud)".

## 4. Release plan

Each step is the owner's decision. Nothing here is done without an explicit OK: deploy, `.env` changes, golden tests.

1. **Deploy with `VOICE_ASSISTANT=off`.**
   - Nothing changes for partners, apart from the Stop fix (section 5), which applies to typed chat too.
   - Check `/api/health`, and that Admin › Billing shows the plans' voice minutes.
   - Set the voice prices (section 1).
2. **Sarvam key** (optional; without it the device's voice is used).
   - Set `SARVAM_API_KEY`.
   - Listen to the speakers and pick the default (`VOICE_TTS_SPEAKERS`).
3. **Admins only:** `VOICE_ASSISTANT=on`, `VOICE_ASSISTANT_ONLY=admins`. Check on real phones (section 6):
   - Android Chrome, iPhone Safari and the installed app;
   - a Bluetooth headset;
   - a noisy room (try Hold to talk);
   - the phone's loudspeaker while the paid voice speaks (does it interrupt itself?).
4. **One team:** `VOICE_ASSISTANT_ONLY=<their emails>`.
   - Watch Admin › Billing (voice minutes, cost) and Answer quality ("asked by voice").
   - Collect wrong read-backs ("I heard ...").
5. **Everyone:** `VOICE_ASSISTANT_ONLY=` (empty).
6. **Later:** the Expo mobile app (`mobile/`, decision 10).

**To switch voice off at any step:** `VOICE_ASSISTANT=off` and restart. The microphone disappears, nothing else
changes, and nothing stored needs undoing.

## 5. A fix that ships with this (not behind the switch)

**The Stop button now stops the answer on the server too.** Before, when the browser stopped an answer, the server
kept generating it to the end:
- the full answer was billed;
- the request stayed open for up to 15 minutes, holding one of the plan's "requests at the same time" slots and its
  worst-case cost in the AI budget.

A partner on a 2-at-a-time plan who pressed Stop twice was then refused ("You already have 2 AI requests running").
`app/core/streaming.py` closes the answer when the browser goes away: chat, lender match and Document Chat.

## 6. Open points

- **Real devices are not tested yet.** Headless Chromium plays no sound, so echo (9paisa's own voice heard by the
  microphone on a loudspeaker) is untested. The microphone uses a stricter threshold while 9paisa speaks; if it still
  interrupts itself on a phone speaker, headsets or Hold to talk are the answer, and the threshold can be tuned
  (`STRICT_RATIO` in `frontend/src/voice/input.js`).
- **Real voices are not tested yet.** Accuracy has been measured on computer-generated speech only. Record about 10
  short partner voice notes (English and Hinglish, amounts, PIN, CIBIL, lender names; made-up customers) and the test
  can be repeated (audit section 9).
- **The Sarvam adapters** are written to Sarvam's documentation but have never been called (no key yet).
- **Hindi number words** ("pachchees lakh" written out) are not understood; the partner is asked to repeat. Whisper
  normally writes them as digits.
- **Latency:** the first spoken word comes 5-11 s after the partner stops talking, because answers are spoken only
  after their figure checks (decision 7). Groq rate limits on a busy key made two test answers take ~30 s; production's
  OpenAI fallback covers that.
- **Name redaction of free text before the model:** not decided (audit, decision 4).

## 7. Where things are

| What | Where |
|---|---|
| Switch, admission, providers, metering | `app/services/voice.py`, `app/api/voice.py` |
| What is spoken; read-back; transcript clean-up | `app/rag/speech_text.py` |
| Stop that stops the server | `app/core/streaming.py` |
| Microphone and voice detection; speaking; the loop | `frontend/src/voice/input.js`, `output.js`, `useVoice.js` |
| Bar, full view, shortcut | `frontend/src/voice/VoiceControls.jsx`, `voice.css` |
| Wiring | `ChatView.jsx` (New Chat and Knowledge Base), `DocumentChat.jsx`, `ResultView.jsx` (`resultSpeechText`) |
| Tests | `tests/test_voice_service.py`, `test_voice_speech.py`, `test_voice_newchat.py`, `tests/system/test_system_voice.py`, `tests/e2e/test_e2e_voice.py` |

Debugging on a phone: in the browser console, `localStorage.voiceDebug = "1"` logs each turn's timings (no words).
