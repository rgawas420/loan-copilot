# 9paisa Loan Copilot: AI Bank Recommendation & Comparison Engine in New Chat (staged build prompt)

Act as a principal SaaS architect, senior full-stack developer, AI/RAG engineer and Indian retail, MSME and
mortgage credit expert, working in the existing 9paisa Loan Copilot repo (FastAPI + React, branch `byok`).

A channel partner, DSA, sales executive or RM types a customer's loan case in New Chat, in plain words, in English,
Hinglish, Hindi or Marathi. The app must:

1. understand the full loan requirement;
2. extract every financial and personal detail given;
3. identify the loan category and subcategory;
4. check the customer against the bank and NBFC policies the app holds;
5. list every lender that may suit the case;
6. give each lender a **Bank Fit Score from 0 to 100**;
7. rank lenders from most to least suitable;
8. compare lenders on every parameter that matters for this case;
9. say why each lender suits the case or does not;
10. list the missing information and documents;
11. recommend the best lender and the alternatives;
12. give the partner enough to decide which lender to approach first.

**This is an upgrade, not a new engine.** Build it from what exists: the AI intelligence layer (`app/intelligence`),
the rules engine and lender policy data, RAG retrieval, the questionnaire and categories, the formula code, case
memory, the recommendation records, the RM lists and the approved answer layout. Add no second extractor, scorer,
retriever or answer path. Work one stage at a time. After each stage, stop and report what changed, the test results
and anything you found. Do not start the next stage until the user says so.

---

## 1. Rules that cannot be broken

**Accuracy**
- The rules engine decides; the score only summarises it. Every point in a Bank Fit Score comes from code: a check
  in `rules.evaluate` (`app/rag/rules.py`), an outcome in `lender_eligibility.py`, a band in
  `app/intelligence/bands.py`, or a figure from the formula code. The model never sets, changes or guesses a score,
  a rank, a rate, an LTV, a FOIR or a limit.
- **A lender with no loaded rule for this loan gets no score.** It stays in the "Not verified" band with "Policy not
  loaded for <loan type>". It is never given a number, never ranked above a lender with a score, and never
  described as suitable from general knowledge. (Today `fact_programs` loads about 5 programs for 3 lenders, so most
  lenders will be "Not verified". That is the honest result, and the answer must say so plainly.)
- Unknown stays unknown. A detail the partner did not give earns no points and loses no points. It is listed under
  "Missing information" with the points it could add. It is never assumed (no EMIs given does not mean zero EMIs;
  "Not Checked" CIBIL is not a score).
- A failed hard rule (profile not accepted, CIBIL below the deviation floor, amount outside the range, LTV above
  the maximum, legal category not accepted, location excluded, current overdue or settlement where the lender bars
  it) puts the lender in "Not eligible", whatever its other points add up to.
- Comparison cells show only what a lender's loaded rule, approved policy fact or `lender_params` set states.
  Anything else is "Not in policy data", never a typical market value. Illustrative defaults (`eligibility.py`,
  `products.py`) are labelled "illustrative, not <lender>'s rule".
- A margin or promoter shortfall is a funding gap, never a higher loan. LTV is never applied to an unsecured
  facility. Red flags (`case_flags.py`) are market norms, never lender rules, and never change a score.
- Never "approved", "guaranteed" or "eligible with <lender>". The headline is "Best fit on the policies loaded in
  the app", followed by "Indicative only. Not a sanction. The lender makes the final decision."

**Process**
- Do not run golden tests, golden seeds or the release gate without the user's explicit OK.
- Do not deploy, change a server `.env`, or touch production data without the user's explicit OK.
- Do not commit unless asked. Check `git status` first and leave unrelated changes alone (`.env.example` is
  modified and `.claude/` is untracked today).
- **Add no new model call** to the answer path without asking first (Rs 50,000/month cap; per-user token allowance).
  Extraction uses the existing profile extraction and `case_memory.py` patterns. Scoring, ranking and the
  comparison table are code. The existing answer call writes the explanation from what the code hands it.
- Every behaviour change sits behind `BANK_COMPARE=off|on` (default `off`). With it off, answers, API responses,
  stored recommendation records and the frontend are exactly as before.

**Decisions the user already made: do not reopen or undo these**
- Screen status names: Policy Match, Conditional Match, Not Suitable, Unverified (`app/rag/state.py`, stored values
  unchanged). The intelligence bands (Eligible, Conditional, Not verified, Not eligible) keep their meaning.
- Customer-case answers keep the approved 7-section layout with the "UM codes" heading (`PROFILE_RULES` in
  `app/rag/profile.py`); the customer profile table must stay. Construction Equipment keeps its 8-section credit
  report (`app/rag/equipment.py`).
- The banker table is the app's own (no model call, `bankers.py` ranking); the model never adds, drops or reorders
  a row.
- Every intake question is mandatory; unusual answers are confirmed; red flags are raised (2026-11-04).
- A conflicting typed value replaces the old one and the answer says so; the old value stays in the case history.
- Lender facts are approved only by admins. Sources and file names are shown to admins only (web links kept).
- Personal and commercial names (`PERSONAL_KEYS`) never reach a model or a web query.
- Answers come in the partner's language (multilingual Stages 0-8); table headings and labels are localised.
- Document Chat stays separate.

---

## 2. What already exists: reuse it

| Need | Use this |
|---|---|
| Understanding the case (step 1-2) | `app/rag/profile.py` (`detect`, `extract`, `ExtractedProfile`, `compute`), `app/rag/case_memory.py`, `app/services/loan_cases.py`, `app/rag/case_sheet.py`, `app/rag/intake.py`, `app/rag/entities.py`, `app/rag/spelling.py`, `app/rag/language.py`, `app/rag/indic_numbers.py` |
| Category and subcategory (step 3) | `app/rag/questionnaire.py` (`LOAN_TYPES`, `CASE_LOAN_TYPES`), `app/rag/categories.py` + `category_flow.py` (NEW_QUESTIONNAIRE), `app/rag/car_intake.py`, `app/rag/business_intake.py`, `app/rag/equipment.py`, the new loan types (NEW_LOAN_TYPES), purposes such as balance transfer, top-up, LRD, self-construction |
| Policy check (step 4) | `app/rag/policies.py` (`Program`, `programs_for`), `app/rag/rules.py` (`evaluate`, `match`, `_rank_key`, `checkpoint_checks`, `business_checks`), `app/services/fact_programs.py`, `app/services/policy_facts.py`, `app/rag/lender_params.py`, `app/rag/lender_eligibility.py` |
| Bands and trace | `app/intelligence/bands.py`, `app/intelligence/context.py` (admin-side trace), `app/intelligence/preference.py`, `app/intelligence/validator.py`, `app/intelligence/quality.py` (flag `AI_ENGINE`, on in prod) |
| Figures | `app/rag/eligibility.py` (`indicative_eligibility`, `emi`, `num`), `app/rag/formulas.py`, `app/rag/calc_masters.py`, `app/rag/products.py`, `app/rag/calculators.py` |
| Lender evidence from the KB | `app/rag/retrieval.py`, `app/rag/rerank.py`, `app/rag/grounding.py`, FIT LENDERS in `profile.py`, `app/rag/official_answer.py` |
| Red flags and case checks | `app/rag/case_flags.py`, `app/rag/cross_check.py`, the 21-point checklist (`checklist.py`, `checklist_flow.py`, LOAN_CHECKLIST) |
| Documents | `app/services/doc_checklist.py` |
| RM lists and codes | `app/rag/bankers.py` (`find`, `rank`, `more_page`), `app/services/banker_directory.py`, `profile.um_codes` |
| Recommendation flow | `app/rag/workflow.py` (`run_recommendation`, `stream_recommendation`, `rules_decision`, `not_suitable`) |
| Follow-ups ("why not HDFC", "other than above", what-if) | `app/services/recommendations.py` (records per user + conversation, `evaluations`, `seen`, `hypothetical`, `base_id`) |
| Answer layout | `PROFILE_RULES` / `rules_for` in `app/rag/profile.py`, `app/rag/report_guards.py`, `app/rag/report_patterns.py` (off in prod) |
| Screens | `frontend/src/components/ChatView.jsx`, `CaseSheet.jsx`, `frontend/src/format.js`; answer PDF report |

---

## 3. What to build

### 3.1 One case object for every lender
After extraction, the case has a single dict (the one `rules.evaluate` already takes) with: loan category,
subcategory and purpose (new purchase, BT, top-up, BT + top-up, refinance, takeover, construction, working capital,
etc.), amount, tenure asked, profile, age, income (net salary or business figures), existing EMIs, CIBIL and credit
behaviour, property or asset details and value, location (PIN, city, district) and co-applicants. Each field
carries where it came from: typed in this message, case memory, questionnaire answer, or document. Nothing new is
extracted by the model that `ExtractedProfile` and `case_memory.py` do not already extract; gaps found in Stage 0
are added as deterministic patterns first, and as extractor fields only with the user's OK.

### 3.2 Lender universe
Every lender that may fund this category and subcategory: the lenders with programs for it (`programs_for`), the
lenders with approved facts or `lender_params` sets for it, the FIT LENDERS the KB passages name for this kind of
case, and the lenders in the RM lists for the customer's city and loan type. One canonical name per lender
(`banker_directory.canonical_lender`), de-duplicated, with bank / NBFC / HFC type where known.

### 3.3 Bank Fit Score (0-100), code only
A new module, proposed `app/intelligence/fit_score.py`, reads each lender's `rules.evaluate` result (and its band)
and adds up weighted parts. Proposed weights, to be approved in Stage 0 and kept in one table:

| Part | Points | From |
|---|---|---|
| Eligibility rules (profile, age, amount range, income, vintage, legal, location, property) | 35 | PASS checks over all checks the lender has |
| Repayment capacity | 25 | indicative maximum loan against the request (FOIR, or DSCR for project / business appraisal) on that lender's FOIR, rate and tenure |
| Credit behaviour | 15 | CIBIL against the lender's minimum and deviation floor; enquiries, bounces, overdue, settlements |
| Security and amount | 15 | LTV / LTC headroom on the lender's maximum and valuation basis; requested amount inside its range |
| Policy confidence | 10 | rules verified by an admin, policy freshness (`policy_stale_days`), not sample data |

Rules for the score:
- A check the lender has and the case passes earns its points; DEV earns half; UNKNOWN earns none and is listed as
  "up to N more points if <detail> is confirmed"; a lender with no rule on a part has that part left out and the
  score is rescaled over the parts it does have, with "Scored on N of 5 parts" shown next to it.
- A FAIL on a hard rule caps the score at 39 and puts the lender in "Not eligible". "Eligible" needs no UNKNOWN and
  no DEV; "Conditional" is capped at 79.
- Band first, then score: Eligible, Conditional, Not eligible by score; "Not verified" lenders (no score) are listed
  after the scored lenders that are not "Not eligible", in the RM-list order, with "Policy not loaded".
- Ties are broken by `_rank_key` (fewer fails, fewer open items, higher indicative maximum loan), then the RM list's
  strength in the city.
- The score, each part, its points and the check behind it are stored, so every number can be explained.

### 3.4 Comparison table, code only
A table built by the app, like the banker table (no model call). Columns: rank, lender, type, band, Bank Fit Score,
then the parameters that matter for this category, for example:

- Home Loan / LAP / LRD / BT: maximum LTV and valuation basis, FOIR and income basis, indicative maximum loan,
  rate from / to, maximum tenure, minimum CIBIL, property types and legal categories accepted, processing fee,
  BT and top-up allowed.
- Personal / Business / Professional: minimum income or turnover, vintage, FOIR, unsecured loans allowed, enquiries
  allowed, rate, tenure, fee.
- Vehicle / equipment / machinery / medical: LTV on invoice or valuation, asset age at maturity, margin, tenure,
  rate.
- MSME / working capital / project: DSCR minimum, promoter share, drawing power basis, CGTMSE screen, collateral.

Each cell is the lender's stated value with its status ("verified", "pending approval", "illustrative"), or "Not
in policy data". The fixed rows under the table: RM available in <city> (from the RM lists) and UM code. The
answer shows the top 5 rows; the rest come from a "Show all lenders" control in the same way as "Show more bankers"
(no model call). Mobile at 390 px: lender, band, score and the two most decisive parameters, the rest in a
row expander.

### 3.5 Why and why not
For each ranked lender, code writes one line of reasons from its checks ("CIBIL 742 meets 700+; FOIR headroom covers
the ₹45 lakh request; LTV 78% within 80%") and one line of conditions or blockers ("Confirm Gram Panchayat property
is accepted"; "Income ₹38,000 is below the minimum ₹40,000"). The model may rewrite these lines in the partner's
language and tone, but adds no fact, number or lender. "Why not <lender>?" and "Why is <lender> ranked 3rd?" are
answered from the stored record, with no new evaluation unless the case changed.

### 3.6 Missing information and documents
Missing details are ranked by the points and lenders they would unlock ("CIBIL score: needed by all 4 scored lenders;
up to 15 points each"). Documents come from `doc_checklist.py` for this category, profile and subcategory, plus any
document a lender's loaded rule names, with which lender asks for it.

### 3.7 Recommendation
"**Approach first:** <lender> (Bank Fit Score 86, Eligible). **Alternatives:** <lender> (78, Conditional: confirm
<point>), <lender> (71, Conditional)." Then a placement suggestion: which lenders to approach in parallel, what each
RM must confirm in writing before login or valuation charges, and, for a balance transfer, to ask the existing lender
for a rate cut first. When fewer than two lenders have a score, the recommendation says so and points to the
Not verified lenders with RMs in the city, as an approach list, not a ranking.

### 3.8 The answer layout
The approved 7 sections stay, in order. Proposed changes (to be approved in Stage 0):
- **Case summary:** the headline becomes the recommendation of 3.7 when at least one lender is scored.
- **Suitable lenders:** becomes "Suitable lenders and comparison": the fit table and comparison of 3.3-3.4, the
  why/why-not lines of 3.5, then "My placement suggestion".
- **Missing information** and **Documents required:** as 3.6.
- Construction Equipment's 8-section report gets the same fit table in its lender section.
- A follow-up that only changes one detail ("CIBIL is 760", "what if loan is 40 lakh") re-scores, keeps the record
  hypothetical where it is a what-if, and says which lenders moved and why.

### 3.9 Records, trace and admin
- The recommendation record (`recommendations.py`) gains the scores, parts, ranks and comparison rows (a new JSON
  column or inside `evaluations`, decided in Stage 0), so follow-ups use what was shown.
- `intelligence/context.py` records each lender's band, score and parts for the admin trace (no input values).
- Answer quality monitoring and `validator.py` check that every score and number in the answer matches the record.
- An admin view (Admin console) lists, per loan type, how many lenders can be scored, so the team knows which
  policies to load next.

### 3.10 Follow-ups that must work
"Compare SBI and HDFC", "which bank is best", "why not ICICI", "other than above", "show all lenders", "what if
CIBIL is 750", "customer can add a co-applicant with ₹30k salary", "only PSU banks", "only NBFCs", "lowest rate
first" (only where rates are in policy data; else say so), in English, Hinglish, Hindi and Marathi.

---

## 4. Constraints in this codebase

- `Program` fields are optional; a missing field means "no rule", never a default and never points.
- Money in rupees through `eligibility.num` ("85 thousand", "1.2 cr", "45k", Indic numbers); PIN codes through
  `kind_of`; town to district as in the RM lists.
- Saved chats from before the flag open as they were; a continued case is scored from its stored details.
- Free plan limits, the token meter and BYOK are unchanged; the comparison table adds no tokens beyond the
  table text in the prompt.
- Frontend tables render in light and dark themes and at 390 px; the answer PDF report includes the comparison.

---

## 5. Stages

### Stage 0: Audit and decisions (no product code)
- Trace one customer case end to end today (extraction, category, `rules.match`, bands, FIT LENDERS, banker table,
  answer) and list where the score, comparison and records plug in.
- Count, per loan type, the lenders with programs, approved facts and `lender_params` sets, and which comparison
  parameters each actually has. This decides what the table can honestly show.
- Check extraction coverage for the details scoring needs; list the gaps.
- Write `BANK_RECOMMENDATION_AUDIT.md`. Ask the user, in one message: the score weights and caps; how lenders
  without rules are shown; the comparison columns per category; the answer layout change (inside "Suitable lenders"
  or an 8th section); top N shown; the record storage.
- Run the non-golden suites and record the baseline.

### Stage 1: Case object, category and lender universe, behind the flag
- The single case dict with field sources; subcategory and purpose detection; the lender universe with canonical
  names.
- Tests in English, Hinglish, Hindi and Marathi; flag off = old behaviour byte for byte.

### Stage 2: Bank Fit Score and ranking
- `fit_score.py`, bands first then score, caps, rescaling, "up to N more points" lines.
- Tests with hand-worked scores for each part; a hard FAIL caps at 39; no rule means no score; unknown never
  scores or costs points.

### Stage 3: Comparison table, reasons, missing information and documents
- The app-built comparison table per category, "Not in policy data" cells, "Show all lenders", why / why-not lines,
  ranked missing details, documents per lender.
- Tests: no value in a cell that the policy data does not state.

### Stage 4: Answer, records and follow-ups
- `PROFILE_RULES` and the CE report changes, the recommendation and placement lines, the record fields, the trace,
  the validator check, every follow-up in 3.10, what-if re-scoring.
- Tests: a full case per main loan type reaches a ranked answer without the live model (fake LLM); scores in the
  answer match the record.

### Stage 5: Screens, tests, documents and release plan
- Table rendering on desktop and 390 px, light and dark; PDF report; admin coverage view.
- Integration and system tests over HTTP, an E2E test (typed case to ranked table to "why not" follow-up),
  `BANK_RECOMMENDATION.md` guide and release note (flag off in production first, then on). Golden tests only with
  the user's OK.

---

## 6. Wording on screen

- Specific: "FOIR 48% on ₹85,000 net salary leaves ₹40,800 for EMIs; covers the ₹45 lakh request at 8.75% over 20
  years", not "good repayment capacity".
- "Bank Fit Score 82/100 (scored on 4 of 5 parts)". Never a score without its band.
- "Policy not loaded for Home Loan: ask the RM", never "not suitable" for a lender the app cannot check.
- Keep "Indicative only. Not a sanction. The lender makes the final decision." on every result.

---

## 7. Final acceptance

- With `BANK_COMPARE=off`, every existing test passes unchanged and answers are as before.
- With it on, a typed case in any supported language gives a ranked list with scores, a comparison table, reasons,
  missing details, documents and a first-approach recommendation.
- Every score, rank and number comes from code, matches the stored record and can be traced to a rule check or a
  formula; no lender without a loaded rule has a score or a "suitable" label.
- No model call added; the full non-golden test run passes.
