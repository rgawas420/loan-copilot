# 9paisa Loan Copilot: four business loan types in New Chat (staged build prompt)

Act as a principal SaaS architect, senior full-stack developer, AI/RAG engineer and Indian MSME / project credit
expert, working in the existing 9paisa Loan Copilot repo (FastAPI + React, branch `byok`).

Add four loan types to New Chat. Each one gets its own intake built from the partner's 15 questions in section 8:

| # | Loan type | Status today |
|---|---|---|
| A | **Project Finance** (new venture, expansion or modernisation) | new; not the real-estate "Construction Finance" |
| B | **Industrial machinery finance or refinance** (new, used, refinance, takeover) | "Machinery Loan" exists with 15 older questions (`MACH` in `app/rag/questionnaire.py`) |
| C | **Medical equipment finance** | new in New Chat; Document Chat has a "medical" formula profile |
| D | **MSME / SME loans, CGTMSE** (term loan, CC/OD, enhancement, takeover) | new in New Chat; Document Chat has an "msme" formula profile |

This is an upgrade, not a new application. Build it into what exists: the questionnaire, case sheet and case memory,
the rules engine and lender policy data, the formula code, red flags, the recommendation and its answer layout,
the RM lists, and the 21-point checklist. Work one stage at a time. After each stage, stop and report what changed,
the test results and anything you found. Do not start the next stage until the user says so.

---

## 1. Rules that cannot be broken

**Accuracy**
- The rules engine decides; the model explains. A lender's result for these loans comes from code comparing the
  case with that lender's loaded rules. No lender has rules for these four products today, so the honest result is
  "Unverified / lender rule not loaded", never a match invented from general knowledge.
- Figures (DSCR, break-even, promoter contribution, LTV, LTC, FOIR, EMI, drawing power, funding gap) come from the
  formula code (`app/rag/calc_masters.py`, `app/rag/products.py`, `app/rag/eligibility.py`, `app/rag/formulas.py`),
  never from the model. Illustrative defaults are labelled "illustrative, not a lender rule", as `products.py` does.
- Unknown stays unknown. An answer not given is never assumed (no EMIs given is not zero; no valuation is not the
  invoice price). "Do Not Know" is stored as its own value and is never a pass or a number.
- A promoter or margin shortfall is a funding gap, never a higher loan (decided 2026-11-01). LTV is never applied to
  an unsecured facility; LTC only to project costs.
- CGTMSE: the app may say a case *looks eligible to be screened* for cover (micro / small enterprise, credit facility
  within the scheme ceiling, no collateral asked). Whether cover is given is the lender's and CGTMSE's decision; the
  scheme ceiling and fee are an approved fact or a labelled assumption, never typed into code as a current rule.
- Red flags are market norms (`app/rag/case_flags.py`), never lender rules.

**Process**
- Do not run golden tests, golden seeds or the release gate without the user's explicit OK (a full run costs about
  Rs 420 and 1.5 hours).
- Do not deploy, change a server `.env`, or touch production data without the user's explicit OK.
- Do not commit unless asked. Check `git status` first and leave unrelated changes alone.
- Add no new model call to the answer path without asking first (Rs 50,000/month cap; per-user token allowance).
  The intake, red flags and figures cost no tokens.
- Every behaviour change sits behind `NEW_LOAN_TYPES=off|on` (default `off`). With it off, the loan-type chips,
  questions, answers and API responses are exactly as before, including the old Machinery Loan questions.

**Decisions the user already made: do not reopen or undo these**
- Every intake question is mandatory: no skips, unusual answers are confirmed, red flags are raised (2026-11-04).
- Screen status names: Policy Match, Conditional Match, Not Suitable, Unverified (`app/rag/state.py`, stored values
  unchanged).
- Customer-case answers keep the approved 7-section layout with the "UM codes" heading (`app/rag/profile.py`).
  Construction Equipment keeps its own 8-section credit report (`app/rag/equipment.py`).
- The case sheet stays separate from loan-case memory (`app/rag/case_sheet.py` keeps them in step).
- A conflicting typed value replaces the old one and the answer says so; the old value stays in the case history.
- Lender facts are approved only by admins. Sources and file names are shown to admins only.
- Personal and commercial names (promoters, borrower entity, supplier, customers/buyers, lenders of existing loans,
  hospitals) are in `PERSONAL_KEYS` and never reach a model or a web query.
- Document Chat stays separate.

---

## 2. What already exists: reuse it

| Need | Use this |
|---|---|
| Question model | `app/rag/question_spec.py` (`Q`, `Qs`, `YND`); `app/rag/questionnaire.py` (`LOAN_TYPES`, `CASE_LOAN_TYPES`, modules, `kind_of`, `validate`, `_check`, `AMOUNT_RANGE`, `MIN_BY_LOAN`, `PERSONAL_KEYS`, `NAME_KEYS`) |
| A dedicated intake | `app/rag/car_intake.py` (own order, own readiness), `app/rag/equipment.py` (CE report) |
| 21-point checklist flow | `app/rag/checklist_flow.py`, `app/rag/checklist.py` (`ASSET_LOANS`, `FACILITY_LOANS`, applicability) behind `LOAN_CHECKLIST` |
| Typed details in chat | `app/rag/case_memory.py`, `app/services/loan_cases.py`, `app/rag/case_sheet.py` |
| Formula profiles | `app/rag/products.py` `PROFILES`: `machinery`, `medical`, `msme`, `wc`, `builder` (Document Chat today) |
| Indicative defaults | `app/rag/eligibility.py` (per-loan FOIR / rate / tenure illustrations) |
| Lender rules | `app/rag/policies.py` `Program`, `app/rag/rules.py`, `app/services/policy_facts.py`, `app/services/fact_programs.py`, `app/rag/lender_params.py` |
| Red flags | `app/rag/case_flags.py` |
| Answer layout | `app/rag/profile.py` (7 sections), `app/rag/workflow.py`, `app/rag/chat.py` |
| Documents list | `app/services/doc_checklist.py` |
| RM lists | `app/rag/bankers.py`, `app/services/banker_directory.py` ("Type of Loan" column) |
| Report blueprints | `app/rag/report_patterns.py` (families; off in production) |
| Frontend | `frontend/src/components/ChatView.jsx` (loan-type chips), `CaseSheet.jsx`, `frontend/src/format.js` |

---

## 3. What to build

**Loan types.** Four entries in the case questionnaire's loan-type list, with screen names agreed in Stage 0.
Proposed: "Project Finance", "Machinery Loan" (kept as the key that lender data, the checklist and Document Chat
already use, with the new question set replacing `MACH`), "Medical Equipment Loan", "MSME Loan (CGTMSE)". "Construction
Finance" stays for real-estate developers; "Business Loan" stays for unsecured business loans.

**Questions.** The partner's 15 questions per loan (section 8) are the intake, in that order, under a small heading
per question ("5 of 15 · Project cost"). Many of them ask several things at once. A question that feeds a formula,
a rule or a red flag is split into one answer per figure or choice, with its own key, type and validation; a part
that is description only is one text answer. Stage 0 lists the split for the user to approve. Rules:
- Branching follows the question's own words: "For a purchase…", "For refinance…", "For a takeover…", "If the site
  is leased…", "For refurbished equipment…", "For working capital…" are asked only for that case.
- The common questions (`COMMON`) are not asked twice: where a section 8 question asks the CIBIL, existing EMIs, the
  PIN or the loan amount, it keeps the existing key (`cibil`, `existing_emi`, `pin`, `loan_amount`, `biz_pin`,
  `business_years`, `constitution`, `turnover`, `net_profit`, `abb`, `enquiries_6m`, `overdue_6m`, `bounces_6m` ...),
  so the rules engine, case memory, the case sheet, red flags and saved chats keep working.
- The borrower is often an entity. Age and CIBIL are the main promoter's; the question text says so. `profile` is
  set from the loan type where it is certain (MSME, Project Finance, Machinery: Self-Employed Business) and asked
  only where it is not (Medical: a practitioner is a Self-Employed Professional, a hospital or diagnostic centre a
  business).
- "Do Not Know" (the `YND` / `_dk` pattern) only where a partner genuinely may not know on the spot (enquiries,
  overdue instances, valuation, residual life, subsidy received, CGTMSE in an old sanction). Never for the loan
  amount, the cost, the promoter contribution, income or CIBIL ("Not Checked" stays).
- Document availability questions (A15, B10, D15, C13) are a checklist of choices (available / pending / not
  available per document), feeding the "Missing information" section and the documents list.
- Unusual-answer confirmations, as today: promoter contribution under 15-25% of project cost, lease tenure left
  shorter than the loan tenure, a used machine older than its residual life, a quote far from the loan amount,
  receivables over 90 days, CC/OD utilisation over 90%, monthly figures typed as yearly.
- `AMOUNT_RANGE` and `MIN_BY_LOAN` ("Needed to match lenders") per new type.

**Free text and typed details.** A partner who types a description ("MSME, Udyam micro, wants 40 lakh CC, turnover
2.1 cr, CGTMSE") is asked only what is missing: the intake reader and `case_memory.py` patterns fill the new keys,
in English and Hinglish, and route the case to the right loan type ("machine refinance", "takeover of machinery
loan", "CT scan", "MRI", "dialysis", "Udyam", "CGTMSE", "DPR", "project cost", "IDC").

**Figures** (code only, every one labelled with its inputs):
- Project Finance: total project cost by head; means of finance (term loan, promoter contribution, subsidy,
  unsecured loans) and the funding gap; promoter contribution share and what is still to come; DSCR from projected
  cash flow (minimum and average, when projections are given); break-even capacity utilisation; months to first
  revenue and the moratorium they imply; debt-equity ratio. A new `products.py` profile "project" (LTC, DSCR,
  promoter share) next to "builder", not replacing it.
- Machinery: eligible asset value (invoice ex-GST, GST financed or not, valuation haircut), LTV, margin and funding
  gap, the machine's age at loan maturity against its residual life, refinance/takeover amount = foreclosure +
  top-up, EMI headroom (FOIR / DSCR) from turnover, profit and existing EMIs.
- Medical: eligible equipment value, margin, the instalment from projected procedures (volume x fee − consumables,
  staff, maintenance), months to cover the instalment, DSCR proxy from receipts.
- MSME: term loan on cost less promoter margin; working capital by the turnover method (20% of projected turnover),
  drawing power (stock + debtors − creditors, with margins) and the holding-period method from the days given;
  enhancement / takeover against existing limits; FOIR / DSCR from turnover and profit; CGTMSE screen (enterprise
  class, facility within the ceiling, collateral-free asked).

**Red flags** (`case_flags.py`, market norms): approvals pending that block start or COD; lease shorter than the loan;
promoter contribution not yet brought in; subsidy expected but not received counted as funding; no purchase orders
for projected sales; break-even above about 70% utilisation; refinance with no invoice or payment proof; a machine
already charged to another lender; used/refurbished equipment with no valuation or residual life; practitioner with
no registration; CC/OD over-utilised or excess drawings; receivables overdue; cheque returns, overdues or many
enquiries in 6 months; an existing CGTMSE cover on the same facility.

**The answer.** The normal recommendation in the approved 7-section layout, with the figures above in its
financial section and "lender rule not loaded" where the app has no rule. The documents section uses the
loan's own document list. A Construction Equipment-style credit report per loan type is not in this plan; Stage 0
asks whether to add one later.

**Lender data and RM lists.** The product names lenders and RM lists use for these loans are mapped to the four
types (e.g. "Machinery", "MSME", "CGTMSE", "Medical Equipment", "Project Loan"), so the banker table, approved facts
and `lender_params` sets find them. Fact templates for the new rule kinds (minimum DSCR, minimum promoter share,
maximum LTV per asset condition, maximum machine age at maturity, CGTMSE accepted, Udyam class) go through the
existing approval flow.

**21-point checklist.** With `LOAN_CHECKLIST=on`, the new questions are filed under the checkpoints they serve, and
`checklist.py` applicability includes the new types (asset and facility loans).

---

## 4. Constraints in this codebase

- Saved chats: a Machinery Loan case started on the old questions still opens, shows its result and, if continued,
  is asked only the new questions it has not answered. Nothing is migrated or deleted.
- `Program` fields are optional; a missing field means "no rule", never a default.
- Money in rupees, parsed with `eligibility.num` ("85 thousand", "1.2 cr", "45k"); percentages and days as in the
  existing checks; PIN codes through `kind_of`.
- Case details from chat go through `case_memory.py` patterns (deterministic, no model call), with tests in English
  and Hinglish.
- Frontend text uses the screen names; check light, dark and 390 px.

---

## 5. Stages

### Stage 0: Audit and decisions (no product code)
- Find every place a loan type is listed or matched (questionnaire, chips, case memory, entity and spelling routing,
  profile words, eligibility defaults, checklist applicability, doc checklist, RM-list types, report-pattern
  families, Document Chat profiles, policy facts, tests) and list what each new type needs there.
- Split each of the 60 questions into keys: key, existing or new, type, options, when it is asked, "Do Not Know"
  or not, needed to match lenders or not. Count the questions per loan and branch.
- Write `NEW_LOAN_TYPES_AUDIT.md`. Ask the user, in one message: the screen names; Machinery Loan replaced or a
  separate type; the split and the count; the CGTMSE wording; a credit report per type now or later; whether the
  partner sees the 15 headings.
- Run the non-golden suites and record the baseline.

### Stage 1: Loan types and question sets, behind the flag
- The four modules, the branching, keys, types, validation, confirmations, `AMOUNT_RANGE`, `MIN_BY_LOAN`,
  `PERSONAL_KEYS`, `NAME_KEYS`, progress headings; the loan-type chips with the flag on.
- Tests: question order and branching for every type and branch; each new key's validation and confirmation;
  flag off = old behaviour byte for byte.

### Stage 2: Free text, case memory and routing
- Intake reader and `case_memory.py` patterns, loan-type detection words, the case sheet labels, saved-chat
  continuation. Tests in English and Hinglish.

### Stage 3: Figures and red flags
- `products.py` "project" profile; the calculations of section 3 through the existing formula code; red flags.
- Tests with hand-worked examples for every figure; missing inputs never filled in.

### Stage 4: The answer, lender data and RM lists
- The financial section and documents list in the 7-section answer; loan-type mapping for facts, `lender_params`
  and the RM lists; fact templates; checklist filing and applicability.
- Tests: a full case per type reaches a recommendation without the live model; "lender rule not loaded" where it
  should be; the banker table for each type.

### Stage 5: Tests, documents and release plan
- Integration and system tests over HTTP, an E2E test per loan type (chip to recommendation), README section and a
  release note (flag off in production first, then on). Golden tests only with the user's OK.

---

## 6. Wording on screen

- Plain and specific: "Promoter contribution ₹1.2 crore is 18% of the ₹6.6 crore project cost", not "contribution
  adequate".
- Never "eligible for CGTMSE": "Looks eligible to be screened for CGTMSE cover; the lender applies for it."
- Keep "Indicative only. Not a sanction. The lender makes the final decision." on every result.

---

## 7. Final acceptance

- With `NEW_LOAN_TYPES=off`, every existing test passes unchanged and the chips and questions are as before.
- With it on, each type reaches a recommendation from its questions and from a typed description; every figure
  comes from code and names its inputs; no lender is shown as a match without a loaded rule.
- No model call added; the full non-golden test run passes.

---

## 8. The partner's questions (the source for every intake)

### A. Project Finance
1. What will the project produce or deliver, and is it a new venture, an expansion, or a modernisation?
2. Which entity will borrow, who are the promoters, and what similar projects have they completed?
3. Where is the project located, what is its PIN code, and is the site owned or leased?
4. If the site is leased, how much lease tenure remains, and what renewal rights does the borrower have?
5. What is the total project cost, including land, civil works, equipment, contingency, and interest during construction?
6. How much term funding and initial working capital are needed, and when is the first disbursement due?
7. How much have the promoters already contributed in land and cash, and when will they bring in the balance?
8. Which subsidies, grants, or other funding sources are expected, and how much has actually been received?
9. Which approvals are in place, and which pending permissions could delay construction or commercial operations?
10. How much work is complete, what remains to be spent, and when will the project start earning revenue?
11. Which customers will buy the output, and what orders, purchase agreements, or other evidence supports projected sales?
12. At what capacity utilisation will the project break even, and when does the promoter expect to reach it?
13. How much cash will remain for loan repayments after operating costs, and can it cover repayments if sales start late?
14. What existing loans, guarantees, or overdues do the borrower and promoters have, and what security is already pledged?
15. Are the detailed project report, cost estimates, projected cash flows, financial statements, and promoter contribution proofs available?

### B. Industrial machinery finance or refinance
1. Is the request for a new machine, a used machine, refinance of an owned machine, or takeover of an existing machinery loan?
2. How much funding is required, for what purpose, and over what repayment tenure?
3. What does the business manufacture, what is its legal structure, and how long has it been operating?
4. What is the factory PIN code, and are the installation premises owned or leased?
5. What are the machine's make, model, capacity, manufacture year, and country of origin?
6. For a purchase, who is the supplier, and what is the quoted cost including taxes, freight, duty, and installation?
7. How much advance has been paid, what further amount will the customer contribute, and when is the supplier payment due?
8. For expansion or replacement, what extra output or monthly savings will the machine generate, and what supports that estimate?
9. For used or owned machinery, what are its condition, operating hours, remaining useful life, and independent valuation?
10. For refinance, do the purchase invoice, payment proof, fixed asset register, and machine serial number establish ownership?
11. Is the machine covered by an existing machinery loan or a bank's charge over the business's fixed assets?
12. For a takeover, who is the current lender, what is the foreclosure amount, and how much additional cash is required?
13. What were the turnover and net profit in the last two financial years, and what monthly receipts appear in the business bank accounts?
14. What are the existing monthly EMIs and CC/OD utilisation, and what additional EMI can the business service?
15. What are the promoters' CIBIL scores, and were there any overdue payments, EMI bounces, or credit enquiries in the last six months?

### C. Medical equipment finance
1. Who will borrow and own the equipment: an individual practitioner, clinic, diagnostic centre, or hospital?
2. What are the lead practitioner's qualification, registration status, specialty, and years of practice?
3. Where will the equipment be installed, what is the PIN code, and are the premises owned or leased?
4. Which equipment is required, what is its make and model, and is it new, refurbished, or imported?
5. Is it for a new facility, a replacement, or an additional service, and when will it become operational?
6. Who is the supplier, and what is the itemised cost including taxes, accessories, installation, and site preparation?
7. How much will the borrower contribute, what loan amount and tenure are required, and when is payment due?
8. For refurbished equipment, what are its age, service history, warranty, remaining useful life, and valuation?
9. Which site preparations, qualified operators, or equipment-specific approvals are needed, and what is still pending?
10. How many patients, tests, or procedures are expected each month, and what current volumes or referrals support that estimate?
11. What fee will the clinic collect per procedure, and what are the consumable, staffing, and maintenance costs?
12. Who will pay for the service (patients, hospitals, insurers, or other partners), and how long do collections usually take?
13. What were the gross professional receipts and net income in each of the last two years, and are ITRs and bank statements available?
14. What existing loans or equipment leases does the borrower service, and how much is available monthly for the new instalment?
15. What are the applicants' CIBIL scores, and were there any overdue payments, EMI bounces, or credit enquiries in the last six months?

### D. MSME and SME loans, CGTMSE
1. What activity does the enterprise carry out, and what micro, small, or medium classification appears on its latest Udyam certificate?
2. What is the business constitution, who are the owners or promoters, and how long has the enterprise operated?
3. Where are the registered office and operating unit, what are their PIN codes, and are the premises owned or rented?
4. How much funding is required, for what specific purpose, and by when?
5. Does the business need a term loan, CC/OD, or both, and is the request for fresh funding, enhancement, or takeover?
6. For a term loan, what assets will be purchased, what do the quotations total, and how much will the promoter contribute?
7. For working capital, how many days does the business hold stock, wait for customer payments, and receive credit from suppliers?
8. What are the current stock, receivables, and supplier dues, and how much of the receivables is overdue?
9. What were the turnover and net profit in each of the last two financial years, and what are current-year sales as per GST returns, if applicable?
10. What average monthly business credits and average balances do the last six months' bank statements show?
11. Which lenders currently fund the business, and what are the sanctioned limits, outstanding balances, monthly EMIs, and CC/OD utilisation?
12. Does any existing sanction letter mention CGTMSE cover, and if so, for which lender, facility, and amount?
13. Which business assets are already charged, and is the customer seeking funding without additional collateral?
14. What are the promoters' CIBIL scores, and has the enterprise had overdues, cheque returns, or excess drawings in the last six months?
15. Are the Udyam certificate, financials, ITRs, applicable GST returns, bank statements, and existing sanction letters available for lender review?
