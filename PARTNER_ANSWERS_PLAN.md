# Partner answer quality: what partners need from a case answer

Written 2026-12-14. Plan only: nothing here is built yet. Building starts stage by stage after the decisions in
section 4 are taken. No step calls an AI model for testing without the owner's OK.

Related: ACCURACY_AUDIT.md / ACCURACY_PROMPT.md (accuracy of figures and retrieval), NATURAL_ANSWERS.md (today's
answer style), app/rag/profile.py `NATURAL_PROFILE_RULES` (today's 12-part case answer).

## 1. What production shows (read-only, counts only, 2026-10-30 to 2026-12-13)

Read inside the production container from `/srv/var/audit.db` (answer log + account types). Nothing was copied off
the server except the counts below; no question or answer text was read out.

**Who asks case questions**

| | Case answers | Users |
|---|---|---|
| Staff (admins, support) | 148 | 6 |
| Channel Partners | 14 | 6 |
| Customers (User accounts) | 8 | 1 |
| **All** | **170** (126 written answers + 43 "Find suitable banks" result cards + 1) | 13 |

**This is the main caveat.** 87% of case answers are staff testing. Real partner traffic is 14 case answers, so
every partner number below is a lead, not a rate. Section 3, Stage 5 fixes how we measure from now on.

**What a case answer looks like today** (126 written answers)
- Median **5,300 characters** (about 900 words), 7 headings; the longest are cut at the log's 8,000-character limit.
- Median **99 seconds** to finish, 90th percentile 154 s (mostly gpt-5, before the 2026-12-12 switch to gpt-6.2).
- Banker table included in 116, documents section in 100.
- Confidence shown: high 30, medium 38, low 25, none 34. States: Partially verified 58, More information 24,
  Verified 26, Knowledge-base gap 10, Source conflict 8.
- Ratings: **none**. In six weeks the whole chat got 4 ratings (2 up, 2 down), none with a reason.

**What happens after a case answer** (170)
- **No further question: 93 (55%).** The partner either got what they needed or left; we can't tell which.
- **A new case: 33.** 26 of those are in the same conversation, so most are the same customer re-entered with
  changed or extra details, i.e. a correction.
- **A question about the answer: 30.** Median 6–7 words, all in English, asked a median 2.5 minutes later.

What those 30 questions ask for (one question can count twice):

| Asked for | Count | After a result card | After a written answer |
|---|---|---|---|
| **RM name / contact number** | 14 | 10 | 4 |
| **Other / more lenders** ("suggest bank") | 7 | 6 | 1 |
| **Why** (this lender, this amount) | 7 | | |
| Other | 4 | | |
| Eligible amount | 2 | | |
| Rate, policy, process, correction, calculation | 1 each | | |

Words used by 3+ different users in these questions: *name, bank, number, contact, provide, suggest, why, loan*.

**What this tells us**
1. **Partners want a person to call.** RM contact is the first follow-up by a clear margin. 10 of the 14 come right
   after the "Find suitable banks" card, which shows one lender and (since 2026-12-01) its RMs. Five of those 10 are
   after that box went live, so one lender's RMs is not enough.
2. **Partners want options.** "Other lenders" comes after the card (6 of 7), which leads with one top lender.
3. **The written answer already holds the RMs**, and partners rarely ask for them after it (1 of 116 answers with a
   banker table). But it takes about 100 seconds and 900 words to get there. On a phone, the table is the 10th part.
4. **"Why"** is the third ask: partners want the reason for a lender or an amount in one line, not a section.
5. **Corrections are common** (26 re-entered cases): the case summary should be easy to fix without retyping.

## 2. What a partner expects, in order

1. **Can it be done, and how much?** The eligible amount against the amount asked.
2. **Which 2–3 lenders, and whom to call?** One RM per lender, tap to call, UM code beside it.
3. **What could block it?** The one condition to clear first.
4. **What to collect?** The document list for this customer.
5. Then, only if wanted: the reasoning, the tables, the full report.

Today's answer gives all five, but in the order 1, (profile), (tables), 2-reasoning, 3, questions, next step, 4,
then the RM table. The plan keeps the content and changes the order, the speed and who writes which part.

## 3. The plan

### Stage 1. Decision card, built by the app (biggest visible change)
A box at the top of every case answer, sent **before** the AI text starts, so it appears in about 2 seconds.
Everything in it already exists in the app before the model is called (`profile.py` builds HEADLINE, the eligibility
result, FIT LENDERS, CASE CHECKS and the BANKERS TABLE). Example only, names and numbers made up:

```
 Eligible: about ₹38–42 lakh   (asked ₹45 lakh: about ₹3–7 lakh short)
 Start with
   1. HDFC Bank       Ramesh K.  📞 98xxxxxx01   UM-1234
   2. Aavas Financiers Sunita P. 📞 98xxxxxx02   UM-5678
   3. L&T Finance     (no RM for Pune in the lists)
 Clear first: property has no OC
 Documents: 7 items ▸        Missing: CIBIL score ▸
 [More lenders]  [Why these?]  [Edit case]  [WhatsApp summary]
```
- The same card goes on the "Find suitable banks" result: **three** lenders with one RM each, not one lender.
- A lender without an RM in that city says so; nothing is invented.
- Customers (User accounts) never see RM numbers, UM codes or payout (as today).

### Stage 2. Shorter, faster written answer
- **The app draws the tables; the model writes only the words.** Customer profile, eligibility calculation and
  banker table are rendered by code (they must be copied "exactly" today, which costs output tokens, time and the
  risk of a miscopied row). The model writes the opening, lenders to approach, what could hold it up, questions and
  next step.
- Expected effect: roughly half the output, so roughly half the time. Tables fold under the card by default; the
  New Chat PDF (already built) remains the full report.
- **One-tap follow-ups answered by the app, without a model call:** "More lenders" (next 3 from the ranking with
  RMs), "RM numbers" (the banker table for all suggested lenders), "Documents" (the list), "Edit case" (opens the
  case summary with fields filled, so a correction is not retyped). "Why these?" goes to the model with a
  one-paragraph limit.

### Stage 3. Share-ready versions (no model call)
- **Copy for customer:** the answer without RM numbers, UM codes, payout, "Also check" or internal notes, in plain
  words.
- **WhatsApp summary:** five lines built from the card (amount, 2–3 lenders, the one thing to clear, documents,
  next step), ready to paste.

### Stage 4. Accuracy of what the card and answer say
Already designed in ACCURACY_PROMPT.md; listed here because partners act on these figures:
- Stage 3 there: a rate or LTV may only be quoted for the lender whose document states it (40% of first drafts were
  rewritten, mostly for unsupported figures).
- Stage 4 there: a made-up or misspelt lender gets "not in our knowledge base".
- `RAG_KEYWORD_RESERVED=3` (accepted earlier, retrieval 90% → 91%, no case worse).

### Stage 5. Measure partners, not staff
- Answer quality numbers (Admin > Answer quality) split by account type, staff excluded by default.
- One tap under each case answer: **Useful / Missing lender / No RM / Wrong figure / Too long**. A thumbs button
  alone got 4 uses in six weeks; a reason is one tap, not a text box.
- This analysis becomes a monthly report script (`scripts/partner_followups.py`): follow-up asks by type, taps on
  the card buttons, corrections, time to first useful answer.

### Stage 6. Partner case test set (free to run)
30–40 typical cases (salaried home loan, LAP self-employed, balance transfer, business loan, car, education) with
the expected amount range, lenders and documents. The card is built by code, so this set runs **without any AI
model** and can guard every change. Checking the written part with a model needs the owner's OK each time.

### Stage 7 (later). Partner preferences
Home city, preferred lenders to list first, and Short / Full answers.

## 4. Decisions for the owner

| # | Decision | Recommendation |
|---|---|---|
| P1 | Build the decision card (Stage 1) for written case answers **and** the "Find suitable banks" card? | Yes, both: 10 of 14 RM asks came after the result card |
| P2 | Let the app draw the profile, eligibility and banker tables, and the model write only the words (Stage 2)? | Yes: faster, shorter, no miscopied rows |
| P3 | Fold the tables under the card by default on phones and desktop? | Yes on phones, open on desktop |
| P4 | Answer "More lenders", "RM numbers", "Documents" and "Edit case" by the app with no model call? | Yes |
| P5 | Customer copy and WhatsApp summary leave out RM numbers, UM codes and payout? | Yes |
| P6 | Roll out behind a switch `PARTNER_CARD` = off / admins / on, admins for a week first? | Yes, admins first |
| P7 | Exclude staff from answer-quality numbers by default? | Yes (87% of today's case answers are staff tests) |
| P8 | Ask 3–5 active partners to use it for two weeks and tap the reason buttons? | Yes: 14 partner case answers in six weeks is too few to tune on |
| P9 | Customers (User accounts): keep today's answer, or a separate borrower-style answer later? | Later, as its own plan |

**Before any of this: top up the OpenAI account.** Production answers currently fall back to Groq.

## 5. Order of work

1. Owner takes P1–P9 (and tops up OpenAI).
2. Stage 1 card + Stage 6 test set together (the test set checks the card).
3. Stage 2, then Stage 3.
4. Stage 5 measurement ships with Stage 1, so the trial in P8 is measured from day one.
5. Stage 4 follows ACCURACY_PROMPT.md's own order.
6. Each stage: unit tests, browser check at phone and desktop width, commit after the owner's OK; deploy only on
   the owner's word.

## 6. Progress

**2026-12-14: decisions P1–P9 accepted as recommended. Stage 1 and Stage 6 built (not committed, not deployed).**

Stage 1, decision card (`PARTNER_CARD` = off / admins / on, default off):
- `app/rag/decision_card.py` builds the card from the app's own calculation and banker ranking. In New Chat it is
  sent as a `decision` stream event before the first word of the answer; the model is told the card's lenders and
  opens with the same ones. UM codes take about 3 s each to look up, so they are fetched while the answer is written
  and a second `decision` event adds them.
- The "Find suitable banks" result gets the same card at the top (from the result's figures and RM block); the full
  RM box folds under it.
- Partners and staff only, checked against the signed-in account. Customers, bankers and partners awaiting
  approval never get it. UM codes only for accounts allowed partner documents.
- Frontend: `DecisionCard.jsx` + `decision-card.css`; the card is saved with the chat message.
- Tests: `tests/test_decision_card.py` (45).

Stage 6, partner case test set:
- `evals/partner_cases.yaml`: 33 cases (salaried and self-employed home loans, LAP, balance transfers, business,
  personal, professional, car, CV, education, school, hospital, agricultural land, missing basics).
- `scripts/partner_cases_check.py` (add `--bankers` for the local RM lists) and `tests/test_partner_cases.py`. All 33
  pass, also with the local RM lists. One eligible amount was checked by hand: 1.2 L income, 15k EMI, 55% FOIR,
  8.75%, 25 years gives ₹62.03 lakh, the same as the app.
- Found and fixed while building it: when existing EMIs use the whole EMI limit, the card said "income not given";
  it now shows the app's own range and says the EMIs use the limit.

Not yet known: how soon the card appears in production. It is sent after the banker search and the knowledge-base
search, before the model; Stage 5 will measure it.

Release: PARTNER_CARD=admins on the server for a week (P6), then on.

**2026-12-14 later (not committed):**
- From a real case (commercial vehicle, no ITR, only Udyam): the card now puts a missing ITR / cash salary / no
  income proof first in "Clear first", marks the eligible amount as based on unverified income, and a message that
  describes only a business is read as self-employed. Case `cv-no-itr-udyam-only` added (34 cases).
- General User case answers (`CUSTOMER_CASE_ANSWERS` = off / on, default off; the owner's request, replacing P9's
  "later"): a customer account's case answer gets the same lenders, eligibility and layout as a partner's. The
  banker search runs (`bankers.find_for_case`) and every RM name, number, email, branch and note is removed before
  anything reaches the answer or the model (`without_contacts`); no RM-list passage is sent, no UM code is looked up.
  The table is "### Lenders for this case" (lender | Through the 9paisa team), the model gets GENERAL_USER_RULES
  (no "ask the RM", the 9paisa team takes the case to the lenders, a closing "To apply, contact the 9paisa team"
  line), and the card shows the 9paisa numbers for the loan type, customer care and Help & Support (Admin >
  customer contact numbers). A customer's direct RM question is still refused as before.
  Tests: `tests/test_general_user_case.py` (15).
