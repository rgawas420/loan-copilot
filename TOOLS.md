# Tools: guide and release plan

The **Tools** menu holds eight tools for partners and their customers: four loan calculators, the 9paisa Knowledge
Series, the Company Category Check, the Bank-wise PIN Code List and the CIBIL Check. Every tool sits behind its own
switch, and every switch starts `off`: with all of them off the app is exactly as before.

None of the tools calls a model. The calculators, company and PIN checks are code only and free (outside the plan's
question limit). The CIBIL Check is a paid pull (Rs 100 + GST), separate from plan usage.

**Nothing here is in production yet.** The build plan is [PARTNER_TOOLS_PROMPT.md](PARTNER_TOOLS_PROMPT.md); the audit
with the owner's decisions is [TOOLS_AUDIT.md](TOOLS_AUDIT.md) (section 7).

## 1. The tools

| Tool | Who sees it (built-in rule) | What it does | Where the answer comes from |
|---|---|---|---|
| EMI Calculator | Partners and customers | EMI, total interest, total payable, principal/interest split, year- and month-wise schedule, optional part-prepayment | `app/rag/calculators.py` and `formula_masters.py`, the same functions New Chat uses |
| FOIR Calculator | Partners and customers | FOIR now and after the new EMI, room for a new EMI, the loan that room buys | Same; the default limit is set in Admin › Tools (50% unless changed) |
| LTV Calculator | Partners and customers | LTV on market / agreement value, the most loan at a cap, the margin money | Same; with no cap typed for a home loan, the RBI ceiling (labelled as such) |
| DSCR Calculator | Partners and customers | DSCR from PAT, depreciation, interest and debt service; the cash flow needed for 1.25 | Same; weak / tight / comfortable is labelled a market norm |
| 9paisa Knowledge Series | Partners and customers | Short lessons on loans only, with "Try the calculator" and "Ask in New Chat" | Admin-written lessons; 20 starter drafts, published only when an admin approves |
| Company Category Check (PL) | Partners | An employer's category with each lender, that lender's minimum salary, a salary check | Lenders' company lists an admin imported and approved |
| Bank-wise PIN Code List (PL) | Partners | Which lenders serve a PIN, which mark it negative / OGL, which have no list; a by-lender view | Lenders' PIN lists an admin imported and approved; the place name from India Post |
| CIBIL Check | Partners (with the customer's OTP) and customers (for themselves) | Score and band, accounts, overdue, DPD in 6 / 12 / 24 months, written-off / settled, card use, enquiries, "What lenders will notice", PDF, "Use in New Chat" | The credit bureau's response only; the notices are code rules |

Rules every result follows:
- A company or PIN missing from a lender's loaded list is **"Not in <lender>'s list loaded in the app"**, never "not
  approved" or "not serviceable". A lender with no list is **"List not loaded"**. Every result names the list's date.
- Never "approved", "eligible" or "guaranteed". Every result ends with "Indicative only. The lender makes the final
  decision."
- The CIBIL score and report are never estimated or written by a model. PAN, date of birth, mobile, address and the
  report never reach a model, a web query or the logs. Names, PANs and mobiles are masked on screen
  (`R*** K*** S***`, `XXXXXX234F`, `XXXXXX3210`).

## 2. Switches

Each switch can be set in `.env` (the server's default) or in **Admin › Tools** (saved in the database, over `.env`,
for every server process within 5 seconds; **Reset to defaults** goes back to `.env`).

| `.env` key | Values | Meaning |
|---|---|---|
| `TOOLS_PAGE` | `off` / `on` | The Tools menu itself. `off` hides every tool, whatever its own switch says |
| `TOOL_CALCULATORS` | `off` / `on` | The four calculators |
| `TOOL_KNOWLEDGE` | `off` / `admin` / `on` | `admin`: Admin › Knowledge Series is open and admins preview the lessons; readers see nothing. `on`: readers see approved lessons |
| `TOOL_COMPANY_CATEGORY` | `off` / `admin` / `on` | `admin`: Admin › Lender lists (Company tab) is open and admins try the tool. `on`: partners use it and New Chat's checkpoint 20 reads the lists |
| `TOOL_PINCODE` | `off` / `admin` / `on` | `admin`: Admin › Lender lists (PIN tab) is open and admins try it. `on`: partners use it and New Chat's PIN check reads the lists (a negative-area PIN fails that lender) |
| `TOOL_CIBIL` | `off` / `admin` / `on` | `admin`: admins only. `on`: partners and customers |
| `TOOL_FOIR_DEFAULT` | 0.20–0.90 (default 0.50) | The FOIR calculator's limit when none is typed |
| `CIBIL_PROVIDER` | `mock` | The credit bureau. `mock` is a test bureau and is **refused in production** |
| `CIBIL_PRICE_MINOR` | paise (default 10000) | The price before GST (Rs 100); GST is added at the billing GST rate (Rs 118 at 18%) |
| `CIBIL_RETENTION_DAYS` | days (default 30) | The report and the customer's details are deleted after this |

**Who sees each tool.** Admin › Tools also has a table of the five tool groups against the two account types
(Partners, Users / customers). A tool's row saved there replaces the built-in rule above; untick both and only admins
and support managers see it. Admins and support managers always keep every tool. With `ACCOUNT_TYPES=off` every
account is a partner, so only the Partners column applies. The console warns before company or PIN lists are opened to
customers: lenders' lists are usually confidential partner material.

## 3. Loading lender lists

Admin › Lender lists (open when `TOOL_COMPANY_CATEGORY` or `TOOL_PINCODE` is `admin` or `on`). Upload an Excel
(`.xlsx`, `.xls`, `.xlsb`, `.xlsm`) or a CSV / TSV, up to `KB_UPLOAD_MAX_MB` (50 MB) and 300,000 rows. The screen
guesses the header row and the columns, which the admin confirms, then names the lender, the loan type (Personal Loan
by default) and the list's date. The import is a **draft**; nothing is used until an admin selects **Approve**. Each
approval is a new version; old versions are kept and can be restored. One list of each kind is active per lender and
loan type.

**Company list** ([samples/tools/company_list_sample.csv](samples/tools/company_list_sample.csv)):

| Column | Needed | Notes |
|---|---|---|
| Company name | Yes | Matched with "Pvt Ltd / Private Limited / Ltd / LLP / The / punctuation" removed; close names are shown as "Did you mean …?", never picked for the partner |
| Category | For a category list | As the lender names it (CAT A, Super A, Cat 1 …) |
| CIN, City | No | Shown to the admin |

At import the admin says whether it is a **category list** (a missing company is "Not in list", no fail) or an
**approved list** (the lender lends only to listed companies), and types the lender's minimum take-home salary per
category.

**PIN list** ([samples/tools/pin_list_sample.csv](samples/tools/pin_list_sample.csv)):

| Column | Needed | Notes |
|---|---|---|
| PIN code | Yes | 6 digits; anything else is skipped and counted |
| Status | For a mixed list | Serviceable / Yes / Active, Negative / Not serviceable / Blocked, OGL / Outside geo limits. A value the code cannot read is kept, shown to the admin on the draft and never used |
| City, District, State, Branch, Note | No | Shown on the result and used by the by-lender view |

A list without a status column is imported as all serviceable or all negative, as the admin says. When a PIN is in
the same lender's list twice, the negative mark wins.

## 4. CIBIL Check

The steps, each checked by the server:
1. Customer's name (as on PAN), PAN, date of birth (18+), mobile; gender and PIN if the bureau needs them.
2. Consent screen with the exact consent text (versioned); an OTP goes to the **customer's** mobile and is typed in.
   10 minutes, 5 tries, 3 sends. The consent record keeps who, when, purpose, IP and the text version.
3. Payment of Rs 100 + GST through a one-time order; a GST invoice is issued. The report is pulled only after the
   payment is confirmed (webhook, or a checkout the server verified with Razorpay).
4. The report: stored encrypted (AES-GCM, the BYOK master key), shown only to the account that paid and to admins
   (logged). After `CIBIL_RETENTION_DAYS` the report and the customer's details are deleted; summary figures copied
   into a case with "Use in New Chat" stay with the case.

Refunds: a bureau failure or "no record found" is refunded in full automatically, with a credit note. The same PAN
checked again by the same account within 24 hours shows the same report with no new charge. 20 checks a day per
account.

Admin › Tools shows the checks (masked: never a report), per-month counts, money paid, refunds and revenue before
GST, and **Retry refund** for a failed or no-record check whose refund did not go through.

**Before `TOOL_CIBIL` can be `on` in production**, three things are needed:
- A signed agreement with a bureau partner (TransUnion CIBIL membership or an authorised aggregator), and its provider
  code in `app/services/credit_bureau.py`: only `mock` exists today.
- Razorpay live keys (`PAYMENT_PROVIDER=razorpay`, `RAZORPAY_*`), with `order.paid` added to the webhook's events.
- The BYOK master key (`BYOK_ENCRYPTION_KEY`) on the server. Without it the tool says "not set up" and no check
  starts.

## 5. Languages

Every Tools screen is in English, Hindi and Marathi (the account's language: Auto / English / हिंदी / मराठी; Hinglish
readers get English screens). The translations are in `frontend/src/i18n/hi.js` and `mr.js`, **drafts for review**
like the rest of the screen catalogue. The server's messages (problems, result rows, assumptions, CIBIL notices) carry
figures, so dictionary keys with `{name}` parts match them as patterns (`frontend/src/i18nMatch.js`): "Score {n}: most
lenders' prime programs start at 750." translates "Score 815: …" with 815 kept. A message no entry matches stays in
English: a missing translation shows; it is never guessed. The WhatsApp / copy text follows the screen's language.
Lessons have their own Hindi and Marathi versions, written in Admin › Knowledge Series.

The admin console is English only.

## 6. Release steps

Each step: switch on, check, then go on. Nothing is deployed and no `.env` is changed on the server without the
owner's OK.

1. **Deploy with everything off.** The app is unchanged. Admin › Tools appears for admins.
2. **Calculators.** Admin › Tools: Tools page `On`, calculators `On`. Check the four calculators against New Chat
   (same figures to the rupee), on a phone too. Free: no usage is recorded.
3. **Knowledge Series.** Set it to `Admins only`. In Admin › Knowledge Series, edit, translate and approve the 20
   starter drafts (none is published until approved). Then `On`.
4. **Company and PIN lists.** Set each to `Admins only`. Import each lender's lists (the real Utkarsh / IDFC files are
   on the server, not in this repo), check a few names and PINs, approve. Then `On`: partners see them and New Chat's
   checkpoint 20 and PIN check use them.
5. **CIBIL Check.** Only after section 4's three items. Set it to `Admins only`, run one real check on a staff
   member's own PAN with a real payment, confirm the invoice, the refund path (a "no record" PAN) and the deletion
   date. Then `On`.
6. **Who sees what.** Leave the built-in rule (decision 6: customers see calculators, Knowledge Series and their own
   CIBIL Check) unless the owner decides otherwise.

To roll back any step: set its switch back in Admin › Tools (or **Reset to defaults**). Saved lists, lessons and
CIBIL records are kept; the retention sweep keeps running.

## 7. Known limits

- **CIBIL Check has only the test bureau.** No real pull can happen until a bureau partner is signed and its provider
  is written.
- **The consent text is English only.** It is the stored legal text (versioned); a translation needs a reviewed text
  and a new consent version.
- **PDFs are English only** (calculator and CIBIL reports). The screens and the WhatsApp text are translated.
- **Lender and company names, lesson bodies and the admin console are not translated** (names stay as the lender
  writes them; lessons have their own language versions).
- **Translations are drafts** for a native-speaker review, like the rest of the screen catalogue.
- **Lender lists are only as current as the last import.** Every result shows the list's date; the app does not
  fetch lists from lenders.
- **The PIN place name** comes from India Post's public API (cached a year); when it does not answer, the result
  shows without the place.
- **A switch saved in Admin › Tools reaches other server processes within 5 seconds**; a partner's open page shows
  the change after a reload.

## 8. Tests

- Unit and API: `tests/test_tools_calc.py`, `test_tools_knowledge.py`, `test_tools_company.py`,
  `test_tools_pincode.py`, `test_tools_cibil.py`, `test_tools_admin.py`.
- Browser: `tests/e2e/test_e2e_tools.py`: an admin switches the tools on in Admin › Tools and imports a company and a
  PIN list; a partner opens the Tools page, works out an EMI, checks a company and a PIN, runs a CIBIL Check through
  consent, OTP and a test payment; the admin sees the check masked; the FOIR calculator in Hindi; no tool page
  scrolls sideways at 390 px. Its server runs with `APP_ENV=development` (the test bureau and test payments are
  refused in production).
