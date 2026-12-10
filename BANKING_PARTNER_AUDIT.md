# Banking Partner: Stage 0 audit

Stage 0 of [BANKING_PARTNER_PROMPT.md](BANKING_PARTNER_PROMPT.md), checked against the code on `byok` at d9cf8fc
(2026-12-10). No code was changed. Section 9 lists the decisions, each with a recommended answer.

## 1. What matters most

1. **A new type would silently get every partner feature.** `permissions.effective_type()` returns `customer` only
   for customers and `partner` for **anything else**. Adding `banker` without changing it gives bankers payout grids,
   DSA codes, RM contacts, billing and team. Stage 1 must change it first, and a test must show that an unknown or new
   type gets nothing.
2. **The app cannot send SMS or email.** There is no SMTP, SES, SMS gateway or OTP engine. The only OTP is the CIBIL
   test bureau's, which the bureau generates and checks itself. Screen 3 needs both channels, so a provider for each
   is the first blocker for going live (decision 1).
3. **"Pending approval" does not keep a document out of answers.** Imported Knowledge Base documents (Drive imports,
   the data package) that wait for approval are still retrieved and used, with a "pending approval" note.
   A banker's policy must not reach answers before an admin approves it, so it **must not enter the Knowledge Base
   at submission**. It stays with the application, and the admin adds it to the Knowledge Base on approval
   (section 6).
4. **Production already has email and password sign-in.** Commit 0421d5f ("bring back email and password sign-in
   next to Google") is in 696856f, the last deploy on record. The prompt's line "production sign-in is Google-only"
   is out of date and is corrected there. The design's screen 2 still has no password field (decision 2).
5. **Most of what the screens need already exists**: a canonical list of 106 banks and NBFCs, the product list for
   policy uploads, file-type and macro checks, an admin review pattern, admin push alerts, and per-IP and per-user
   rate limits. Sections 4 to 7 map each screen onto them.

## 2. Account types today, and every place that assumes two

Two types are stored in `users.account_type` (`partner`, `customer`), apart from the staff role (`user`, `admin`,
`support_manager`). `ACCOUNT_TYPES=off` treats everyone as a partner. Staff keep every feature.

Places that must learn a third type:

| Where | What it assumes today |
|---|---|
| `app/core/permissions.py` `effective_type`, `FEATURES` | Not a customer means a partner (finding 1). `BOTH` / `PARTNER_ONLY` sets have no banker |
| `app/services/accounts.py` `ACCOUNT_TYPES`, `account_type()`, `register`, `google_login`, `update_user` | Accepts only partner / customer; no status beyond `active` |
| `app/api/accounts.py` `AccountType = Literal["partner", "customer"]` | Register, Google sign-in, admin create and edit refuse any other value |
| `app/services/tool_settings.py` `ACCOUNT_TYPES` | Admin › Tools "who sees each tool" has two columns |
| `app/rag/metering.py` `account_type()` | Answers are filtered by type (partner documents hidden from customers); a banker needs a rule |
| `frontend/src/App.jsx:105` | "Partner" is worked out as `can("billing")`. Wrong as soon as a third type exists |
| `frontend/src/components/Dashboard.jsx` | Two dashboards: partner and customer |
| `frontend/src/components/AuthScreen.jsx` | Two-option picker; the Google picker (095853f) too |
| `frontend/src/components/AdminConsole.jsx` (Users) | Create, edit and filter offer Partner / User only |
| `frontend/src/components/ToolsAdmin.jsx` `TYPES` | Two columns |
| Sidebar type label (`App.jsx:332`) | "Partner" / "User" |
| Tests: `test_account_types.py`, `test_account_permissions.py`, `test_google_auth.py`, `tests/e2e/test_e2e_account_types.py` | Two types |

The mobile app (`mobile/`, a separate Expo project) has no account types at all; it is out of scope unless decided.

**Account status.** `users.active` is the only status, and an inactive account is refused at sign-in with "This
account is disabled". A pending banker needs a different, kinder state ("Your application is under review") and must
be able to sign in to see it. A separate status (`pending / changes_requested / approved / rejected`) is needed;
`active` stays for an admin disabling an account.

**Mobile number.** `users` has no mobile column. The banker's mobile (verified, one per account) belongs in the
application record, with a uniqueness check there.

**Labels.** The design says **Individual User** and **Channel Partner**; the app says **User** and **Partner**. The
stored values (`customer`, `partner`) stay; only the shown labels change (decision 11).

## 3. Sign-in today

- Email and password, and Google (when `GOOGLE_CLIENT_ID` is set). Both live in production since 696856f.
- `ALLOW_REGISTRATION` opens or closes self sign-up. The first account and `ADMIN_EMAILS` become admins.
- Sessions are httpOnly cookies; Origin checks (`app/core/csrf.py`); per-IP limits on sign-in routes
  (`auth_rate_limited`) and per-user limits elsewhere (`rate_limited`).
- With `ACCOUNT_TYPES=on`, a new account must pick a type (form and Google, 095853f).

The design's screen 2 makes the personal email the login ID but has no password. Options are in decision 2.

## 4. Verification codes (screen 3)

Nothing to reuse for delivery: no email or SMS sender anywhere in `app/`. Admin alerts use Web Push
(`app/services/admin_push.py`), which reaches admins' browsers only.

What the app does have:
- The **pattern** from `cibil_check.py`: 10-minute expiry, 5 tries, 3 sends, the code shown on screen only outside
  production, and the mock refused in production.
- Rate limiters by IP and by user.

So Stage 2 builds a small code service (generate a 6-digit code, store only its hash with expiry, tries and sends,
check it in constant time) and a `notify` service with one interface and a mock.

What real delivery needs in India:
- **SMS:** DLT registration (a principal entity ID, a 6-letter sender ID, the OTP template approved word for word)
  with an operator portal, then a gateway account (for example MSG91, Gupshup or Kaleyra). Registration usually
  takes days. The template text is then fixed in code.
- **Email:** a sending service (for example Amazon SES, Zoho ZeptoMail or SMTP from the domain's mail host) and the
  sending domain verified with SPF and DKIM (and DMARC), or codes land in spam.

## 5. Screen 4 data: bank, designation, loan category, state, city, branch

| Field | Source in the app | Gap |
|---|---|---|
| Bank or NBFC | `app/rag/entities.BANKS`: 106 canonical lenders with aliases; `banker_directory.canonical_lender()` maps spellings | None. "Other (type the name)" goes to the admin to map |
| Designation | None as a list. The RM lists use SM, ASM, RSM, ZSM, NSM, BM, ABM, RM, CM, AGM, DGM (`banker_directory._PERSON_LABEL`) | A fixed list is needed (decision 12) |
| Loan category / department | `questionnaire.product_types()`: "the products lender data can be filed under (facts, policy uploads...)" | None |
| State | No state list in code | A fixed list of the 28 states and 8 union territories (public, static) |
| City | `banker_directory.canonical_city()` (aliases such as Bengaluru / Bangalore, Gurugram / Gurgaon); `places.py` city lookup (OpenStreetMap, cached a year); `pin_place` (India Post) | No state-to-city list. Recommended: the branch PIN code fills city, district and state, which the banker can correct (decision 13) |
| Branch | Free text | None |

## 6. Screen 5: products and the policy file

**Products.** All nine in the design exist in `product_types()`: Personal Loan, Home Loan, LAP, Business Loan, Working
Capital, Machinery Loan, Education Loan and Other directly, and Car Loan as New Car / Used Car (the questionnaire
already shows one "Car Loan"). With `NEW_LOAN_TYPES=on` it also has MSME Loan, Medical Equipment Loan and Project
Finance. Using `product_types()` keeps a banker's policy filed under the same names New Chat and the lender facts use
(decision 9).

**The file.** Reuse the case-document checks: the type is checked by content (`doc_chat_store._check_content`),
Office files are opened and macro documents refused (`support._check_office`), the size is counted while copying, and
the file is stored under a generated name outside any public folder. Allowed types come from `SUPPORT_FILE_TYPES`
(pdf, jpg, jpeg, png, doc, docx, xls, xlsx, csv). The design wants PDF, Excel and Word up to 10 MB, so the banker
upload needs its own narrower list and limit (decision 8).

**How it reaches answers (finding 3).** Two ways exist for lender data to be "approved":
- Knowledge Base documents: imported folders are "pending approval" per version, but **still used in answers** with
  a note. Uploaded admin documents are live at once.
- Lender facts (`policy_facts`) and lender lists: nothing is used until an admin approves.

Recommended design: the policy file and the "key benefits and eligibility" text stay **inside the application**
(never retrieved, never read by a model). When an admin approves the application, the console offers **Add the
policy to the Knowledge Base** under that lender. That runs the normal admin upload (new document or new version of
the lender's existing policy), with the admin's own name on it. The admin can also turn the benefits text into lender
facts through the existing fact approval. Nothing a banker types reaches an answer without an admin acting on it.

## 7. Admin review: patterns to reuse

- `case_documents.queue() / review()`: pending → verified / rejected with reviewer, time and reason. The same shape
  fits applications (pending → approved / rejected / changes requested).
- `lender_lists` approve per version, and the Knowledge Base approval per version: the model for "a newer policy from
  an approved banker waits for approval again".
- `admin_push.notify()`: a push alert to admins on a new application (as Help & Support does).
- `accounts.log()`: every decision in the activity log.
- Admin › Users: an approved banker shows here like any account, with a Banking Partner type.

## 8. What an approved banker could use (decision 4)

| Feature today | Partner | Customer | Banker (recommended to start) |
|---|---|---|---|
| New Chat, Document Chat, case documents | Yes | Yes (own) | No: bankers don't file customer cases here |
| Payout grids, DSA codes, contact lists (`partner_documents`) | Yes | No | **No**: other lenders' payouts and codes are confidential |
| RM contacts, Bank compare, checklist, templates form | Yes | No | No |
| Billing, team, own AI keys | Yes | No | No (no plan for bankers yet) |
| Help & Support | Yes | Yes | Yes |
| Tools: calculators, Knowledge Series | Yes | Yes | Yes |
| Tools: company and PIN lists | Yes | No | No: other lenders' lists |
| Tools: CIBIL Check | Yes | Self | No (decide later) |
| **New:** My application, My products and policies, profile | - | - | Yes |

Leads (anonymised enquiries that fit a banker's products) and appearing in "Show more bankers" are larger features
with consent rules; they are left for later (decisions 4 and 10).

## 9. Decisions for the user

| # | Decision | Recommended |
|---|---|---|
| 1 | SMS and email providers | One Indian SMS gateway after DLT registration, plus one email service with the domain verified (SPF, DKIM). Build with the mock now; go live when both accounts exist |
| 2 | How an approved banker signs in | Google when the personal email is a Google account; otherwise a password set on screen 2 (the app already has password sign-in). An emailed sign-in code later, once email sending exists |
| 3 | Mobile verification if SMS isn't ready at launch | Wait: the design needs both codes. Keep `BANKING_PARTNER=admin` until SMS works |
| 4 | What an approved banker can use | Section 8: application, products and policies, profile, Help & Support, calculators and Knowledge Series. Leads later |
| 5 | Who approves, and what is checked | Admins only. Show the admin the official work email domain against the bank, and any duplicate (same mobile, email, or bank + branch + name). An ID or visiting-card upload only if you want it |
| 6 | Retention of rejected applications | 90 days, then delete personal details and the file; keep the decision record |
| 7 | Support Managers | View the queue, no decisions |
| 8 | Upload types and size | PDF, XLSX/XLS, DOCX/DOC up to 10 MB as designed; scanned PDFs accepted (they are PDFs); no images |
| 9 | Product list | The app's `product_types()` (same names as New Chat and lender facts), shown with the design's nine first |
| 10 | Is a banker also an RM contact for channel partners | Not now. Later, only after the banker opts in on its own consent screen |
| 11 | Labels | Show **Individual User**, **Channel Partner**, **Banking Partner** everywhere; stored values unchanged |
| 12 | Designations | A fixed list: Relationship Manager, Sales Officer, Sales Manager, Area / Regional / Zonal Sales Manager, Branch Manager, Credit Manager, Credit Head, Product Head, Other |
| 13 | State and city | A branch PIN code that fills city, district and state (India Post, already used), editable; or state and city dropdowns as in the design with a static state list and typed city |
| 14 | A banker's policy into answers | Never automatic: the file stays with the application; the admin adds it to the Knowledge Base on approval (section 6) |

### 9a. Decisions taken (2026-12-10)

The user accepted every recommendation in the table above, as written: decisions 1 to 14. Binding for every stage.

## 10. Corrections made to the prompt

- "Production sign-in is Google-only today" → production has Google and email / password (0421d5f in 696856f).
- Stage 4: the policy file does not become a Knowledge Base draft at submission (finding 3); the admin adds it on
  approval.
- Stage 1: `effective_type` must stop treating every non-customer as a partner, with a test (finding 1).
