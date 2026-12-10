# 9paisa Loan Copilot: Banking Partner account type and registration (staged build prompt)

Act as a principal SaaS architect, senior full-stack developer and Indian retail and MSME lending expert, working in
the existing 9paisa Loan Copilot repo (FastAPI + React, branch `byok`).

Add a third account type, **Banking Partner**: a banker or NBFC employee (sales manager, credit manager, branch
head) who registers, is verified, is reviewed by the 9paisa team, and after approval signs in to a Banking Partner
portal. The design is `9Paisa-Banking-Partner-Signup.pdf` (7 screens). Follow it screen for screen:

| # | Screen | What it does |
|---|--------|--------------|
| 1 | Account selection | Choose **Individual User**, **Channel Partner** or **Banking Partner**; Continue. Returning users have Sign in |
| 2 | Personal and login details | Full name, 10-digit Indian mobile (+91), personal email (the login ID), official work email (optional) |
| 3 | Contact verification | Separate 6-digit codes to the mobile and to the personal email; both must be verified before Continue |
| 4 | Bank and professional details | Bank or NBFC, designation, loan category / department, working state, city, branch or office |
| 5 | Products and policy | One or more products; upload the latest policy (PDF, Excel or Word, up to 10 MB); key benefits and eligibility |
| 6 | Review and submit | Summary with Edit per section; "I am authorised to share these details" (unchecked at start); Submit |
| 7 | Application status | "Application submitted · Under review"; notified by email or SMS once approved; Go to sign in |

Products (screen 5): Personal Loan, Home Loan, LAP, Business Loan, Working Capital, Car Loan, Machinery Loan,
Education Loan, Other.

**This is an upgrade, not a new system.** Build on what exists: account types and the permission map
(`users.account_type`, `app/core/permissions.py` `FEATURES`, `deps.require_feature`, `ACCOUNT_TYPES`, guide
`ACCOUNT_TYPES.md`), the sign-up screen and its type picker (`frontend/src/components/AuthScreen.jsx`, including the
Google picker from 095853f), Google sign-in (`app/services/google_auth.py`), the OTP pattern in
`app/services/cibil_check.py` (TTL, tries, sends, hashed codes, `dev_code` only outside production), lender name
matching (one canonical lender name), PIN / place lookup (`app/services/places.py`), case-document and Knowledge Base
upload checks, the KB import and **admin approval** flow (per version), Admin › Users, the activity log
(`accounts.log`), Web Push alerts and the Support Manager role, and the language catalogue
(`frontend/src/i18n.js`, `hi.js`, `mr.js`). Add no second login system, user table, OTP engine, upload path or
approval flow.

Work one stage at a time. After each stage, stop and report what changed, the test results and anything you found.
Do not start the next stage until the user says so.

---

## 1. Rules that cannot be broken

**Who is who**
- Three account types: `customer` (shown **Individual User**), `partner` (shown **Channel Partner**), and the new
  `banker` (shown **Banking Partner**). The type is kept apart from the staff role (`admin`, `support_manager`), as
  today. Staff keep every feature whatever their type.
- A Banking Partner account is **not usable until an admin approves it**. Before approval the person can sign in only
  to see their application status (and edit it if the admin asks for changes). Submitted is never shown as approved.
- An admin can approve, reject (with a reason the applicant sees) or send back for changes. Every decision is in the
  activity log with who, when and why.

**Verification**
- Both the mobile and the personal email are verified with their own 6-digit code before Submit is possible. Codes:
  10 minutes, 5 wrong tries, 3 sends per contact per hour, stored hashed, never logged. Editing a verified contact
  needs a new code for that contact (screen 3).
- The verified personal email is the login ID. One account per personal email and one per mobile: a second
  application with either is refused politely ("already registered: sign in").
- The official work email is optional; if given, check its format only. Never send to it without the applicant's
  action, and never treat a matching bank domain as approval.
- Real SMS and email are sent only through a provider the user chooses (decision 1). Until then a mock provider
  shows the code on screen in development and is **refused in production** (as `CIBIL_PROVIDER=mock` is).

**Lender data**
- A banker's uploaded policy and "key benefits and eligibility" are **claims, not facts**. They stay inside the
  application (never retrieved, never read by a model). Knowledge Base documents "pending approval" are still used in
  answers (BANKING_PARTNER_AUDIT.md finding 3), so the file must not enter the Knowledge Base at submission: on
  approval the admin chooses **Add the policy to the Knowledge Base**, which runs the normal admin upload. Never
  auto-publish.
- The bank or NBFC is chosen from the app's canonical lender list (lender name matching), with "Other (type the
  name)" going to the admin to map. Never create a new lender silently.
- Sources and file names stay admin-only, as today.

**Privacy**
- Mobile, emails, branch and the policy file are personal or confidential business data. They never reach a model,
  a web query or the logs. Mask the mobile and emails in lists (`98xxxxx210`, `r***@gmail.com`).
- Uploaded files: PDF, XLSX/XLS, DOCX/DOC only, checked by content (not just the extension), up to 10 MB, virus-safe
  handling as in case documents. The file is visible to the applicant and admins only.
- A rejected application's personal details are deleted after the retention period the user decides (decision 6);
  the decision record stays.

**Process**
- Do not run golden tests, golden seeds or the release gate without the user's explicit OK.
- Do not deploy, change a server `.env`, or touch production data without the user's explicit OK.
- Do not commit unless asked. Check `git status` first and leave unrelated changes alone (`.claude/`,
  `language-review-2026-11-30.csv`, `sarvam_chat.py` and the `mobile` submodule are not ours).
- Add no new model call without asking first (Rs 50,000/month cap). Nothing in this feature needs one.
- Everything sits behind one switch, default `off`: `BANKING_PARTNER=off / admin / on`. `admin`: the admin review
  queue works and admins can try the wizard; nobody else sees Banking Partner. `on`: screen 1 offers it to everyone.
  It needs `ACCOUNT_TYPES=on`. With it off, the app is exactly as today.

**Decisions already made: do not reopen or undo these**
- Account types (partner / customer), the server-side permission map and `ACCOUNT_TYPES` (3a0bc54, d550814, aee28c0).
- Google sign-up asks for the account type and never makes a typeless account (095853f).
- Production has Google and email / password sign-in (0421d5f, live since 696856f).
- Lender facts are approved only by admins. Sources and file names are shown to admins only.
- Screens come in the user's language (English, Hindi, Marathi; Hinglish readers get English screens).
- Free plan limits, the spend cap and the usage meter stay as they are.

---

## 2. Stages

### Stage 0: Audit (no code)
Write `BANKING_PARTNER_AUDIT.md`:
- How account types, the permission map, the sign-up picker and Google sign-in work today, and every place that
  assumes exactly two types (menus, dashboards, Admin › Users, `/api/auth/me`, tests).
- What exists for sending SMS and email (today: nothing but the CIBIL test bureau's OTP and Web Push). What a real
  provider needs in India: DLT registration of the sender ID and the OTP template for SMS; a verified sending domain
  (SPF, DKIM) for email.
- Where the bank / NBFC list, designations, loan categories, states and cities can come from (lender name matching,
  PIN / place data), and what is missing.
- How a policy upload can enter the KB draft-and-approve flow, and what metadata it needs (lender, products, date,
  submitted by).
- What a Banking Partner should see after approval (see decision 4), mapped onto existing features.
- Every decision in section 4, each with a recommended answer.

### Stage 1: Data, type and permissions
- `users.account_type` accepts `banker`; `users.status` (or a separate table) holds `pending / changes_requested /
  approved / rejected` for bankers only. Existing accounts are untouched.
- A `banker_applications` table: personal and professional details, products, benefits text, policy file reference,
  authorisation time and IP, verification times, status, reviewer, reason, timestamps. History of status changes.
- `permissions.py`: the `banker` type and its features (from decision 4); a pending banker gets only
  `application_status`. One map, read by the server and the menus. `effective_type()` today returns `partner` for
  every non-customer: change it first, so a new or unknown type gets nothing (with a test).
- `BANKING_PARTNER` switch in config, `.env.example` and Admin › Tools-style settings if the user wants it there.
- Tests: migration on an old database, types, the permission map, pending vs approved access.

### Stage 2: Verification codes and delivery
- A small `notify` service with one interface (`send_sms(mobile, template, values)`, `send_email(to, template,
  values)`), a mock provider (development and tests) and the providers from decision 1. Templates are fixed and
  versioned (DLT needs the exact SMS text).
- Contact verification on the existing OTP pattern: per-contact codes, TTL, tries, sends, rate limits by IP and by
  contact, hashed storage, re-verify on edit. No code in logs or responses outside development.
- Tests: every limit, expiry, re-send, edit-after-verify, mock refused in production, no code in logs.

### Stage 3: Registration wizard (web)
- Screen 1 replaces today's two-option picker when `BANKING_PARTNER` allows it: Individual User, Channel Partner,
  Banking Partner (icons as in the design). Individual User and Channel Partner keep today's flows exactly.
- Screens 2-7 as in the design, one step at a time with a step counter, Back, and progress kept if the page reloads
  (draft saved on the server, never in the URL). Server-side validation of every field; the screen only mirrors it.
- Screen 4 dropdowns from the Stage 0 sources; "Other" free text where the list may be incomplete.
- Screen 5: multi-select chips with "+ More"; the upload with a progress bar, the file name and Remove.
- Screen 6: summary with Edit back to the right step, values kept; the authorisation box starts unchecked.
- Screen 7: status page, also what a pending banker sees after signing in.
- Google: a Banking Partner who chooses Google on screen 1 or 2 still goes through screens 2-6 (Google verifies the
  email, so the email code is skipped when the Google email is the personal email; the mobile code is still needed).
- Phone layout at 390 px with no sideways scroll; keyboard and screen-reader friendly; English, Hindi, Marathi.

### Stage 4: Admin review
- Admin › Banking Partners: a queue (pending first) with masked contacts, bank, designation, location, products,
  submitted date and days waiting. Open one to see everything, download the policy file, and Approve, Reject (reason
  required) or Ask for changes (message required).
- Approve: the account becomes active; the banker is notified by email and SMS (Stage 2) with the sign-in link. The
  admin may then **Add the policy to the Knowledge Base** (the normal admin upload, under that lender, in the admin's
  name); nothing is added automatically. Reject / changes: the banker is notified with
  the reason.
- Web Push alert to admins on a new application (as Help & Support does). Optional: Support Managers can view but not
  decide (decision 7).
- Duplicate checks shown to the admin: same mobile, email, or same bank + branch + name as an existing banker.

### Stage 5: Banking Partner portal
- What an approved banker sees, from decision 4. At minimum: a home with their profile and application, **My
  products and policies** (upload a newer policy version: it goes to admin approval like the first), edit contact
  details (re-verified), and Help & Support.
- Anything beyond that (for example seeing anonymised enquiries that match their products, or being listed as an RM
  contact for channel partners) only as decided; RM contact listing must keep the existing `rm_contacts` rules.

### Stage 6: Polish, guide and tests
- Localise every label and message; mobile check of every screen.
- `BANKING_PARTNER.md`: what the feature does, the switch, the providers and their setup (DLT, sender domain), the
  admin review steps, release steps, known limits.
- Full non-golden test run; Playwright e2e: register a Banking Partner through all 7 screens with the mock provider,
  admin approves, the banker signs in to the portal; a rejected and a changes-requested path; 390 px check.

---

## 3. Done means
- A banker can register through the 7 screens; nothing is usable before an admin approves.
- Both contacts are verified with codes; no code or personal detail reaches the logs or a model.
- A banker's policy reaches answers only after an admin approves that version.
- With `BANKING_PARTNER=off` the app is unchanged; Individual User and Channel Partner flows are as before.
- Tests green; nothing deployed; nothing committed unless asked.

---

## 4. Decisions for the user (ask in Stage 0, with a recommendation each)
1. **SMS and email providers.** SMS needs a DLT-registered sender ID and OTP template (for example MSG91 or a
   similar Indian gateway); email needs a sending service with a verified domain (for example Amazon SES or an SMTP
   service). Recommended: one Indian SMS gateway plus one email service; mock until the accounts exist.
2. **How an approved banker signs in.** The design names the personal email as the login ID but shows no password.
   Options: Google sign-in with that email (as production today), an emailed one-time code, or a password set after
   approval. Recommended: Google when the personal email is a Google account, an emailed code otherwise.
3. **Mobile verification without SMS.** If no SMS provider is ready at launch, ship with email verification only and
   mobile marked "not verified", or wait. Recommended: wait; the design requires both.
4. **What a Banking Partner can use after approval.** Options: profile and policy updates only; plus New Chat and
   Tools like a channel partner; plus seeing anonymised enquiries that fit their products; plus being shown as an RM
   contact. Recommended to start: profile, policy updates, Help & Support and the Tools calculators; decide leads
   later (they need consent rules).
5. **Who approves and what is checked.** Recommended: admins only; check the bank from the official work email domain
   or an ID card / visiting card upload (add the upload only if wanted).
6. **Retention of rejected applications.** Recommended: 90 days, then delete personal details and the file; keep the
   decision record.
7. **Support Managers.** View the queue (yes / no). Recommended: view only.
8. **Upload types and size.** The design says PDF, Excel or Word up to 10 MB. Confirm, and whether scanned images
   (JPG / PNG) are also accepted. Recommended: as designed, plus PDF scans.
9. **Product list.** The nine products in the design; should it follow the app's loan types (Medical Equipment,
   MSME / CGTMSE, Construction Equipment, Project Finance) instead? Recommended: the app's loan types, so policies
   map to New Chat categories.
10. **Is a banker also a lender contact?** Should an approved banker's name and branch appear in "Show more bankers"
    for channel partners. Recommended: not until the banker opts in on a separate consent screen.
