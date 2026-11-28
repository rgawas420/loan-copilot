# Hindi and Marathi

Partners can write, speak and read in five forms:

| Code | Form | Example |
|---|---|---|
| `en` | English | "What is the HDFC home loan ROI?" |
| `hi` | Hindi, Devanagari | "HDFC home loan का ब्याज दर क्या है?" |
| `hi-latn` | Hindi in English letters (Hinglish) | "HDFC home loan ka interest rate kya hai?" |
| `mr` | Marathi, Devanagari | "HDFC home loan चा व्याजदर किती आहे?" |
| `mr-latn` | Marathi in English letters | "HDFC home loan cha ROI kiti aahe?" |

The core stays English: knowledge base, rules engine, formulas and stored case fields. Language is handled at the
edges, so the same case gives the same lenders and figures in every language. The build plan is
[MULTILINGUAL_PROMPT.md](MULTILINGUAL_PROMPT.md), and the measurements and decisions are in
[MULTILINGUAL_AUDIT.md](MULTILINGUAL_AUDIT.md).

## Settings

| Setting | Values | Effect |
|---|---|---|
| `MULTILINGUAL` | `off` (default), `shadow`, `on` | `off`: each message is answered in its own language, as before 2026-11-28. `shadow`: the new rules decide and log, answers unchanged. `on`: the rules below. |
| `MULTILINGUAL_ONLY` | empty, `admins`, or emails | With the switch not `off`: empty means everyone; otherwise only admins or the listed accounts. |
| `VOICE_ASSISTANT`, `SARVAM_API_KEY` | see [VOICE_ASSISTANT.md](VOICE_ASSISTANT.md) | Voice in Hindi and Marathi needs voice on. Marathi speech in and out needs the Sarvam key. |

`/api/health` reports the `multilingual` mode.

## How the answer's language is chosen

Code: `app/services/multilingual.py`, `app/rag/language.py`.

1. **Asked for:** "answer in English", "मराठीत सांगा" or "Hindi mein batao" switches the chat's language.
2. **Written in:** a sentence in Hindi or Marathi, in either script, is answered in that language and script.
3. **Short reply:** a reply that says nothing about language ("25 lakh", "780", "हो", "Salaried", a tapped option)
   keeps the chat's language.
4. **Account setting:** with nothing else to go on, the account's choice in the user menu starts the chat:
   Auto / English / हिंदी / मराठी.

A non-English message is translated to English before routing and search (one fast-model call, metered). Only the
answer is written in the partner's language. Names, figures, codes and citations are never translated. A figure the
translation adds or changes is not stored, and the partner is asked for it again (`indic_numbers.traceable`).

## What is translated, and from where

| Text | Source | Status |
|---|---|---|
| Model answers | the model, with a language rule (`language.RULES`) | live |
| The app's own answers (profile, bankers, notes) | `app/assets/language/strings.json` via `app/rag/localise.py` | DRAFT |
| Questionnaire, checklist, intakes | `app/assets/language/questions.json` | DRAFT (1,354 strings) |
| Loan words ("pagar", "hapta", "धंधा") | `app/assets/language/glossary.json` | DRAFT |
| Screens | `frontend/src/i18n/hi.js`, `mr.js` | DRAFT (130 strings) |
| Voice phrases | `frontend/src/voice/phrases.js`, `app/rag/speech_text.py` | DRAFT |
| PDF report labels | `app/services/doc_chat_report.py` | DRAFT |
| Admin console, GST invoices | English by decision | |

Text that a catalogue does not have shows in English. A missing translation is visible; the app never guesses one.

## Keeping the catalogues

**Review the drafts (needed before release to all).**
1. `venv\Scripts\python.exe scripts\draft_language_catalogue.py --review review.csv` writes a sheet with columns
   en, hi, hi-latn, mr, mr-latn and status.
2. A Hindi or Marathi speaker who knows loans corrects lines and sets status to `approved`.
3. `... --apply review.csv` takes the sheet back.

**Add a phrase the app writes itself.** Add an entry to `strings.json`:
`{"en": "...", "hi": "...", "hi-latn": "...", "mr": "...", "mr-latn": "...", "status": "draft"}`.
- Keep every `{name}` placeholder and every digit exactly as in English.
- Use Devanagari for `hi` / `mr` and English letters for the `-latn` forms.
- `tests/test_multilingual_answers.py` fails if a key is missing or a value changes.

**Add a questionnaire question.** Write it in English in the module. Then run `--collect` (lists new strings, no
model) and `--draft` (drafts them with the fast model). Review as above.

**Add a loan word.** Add it to the `words` of a `glossary.json` term. Entries with status `draft` only recognise
language and routes. A case value is set from a word only once its entry is `approved`.

**Add a screen string.** Wrap it in `t("...")` and add the English key to `hi.js` and `mr.js`.

## Admin views

- **Answer quality** (Admin > Answer quality):
  - the overview breaks answers down by question language and by answer language;
  - the Answers list has an answer-language filter and an HI / MR tag on non-English answers;
  - an answer's detail shows the language it was answered in, why (the partner wrote in it, asked for it, the chat's
    language or the account setting), and **the English the app worked from**. When a non-English answer is wrong,
    check that translation first: a mistranslated figure or name shows there;
  - searching in English also finds Hindi and Marathi questions by their English translation;
  - the CSV export has an `answer_language` column.
- **Billing & usage > Overview > By answer language:** New Chat and Document Chat answers this month per answer
  language. It shows answers, model calls, tokens, cost and cost per answer, on the app's keys. Answers from before
  2026-11-28 show as "Not recorded".

## Evaluation

`scripts/multilingual_eval.py` runs the set in `app/assets/language/eval_set.json`. Each message is written in all
five forms. The English form is the reference: every other form must be detected as its own language and give the
same case details, figures and named lenders.

```
venv\Scripts\python.exe scripts\multilingual_eval.py            local code only: no model, no cost
venv\Scripts\python.exe scripts\multilingual_eval.py --model    also the real translation step (56 fast-model calls)
```

- **Local mode** reads the partner's own words. It runs in the test suite (`tests/test_multilingual_eval.py`).
- **`--model`** reads them the way the chat does: translated, then read, keeping only figures that are in the
  partner's words. Run it only with the owner's OK.
- **Golden tests** with the switch on are a separate run and also need the owner's OK.

Result on 2026-11-28, local mode, 8 cases and 6 questions per form:

| Form | Detection | Case details | Figures | Lenders |
|---|---|---|---|---|
| en | 14/14 | 8/8 | 8/8 | 14/14 |
| hi | 14/14 | 4/8 | 8/8 | 14/14 |
| hi-latn | 14/14 | 8/8 | 8/8 | 14/14 |
| mr | 14/14 | 4/8 | 8/8 | 14/14 |
| mr-latn | 14/14 | 8/8 | 8/8 | 14/14 |

The 4 Hindi and Marathi detail misses are Devanagari place names (पुणे, नागपूर), which are read after translation
(see Known limits). Before the Stage 8 fixes the same set gave detection 11-13/14 and figures 1/8 outside English.

The set is a 70-message starter, short of the 250 planned in decision 11. Grow it with real partner messages from
Answer quality (redacted), and have a Hindi and a Marathi speaker review it.

## Known limits

- **Place names in Devanagari** are recognised only after translation. If translation fails, the case keeps no
  location, and the partner is asked for it.
- **Mobile app:** still English (decision 5).
- **Still English on the web:** Help & Support, billing and usage pages, the password dialog, own API keys, the
  result card's detailed tables, the checklist panel, case sheet fields and server error toasts.
- **Documents written in Hindi or Marathi** (7/12, sale deeds) are not read (decision 7). Questions about English
  documents work in every language.
- **Voice:** how well Whisper and Sarvam hear Hindi and Marathi speech is not measured yet; that waits for
  recordings. Marathi speech output needs the Sarvam key or a device `mr-IN` voice; otherwise Marathi gets captions
  only.
- **Cost:** a non-English message makes one more fast-model call (translation, about 3 s and well under ₹0.05).
  Devanagari answers also use more tokens. Watch the By answer language table.
- **Catalogues are drafts.** Hindi and Marathi text has not been reviewed by a native speaker yet.

## Release plan

Each step is a settings change and a restart. No step needs a code change.

| Step | Setting | Watch | Move on when |
|---|---|---|---|
| 1. Shadow | `MULTILINGUAL=shadow` | Server log lines `multilingual shadow: … would answer in …`: is the would-be language right? | A week of real chats with no wrong switches |
| 2. Admins | `MULTILINGUAL=on`, `MULTILINGUAL_ONLY=admins` | Use it yourself in all five forms: questionnaire, case, KB question, Document Chat, PDF, voice | Catalogues reviewed; `--model` evaluation run with your OK; no figure differences |
| 3. Named partners | `MULTILINGUAL_ONLY=a@x.com,b@y.com` (the Marathi-English writers in the answer log) | Answer quality filtered by answer language: thumbs down, not found and unchecked figures against English; By answer language cost | Two weeks without a language-caused error |
| 4. Everyone | `MULTILINGUAL_ONLY=` (empty) | The same views weekly | — |

**Rollback:** `MULTILINGUAL=off` and restart. Chats go back to answering each message in its own language. Stored
language preferences stay and are used again when it is switched back on.
