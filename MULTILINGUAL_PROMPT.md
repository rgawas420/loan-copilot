# 9paisa Loan Copilot: complete multilingual experience (staged build prompt)

Act as a principal SaaS architect, senior full-stack developer, AI/RAG engineer, Indian-language NLP engineer
(Hindi, Marathi, code-mixed text and speech) and Indian retail, MSME and project credit expert. You are working in
the existing 9paisa Loan Copilot repo (FastAPI + React/Vite, `mobile/` Expo app, branch `byok`).

**Goal.** A channel partner can use 9paisa entirely in the language they think in:

| Code | What the partner writes or says | Example |
|---|---|---|
| `en` | English | "Salaried, 34, CIBIL 780, needs 45 lakh home loan in Pune" |
| `hi` | Hindi, Devanagari | "ग्राहक की सैलरी 85 हज़ार है, कितना लोन मिलेगा?" |
| `hi-latn` | Hinglish (Hindi in English letters, mixed with English) | "customer ki salary 85k hai, kitna loan milega?" |
| `mr` | Marathi, Devanagari (often with English loan words) | "ग्राहकाचा पगार ८५ हजार आहे, किती लोन मिळेल?" |
| `mr-latn` | Marathi + English mixed, in English letters | "customer cha pagar 85 hazar ahe, kiti loan milel?" |

In every part of the product (New Chat, Knowledge Base Chat, Find banks, the questionnaire and checklist, Document
Chat, case memory, voice, PDF reports, Help & Support and the partner's screens), 9paisa must:
1. understand the partner's language, including mixed language, Devanagari digits and spoken number words;
2. pull out every financial detail exactly (amounts, income, obligations, age, CIBIL, PIN, tenure, property value);
3. find the right lender policies;
4. run the same eligibility assessment it runs for English;
5. answer in the partner's own language and script;
6. do all of this by voice too.

**This is not a translation feature.** Translating the final answer is the easy part. What matters is that a
Marathi or Hinglish partner gets the *same* lenders, the *same* figures and the *same* checks as an English
partner with the same case, and that nothing is lost or misread on the way in.

**One core, a language layer at each edge.** The knowledge base, lender rules, rules engine, formula code, case
fields and stored values stay in one canonical form: English text, numbers as numbers. Language is handled where
text comes in (understanding) and where text goes out (answers, screens, speech). There is no Marathi copy of the
rules engine, no second retrieval path and no per-language prompt that decides lenders.

This is an upgrade of the existing application, not a rewrite. Work one stage at a time. After each stage, stop and
report what changed, the test results and anything you found. Do not start the next stage until the user says so.

---

## 1. What already exists (verify before building on it)

Read these first; build on them instead of beside them.

- `app/rag/language.py`
  - `detect()` returns `mr`, `mr-latn`, `hi`, `hi-latn` or `None` (English) from word lists, **per message**.
  - `to_english()` makes one fast-model translation for routing and search, cached, and falls back to the original
    question.
  - `RULES` tells the answer model to write in the partner's language while keeping names, figures (digits 0-9),
    codes and citations unchanged.
  - `NOT_FOUND` / `WEB_NOT_FOUND` hold the app's own replies in each language.
- Where it is used: `app/rag/chat.py` (New Chat answer language, `_only_bankers`), `retrieval.py` (translated
  search), `doc_chat_answer.py` (Doc Chat routing and answer language), `official_answer.py`, `websearch.py`.
  `answer_log.py` and `chat_history.py` store the detected language.
- `app/rag/spelling.py`: typo-tolerant routing on the English side.
- Figures: `app/rag/eligibility.py` `num()` / `num_list()` read digits with English units only ("12.5 lakh", "1.2
  cr", "45k", "85 thousand"). Hindi and Marathi number words and Devanagari digits (०-९) are not read.
- The questionnaire, checklist and intakes (`questionnaire.py`, `intake.py`, `business_intake.py`, car / CE / new
  loan types) ask, hint, validate and confirm in English only.
- Answers the app builds without the model are English text written in code: the banker table, the 7-section
  profile layout with UM codes, the CE credit report, the checks line, the bank statement / GST / financials
  layouts, and report-pattern headings.
- Voice (`app/services/voice.py`, `app/rag/speech_text.py`, `frontend/src/voice/`) is **English-only on purpose**:
  - Whisper is called with `language="en"` (voice.py:184), and the prompt says "English and Hinglish in Roman script".
  - Sarvam speech uses `en-IN` (voice.py:212), and browser speech falls back to `en-IN` (output.js:129).
  - `clean_transcript()` rejects Devanagari as `"script"`.
  - `readback()` speaks in English, and number read-back is built for English and Hinglish.
  - The voice audit found Groq turbo turned "pachchees lakh" into 25,000,000. Use full large-v3.
- The frontend has no translation layer: every partner-facing string is English in JSX. The mobile app is in
  `mobile/`.
- PDF reports (`doc_chat_report.py`, invoices) use PyMuPDF. Devanagari font embedding and shaping have **not** been
  checked.

---

## 2. Rules that cannot be broken

**Accuracy**
- **The same case gives the same result in every language.** Same lenders, same match / no-match reasons, same
  FOIR, EMI, LTV, DSCR, eligibility and funding gap. This is tested (section 6), not assumed.
- The rules engine decides; the model explains. Figures come from the formula code, never from the model, and never
  from a translation.
- **A figure must be traceable to what the partner actually said.** Every number stored from a non-English message
  must be found in the original text after local normalisation (digits, Devanagari digits, number words, lakh /
  crore / hazar). If the translation produced a number the original does not contain, or dropped one it does, the
  value is not stored. The partner is asked to confirm, in their language.
- Local, deterministic parsing first; the model only where wording is genuinely free. Number words, yes / no / don't
  know, units, periods (monthly / yearly) and option choices are parsed in code.
- Unknown stays unknown. "माहित नाही", "pata nahi" and "मालूम नहीं" map to the existing "Do Not Know" value only
  where that option exists.
- Lender policy wording is never paraphrased into a different meaning. An answer may explain a policy in Marathi,
  but a quoted condition, cut-off or exclusion keeps the English original next to the explanation where the two
  could differ (for example "minimum 2 years ITR" or "negative profile: …").
- Names, lender / product / program names, UM codes, phone numbers, PIN codes, URLs, `[S#]` / `[W#]` citations and
  table rows built by the app are never translated or transliterated. Figures are always written with digits 0-9
  in Indian grouping (12,50,000), never Devanagari digits in answers.
- The figure check, citation check and after-answer checks run on every answer, whatever its language.

**Product**
- English keeps working exactly as today. With the switch off, nothing changes. With it on, English questions give
  the same answers as before (regression and golden comparison).
- Behind one switch, `MULTILINGUAL=off|shadow|on` (plus `MULTILINGUAL_ONLY` = admins / emails, like
  `VOICE_ASSISTANT_ONLY`). `shadow` detects and logs language and parses figures both ways without changing answers.
- The language follows the partner and is never forced on them (section 3).
- Fixed app text (questions, options, hints, errors, headings, buttons) is translated **once**, reviewed, and kept
  in string catalogues in the repo. It is not translated by a model at runtime.
- Plain, everyday language, not textbook Hindi or Marathi. Use the words partners use, including English loan terms
  (EMI, CIBIL, ROI, LTV, FOIR, payout, ITR, OD/CC), as a glossary decides.

**Security, cost, process**
- No new outside provider, and no customer text sent anywhere new, without the user's approval in Stage 0.
- Model calls added for language (translation, extraction) are metered like the rest (`purpose(...)`), count
  towards plan limits and the monthly spend cap, and are cached. Target: no more than one extra fast-model call per
  non-English message on average.
- BYOK, permissions, billing, case memory, answer monitoring and private-row rules apply unchanged.
- **Never run golden tests without the user's explicit OK.** Ask before every golden run.
- Do not deploy. Commit only when the user asks.

---

## 3. How language is chosen

- **Per message:** `language.detect()` on what the partner wrote or said, improved for mixed text (a Devanagari
  Marathi sentence with English loan words is `mr`, not English).
- **Per conversation:** remember the conversation's language. Short or language-neutral replies keep it: "25 lakh",
  "780", "411001", "ho", "haan", "हो", "Salaried", a tapped option. A Marathi conversation does not jump to English
  because the partner typed a number.
- **Asked for:** "answer in English", "मराठीत सांगा", "Hindi mein batao" switch the conversation, and the partner
  sees that it switched.
- **Account preference:** Auto (default) / English / हिंदी / मराठी in the user menu, beside the theme switch. It
  sets the screens' language and is the starting language for new conversations. Auto follows the partner's
  writing.
- **Script follows the partner:** Devanagari in, Devanagari out. English letters in, English letters out (Hinglish
  or Marathi in Roman script).
- **Mixed Marathi and Hindi:** decide from the dominant language. When it is unclear, answer in the conversation's
  language, not a guess.
- Store per message: detected language, the language answered in, and (for non-English) the English working text,
  for monitoring and debugging.

---

## 4. Scope, part by part

**Understanding (all chat modes)**
- Number parsing, extended `num()` or a new module used by it:
  - Devanagari digits ०-९.
  - Hindi and Marathi number words in both scripts: ek / don / do / teen / pach / paanch … pannas / pachchees /
    pastis; sava, savva, dedh, didh, adhai, adich, saade, sadhe.
  - Units: lakh / लाख / लाख; crore / करोड़ / कोटी; hazar / हज़ार / हजार; "k", "L", "cr".
  - Periods: mahina / महिना / महिन्याला / प्रति माह for monthly; saal / varsh / वर्ष / वर्षाला / सालाना for yearly.
  - Years and months for age, tenure and vintage.
  - The voice audit's "pachchees lakh" case must give 25,00,000 and nothing else.
- Yes / no / don't know in every language and script: haan, ha, ho, होय, हो, हाँ, nahi, nahin, नाही, नहीं, pata
  nahi, माहित नाही, मालूम नहीं, and so on.
- A reviewed loan glossary (`app/rag/glossary_*.json` or similar) maps partners' words to canonical fields and
  values, for example:
  - pagar / पगार / तनख्वाह for salary;
  - hapta / हप्ता / किस्त for EMI;
  - vyaj / व्याज / ब्याज for interest;
  - karj / कर्ज / ऋण for loan;
  - naukri / नोकरी / नौकरी for salaried;
  - dhanda / vyavsay / व्यवसाय / धंधा for business;
  - dukan / दुकान for shop;
  - ghar / flat / सदनिका for property;
  - jamin / जमीन for land;
  - 7/12 / सातबारा for the land record.
  Used by detection, routing (`spelling.py`, `profile.detect`, `calc_question`, `doc_route`) and extraction.
- Free-text case details ("customer cha pagar 85 hazar, 2 loan chalu ahet, hapta 18,000 total, CIBIL 760") reach
  the same profile fields as the English sentence, through the existing intake / `entities` / `fact_extraction`
  path. The figure-trace rule applies.
- Translation for search stays (`to_english`). Improve it for mixed Marathi, keep the cache, and measure retrieval
  in each language against English (same top lenders and passages).

**Answers**
- Answers the model writes: `language.RULES`, extended with the glossary and the "quote policy, then explain"
  rule.
- Answers the app builds without the model: every fixed label, heading, sentence and status ("Policy Match",
  "Unverified / lender rule not loaded", "Points to check", banker table headings, the 7 profile sections, the CE
  report sections, the checks line, statement / GST / financials layouts) comes from the string catalogue in the
  answer's language. Values, names, codes and figures do not change.
- Follow-ups, clarifying questions, red-flag confirmations, minutes-left and limit messages, errors and "not found"
  replies come in the conversation's language.
- Case memory, chips and conversation titles: the stored facts stay canonical. What the partner sees is shown in
  their language.

**Questionnaire, checklist, intakes (all loan types, old and new questionnaire, car, CE, Project Finance,
Machinery, Medical, MSME-CGTMSE)**
- Questions, options, hints, placeholders, validation and confirm messages come from the catalogue.
- An answer in any language or script maps to the canonical option ("नोकरी" → Salaried; "ready aahe" → Ready
  Possession). An answer that maps to nothing is asked again in the partner's language, never guessed.
- The unusual-answer confirmations and red flags (`intake-all-mandatory`) work the same.

**Document Chat**
- Questions in any language, answers in that language: the routes, formula answers, bank statement / GST /
  financials / income / sanction layouts, and cross-document checks.
- Documents written in Marathi or Hindi (7/12 extracts, sale deeds, gram panchayat certificates, shop licences,
  Hindi ITR acknowledgements): reading them is **in scope only if decided in Stage 0** (OCR languages, quality,
  cost).

**Voice (the same partner experience, spoken)**
- Listening: transcripts in Devanagari and in English letters are accepted when the switch is on.
  `clean_transcript()` no longer rejects them.
  - The listening language comes from the conversation language. Use auto-detect only where tests show it is
    reliable.
  - Choose the provider per language in Stage 0: Whisper large-v3 for `en` and `hi`; Sarvam (Saarika) for `mr`,
    `hi` and code-mixed speech if approved. Measure, don't assume.
- Read-back of figures and choices in the partner's language, with numbers said the Indian way ("पंचवीस लाख", "pachchees
  lakh"), and yes / no recognised in every language.
- Speaking: Sarvam Bulbul `hi-IN` / `mr-IN` voices if approved. Browser voices otherwise: `hi-IN` is common,
  `mr-IN` is rare, so decide the fallback (Hindi voice for Marathi text, or English with captions only).
- `speech_text.speech()` (the spoken version of an answer) handles Devanagari: what to read and skip, figures and
  units in words in that language, and private rows never spoken.
- The voice-equals-typed tests (`test_voice_newchat`) are repeated for each language.

**Screens (web and, if decided, mobile)**
- A small i18n layer for partner-facing screens: catalogue files (`en`, `hi`, `mr`), a `t()` helper and language
  from the account preference. No heavy framework unless it earns its place.
- Scope:
  - partner pages: New Chat, Document Chat, Help & Support, user menu, plans and minutes-left, errors, empty
    states, onboarding;
  - the voice bar and full view.
- The admin console stays English unless decided otherwise.
- Fonts: a Devanagari-capable font (for example Noto Sans Devanagari) in the theme. Check line height, wrapping,
  and phone width at 390 px in light and dark mode.
- Dates in Indian style. Numbers keep 0-9 digits and Indian grouping in every language.

**PDF reports and invoices**
- Answer PDFs in the answer's language, with a Devanagari font embedded and correct shaping (conjuncts, matras).
  Prove it with a rendered page image in the test.
- Invoices stay English (GST invoices) unless decided otherwise.

**Admin, monitoring, billing**
- Answer quality / monitoring:
  - show the language, the original text, and the English working text beside it;
  - filter by language;
  - the judge scores non-English answers against the same checks.
- Usage per language and the cost of language-model calls in the admin usage views.
- Admin-editable response instructions and report patterns still apply. Say clearly where an instruction is
  English-only.

---

## 5. Stages

### Stage 0: audit and decisions (no product code)
Write `MULTILINGUAL_AUDIT.md`:
1. Every place text enters or leaves the app (API routes, app-built answers, frontend strings, voice, PDFs,
   mobile) and how each handles language today, with file and line.
2. A measured baseline:
   - a small set of real-style questions in all five forms (at least 10 per form, covering KB questions, a full
     case, a calculation and a Doc Chat question);
   - run on the current code with the fake or real model, as the user approves;
   - what is detected, what is extracted, which lenders and figures come back, and what is wrong.
3. Number-word and yes / no gaps, with examples.
4. Voice findings: what Whisper large-v3 does with Hindi and Marathi speech, in each script. Test Sarvam only if a
   key is provided.
5. The cost estimate for extra model calls per non-English message.
6. A recommendation for each decision below, in a table, then **stop and ask**:
   1. **Languages and scripts:** are all five forms in scope at once, and do answers follow the partner's script?
   2. **Fixed text:** who reviews the Hindi and Marathi catalogue (the user, an internal person, or a first draft by
      the model reviewed by the user)? Glossary owner?
   3. **Account language switch:** Auto / English / हिंदी / मराठी? Does it change screens only, or answers too?
   4. **Admin console:** stays English?
   5. **Mobile app (`mobile/`):** in scope now, or later?
   6. **Voice providers:** Sarvam key for Marathi listening and speaking? The fallback for Marathi when there is no
      paid voice?
   7. **Documents in Marathi or Hindi:** read them (OCR languages, cost) or not in this project?
   8. **Policy quoting:** always show the English original beside an explained condition, or only when meaning
      could differ?
   9. **PDFs and invoices:** PDFs in the answer's language; invoices English?
   10. **Cost:** an extra model call per non-English message, acceptable within the Rs 50k / month cap?
   11. **Evaluation:** who provides or approves the multilingual test questions? Is a golden run with the switch on
       allowed?

### Stage 1: language core
- The `MULTILINGUAL` switch, conversation language state, account preference (backend and API), explicit switching,
  and storage of detected / answered language and English working text.
- Better `detect()` for mixed Devanagari + English and for short replies.
- The number / yes-no / don't-know parser and the glossary, with unit tests (hundreds of cases, both scripts, voice
  transcripts' styles).
- The figure-trace check (section 2) as a reusable function.

### Stage 2: understanding
- Glossary-aware routing (New Chat modes, profile detection, typed calculations, Doc Chat routes).
- Free-text case extraction in every language through the existing path, with the figure-trace check and
  confirmation.
- Translation-for-search improvements and a retrieval comparison per language against English.

### Stage 3: answers
- The string catalogue for app-built answers. Every app-built answer in `hi`, `hi-latn`, `mr` and `mr-latn`.
- Model answers: the extended language rules, policy quoting, figure and citation checks on non-English answers.
- Not-found, follow-ups, errors and limit messages in the conversation language.
- **Equivalence tests:** the same cases in five languages give the same lenders, statuses and figures.

### Stage 4: questionnaire, checklist and intakes
- All questions, options, hints and messages from the catalogue, for every loan type and both questionnaires.
- Answers in any language mapped to canonical values. Tests: a full case answered in each language reaches the same
  result as English.

### Stage 5: Document Chat
- Questions and answers in every language across all Doc Chat routes and layouts.
- Marathi / Hindi documents only if approved in Stage 0.

### Stage 6: voice
- Listening per language (providers as decided), Devanagari transcripts accepted, read-back and spoken numbers in
  the partner's language, speaking voices and fallback, captions.
- Voice-equals-typed tests per language. System and e2e voice tests with fake transcripts in each language.
- Latency measured per language (first word), compared with the English figures in `VOICE_ASSISTANT.md`.

### Stage 7: screens and PDFs
- The i18n layer, catalogues, user-menu language switch and Devanagari font for partner screens (and mobile if
  decided).
- PDFs with embedded Devanagari font and shaping, proven with rendered images.
- e2e tests: a partner who chooses मराठी completes a case and a Doc Chat question; no horizontal scroll at 390 px;
  dark mode.

### Stage 8: monitoring, evaluation and release
- Admin views:
  - language, original and English text in answer monitoring;
  - usage and cost per language.
- The multilingual evaluation set. Run it only with the user's OK when it touches golden tests or the real model.
  Report per-language accuracy for detection, extraction, lenders and figures.
- `MULTILINGUAL.md`: settings, how language is chosen, glossary and catalogue upkeep (how to add a phrase), known
  limits, and a release plan (off → shadow → on for admins → on for all) with what to watch at each step. README
  pointer.

---

## 6. Testing (every stage)

- Unit tests for every parser, detector and catalogue lookup. Every catalogue key exists in all languages; a missing
  key fails the build.
- **Equivalence tests** are the core of this project: one case written in `en`, `hi`, `hi-latn`, `mr` and
  `mr-latn`, typed and by voice (fake transcripts). They must give identical canonical profile fields, identical
  rules-engine results and identical formula figures.
- Figure-trace tests: a translation that adds, drops or changes a number is caught.
- Answer checks: digits 0-9 in Indian grouping, names and codes unchanged, citations intact, private rows never
  shown or spoken.
- English regression: the full non-golden suite (exclude `tests/test_golden_cases.py`, `test_golden_coverage.py`,
  `test_golden_seed.py` and `test_doc_chat_golden.py` unless the user approves), the system tests and the e2e
  suite. Use `venv\Scripts\python.exe`.
- After backend changes, restart the local server and prove the new code is running. Auto-reload can hang.

## 7. Report after each stage

What changed (files), what the partner now sees (with an example in each language), test counts (new and full
regression), measured accuracy or latency where relevant, cost impact, anything found or broken along the way, and
what the next stage needs from the user.
