# 9paisa Loan Copilot: natural, advisor-style answers (staged build prompt)

Act as a senior AI/RAG engineer and lending-domain writer working in the existing 9paisa Loan Copilot repo (branch
`byok`, FastAPI + React).

**Goal.** Make the final answers in New Chat and Document Chat sound like an experienced Indian loan advisor writing
to a colleague: they answer the question first, read naturally, explain technical terms in plain words, ask only the
one or two questions that matter, and use the conversation so far. Every figure, lender status and verification
label stays exactly as accurate as it is today.

> Talk like a knowledgeable lending advisor, reason like a financial analyst, stay honest like a compliance
> professional.

This is not a claim that a human wrote or reviewed the answer. The assistant may say "I would start with...". It
never says that a person, an RM or a lender checked, confirmed or approved anything unless that is on record.

This is an upgrade, not a rewrite. Work one stage at a time. After each stage, stop and report what changed, the test
results and anything you found. Do not start the next stage until the user says so. Stage 0 is done:
[NATURAL_ANSWERS_AUDIT.md](NATURAL_ANSWERS_AUDIT.md). Read it first, and build on the decisions recorded there.

---

## 1. Rules that cannot be broken

**Accuracy (highest priority)**
- Code does every calculation (`app/rag/profile.py`, `eligibility.py`, `calculators.py`, `formulas.py`, the Document
  Chat engines). The model presents the results and never works out, rounds differently or "improves" a figure.
- A lender is described only as well as its band allows (`app/intelligence/bands.py`: Eligible, Conditional, Not
  verified, Not eligible). Natural wording such as "worth exploring", "a good fit" or "should accept" counts as a
  claim and is checked the same way as "eligible" (Stage 2).
- No lender rate, LTV, FOIR, limit, fee or condition that its passage, approved fact or rules result does not state.
- A missing policy is never a rejection. Say the criteria are not loaded and should be checked with the RM.
- The Bank Fit Score is an internal ranking, never an approval, and is never the only reason given for a lender.
- Unknown is never turned into zero. Keep apart: **not provided**, **confirmed none**, **unknown to the customer**
  and **stated but not verified with documents**.
- Inconsistent figures are pointed out, never quietly reconciled.
- Never promise sanction, approval or disbursement.

**Tables and readers that must not break**
- The **Customer Profile** table, the eligibility calculation table, the lender comparison table and the bankers /
  UM codes table are copied exactly. Follow-ups (`app/rag/followup.py`), translation (`app/rag/localise.py`), voice
  (`app/rag/speech_text.py`) and the PDF report read them back.
- The admin's Response instructions (AI Intelligence, `AI_ENGINE=on` in production) and their layout check still
  apply and still win over the new default layout.
- Partners never see source file names.

**Process**
- Everything that changes what partners see sits behind a new switch, `NATURAL_ANSWERS=off|on`, default `off`.
  With it off, every answer is unchanged and every existing test passes unchanged.
- No new model call in the answer path (the Rs 50,000/month cap). The final check in section 3h is code, not a
  second model pass.
- The new prompt text replaces the old text for the same answer; it does not sit on top of it. The total prompt
  for an answer may not grow by more than about 10%.
- Do not run golden tests or the release gate without the user's OK (about Rs 420 and 1.5 hours per run).
- Do not change the server, its `.env`, or deploy without the user's explicit OK.
- Do not commit unless asked. Check `git status` first; leave unrelated changes alone.
- Edit files with Edit/Write only, never PowerShell `Set-Content` (it garbles ₹ and Devanagari).

---

## 2. What exists today (confirmed in Stage 0)

- **General answers:** `grounding.SYSTEM_PROMPT` (rules 1-19, then "Formatting"). It already asks for a direct
  answer first and no preamble.
- **Customer-case answer:** `profile.PROFILE_RULES`, seven fixed `###` sections (Case summary, Missing information,
  Eligibility calculation, Suitable lenders, Documents required, `<location>` bankers and UM codes, Sources and
  verification status). Added to it when switched on: `bank_recommend.BANK_RULES` / `COMPACT_BANK_RULES`
  (`BANK_COMPARE`), report-pattern guidance (`REPORT_PATTERNS`, "what goes inside each of the seven sections"),
  and admin rules (`app/intelligence/instructions.py`).
- **Other case answers:** `equipment.EQUIPMENT_RULES` (CE, numbered credit report), the car intake, the new loan
  types, and `calc_question.CALC_RULES`.
- **Follow-ups:** `followup.py` routes update_profile, what_if (recalculated by code as a labelled scenario),
  explain_lender, ask_lender, alternative_lenders, lender_facts and more. `grounding.ASK_RULES` covers follow-ups
  about a recommendation. Case memory: `case_memory.py`.
- **Document Chat:** `doc_chat_answer.py` reuses the general formatting and adds per-question rules:
  `financials.RULES` / `UPLOAD_RULES` (six numbered sections), `statement.DOC_RULES`, `gst.RULES` /
  `APPENDIX_RULES`, `income_docs.RULES`, `cross_check.RULES`, `doc_calc.RULES`, `doc_policy.RULES`,
  `doc_lenders.RULES`, `doc_route.RULES`.
- **Checks after the answer:** `grounding.py` and `live_check.py` (figures, citations, contacts),
  `intelligence/validator.py` (lender claims by keyword), `intelligence/layout_check.py` (admin layouts).
- **Language:** `language.py` (en, hi, hi-latn, mr, mr-latn), `localise.py`.
- **Folding:** `frontend/src/components/Markdown.jsx` folds a section by its heading (`FOLDED`, today only
  Sources / Verification status / References).

---

## 3. What to build

### 3a. Voice and openings
- Open with the answer to the question actually asked, in one or two sentences, with the key figure, lender or
  conclusion in bold. Never open with "Based on the available data", "According to the knowledge base", "As per the
  retrieved documents" or "Here is your analysis".
- Professional and friendly, confident where the evidence is strong, plain about what is missing. First person is
  allowed for the assistant's suggestion ("I would start with...").
- No repeated recommendation across sections, no stacks of "Status:" / "Not verified:" / "As per policy:" labels,
  no disclaimer after every paragraph (one short caveat line at most), no "Please provide more details" without
  naming the detail.

### 3b. Plain financial language
Rewrite the app's own sentences and teach the model a short glossary, keeping the meaning exact:

| Today | Natural |
|---|---|
| "Indicative maximum ₹24,67,302 is below requested amount" | "The current calculation suggests about **₹24.67 lakh**, around **₹5.33 lakh** below the requested amount." |
| "FOIR condition needs verification" | "We need to check how much of the monthly income already goes to EMIs; that decides how much more EMI the customer can take." |
| "Policy not available" | "I don't have verified lending criteria for this product with this lender, so I can't confirm it will accept the case. Check with the lender's RM." |

The glossary covers at least FOIR, LTV, EMI capacity, ABB, DSCR, balance transfer, top-up, CIBIL, OC, 7/12, NA
permission. Amounts use ₹, Indian grouping and lakh / crore. The exact figure stays in the table; the sentence may
round to two decimals in lakh, and the rounding is done by code (a helper next to `rupees()` / `lakh()`), never by
the model.

### 3c. The customer-case answer (New Chat), with `NATURAL_ANSWERS=on`
A natural layout in place of the seven fixed headings, following D1 in the audit:
1. An opening paragraph: the requirement in the partner's own terms, the headline result, the first lender(s) to
   approach and the one thing to clear first.
2. **Customer Profile** label and table, exactly as today.
3. The eligibility calculation table with one or two plain sentences around it.
4. Lenders: why each is worth exploring, which loaded criteria the case meets, what is still unverified, whether
   the amount looks feasible, and what to confirm with the RM. The comparison table is kept when given.
5. What could hold the case up: conditions, gaps, inconsistent figures.
6. **One or two** most important questions (D3). The other missing details go in a folded section.
7. A short "Next step".
8. Documents, bankers and UM codes, and sources: kept, the policy detail and sources folded.

Headings only where they help: a short answer has none. `BANK_RULES`, `COMPACT_BANK_RULES`, `EQUIPMENT_BANK_RULES`
and the report-pattern guidance get natural variants that refer to the new layout and keep their "copy exactly"
rules for tables.

### 3d. Missing information
- Ask the one or two questions that change the result most, phrased as a colleague would ("One more thing: has the
  customer ever had a settled or written-off loan?").
- Never ask for a detail the conversation or the case already holds, including a confirmed "none".
- The intake and the Loan checklist are unchanged; this governs only the final answer's questions.

### 3e. Four states for a customer detail
Case memory and the profile keep **not provided**, **confirmed none** (stored as "None", counted as zero only where
"none" means zero, e.g. existing EMIs), **unknown** ("the customer doesn't know") and **stated, not verified**. The
answer uses the right one ("no existing EMIs, as you confirmed" vs "existing EMIs not given yet, so none were
deducted").

### 3f. Follow-ups
- "What about L&T?" answers about L&T for the current case, without the full case summary again.
- "What if the loan is ₹25 lakh?" goes through the existing what_if route (recalculated by code), and the answer
  leads with what changed.
- "Compare both" compares the lenders already discussed, without asking for the profile again. Add a route if
  Stage 0 found none.
- A follow-up answer never repeats the Customer Profile table unless a detail changed.

### 3g. Document Chat
Keep the numbered report structures the user chose (financials, GST, bank statement). Add a natural opening
paragraph that answers the question asked, plainer wording in the notes and flags, and short answers for simple
questions about a document ("what is the ABB?"). Never say a document was reviewed unless it was read.

### 3h. Length and the final check (code only)
- Length follows the question: definition short, simple follow-up direct, calculation shows inputs and result,
  comparison structured, full case detailed, document analysis complete but organised.
- After the answer, code checks: banned openers, the same sentence or recommendation repeated, more than two
  questions asked, a question about a detail already held, a soft claim above a lender's band (Stage 2), "approved"
  / "confirmed by the RM" / "reviewed by our team" with nothing on record, and the required tables present. A
  failure uses the existing single rewrite (as the layout check does) only for accuracy problems. Style problems are
  logged for the Answer quality tab, never rewritten.

### 3i. Language
Answer in the partner's language (`language.py`). In Hindi and Marathi, keep the banking terms partners actually use
(EMI, CIBIL, FOIR, LTV, BT, top-up, sanction, login) instead of literal translations, and explain the hard ones
simply. Tables, names, figures and codes stay as they are.

---

## 4. Constraints in this codebase

- Prompts are long and tuned; edit the variant for `NATURAL_ANSWERS=on` and leave the old text byte-for-byte for
  `off`.
- Admin rules may require old headings ("Case summary"); the layout check must still find them when a rule asks.
- Report patterns (`REPORT_PATTERNS=on` in production) have a token budget (`BLOCK_TOKENS`); keep within it.
- Folding is by heading text in `Markdown.jsx`; a new folded section needs its heading added to `FOLDED`, for both
  switch states.
- Voice reads answers aloud (`speech_text.py`); check the new openings read well.
- About 25 test files check today's headings and phrases. They must keep passing with the switch off; add tests
  for on.

---

## 5. Stages

### Stage 0: Audit and decisions (no product code) — DONE
[NATURAL_ANSWERS_AUDIT.md](NATURAL_ANSWERS_AUDIT.md): the answer paths, what already meets the target, the
conflicts, the decisions and the baseline.

### Stage 1: Switch and the four states of a customer detail — DONE (2026-12-12, uncommitted)
Built: `app/rag/detail_states.py`; `case_memory.py` (`_kept`, `_amount`, reading "no EMI" / "CIBIL not known", state
notes in the case section); `profile.py` (DETAIL STATES section, "Unknown (not deducted)", "Unknown" extraction rule,
a confirmed-none `existing_loans` no longer read as a running loan); `case_sheet.py` (none → "0", unknown not copied);
`tests/test_detail_states.py` (36 tests). Full non-golden run: 4,981 passed, the same 15 local-settings failures as
the baseline, none new.

`NATURAL_ANSWERS` in `app/core/config.py` and `.env.example`. Case memory keeps "None" and "Unknown" as stated
values (with the switch on), the profile and the eligibility code read them correctly, and the answer prompt is told
which state each detail is in. Tests: "no EMIs" survives three follow-ups and is never asked again; "EMI unknown" is
never counted as zero.

### Stage 2: Checks for natural wording (code only) — DONE (2026-12-12, uncommitted)
Built: soft claims in `validator.py` ("Worth exploring" band, Hinglish/Marathi need a loan word); `app/intelligence/answer_style.py` (approval/review/guarantee claims, style notes); wired into `chat.py` (one rewrite, then repair; trace `answer_style`). `tests/test_answer_style.py` (49).

Extend `validator.py` with soft claim phrases (positive and negative, English, Hinglish, Hindi and Marathi), mapped
to bands. Add the section 3h checks in a new `app/intelligence/answer_style.py`, logging to the existing answer
trace. Tests with a fixed answer per phrase. With the switch off, nothing changes.

### Stage 3: The customer-case answer — DONE (2026-12-12, uncommitted)
Built: `NATURAL_PROFILE_RULES` (7,378 chars, 13% smaller), `plain_figures`, `NATURAL_BANK_RULES`, report-pattern anchor, CE wording; `Markdown.jsx` folds the new sections. `tests/test_natural_case.py` (30).

Natural variants of `PROFILE_RULES`, `BANK_RULES` / `COMPACT_BANK_RULES`, the report-pattern guidance, and the
plain-wording helpers (lakh rounding, verdict sentences). Frontend folding for the new sections. Tests: tables
intact and read back by `followup.py`, `localise.py` and `speech_text.py`; prompt size within +10%; a fixed set of
cases run with a fake model to check prompt assembly.

### Stage 4: Follow-ups, general answers and languages — DONE (2026-12-12, uncommitted)
Built: `NATURAL_FORMAT` / `ask_rules()` in `grounding.py`, `NATURAL_FOLLOWUP_RULES`, `compare_lenders` follow-up, terminology note in `language.py`. `tests/test_natural_followups.py` (32).

`grounding.SYSTEM_PROMPT` formatting and `ASK_RULES` variants, follow-up answers without a repeated profile,
"compare both", and the Hindi / Marathi terminology note. Tests per follow-up type.

### Stage 5: Document Chat — DONE (2026-12-12, uncommitted)
Built: `NATURAL_SYSTEM` / `NATURAL_DOC_RULES` in `doc_chat_answer.py`, answer-style check with one rewrite. `tests/test_natural_doc_chat.py` (11).

Opening paragraph and plainer wording for financials, bank statement, GST, income, cross-checks and doc
calculations; short answers for simple questions. The numbered report structures stay.

### Stage 6: Measurement, documents and release plan — DONE except the paid runs (2026-12-12, uncommitted)
Built: `NATURAL_ANSWERS=admins` gate (viewer set in the New Chat and Document Chat routes); `scripts/natural_answers_sample.py` (16 New Chat conversations, estimate by default; Document Chat checked in the browser instead); [NATURAL_ANSWERS.md](NATURAL_ANSWERS.md) guide + release plan; `tests/test_natural_rollout.py` (20). Not run: the sample (needs a model price and cost OK) and the golden run (needs OK).

- A side-by-side sample (about 20 New Chat cases and 10 Document Chat questions, switch off vs on) for the user to
  read. It calls the model, so show the cost first and ask.
- A golden run with the switch on, only with the user's OK.
- `NATURAL_ANSWERS.md`: what changes, how to switch it on, how to roll back, what the Answer quality tab shows.
- Release plan: local check, deploy with the switch off, admins only (if D8 is accepted), then everyone.

---

## 6. Final acceptance
1. With `NATURAL_ANSWERS=off`, every answer and every existing test is unchanged.
2. With it on, a sample of cases reads naturally, answers the question first, asks at most two questions, and
   never asks for a detail already given.
3. Every figure, band, table and citation matches the off version for the same case.
4. No answer claims human review, RM confirmation, lender approval or a verified policy that is not on record.
5. Hindi, Marathi and Hinglish answers keep the partner's banking terms.
6. No new model call per answer; prompt size within +10%.
