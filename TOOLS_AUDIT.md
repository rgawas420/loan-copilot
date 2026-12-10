# Tools: Stage 0 audit (2026-12-08)

Audit for [PARTNER_TOOLS_PROMPT.md](PARTNER_TOOLS_PROMPT.md). No code was changed. Data counts come from the local
copy (`var/kb_index.db`, `data/Urban_Money_RAG_Data`); production may hold more.

## Summary

| Tool | What exists today | Work needed | Size |
|------|-------------------|-------------|------|
| EMI / FOIR / LTV / DSCR calculators | All formulas exist and are tested; New Chat already uses them for typed questions | Screens, 4 API routes, a structured schedule, 3 small fixes | Small |
| Knowledge Series | Nothing | New lessons table, admin screen, user screens, 20 drafts | Medium |
| Company Category Check | A per-lender "approved company" rule exists but is empty; 2 real category lists sit in the KB as plain text | Parse lists into a table, name matching, screen | Medium |
| Bank-wise PIN Code List | A per-lender PIN rule exists but is empty; about 30 PIN files from about 20 lenders sit in the KB as plain text | Parse lists into a table, screen | Medium |
| CIBIL Check (Rs 100) | Nothing: no bureau link, no one-time payment | Bureau provider, OTP consent, one-time Razorpay payment, report screen | Large; blocked on a bureau agreement |

## 1. Calculators

### What exists
Two formula files, both code only (no model call), each result carrying its formula, inputs, assumptions and
warnings (`Result` in `app/rag/calculators.py`):

| Tool | Functions to use | File |
|------|------------------|------|
| EMI | `loan_emi`, `schedule` (year-wise), `part_prepayment`, `outstanding`, `tenure_from_emi`, `stress_emi` | `calculators.py`, `calc_masters.py` |
| FOIR | `foir` (net or gross), `foir_grid` (room and loan at each limit), `available_emi`, `post_loan_foir`, `required_income` | both |
| LTV | `ltv` (market / agreement / lower of), `margin_money`, `min_property_value`, `ltv_cap`, `blended_ltv` | both |
| DSCR | `dscr`, `dscr_required_cash`, `dscr_after_loan`, `max_by_dscr`, `dscr_headroom` | both |

Checked by hand: Rs 10 lakh at 9% for 5 years gives EMI Rs 20,758, interest Rs 2,45,501 (correct). The two EMI
codes (`eligibility.emi` and `calc_masters.factor`) agree to the paisa. FOIR, LTV and DSCR give the expected
figures. New Chat already answers typed questions ("EMI for 25 lakh at 9.5% for 20 years") through
`app/rag/typed_calc.py`; the tool screens can call the same functions.

There is **no calculator route or screen** today. The only formula routes are admin formula approvals
(`/admin/formulas` in `app/api/doc_chat.py`).

### Problems found (not fixed yet)
1. **Fractional tenures mismatch.** `eligibility.emi` rounds the months (`round(years × 12)`) but
   `eligibility.emi_to_principal` does not. At 2.55 years, the EMI of a Rs 10 lakh loan turns back into a loan of
   Rs 9,88,667 instead of Rs 10,00,000. This affects `foir_grid`'s "loan the room supports" and the eligibility
   `max_loan` only when the years are not whole months. **Fix:** round the months in `emi_to_principal` too (as
   `calc_masters.pv` already does). The tools take months, so they avoid it either way.
2. **The schedule is text only.** `calc_masters.schedule` returns rows like "interest ₹83,270 · principal ...".
   The EMI screen needs numbers for a table and chart. **Fix:** add a structured version (month-wise list of
   interest, principal, balance) and have the text version use it.
3. **DSCR accepts bad inputs quietly.** A negative depreciation is accepted, and a loss-making year shows DSCR
   "-0.30" with only "below 1.25". **Fix:** refuse negative depreciation, interest and debt service; for a negative
   cash flow, say "cash flow is negative: the business cannot service debt from profits".
4. **EMI rounding.** The EMI is shown rounded to the nearest rupee; banks usually round it up to the next rupee.
   Totals can differ from a bank's sheet by a few rupees. Recommendation: keep it as it is and add the note
   "Bank figures may differ by a few rupees due to rounding".
5. **No RBI LTV slabs anywhere.** Lender slabs exist (`ltv_slabs` in `bank_compare.py`), but the RBI home-loan
   ceilings are not in code. Add them as a labelled default: loan up to Rs 30 lakh 90%, above Rs 30 lakh up to
   Rs 75 lakh 80%, above Rs 75 lakh 75%.

### Reuse for share and PDF
- PDF: Document Chat's answer report (`app/services/doc_chat_report.py`, PyMuPDF) can render a calculator's
  table; no new PDF library is needed.
- Indian number input: `eligibility.num` and the Indic number code already read "10 lakh", "1.5 cr", "10,00,000".

## 2. Knowledge Series
Nothing exists: no lessons table, no screen. Nearest pieces: the multilingual strings
(`app/assets/language/*.json`), the KB approval pattern (draft then admin approves), and the Markdown answer
renderer (`frontend/src/components/Markdown.jsx`). Build it as its own small table and screens; it needs no
model call if lessons are admin-written.

## 3. Company Category Check (Personal Loan)

### What exists
- Rule fields in `app/rag/policies.py`: `employer_categories` (Listed / Unlisted / MNC / Government / Other),
  `approved_companies`, `min_salary_by_category`. Checklist point 20 asks for them, and `rules.py` (lines 247-269)
  checks them.
- **Approved policy facts loaded for these fields: 0** (out of 1,925 approved facts). So today no lender has a
  company rule.
- Company files in the KB (stored as searchable text, not as a table):

| File | Lender (as tagged) | What it really holds |
|------|--------------------|----------------------|
| Utkarsh Company List.xlsx (6.8 MB, ~47,000 rows) | Utkarsh SFB | **Real category list**: employer name, category (CAT A / B / C ...), business units, date |
| Latest company list_IDFC_Mar.xlsx | IDFC First Bank | Category list expected; file is not on this machine (check on the server) |
| FatakPay Company list.xlsx | not tagged | Not on this machine; check on the server |
| NEW COMPANY LIST - IDFC.xlsx (11.4 MB) | IDFC First Bank | **The sheet read is a PIN list** ("380051, Ahmedabad, Serviceable"), not companies. Mislabelled or multi-sheet; recheck |
| Company Masters 6th August2026.xlsx (93,345 rows) | not tagged | Only employer ID and name, **no category**. Looks like one lender's LOS employer master; lender unknown |

### Problems found
1. **The approved-company rule fails on spelling.** `rules.py` line 255 compares names after only lower-casing
   and trimming spaces, so "Infosys Ltd" does not match "INFOSYS LIMITED" and the case is marked "Not eligible"
   for that lender. The tool needs proper name normalisation (Pvt / Private, Ltd / Limited, punctuation, "The"),
   and the rule should use the same normaliser.
2. **"Not on list" is treated as a hard fail.** For a full approved-list lender that is right; for a category list
   (Utkarsh-style), a company not listed is usually "Category D / unlisted", which may still qualify at a higher
   salary. Each list must say which kind it is (decision 6).
3. `employer_categories` uses a generic vocabulary (Listed / MNC / Government), while the lender lists use their
   own names (CAT A, Super A, Cat 1). The tool should show the lender's own category name, and the minimum salary
   table must be keyed by those names.
4. Company lists are already partner-only (`PARTNER_DOC_TYPES` includes "Company list" in
   `app/core/permissions.py`). The tool should keep that: customers do not see it.

## 4. Bank-wise PIN Code List (Personal Loan)

### What exists
- Rule fields: `pins_allowed`, `pins_excluded` (prefixes allowed, e.g. "4110"), checked in `rules.py` (lines
  159-167) and listed in the checklist. **Approved facts loaded: 0.**
- PIN-to-place lookup: `app/services/places.py` `pin_place` (India Post API, cached in `var/places_cache.db`).
- Chat answers "is 411001 serviceable?" today only by text search over the list files (`app/rag/lookup.py`), not
  from a table.
- A structured "serviceability" import exists (`app/services/structured_package.py`, `serviceability.csv`) but
  holds one unnamed lender's SME list (status "listed_unverified").
- PIN files in the KB (about 30). Tagged with a lender: Fibe, Finnable, IDFC First Bank, Indifi (BL), IndusInd,
  Bajaj Finserv (NTB PL master, 7,688 active PINs plus a 3,985-row **negative area** list), Protium, Aditya Birla
  (PL and BL), Hero FinCorp. **Not tagged with a lender** (name only in the folder): Aditya Birla Digital, FatakPay,
  Fibe (updated), Flexi Loan, InCred, IndusInd VPL, Kissht, Money View, Muthoot (BL), Poonawalla, Prefr, South
  Indian Bank (2 files), Unity SFB (2 files), "Pin Code Master - Updated - 24th June", "SME serviceable pincodes".

### Problems found
1. Every file has its own layout: a bare PIN column (Fibe), PIN + state (Protium), PIN + location + SOL + type
   (IndusInd), PIN + city + state + RH names + status (Bajaj), a separate negative-area sheet (Bajaj). Each needs a
   column mapping at import; a one-size reader would misread some.
2. About half the files have no lender tag. The lender must be set at import (the folder name suggests it; an admin
   confirms).
3. Some lenders have two files (Unity, SIB, Fibe, IndusInd): only the newest version should count.
4. Several lists are for Business Loan (Indifi, Muthoot, ABFL Udyog, SME list), not Personal Loan. Store the
   product per list; the PIN tool filters by product.
5. The Bajaj sheet holds RH / ZH names. Treat them like RM contacts (partner-only, never sent to a model).

## 5. CIBIL Check (Rs 100)

### What exists
- No credit bureau connection of any kind.
- CIBIL is only a typed answer in intakes (`cibil`, "Not Checked", `bureau_consent` in `car_intake.py`).
- Payments (`app/services/payments.py`): Razorpay **Subscriptions only**, plus `add_charge`, which adds a charge
  to a subscription's next invoice. There is **no one-time payment** (Razorpay Orders), so Rs 100 for a
  customer without a subscription is not possible today. Razorpay keys are not set in production (memory: paid
  plans hidden, no Razorpay).
- GST invoices exist (`app/services/invoices.py`) and can be reused for the Rs 100 receipt.
- `MockProvider` gives a pattern for a mock bureau.

### What it needs
1. A **bureau agreement**: TransUnion CIBIL directly, or an authorised aggregator. Without it the tool can be
   built and tested on a mock but cannot go live.
2. One-time Razorpay Orders in `payments.py` (create order, verify signature, webhook, refund).
3. OTP to the customer's mobile: the app has no SMS/OTP service today (login is Google-only). An SMS provider is
   needed, or the bureau/aggregator's own consent OTP.
4. Encrypted report storage and a deletion job.

## 6. Account types and menu
- `app/core/permissions.py` `FEATURES` decides who sees what (partner / customer); the menus are drawn from
  `/api/auth/me` `features`. Add `tools_calculators`, `tools_knowledge`, `tools_company`, `tools_pincode`,
  `tools_cibil` there.
- Menu: `frontend/src/components/Sidebar.jsx` (side links such as Support). A "Tools" side link fits beside it.
- `ACCOUNT_TYPES` is off in production, so today everyone is treated as a partner.

## 7. Decisions for the user

| # | Decision | Recommendation |
|---|----------|----------------|
| 1 | Credit bureau partner | An authorised aggregator: faster to sign and usually includes the consent OTP. Direct CIBIL membership takes longer. |
| 2 | Who can pull a CIBIL report | Both: partners (with the customer's OTP) and customers for themselves |
| 3 | Price | Rs 100 including GST (simple for the customer) |
| 4 | Failed pull or "no record found" | Full automatic refund on failure; for "no record", refund too (the customer got nothing) |
| 5 | Report retention | 30 days, then delete; the summary figures copied into a case stay with the case |
| 6 | Which tools customers see | Calculators, Knowledge Series, CIBIL Check (self). Company and PIN lists partners only |
| 7 | Company lists: approved list or category list? | Mark each list's kind at import. Approved list: "not listed" = not eligible. Category list: "not listed" = "Not in list" (no fail) |
| 8 | Unknown-lender files (Company Masters with 93k names; ~15 untagged PIN files) | Admin tags each at import; files nobody can tag are left out |
| 9 | Knowledge Series authoring | Admin-written; I draft the 20 starter lessons in code (no model cost); admin edits and approves |
| 10 | Free plan | Calculators and Knowledge Series free for everyone, outside the 2-question limit |
| 11 | Fix the 3 calculator problems in Stage 1 (fractional tenure, DSCR validation, structured schedule) | Yes |
| 12 | Fix the company-name matching in `rules.py` during Stage 3 | Yes (it is a real bug today, though no list is loaded yet) |

**Taken 2026-12-08 (Stage 5):** 1: build on a mock provider now; the real bureau is chosen later and no real call
is made until its keys are set on the server. 2: partners (with the customer's OTP) and customers for themselves.
3: **Rs 100 + GST (Rs 118 charged)**, not the recommendation. 4: full automatic refund on a failure and on "no record
found"; a retry within 24 hours is never charged twice. 5: the report is kept 30 days, then deleted; summary figures
copied into a case stay with the case.

## 8. Suggested order
Stage 1 (calculators) and Stage 2 (Knowledge Series) can start now. Stages 3 and 4 need decisions 7 and 8 and,
for the files missing on this machine, a copy from the server or Drive. Stage 5 (CIBIL) needs decisions 1-5 and a
signed bureau agreement before it can go live; it can be built on a mock earlier.
