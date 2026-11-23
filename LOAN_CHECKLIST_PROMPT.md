# 9paisa Loan Copilot: 21-point Loan Assessment Checklist in New Chat (staged build prompt)

Act as a principal SaaS architect, senior full-stack developer, AI/RAG engineer and loan eligibility expert, working
in the existing 9paisa Loan Copilot repo (FastAPI + React, branch `byok`).

Add an intelligent, dynamic **Loan Assessment Checklist** to New Chat. It uses the 21 checkpoints in section 8 as
the standard framework for assessing every loan case, against every lender whose rules the app holds.

This is an upgrade, not a new application. Build it into what exists: New Chat, the questionnaire and case sheet,
loan-case memory, the rules engine, the lender policy data (YAML programs and approved policy facts), the
deterministic formula code, the lender recommendation, and the AI Intelligence layer. Work one stage at a time.
After each stage, stop and report what changed, the test results and anything you found. Do not start the next
stage until the user says so.

---

## 1. Rules that cannot be broken

**Accuracy**
- The rules engine decides; the model explains. Every checkpoint result comes from code comparing the customer's
  details with a lender's loaded rules. The model never decides whether a checkpoint is met.
- Unknown stays unknown. A lender with no rule for a checkpoint is "lender rule not loaded", never a pass, a fail
  or a score. A customer detail nobody gave is "needs detail", never assumed (an EMI not given is not zero).
- Only admin-approved policy facts and hand-written YAML programs count as lender rules. A pending, expired,
  third-party-only or regulator fact is never a lender rule (see `app/services/policy_facts.py`).
- Figures (FOIR, age at maturity, LTV, eligible amount, EMI) come from the app's formula code, never from the model.
  No new formula engine, RAG system, lender database or AI provider layer.
- A checkpoint that does not apply (salaried questions for a self-employed customer, LTV for an unsecured loan) is
  "not applicable" and is not shown as a gap.
- Preference rules never change eligibility (AI Intelligence layer, `app/intelligence/`).

**Process**
- Do not run golden tests, golden seeds or the release gate without the user's explicit OK. They call the live
  models: a full 49-case run costs about Rs 420, takes about 1.5 hours and saves nothing if stopped early.
- Do not deploy, change a server `.env`, or touch production data without the user's explicit OK.
- Do not commit unless asked. Check `git status` first and leave unrelated changes alone.
- Add no new model call to the answer path without asking first. Production has a Rs 50,000/month hard cap
  (`app/services/spend.py`) and partners have a per-user token allowance (the Free plan is about 2 questions).
  The checklist itself must cost no tokens.
- Every behaviour change sits behind a flag (`LOAN_CHECKLIST=off|shadow|on`, default `off`). With the flag off,
  answers, screens and API responses are exactly as before.

**Decisions the user already made: do not reopen or undo these**
- Statuses keep their stored values (`Strong Match`, `Possible - Credit Check Required`, `Not Suitable`,
  `More Information Required`). People see Policy Match, Conditional Match, Not Suitable and Unverified
  (`app/rag/state.py` STATUS_LABEL, mirrored in `frontend/src/format.js`). Use the screen names in every text.
- Customer-case answers keep the approved 7-section layout, including the "UM codes" heading (`app/rag/profile.py`).
- The questionnaire case sheet stays separate from loan-case memory (`app/rag/case_sheet.py` keeps them in step).
- Every intake question is mandatory: no skips, unusual answers are confirmed, red flags are raised (decided
  2026-11-04). This stays for the new question flow.
- **The 21 checkpoints replace the old question sets for every loan type in New Chat** (decided 2026-11-23): the
  partner is asked the questions of section 3a, grouped by checkpoint, instead of today's per-loan questions. The
  figures the calculations need and the existing question keys are kept (section 3a explains how).
- A conflicting typed value replaces the old one and the answer says so; the old value stays in the case history.
- Lender facts are approved only by admins. Formulas are never marked Verified automatically.
- Sources and file names are shown to admins only.
- Document Chat stays separate: one customer per session, no knowledge-base search.

---

## 2. What already exists: reuse it

| Need | Use this |
|---|---|
| Lender rules per program | `app/rag/policies.py` `Program` (YAML in `data/policies/`), checked by `app/rag/rules.py` `evaluate()` |
| Rules from approved facts | `app/services/fact_programs.py` (writes `approved_facts.yaml`; cautious by design) |
| Approved lender facts | `app/services/policy_facts.py` (`FACTS`, approval, effective dates, verification states) |
| Per-lender outcome | `app/rag/lender_eligibility.py` (eligible / credit_check / not_eligible / missing_input / policy_unavailable) |
| Eligibility bands | `app/intelligence/bands.py` |
| Answer checks | `app/intelligence/validator.py`; admin rules and instructions in `app/intelligence/` |
| Customer questions | `app/rag/questionnaire.py` (`Q`, `kind_of`, `validate`, conditional `when`, `PERSONAL_KEYS`, `llm_safe_case`) |
| Car and CE intakes | `app/rag/car_intake.py`, `app/rag/equipment.py` |
| Case memory in New Chat | `app/rag/case_memory.py`, `app/services/loan_cases.py`, `app/rag/case_sheet.py` |
| Formulas | `app/rag/eligibility.py` (`num`, `emi`, `indicative_eligibility`, `ASSUMPTIONS`), `app/rag/formulas.py`, `app/rag/calculators.py` |
| Risk flags | `app/rag/case_flags.py` (market norms, never lender rules) |
| Recommendation | `app/rag/workflow.py` (graph), `app/rag/profile.py` (typed customer answers), `frontend/src/components/ResultView.jsx` |
| Chat answers | `app/rag/chat.py` (`stream`, `_ask_sections`), `frontend/src/components/ChatView.jsx`, `frontend/src/useConversation.js` |
| Admin console | `frontend/src/components/AdminConsole.jsx`, `DataQuality.jsx`, `KnowledgeBase.jsx` |
| Test harnesses | `tests/` (unit, integration), `tests/system/` (real server + fake model), `tests/e2e/` (Playwright) |

What the code already checks, by checkpoint (verify this in Stage 0; it was read on 2026-11-23):

| # | Checkpoint | Customer detail today | Lender rule today |
|---|---|---|---|
| 1 | Customer profile | `profile` | `Program.profiles` (check "Profile") |
| 2 | Age | `age` | `age_min`, `age_max` (current age only; no age at maturity) |
| 3 | Loan type | `loan_type` | `Program.loan_type` |
| 4 | Location / PIN | `pin`, `prop_pin` | `locations_allowed/excluded` (city level; no PIN lists, no per-address rules) |
| 5 | Ownership proof | none | none |
| 6 | CIBIL criteria | `cibil`, `overdue`, `settled` | `min_cibil`, `cibil_deviation_floor`, `no_overdue`, `no_settled` (no 6-month counts, DPD or enquiries) |
| 7 | EMIs and FOIR | `existing_emi`, salaries | `foir` (no list of counted obligations; gross vs net not stated) |
| 8 | Assessment method | partly (`gst_turnover_12m`, income answers) | none in `Program` (formula masters exist in Document Chat) |
| 9 | Facility type | none | none |
| 10 | Interest rate | none | `roi` (single value), fact `roi` (range) |
| 11 | Tenure | none | `tenure_years` (single), fact `tenure` (maximum); no CC/OD renewal |
| 12 | Insurance | none | none |
| 13 | Employment history | `current_job_years`, `total_exp_years` | `min_job_years`, `min_total_exp_years` (no salary-credit count) |
| 14 | Salary payment mode | salary mode answer | `salary_modes` (no proof per mode) |
| 15 | Business vintage | `business_years` | `min_business_years` |
| 16 | Business constitution | none | none |
| 17 | Professional qualification / receipts | partly | none |
| 18 | Property type and occupancy | `prop_type` | `property_types_allowed/excluded` (no self-occupied / rented / vacant) |
| 19 | LTV and valuation basis | `agreement_value`, collateral values | `max_ltv`, `ltv_slabs` (valuation basis not stated) |
| 20 | PL employer category and salary | `employer` | `min_monthly_income` (no listed/unlisted, no approved company list) |
| 21 | PL balance transfer | partly (`pl_outstanding`) | none (no app-loan or credit-card BT rules) |

---

## 3. What to build

**The checklist.** For one loan case and one lender program, each of the 21 checkpoints gets exactly one result:

| Result | Meaning | Shown to the partner as |
|---|---|---|
| `met` | the lender's rule is loaded and the customer's detail meets it | Met |
| `deviation` | outside the rule but inside a loaded deviation range | Needs credit approval |
| `not_met` | the lender's rule is loaded and the detail fails it | Not met |
| `needs_detail` | the lender has a rule, the customer's detail is missing | Detail needed: <what to ask> |
| `rule_not_loaded` | the app has no rule from this lender for it | Lender rule not loaded |
| `info` | a lender term with nothing to compare (ROI range, insurance, renewal) | the term, with its source date |
| `not_applicable` | does not apply to this profile or loan | hidden (counted) |

Each result carries: the checkpoint id and name, the customer value used, the lender value used, a one-line reason
in plain language, the rule's source (YAML program or approved fact id, with its effective date) and, for
`needs_detail`, the question to ask. Results are computed by code and are the same for the same inputs.

**Applicability.** Checkpoints 1-12 apply to every loan. 13-14 to salaried applicants, 15-16 to self-employed
applicants, 17 to self-employed professionals, 18-19 to secured loans (home loan, LAP, LRD, commercial purchase,
construction finance, secured business loans, vehicle and equipment loans for 19), 20-21 to personal loans. Keep
the mapping in one table in code, not spread across `if` statements.

**Where partners start it: a "Loan checklist" card on the New Chat start screen.** Below the "Ask anything" box,
the row of starter cards (Find an RM, Explain a policy, Match lenders; `SUGGESTIONS` in
`frontend/src/components/ChatView.jsx`) gains a fourth card in the same style:

    Loan checklist
    Check a case against the 21 lender checkpoints

- Clicking it starts a new chat that asks the loan type first (the same chips as "Or match lenders for a case"),
  opens the Checklist tab beside the chat (below) and continues with the checkpoint questions of section 3a. Picking
  a loan-type chip below the card starts the very same flow; the card is a clearer way in, not a second flow.
- Every answer fills the case sheet and the Checklist tab as it is given; "Find suitable banks" appears when every
  applicable question is answered, and the result is the normal recommendation.
- Before any customer detail is given, the tab already answers "what does each lender need for a salaried home
  loan?": the lenders' loaded rules per checkpoint, with "rule not loaded" where the app has none.
- The four cards fit one row on a laptop; on narrower screens they wrap to two rows of two, and at phone width the
  row stacks like today's three cards. No other part of the start screen moves.
- With `LOAN_CHECKLIST=off` the card is not shown.

**Where partners see it: a Checklist tab beside the chat.** The checklist has its own tab next to the conversation,
not a section inside the answer, so the recommendation and its 7-section layout stay exactly as they are.
1. **The tab.** The right-hand panel that holds the case sheet (opened by the "Case sheet" button in the chat header,
   `frontend/src/components/CaseSheet.jsx`) gets two tabs: **Case sheet | Checklist**. The header gains a
   "Checklist" button with a short count (for example "Checklist 14/18": met out of applicable) that opens the
   panel on that tab. On a phone the panel opens as a bottom sheet, like the Document Chat files panel.
2. **What the tab shows**, for the active loan case of this chat:
   - a summary line: met, need credit approval, not met, detail needed, lender rule not loaded (and how many
     checkpoints do not apply, hidden);
   - a lender picker (top lender first, then the others in the recommendation's order) and, for the chosen lender,
     one row per applicable checkpoint grouped as in section 8 (Common, Salaried, Self-employed, Secured, PL):
     result, customer value, lender rule with its source date, and the reason in plain words;
   - a "Compare lenders" view: lenders as columns, checkpoints as rows, one result mark per cell, with a legend;
     tables scroll inside their container and become stacked cards at phone width, like the comparison table;
   - a "Details to ask" list (the `needs_detail` items, most decisive first) with a button per item that puts the
     question into the chat box, so the partner can send it to the customer or answer it straight away;
   - the line "Indicative only. Not a sanction. The lender makes the final decision."
3. **Before a recommendation** the tab still works: it shows the checkpoints that apply to the loan type and
   profile so far, with the customer details given, and "Find suitable banks to compare lenders" in place of the
   lender view. With no loan case in the chat, the tab says so and the header button is hidden.
4. **It updates live.** A new answer, a typed detail stored in case memory, an edited question or a new
   recommendation refreshes the tab's results (recomputed by the server, never patched in the browser). The tab
   remembers the last lender picked per chat.
5. **From the result:** the recommendation gets one link line, "Open the checklist (14 of 18 met, 2 details
   needed)", that opens the tab. In the "Missing information" section, the `needs_detail` items appear as today's
   missing items do, phrased as what to ask the customer.
6. **From chat questions** about the active case: "what is still pending?", "which checkpoints fail for HDFC?",
   "is this customer OK on CIBIL for Bajaj?" are answered from the checklist, deterministically, without a search,
   with a link to open the tab. A question about one lender's rule ("what is ICICI's maximum FOIR for LAP?") is still
   answered from approved facts first, as today.
7. **API:** `GET /api/conversations/{id}/cases/{case_id}/checklist?lender=` returns the results (owner only, like
   the other case routes; refused for another user's chat). The tab reads only this route.

**Where admins see it.**
1. A "Checklist coverage" view in the Admin console: lender x loan type x checkpoint, showing which checkpoints each
   lender's loaded rules cover, with the source and its date. This is the to-do list for the data team.
2. Fact templates (CSV columns and allowed values) for each new kind of fact, so they import through the existing
   policy-facts approval flow.

**Details given later.** A detail typed in the chat after the questions ("the salary comes in cash", "the property
is rented") is stored in loan-case memory like any typed detail, replaces the earlier answer (which stays in the case
history), and the checklist and the recommendation are recomputed.

---

## 3a. The new question flow: the 21 checkpoints for every loan type

The question-by-question intake in New Chat (`app/rag/questionnaire.py`, and the dedicated intakes in
`app/rag/car_intake.py` and `app/rag/equipment.py`) is replaced by one flow built on the 21 checkpoints, for every
loan type. The questions are asked in checkpoint order, grouped under a small heading per checkpoint ("6 of 21 ·
CIBIL criteria"), and only the questions that apply to the loan type and profile are asked (section 3,
Applicability). Every applicable question is required, as today.

**Three things carry over from the old flow, or the app breaks:**
1. **The figures the formulas need.** The checkpoints say what lenders check; FOIR, eligibility, EMI and LTV still
   need the loan amount, the income and the property or asset value. They are asked under the checkpoint they serve
   (amount under 3, income under 7 and 8, value under 19).
2. **The question keys.** Where a checkpoint asks what an old question asked, it keeps the old key (`profile`, `age`,
   `cibil`, `overdue`, `settled`, `existing_emi`, `pin`, `prop_pin`, `net_salary`, `salary_mode`,
   `business_years`, `prop_type`, `legal_cat`, `agreement_value`, `market_value` ...), so the rules engine,
   `case_memory.py`, `case_sheet.py`, `profile.py`, red flags and every saved chat keep working. New keys only for
   new details.
3. **Loan-specific details the rules or reports use** (home-loan purpose, possession and RERA; car new/used and
   vehicle cost; Construction Equipment asset details for its credit report; Education course and co-applicant
   income; LRD rent and tenant; Construction Finance project figures). Each is filed under the checkpoint it serves
   (3 Loan type, 18 Property/asset type, 19 Value/LTV, 7 Income) and asked only for that loan.

**The questions, by checkpoint** (existing key in `code`, new key in *italics*; customer-side only):

| # | Asked for | Questions |
|---|---|---|
| 1 | all | Customer profile `profile` |
| 2 | all | Age `age`; loan tenure wanted *`tenure_wanted`* (also for age at maturity) |
| 3 | all | Loan type `loan_type`; amount `loan_amount`; the loan's purpose or sub-type where it has one (`hl_purpose`, car new/used, `other_kind` ...) |
| 4 | all | Residence PIN `pin`; property PIN `prop_pin` (secured); business or office PIN *`biz_pin`* (self-employed) |
| 5 | all | Which have ownership proof: residence, business premises, the financed asset, none *`ownership_proof`* |
| 6 | all | CIBIL `cibil`; overdue now `overdue`; overdue instances in the last 6 months *`overdue_6m`*; highest DPD in them *`max_dpd_6m`*; credit enquiries in 6 months *`enquiries_6m`*; settled or written off `settled` |
| 7 | all | Existing EMIs `existing_emi`; credit card payments a month *`card_dues`*; income: net and gross salary `net_salary`, `gross_salary` (salaried), or the figure for the method chosen in 8 (self-employed) |
| 8 | self-employed | How income will be shown: ITR, bank statement (banking surrogate), GST returns (GST surrogate), other *`income_method`*; then that method's figure (`itr_income`, `turnover`, `gst_turnover_12m`, average bank balance *`abb`*) |
| 9 | business, working capital, LAP, machinery | Facility wanted: term loan, cash credit, overdraft *`facility`* |
| 10 | (not asked) | Interest rate is a lender term: shown in the Checklist tab |
| 11 | all | (same answer as `tenure_wanted`); CC/OD renewal is a lender term |
| 12 | all | Loan insurance wanted: yes, no, as the lender requires *`insurance_wanted`* |
| 13 | salaried | Years in current job `current_job_years`; total experience `total_exp_years`; months of salary credits in the bank *`salary_credits`* |
| 14 | salaried | Salary paid by `salary_mode`: cash, IMPS, RTGS, NEFT, cheque |
| 15 | self-employed | Business vintage `business_years` |
| 16 | self-employed business | Constitution: proprietorship, partnership, LLP, private limited, other *`constitution`* |
| 17 | self-employed professional | Profession `profession`; registration *`registration`*; years of practice `practice_years`; yearly gross receipts *`gross_receipts`* |
| 18 | secured | Property or asset type `prop_type`; occupancy: self-occupied, rented, vacant *`occupancy`*; legal category `legal_cat`; for a home loan, possession `possession` and RERA `rera` |
| 19 | secured | Value: `agreement_value` (purchase) or `market_value` / `collateral_value`; own contribution `own_contribution` |
| 20 | personal loan | Employer `employer` (for an approved-company list); employer category: listed, unlisted, MNC, government, other *`employer_category`*; take-home salary `net_salary` |
| 21 | personal loan | Loan from a lending app to transfer, and its outstanding *`bt_app_loan`*; credit card balance or EMIs to transfer, and the amount *`bt_credit_card`* |

**Dropped** (no checkpoint uses them): urgency, builder name, designation, salary bank. Stage 0 lists every old
question with keep / move / drop for the user to approve before anything is removed. Customer name and mobile are a
Stage 0 decision (keep at the end for the case sheet, or drop).

**"Do Not Know" instead of a guess** (decided 2026-11-23). Partners often cannot answer some checkpoint questions on
the spot, and a required question with no honest way out invites a guess: a guessed "0 enquiries" gives a wrong
Policy Match, which is worse than no answer. So these questions offer **"Do Not Know"** as an answer: the same
option today's overdue, settled and legal-category questions already offer (`YND` in `app/rag/question_spec.py`),
and like the CIBIL question's "Not Checked":

| Question | Key |
|---|---|
| Overdue instances in the last 6 months | `overdue_6m` |
| Highest DPD in them | `max_dpd_6m` |
| Credit enquiries in the last 6 months | `enquiries_6m` |
| Months of salary credits in the bank | `salary_credits` |
| Ownership proof available | `ownership_proof` |
| Credit card payments a month | `card_dues` |
| Employer category (personal loans) | `employer_category` |

- "Do Not Know" is an answer, so the no-skip rule still holds and the flow moves on. It is shown as a chip with the
  other options (and accepted typed: "not known", "don't know", "pata nahi", "nahi pata", "NA" where NA is not a
  real option of that question).
- It is stored as its own value, never as 0, "No" or empty. A question answered "Do Not Know" is never counted as
  passing a lender rule: for a lender with a rule on it, the checkpoint is `needs_detail` and the lender is at best
  Conditional Match on that point (the rules engine's `unknown`, as for a CIBIL "Not Checked"). For a lender with no
  rule on it, it is `rule_not_loaded` as usual.
- The Checklist tab lists every "Do Not Know" answer under "Details to ask", phrased for the customer ("Ask for the
  last 6 months' credit report: enquiries and DPD"), and the recommendation's "Missing information" names them.
- A later typed detail ("enquiries are 2") replaces "Do Not Know" through `case_memory.py` and the checklist is
  recomputed.
- Red flags and formulas never treat "Do Not Know" as a number; a FOIR that needs `card_dues` uses `existing_emi`
  alone and says that card payments are not included.
- The "Needed to match lenders" questions (loan amount, income, CIBIL score, age, profile, property value) do not
  get "Do Not Know": without them no lender can be matched. (CIBIL keeps its existing "Not Checked".)
- Admins can see how often each question is answered "Do Not Know" (counts only, no case details) in the Checklist
  coverage view, to decide which questions partners need help with.

**Rules for the new flow**
- New keys get `kind_of` types, `validate` rules, unusual-answer confirmations and red flags like the old ones, and
  are added to `PERSONAL_KEYS` / `llm_safe_case` as appropriate (employer names are personal).
- The free-text intake ("Salaried, 32, 85k in hand, wants 40 lakh ...") and `case_memory.py` patterns fill the new
  keys too, so a partner who types a description is asked only what is still missing.
- **Old chats:** a chat started on the old flow still opens and its result still shows. If the partner continues it,
  the new flow asks only the new checkpoint questions that apply. Nothing is migrated or deleted.
- **Count:** the Stage 0 audit (`LOAN_CHECKLIST_AUDIT.md`) measured it: a salaried home loan goes from 28 questions to
  35 (to about 31 with the reductions in its section 4); other loan types gain 4 to 13.
- `MIN_COMMON` / `MIN_BY_LOAN` (the "Needed to match lenders" tag) follow the new keys; the tag still marks the
  questions the rules engine needs.

---

## 4. Constraints in this codebase

- `Program` fields are optional; a missing field means "no rule", never a default. New fields follow the same rule.
- `fact_programs.py` refuses facts that are ambiguous, slab-specific or third-party only. Keep that caution for new
  fact kinds; report what it refuses.
- Case details from chat go through `case_memory.py` patterns (deterministic, no model call). New details need
  patterns and tests in Hinglish and English, as the existing ones have.
- Personal details (`PERSONAL_KEYS`) never reach a model or a web query. Employer names, builder names and company
  lists are personal or commercial: treat them as such in `llm_safe_case`.
- Statuses: a lender's overall status still comes from `rules.evaluate` / `lender_eligibility`; the checklist must
  agree with it (a `not_met` checkpoint means the lender is Not Suitable). Write a test that fails if they ever
  disagree.
- Money is in rupees; parse with `eligibility.num` ("85 thousand", "1.2 cr", "45k"). Percentages and years as in
  the existing checks.
- The answer path streams (`chat.stream`, `workflow.stream_recommendation`): the checklist must be ready before the
  result event and must not slow it noticeably (measure; target under 50 ms for 50 lenders).
- Frontend: React in `frontend/src`; new text uses the screen's status names; check light, dark and 390 px width.

---

## 5. Stages

### Stage 0: Confirm and baseline (no product code)
- Re-read section 2 against the code and correct the table where it is wrong.
- List, per checkpoint, the new `Program` fields, fact kinds and customer details you propose, with types and
  allowed values (for example `facility_types: [TL, CC, OD]`, `valuation_basis: purchase|valuation|lower_of`,
  `foir_income_basis: gross|net`, `overdue_6m_max_count`, `overdue_max_dpd`, `enquiries_6m_max`,
  `ownership_proof_required`, `ownership_docs_accepted`, `constitutions_allowed`, `qualifications_accepted`,
  `min_gross_receipts`, `min_salary_credits`, `occupancy_allowed`, `employer_categories`, `approved_company_list`,
  `bt_app_loans`, `bt_credit_card`, `insurance`, `renewal_months`, `roi_min/roi_max`, `tenure_min/tenure_max`).
- List every old question (questionnaire, car intake, Construction Equipment intake) with keep / move to checkpoint
  N / drop, and the new question count per loan type and profile.
- Ask the user, in one message: approve that list; keep customer name and mobile or drop them; the wording of each
  new question and its answer options; whether the Checklist tab's "Compare lenders" view shows all lenders checked
  or the top 5; whether partners see
  `rule_not_loaded` rows or only a count; whether the Checklist tab opens by itself after a recommendation or only
  from its button; the PL approved-company list source and owner. Show a rough sketch of the tab (text is fine).
- Run the non-golden test suites (unit and integration, `tests/system`, `tests/e2e`) and record the baseline.

### Stage 1: Checkpoint registry and evaluator, in shadow mode
- `app/rag/checklist.py`: the 21 checkpoints (id, name, applicability, customer fields, lender fields, evaluator,
  question to ask), and `evaluate_checklist(case, program) -> list[CheckResult]`.
- Reuse `rules.evaluate` results for the checkpoints it already checks; do not duplicate their logic.
- With `LOAN_CHECKLIST=shadow`, compute the checklist for every recommendation and log counts only (no case
  details), so it can be compared with production behaviour before anyone sees it.
- Tests: one per checkpoint for each result kind it can give; the agreement test with `rules.evaluate`.

### Stage 2: Lender rule data for the new checkpoints
- Add the agreed optional fields to `Program` and the agreed fact kinds to `policy_facts.FACTS` (with operators,
  units and CSV templates), and teach `fact_programs.py` to build them under the same caution rules.
- Formula additions in the formula code, labelled as assumptions where they are: age at loan maturity (age + tenure),
  FOIR on gross or net income as the lender states, LTV on the purchase price, the valuation or the lower of the two.
- Update the sample lenders in `tests/fixtures/policies/` (fictitious, marked SAMPLE) so every checkpoint has test
  data; never put real lender data in fixtures.

### Stage 3: The new question flow (section 3a), behind the flag
- With `LOAN_CHECKLIST=on`, New Chat asks the checkpoint questions for every loan type instead of the old sets; with
  it off, the old flow is unchanged. Both flows share the same keys, so switching the flag never breaks a chat.
- The checkpoint headings, the new keys with their validation, confirmations, red flags and privacy handling, the
  updated "Needed to match lenders" tag, and the free-text intake and `case_memory.py` patterns for the new details
  ("salary comes in cash", "proprietorship", "CA with 3 years' practice", "property is rented", "wants an OD",
  "credit card balance transfer"), in English and Hinglish.
- Old chats: opening, showing and continuing them (section 3a).
- "Do Not Know" for the questions in section 3a's table: chip, typed forms (English and Hinglish), storage, and its
  effect (`needs_detail`, never a pass; never a number in formulas or red flags).
- Tests: the question order and applicability for every loan type and profile; each new key's validation; for each
  "Do Not Know" question, a lender with a rule on it is never Policy Match on that point and the item appears under
  "Details to ask"; that
  every loan type still reaches a recommendation with the same lender results for the same answers as the old flow
  (run the existing questionnaire and golden-case fixtures through both flows, without the live model); the
  existing intake tests (`test_questionnaire.py`, car and CE intake tests) updated, not deleted.
- Remove the old question sets only after the user has seen the new flow on screen and agreed.

### Stage 4: The start-screen card and the Checklist tab in New Chat
- The "Loan checklist" card below the Ask anything box, starting the same flow as the loan-type chips, at laptop,
  tablet and phone widths.
- The checklist route (section 3, point 7) with ownership checks and integration tests.
- The Case sheet | Checklist panel, the header button with its count, the lender picker, the "Compare lenders"
  view, "Details to ask" with its put-in-the-chat-box buttons, the phone bottom sheet, and live refresh, with
  `LOAN_CHECKLIST=on`. With the flag off, the header, the panel and the result look exactly as before.
- The one-line link from the recommendation and the "Missing information" items.
- Deterministic answers to checklist questions about the active case (section 3, point 6), with the case tag and a
  link to the tab.
- The typed-profile answer (`profile.py`) links to the same tab; its 7-section layout stays.
- Check the tab in light and dark themes and at 390 px; keyboard access (tabs as a `tablist`, arrow keys, focus
  kept when the panel opens and closes) and screen-reader labels for every result mark.

### Stage 5: AI Intelligence layer
- `bands.py` uses checklist results (a lender with a `needs_detail` on a deciding checkpoint is Conditional).
- `validator.py` checks that an answer's claims about a checkpoint ("meets the FOIR limit") match the checklist.
- Admin Response Instructions can format the checklist (order, compact or full), never change its results.

### Stage 6: Admin console
- "Checklist coverage" matrix with filters (lender, loan type, checkpoint, source age), and an export.
- Fact templates for the new fact kinds in the existing import screen; approvals as today.

### Stage 7: Tests, documents and release plan
- Unit tests for every checkpoint and applicability rule; integration tests over HTTP for the result and chat
  answers; a system test with the real server; E2E tests for the start-screen card (a case begun from it reaching
  a recommendation), the Checklist tab (opening it from the header and from
  the result link, switching lenders, "Compare lenders", a "Details to ask" item answered in the chat and the tab
  refreshing, the bottom sheet at phone width, another partner's chat refused) by extending `tests/e2e/`.
- README section and an operator note for the data team (what to load, in what format, who approves).
- A release plan: shadow in production first, compare, then on. Golden tests only with the user's OK.

---

## 6. Wording on screen

- Plain, short and specific: "CIBIL 720 meets HDFC's minimum of 700", not "CIBIL criteria satisfied".
- Name the rule's source date: "HDFC rule, approved 12 Oct 2026".
- Never say "eligible" for a lender whose rules are partly loaded: "Meets every loaded rule; 6 checkpoints have no
  rule loaded for this lender."
- `needs_detail` says what to ask, in the partner's words: "Ask how the salary is paid (cash, bank transfer)".
- Keep "Indicative only. Not a sanction. The lender makes the final decision." on every checklist.

---

## 7. Final acceptance

- With `LOAN_CHECKLIST=off`, every existing test passes unchanged, answers are byte-for-byte the same and the chat
  header shows no Checklist button and the start screen shows its three cards only.
- With it on, the recommendation's text is unchanged apart from the one link line; everything else is in the tab.
- For the three sample home-loan customers used in UAT (strong salaried, CIBIL 560, stretched income), the checklist
  agrees with the lender status for every lender, and each `not_met` row names the same reason as the comparison.
- A checkpoint with no loaded rule is never shown as met or failed.
- A "Do Not Know" answer never produces a Policy Match on that point, and always appears under "Details to ask".
- No model call is added; the token use of a recommendation is unchanged.
- The full non-golden test run passes (unit, integration, system, E2E), and the new tests cover every checkpoint.
- Report: what was built per stage, the data the lenders still lack per checkpoint (from the coverage view), and
  the open decisions.

---

## 8. The 21 checkpoints (the standard framework)

**Common to all loan categories**
1. **Customer profile**: which applicants are eligible: salaried, self-employed business owners, self-employed
   professionals.
2. **Age**: is 21 to 65 eligible; the minimum age at application and the maximum age at loan maturity.
3. **Loan type**: the loan categories the lender offers, and which one suits the customer's funding need.
4. **Location and PIN code**: the locations and PIN codes covered; whether separate limits apply to the residence,
   workplace, business premises or property.
5. **Ownership proof**: whether proof of ownership is required for the residence, business premises or financed
   asset; the documents accepted; whether the case can be considered without it.
6. **CIBIL criteria**: the accepted score range and minimum score; in the last six months, how many overdue instances
   are allowed, the maximum days past due (DPD) per instance, and how many credit enquiries are permitted.
7. **EMIs and obligations**: which existing EMIs and other monthly obligations count in the fixed
   obligation-to-income ratio (FOIR); the maximum FOIR; gross or net monthly income.
8. **Financial eligibility**: the assessment methods accepted: income tax return (ITR), bank statement (banking
   surrogate), GST returns (GST surrogate), or another cash-flow or field assessment program.
9. **Facility type**: term loan (TL), cash credit (CC) or overdraft (OD).
10. **Interest rate**: the minimum and maximum annual interest rates for the product.
11. **Tenure**: the minimum and maximum repayment tenures; for CC or OD, the renewal period.
12. **Insurance**: compulsory, optional or not required; the premium, and how it is collected.

**Salaried applicants (every applicable loan category)**
13. **Employment history**: the minimum tenure with the current employer; whether three consecutive monthly salary
    credits are enough or more are needed.
14. **Salary payment mode**: whether salary paid in cash, IMPS, RTGS or NEFT is accepted, and the proof for each.

**Self-employed applicants (every applicable loan category)**
15. **Business history**: the minimum business vintage; whether a business just over one year old is eligible.
16. **Business constitution**: which structures are eligible: sole proprietorship, partnership firm, LLP, private
    limited company.
17. **Professional qualifications and receipts**: for self-employed professionals, the degrees and professional
    registrations accepted, the minimum annual gross professional receipts, and the documents that verify them.

**Secured loans**
18. **Property type**: the collateral accepted: residential, commercial, industrial, mixed-use or open plots; whether
    self-occupied, rented and vacant properties are eligible.
19. **Loan-to-value ratio (LTV)**: the maximum LTV per property or asset type, and the value it is calculated on:
    the purchase price, the lender's valuation, or the lower of the two.

**Personal loans (PL)**
20. **Employer category and salary**: whether employees of listed and unlisted companies are accepted; whether the
    employer must be on the lender's approved company list; the minimum monthly take-home salary per employer
    category.
21. **Balance transfer (BT)**: whether a personal loan can take over a loan from a lending app; whether it can
    transfer credit card balances or credit card EMIs; the conditions for each.
