# Category-wise New Chat questionnaire: guide and release plan

The case questionnaire in New Chat asks the partner's category-wise questions from *new quationary in new chat
section.pdf* (2026-11-25). It replaces the old question sets, their "needed to match lenders first" ordering, the
car flowchart intake, and the 21-checkpoint question order.
- The build prompt is [NEW_QUESTIONNAIRE_PROMPT.md](NEW_QUESTIONNAIRE_PROMPT.md). It contains the PDF's full text.
- The audit, the question split, the owner's decisions and the measured lengths are in
  [NEW_QUESTIONNAIRE_AUDIT.md](NEW_QUESTIONNAIRE_AUDIT.md).

## 1. The switch

`NEW_QUESTIONNAIRE` in `.env`, `off` by default. `/api/health` reports it as `"new_questionnaire": true|false`.

| Value | What partners see |
|---|---|
| `off` | New Chat exactly as before: the same questions, order, headings, answers and API responses. |
| `on` | Every loan type on the chips except "Other" asks its PDF category. "Other" keeps today's questions (decision 4). |

**Turn on `NEW_LOAN_TYPES` before, or together with, `NEW_QUESTIONNAIRE`.** The four business loans (Project
Finance, Machinery Loan, Medical Equipment Loan, MSME Loan) need it for their figures, red flags and lender checks.
With `NEW_LOAN_TYPES=off`, Machinery Loan keeps its old questions.

## 2. What a partner gets with `on`

Every category asks, in this order:
1. **Customer:** name, mobile, current overdue, settled / written off, urgency (decision 5).
2. **The PDF's sections, in PDF order.** A branch section is asked only when its answer leads there. For example,
   Home Loan's "A. Builder purchase" is asked only for a new purchase, and LAP's "D. Overdraft" only for an OD. Each
   compound PDF question is split into checked answers (decision 7).
3. **Checking points:** only the page-1 points the category's own list leaves out (decision 10). Examples: company
   category and salary credits for Personal Loan; age, PIN and CIBIL for LRD and Construction Finance; the 6-month
   enquiry count where the PDF asks only the past month.

Each question has a heading such as "A. Builder purchase · 4 of 7 · Agreement value". The PDF's sections are
numbered as the PDF numbers them. The checking points count only the points the case is asked. Every question is
required, unusual answers are confirmed, and "Do Not Know" is offered only where a partner may really not know.

| Category (chip) | Sections | Answers |
|---|---|---|
| Personal Loan | 12 PDF questions | 23-27 |
| Business Loan | 12 (self-employed business) | 36-42 |
| Professional Loan | term loan, overdraft or equipment (decision 2) | 34-41 |
| Home Loan | 10 common + A builder / B resale / C balance transfer / D self-construction | 48-55 |
| LAP | A profile + B property, then C TL or D OD, + E BT / top-up | 51-71 |
| Working Capital | 10 | 38-43 |
| Car Loan | A new / B used / C refinance / D BT or top-up (replaces the flowchart: decision 3) | 46-50 |
| Commercial Vehicle | 10 common + 3 for the vehicle type (7) + 2 for the request (4) | 46-53 |
| Construction Equipment | 10 common + 3 for the equipment type (7) + 2 for the request (4) | 47-50 |
| Education Loan | A India / B abroad / C BT or additional funding | 46-53 |
| LRD | 15 | 45-51 |
| Construction Finance | 15 | 47 |
| Project Finance, Machinery, Medical Equipment, MSME | the business intakes, unchanged | 39-49 |

**What stays the same.** Keys shared with the rest of the app keep their meaning and stored values. For example,
Home Loan's purpose is still "New Purchase" or "Resale", the facility is still "Term loan (TL)", and a car case is
still filed as New Car or Used Car. So the rules engine, the figures, the documents list, RM lists and saved chats
read these cases as before.

**What is worked out from the answers** (code only, never assumed):
- the latest year's turnover, profit, receipts and ITR income, from the two-year answers;
- LAP's Residential / Commercial / Industrial, from the property type;
- LRD's rent: what reaches the owner after TDS;
- Construction Finance's promoter contribution and receivables;
- a car balance transfer's loan amount: closure plus top-up;
- the vehicle or equipment cost for LTV, from the request;
- the education course cost: in rupees only, never converted.

**Saved chats.** A case started on the old questions opens and shows its result. If it is continued, it is asked
only what it has not answered. An old answer moves to its new key, and an old option to its new one (for example
"BT + Top-up" becomes "Balance Transfer", and the flowchart's "Refinance / top-up" becomes "Refinance of owned
car"). Nothing stored is deleted.

**Elsewhere, with `on`:**
- The free-text reader's existing model call lists only the category's questions once the loan type is known. That
  is about 600-2,000 tokens instead of 4,500. No model call was added.
- The case sheet groups answers by section.
- An admin can keep a documents-list line to one branch, such as "Refinance of owned car" or "Study abroad".
- For Construction Finance and Project Finance, checkpoint 7 says the project is judged on its cash flows (DSCR), not
  FOIR.
- A self-construction Home Loan's LTV is worked on the plot value plus the construction estimate.

## 3. Where the code is

| File | What it holds |
|---|---|
| `app/rag/category_flow.py` | the registry and the selection engine: sections, branches, headings, derived answers, saved-chat keys |
| `app/rag/categories.py` | the categories, one block per PDF category (audit section 3) |
| `app/rag/questionnaire.py` | routes to the registry when the switch is on and the category is built (`cflow.applies`) |

To change a question, edit its category in `categories.py` and its test. Keep a shared key's meaning, or give the
answer a new key.

## 4. Tests

| Suite | Covers |
|---|---|
| `tests/test_category_flow.py` | the engine: order, branches, headings, saved-chat keys, the matching minimum, the API, switch off |
| `tests/test_categories_stage2.py` - `stage5.py` | every category and branch walked to a complete case; derived answers; checks; names never reach a model; the downstream changes; switch off |
| `tests/system/test_system_new_questionnaire.py` | the real server over HTTP: whole categories (LAP OD, Education abroad, MSME) to a result; switch off |
| `tests/e2e/test_e2e_new_questionnaire.py` | the web app: Personal Loan, Home Loan and Car answered on screen to the result; 390 px in light and dark |

Last run (2026-11-25): 3,285 unit and integration tests passed; the new system (4) and E2E (5) tests passed. Golden
tests were not run: they need the owner's OK.

## 5. Release plan

Each step needs the owner's go-ahead.

**Before the first deploy**

| # | Step | Why |
|---|---|---|
| 1 | Commit the work on `byok` with the branch going out | Deploys use `git archive`, so uncommitted work does not ship |
| 2 | Full non-golden run, plus `pytest tests/system tests/e2e` | Covers both switches on and off |
| 3 | Owner walks one case per category on a local server with both switches on | The length and wording are the owner's call (audit section 4) |

**Step 1: deploy with `NEW_QUESTIONNAIRE=off`.** Partners see no change. Back up first (`deploy/backup.sh`), and add
`NEW_QUESTIONNAIRE=off` to the server `.env` so the setting is explicit. Check that `/api/health` shows
`"new_questionnaire": false`.

**Step 2 (optional, owner's OK and cost): golden run** on a staging copy with both switches on, to check the
existing cases' outcomes did not move. It costs about ₹420 and takes about 1.5 hours.

**Step 3: `NEW_LOAN_TYPES=on` (if not already), then `NEW_QUESTIONNAIRE=on`**, and restart. Check `/api/health`. As
an admin, run one case per category. For about two weeks, watch:
- intakes abandoned partway (LAP and Home Loan are the longest);
- thumbs-down and support messages on New Chat cases;
- saved chats continued after the switch;
- the free-text reader's token use in Billing (it should drop).

**Step 4: remove the old code** in a separate change, after the owner confirms production runs well with the switch
on. That covers the old question modules, the car flowchart intake, `checklist_flow`'s reordering and their
switch-off tests. After that, `NEW_QUESTIONNAIRE` is always on.

**Rollback**

| Problem | What to do | Time |
|---|---|---|
| The flow or answers misbehave | `NEW_QUESTIONNAIRE=off` in `.env`, restart | About a minute |
| The code itself | Redeploy the previous commit | One deploy |

With the switch off, a case started on the new questions opens with its answers. If it is continued, the old flow
asks whatever it lacks. Nothing is migrated or deleted either way.

## 6. Open points

- **Length.** Most paths are longer than before (section 2 table). The lever is decision 7: one free-text answer per
  PDF question, instead of the split into checked answers.
- **"Other"** (commercial / industrial property purchase, standalone BT) has no PDF section and keeps today's
  questions.
- **Golden tests** have not been run with the switch on.
