# Bank Recommendation & Comparison Engine: Stage 0 audit

Stage 0 of [BANK_RECOMMENDATION_PROMPT.md](BANK_RECOMMENDATION_PROMPT.md), 2026-11-29, branch `byok`. Read-only: no
product code changed, no model call made, no golden test run. All counts come from the **local** databases
(`data/policies`, the knowledge-base DB, policy facts, Document Chat store). Production may differ (decision 13).

---

## 1. How a customer case flows today

There are two paths, and both must get the score and the comparison.

**A. Typed case in New Chat** ("Salaried, 85k net, CIBIL 760, HL 45 lakh in Pune")
1. `chat.py` reads the case memory (`case_memory.resolve`), then `profile.detect` decides it is a customer case.
2. `profile.extract` makes **one model call** ("fast" model, purpose `intake`) into `ExtractedProfile` (36 fields),
   and `profile.compute` works out the eligibility figures in code.
3. `bankers.find(loan type, city)` picks lenders **from the RM lists** of that city (Strong before Good, recency);
   `profile.find_fit` adds lenders whose KB material fits a special case (school, hospital, CE …).
4. `lender_eligibility.evaluate_all` runs the rules engine for those lenders; `preference.for_chat` sorts them
   into bands (Eligible, Conditional, Not verified, Not eligible) and applies any admin preference rule.
5. `Profile` builds the context blocks (CUSTOMER PROFILE TABLE, ELIGIBILITY CALCULATION TABLE, LENDER ELIGIBILITY
   TABLE, FIT LENDERS, BANKERS TABLE) and the answer call writes the 7 sections of `PROFILE_RULES`.
6. `chat._remember` saves a record in `recommendations` (shown, seen, `evaluations`) for follow-ups.

**B. Questionnaire result** (New Chat questions, then `POST /recommend` or the stream)
1. `workflow.run_recommendation` / `stream_recommendation`: gate, `compute_eligibility` (+ red flags),
   `match_policies` = `rules.match` over **every program for the loan type**, then `preference.for_programs`.
2. With matches: `retrieve_evidence` (KB, top 3 lenders) and `explain` (one "smart" model call for the top
   program's summary); `comparison` holds every program checked. Without matches: the KB text path (and web
   guidance where enabled).
3. `_finish` adds red flags, FOIR with the loan, `not_suitable`, the checklist brief and business figures.
4. `ResultView.jsx` shows the card; "Compare all N programs checked" and "Not suitable and why" are folds.

**Where the new engine plugs in (no new path):**

| Step | Plug-in point |
|---|---|
| Score + rank | new `app/intelligence/fit_score.py`, called after `lender_eligibility.evaluate_all` (A) and `rules.match` (B), before `preference` orders inside bands |
| Comparison rows | new builder reading `rules.evaluate` results + `policy_facts.current(...)` + `lender_params.find(...)`, rendered as an app table like `bankers_table` |
| Answer | `PROFILE_RULES` "Suitable lenders" section (A); `ResultView.jsx` card and comparison fold (B); `EQUIPMENT_RULES` lender section (CE) |
| Records | `recommendations.save(... evaluations=...)` gains scores and comparison rows |
| Trace / checks | `intelligence/context.py` (admin trace), `intelligence/validator.py` (score claims match the record) |

---

## 2. Lender data the score and the comparison can use

### 2.1 Rules the engine can check (`data/policies/*.yaml`)

| Loan type | Programs | Lenders | Fields set (programs with it) | Verified date |
|---|---|---|---|---|
| Home Loan | 3 | Equitas SFB, Jio Finance | min CIBIL 3, max LTV 3, tenure 3, profiles 2, amount min 2, amount max 1, min income 1, FOIR 1 | none |
| LAP | 2 | DBS Bank | profiles 2, age max 2, min CIBIL 2, amount min 2, ROI 2 | none |
| every other type | 0 | 0 | | |

All 5 programs are built by `fact_programs` from approved facts; there are no hand-written policy files.

### 2.2 Lenders with RMs vs lenders with rules (`lender_eligibility.coverage()`)

| Loan type | Lenders with RMs | With rules loaded | Stale | Missing |
|---|---|---|---|---|
| Home Loan | 184 | 0 | 2 | 182 |
| LAP | 183 | 0 | 1 | 182 |
| Personal Loan | 151 | 0 | 0 | 151 |
| Business Loan | 138 | 0 | 0 | 138 |
| Working Capital | 55 | 0 | 0 | 55 |
| LRD | 37 | 0 | 0 | 37 |
| Machinery Loan | 37 | 0 | 0 | 37 |
| Education Loan | 29 | 0 | 0 | 29 |
| Professional Loan | 27 | 0 | 0 | 27 |
| Commercial Vehicle | 20 | 0 | 0 | 20 |

861 lender x loan-type pairs have RMs; **3 have rules, and all 3 count as "stale"** because no program carries a
verification date. With today's data, a typed case in any city scores at most 2 Home Loan lenders or 1 LAP lender;
every other lender is "Not verified".

### 2.3 Approved policy facts (`policy_facts`, admin-approved)

1,925 approved facts for 243 lenders: payout 361, max amount 342, LTV 276, ROI 219, tenure 175, min amount 118,
FOIR 108, documents 84, processing fee 80, min CIBIL 65, min income 51, age 46.
By product: LAP 581, Home Loan 514, **no product 218**, Business Loan 126, LRD 57, Personal Loan 49, Working Capital
42, **"unknown" 41**, Professional Loan 30, Education Loan 26, then odd names (DOD/OD 13, Car Loan 13, Unsecured
Business 13, Machinery Loan 12, SME 8, Top Up Cases 7, Rental Asset Loan 7, Solar Loan Program 6, AU SARAL 4 …).

So **the comparison table can be much richer than the score**: rate, LTV, max amount, tenure and fee are approved
for far more lenders than have rules.

### 2.4 Why so few facts become rules (`fact_programs.rebuild(write=False)` report)

Most rejected facts apply to **one loan-amount slab** ("ICICI Bank / Home Loan: ltv 85% applies to one loan-amount
slab; add it as a hand-written rule"); this affects ICICI, Utkarsh, Yes Bank, IndusInd, Bandhan, ASHA, Aditya Birla,
Mahindra Home Finance, Fedbank, Standard Chartered, Axis, Chola, Ujjivan, Ratnaafin and others. `Program` already
has `ltv_slabs`, and `rules._ltv_limit` already reads it, so building slab rules from slab facts would make many more
lenders scorable on LTV without any hand-written file (decision 6).

Data issues seen in the same report (for admins, not code): "ICICIBank" and "ICICI Bank" as separate lenders; an
LTV value read as "%06"; facts filed under "no product" / "unknown" / "Industrial Property" / "Banking Program".

### 2.5 Document Chat lender parameter sets (`lender_params`)

| Product | Sets | Status | Keys |
|---|---|---|---|
| bl | 6 | 2 VERIFIED, 4 PENDING | foir |
| lap | 6 | 6 PENDING | ltv_by_property, ltv |
| machinery | 6 | 6 PENDING | ltv, max_loan, max_tenure_months |
| hl | 4 | 4 PENDING | ltv_bands, foir, ltv |
| ce | 2 | 2 PENDING | ltv, max_tenure_months |
| cv | 2 | 2 ILLUSTRATIVE | ltv, foir, min_dscr, tenure, age at maturity, max loan |

Only 2 sets are VERIFIED. PENDING sets come from flyers and compilations and are not confirmed policy.

### 2.6 Lender type (bank / NBFC / HFC)

The institutions registry has 38 lenders (Private Bank 11, Public Bank 9, HFC 5, SFB 1, Unclassified 12) and **none
has its type checked by an admin**. Facts name 243 lenders. Per `preference.py`, an unchecked type is unknown, so
"only PSU banks" / "only NBFCs" cannot be answered reliably yet (decision 11).

---

## 3. What the typed-case path loses before the rules engine

`lender_eligibility.case_from_profile` passes only: loan type, profile (from employment words), CIBIL, age, loan
amount, existing EMI, property type, property location, property / agreement value, and income (net salary or ITR).

| Needed by rules / score | Extracted by `ExtractedProfile`? | Passed to the rules engine? |
|---|---|---|
| Tenure (age at maturity, FOIR maximum) | yes (`tenure`) | **no** |
| Business vintage | yes (`business_vintage`) | **no** (rules read `business_years`) |
| Turnover | yes (`annual_turnover`) | **no** (rules read `turnover`) |
| Constitution | yes (`borrower_constitution`) | **no** |
| Co-applicant income (FOIR) | yes | **no** |
| Machine / vehicle value (LTV) | yes (`asset_valuation`) | **no** |
| Enquiries, bounces, overdue / DPD, settled | only as free text (`credit_history`) | **no** |
| Legal category, PIN, salary mode, job years | no (sometimes in `other`) | no |

The questionnaire path (B) has all of these as proper keys. The typed path can be fixed mostly by **mapping fields
already extracted** (no cost) and by deterministic `case_memory.py` patterns for credit behaviour ("no bounces",
"2 enquiries", "DPD 30 last year"); adding fields to `ExtractedProfile` adds a few output tokens to an existing call
(decision 7).

---

## 4. Earlier decisions that touch this feature

- `AI_INTELLIGENCE_ENGINE_PROMPT.md` (lines 175-176, decision 4 at line 243) and `AI_INTELLIGENCE.md` line 152:
  "No numeric weights in this version. A weight on an unknown factor is an invented score." and "Payout must not be
  a ranking factor" (approved). The new request asks for a 0-100 score; the prompt keeps the spirit (unknown never
  scored, no rule = no score), but it is a change to that decision (decision 1).
- Bands and their order (`bands.py`), screen status names (`state.py`), the 7-section layout, app-built banker
  table, admin-only sources: unchanged by this plan.
- `AI_ENGINE=on` in production; the score lives in `app/intelligence`, so it needs `AI_ENGINE=on` as well as
  `BANK_COMPARE=on`.

---

## 5. What each comparison column can be filled from today

| Column | Rules (5 programs) | Approved facts | lender_params VERIFIED |
|---|---|---|---|
| Rate | DBS LAP | 219 facts | none |
| Max LTV | Equitas, Jio HL | 276 facts (many by slab) | none |
| FOIR | 1 program | 108 | bl (2) |
| Max amount / min amount | 3 programs | 342 / 118 | none |
| Tenure | 3 programs | 175 | none |
| Min CIBIL | 5 programs | 65 | none |
| Min income | 1 program | 51 | none |
| Processing fee | none | 80 | none |
| Documents | none | 84 | none |
| Payout | never | 361 | none |
| RM in city, UM code | RM lists, `um_codes` | | |

Facts are per lender and product, sometimes per profile or slab; the comparison picks the fact for this case's
product, profile and amount, and shows the slab or condition with the value ("80% up to ₹75 lakh").

---

## 6. Proposed score (for decision 2)

| Part | Points | Checks it reads |
|---|---|---|
| Eligibility rules | 35 | Profile, Age, Monthly income, Years in job / experience / vintage, Turnover, Salary mode, Legal category, Property, Location, PIN, checklist checks |
| Repayment capacity | 25 | Repayment capacity (FOIR) / DSCR |
| Credit behaviour | 15 | CIBIL, Current overdue, Settled, Enquiries, Bounces, Unsecured loans running |
| Security and amount | 15 | LTV, Loan amount |
| Policy confidence | 10 | Policy freshness, Sample data |

PASS = full points, DEV = half, UNKNOWN = none (listed as "up to N more points"), FAIL on a hard rule = cap 39 and
"Not eligible"; Conditional capped at 79. A part with no check is left out and the score rescaled ("scored on N of
5 parts").

Two consequences of today's data, to decide with the weights:
- Every program has no verification date, so **Policy confidence is 0 for all lenders** and the best possible
  score is 90. `fact_programs` could set the date from the facts' approval dates (decision 5).
- The DBS LAP programs have no FOIR, LTV or income rule, so DBS would be "scored on 2 of 5 parts". A score on 2
  parts is weak; I suggest showing a score only when at least 3 parts are checked, else "Too few rules to score"
  (decision 3).

---

## 7. Baseline (non-golden suites)

2026-11-29, `pytest tests` without `tests/e2e`, the golden files and `test_gate`: **3,867 passed, 1 xfailed,
1 failed** in 21m50s. The failure was `test_system_resilience::test_many_partners_at_once...` (slowest health check
4.0 s against a 3 s limit, with the local server also running); it is already known as flaky under load and
**passed when run alone** (84 s). Baseline: green.

---

## 7a. Production counts (decision 13, read-only, 2026-11-29)

Production has far more lender data than the local copy:

| | Local | Production |
|---|---|---|
| Rule programs (from approved facts) | 5 (3 lenders) | **37 (25 lenders)**: Personal Loan 20, Business Loan 10, Home Loan 4, Professional Loan 3 |
| Programs with a verification date | 0 | 6 (Home Loan 4, Personal Loan 2) |
| Fields per program | 3-8 | 3-11 (most 5-9) |
| Lender x loan-type pairs with RMs, rules loaded / stale | 0 / 3 of 861 | 3 / 13 of 875 |
| Approved facts | 1,925 (243 lenders) | **7,192 (147 lenders)**: max amount 1,093, ROI 999, LTV 960, documents 935, tenure 803, fee 537, FOIR 465, min CIBIL 387, age 311, min income 232 |
| Facts with no product / "unknown" | 218 / 41 | **2,064 / 900** |
| Facts rejected as one loan-amount slab | ~40 | 296 (mostly ROI and FOIR; 103 are LTV) |
| Lender types checked by an admin | 0 of 38 | 91 of 118 (NBFC 28, HFC 17, Financial Institution 16, SFB 10, Private Bank 10, Cooperative 7, Public Bank 3) |

With production data, a Personal Loan or Business Loan case can be scored for up to 15 and 9 lenders, and
lender-type filters (decision 11) work for most lenders. Home Loan and LAP remain thin (4 / 0 programs).

Stage 1 dry run on production's approved facts (the new `fact_programs.build`, locally, no write): approval dates
fill 37 of 37 programs (6 before). The 103 LTV slab facts built **no** new program: 47 have no product, several
slabs carry two values ("85%" and "90%" for up to ₹30 lakh), and most are written as "up to ₹X" without a lower
bound (see the Stage 1 note on chaining such slabs).

---

## 8. Decisions for the user

**2026-11-29: the user approved all 14 recommendations below ("all recommended").** Payout stays out of the
comparison and the rank; the score changes the earlier "no numeric weights" decision under the conditions of 1.

1. **Scores.** Allow the 0-100 Bank Fit Score, changing the earlier "no numeric weights" decision, on the condition
   that only checks a lender's loaded rules have are scored, unknown is never scored, and payout is never part of
   the score or the rank? *Recommended: yes.*
2. **Weights.** Approve 35 / 25 / 15 / 15 / 10, half points for a deviation, cap 39 on a hard fail, cap 79 for
   Conditional? *Recommended: yes.*
3. **Minimum parts.** Show a score only when at least 3 of the 5 parts are checked; otherwise "Too few rules to
   score" (still in its band)? *Recommended: yes.*
4. **Lenders without rules** (about 99% today). Listed after the scored lenders as "Not verified: policy not
   loaded", in RM-list order, with their approved facts in the comparison table; never scored or called suitable?
   *Recommended: yes.*
5. **Policy date.** Let `fact_programs` set a program's verification date from the latest approval date of the
   facts it was built from, so Policy confidence and "stale" mean something? *Recommended: yes.*
6. **Slab rules.** Build `ltv_slabs` (and amount-slab CIBIL / ROI where the rules engine can read them) from
   approved slab facts in `fact_programs`, behind the flag, so ICICI, Utkarsh, Bandhan, IndusInd, Yes Bank etc. can
   be scored on LTV? *Recommended: yes, in Stage 1.* Separately, admins clean up "ICICIBank" vs "ICICI Bank", the
   "%06" value and the 259 facts with no or unknown product.
7. **Typed-case details.** Map the already-extracted fields (tenure, vintage, turnover, constitution, co-applicant
   income, asset value) into the rules case and add deterministic credit-behaviour patterns (no cost); do **not**
   add fields to the extraction call? *Recommended: yes; extraction fields only if tests show the patterns miss
   too much.*
8. **Comparison sources shown to partners.** Rules + admin-approved facts + VERIFIED `lender_params` only; PENDING
   and ILLUSTRATIVE parameters never shown as a lender's value? *Recommended: yes.*
9. **Payout.** Show the payout column in the partner's comparison table, or keep payout out (it stays available
   through the existing "codes and payouts" questions)? *Recommended: keep it out of the comparison and the rank;
   your call, since partners use it to choose.*
10. **Layout.** Put the fit table and comparison inside "Suitable lenders" (renamed "Suitable lenders and
    comparison"), keeping 7 sections; same table on the questionnaire result card and in the CE report? Top 5 in
    the answer, "Show all lenders" for the rest (no model call)? *Recommended: yes.*
11. **Lender type filters** ("only PSU banks", "only NBFCs"). Offer them only for lenders whose type an admin has
    checked (0 of 38 today), and say so; or first ask admins to check types? *Recommended: offer only checked types,
    and add the 243 fact lenders to the registry as unchecked so admins can confirm them.*
12. **Records.** Add a `scores` JSON column to the `recommendations` table (additive; old rows read as empty)?
    *Recommended: yes.*
13. **Production counts.** Allow a read-only look at the production coverage and fact counts (no change) so the
    plan is sized on real data? *Recommended: yes.*
14. **Switch.** `BANK_COMPARE=off|on` (default off), effective only with `AI_ENGINE=on`; with it off, everything is
    byte-for-byte as today? *Recommended: yes.*
