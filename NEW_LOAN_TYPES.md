# Four business loan types: guide and release plan

New Chat can take a case for four business loans, each with its own intake built from the partner's 15 questions:

| Loan type (chip) | Covers | Questions (all branches) |
|---|---|---|
| Project Finance | new venture, expansion, modernisation (not real-estate Construction Finance) | 40 |
| Machinery Loan | new or used machine, refinance of an owned machine, takeover of a machinery loan | 41 |
| Medical Equipment Loan | practitioner, clinic, diagnostic centre or hospital; new, refurbished or imported | 43 |
| MSME Loan | term loan, CC/OD or both; fresh, enhancement or takeover; CGTMSE screen | 45 |

A partner answers fewer questions than the count, because branch questions are asked only when they apply ("For a
takeover…", "If the site is leased…"). The common questions (name, mobile, home PIN, age, overdue, settled, urgency)
are asked once. The build prompt is [NEW_LOAN_TYPES_PROMPT.md](NEW_LOAN_TYPES_PROMPT.md). The audit, the question
split and the owner's decisions are in [NEW_LOAN_TYPES_AUDIT.md](NEW_LOAN_TYPES_AUDIT.md).

## 1. The switch

`NEW_LOAN_TYPES` in `.env`, `off` by default. `/api/health` reports it as `"new_loan_types": true|false`.

| Value | Partners see |
|---|---|
| `off` | Exactly what they saw before: the same chips, the old 15 Machinery Loan questions, the same answers and API responses. A new type sent to the API is refused (422). |
| `on` | Project Finance, Medical Equipment Loan and MSME Loan join the chips. Machinery Loan asks the new questions. Typed descriptions route to the new types. |

There is no `shadow` and no per-account limit. The intakes, figures and red flags make no model call, so there is
nothing to watch in shadow.

## 2. What a partner gets with `on`

**Questions.** Each question has a heading such as "5 of 15 · Project cost". Every question must be answered. Unusual
answers are confirmed before they are accepted, for example:
- promoter contribution under 15-25% of cost;
- a lease that ends before the loan does;
- a used machine older than its useful life;
- receivables over 90 days, or CC/OD use over 90%;
- a monthly figure typed as yearly.

"Do Not Know" is offered only where a partner may really not know on the spot (enquiries, overdues, valuation,
residual life, subsidy received, CGTMSE in an old sanction). It is stored as its own value and never counts as a pass
or a number. The document question is a set of chips: the partner ticks several, then Done.

**Typed descriptions.** "MSME, Udyam micro, wants 40 lakh CC, turnover 2.1 cr, CGTMSE" fills what it says and the
intake asks only what is missing. This works in English and Hinglish. "msme", "sme", "Udyam" and "CGTMSE" mean MSME
Loan. "unsecured business loan" stays Business Loan. "CT scan", "MRI" and "dialysis machine" mean Medical Equipment
Loan. "machine refinance", "used machine", "purani machine" and "machinery" mean Machinery Loan. "DPR", "project loan",
"greenfield" and "new plant" mean Project Finance. The words are in `business_intake._ROUTES`.

**The result.** The normal 7-section answer, plus a "<loan type>: figures from the answers" table. Each row names
its inputs. All figures come from `app/rag/business_figures.py`, never from the model:

| Loan | Figures |
|---|---|
| Project Finance | cost by head, means of finance and funding gap, promoter share and balance due, debt-equity, DSCR, months to first revenue and the moratorium, break-even utilisation |
| Machinery Loan | eligible asset value, LTV, margin and funding gap, machine age at loan end against its useful life, takeover amount (foreclosure + top-up), EMI room, payback |
| Medical Equipment Loan | eligible equipment value, margin, monthly surplus from procedures, instalment cover, DSCR from receipts, collection lag |
| MSME Loan | term loan on cost less margin, working capital (turnover method, drawing power, holding period), existing limits and use, DSCR, CGTMSE screen |

Rules the figures keep:
- A figure whose input was not given is left out. It is never filled in: no EMIs given is not zero, and no valuation
  is not the invoice price.
- A promoter or margin shortfall is shown as a funding gap, never as a higher loan.
- Numbers that are not the lender's are labelled "illustrative" or "assumption". These include the 1.25 minimum
  DSCR, the 20% promoter share, rates and margins, and the CGTMSE ceiling.
- The CGTMSE line reads "Looks eligible to be screened for CGTMSE cover; the lender applies for it". It never says
  "eligible for CGTMSE".

Red flags are market norms, not lender rules. They include approvals pending, a lease shorter than the loan,
contribution not yet brought in, subsidy counted before it is received, break-even above 70%, a refinance with no
invoice, a machine already charged, refurbished equipment with no valuation, an unregistered practitioner,
over-used CC/OD, overdue receivables, and an existing CGTMSE cover on the same facility.

**Lenders.** No lender has rules loaded for these four products today, so every lender is "Unverified / lender rule
not loaded". The result never shows a match, and it reads the knowledge base for general guidance. RM lists are
searched under the names they use: MSME, Term Loan, Machinery loan and Medical Equipment Loans. The answer says which
names it searched.

**Documents and checklist.** On first start, 21 documents-list lines for the new types are seeded once, for example
DPR, Udyam certificate, quotation and AERB approval. Admins edit them in Admin › Data quality › Document
checklist. With `LOAN_CHECKLIST=on`, the 21-point checklist applies its asset checkpoints to Machinery, Medical
Equipment and Project Finance, and its facility checkpoints to Machinery, MSME and Project Finance.

## 3. Admins

- **Lender facts.** Policy facts accept the new loan types, through the same approval flow as any other fact. A fact
  filed under "MSME Loan" or "Medical Equipment Loan" keeps that product. Other spellings are read as before, so
  "MSME" alone still means Business Loan there. An approved fact becomes a rule the result can use. Until then the
  lender stays Unverified. Six fact kinds exist for these loans. Each is checked against the figure the partner
  sees:

  | Fact kind | Written as | Checked against |
  |---|---|---|
  | `min_dscr` Minimum DSCR | `1.25` | the DSCR figure (instalment at an illustrative rate) |
  | `min_promoter_share` Minimum promoter contribution | `25%` | promoter / customer / borrower share of cost |
  | `ltv_by_condition` Maximum LTV by asset condition | `New 85%, Used 65%, Refurbished 60%` | Loan to value, for the asset's condition (a used, refinanced or taken-over machine is Used) |
  | `max_asset_age` Maximum machine age at loan end | `15` | Machine age at loan end (Machinery only) |
  | `cgtmse_accepted` Lends under CGTMSE cover | `Yes` / `No` | MSME cases asking for funding without collateral; `No` is a deviation, not a rejection |
  | `udyam_classes` Udyam classes accepted | `Micro, Small` | the Udyam class answer (MSME only) |

  A program is built from facts when it has a minimum CIBIL and two other criteria. The four business criteria
  count towards the two (minimum DSCR, minimum promoter share, LTV by condition, machine age). A figure the answers
  do not give makes its check unknown, never a pass. The CSV template in Policy facts has one example row per kind.
- **CGTMSE ceiling.** File it once as the fact `cgtmse_ceiling` under the lender "CGTMSE": value `10 crore`, source
  type regulator, with the scheme's URL and the date it applies from. Once approved, the CGTMSE screen uses it and
  says "an approved fact". Until then it uses the labelled assumption in `business_figures.py`. It is a scheme
  figure: no lender program is ever built from it.
- **Saved chats.** A Machinery Loan case started on the old questions still opens and shows its result. If it is
  continued with the switch on, it is asked only the new questions it has not answered. Nothing is migrated or
  deleted.
- **Personal names never reach a model or a web search.** This covers promoters, the borrower entity, the supplier,
  buyers, existing lenders and hospitals (`PERSONAL_KEYS`).

## 4. Tests

| Suite | What it covers |
|---|---|
| `tests/test_business_intake.py`, `test_business_typed.py`, `test_business_figures.py`, `test_business_answer.py` | every branch's question order, validation and confirmations; typed details in English and Hinglish; hand-worked figures; a full case per type to a recommendation without the live model; switch off = old behaviour |
| `tests/test_business_rules.py` | the six fact kinds read only when safe; programs built from them; each check against the code's figures, unknown when a figure is missing; the CGTMSE ceiling from an approved fact; facts keep the new product names |
| `tests/system/test_system_business_loans.py` | the real server over HTTP: each type from its chip through all 15 headings to a result with its figures; list and tick-several checks; switch off |
| `tests/e2e/test_e2e_business_loans.py` | the web app in Chromium: each type from its chip to the result's figures table; switch off shows the old chips |

Last run (2026-11-25): system 6 passed, E2E 5 passed. Golden tests were not run: they need the owner's OK.

## 5. Release plan

Each step needs the owner's go-ahead.

**Before the first deploy**

| # | Step | Why |
|---|---|---|
| 1 | Commit stage 5 on `byok` with the branch going out | Deploys use `git archive`, so uncommitted work does not ship |
| 2 | Full non-golden test run, plus `pytest tests/system tests/e2e` | The new types are covered with the switch on and off |
| 3 | Owner checks the illustrative numbers and the CGTMSE ceiling in `app/rag/business_figures.py` (top of the file) | Partners see them in answers, labelled |

**Step 1: deploy with `NEW_LOAN_TYPES=off`.** Partners see no change. Back up first (`deploy/backup.sh`). Add
`NEW_LOAN_TYPES=off` to the server `.env` so the setting is explicit. Check that `/api/health` shows
`"new_loan_types": false` and that existing Machinery Loan chats open and finish as before. The 21 documents-list
lines are seeded now; check them in Admin › Data quality › Document checklist.

**Step 2 (optional, owner's OK and cost): golden run** on a staging copy with `NEW_LOAN_TYPES=on`. This checks that
the existing cases' outcomes did not move. It costs about ₹420 and takes about 1.5 hours.

**Step 3: `NEW_LOAN_TYPES=on`** and restart. Check `/api/health`, then run one case per type as an admin. For about
a week, watch:
- thumbs-down and support messages on these loan types;
- intakes abandoned partway (the longest is MSME, with up to 45 questions);
- RM lists that come back empty for a type. On production, check the "Type of Loan" names in the banker directory;
  Project Finance had no local rows.

**Rollback**

| Problem | What to do | Time |
|---|---|---|
| The intakes or answers misbehave | `NEW_LOAN_TYPES=off` in `.env`, restart | About a minute |
| The code itself | Redeploy the previous commit | One deploy |

With the switch off, a case of a new type saved while it was on still opens. If it is continued, it is asked only the
common questions. Switch back on to finish it on its own questions. The seeded documents-list lines stay in place; the
old code ignores them.

## 6. Open points

- **No lender facts yet.** The fact kinds exist (section 3), but no lender's values have been filed. Until the
  credit team files and approves them, every lender stays Unverified for these loans. The CGTMSE ceiling fact is also
  still to be filed.
- **No lender parameter sets** for medical, MSME or project loans. The 6 machinery sets are all PENDING.
- **A credit report per type**, like Construction Equipment's 8 sections, was deferred to later (audit decision 7).
