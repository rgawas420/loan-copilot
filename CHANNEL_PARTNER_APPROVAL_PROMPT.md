# 9paisa Loan Copilot: General User and Channel Partner registration with admin approval (staged build prompt)

Act as a principal SaaS architect, senior full-stack developer and security engineer, working in the existing
9paisa Loan Copilot repo (FastAPI + React + Expo mobile app, branch `byok`).

Upgrade the existing authentication and registration so that:

1. Sign-up offers two user types: **General User** (a borrower) and **Channel Partner** (a DSA / loan agent).
2. **Both registration forms ask for a Mobile Number and an Email Address.**
3. A **Channel Partner account must be approved and activated by an administrator** before it can use any partner
   feature. Until then the person can sign in only to see their application status.

**This is an upgrade, not a new system.** Most of the pieces already exist. Extend them; add no second login,
user table, registration route, OTP engine, approval queue or notification sender.

| Already built | Where | Reuse it for |
|---|---|---|
| Account types `customer` / `partner` / `banker`, kept apart from the staff role | `users.account_type`, `app/services/accounts.py`, `app/core/permissions.py`, guide `ACCOUNT_TYPES.md` | The two types. `customer` is the General User, `partner` is the Channel Partner |
| One permission map, server-enforced | `permissions.FEATURES`, `effective_type`, `allowed`, `features`; `deps.require_feature`; `/api/auth/me` `features` + `kind` | Blocking every partner feature until approval |
| Approval state on the user row | `users.review_status`, `accounts.set_review_status`, `BANKER_PENDING` | The partner's approval state (one column, both types) |
| Banking Partner review: queue, detail, approve / reject / send back, reason, retention sweep | `app/services/banker_applications.py`, `app/api/banker_admin.py`, `frontend/src/components/BankerReview.jsx` | The pattern (and code, where it generalises) for the partner review |
| Verification codes (hashed, 10 min, 5 tries, send limits) | `app/services/verification.py` | Mobile / email codes, if decision D3 asks for them |
| Fixed-template email and SMS, mock refused in production | `app/services/notify.py` | Approval / rejection messages |
| Admin push alerts, Support Manager role | `admin_push.notify`, Support Desk | "New Channel Partner application" alert, view-only access |
| Sign-up screen with the type picker, Google sign-up picker (409 `account_type_needed`) | `frontend/src/components/AuthScreen.jsx`, `app/services/google_auth.py`, `app/api/accounts.py` | The two forms, and the Google path asking for the missing mobile |
| Admin > Users with Account type column and filter, activity log | `AdminConsole.jsx`, `accounts.update_user`, `accounts.log` | Status column and filter, every decision logged |
| Mobile app sign-up | `mobile/src/screens/RegisterScreen.tsx`, `mobile/src/api/authApi.ts` | The same fields and the pending screen in the app |
| Language catalogue | `frontend/src/i18n.js`, `hi.js`, `mr.js` | Every new label |

Work one stage at a time. After each stage, stop and report what changed, the test results and anything you found.
Do not start the next stage until the user says so.

---

## 1. Rules that cannot be broken

**Who is who**
- Two self-service types: `customer` shown **General User** (exact wording: decision D1) and `partner` shown
  **Channel Partner**. Banking Partner (`banker`) keeps its own flow; do not change it except to share code.
- The type stays separate from the staff role. Admins and Support Managers keep every feature, whatever their type.
- A General User account works as soon as it is created, as today.

**Channel Partner approval**
- A new self-registered Channel Partner starts as **pending**. Until an admin approves:
  - no partner feature, enforced on the **server** for every route and every answer path (RM names and numbers,
    payout / codes / contacts / company-list documents, bank compare, checklist, templates form, billing, team,
    own AI keys, partner tools, lender screening). Hiding a menu is not enough.
  - the person can sign in and see only the application status page, Help & Support (decision D4) and sign out.
- Statuses: `pending` → `approved` | `changes_requested` | `rejected`, plus admin **deactivate / reactivate** of an
  approved partner. Use the existing `users.active` for blocking sign-in. `review_status` decides partner access.
  Do not add a third flag that means the same thing.
- Only an admin can approve, reject (with a reason the applicant sees), send back for changes, deactivate or
  reactivate. Support Managers can view (masked) but not decide (decision D7). Every decision goes in the activity
  log with who, when and why.
- A decision applies on the person's **next request**, without logging them out. A partner who is rejected or
  deactivated loses access straight away, including in a chat that is already open.
- "Submitted" or "pending" is never shown as approved, on the web, in the mobile app or in an email.

**No accidental partner access.** This is the main risk, so check it in Stage 0 and cover it with tests:
- `permissions.effective_type()` returns `partner` for everyone when `ACCOUNT_TYPES=off`, and other code reads the
  type directly (`app/rag/metering.account_type()` / `shows()`, `bankers.py`, `lookup.py`, `retrieval.py`,
  `intelligence/bank_case.py`). A pending partner must not reach partner material through any of these.
- Existing partner accounts are **approved by the migration** (grandfathered, decision D2), so no current partner loses
  access on deploy.
- Accounts an admin creates or switches to Partner in Admin > Users are approved by that act and logged.
- Members an approved partner adds to their team: decision D6. Never let a team invite bypass the review.
- A General User cannot make themselves a partner. Only a new application (decision D8) or an admin can.

**Mobile number and email**
- Both forms require: full name, **mobile number** (10-digit Indian mobile, `+91` shown, first digit 6-9, stored
  normalised as 10 digits), **email address** (the login ID, as today), and a password (or Google).
- One account per email (as today) and **one account per mobile**. A duplicate gets a polite "already registered:
  sign in", but the message must not reveal *which* account holds it to someone who is not signed in.
- Google sign-up gives the email but not the mobile. Ask for the mobile (and the type) before the account is made,
  by extending the existing 409 `account_type_needed` step. Never create a half-filled account.
- Whether the mobile and email are **verified by code** at sign-up: decision D3. No SMS gateway is chosen yet (DLT
  registration needed) and SMTP must be set in production. The mock sender stays refused in production.
- Existing accounts with no mobile: decision D5. Never lock an existing user out of their work for it.

**Privacy and security**
- Mobile and email are personal data. They never reach a model, a web query, an analytics event or the logs. Mask
  them in lists and in the Support Manager view (`98xxxxx210`, `r***@gmail.com`).
- Keep the existing protections: `auth_rate_limited` on the auth routes, the CSRF Origin check, password rules,
  hashed codes. Validate on the server, not only in the form.
- Pending and rejected partners must never be charged and never be offered paid plans or seats.

**Process**
- Do not run golden tests, golden seeds or the release gate without the user's explicit OK.
- Do not deploy, and do not change production settings.
- Do not commit until the user says "commit".
- Edit files with the editor tools, never PowerShell `Get-Content`/`Set-Content` (it garbles UTF-8 text).
- After backend edits, restart the local server and prove the new code is running. Do not trust auto-reload.

---

## 2. Switch

| Setting | Values | Meaning |
|---|---|---|
| `PARTNER_APPROVAL` | `off` (default) / `on` | `on`: new self-registered Channel Partners start as pending and need an admin's approval. `off`: partners are approved at sign-up, exactly as today. The mobile field and the stored statuses are kept either way. |

`PARTNER_APPROVAL=on` needs `ACCOUNT_TYPES=on` (which is already on in production). With `ACCOUNT_TYPES=off`
there is no picker and no pending state. Rollback = set `PARTNER_APPROVAL=off` and restart: nobody already approved
loses access, and pending applications wait in the queue (state in the guide what happens to them).

---

## 3. Stages

### Stage 0: Audit (no code)

Read the code and write `CHANNEL_PARTNER_AUDIT.md`:
1. The sign-up and login paths end to end: email/password, Google (sign-up and "Welcome back"), admin "Add user",
   the mobile app, team invites, and any other place a `users` row is created. For each one, where the type and the
   approval state would be set.
2. Every place that decides partner access: `permissions.py`, `require_feature` routes, `metering.account_type()` /
   `shows()` and the RAG and intelligence modules that hide partner material, plus any route that checks only "signed
   in". List each one that a pending partner would still pass today.
3. How much of `banker_applications.py` / `banker_admin.py` / `BankerReview.jsx` can be shared without making the
   banker flow harder to follow. Recommend one of: generalise it to both types, or a small partner layer that calls
   shared helpers. No copy-pasted second queue.
4. The current `users` columns, indexes and migration style. Where `mobile` goes, its uniqueness index, and how
   existing duplicate or empty values are handled.
5. What Admin > Users, the Support Desk, `/api/auth/me` and `Dashboard.jsx` show today, and what changes.
6. Mobile app: what an old app version sends to `/auth/register`, and what happens to it if the mobile becomes
   required.
7. Risks, and anything that looks like an existing bug.
8. **Decisions** for the user, each with a recommendation:
   - **D1** Label: "General User", or keep the current "Individual User" / "User" wording (and in hi/mr).
   - **D2** Existing partners: approved by the migration (recommended) or sent to review.
   - **D3** Mobile and email verification at sign-up: none (format and uniqueness only, recommended until an SMS
     gateway is chosen), email code only, or both codes (needs DLT SMS).
   - **D4** What a pending partner may use: status page only, status + Help & Support (recommended), or General User
     features while waiting.
   - **D5** Existing accounts without a mobile: asked once after login and can skip, or required before the next chat.
   - **D6** Team members of an approved partner: approved with the owner (recommended) or reviewed one by one.
   - **D7** Who decides: admins only (recommended); Support Managers view masked details only.
   - **D8** Can a General User apply to become a Channel Partner from their account, and can a rejected applicant
     apply again (after how long)?
   - **D9** What the partner application asks besides the common fields: nothing extra (recommended for v1), or
     business details such as firm name, PAN, city, DSA code.
   - **D10** Notices: email on approve / reject / changes requested (needs SMTP and `PUBLIC_BASE_URL` in production),
     admin push alert on each new application; SMS later.
   - **D11** Retention for rejected applications' personal details (the decision record stays).

Stop. Do not start Stage 1 until the user answers.

### Stage 1: Data and permissions

- `users.mobile` (normalised, unique when present), migration in the existing style, `accounts` helpers to set and
  check it; a shared validator used by every path.
- `users.review_status` used for partners too. The migration approves existing partners (per D2). Admin-created and
  admin-switched partners are approved and logged.
- `permissions.py`: a pending / changes-requested / rejected partner gets only the allowed pre-approval features
  (a `PARTNER_PENDING` set beside `BANKER_PENDING`), whatever path reads the type. Fix every gap the audit listed.
- `/api/auth/me` returns the approval state so the web and mobile apps can show the status page.
- `PARTNER_APPROVAL` setting.
- Tests: migration on a copy of a real-shaped DB; mobile normalisation and uniqueness; pending partner refused on
  **every** partner route and kept out of RM contacts / partner documents / bank compare in answers; approved
  partner unchanged; switch off = today's behaviour; banker flow unchanged.

Stop and report.

### Stage 2: Registration (web, Google and mobile app)

- `RegisterIn` and `accounts.register` take the mobile. Server checks the type, mobile, email and duplicates.
  Partners start pending when the switch is on.
- `AuthScreen.jsx`: the type picker first, then one form with name, mobile, email and password. Same layout for both
  types, with a line under Channel Partner: "The 9paisa team checks every Channel Partner before partner features
  open." Clear field errors, no keyboard pop-up on load, works at 390 px.
- Google: extend the 409 step so a new Google account gives its type **and mobile** before the account is made.
- Verification codes only if D3 asks for them, through `verification.py`.
- Mobile app `RegisterScreen.tsx` / `authApi.ts`: the same fields, plus a clear message for old app versions (per the
  audit's point 6).
- Tests for each path, including duplicates, bad mobiles, and Google without a mobile.

Stop and report.

### Stage 3: Admin approval workflow

- Admin > Customers > **Channel Partners** (beside Banking Partners): queue with filters (pending, changes
  requested, approved, rejected, deactivated), search, detail view, and Approve / Send back with a note / Reject with
  a reason / Deactivate / Reactivate. Shared components with `BankerReview.jsx` where the audit recommends it.
- Admin > Users: a Status column and filter; the same actions from the user row.
- Duplicate hints for the admin (same mobile or email domain as another account), never automatic decisions.
- Notices per D10 through `notify.py`; push alert to admins on each new application.
- Support Manager view-only, masked (per D7). Extend `test_support_manager.py`'s allow-list deliberately.
- Activity log entries for every action. Tests for every transition and who can make it.

Stop and report.

### Stage 4: The applicant's experience

- Pending partner after sign-in: an application status page (status, date applied, what happens next, the admin's
  note if changes are asked for, edit and resubmit, Help & Support per D4, sign out) instead of the partner Home.
  The same in the mobile app.
- Approved: the normal partner Home on the next request, plus a one-time "Your partner account is active" notice.
- Rejected: the reason, and what they can do next (per D8). Deactivated: cannot sign in, with a plain message.
- Existing users without a mobile: the prompt per D5.
- Browser check of every state at desktop width and 390 px.

Stop and report.

### Stage 5: Languages, guide, tests, rollout

- hi / mr catalogue entries for every new label (marked draft for review, like the earlier ones).
- Update `ACCOUNT_TYPES.md` (types, mobile, approval, switch, admin steps, rollout, rollback, known limits such as no
  SMS gateway) rather than writing a separate guide, unless it gets too long.
- `tests/e2e/`: General User sign-up works at once; Channel Partner sign-up lands on pending and cannot open a
  partner page or get RM names in an answer; admin approves in the UI and the partner Home appears; send back and
  resubmit; reject shows the reason; deactivate blocks sign-in; 390 px has no sideways scroll.
- Full non-golden regression, with the developer `.env` switches overridden as the earlier guides describe. Report
  every failure and whether it also fails without this work.
- Rollout steps: deploy with `PARTNER_APPROVAL=off` and check that nothing changed for current partners, then
  switch it on and test with a throwaway partner account, then the rollback.

Stop and report. The plan is complete when the user says "commit".
