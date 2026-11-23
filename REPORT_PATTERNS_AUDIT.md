# Report patterns: Stage 0 audit

What this covers: an audit of `data/Sample question and answer.pdf` (107 example cases) for the plan in
[REPORT_PATTERNS_PROMPT.md](REPORT_PATTERNS_PROMPT.md). It was done on 2026-11-23. No app code changed.

How it was made: the PDF text was read with pymupdf 1.28. It was split at each "Case no. N" heading, and each case at
its "Answer" heading, into a private working copy. That copy is outside the repo and was not committed. Counts come
from pattern matching on that text and were checked by reading sample cases.

This file holds totals only. It contains no customer, business or banker names, no phone numbers and no figures from
the cases. Every count from pattern matching is an estimate, accurate to a few cases either way.

---

## 1. The material

| | |
|---|---|
| Cases | 107, numbered 1–107 with none missing or repeated; every case has a question and an answer |
| Pages | 424 (about 4 pages a case) |
| Answer length | median **about 1,500 tokens** (860 words), range 730–3,350 tokens, total about 173,000 tokens |
| Question length | median about 220 tokens |
| Question style | 73 short forms of labelled fields (loan type, amount, location, profile, CIBIL, obligations…). 34 "scenario" cases with a headline naming the problems (for example "Proprietorship + GST Mismatch + Banking Bounces"), written to test difficult situations |
| Partner's request | usually "calculate financial eligibility and suggest bank, RM name and contact number" |
| Repeated wording | no sentence appears in 5 or more answers. The answers are written for each case, not from a template |
| Cut-off answers | none: every answer ends in a complete sentence |

## 2. Cases per loan type, mapped to the app's loan types

`app/rag/questionnaire.py` LOAN_TYPES is the reference.

| App loan type | Cases | Of which balance transfer / top-up | Notes |
|---|---|---|---|
| Business Loan (unsecured) | 24 | 7 | Includes 6 scenario cases (kirana, brokerage, transport, restaurant, facility management, distribution) and 2 with an added OD |
| Education Loan | 17 | 1 | 8 domestic, 9 abroad |
| LAP | 13 | 3 | Includes school property, commercial LAP, a loan against an industrial plot with construction, and "BL or LAP" |
| Personal Loan | 11 | 2 | Includes 1 OD (flexi) case |
| Home Loan | 8 | 1 | Includes construction on own or HUF land |
| New / Used Car | 7 | – | |
| Commercial Vehicle | 6 | – | Includes an electric CV and a used tractor |
| Working Capital | 4 | – | CC, and CC under CGTMSE |
| Construction Equipment | 1 | – | |
| Machinery Loan | 1 | – | Rooftop solar equipment |
| LRD | 1 | – | |
| **No app loan type** | **14** | – | TReDS, export packing credit, post-shipment bill discounting, import LC, bank guarantees, dealer inventory finance, purchase-order finance, warehouse receipt finance, cold-storage project loan, solar project finance, loan against securities, OD against FDs, loan against LIC policies, Kisan Credit Card |

Customer profiles: self-employed business or entity 66, salaried 18, student with a co-borrower 17, retired or
pensioner 2, self-employed professional 1, unclear 3. Professional Loan has **no** example case, and Construction
Finance (builder funding) has none either.

## 3. How the answers are built

Share of the 107 answers that contain each part, by pattern matching:

| Part | Share | What it looks like |
|---|---|---|
| Opening verdict | 90% | The first sentence gives the answer: "₹X is affordable but approval will be difficult because…", "₹X is not established as eligible…", "Promising profile – subject to…". Often followed by the first-choice lender |
| Stated assumptions | 96% | "I have assumed ₹X is net monthly income", "assuming the rent is before TDS". Unclear inputs are named, not silently guessed |
| Customer profile table | about 10% | Parameter / details table. Less common than in the app today, which always shows one |
| Financial eligibility | 93% | Usually the first numbered section. "Particular / Calculation" tables (68 cases) |
| Lender comparison table | 65% | Priority, lender and product, indicative ROI or route, why it suits, main condition |
| First choice named | most | "My first choice is…, followed by…" in the opening or a "best placement" paragraph |
| Lenders that do not fit, with the reason | 16% | "₹50L minimum, not suitable for ₹30L" |
| Banker contacts | 99% | Lender, banker, mobile, product, city. Often notes "not all based in <city>; confirm current assignment" |
| UM codes / payout | 16% / 18% | Only where the partner's code book or slab book was available. Payout always labelled historical and gross |
| Case-specific issue sections | 32% | Numbered sections titled as questions: "Why the 85% card utilisation matters", "How the mismatches affect this case", "Can tenure exceed the lock-in?", "Is the amount for another business permitted?". This is where the examples are deepest |
| Structuring options | 21% | A smaller amount, adding a co-applicant, closing a loan first, a CGTMSE-backed CC instead of a term loan, a smaller order-specific limit |
| Documents | about 40% have a documents section | Grouped by category and specific to the case (dairy receipts for a milk supplier, a rent ledger for a related-party tenant) |
| Expected TAT | 15% | Always "an estimate, not a lender SLA" |
| Next steps / before login | about 25–65% | Which RM to call first, what to get confirmed in writing before paying login or valuation fees |
| "Indicative, not a sanction" wording | 100% | Every answer says its figures are illustrations |

A typical section order: **verdict → assumptions → financial eligibility → (case-specific issues) → lenders → bankers
(codes, payout) → documents → what decides approval / next steps.** Section titles differ from case to case (37
"Financial eligibility", 10 "Financial assessment", 7 "Required documents", 7 "Suggested lenders", 5 "Lenders to
approach"…). 31 answers have no numbered sections at all.

### Per loan type: what is shown in at least half the cases

| Loan type | Calculations |
|---|---|
| Business Loan (unsecured) | EMI, FOIR across assumed limits, DSCR, net profit and cash accrual, ABB and banking analysis, GST / ITR / banking turnover differences |
| LAP | EMI, FOIR across assumed limits, DSCR, LTV, minimum property value, own contribution |
| Home Loan | EMI, FOIR across assumed limits, LTV, own contribution, banking (self-employed) |
| Personal Loan | EMI, FOIR across assumed limits, BT and top-up, credit card utilisation |
| Working Capital | Turnover method / MPBF / drawing power, ABB, net profit, bounces, the BT of existing limits |
| Car / CV / equipment | EMI, FOIR or DSCR, LTV on the invoice or valuation, margin, vehicle-income cash flow (CV) |
| Education | EMI after the course, moratorium interest and the balance when repayment starts, margin and eligible expenses, the co-borrower's FOIR |
| LRD | Net rent after maintenance, tax and TDS, rental coverage, LTV, lock-in compared with the tenure |

## 4. Calculations: the examples compared with the app's formula code

| Calculation in the examples | Share | In the app today | Gap |
|---|---|---|---|
| EMI | 93% | `formulas.py` loan.emi → `calculators.loan_emi` | – |
| FOIR | 80% | loan.foir, loan.dbr → `calculators.foir` | – |
| FOIR at several assumed limits (50–70%) | 73% | loan.max_by_foir (one limit) | **A grid across limits, and across incomes** |
| Income needed at a FOIR limit | 7% | – | **New (the inverse of max_by_foir)** |
| DSCR | about 50% | ratio.dscr → `calculators.dscr` | The cash flow needed at a DSCR floor is **new** |
| LTV | 41% | loan.ltv.market_value, loan.ltv.lower_of; `eligibility.ltv_base` | – |
| Minimum property value at several LTVs, own contribution at each | 3% (rare but always the same shape) | – | **New** |
| Own contribution / margin | 61% | loan.margin_money → `calculators.margin_money` | – |
| Moratorium interest, balance when repayment starts | 20% (all education) | – (`products.py` has a moratorium_months input) | **New** |
| ABB, banking turnover | 39% | banking.abb.*, banking.bto.* | – |
| GST / ITR / banking turnover differences | 16% | `calculators.balance_reconciliation`, banking.reconciliation | Explained in words only |
| Working capital: turnover method, MPBF, drawing power | 12% | business.mpbf.tandon_2, business.mpbf.nayak; `calculators.drawing_power`; `products._wc` | Turnover method (20% of projected turnover) to be confirmed |
| BT saving, top-up | 30% | `calculators.bt_savings`, `calculators.top_up`, `calculators.interest_cost_comparison` | Not in the formula catalogue (`FORMULAS`), so it has no master or approval |
| LRD net rent, rental coverage | 1% | `calculators.lrd`, `products._lrd` | – |
| Higher-rate impact (FOIR at the top of the rate range) | 3% | – | **New (an EMI and FOIR pair at a second rate)** |
| Ratios: current ratio, TOL/TNW, ICR | 5% | ratio.current, ratio.debt_equity, ratio.interest_coverage | – |
| Age at maturity | 6% | `eligibility.age_at_maturity` | – |
| Lowest of income, product cap, collateral and policy | 7% | `products._finish` ("lowest of: …") | Shown in the table but not said in words |
| Credit card utilisation | 23% | Card dues in FOIR (checklist stage 2) | Utilisation % itself is **new** (it needs the card limit) |

**Assumed values in the examples are not consistent.** Assumed FOIR limits: 60% (53 mentions), 50% (35), 70% (19),
65% (10), 55% (6). Illustrative rates run from 8.5% to 22%. DSCR floors of 1.20 and 1.25 both appear. TAT ranges run
from "1–2 working days" to "120–150 days". So an assumption must never be read from an example: it comes from the
matched lender's rule, or else from one admin-maintained assumptions table (prompt Stage 3).

## 5. Where the examples get their facts

| Source | Cases | Mentions | Can the app use it? |
|---|---|---|---|
| Uploaded RM-list spreadsheets, cited by file and row | 92 | 459 | Yes: the same lists feed `app/rag/bankers.py`. Row numbers and file names are not shown to partners (sources are admin-only) |
| Code book and slab book (UM codes, payouts) | 16 | 42 | Yes, through `case_sections.commercial` |
| The uploaded lender-policy booklet | 1 | 7 | Only as admin-approved policy facts |
| Public lender web pages (55 sites, 124 links) | 95 | about 400 | **No.** Under the app's rule only approved facts count. Official web fallback exists for KB chat only, behind its own flag |
| RBI and other regulators | 18 | 45 | Only as regulator facts, which are never lender rules |
| Facts dated by month, mostly August 2026 | 49 | 81 | No: dated, and possibly out of date |

**Most of the examples' lender detail could not be reproduced by the app today.** Rates, scheme names, published
criteria and "first choice" reasons come from public pages and the partner's booklet, not from approved facts. So
copying an example's lender reasoning would be a factual error, not a style choice. The patterns can take the
*shape* (priority table, why it fits, main condition, which lenders do not fit) and fill it from the rules output.

## 6. Personal details in the PDF

| Item | Count |
|---|---|
| Indian mobile numbers | 456 mentions, 310 distinct, in 104 cases |
| Spreadsheet row references | 122, in 54 cases |
| Answers that address the partner by first name | 29 cases (35 times) |
| Questions with a business or company name field | 47 |
| Email addresses | 5, in 2 cases |
| PAN-like strings | 0 |

Banker names come next to almost every mobile. Customer names are mostly business names and places, sometimes down
to a village or town. All of this must be removed before anything is committed or sent to a model (prompt Stage 1).

## 7. The examples compared with today's 7-section layout

`app/rag/profile.py` PROFILE_RULES:

| Example part | Today's section | Fit |
|---|---|---|
| Opening verdict, first-choice lender | Case summary (bold headline line) | Good. The examples' verdict is more direct ("not established", "difficult because…") |
| Stated assumptions | Eligibility calculation (the ASSUMPTIONS line) | Good |
| Profile table | Case summary (CUSTOMER PROFILE TABLE) | Good. The app shows it always, the examples rarely |
| Financial eligibility with scenario grids | Eligibility calculation | Fits, once the grids exist in the formula code |
| **Case-specific issue sections** (card utilisation, mismatches, related-party tenant, lock-in, end use) | Missing information (CASE CHECKS bullets) | **Weak.** Today these are one-line bullets, while the examples give each one a short reasoned section with the evidence that settles it |
| **Structuring options** | Placement suggestion (1–2 sentences) | **Weak:** no room for "a smaller amount / add a co-applicant / CC instead of TL" with figures |
| Lender table, best placement, non-fits | Suitable lenders (table, "My placement suggestion", "Unclear or excluded") | Good |
| Bankers, UM codes, payout | "<location> bankers and UM codes" | Good (the payout comes from `case_sections`) |
| Documents by category, specific to the case | Documents required (4–8 generic bullets) | **Thin:** the examples group by category and add evidence for the case's own issues |
| TAT | – | **Missing** |
| Next steps, what to confirm before login | Placement suggestion + the "Please share" closing | Partly |
| Inline sources and file rows | Sources and verification status (table) | The app keeps sources to admins. The examples show file names and rows to the partner |

Length: today's rules ask for **700–1,200 tokens** (up to 1,800 for a special case type). The examples run at a
median of **about 1,500** and up to 3,350.

## 8. Cases to leave out as patterns

| Cases | Why |
|---|---|
| The 14 with no app loan type (section 2) | The app has no intake, no programs and no lender rules for these products. Keep them out of blueprints. They are still useful as reasoning examples for the "Other" path, if wanted (decision 8) |
| None for quality | Every answer is complete and written for its case. The 34 scenario cases are the best source for the issue sections, so keep them |
| Specific lines | Every line that rests on a public web page, a month-dated rate or a payout grid is dropped when the patterns are built, in every case |

**Too few to stand alone:** LRD (1), Construction Equipment (1), Machinery (1), Working Capital (4). Professional Loan
and Construction Finance have none.

## 9. Recommended pattern structure

The plan said "one blueprint per loan family and profile". The cases suggest a two-part structure:

1. **Product blueprints (7):** Business Loan; LAP (with LRD); Home Loan; Personal Loan; vehicle and equipment (car,
   CV, CE, machinery); Education (domestic and abroad as two variants); Working Capital. Each gives the section
   plan, calculations, lender table columns and document categories.
2. **Issue modules (cross-cutting):** added when the case shows the issue, whatever the product:
   - **balance transfer / top-up** (18 cases);
   - **adverse credit** (DPD, settled or written-off accounts, bounces, many enquiries);
   - **high card utilisation**;
   - **income-document mismatch** (GST, ITR, banking, cash-heavy, multiple accounts);
   - **property legal / zoning** (NA, gaothan, agricultural, school or HUF property);
   - **co-borrower income**;
   - **related-party income**;
   - **retired or near-retirement borrower**.

   Each module adds one short "Why <issue> matters" block: what the lender will check, the evidence that settles
   it, and the effect on amount or lender choice. These modules are what makes the examples read like a credit
   officer's report.

Hold-out set for the evaluation: 20 cases, chosen in Stage 1 with a fixed seed, in proportion to section 2, from the
93 cases with an app loan type.

## 10. Cost

Model prices are read from `app/services/usage.py` SEED_PRICES. The exchange rate is assumed to be about ₹87 per US
dollar.

| Item | Tokens | gpt-5 | gpt-5-mini |
|---|---|---|---|
| Blueprint and modules in the prompt, per answer | up to about 1,200 input | ₹0.13 | ₹0.03 |
| Longer answers (today's target of about 1,100, up to about 1,500 like the examples) | about +400 output | ₹0.35 | ₹0.07 |
| **Per 1,000 customer-case answers** | | **about ₹480** | **about ₹100** |
| One-off offline pass over 107 redacted cases (Stage 2, if approved) | about 200,000 in and 60,000 out | **under ₹100** | about ₹20 |

Reasoning tokens are extra and depend on the model's settings. Longer answers also use more of each partner's
allowance. On the Free plan (about 2 questions) a 1,500-token report may leave room for fewer questions. Check this
on the meter before `on`.

## 11. Decisions for the owner

The first 7 decisions are from the prompt, now with the audit's evidence. Decisions 8–10 are new.

| # | Decision | Recommendation | Why |
|---|---|---|---|
| 1 | Layout: fit into today's 7 sections, or change it | **Keep the 7 sections and extend two of them:** (a) Missing information becomes "What decides this case", with one short block per issue module; (b) Suitable lenders gets "Structuring options" when a module or the amount calls for it. TAT and next steps go in the closing | The examples' extra depth sits in the issue sections and structuring options. Everything else already fits |
| 2 | Assumed figures when a lender rule is missing | **Show them, labelled "assumption"**, from one admin-editable assumptions table (FOIR 50/60/70, rate by product, DSCR 1.25) | 73% of examples show FOIR grids. Without them most reports would have no calculation. The examples' own assumptions disagree with each other (section 4) |
| 3 | Lenders the app holds no program for | **Keep "approved facts only"**, with no "worth asking" line | 95 cases lean on public pages. Allowing them would bring unapproved rates back in through the patterns |
| 4 | TAT | **A fixed range per product, admin-editable, labelled "planning estimate, not a lender SLA"** | Only 15% of examples give one, and their ranges disagree |
| 5 | The offline model pass in Stage 2 | **Allow it** (under ₹100 on gpt-5, redacted text only), for drafting the module wording; a person edits everything | Writing 7 blueprints and about 8 modules by hand from 93 cases is slow, and the cost is small |
| 6 | Length | **Up to about 1,500 tokens** for a customer case (today 1,200), and up to 2,000 when two or more issue modules apply | The examples' median is about 1,500. Cost is in section 10 |
| 7 | Cases to leave out | **The 14 with no app loan type.** Keep all others, including the 34 scenario cases | Section 8 |
| 8 | **New:** the 14 specialised products (TReDS, LC, BG, KCC…) | Leave them out of New Chat patterns for now | They need their own intake and lender data first |
| 9 | **New:** sources shown to the partner | **Keep sources admin-only.** No file names or row numbers in partner answers | An existing decision. The examples break it |
| 10 | **New:** addressing the partner by first name, as 29 examples do | **Don't:** keep the current neutral tone | The examples were written for one person. Redaction removes the name anyway |

**Decided 2026-11-23 by the owner: all 10 as recommended.** Do not reopen them. In short:
1. The 7 sections stay. "Missing information" becomes "What decides this case", with a block per issue module.
   Suitable lenders gains "Structuring options". TAT and next steps go in the closing.
2. Assumed figures are shown, labelled, and taken from one admin-editable assumptions table.
3. Approved facts only.
4. TAT is a planning range per product that admins can edit.
5. The offline drafting pass is allowed, on redacted text, with a person editing.
6. Up to about 1,500 tokens, or 2,000 with two or more modules.
7. Leave out the 14 cases with no app loan type.
8. Specialised products stay out of New Chat patterns.
9. Sources stay admin-only.
10. Partners are not addressed by name.
