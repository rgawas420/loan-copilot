# Multilingual support: Stage 0 audit

Date: 2026-11-28. Branch `byok` at b5865bf. Prompt: `MULTILINGUAL_PROMPT.md`.
No product code was changed for this audit. Everything below was measured with local code only (no model calls),
plus the local `audit.db` answer log. Items that need the real model, voice recordings or production data are
listed in section 7 and wait for your OK.

---

## 1. Summary

1. **A Marathi partner who types a full case loses most of it today.** On 2026-11-28 a Business Loan case was typed
   in Marathi with about 10 details: amount ३०,००,०००, Pune, business owner, age ३२, 5 years in business, income
   १,००,००० a month, no obligations, CIBIL ८५०, ABB, ITR/GST, NA property. 9paisa kept **2** (loan type and
   CIBIL) and replied in English ("Noted for Case 1 … Still not given: Monthly Income, …").
   - The same case in English gives 7 details from the same code (`case_memory.read`).
   - Root cause:
     - The case reader is English-only.
     - The English translation made for search did not reach it for this message.
     - Probable reason: the translator is told to keep place names "as written", so "रॉयल हॉटेल, पुणे" stays in
       Devanagari, and `language._translate` throws away any translation that still contains Devanagari
       (`app/rag/language.py:134`). It then falls back to the original Marathi.
     - **To confirm with one model call** (section 7).
2. **Devanagari unit words are ignored, so amounts come out 1,00,000 times too small.**
   - "25 लाख" and "२५ लाख" read as **₹25**, "85 हज़ार" as **₹85** and "1.5 करोड़" as **₹1.50**
     (`eligibility.num`). The questionnaire accepts "२५ लाख" as a valid loan amount.
   - Its "unusual answer" check asks back ("₹25 looks low for a Home Loan … send it again"). If the partner
     resends, ₹25 is stored.
   - Case details given as free text go through the same reader with no such check.
   - **This is a live bug for every partner who writes a unit in Devanagari.**
3. **Hindi and Marathi number words are not read at all.**
   - Examples: pachchees, पंचवीस, dedh, सव्वा, अडीच, साडेतीन, ek, don, das.
   - Only 13 of 45 number phrases come out right (all of them digits with English units).
4. **Yes / no / don't-know and options work only in English letters.** Only 4 of 27 answers matched:
   - "haan", "ho" and "nahi" work;
   - "हो", "होय", "नाही", "नहीं", "माहित नाही", "पता नहीं", "nako", "naukri" / "नोकरी" and "ready aahe" do not.
5. **Language detection is mostly good: 47 of 50.**
   - It misses short Hinglish and Marathi questions that are mostly English words ("personal loan ke liye kaunse
     documents chahiye?").
   - It has no memory: a "25 lakh" or "हो" reply in a Marathi conversation counts as English.
6. **Answers the model writes already follow the partner's language.** A Marathi KB answer came back in Marathi.
   **Answers the app builds are English**: the profile layout, eligibility snapshot, "Noted for Case", bankers, Doc
   Chat layouts and the questionnaire. Partners who wrote in Hinglish or Marathi got English profile tables.
7. **Voice refuses Devanagari.**
   - A spoken "पंचवीस लाख" or "हो" gets "I could not read that clearly".
   - A spoken "pachchees lakh" gets "I did not catch that".
   - Listening is fixed to English (`voice.py:184`) and speaking to `en-IN` (`voice.py:212`, `output.js:129`).
   - Spoken Marathi answers come out mixed ("EMI 18,500 rupees दरमहा. FOIR 42 percent. The details are on
     screen.").
8. **PDF reports already render Devanagari correctly** in the body (letters and joined letters checked on a
   rendered page). Only the page header and footer use the Latin-only font. Re-check in the Docker image before
   release.
9. **There is a lot of fixed text** (counted roughly):
   - questionnaire and intakes: about 352 question texts and 184 option labels, plus hints and errors;
   - app-built answers: about 1,000 sentences and labels;
   - web screens: about 660 strings;
   - mobile: about 80 strings in 35 screens.

---

## 2. Where text comes in and goes out today

| Place | In (understanding) | Out (answer / screen) | Language today |
|---|---|---|---|
| New Chat / KB chat (`app/rag/chat.py`) | `language.detect` per message; `to_english` for routing and search (1215-1218, 1433-1435) | Model answer in partner's language (`language.rules`); app-built parts English | Mixed |
| Case memory (`app/rag/case_memory.py`) | `read()` English patterns only; gets the translation when one is made | "Noted for Case …", "Still not given …" English | English |
| Profile answer (`profile.py`, `bankers.py`) | via translation | 7-section layout, UM codes, banker table: English | English |
| Typed calculations (`typed_calc.py`, `calc_question.py`, `doc_calc.py`) | `num()` English units only | Tables and lines English | English |
| Questionnaire / checklist / intakes (`questionnaire.py`, `checklist*.py`, `car_intake.py`, `business_intake.py`) | `validate` + `match_option`: English and a few Hinglish words | Questions, options, hints, errors English | English |
| Rules engine, formulas, eligibility | canonical values | statuses and reasons English | English (correct: canonical) |
| Document Chat (`doc_chat_answer.py`, `statement.py`, `gst.py`, `financials.py`, `income_docs.py`, `cross_check.py`) | `to_english` for routing (390-393) | Model parts follow language; layouts English | Mixed |
| Web search / official answers (`websearch.py`, `official_answer.py`) | language passed | Model answer follows language | Follows |
| Not-found replies | | `NOT_FOUND` in hi / hi-latn / mr / mr-latn | Follows |
| Voice (`services/voice.py`, `rag/speech_text.py`, `frontend/src/voice/`) | Whisper `language="en"`, Roman-script prompt; Sarvam `saaras:v4` translit; Devanagari refused | `en-IN` voice; read-back English | English only |
| PDF reports (`services/doc_chat_report.py`) | | Body follows answer; header English | Works in body |
| Invoices (`services/invoices.py`) | | English | English (fine) |
| Web screens (`frontend/src`) | | no translation layer | English |
| Mobile (`mobile/`, Expo) | same API | no translation layer | English |
| Admin console | | English | English |
| Answer log (`answer_log.language`) | stores detected language | admin views | Stored, not shown or filtered |

---

## 3. Measured baseline (local code, no model)

Script: `ml_baseline.py` in the session scratchpad (re-runnable).
Test set: 50 questions, 10 for each of the 5 forms (KB, case, calculation, Doc Chat), plus 6 short replies, 45
number phrases, 27 option answers, voice transcripts and a Devanagari PDF.

| Check | Result | Misses |
|---|---|---|
| Detection, English | 10 / 10 | |
| Detection, Hindi | 10 / 10 | |
| Detection, Hinglish | 9 / 10 | "personal loan ke liye kaunse documents chahiye?": English |
| Detection, Marathi | 10 / 10 | |
| Detection, Marathi + English | 8 / 10 | "personal loan sathi konte documents lagtat?", "pagar 85000 ani EMI 30000 asel tar FOIR kiti?": English |
| Short replies keep the conversation's language | not possible | detection is per message only |
| Number phrases | **13 / 45** | Devanagari units read as 1 (25 लाख → 25); every number word fails |
| Option answers | **4 / 27** | every Devanagari yes / no / don't-know; naukri, धंधा, vyavsay, ready aahe, under construction hai |
| PIN in Devanagari digits ("४११००१") | refused | age and CIBIL in Devanagari digits are accepted: inconsistent |
| "check nahi kela" for CIBIL | refused | "Not Checked" in Hinglish or Marathi |
| Voice: Devanagari transcript | refused ("script") | |
| Voice: "pachchees lakh" | "I did not catch that" | |
| Voice: spoken Marathi answer | mixed English unit words and English closing line | |
| PDF with Devanagari | correct in body | header and footer font Latin-only |

### Real messages in the local answer log
- `audit.db` holds 349 answers: 325 English, 13 Hinglish, 6 Marathi, 5 Marathi in English letters. These are
  local test data, not production.
- Hinglish and Marathi cases ("majha kade ek customer ahe tyachi salary 1.20 lakh ahe …"):
  - lenders and figures came back, but in an English profile layout;
  - "CIBIL ok" was stored as the CIBIL value "ok";
  - "salary" did not set Employment = Salaried;
  - "hadapasar" (Hadapsar, Pune) was not taken as the location.
- Marathi KB question ("HDFC balance transfer policy give me in marathi"): answered in Marathi, cited.
- Marathi Devanagari case of 2026-11-28: 2 of about 10 details kept (summary point 1).

---

## 4. Voice findings

- Listening:
  - Groq Whisper `whisper-large-v3` with `language="en"` and a Roman-script prompt;
  - Sarvam `saaras:v4` in `translit` mode (Roman output) as the backup, untested (no key).
- `clean_transcript` refuses any Devanagari, and `readback` handles English and a few Hinglish words only.
- Speaking: Sarvam `bulbul:v3` with `en-IN`, or the browser's `en-IN` voice.
- Not measured yet: how Whisper large-v3 handles Hindi and Marathi speech, in each script. This needs recordings
  (yours, or partners', with consent) or approved synthetic speech (section 7).
- Expected from the providers' published language lists (to verify): Sarvam covers `hi-IN` and `mr-IN` for both
  listening and speaking. Browsers usually have a `hi-IN` voice; `mr-IN` is rare.

## 5. Cost

- **Today:**
  - every non-English chat message already makes one fast-model translation call (`query_rewrite`, cached);
  - the fast model is `gpt-5-mini` (OpenAI) or `openai/gpt-oss-20b` (Groq, seed price $0.075 / $0.30 per
    million tokens in `usage.py`);
  - at about 400 tokens in and 80 out, that is well under ₹0.05 a message.
- **Added by this project:**
  - string catalogues cost nothing at runtime;
  - number words, yes / no and the glossary are local code;
  - possibly one more fast call for free-text case extraction where translation alone is not enough (Stage 2
    decides from measurements);
  - voice in Hindi or Marathi through Sarvam at the configured ₹30 an hour for listening and ₹30 per 10,000
    characters for speaking, the same as English through Sarvam.
- **Expected impact on the Rs 50k a month cap:** small. Re-check after Stage 2 with real counts.

## 6. Size of the work (rough counts)

| Area | Fixed English text |
|---|---|
| Questionnaire (249 questions) + business intakes (169) + car intake | about 352 unique question texts, 184 option labels, plus hints, placeholders and errors |
| Checklist (`checklist.py`, `checklist_flow.py`) | about 200 |
| App-built answers (profile, bankers, statement, GST, financials, income, cross-check, CE report, formulas, eligibility, follow-ups) | about 1,000 |
| Web partner screens (`frontend/src`, excluding admin) | about 660 |
| Mobile (`mobile/src`, 35 screens) | about 80 |
| Admin console | not counted (recommended to stay English) |

---

## 7. Not done yet: needs your OK

1. **Real-model baseline (small cost, about ₹50-100).**
   - The 50 test questions through translation and answers on the local server.
   - One translation call on the Marathi case to confirm why it was thrown away (summary point 1).
   - Uses your OpenAI or Groq keys.
2. **Voice samples.**
   - Hindi, Hinglish, Marathi and Marathi-English speech to test Whisper (and Sarvam if a key comes).
   - Either your recordings (about 20 short clips) or synthetic speech you approve.
3. **Production language counts (read-only).**
   - One query on the production answer log to see how many real partners write in each language today.
   - Read-only over SSH, no changes.

---

## 7a. Results after approval (2026-11-28)

**Cause of the lost Marathi case: confirmed.**
- The translator (`gpt-5-mini`) kept every figure in Devanagari ("३०,००,००० रुपये", "CIBIL: ८५०"), as its prompt
  told it to keep numbers "as written". Any Devanagari in the reply discarded the whole translation.
- It also **changed a figure**: "१,००,०००" became "१,०,०००".

**Live bugs fixed (decision 12, uncommitted):**
- New `app/rag/indic_numbers.py`. It turns Devanagari digits into 0-9 and reads the unit words लाख / लक्ष, करोड़ /
  करोड / कोटी / कोटि, हज़ार / हजार and रुपये. It also handles Marathi and Hindi endings after a figure ("40
  lakhacha", "२५ लाखावर", "85 hazarachi"); "85 hazar" is now read as thousand in case memory too.
- Used by `eligibility.num` (every amount reader), `case_memory.read` / `amount_of`, and `questionnaire.validate`.
  Answers are stored as read ("२५ लाख" → "25 lakh", "४११००१" → "411001").
- `language._translate`:
  - digits and units are made plain before the model sees the question;
  - names and places are asked for in English letters;
  - a word or two left in Devanagari no longer discards the translation; only a mostly-Devanagari reply does;
  - **a translation that drops or changes any figure is not used.**
- Three more live bugs found and fixed along the way:
  - "40 lakhacha flat" and "25 lakhavar" were read as ₹40 and ₹25;
  - case memory read "salary 85 hazar" as ₹85;
  - a PIN in Devanagari digits was refused.
- The same Marathi case with the real model now keeps **7 details** (loan type, self-employed, Pune, income
  ₹1,00,000, amount ₹30,00,000, CIBIL 850, age 32), the same as English.
- Tests:
  - `tests/test_indic_numbers.py`: 44 tests;
  - after the final code, 1,002 related tests pass (language, numbers, questionnaire, intakes, checklist, case
    memory, calculations, rules, profile, bankers, voice);
  - full non-golden regression on the first version: 3,570 passed and 1 failed. The one failure was the checklist
    system test timing out under load; it passes on its own in 24-31 s.
- Plain English amounts skip the new step at once, so `num()` is no slower than before.

**Real-model translation baseline (40 non-English questions):**
- 37 translated with the correct meaning. The 3 not translated are the detection misses in section 3.
- **Every figure kept in all 40.**
- Translation adds about 3.3 s on average.
- One reading gap: "hapta" is translated as "installment", which case memory does not take as EMI. This is for the
  Stage 2 glossary.

**Real-model answers (9 questions):**
- Hindi and Marathi in Devanagari: the KB question and the case are both answered in that language, with the same
  figure as English (HDFC from 7.60%).
- Hinglish and Marathi-English cases: answered in the partner's style ("Haan, 45 lakh Home Loan … match karte hain";
  "Ho, … multiple lenders fit hotaat").
- **Short KB questions in Hinglish and Marathi-English ("HDFC home loan cha ROI kiti aahe?") came back in English**
  even though detection was right. One answer path ignores the language; Stage 3 finds and fixes it.

**Production (read-only, 2026-10-30 to 2026-11-27):**
- 325 answers: 316 English and 9 Marathi in English letters (2.8%), from 2 of 12 partners.
- No Devanagari or Hindi yet.

**Voice samples:** waiting for your recordings (about 20 short clips: Hindi, Hinglish, Marathi, Marathi-English;
amounts, yes / no, a full case).

## 7b. Stage results

**Stage 1 (dee61c9, bb33c65):** see the commit messages.
- Number phrases 45 / 45; detection 50 / 50; yes / no / don't-know answers all matched.
- 141 new tests. Full regression: 3,710 passed, and the 2 failures were fixed in bb33c65.

**Stage 2 (2026-11-28), understanding:**
- **Glossary words read locally.** Routing and the case reader see the glossary's English terms (`spelling.fix` →
  `indic_words.english_terms`), with Marathi endings and stem changes ("pagarachi", "haptyacha", "पगाराचा").
  So "hapta 18000" is EMI ₹18,000 and "पगार ८५ हजार" is income ₹85,000, with no model call.
  - Words of 3 letters or fewer take no endings, so a name like "Rina" is safe.
  - The bare "rin" (ऋण) was removed from the glossary: it matched names.
- **The translator gets the glossary terms** ("hapta / हप्ता / किस्त = EMI"), and case memory now reads
  "installment" as EMI.
- **Figure check (section 2).** In New Chat and Document Chat, a detail read from a translation is stored only when
  its figure is in the partner's own words (`Resolution.original`, `indic_numbers.traceable`). Otherwise the reply
  says "Not noted, please type again with the figure: …".
- **Retrieval across languages:** 6 KB questions × 5 forms, real model, local knowledge base.
  - Every translation was a correct English question, and the four non-English forms agree closely with each other.
  - The top source matched English in 25 of 30 searches.
  - Whether the search found enough to answer was the same in every language for all 6 questions.
  - Where passages differ (Nashik LAP: 25-40% overlap), it is the translation's wording against the English
    wording ("banks provide loans on" vs "lenders give loan against"). That is a general sensitivity to phrasing,
    not a language fault. Nothing language-specific to fix in search.
- 15 new tests (`tests/test_multilingual_understanding.py`).

**Stage 3 (2026-11-28), answers:**
- **Short Hinglish and Marathi-English KB questions answered in English: fixed.**
  - The model only saw the English translation; it is now also shown the partner's own words (`language.rules`,
    both switch positions, since it fixes an existing rule).
  - Real model: "HDFC home loan cha ROI kiti aahe?" → "HDFC Home Loan cha ROI 7.60% p.a. pasun start hoto";
    "personal loan ke liye kaunse documents chahiye?" → "Personal loan ke liye normally yeh documents lagte hain".
    Same figures as English.
- **The app's own replies in the partner's language** (MULTILINGUAL=on).
  - New `app/rag/localise.py` with the catalogue `app/assets/language/strings.json`: 82 strings, DRAFT, needs your
    review.
  - Covers the "need more details" profile reply (customer table, eligibility snapshot, missing details), "Noted for
    Case" with its update / undo / which-case replies, the banker table's sentences, and the checklist "still to
    confirm" reply.
  - Values, names, figures and citations are never changed (tested). Devanagari forms translate labels; the
    English-letter forms keep short labels in English and translate sentences.
- **Follow-ups keep working.** Earlier answers are read back in English (`localise.to_english`): the
  translate-then-read-back round trip gives the exact original in all four languages. "### Bankers",
  "**Also check:**" and "**Customer Profile**" are never translated, by the app or by the model.
- **Policy quoting (decision 8, MULTILINGUAL=on).** A lender's condition, cut-off or exclusion keeps its English
  wording in brackets beside the explanation.
- **Still English** (left for later; built from many variable pieces):
  - the long "Requested loan: not yet known: …" explanation;
  - typed-calculation and CE report sections;
  - the evidence router's "which policy?" question;
  - the Document Chat layouts (Stage 5) and the questionnaire (Stage 4).
- **Equivalence:** the same detail in Hindi, Hinglish, Marathi and Marathi-English is noted as the same value
  (₹2,00,000, Monthly Income) through the real chat path.
- 22 new tests (`tests/test_multilingual_answers.py`).

**Stage 4 (2026-11-28), questionnaire, checklist and intakes:**
- **The text.** `scripts/draft_language_catalogue.py` reads every partner-facing string from the questionnaire,
  car intake, business intakes, category flow, checklist flow and the 21-point checklist: questions, options,
  placeholders, heading parts and messages. F-strings become templates with `{p1}` values. 1,354 strings.
  - The app's fast model drafted all four forms (about ₹100 in two runs; only the app's own text was sent).
  - Every line is checked in code: placeholders, no figure invented or lost, Devanagari for hi / mr, plain English
    letters (diacritics stripped) for the -latn forms, no broken Devanagari.
  - Result: Devanagari for 1,280 (hi) / 1,269 (mr) strings; English letters for all 1,354. The rest show English.
  - One message written by hand: the Marathi progress line "अजून 17 प्रश्न बाकी आहेत; …".
  - **Known draft weaknesses for review:** messages whose values carry meaning read awkwardly ("₹25 दिसतोय low साठी
    Home Loan"); some option names stay English ("Balance Transfer").
  - Review sheet: `python scripts/draft_language_catalogue.py --review sheet.csv`; your corrections go back with
    `--apply sheet.csv` (status column: approved).
- **Showing it** (`app/rag/localise.py`, `ui` / `ui_payload`):
  - `/api/questionnaire/next` and `/answer` take `language` (the screens send it in Stage 7); an answer typed in
    Hindi or Marathi sets it too.
  - Question text, placeholder, the required note, checkpoint headings, the progress message, summary labels and
    error / confirm messages are translated.
  - Option values stay canonical, with `option_labels` / `quick_labels` beside them.
  - Matching is exact whole string, then whole message, then pieces of 3+ words; never a short label inside other
    text ("HDFC Bank" stays). Off = English, exactly as before.
- **Answers in any language** map to the option: the option's translated label, the glossary term ("नोकरी" →
  Salaried, "dhanda" → Self-Employed Business, "तयार आहे" → Ready Possession), with "aahe" / "hai" endings dropped.
  This is understood with the switch off too. Unmatched answers are asked again ("HDFC Bank", "Saha" are not options).
- **Equivalence:** Home Loan, Personal Loan, LAP, Business Loan and Car Loan answered in Hindi / Marathi (both
  scripts for Home Loan), with number words, Devanagari digits, translated option labels and हो / नाही, give the
  same stored case as English. The rules engine gives the same programs, statuses and maximum loans.
- The chat's checklist "still to confirm" reply also uses the questionnaire phrases.
- 28 new tests (`tests/test_multilingual_questionnaire.py`).

**Stage 5 (2026-11-28), Document Chat:**
- **The session keeps its language** the way a New Chat does (`multilingual.for_answer` with the session as the chat,
  `doc:<id>`). Deleting the session deletes it.
- **What the model is told:** the answer's language and, with MULTILINGUAL on, to quote lender conditions in English.
  The model already gets the partner's own words; routing and search get the translation.
- **The app's own replies come in the language:** "attach a document first" / "still being read", the case "noted"
  reply, "to match lenders I need the loan type and the city" with the documents' table, and the calculation table
  the app puts in place of a wrong model answer. 12 catalogue lines were added (94 in all).
- **The "not found" sentence** stays English while the app checks it, then is saved and shown in the partner's
  language. It still counts as not found.
- **The answer log** keeps the Document Chat turn's language and the English worked from.
- **Short fragments keep the chat's language** (all chats): a message of up to 3 words with no English sentence
  words ("page 30", "processing fee?", "ok thanks"). "What is ROI?" is still English.
- **Not in this project (decision 7):** reading documents written in Marathi or Hindi.
- **Still English:** the long analysis layouts (statement, GST, financials, income, cross-checks) are written by the
  model from English section names. With the language rule the model writes them in the partner's language;
  their fixed tables stay as the app built them.
- 7 new tests (`tests/test_multilingual_doc_chat.py`).

**Stage 6 (2026-11-28), voice:**
- **Listening follows the chat's language** (sent by the app from `/api/language`).
  - Hindi / Marathi (Devanagari) chats: Whisper is called with `language=hi` / `mr` and a prompt in that language;
    Sarvam with `hi-IN` / `mr-IN` and Devanagari output.
  - English, Hinglish and Marathi-English chats are heard in Roman script as before.
  - Devanagari transcripts are accepted (digits turned into 0-9); other scripts still get "say it again".
- **Read-back in the language:** "मी ऐकले 25 लाख रुपये. बरोबर आहे का?", "Maine suna 25 lakh rupaye. Sahi hai?", PIN,
  "माहित नाही", "चेक नाही केला". Yes / no / stop / more are understood in Devanagari and Marathi too ("हो", "होय",
  "नाही", "नको", "थांबा", "अजून"). Voice's own phrases (cues, "say it again", options) come in the language
  (`frontend/src/voice/phrases.js`).
- **Spoken answers:** Devanagari sentences are split on "।". "Rupees / percent / lakh / crore / years" become
  "रुपये / टक्के or प्रतिशत / लाख / कोटी or करोड़ / वर्षे or साल"; the disclaimer and "say more" are translated.
- **Speaking:**
  - Sarvam `hi-IN` / `mr-IN` (needs the key).
  - Device voices: Hindi → a `hi-IN` voice; Marathi → an `mr-IN` voice if the device has one, else captions only
    (decision 6). English letters → Indian English.
- **Equivalence:** a Home Loan case spoken in all four forms (Whisper-style transcripts, read back, then sent) gives
  the same stored case as typed English.
- **Not measured yet:** how well Whisper and Sarvam actually hear Hindi and Marathi speech. This waits for your
  recordings.
- 23 new tests (`tests/test_multilingual_voice.py`); the voice suites pass (105).

**Stage 7 (2026-11-28), screens and PDFs:**
- **Screen translations:** `frontend/src/i18n.js` with `t()`, Hindi and Marathi dictionaries (`src/i18n/hi.js`,
  `mr.js`; 130 strings, DRAFT). They cover the composer, the voice bar, the sidebar and user menu, New Chat
  (empty state, chips, answer actions, feedback, case sheet buttons) and Document Chat. The admin console stays
  English (decision 4).
- **Language in the user menu:** Auto / En / हिंदी / मराठी beside Theme, shown only when `/api/language` says it is
  available. It is saved for the account (and on the browser for the first paint), and every screen follows it at
  once.
- **Questionnaire:** the app sends the screen language; the chips show the translated labels and send the
  canonical option.
- **Font:** Noto Sans Devanagari added to the font stack.
- **PDF reports:** the body's own labels (report details, prepared by / on, customer case, question, sources,
  important) follow the answer's language with the switch on. The page header and footer stay the same on every
  report (brand, report ID, page). Devanagari in the body renders correctly (shaping checked in Stage 0).
- **End to end** (`tests/e2e/test_e2e_multilingual.py`, real browser):
  - a partner switches to मराठी, sees the screens and the questionnaire in Marathi, answers "पंचेचाळीस लाख",
    "४११००१", "चौतीस" and a Marathi option label, then switches back to English, kept after a reload;
  - on a 390 px phone in dark mode, Marathi does not scroll sideways.
- **Still English on screen:**
  - Help & Support, the billing / plans and usage pages, the password dialog, own API keys, the result card's
    detailed tables, the checklist panel, the case sheet fields and error toasts from the server;
  - the mobile app (decision 5: later).

**Stage 8 (2026-11-28), monitoring, evaluation and release:**
- **Answer quality:**
  - answer-language breakdown and filter, plus an HI / MR tag in the list;
  - the detail shows the answer's language, why that language, and the English the app worked from;
  - English search also finds Hindi and Marathi questions; the CSV has `answer_language`.
- **Cost per language:** each answer's AI request is tagged with its language (`ai_requests.language`). Billing &
  usage > Overview has a By answer language table (answers, calls, tokens, cost, per answer).
- **Evaluation set:** `app/assets/language/eval_set.json` (8 cases and 6 questions, each in five forms) and
  `scripts/multilingual_eval.py` (local; `--model` adds real translation, not run: needs your OK).
- **Found by the evaluation and fixed:**
  - a loan amount before the loan word was never read, in English too: "8 lakh car loan", "50 lakh LAP",
    "45 lakh ka home loan", "45 lakhache home loan";
  - "Home loan balance transfer of 40 lakh" gave no loan amount;
  - "koti" (Marathi crore in English letters) was not a unit, so "didh koti" and "sadetin koti" were unread;
  - short messages were detected as the wrong language, for example "३० लाख का home loan, सैलरी १ लाख महीना" as
    Marathi and "30 lakhache home loan, pagar 1 lakh mahina" as English.
  - Local result after the fixes: detection 14/14, figures 8/8 and lenders 14/14 in every form. Case details 8/8,
    except 4/8 in Hindi and Marathi Devanagari, where place names are read after translation.
- `MULTILINGUAL.md`: the guide and release plan. README pointer added.
- Tests: `tests/test_multilingual_monitoring.py` (13), `tests/test_multilingual_eval.py` (51).

## 8. Decisions

**2026-11-28: the user approved every recommendation below.**

| # | Decision | Recommendation |
|---|---|---|
| 1 | Languages and scripts in scope | All five forms at once. Answers follow the partner's script (Devanagari in, Devanagari out; English letters in, English letters out). |
| 2 | Who reviews the Hindi / Marathi text and owns the glossary | The model drafts the catalogue and glossary into a review sheet; you, or a Hindi / Marathi-speaking colleague who knows loans, approve each line. You own the glossary. Nothing ships unreviewed. |
| 3 | Account language switch | Auto / English / हिंदी / मराठी in the user menu. It sets the screens and the starting language of new chats; answers still follow what the partner writes. |
| 4 | Admin console | Stays English. |
| 5 | Mobile app | Later: after the web version is stable (an extra stage after Stage 8). The API changes in Stages 1-6 already serve it. |
| 6 | Voice providers | Get a Sarvam key: needed for Marathi speech in and out (Whisper's Marathi is expected to be weak; Stage 6 measures it). Without a paid voice: Hindi in the browser's `hi-IN` voice; for Marathi, captions only unless a `hi-IN` voice reading Marathi sounds acceptable in a test. |
| 7 | Reading documents written in Marathi / Hindi (7/12, sale deeds, certificates) | Not in this project. Document Chat's readers are built for figures in English statements and returns; land records are a separate project. Questions about English documents in any language are in scope. |
| 8 | Policy quoting | Show the English original next to the explanation only for eligibility conditions, cut-offs and exclusions, not for every sentence. |
| 9 | PDFs and invoices | Answer PDFs in the answer's language (the body already works; header and footer get a Devanagari font). GST invoices stay English. |
| 10 | Cost | Accept: at most one extra fast-model call per non-English message, metered and inside the existing cap. |
| 11 | Evaluation | I draft a 250-question set (50 per form, real-style cases from the answer log and the voice tests); you approve it. A golden run with the switch on happens at Stage 8, only with your OK. |
| 12 | **Fix the two live bugs now** (Devanagari units read as ×1; translation thrown away for Devanagari names) | Yes, as a small separate fix before Stage 1, not behind the switch: these give wrong amounts today. Plus tests. |
| 13 | Approve section 7 items 1-3 | Yes to 1 and 3; for 2, your recordings if possible (real accents beat synthetic). |
