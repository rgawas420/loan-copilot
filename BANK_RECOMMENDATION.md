# Bank recommendation and comparison

For admins and developers running 9paisa Loan Copilot. Built from [BANK_RECOMMENDATION_PROMPT.md](BANK_RECOMMENDATION_PROMPT.md);
the audit and the approved decisions are in [BANK_RECOMMENDATION_AUDIT.md](BANK_RECOMMENDATION_AUDIT.md).

## What partners see

With `BANK_COMPARE=on`, a customer case typed in New Chat (any supported language) is answered with the usual seven
sections, and "Suitable lenders" opens with:

1. **The recommendation**: "Approach first: Alpha Finance (Bank Fit Score 86/100, Eligible)", two alternatives, and
   what to do when too few lenders could be scored. It is also the case summary's first line.
2. **Lender comparison**: one row per lender, ranked. Each row shows the band, the score and the parameters that matter
   for the loan type, plus whether the lender has an RM in the customer's city. The first 5 rows are shown;
   "show all lenders" lists up to 15.
3. **Why and what to clear**: for each lender, the rules it meets and what fails, needs approval or is still to confirm.

"Missing information" starts with the details the lenders' rules could not check, most decisive first, for example
"CIBIL score: needed by 4 lenders' rules; up to 15 more points". "Documents required" adds each lender's own approved
document list. The questionnaire result card shows the same comparison under "Suitable lenders".

Follow-ups that work: "why not ICICI?" (its score, place and reasons), "compare SBI and HDFC", "other than above",
"show all lenders", "only NBFCs" / "PSU banks only", "lowest rate first", and what-if changes ("CIBIL is 760").

## How the score works

The rules engine (`app/rag/rules.py`) checks the case against each lender's loaded program; the score only adds up
those checks.

| Part | Points | From |
|---|---|---|
| Eligibility rules | 35 | profile, age, income, vintage, turnover, legal, property, location, PIN, checklist rules |
| Repayment capacity | 25 | the lender's own FOIR (or DSCR) against the request |
| Credit behaviour | 15 | CIBIL, overdue and settlement (when the lender bars them), enquiries, bounces, DPD |
| Security and amount | 15 | LTV (also by loan-amount slab), amount range, asset rules |
| Policy confidence | 10 | verified within 90 days = 10, older = 5, no date or sample data = 0 |

- A pass earns full points, a deviation half, and an unknown or failed check nothing.
- A part the lender has no rule for is left out, and the score is rescaled ("scored on 4 of 5 parts"). With fewer than
  3 parts there is no score ("Too few rules to score").
- A failed rule puts the lender in Not eligible, capped at 39. A missing detail or a deviation puts it in Conditional,
  capped at 79.
- A lender whose rules pass but say nothing about the customer's property type is Not verified, capped at 79.
- A lender with no rules for the loan is Not verified, with no score. It is listed after the scored lenders, and is
  never called suitable.
- Order: band first (Eligible, Conditional, Not verified, Not eligible), then the score before the cap, then fewer
  failed rules and open items, then the RM lists' order.
- The app's illustrative FOIR and the overdue / settlement questions every program carries are not lender rules, so
  they never earn points.
- Payout is never part of the score, the order or the table.

## Where table values come from

In this order, with the status kept on each cell:
1. the lender's loaded rule (`data/policies/*.yaml`, including `approved_facts.yaml`);
2. an admin-approved policy fact for this loan's product, for this customer's profile or everyone, and for the slab
   holding the requested amount;
3. an admin-verified Document Chat parameter set.

Anything else reads **Not in policy data**. Two approved values for the same cell are both shown, marked "values
differ: confirm". A column no lender states is left out and named under the table.

## Data upkeep (what improves the results most)

The comparison is only as good as the approved facts. From the 2026-11-29 audit (production):
- 2,064 facts have no product and 900 have "unknown": they never reach any table. Give them their product.
- Lender spellings that are one lender ("ICICIBank" / "ICICI Bank", "InduslndBank" / "IndusInd Bank") split its data.
- Odd values are shown as they are: for example an ICICI rate of 27.85%, a Jio minimum income of ₹3,20,000, and an
  HDFC Personal Loan FOIR that gives a maximum loan of ₹0. Check them in Admin › Policy facts.
- An LTV slab table becomes a rule only when it starts at zero and has no gap or overlap, one value per slab. Most
  slab facts today give two values for the same slab or have no product.
- Lender types (bank / NBFC / HFC) are used only once an admin has checked them (Admin › Institutions).

## Settings

| Setting | Values | Notes |
|---|---|---|
| `BANK_COMPARE` | `off` (default), `on` | needs `AI_ENGINE=on`; restart the app after changing it, so `approved_facts.yaml` is rebuilt with slab LTVs and approval dates |

## Code

| File | Does |
|---|---|
| `app/intelligence/bank_case.py` | the one rules case (with where each detail came from), the subcategory, the lender universe |
| `app/intelligence/fit_score.py` | Bank Fit Score, ranking, `for_profile`, `for_results` |
| `app/intelligence/bank_compare.py` | comparison cells, table, why lines, missing details, documents |
| `app/intelligence/bank_recommend.py` | New Chat (`for_profile`), result card (`for_questionnaire`), answer blocks and rules |
| `app/services/fact_programs.py` | with the switch on: LTV slab rules and approval dates |
| `app/services/recommendations.py` | `scores` column: what was shown, for follow-ups |
| `app/intelligence/validator.py` | `score_issues`: a score in the answer must be the app's |
| `frontend/src/components/ResultView.jsx` | `BankComparison` on the result card |

Tests: `tests/test_bank_case.py`, `test_fit_score.py`, `test_bank_compare.py`, `test_bank_recommend.py`.

## Release plan

1. Deploy with `BANK_COMPARE` unset (off). Check that answers are unchanged and the app is healthy.
2. Admins clean up the facts listed under Data upkeep, starting with product names and lender spellings.
3. Set `BANK_COMPARE=on` on a copy or locally with a production data snapshot, and read 10-20 real cases per main loan
   type (Personal, Business, Home Loan, LAP). Check scores against the lenders' actual policies.
4. Golden tests with the switch on (only with the owner's OK: they cost money and about 1.5 hours).
5. Switch on in production; watch Admin › Answer quality for removed lines ("A lender detail the app could not
   confirm was removed") and score issues for a week.
6. Rollback: `BANK_COMPARE=off` and restart. Records made while on keep their scores; nothing else changes.

## Known limits

- Most lenders have no loaded rules, so most rows are Not verified. Scoring needs approved facts that build rules
  (a minimum CIBIL and two more criteria).
- With Conditional capped at 79, every Conditional lender with a high raw score shows 79; the order inside the band
  still uses the score before the cap.
- A fact's customer category is matched by words ("cash salaried program" counts as salaried); its text is shown with
  the value so the partner sees the condition.
- Co-applicant income is not added to income; each lender decides whether to count it.
