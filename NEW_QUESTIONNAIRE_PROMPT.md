# 9paisa Loan Copilot: replace the New Chat questionnaire with the category-wise questionnaire (staged build prompt)

Act as a principal SaaS architect, senior full-stack developer, AI/RAG engineer and Indian retail, MSME and project
credit expert. You are working in the existing 9paisa Loan Copilot repo (FastAPI + React, branch `byok`).

**Source.** `data/new quationary in new chat section.pdf` (32 pages, 2026-11-25). Its text is reproduced in full in
section 9, because `data/` is git-ignored. The PDF has two parts:
- page 1: the 21 **checking points** that every loan category must answer;
- pages 2-32: a **questionnaire per loan category**. Some categories have sections or branches: Home Loan A-D; LAP
  A-E; Car A-D; Commercial Vehicle and Construction Equipment, each as common questions + type + loan type;
  Education A-C. Most sections have 10-15 questions.

**Goal.** In New Chat, the new category-wise questionnaire **replaces** the current loan enquiry questionnaire, its
question-selection logic and the checkpoint-ordered question flow. Do not add it alongside them. A channel partner
then collects the right information before the app runs:
- the eligibility assessment;
- lender policy matching;
- the financial calculations;
- the CIBIL and credit assessment;
- FOIR and EMI;
- LTV and the property;
- the lender recommendation;
- document verification;
- the placement strategy.

This is an upgrade of the existing application, not a rewrite. Work one stage at a time. After each stage, stop and
report what changed, the test results and anything you found. Do not start the next stage until the user says so.

---

## 1. Rules that cannot be broken

**Accuracy**
- The rules engine decides; the model explains. Lender results come from code comparing the case with loaded lender
  rules. A rule not loaded is "Unverified / lender rule not loaded", never a match from general knowledge.
- Figures (FOIR, EMI, LTV, DSCR, drawing power, eligibility, funding gap) come from the formula code, never from the
  model. Illustrative defaults are labelled "illustrative, not a lender rule".
- Unknown stays unknown. An answer not given is never assumed: no EMIs given is not zero, and no valuation is not
  the purchase price. "Do Not Know" is stored as its own value and is never a pass or a number.
- A promoter or margin shortfall is a funding gap, never a higher loan. LTV is never applied to an unsecured loan.
- Red flags are market norms (`app/rag/case_flags.py`), never lender rules.

**Process**
- Do not run golden tests, golden seeds or the release gate without the user's explicit OK. A full run costs about
  Rs 420 and takes about 1.5 hours.
- Do not deploy, change a server `.env`, or touch production data without the user's explicit OK.
- Do not commit unless asked. Check `git status` first and leave unrelated changes alone.
- Add no new model call to the answer path without asking first (Rs 50,000/month cap; per-user token allowance).
  The questionnaire, its branching and its checks must cost no tokens.
- Release behind a switch: `NEW_QUESTIONNAIRE=off|on`, default `off`. With it off, New Chat is exactly as today.
  "Replace" means the partner never sees both at once: with it on, the old question sets, their selection code and
  the checkpoint-ordered flow are not used. The old code is deleted in the last stage, after the owner has run
  production with the switch on. It is not kept alongside for good.

**Decisions the user already made: do not reopen or undo these**
- Every intake question is mandatory: no skips, unusual answers are confirmed, red flags are raised (2026-11-04).
- Screen status names: Policy Match, Conditional Match, Not Suitable, Unverified (`app/rag/state.py`, stored values
  unchanged).
- Customer-case answers keep the approved 7-section layout with the "UM codes" heading (`app/rag/profile.py`).
  Construction Equipment keeps its own 8-section credit report (`app/rag/equipment.py`). Only its intake changes.
- The case sheet stays separate from loan-case memory (`app/rag/case_sheet.py` keeps them in step).
- A conflicting typed value replaces the old one and the answer says so; the old value stays in the case history.
- Lender facts are approved only by admins. Sources and file names are shown to admins only.
- Personal and commercial names (customer, co-applicants, employer, owners, sellers, builders, tenants, suppliers,
  lenders of existing loans, institutions, contractors) are in `PERSONAL_KEYS` / `NAME_KEYS` and never reach a model
  or a web query.
- Document Chat stays separate.
- The four business loans built under `NEW_LOAN_TYPES` (`app/rag/business_intake.py`: Project Finance, Machinery
  Loan, Medical Equipment Loan, MSME Loan) already follow PDF pages 29-32 word for word. They are carried into the
  new structure unchanged, not rebuilt.

---

## 2. What exists today: every place the old questionnaire is used

Stage 0 confirms this list with a code search and adds anything missing.

**Question definitions and selection**

| File | What it holds today |
|---|---|
| `app/rag/question_spec.py` | `Q`, `Qs`, `YND`: the question model |
| `app/rag/questionnaire.py` | `LOAN_TYPES`, `CASE_LOAN_TYPES`, `COMMON` (12 questions), `SALARIED_BLOCK`, `SELF_BLOCK`, loan modules `HL`, `HL_BT`, `HL_PLOT`, `LAP`, `WC`, `BL`, `PL`, `PROF`, `MACH`, `CV`, `CE`, `EDU`, `LRD`, `CIP`, `CF`, `BT_STANDALONE`, `OTHER_KIND`, `ALL_QUESTIONS`; selection: `applicable`, `_applicable_today`, `next_question` (critical keys first), `critical_keys`, `missing_critical`, `enough_info`, `intake_complete`, `MIN_COMMON`, `MIN_BY_LOAN`; checks: `kind_of`, `validate`, `_check`, `AMOUNT_RANGE`, `match_option`; `PERSONAL_KEYS`, `NAME_KEYS`, `CHECKLIST_KEYS`, `llm_safe_case`, `question_payload`, `progress`, `field_catalogue`, `prune_case`, `apply_answer` |
| `app/rag/checklist_flow.py` | with `LOAN_CHECKLIST=on`: reorders the questions into the 21 checkpoints ("6 of 21 · CIBIL criteria"), drops some and adds checkpoint questions. **Replaced**: the new flow is category order, and the checkpoints become an assessment map (section 3). |
| `app/rag/car_intake.py` | Car Loan intake in flowchart order (new / used / refinance), from the earlier car flowchart PDFs. **Replaced** by PDF Car A-D. |
| `app/rag/business_intake.py` | the four business intakes (`NEW_LOAN_TYPES`). **Kept**, moved under the new registry. |
| `app/rag/equipment.py` | the CE credit report (kept). Its readers of CE answer keys must follow the new keys. |

**Readers of the answers (each must keep working on the new keys)**
- `app/rag/rules.py`, `app/rag/eligibility.py`, `app/rag/lender_eligibility.py`, `app/rag/calc_masters.py`,
  `app/rag/products.py`, `app/rag/business_figures.py`: lender rules and figures.
- `app/rag/checklist.py`: the checkpoint results, the Checklist tab and coverage. Each `Checkpoint` names the customer
  keys it reads.
- `app/rag/case_flags.py`: red flags.
- `app/rag/profile.py`, `app/rag/workflow.py`, `app/rag/chat.py`, `app/rag/official_answer.py`: the 7-section answer,
  routing and "what is missing".
- `app/rag/report_patterns.py`, `app/services/report_blueprints.py`: report blueprints, keyed by loan family.
- `app/rag/intake.py`: the free-text intake (`field_catalogue`), and `app/rag/case_memory.py`: typed details.
- `app/rag/case_sheet.py`, `app/services/loan_cases.py`: the case sheet, saved cases and copying between them.
- `app/rag/bankers.py`, `app/services/banker_directory.py`, `app/rag/entities.py`, `app/rag/retrieval.py`: loan
  type names for RM lists and knowledge-base search.
- `app/services/doc_checklist.py`: documents per loan type.
- `app/services/answer_log.py`, `app/services/support.py` (case preview), `app/intelligence/rule_store.py`,
  `app/services/fact_programs.py`, `app/api/kb_admin.py`: loan type lists and case fields.
- `app/api/routes.py`: `/api/questionnaire/next`, `/api/questionnaire/answer`, `/api/case/save`, `/api/case/{id}`,
  `/api/recommend`, `/api/recommend/stream`, `/api/checklist`, the conversation case routes.

**Frontend**
- `frontend/src/components/ChatView.jsx`: chips, question bubbles, the "n of 15" heading, tick-several.
- `CaseSheet.jsx`, `ChecklistPanel.jsx`, `ResultView.jsx`.
- `frontend/src/useConversation.js`, `frontend/src/api.js`.
- `frontend/src/format.js` (`LOAN_TYPES` for admin filters).
- Admin screens that filter by loan type: `AdminPage`, `AIPlayground`, `AnswerQuality`, `RagQuality`, `DataQuality`,
  `ReportPatterns`.

**Tests**
Every test that walks the questionnaire or names its keys. Among them:
- `tests/test_questionnaire.py`, `test_checklist_flow.py` (`COMBOS` over every loan type), `test_checklist*.py`;
- `test_car_*`, `test_business_*`, `test_workflow_routing.py`;
- `tests/system/*`, `tests/e2e/*`;
- the golden cases (`evals/`). Their reference answers are not rewritten without the user's OK.

---

## 3. What to build

### 3a. One category registry

A single registry describes every category. It replaces the module lists, `_applicable_today`, the critical-keys
ordering in `next_question`, `car_intake`'s flow and `checklist_flow`'s reordering. For each category it gives:
- the loan type key and screen name;
- the PDF's sections in order: common questions, then "choose the type", then "choose the loan type";
- the branch question that picks each section: Home Loan purchase type, LAP facility and BT, Car request,
  Commercial Vehicle body type and request, Construction Equipment machine type and request, Education path,
  Working Capital facility;
- each question's PDF number and a short heading, shown as "Section · 5 of 15 · Project cost", as the business
  intakes do today.

Selection is one generic function: the category's sections in PDF order, with each branch's questions asked only
when the branch applies. There are no hidden "critical first" reorderings.

### 3b. The questions

Every PDF question is asked, in PDF order. Many ask several things at once.
- A question that feeds a formula, a rule, a checkpoint or a red flag is split into one answer per figure or
  choice, each with its own key, type and validation.
- A part that is description only stays one text answer.
- A fixed list of amounts is one amount-list answer ("previous year / latest year").
- Document-availability questions are tick-several chips (available / not available per document). They feed
  "Missing information" and the documents list.

Stage 0 writes this split for the user to approve. Keep these rules:
- **Existing keys keep their meaning.** Where a PDF question asks what an existing key holds (`loan_amount`, `age`,
  `pin`, `office_pin`, `biz_pin`, `prop_pin`, `cibil`, `existing_emi`, `net_salary`, `salary_mode`,
  `current_job_years`, `business_years`, `constitution`, `turnover`, `net_profit`, `itr_income`, `abb`,
  `enquiries_6m`, `overdue_6m`, `bounces_6m`, `tenure_months`, `market_value`, `agreement_value`, `legal_cat`,
  `bt_*` ...), use that key. The rules engine, figures, case memory, the case sheet and saved chats then keep
  working.
- **A key whose meaning changes gets a new name.** Example: the PDF asks enquiries "in the past month", while
  checkpoint 6 and the lender rules use 6 months and 3 months. That needs a new `enquiries_1m`. It is never stored
  in `enquiries_6m`.
- **Profile.** `profile` is asked only where the category does not fix it. It is fixed for Personal Loan (Salaried),
  Business Loan A (Self-Employed Business), Business Loan B and Professional OD / Equipment (Self-Employed
  Professional), and the four business loans as today.
- **Several applicants.** Home Loan, LAP and Education ask "who will apply, each applicant's age, whose income".
  Stage 0 proposes how co-applicants are captured (count + per-applicant age, income and CIBIL) within the current
  case model.
- **"Do Not Know"** is offered only where a partner may really not know on the spot: enquiries, DPD, valuations,
  remaining life, credit report details, approvals. It is never offered for the loan amount, income, cost or own
  contribution. CIBIL keeps "Not Checked".
- **Unusual answers are confirmed**, as today: amount far from the cost or income, monthly typed as yearly, own
  contribution under the usual share, lease or permit ending before the loan, a vehicle or machine older than its
  remaining life, CC/OD use over 90%, receivables over 90 days. `AMOUNT_RANGE` and the "needed to match lenders" set
  are defined per category.
- **Common customer details.** Today every case asks the name, mobile, current PIN, age, CIBIL, overdue,
  settled/written-off, existing EMI and urgency. Most PDF categories do not ask the name, mobile, settled/written-off
  or urgency. Stage 0 asks the user whether those stay.

### 3c. The 21 checking points become the assessment map

PDF page 1 lists what every category must answer: profile, age, vintage, ownership proof, CIBIL criteria, loan
type, PIN, EMI/FOIR, LTV, property type, rate, salary mode, assessment program, TL/CC/OD, tenure, insurance, PL BT,
PL company category, PL salary, constitution, professional degree and receipts. Its numbering differs from the
app's 21 checkpoints in `app/rag/checklist.py`.

The checkpoints stop driving the question order. Instead:
- each category's questions are mapped to the checkpoints they answer;
- a test proves that every checkpoint that applies to a category is answered by at least one of its questions,
  or is marked "lender term, not asked" (rate, insurance);
- `checklist.py` reads the new keys;
- the Checklist tab, coverage report and lender checkpoint rules keep working, and `LOAN_CHECKLIST` no longer
  changes the questions.

### 3d. Categories (PDF pages; app loan type)

| PDF | Questions | App loan type |
|---|---|---|
| PL (p2) | 12 | Personal Loan |
| Business loan A, self-employed business owner (p3) | 12 | Business Loan |
| Business loan B, self-employed professional (p3-4) | 12 | Professional Loan (proposed) |
| Home loan (p5-7) | 10 common + A builder / B resale / C balance transfer / D self-construction, 7 each | Home Loan |
| LAP (p8-10) | A profile 10 + B property 10, then C TL 4 or D OD 6, + E BT/top-up 7 | LAP |
| Working capital (p11) | 10 | Working Capital |
| Professional OD (p11-12) | 10 | proposed: a Professional Loan facility, or its own type (decision) |
| Professional equipment finance (p12) | 10 | proposed: Professional Loan, equipment (decision) |
| Machinery loan (p13) | 15 | see decision: p13 and p29-30 both describe machinery |
| Car (p14-16) | A new / B used / C refinance / D BT or top-up, 15 each | Car Loan (stored as New Car / Used Car as today) |
| Commercial vehicle (p17-20) | 10 common + 3 per vehicle type (7 types) + 2 per loan type (4 types) | Commercial Vehicle |
| Construction equipment (p21-23) | 10 common + 3 per equipment type (7 types) + 2 per loan type (4 types) | Construction Equipment |
| Education (p24-26) | A India / B abroad / C BT or extra funding, 15 each | Education Loan |
| LRD (p27) | 15 | LRD |
| Construction finance (p28) | 15 | Construction Finance |
| Project finance, industrial machinery, medical equipment, MSME/CGTMSE (p29-32) | 15 each | as built (`business_intake.py`) |

The PDF has no section for "Other" (`CIP` commercial/industrial purchase, `BT_STANDALONE`, `OTHER_KIND`). Stage 0
asks the user what happens to it.

### 3e. Everything downstream

- **Free text and typed details.** A partner who types a description is asked only what is missing. `intake.py`
  field catalogue and `case_memory.py` patterns fill the new keys and route to the right category and branch, in
  English and Hinglish, with no new model call.
- **Rules, figures, red flags and the answer** read the new keys. The 7-section answer's "Missing information"
  lists the PDF questions still open. The documents section uses the category's documents list.
- **Case sheet** labels and sections follow the new categories and sections.
- **Saved chats.** A case started on the old questions still opens and shows its result. If it is continued, it is
  asked only the new questions it has not answered. Old keys are read through a key map on load. Nothing stored is
  migrated in place or deleted.
- **API.** `/api/questionnaire/next` and `/answer` keep their request and response shapes (adding fields is fine),
  so older clients do not break.

---

## 4. Constraints in this codebase

- `Program` fields are optional; a missing field means "no rule", never a default.
- Money in rupees, parsed with `eligibility.num` ("85 thousand", "1.2 cr", "45k"). Foreign currency (education
  abroad) is stored with its currency and never converted at a guessed rate. PIN codes go through `kind_of`.
- Typed details go through deterministic patterns, with tests in English and Hinglish.
- Frontend text uses the screen names. Check light, dark and 390 px.
- The question count is long for some paths: Home Loan about 17 + common, LAP up to 31, Car 15, CV and CE 15.
  Report the count per category and branch in Stage 0.

---

## 5. Stages

### Stage 0: Audit and decisions (no product code)
- Confirm section 2 with a code search: every place a loan type, a question key or the question order is used.
  List what each place needs.
- Split every PDF question into keys: key, existing or new, type, options, when asked, "Do Not Know" or not, and
  whether it is needed to match lenders. Map each to the app checkpoint(s) it answers. Count the questions per
  category and branch.
- List every existing key that no new question fills, and say which reader loses it (rules, figures, flags,
  checklist, answer). Propose, for each: drop it, derive it, or keep asking it.
- Write `NEW_QUESTIONNAIRE_AUDIT.md`. Ask the user, in one message:
  1. Machinery: PDF p13 (15 questions) and p29-30 (industrial machinery, already built) both describe machinery.
     Which one, or p13 for small equipment and p29-30 for industrial?
  2. Business loan B / Professional OD / Professional equipment finance: one Professional Loan type with three
     paths, or separate types?
  3. Car: replace the approved car flowchart intake (`car_intake.py`) with PDF Car A-D?
  4. "Other" (commercial/industrial purchase, standalone BT): drop it, keep it as today, or map it to LAP E / Home
     Loan C?
  5. The common details the PDF does not ask (name, mobile, settled/written-off, urgency): keep or drop?
  6. Co-applicants: how many and which details per applicant?
  7. Split into checked answers (proposed) or one free-text answer per PDF question?
  8. Show the "Section · n of N" headings (proposed)?
  9. Release: behind `NEW_QUESTIONNAIRE` (proposed), then delete the old code after production runs with it on?
- Run the non-golden suites and record the baseline.

### Stage 1: Registry and selection engine, behind the switch
- The category registry, sections, branches, headings, generic selection and progress.
- `/api/questionnaire/*` served from it with the switch on; the key map for saved chats.
- Tests: a category with branches walked end to end; branch selection; the switch off gives today's flow byte for
  byte.

### Stage 2: Personal Loan, Business Loan A and B, Home Loan A-D, LAP A-E
- Questions, keys, validation, confirmations, amount ranges, minimum sets, personal keys.
- Tests: order and branching for every path; each new key's validation and confirmation.

### Stage 3: Working Capital, Professional OD and equipment, Machinery, Car A-D, Commercial Vehicle, Construction Equipment
- The "choose the type / choose the loan type" sections for CV and CE.
- The CE credit report reads the new keys.
- Tests as in Stage 2.

### Stage 4: Education A-C, LRD, Construction Finance; the business loans under the registry
- `business_intake.py` is served from the registry unchanged.
- Remove the `NEW_LOAN_TYPES` gate only if the user agrees.

### Stage 5: Downstream
- Rules, eligibility, figures, red flags and the checklist assessment map on the new keys.
- Free text and case memory; the case sheet; the documents lists; the 7-section answer's "Missing information".
- RM-list and knowledge-base names.
- Tests: a full case per category and branch reaches a recommendation without the live model. Every applicable
  checkpoint is answered. "Lender rule not loaded" appears where it should.

### Stage 6: Frontend
- Chips, headings, tick-several, the case sheet sections, the Checklist tab, admin loan-type filters.
- Check light, dark and 390 px.

### Stage 7: Tests, documents, release plan and removal
- System tests over HTTP and an E2E test per category (chip to recommendation).
- `NEW_QUESTIONNAIRE.md` (guide, release plan: off, then on, then remove), a README section and an `.env.example`
  line.
- Golden tests only with the user's OK.
- After the owner confirms production runs with the switch on, a separate change deletes the old modules,
  `checklist_flow`'s reordering and `car_intake`'s flow, and their switch-off tests.

---

## 6. Wording on screen

- Plain and specific. Ask exactly what the PDF asks, split into short questions. Keep the PDF's words where they
  are already plain.
- "Indicative only. Not a sanction. The lender makes the final decision." stays on every result.

---

## 7. Final acceptance

- With `NEW_QUESTIONNAIRE=off`, every existing test passes unchanged and New Chat is as before.
- With it on:
  - every category and branch in section 9 is asked in PDF order, and no old question is asked;
  - each path reaches a recommendation from its questions and from a typed description;
  - every applicable checkpoint is answered or marked as a lender term;
  - every figure comes from code;
  - no lender is shown as a match without a loaded rule;
  - saved chats from before still open.
- No model call is added, and the full non-golden test run passes.

---

## 8. Where things go

| Need | Use |
|---|---|
| Question model | `app/rag/question_spec.py` (extend; do not fork) |
| Branching pattern | `app/rag/business_intake.py` (`STEPS`, headings, tick-several, amount lists) |
| Checks | `questionnaire.kind_of`, `validate`, `_check`, `match_option` |
| Checkpoints | `app/rag/checklist.py` `CHECKPOINTS`, `CRITERION_CHECKPOINT` |
| Typed details | `app/rag/case_memory.py`, `app/rag/intake.py` |
| Answer | `app/rag/profile.py`, `app/rag/workflow.py` |

---

## 9. The new questionnaire (source text, PDF pages 1-32)

### Checking points in any loan category (p1)
1. Customer profile: Salaried / Self employed / Self employed professional
2. Age: 21 to 65
3. Business vintage: more than 1 year. Job vintage: more than 3 salaries credited
4. Ownership proof available / not available
5. CIBIL criteria: score minimum and maximum, DPDs allowed or not in the last six months, number of enquiries allowed in the last 6 months
6. Loan type
7. Location / PIN code
8. EMI / obligation / FOIR
9. If a secured loan, the LTV criteria
10. If the loan is secured, the property type
11. Rate of interest, minimum to maximum
12. If salaried, the salary mode: Cash, IMPS, RTGS, NEFT
13. Financial eligibility check: income program (ITR based), banking surrogate, GST surrogate, assessment program
14. Loan product: TL / CC / OD
15. Loan tenure, minimum to maximum
16. Insurance: Nil / Compulsory
17. In PL, whether app loan and credit card BT is allowed
18. In PL, the company category: listed, non-listed
19. In PL, the salary amount
20. In all loans for a self-employed person, the business constitution: proprietor, Pvt, LLP, partnership
21. Self-employed professional: degree, receipts

### PL (p2)
1. What loan amount does the customer need?
2. What is the customer's net monthly salary?
3. What is the PIN code of the customer's current address?
4. What is the PIN code of the customer's permanent address?
5. How old is the customer?
6. How long has the customer been with their current employer?
7. What is the customer's CIBIL score?
8. Has the customer had any recent loan payments past due (DPD) or any EMI bounces in the last six months?
9. How many loan enquiries has the customer made in the past month?
10. How much does the customer currently pay in total monthly EMIs?
11. How is the customer's salary credited (IMPS, RTGS, or NEFT)?
12. How many active app-based loans and credit cards does the customer have, and which balances do they want to transfer, if any?

### Business loan (p3-4)
**A. Self-employed business owner**
1. How much does the customer need, for what purpose, and for how long?
2. What is the customer's age?
3. What are the PIN codes of the customer's current residence, permanent residence, and business premises?
4. What does the business do, and is it a proprietorship, partnership, LLP, or private limited company?
5. How long has the business been operating, and are the premises owned or rented?
6. What were the annual turnover and net profit in each of the last two financial years?
7. What income did the customer declare in their latest personal ITR, and are the business ITR and GST returns available?
8. Which bank handles the business account, and what were its average monthly credits and average balance over the last six months?
9. What is the latest CIBIL score, how many loan enquiries were made in the past month, and were there any overdue payments or EMI bounces in the past six months?
10. What are the customer's total monthly EMIs and outstanding business loans, app loans, and credit card dues?
11. Does the business have a cash credit or overdraft facility, and how much of the sanctioned limit is currently used?
12. If a balance transfer is required, which lenders and balances should be taken over, and how much top-up is needed?

**B. Self-employed professional**
1. How much does the customer need, for what purpose, and for how long?
2. What is the customer's age?
3. What are the PIN codes of the customer's current residence, permanent residence, and place of practice?
4. What is the customer's profession and qualification, and do they hold an active professional registration, if applicable?
5. How many years of professional experience does the customer have, and how long have they run their own practice?
6. Does the customer practise independently or through a firm, and what is their share of the practice income?
7. What were the gross professional receipts and the customer's net income as per ITR in each of the last two financial years?
8. How much does the customer receive monthly from consultations, retainers, or salary, and which bank receives these payments?
9. What is the latest CIBIL score, how many loan enquiries were made in the past month, and were there any overdue payments or EMI bounces in the past six months?
10. What are the customer's total monthly EMIs and outstanding professional loans, equipment loans, app loans, and credit card dues?
11. Which documents are available to verify income, such as ITRs, six months of bank statements, fee receipts, or retainer agreements?
12. If a balance transfer is required, which lenders and balances should be taken over, and how much top-up is needed?

### Home loan (p5-7)
Ask the common questions for every customer, then the section that matches the loan type. For a balance transfer,
use Section C even if the customer originally bought the property on resale.

**Common questions for every home loan**
1. How much loan does the customer need, for what tenure, and what EMI are they comfortable paying?
2. Who will apply, what is each applicant's age, and whose income should be considered?
3. What are the PIN codes of the customer's current residence, permanent residence, workplace, and property?
4. If salaried, what are the employer's name, time in the current job, net monthly salary, salary payment mode, and salary bank?
5. If self-employed, what is the business or profession, its legal structure, and how long has it been operating?
6. What were the annual turnover or professional receipts and net income as per ITR for the last two financial years?
7. What is each applicant's CIBIL score, and how many loan enquiries appear in the last one month and six months?
8. In the last six months, which loans showed late payments, how many days overdue were they, and did any EMIs bounce?
9. How much do the applicants pay in total monthly EMIs, and how much is outstanding on credit cards and app loans?
10. Which income documents are available, such as salary slips, Form 16, ITRs, GST returns, or bank statements?

**A. Builder purchase**
1. What are the builder's name, project name, phase, wing, and exact location?
2. What type of unit is being purchased, what is its carpet area, and which floor is it on?
3. Is the unit under construction or ready for possession, and what is the expected possession date?
4. What is the agreement value, what extra charges apply, and how much has the customer already paid from their own funds?
5. What is the project's RERA registration number, if applicable, and which banks have approved this specific phase or wing?
6. Are the allotment letter, agreement for sale, sanctioned plan, commencement certificate, and latest demand letter available?
7. How much is the builder demanding now, when is it due, and is the occupancy certificate available if the unit is ready?

**B. Resale purchase**
1. What is the property type, building age, floor, and current occupancy status?
2. Under which authority or category does the property fall, such as municipal corporation, Gram Panchayat, MHADA, or Gunthewari?
3. What are the agreed purchase price, estimated market value, and customer's own contribution?
4. Who are the registered owners, will all owners sign, and is an inheritance or power of attorney involved?
5. Are the seller's registered deed, previous title documents, sanctioned plan, and occupancy certificate available, as applicable?
6. Does the seller have a loan on the property, and if so, which lender holds the originals and what is the foreclosure amount?
7. How much token money has been paid, and what are the agreed registration and final payment dates?

**C. Balance transfer of an existing home loan**
1. Which lender holds the home loan, when was it disbursed, and what was the original loan amount?
2. What are the current principal outstanding, interest rate, EMI, and remaining tenure?
3. Why does the customer want to transfer, and is the priority a lower rate, a lower EMI, or a top-up?
4. How many EMIs have been paid, and were any late, missed, or returned in the last 12 months?
5. How much top-up is required, for what purpose, and what is the property's estimated current value?
6. Are the latest loan statement, foreclosure letter, and lender's list of original property documents available?
7. If the original purchase loan was partly disbursed, how much is still undisbursed and how much remains payable to the builder?

**D. Self-construction**
1. Who owns the plot, is the title registered, and is there any existing loan or charge on the land?
2. What are the plot area, land-use classification, and estimated current plot value?
3. Which authority approved the building plan, and are the sanctioned plan and construction permission available?
4. What built-up area and how many floors are planned, and will the building be residential or mixed-use?
5. What is the estimated construction cost excluding land, and is an architect's or engineer's estimate available?
6. What stage has construction reached, how much has been spent, and how much more can the customer contribute?
7. How much funding is needed for the next construction stage, and when does the customer expect to complete the work?

### Loan Against Property (p8-10)
Ask A and B for every customer, then C for a term loan (TL) or D for an overdraft (OD). For a balance transfer or
top-up, also ask E.

**A. Customer profile and eligibility**
1. How much does the customer need, for what purpose, and by when?
2. Who will borrow, what is each applicant's age, and whose income will support repayment?
3. What are the PIN codes of the customer's current residence, permanent residence, and workplace or business?
4. If salaried, who is the employer, how long has the customer worked there, and what net monthly salary is received by bank transfer or cash?
5. If self-employed, what does the business do, how is it registered, and how long has it been operating?
6. If a professional, what qualification does the customer hold, and how long have they been in practice?
7. What were the annual turnover or professional receipts and net profit in each of the last two financial years?
8. What income documents are available, such as salary slips, ITRs, GST returns, rent agreements, or bank statements?
9. What are the total monthly EMIs, credit card dues, and existing cash credit or overdraft limits and outstanding balances?
10. What is each applicant's CIBIL score, how many enquiries appear in the last month, and were there any overdue payments or EMI bounces in the last six months?

**B. Property offered as security**
1. What is the property's exact location, PIN code, and estimated market value?
2. Is it a flat, house, shop, office, mixed-use building, factory, warehouse, open plot, or special-use property such as a school, hospital, hotel, or hostel?
3. Is the property self-occupied, rented, partly rented, or vacant?
4. Who are the registered owners, how are they related to the borrower, and are all owners willing to mortgage it?
5. What are the plot and built-up areas, building age, and current construction stage?
6. Which authority approved the property, and what land use or local classification appears in the records (for example, NA, R-Zone, Gaothan, or Gunthewari)?
7. Which documents are available, including the registered deed, title chain, property card or 7/12 extract, sanctioned plan, and occupancy certificate, as applicable?
8. Are there any title disputes, inheritance or power-of-attorney issues, leasehold restrictions, or differences from the sanctioned plan?
9. Is the property already mortgaged, which lender holds the originals, and what amount is outstanding?
10. If rented, what monthly rent is credited, who is the tenant, and how much of the lease and lock-in period remains?

**C. LAP term loan (TL)**
1. What loan amount and repayment tenure does the customer want?
2. What monthly EMI can the customer comfortably pay after existing obligations?
3. Is the full amount needed at once or in stages, and when is each payment due?
4. Which income source will cover the EMI, and is that income regular or seasonal?

**D. LAP overdraft (OD)**
1. What OD limit does the customer need, and how much do they expect to use in a normal month and at peak times?
2. What will the OD fund, and when do collections come in to reduce the outstanding balance?
3. What were the monthly business credits and average bank balance over the last 6-12 months?
4. Does the customer prefer a regular OD, a dropline OD with a reducing limit, or a hybrid OD?
5. If the limit reduces over time, how much can the customer repay from monthly cash flow?
6. If a CC/OD already exists, what are its sanctioned limit, average and peak utilisation, renewal date, and any instances of exceeding the limit?

**E. LAP balance transfer (BT) or top-up**
1. Which lender holds the existing LAP, is it a TL or OD, and when was it disbursed?
2. What were the original loan amount or limit, current outstanding, and amount required to close the facility?
3. What is the current interest rate, and what EMI and tenure remain for a TL or what limit and renewal date apply for an OD?
4. How much should be transferred, how much additional top-up is needed, and what will the top-up fund?
5. Does the customer want to continue with the same facility, switch from TL to OD, or switch from OD to TL?
6. What matters most to the customer: a lower total cost, a lower EMI, a higher limit, or flexibility to withdraw and repay?
7. Are the sanction letter, last 12 months' loan or OD statements, foreclosure letter, and lender's list of original property documents available?

### Working capital facility (p11)
1. Which facility does the customer need (CC, OD, working capital term loan, LC, or BG), for what purpose, and for what amount?
2. What does the business do, how is it registered, and how long has it been operating?
3. What are the PIN codes of the business premises and the proposed collateral, if any?
4. What were the turnover and net profit in each of the last two financial years, and what are the current year's sales as per GST returns?
5. For how many days does the business hold stock, wait for customer payments, and receive credit from suppliers?
6. What are the current values of stock, receivables, and payables, and how much extra funding is needed during peak months?
7. Which banks serve the business, and what were the average monthly business credits, average balance, and total monthly EMIs over the last six months?
8. What limits are already sanctioned, how much is used, and does the customer want a fresh limit, an enhancement, or a takeover?
9. What are the promoters' CIBIL scores, and were there any overdue payments, EMI or cheque bounces, excess drawings, or credit enquiries in the last six months?
10. What collateral can the customer offer, who owns it, what is its estimated value, and is it already mortgaged, or does the customer need a collateral-free facility?

**A. Professional overdraft (OD)** (p11-12)
1. What OD limit does the customer need, and what practice expenses will it cover?
2. What are the customer's age, profession, qualification, and professional registration status?
3. How long has the customer been practising, and is the practice a proprietorship, partnership, LLP, or company?
4. What are the residential and practice PIN codes, and are the practice premises owned or rented?
5. What were the gross professional receipts and net income in each of the last two financial years, and are the ITRs available?
6. Which bank receives the professional fees, and what were the average monthly credits and average bank balance over the last six months?
7. How much of the OD will the customer use in a typical month and a peak month, and when are client payments usually received?
8. Is this a fresh OD, an enhancement, or a takeover, and what are the existing lender, sanctioned limit, amount used, and total monthly EMIs?
9. What is the customer's CIBIL score, and were there any overdue payments, EMI bounces, or credit enquiries in the last six months?
10. Does the customer prefer a regular or dropline OD, and do they need a collateral-free limit or have property to offer?

**B. Professional equipment finance** (p12)
1. What equipment does the customer need, what is its make and model, and is it new or used?
2. What are the applicant's age, professional qualification, registration status, and years in practice?
3. Who will purchase the equipment, and what is the PIN code of the clinic, office, or centre where it will be installed?
4. Who is the supplier, and is an itemised quotation available showing the price, GST, installation costs, and payment terms?
5. What is the total equipment cost, how much will the customer contribute, and what loan amount and tenure are required?
6. If the equipment is used, what are its age, condition, valuation, and remaining useful life?
7. Is the equipment for a new practice, expansion, or replacement, and when will it start earning revenue?
8. What were the last two years' professional receipts and net income, and how much monthly income should the equipment generate after operating costs?
9. What are the customer's existing monthly EMIs, including equipment loans, and what additional EMI can the practice afford?
10. What is the customer's CIBIL score, and were there any overdue payments, EMI bounces, or credit enquiries in the last six months?

### Machinery loan (p13)
1. Which machine does the customer need, and what are its make, model, and production capacity?
2. Is the machine new or used, and is it made in India or imported?
3. What does the business do, what is its legal structure, and how long has it been operating?
4. What is the installation site's PIN code, and are the premises owned or rented?
5. Is the machine for a new unit, expansion, or replacement, and when will it start production?
6. Who is the supplier, and is an itemised quotation available with payment and delivery terms?
7. What is the total installed cost, including GST, freight, installation, and any import duty?
8. How much will the customer contribute, and how much advance has already been paid?
9. What loan amount and repayment tenure does the customer need, and what EMI can the business afford?
10. If the machine is used, what are its year of manufacture, condition, independent valuation, and remaining useful life?
11. What were the turnover and net profit in each of the last two financial years, and are the ITRs and financial statements available?
12. Which bank handles the business account, and what were its average monthly business credits and average balance over the last six months?
13. What are the business's total monthly EMIs, existing machinery loan balances, and current CC/OD utilisation?
14. What are the promoters' CIBIL scores, and how many overdue payments, EMI bounces, or loan enquiries occurred in the last six months?
15. How much additional monthly profit or cost savings will the machine generate, and what orders or cost estimates support that figure?

### Car loan (p14-16)
**A. New car purchase**
1. Which car make, model, variant, and fuel type has the customer selected?
2. Will the car be registered in an individual's or a business's name, and will it be used privately or commercially?
3. What are the applicant's age and the PIN codes of their current residence and workplace?
4. If salaried, who is the employer, how long has the customer worked there, and what is their net monthly salary?
5. If self-employed, how long has the business operated, and what turnover and net income appear in its latest financials?
6. Which bank receives the customer's income, and are recent bank statements and income proof available?
7. What are the customer's total monthly EMIs and outstanding credit card dues?
8. What is the CIBIL score, how many loan enquiries were made in the past month, and were any EMIs late or returned in the last six months?
9. Which dealer is supplying the car, and in which city and state will it be registered?
10. What ex-showroom price, registration cost, insurance premium, and accessory charges appear on the dealer's quotation?
11. What is the final on-road price after discounts and any exchange adjustment?
12. How much has the customer paid as a booking advance, and how much more can they contribute?
13. What loan amount does the customer need, and which on-road costs do they want it to cover?
14. What repayment tenure does the customer prefer, and what monthly EMI can they afford?
15. When is delivery expected, and by what date must the dealer receive payment?

**B. Used car purchase**
1. What are the car's make, model, variant, manufacture year, and first registration date?
2. Who is the registered owner, and is the customer buying directly from the owner or through a dealer?
3. What is the seller's asking price, and what is the car's independent valuation, if available?
4. What loan amount, down payment, and repayment tenure does the customer want?
5. What are the buyer's age and residential and work PIN codes?
6. What is the buyer's occupation, time in the current job or business, and documented net income?
7. What are the buyer's total monthly EMIs, and how much additional EMI can they afford?
8. What is the buyer's CIBIL score, how many recent loan enquiries are there, and were any EMIs late or returned in the last six months?
9. How many registered owners has the car had, and what is its odometer reading?
10. Has the car had any major accidents, flood damage, insurance claims, or major repairs?
11. Are the registration certificate (RC), insurance policy, and service records available?
12. Where is the car registered, and if it will move to another state, what is the status of the RTO no-objection certificate (NOC)?
13. If the seller has a car loan, who is the lender, what amount will close it, and is a foreclosure letter available?
14. If the seller's loan is already closed, is the lender's NOC available, and does the RC still show the lender's name?
15. Is the car currently registered for private or commercial use, and how does the buyer intend to use it?

**C. Refinance of an owned car** (to raise funds against a car the customer already owns)
1. How much cash does the customer need, for what purpose, and by when?
2. Who owns the car, whose name appears on the RC, and who will apply for the loan?
3. What are the applicant's age, residential PIN code, and work or business PIN code?
4. What is the applicant's occupation, and how long have they been in the current job or business?
5. What is the applicant's net monthly salary or latest annual income as per ITR, and what proof is available?
6. What are the applicant's existing monthly EMIs, and what new EMI and tenure would be comfortable?
7. What is the CIBIL score, how many recent loan enquiries are there, and were any EMIs late or returned in the last six months?
8. What are the car's make, model, variant, manufacture year, and first registration date?
9. When did the customer buy the car, how many owners has it had, and what is its odometer reading?
10. Where is the car registered and currently located, and is it used privately or commercially?
11. What is the car's estimated market value, and is a recent independent valuation available?
12. Has the car had any major accidents, flood damage, insurance claims, or major repairs?
13. Is any loan still outstanding against the car, and if so, who is the lender and what is the closure amount?
14. If a previous loan was repaid, is the lender's NOC available, and has its name been removed from the RC?
15. Are the RC and current insurance policy available, and where can the lender inspect the car?

**D. Existing car loan balance transfer or top-up**
1. Does the customer want a balance transfer only, a top-up from the current lender, or a transfer with a top-up?
2. Who is the current lender, who are the borrowers, and when was the car loan disbursed?
3. What were the original loan amount and tenure, and how much principal is outstanding today?
4. What are the current interest rate, monthly EMI, and remaining tenure?
5. How many EMIs have been paid, and were any late or returned in the last 12 months?
6. What is the foreclosure amount including charges, and until what date is the quote valid?
7. How much additional cash does the customer need after settling the old loan, and for what purpose?
8. What matters most to the customer: lower total cost, a lower EMI, a shorter tenure, or a higher top-up?
9. What are the applicant's age, occupation, residential PIN code, and work PIN code?
10. What is the applicant's current net income, and what salary slips, ITRs, or bank statements are available?
11. How much does the applicant pay in other monthly EMIs, excluding the car EMI already counted above?
12. What is the applicant's latest CIBIL score, and how many loan enquiries were made in the past month?
13. What are the car's make, model, first registration date, odometer reading, and current estimated value?
14. Whose name and which lender appear on the RC, where is the car registered, and is it used privately or commercially?
15. Which documents are available: sanction letter, repayment schedule, latest loan statement, foreclosure letter, RC, and insurance policy?

### Commercial vehicle loan (p17-20)
**1. Common questions for every customer**
1. What loan amount does the customer need, for what purpose, and for how many years?
2. Who will borrow, what is the applicant's age, and is the business a proprietorship, partnership, LLP, or company?
3. What are the residential, business, and vehicle operating-base PIN codes, and where will the vehicle be registered?
4. Is this the customer's first commercial vehicle, and how much experience do they have as a driver, owner, or fleet operator?
5. How many vehicles does the customer own, how many are financed, and what is the fleet's total monthly EMI?
6. What are the proposed vehicle's make, model, variant, manufacture year, and fuel type?
7. What turnover and net profit did the customer report last year, and how much business income is credited to the bank each month?
8. After operating expenses and all existing EMIs, how much cash is available each month for the proposed EMI?
9. What is the applicant's CIBIL score, how many loan enquiries were made in the past month, and were any EMIs late or returned in the last six months?
10. Which records are available to verify the case, such as bank statements, ITRs, freight bills, trip records, or customer contracts?

**2. Choose the vehicle type (3 questions)**
- A. Pickup, mini-truck, or light goods vehicle:
  1. What goods will the vehicle carry, what payload is required, and which delivery routes will it cover?
  2. Who will provide the trips, and is there a delivery contract, an aggregator arrangement, or daily market work?
  3. How many paid trips are expected per month, what is the rate per trip, and who pays for fuel and loading?
- B. Medium or heavy truck, multi-axle truck, or tractor-trailer:
  1. What cargo, payload, routes, and monthly loaded trips are expected?
  2. What freight rate will the customer earn, how often will the vehicle return empty, and how long do customers take to pay?
  3. Does the quotation cover the complete vehicle, or are the chassis, body, tractor unit, and trailer priced separately?
- C. Tipper, dumper, or transit mixer:
  1. Which contractor or project will hire the vehicle, and how much time remains on the work order?
  2. Will the customer be paid per trip, tonne, cubic metre, or day, and is any minimum work guaranteed?
  3. How many working days are expected each month, including during the monsoon, and who pays for fuel and maintenance?
- D. Refrigerated truck or insulated van:
  1. What goods will be transported, what temperature is required, and who is the customer under the transport contract?
  2. What are the separate costs of the chassis, insulated body, and refrigeration unit, and which vendors will supply them?
  3. What monthly revenue does the contract provide, for how long, and what remains after fuel, refrigeration, driver, and maintenance costs?
- E. Tanker for water, milk, fuel, or chemicals:
  1. What liquid will the tanker carry, what capacity is required, and which routes will it operate on?
  2. Who will hire the tanker, what is the rate per trip or litre, and how much contract time remains?
  3. Who will build the tank, what does it cost separately from the chassis, and which cargo-specific approvals are available?
- F. School bus, staff bus, or passenger bus:
  1. Will the bus serve a school, employer, or public route, and what seating capacity is required?
  2. What contract or route permit is available, when does it expire, and how many trips are expected per day?
  3. What monthly collections are expected after fuel and staff costs, including during holidays or low-occupancy months?
- G. Commercial taxi, cab, auto-rickshaw, or passenger van:
  1. Will the vehicle run through an aggregator, a corporate contract, a fixed route, or direct bookings?
  2. Will the owner drive or hire a driver, and how many paid trips or kilometres are expected per day?
  3. What monthly income remains after commission, fuel or charging, driver payments, and maintenance?

**3. Choose the loan type (2 questions)**
- A. New commercial vehicle purchase:
  1. What is the total on-road cost, including chassis, body fabrication, registration, insurance, and accessories?
  2. How much has the customer paid, how much more can they contribute, and when are the dealer and body builder due to be paid?
- B. Used commercial vehicle purchase:
  1. What are the seller's price, independent valuation, first registration date, kilometres run, and major accident or repair history?
  2. Who owns the vehicle, are the RC, fitness certificate, permit, and insurance current, and is any seller loan or transfer NOC pending?
- C. Refinance of an owned commercial vehicle:
  1. Whose name appears on the RC, what is the vehicle's current valuation, and how much cash does the owner want to raise?
  2. Is the vehicle loan-free, or does an earlier lender still appear on the RC, and what closure proof or NOC is available?
- D. Balance transfer or top-up on an existing vehicle loan:
  1. Who is the current lender, and what are the foreclosure amount, interest rate, EMI, and remaining tenure?
  2. Does the customer want a transfer, a top-up, or both, and how much additional cash is needed after closing the old loan?

### Construction equipment finance (p21-23)
For each enquiry, ask 10 common questions, then 3 questions for the equipment type and 2 for the loan type.

**1. Common questions for every customer**
1. What loan amount does the customer need, for what purpose, and over what tenure?
2. Who will borrow, what is the proprietor's or main promoter's age, and what is the business structure?
3. What are the business and project-site PIN codes, and when must the equipment reach the site?
4. Is this the customer's first machine, and how many years have they worked as a contractor, operator, or equipment owner?
5. Which machines does the customer already own, how many are financed, and what are the total monthly EMIs?
6. What are the proposed machine's make, model, capacity, and year of manufacture?
7. Will the machine serve the customer's own project or be hired out, and what work orders or hire agreements are available?
8. What were the turnover and net profit in each of the last two financial years, and what do recent bank statements show as monthly business receipts?
9. After fuel, operator wages, repairs, and existing EMIs, how much can the customer pay monthly toward the new loan?
10. What is the applicant's CIBIL score, how many loan enquiries were made in the past month, and were any EMIs late or returned in the last six months?

**2. Choose the equipment type (3 questions)**
- A. Excavator or backhoe loader:
  1. What work will the machine perform, and what bucket capacity or attachments does the job require?
  2. How many billable hours are expected each month, at what hourly rate, and are any minimum hours guaranteed?
  3. Who pays for diesel, the operator, and transport between sites?
- B. Wheel loader, skid-steer loader, or bulldozer:
  1. What material or terrain will the machine handle, and what bucket or blade capacity is required?
  2. Will the customer earn per hour, shift, or tonne, and what monthly workload is confirmed?
  3. How many shifts will the machine run, and who bears the cost of tyres, tracks, and maintenance?
- C. Mobile crane, crawler crane, or tower crane:
  1. What loads must the crane lift, at what height and working radius, and what crane capacity is specified?
  2. Who is hiring the crane, how long is the confirmed hire period, and what monthly hire charges are agreed?
  3. Who pays for transport, assembly, dismantling, and idle days between projects?
- D. Concrete batching plant or concrete pump:
  1. What output in cubic metres per hour is required, and, for a pump, what height or reach is needed?
  2. What monthly concrete volume is confirmed, and what rate will the customer earn per cubic metre or shift?
  3. Will the concrete come from the customer's own plant or another supplier, and who pays for site setup and shifting?
- E. Road roller, paver, or motor grader:
  1. Which road project will use the machine, who issued the work order, and how much project time remains?
  2. What paving width, roller capacity, or grader specification does the contract require?
  3. How many billable days are expected after monsoon downtime, and what rate is payable per day or shift?
- F. Crusher or screening plant:
  1. What material will be processed, and what plant capacity in tonnes per hour is required?
  2. Where will the raw material come from, and which site permissions or operating approvals are available?
  3. How many tonnes per month are covered by orders, and what margin per tonne remains after power, diesel, and wear-part costs?
- G. Piling rig or drilling equipment:
  1. What pile diameter, drilling depth, and ground conditions must the rig handle?
  2. How many piles or drilling metres are confirmed, and what rate and payment schedule does the work order specify?
  3. Who pays for mobilisation, tooling, and downtime if ground conditions delay the work?

**3. Choose the loan type (2 questions)**
- A. New equipment purchase:
  1. What is the total delivered cost, including GST, attachments, freight, and installation, as per the supplier's quotation?
  2. How much advance has been paid, what further amount will the customer contribute, and when is the supplier payment due?
- B. Used equipment purchase:
  1. What are the seller's price, independent valuation, year of manufacture, operating hours, and major repair history?
  2. Who owns the machine, do the invoice and serial number match, and is any existing lender's loan or NOC pending?
- C. Refinance of owned equipment:
  1. How much cash does the customer want to raise, and what are the machine's current valuation, condition, and operating hours?
  2. What invoice or ownership proof is available, and has any earlier lender released its charge on the machine?
- D. Balance transfer or top-up:
  1. Who is the existing lender, and what are the foreclosure amount, current interest rate, EMI, and remaining tenure?
  2. Does the customer need a balance transfer, a top-up, or both, and how much additional cash is required for what purpose?

### Education loan (p24-26)
Use the checklist that matches the requirement: study in India, study abroad, or balance transfer of an existing
education loan.

**A. Study in India**
1. What are the student's age and current and permanent residential PIN codes?
2. Which course, specialisation, institution, and campus has the student selected?
3. Is admission confirmed or provisional, and is the admission letter available?
4. What were the student's latest marks and entrance exam rank, and are there any backlogs or study gaps?
5. When does the course start and finish, and is it full-time, part-time, or online?
6. What is the total cost of tuition, hostel, equipment, and other compulsory expenses as per the fee schedule?
7. How much has already been paid, how much more can the family contribute, and is any scholarship or stipend confirmed?
8. What loan amount is required, and how much is due by the first payment deadline?
9. Who will be the co-applicant, what is their age, and how are they related to the student?
10. What is the co-applicant's occupation, and how long have they been in their current job or business?
11. What is their net monthly salary or annual income as per ITR, and what income proof is available?
12. How much does the co-applicant currently pay in monthly EMIs, and what other outstanding dues do they have?
13. What are the student's and co-applicant's CIBIL scores, if available, and were any payments overdue in the last six months?
14. Does the family need a collateral-free loan, or what security can it offer, who owns it, and what is its estimated value?
15. Can the family pay interest during the course, and when would it prefer to start full EMIs?

**B. Study abroad**
1. What are the student's age, citizenship, and current and permanent residential PIN codes?
2. Which country, university, campus, course, and intake has the student selected?
3. Is the offer conditional or unconditional, and which admission conditions are still pending?
4. What are the student's academic marks, relevant entrance or language test scores, and any backlogs or study gaps?
5. When does the course start and finish, and what qualification will the student receive?
6. What are the full-course tuition and estimated living, travel, and insurance costs in the destination currency?
7. How much has already been paid, what scholarship is confirmed, and how much more will the family contribute?
8. What loan amount is needed in rupees, and what amount must be paid first, in which currency, and by when?
9. What is the visa status, and does the student need a sanction letter, proof of funds, or a deposit before the visa appointment?
10. Who will be the co-applicant, what is their age and residential PIN code, and how are they related to the student?
11. What is the co-applicant's occupation, time in the current job or business, and documented net income?
12. What are the co-applicant's total monthly EMIs, outstanding dues, and any existing education loan obligations?
13. What are the student's and co-applicant's CIBIL scores, if available, and were any payments overdue in the last six months?
14. Does the family need a collateral-free loan, or what security can it offer, where is it located, and what is its estimated value?
15. Who will pay any interest during the course, and what repayment tenure does the family prefer?

**C. Balance transfer or additional funding**
1. Which lender holds the education loan, and who are the borrower and co-applicant?
2. Does the customer want a lower borrowing cost, a different EMI or tenure, additional funding, or release of collateral?
3. What course and institution did the student attend, in which country, and is the course ongoing or completed?
4. Where does the student currently live, and what is the co-applicant's residential PIN code in India?
5. What amount was originally sanctioned, how much was disbursed, and is any amount still available to draw?
6. What are the principal outstanding, unpaid interest, and total closure amount as per the latest lender statement?
7. What interest rate applies, and is the loan in the study period, moratorium, or EMI repayment stage?
8. What interest payment or EMI is due each month, and how much repayment tenure remains?
9. Has any interest payment or EMI been late or missed in the last 12 months, and is anything overdue today?
10. If additional funding is needed, what expense will it cover, how much is required, and when is it due?
11. If the student is employed, what are their employer, country of employment, net monthly salary, and salary currency?
12. What is the co-applicant's documented income, and what other monthly EMIs do the student and co-applicant pay?
13. What are the latest credit scores of the student and co-applicant, if available?
14. What collateral is pledged, who owns it, what is its current estimated value, and which originals does the lender hold?
15. Are the sanction letter, disbursement history, loan statement, repayment schedule, and foreclosure letter available?

### Lease Rental Discounting (p27)
1. Is this a fresh LRD, balance transfer, or top-up, and what amount, purpose, and tenure does the customer have in mind?
2. Who owns the property, what is the borrower's legal structure, and will all co-owners consent to the mortgage and assignment of rent?
3. What are the property type, location, PIN code, and estimated market value?
4. How much of the property is leased, who are the tenants, and how much monthly rent does each tenant pay?
5. Is each lease registered, and what are its start date, expiry date, and remaining lock-in period?
6. Can either party terminate the lease early, what notice is required, and are there any renewal options?
7. What is the monthly base rent excluding GST and maintenance, and how much actually reaches the owner's bank account after TDS and other deductions?
8. When is the next rent increase, by how much will rent rise, and are any rent-free periods still due?
9. What security deposit or advance rent does the owner hold, and can the tenant adjust it against future rent?
10. Which bank receives the rent, and do the last 12 months' statements show any delayed, missed, or partial payments?
11. Can the rent be assigned to the lender and paid into an escrow account, and will the tenant acknowledge the arrangement?
12. What annual property tax, insurance, maintenance, and other expenses does the owner pay from the rent?
13. Is the property already mortgaged or the rent already assigned, and what are the existing lender, outstanding balance, EMI, and closure amount?
14. What other monthly EMIs does the borrower pay, and do the credit reports show any recent overdues or missed payments?
15. Which documents are available for review: lease deeds and amendments, rent statements, title documents, sanctioned plan, occupancy certificate, and property tax receipts?

### Construction finance for builders and developers (p28)
1. How much construction finance does the developer need, for which project phase, and by when is the first disbursement required?
2. Which entity will borrow, who are its promoters, and how many similar projects have they completed on time?
3. Where is the project located, what is its PIN code, and is it residential, commercial, or mixed-use?
4. Who owns the land, and what title deed, development agreement, or landowner consent is available?
5. What is the phase-wise status of RERA registration, sanctioned plans, commencement permission, and other applicable approvals?
6. How many units are planned, what is the total saleable area, and what share belongs to the developer under any landowner agreement?
7. What is the total project cost, including land, construction, approvals, and interest, and how much remains to be spent?
8. How much have the promoters contributed in land and in cash separately, and when will they bring in the remaining funds?
9. What percentage of construction is complete, what work remains, and what completion date has the developer committed to buyers?
10. How many units are booked or sold, what is their agreement value, how much has been collected, and how much is overdue?
11. How many developer-owned units remain unsold, what prices have recent sales achieved, and how many units sold in the last six months?
12. Quarter by quarter, how much cash is needed for construction, how much is expected from buyers, and when can loan repayment begin?
13. Which lenders already fund the project, what amounts are outstanding, and who holds a charge over the land, unsold units, or buyer collections?
14. What other loans, guarantees, or project commitments do the developer and promoters have, and are there any overdues or repayment delays?
15. Are the project report, engineer-certified cost-to-complete statement, unit-wise sales and collection records, and project bank statements available?

### Project finance, industrial machinery, medical equipment, MSME / CGTMSE (p29-32)
Identical to `NEW_LOAN_TYPES_PROMPT.md` section 8 (A-D), already built in `app/rag/business_intake.py`. Use that
text and implementation as they are.
