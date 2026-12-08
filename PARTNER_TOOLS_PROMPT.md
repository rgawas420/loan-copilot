# 9paisa Loan Copilot: Tools (CIBIL Check, Knowledge Series, Calculators, Company Category, PIN Code List) (staged build prompt)

Act as a principal SaaS architect, senior full-stack developer and Indian retail and MSME credit expert, working in
the existing 9paisa Loan Copilot repo (FastAPI + React, branch `byok`).

Add a **Tools** area to the app. It has eight tools:

| # | Tool | Who uses it | What it does |
|---|------|-------------|--------------|
| 1 | **CIBIL Check (Rs 100)** | Partner for a customer, or a User for themselves | Paid credit-report pull with the customer's OTP consent, shown as a readable summary |
| 2 | **9paisa Knowledge Series** | Everyone | Short lessons on loans only (FOIR, LTV, CIBIL, BT, top-up, documents, loan types) |
| 3 | **EMI Calculator** | Everyone | EMI, total interest, total payable, year-wise repayment schedule |
| 4 | **FOIR Calculator** | Everyone | FOIR now and after the new EMI, and the most EMI and loan the income supports |
| 5 | **LTV Calculator** | Everyone | LTV on market and agreement value, the most loan at a given LTV, margin money |
| 6 | **DSCR Calculator** | Everyone | DSCR from PAT, depreciation, interest and debt service, and the cash flow a loan needs |
| 7 | **Company Category Check** (Personal Loan) | Partners | Type a company name, see its category with each lender and that lender's minimum salary for it |
| 8 | **Bank-wise PIN Code List** (Personal Loan) | Partners | Type a PIN code, see which lenders serve it, which mark it negative, and which have no list loaded |

**This is an upgrade, not a new engine.** Build on what exists: the formula code (`app/rag/calculators.py`:
`loan_emi`, `foir`, `foir_grid`, `ltv`, `min_property_value`, `margin_money`, `dscr`, `dscr_required_cash`), the
Personal Loan checklist (checkpoint 20, employer category and salary, `app/rag/checklist.py`), the policy facts and
programs (`employer_categories`, `approved_companies`, `min_salary_by_category` in `app/services/fact_programs.py`),
lender name matching, PIN lookup (`app/services/places.py` `pin_place`), the Knowledge Base import and admin approval
flow, billing and payments (`app/services/billing.py`, `payments.py`, `usage.py`, `invoices.py`), account types
(User vs Partner, `ACCOUNT_TYPES`), and multilingual strings. Add no second calculator, matcher, PIN lookup, payment
path or approval flow.

Work one stage at a time. After each stage, stop and report what changed, the test results and anything you found.
Do not start the next stage until the user says so.

---

## 1. Rules that cannot be broken

**Accuracy**
- Every number a calculator shows comes from the existing formula code. No model call in any calculator. If a
  formula in `calculators.py` is wrong, fix it there (with a test) so New Chat and Document Chat get the fix too.
- Company category and PIN code answers show only what an admin-approved lender list says. A company or PIN not in a
  lender's loaded list is **"Not in <lender>'s list loaded in the app"**, never "not approved" or "not serviceable".
  A lender with no list loaded is **"List not loaded"**. Say the list's version date on every result.
- Never "approved", "eligible" or "guaranteed". Every result ends with "Indicative only. The lender makes the final
  decision."
- The CIBIL score and report come only from the licensed credit bureau's response. Never estimate, guess or
  generate a score, and never let a model write or change a figure from the report. If the pull fails, say so and
  refund per the rule in Stage 6.
- Knowledge Series covers loans only. Anything off-topic (stocks, crypto, insurance selling, tax filing advice) is
  refused politely with "This series covers loans only."

**Privacy and law (CIBIL)**
- A credit report is pulled only with the customer's own consent: an OTP sent to the customer's mobile and typed in,
  stored as a consent record (who, when, purpose, IP, consent text version). A partner can never pull a report
  without it. Follow the bureau's and RBI's consent and purpose rules; do not build around them.
- PAN, Aadhaar, date of birth, mobile, address and the report itself never reach a model, a web query or the logs.
  Store the report encrypted, show it only to the person who paid for it (and admins with a logged reason), and
  delete it after the retention period the user decides (Stage 6 decision).
- Mask PAN and mobile on screen (`ABCxx1234F`, `98xxxxx210`).

**Process**
- Do not run golden tests, golden seeds or the release gate without the user's explicit OK.
- Do not deploy, change a server `.env`, or touch production data without the user's explicit OK.
- Do not commit unless asked. Check `git status` first and leave unrelated changes alone (`.claude/`,
  `language-review-2026-11-30.csv` and `sarvam_chat.py` are untracked today).
- Add no new model call without asking first (Rs 50,000/month cap, per-user allowance). Calculators, company
  category and PIN code checks are code only.
- Every tool sits behind its own switch, default `off`: `TOOLS_PAGE`, `TOOL_CALCULATORS`, `TOOL_KNOWLEDGE`,
  `TOOL_COMPANY_CATEGORY`, `TOOL_PINCODE`, `TOOL_CIBIL`. With all off, the app is exactly as before.

**Decisions the user already made: do not reopen or undo these**
- Typed calculations in New Chat ("EMI for 10 lakh at 9% for 5 years") keep working as today. The new calculator
  screens and New Chat use the same functions.
- Every intake question is mandatory; unusual answers are confirmed; red flags are raised.
- Lender facts are approved only by admins. Sources and file names are shown to admins only.
- Answers and screens come in the user's language (English, Hinglish, Hindi, Marathi); labels are localised through
  `app/assets/language/strings.json`.
- Free plan limits, the spend cap and the usage meter stay as they are; the CIBIL fee is separate from plan usage.
- Document Chat stays separate.

---

## 2. Stages

### Stage 0: Audit (no code)
Write `TOOLS_AUDIT.md`:
- Each calculator function: inputs, formula, rounding, edge cases (zero rate, zero tenure, negative income), and any
  disagreement with standard bank practice. List bugs found; do not fix yet.
- What lender data exists today for employer categories, approved company lists and PIN code / negative area lists:
  which lenders, which versions, where stored, how many rows. Say plainly if there is none.
- How payments work today (subscriptions only?) and what a one-time Rs 100 payment needs.
- How account types decide what a User and a Partner see, and where a Tools menu fits (web and mobile layout).
- A list of decisions for the user (see section 4), each with a recommended answer.

### Stage 1: Tools page and the four calculators
- A **Tools** entry in the main menu, a Tools home with one card per tool (only switched-on tools show).
- One API route per calculator (`POST /api/tools/emi`, `/foir`, `/ltv`, `/dscr`) that validates input and calls the
  existing function. Amounts accept Indian formats ("10 lakh", "1.5 cr", "10,00,000").
- **EMI:** loan amount, rate, tenure (years or months). Show EMI, total interest, total payable, a principal vs
  interest bar, and a year-wise schedule (expand to month-wise). Optional prepayment to show tenure or EMI saved.
- **FOIR:** net monthly income, existing EMIs (add rows), proposed EMI or proposed loan + rate + tenure, FOIR limit
  (default 50%, editable). Show FOIR now, FOIR after, the most EMI the income supports and the loan it buys (use
  `foir_grid`).
- **LTV:** loan amount, market value, agreement value, LTV cap (with RBI home-loan slabs as a labelled
  illustrative default: 90% up to Rs 30 lakh, 80% up to Rs 75 lakh, 75% above). Show LTV on each value, the most
  loan at the cap, and the margin money the customer must bring.
- **DSCR:** PAT, depreciation, interest, existing annual debt service, proposed loan + rate + tenure. Show DSCR,
  a band (below 1.0 weak, 1.0-1.25 tight, above 1.25 comfortable, labelled "market norm, not a lender rule"), and the
  cash flow needed for 1.25.
- Each result: the formula in one line, the inputs used, Share (WhatsApp text) and Download PDF (reuse the existing
  PDF report code).
- Tests: every route, every formula edge case, Indian number input, all four languages.

### Stage 2: 9paisa Knowledge Series
- Lessons stored in the database: title, loan topic, level (Basic / Advanced), body (Markdown), language versions,
  status (draft / approved), version, author.
- Admin screen to write, edit, translate, approve and order lessons. Only approved lessons are shown.
- Seed a starter set of drafts (about 20) covering: CIBIL score and what moves it, FOIR, LTV, EMI and tenure, fixed vs
  floating rate, balance transfer and top-up, home loan stages, LAP, personal loan, business loan, car loan, gold
  loan, MSME and CGTMSE, documents per profile, salaried vs self-employed, co-applicants, common rejection reasons,
  prepayment and foreclosure, sanction vs disbursement, how to read a sanction letter. Drafts stay unpublished until
  an admin approves them.
- User side: list by topic, search, lesson page, "Try the calculator" links to Stage 1 tools, "Ask in New Chat"
  button that opens New Chat with the topic.
- If the user later wants model-written drafts, ask first (new model call).

### Stage 3: Company Category Check (Personal Loan)
- **Data:** admin uploads each lender's company list (Excel/CSV): company name, category (as the lender names it,
  e.g. CAT A / Super A / Cat 1), optional CIN, optional city; plus the lender's minimum salary per category. Goes
  through the existing staging and Approve flow, one version per lender, old versions kept.
- **Matching:** normalise names (Pvt Ltd / Private Limited / Ltd / LLP / punctuation / "The"), exact match first,
  then close matches shown as "Did you mean ...?". Never auto-pick a close match. Reuse the lender name matching code
  where it fits.
- **Screen:** type a company name (and optional net salary). Show a table: lender, category, minimum salary for that
  category, salary check (meets / below / not given), list date. Lenders without a list are listed below as "List not
  loaded".
- **New Chat link:** when a Personal Loan case names the employer, checkpoint 20 fills the category per lender from
  these lists, and the Bank Fit Score (`BANK_COMPARE`) uses them through the existing rule checks, not a new path.
- Tests: matching, close matches, version switch, salary check, missing lists.

### Stage 4: Bank-wise PIN Code List (Personal Loan)
- **Data:** admin uploads each lender's PIN list (Excel/CSV): PIN, type (serviceable / negative / OGL), optional
  product, optional branch or city, optional note. Same staging, approval and versioning as Stage 3.
- **Screen:** type a 6-digit PIN. Show the place (`pin_place`), then a table: lender, status (Serviceable / Negative
  area / Not in list loaded / List not loaded), branch or city, note, list date. Also a reverse view: pick a lender,
  see its PINs for a city or district.
- **New Chat link:** a Personal Loan case with a PIN uses these lists; a "negative" PIN is a hard "Not eligible" for
  that lender in the Bank Fit Score through the existing location-excluded rule.
- Tests: PIN validation, each status, lender with no list, product filter.

### Stage 5: CIBIL Check (Rs 100)
Build only after the user answers the Stage 0 decisions on the bureau partner, who may pull, and retention.
- **Provider interface** like `payments.py`: a `CreditBureauProvider` with a `MockProvider` for tests and local use
  (mock blocked in production), and the real provider chosen by the user. No real call until keys are set on the
  server by the user.
- **Flow:**
  1. Enter customer name, PAN, date of birth, mobile (and gender / PIN if the bureau needs them).
  2. Consent screen with the exact consent text; OTP sent to the customer's mobile; customer's OTP typed in.
  3. Pay Rs 100 (+ GST if the user decides) through a one-time Razorpay order (add to `payments.py`); GST invoice
     through `invoices.py`. Payment confirmed by webhook before the pull.
  4. Pull the report. Show: score with band, accounts (active / closed), overdue and DPD in the last 6, 12 and 24
     months, written-off or settled accounts, credit-card utilisation (`card_utilisation`), enquiries in the last
     6 months, and a plain-language "What lenders will notice" list made by code rules (not a model).
  5. Download PDF; "Use in New Chat" fills the case's CIBIL score, overdue, DPD and enquiry fields (with the
     customer's consent covering that use).
- **Refunds:** if the bureau call fails or returns no record ("no hit"), refund or credit per the user's decision;
  never charge twice for a retry within 24 hours.
- **Admin:** list of pulls (masked), payments, refunds, failures; per-month count and revenue in the profit view.
- Tests: consent required, OTP expiry and retries, payment before pull, webhook replay, refund on failure, masking,
  encryption at rest, access rules (only the payer and logged admins), deletion after retention.

### Stage 6: Polish and release guide
- Localise every label and message (English, Hinglish, Hindi, Marathi); mobile layout check for every tool.
- Admin > Tools settings: switches per tool, FOIR default, which account types see which tool.
- `TOOLS.md`: what each tool does, data upload format (sample files), switches, release steps, and known limits.
- Full non-golden test run; Playwright e2e for the Tools page, one calculator, company check, PIN check and the mock
  CIBIL flow.

---

## 3. Done means
- All eight tools work behind their switches; with switches off the app is unchanged.
- Calculators match the existing formula code and New Chat to the rupee.
- Company and PIN answers never say "not approved" for a missing list.
- No CIBIL pull without OTP consent and confirmed payment; no report data reaches a model or the logs.
- Tests green; nothing deployed; nothing committed unless asked.

---

## 4. Decisions for the user (ask in Stage 0, with a recommendation each)
1. **Credit bureau partner** for CIBIL Check: direct TransUnion CIBIL membership, or an authorised API aggregator.
   (Needs a signed agreement and keys; the app cannot go live on this tool without it.)
2. **Who can pull:** only Partners for their customers, Users for themselves, or both.
3. **Price:** Rs 100 including GST or Rs 100 + GST; refund or credit on "no hit" or failure.
4. **Report retention:** how long a pulled report is kept (e.g. 30 / 90 days) before deletion.
5. **Which tools Users (customers) see:** recommended: calculators, Knowledge Series, CIBIL Check (self). Company
   category and PIN lists for Partners only (lender data is usually confidential).
6. **Lender lists:** who supplies the company category and PIN code files, and how often they are refreshed.
7. **Knowledge Series:** admin-written only, or model-written drafts reviewed by an admin (new model cost).
8. **Free plan:** are calculators and Knowledge Series free for everyone, outside the question limit (recommended:
   yes, they cost no model calls).
