# Channel Partner approval: Stage 0 audit

Stage 0 of [CHANNEL_PARTNER_APPROVAL_PROMPT.md](CHANNEL_PARTNER_APPROVAL_PROMPT.md). Code read on 2026-12-12, branch
`byok` at `ab548af`. No code was changed.

## Summary

- The building blocks exist:
  - two self-service types, `customer` and `partner`, and one permission map that every guarded route uses
  - per-request user loading, so a decision applies on the next request
  - a full approval workflow, but only for Banking Partners
- **What is missing:**
  - a self-registered Channel Partner gets every partner feature at once
  - `users` has no mobile column
  - nothing verifies a sign-up email
- **Biggest risk (section 2):** the answer code decides what to show from the type name alone, through
  `metering.shows()`. Every type switch (`ACCOUNT_TYPES=off`) turns everyone back into a full partner. A pending
  partner must be restricted **whatever the switches say**, as bankers already are.
- **Existing gaps found (section 7):**
  - the API makes a full partner when no type is sent, which is what the mobile app does today
  - no email verification on password sign-ups
  - if production has no SMTP set up, approval emails will not go out

---

## 1. Where accounts are created

Every `INSERT INTO users` is in `app/services/accounts.py`.

| Path | Code | Type today | Approval state today | What must change |
|---|---|---|---|---|
| Web sign-up, email + password | `POST /api/auth/register` → `accounts.register` (line 153) | Picker value. **None = partner.** The web form requires a choice when `ACCOUNT_TYPES=on`, but the API does not | none | Take the mobile. Partner → `pending` when `PARTNER_APPROVAL=on`. Refuse a missing type when types are on |
| Google, sign-up screen | `POST /api/auth/google` → `accounts.google_login` (line 245) with `kind` | Picker value | none | Take the mobile. Partner → `pending` |
| Google, "Welcome back" screen, new account | same, `ask_type=True` → 409 `account_type_needed`, then the picker resends | Picker value | none | The 409 step must also ask for the mobile (`profile_needed`) |
| Google, existing email | `google_login` links `google_sub` to the account with the same email | Kept | Kept | Nothing. The account keeps its state |
| Admin > Users > Add user | `POST /api/admin/users` reuses `RegisterIn` → `accounts.register` | Admin's choice | none | Mobile optional for admins (decision D5). Partner made by an admin = `approved` and logged |
| Admin changes a type | `PATCH /api/admin/users/{id}` → `update_user(kind=)` | Admin's choice. A banker cannot be changed | Kept | Customer → partner by an admin = `approved`. Partner → customer clears the status |
| Banking Partner submit | `banker_applications.submit` → `accounts.create_banker` | `banker`, `pending` | `ba_applications` | Copy the verified mobile into `users.mobile` so one mobile is one account across all types |
| Mobile app sign-up | `mobile/src/screens/RegisterScreen.tsx` → `/auth/register` with name, email, password only | **Always partner** (no type sent) | none | See section 6 |
| Team seat | `teams.add_member` | Not created: links an existing account | Checks `permissions.allowed(u, "team")` | A pending partner already fails this check. See decision D6 |
| First account, or one listed in `ADMIN_EMAILS` | `_new_role` → role `admin` | any | n/a | Staff keep everything. Never pending |

## 2. Where partner access is decided

**Routes.** `permissions.allowed()` gates every partner feature. Every guarded route calls it:
`require_feature`, `feature_caller`, router-level guards (Document Chat, case documents, Support), `voice.allowed`,
`cibil_check.visible`, Tools, and `teams.add_member`. If `allowed()` refuses a pending partner, every guarded route
refuses them. Checked file by file in `app/api/`.

Routes that check only "signed in", and what a pending partner would get from them:

| Route | Risk |
|---|---|
| `/conversations` list / create / get / rename / delete, `/feedback`, `/attachments/{id}` file / delete, `/conversations/{cid}/cases` | Own data only. No AI, no partner material. Low |
| `/conversations/{cid}/cases/{id}/to-sheet` | Own case memory, no model call. Low |
| `/usage/current`, `/language`, `/monitoring/notice`, ads click/hide/report, `/tools` list | Own settings and lists. Low |
| `/pin/{pin}`, `/case/save`, `/case/{id}` | Open to visitors today (not new). Low |

**Answer paths: the real gap.** `app/rag/metering.account_type()` and `shows()` (lines 58-76) decide whether an
answer may include RM names and numbers (`bankers.py:255`), payout / codes / contacts / company-list documents
(`lookup.py:274`, `retrieval.py:452`) and bank compare (`intelligence/bank_case.py:33`).

- `shows()` returns `account_type() in FEATURES[feature]`. It reads only the type name, never the approval state.
  A pending partner whose type is `partner` would get all of that material if they ever reach an answer route.
- They would reach one if D4 lets them use General User features, or if one route guard is missed.
- `account_type()` also returns `partner` when `ACCOUNT_TYPES=off` or when there is no meter. Answer routes are
  always metered with the user's reservation (`routes._metered`, the Document Chat stream), so the no-meter
  fallback is limited to attachment parsing, which does no retrieval.

**Switches.** `effective_type()` returns `partner` for every non-banker when `ACCOUNT_TYPES=off`. Bankers are the
exception: "a bank employee must never get partner material". A pending partner needs the same rule. If an admin
turns `ACCOUNT_TYPES` or `PARTNER_APPROVAL` off, pending and rejected applicants must not become full partners.

**Other direct reads:**
- `cibil_check.start` uses `effective_type(user) == CUSTOMER`. Harmless once the pending type is not `customer`.
- `/api/auth/me` returns `kind` from `effective_type()`.
- `App.jsx:111` treats `kind === "partner"` as partner menus.

**Recommendation.**
- Make `effective_type()` return a separate value, `partner_pending`, for a partner whose status is `pending`,
  `changes_requested` or `rejected`, regardless of switches.
- Only the `PARTNER_PENDING` features include that value.
- Make `shows()` use the same rule as `allowed()`.
- Then `metering`, CIBIL, `/me`, the menus and every route agree, with no list of call sites to keep in step.
- One test walks every route in the app as a pending partner, the way `test_support_manager.py` walks the staff
  routes.

## 3. Reusing the Banking Partner review

`banker_applications.py` (854 lines) is shaped around a 7-screen application:
- draft tokens before an account exists
- lender, designation and branch
- the policy file and Knowledge Base staging
- the `ba_applications` and `ba_events` tables

Putting partners in that table would mean most columns are empty for them, and the banker code would branch on the
type throughout.

**Recommendation: a small partner layer that uses shared helpers. No second queue engine.**

| Reuse as is | Move to a shared module and import from both | New, small |
|---|---|---|
| `users.review_status` and its four values (extend `set_review_status` to partners) | `mask_mobile`, `mask_email`, `clean_mobile`, `clean_email`, the transition-check pattern (`APPLICANT_MOVES` / `ADMIN_MOVES` / `NEEDS_REASON`) | `app/services/partner_review.py`: queue, decide, history |
| `verification.py` (if D3 asks for codes), `notify.py` (new `partner_*` templates), `admin_push.notify`, `accounts.log` | The decision dialog (reason box, confirm) and status badges from `BankerReview.jsx`, as a shared React component | One table `account_reviews(user_id, ts, actor_id, from_status, to_status, note)` for the history and the reason the applicant sees |
| `users.active` + `update_user(active=False)` (already deletes sessions) for Deactivate / Reactivate | | Admin > Customers > **Channel Partners** tab, beside Banking Partners |

Partner statuses: `pending` → `approved` | `changes_requested` | `rejected`, and `changes_requested` → `pending`
on resubmit. Deactivation stays `users.active = 0`. It is a separate flag that is already enforced at sign-in and on
every request (`session_user` joins `u.active=1`).

## 4. Data

- **`users` today:** `id, email (unique), name, password_hash, role, active, created, last_login, google_sub,
  account_type, review_status`.
- **Migrations:** `ALTER TABLE ... ADD COLUMN` inside `init_db()`, written to work on both SQLite and Postgres
  (`db.postgres()` when `DATABASE_URL` is set; production still uses SQLite). The partial unique index style
  (`users_google ... WHERE google_sub IS NOT NULL`) works on both.
- **Add:** `users.mobile TEXT` (10 digits, normalised by the shared `clean_mobile`), and
  `CREATE UNIQUE INDEX users_mobile ON users(mobile) WHERE mobile IS NOT NULL`. No existing account has a mobile,
  so there are no duplicates to resolve.
- **The Banking Partner mobile** lives in `ba_applications.mobile`, and its `contact_taken()` checks only
  applications. One rule for "mobile taken" must check both, or the banker's mobile is copied into `users.mobile`
  when the account is made at submit (recommended).
- **Existing partners: no data rewrite.** A partner with `review_status IS NULL` counts as approved: every account
  made before this change, and Google links. New self-registered partners get an explicit `pending`. This keeps the
  migration risk-free and means a forgotten code path defaults to "as today" for current partners. The admin
  filters count `NULL` as approved.
- **Local `audit.db`:** 12 partners (9 standard, 1 admin, 1 Support Manager), 1 customer, 2 bankers. Nothing
  conflicts.

## 5. What screens show today

| Place | Today | Change |
|---|---|---|
| `AuthScreen.jsx` | Type picker (2 types, or 3 with Banking Partner on), then name, email, password. Banking Partner hands over to `BankerRegistration.jsx` | Add the mobile field (`+91`, 10 digits, numeric keyboard). Line under Channel Partner about the check. Labels per D1 |
| `/api/auth/me` | `user` (with `review_status`), `features`, `kind`, `account_types` | `kind = partner_pending` for an applicant. `user.mobile`. The reason when changes were asked |
| `App.jsx:469-476` | `bankerWaiting` shows only the application to a banker under review | Same pattern for partners: a status page instead of Home |
| `Dashboard.jsx` | Partner Home and User Home | Unchanged. An approved partner sees the partner Home |
| Admin > Users (`AdminConsole.jsx:292-430`) | Account type column with a select. Banker shows its review state. Type filter. Status column = active/disabled. Add user with type | Show "Channel Partner · Pending" like the banker. Approval filter. Mobile column (admins only) |
| Admin > Customers > Banking Partners (`BankerReview.jsx`) | Banker queue | A Channel Partners tab beside it |
| Support Desk | Bankers, masked, view only | Partners, masked, view only (D7) |

## 6. Mobile app

- `authApi.ts` sends `{email, name, password}` to `/auth/register`, with no type and no mobile. The server then
  makes a **partner**, even with `ACCOUNT_TYPES=on`. `RegisterScreen.tsx` has no picker.
- If the mobile becomes required on the server, every installed copy of the app fails at sign-up with a 422. The
  server's own wording would show, because the screen displays the server message.
- **Recommendation:**
  - Update the app screen in Stage 2.
  - Make the server's 422 for a missing mobile or type say "Update the 9paisa app to create an account".
  - Whether the app is in users' hands yet decides how much this matters (decision D12).

## 7. Risks and gaps found

1. **(High, new risk) Answer-path leak.** See section 2. Fix centrally in `effective_type()` and `shows()`, and
   test with an answer that would include RM names.
2. **(High, new risk) Switches turning applicants into partners.** Pending and rejected partners must stay
   restricted with `ACCOUNT_TYPES=off` or `PARTNER_APPROVAL=off`. Turning approval off should only stop new
   sign-ups from starting as pending (D13).
3. **(Existing) The API makes a partner when no type is sent.** `RegisterIn.account_type = None` → partner, even
   with `ACCOUNT_TYPES=on`. The web form blocks this, but the mobile app and any script do not. With
   `ACCOUNT_TYPES=on` in production today, anyone can become a full partner by calling the API without a type.
   Approval removes the harm (they would be pending). The API should also require the type when types are on.
4. **(Existing) Sign-up emails are not verified.** Anyone can register with someone else's email address and
   password. An admin approving a partner would be approving an unverified email. Google sign-ups are verified by
   Google. See D3.
5. **(Existing, release blocker for emails)** `NOTIFY_EMAIL_PROVIDER` defaults to `mock`, which is refused in
   production. `BANKING_PARTNER.md` says SMTP and `PUBLIC_BASE_URL` must be set before go-live. I could not confirm
   from here whether SMTP is set in production. Without it, approval and rejection emails fail, and the applicant
   learns the result only by signing in. No SMS gateway is chosen (DLT needed).
6. **(Design) `teams.add_member` refuses pending partners** through `allowed(u, "team")`. That is safe, but an
   approved team owner cannot add a new colleague until an admin approves them. See D6.
7. **(Design) Duplicate mobile messages** reveal that a mobile is registered. The email path already says "An
   account with this email already exists", so the same wording for the mobile is consistent. It is not worse.
8. **(Privacy) `accounts.log` detail strings** must never include the mobile. Today the register log writes role
   and type only.
9. **(Existing, unrelated)** Local `.env` has `ACCOUNT_TYPES` and `BANKING_PARTNER` on. Full test runs need
   them overridden off, as noted in `ACCOUNT_TYPES.md`.

## 8. Plan check against the prompt

The stages in the prompt hold, with these adjustments:
- Stage 1 also carries:
  - the `effective_type` / `shows` fix
  - the "type required when types are on" fix
  - the `users.mobile` rule across bankers
- Stage 3 builds `partner_review.py` and the `account_reviews` history table. It does not reuse `ba_applications`.
- `changes_requested` is only useful if the partner form asks for more than name, mobile and email (D9). With
  nothing extra, Approve / Reject / Deactivate is enough.

---

## 9. Decisions for the user

Each has a recommendation. Reply "all as recommended" or name the ones to change.

| # | Question | Options | Recommendation |
|---|---|---|---|
| **D1** | Name of the borrower type on screen | "General User" (as you wrote), or keep "Individual User" (the Banking Partner picker) / "User" (sidebar) | **"General User" everywhere**: picker, sidebar, Admin > Users. One label, with hi/mr drafts |
| **D2** | Existing partners | Approved as they are, or all sent to review | **Approved**: `NULL` counts as approved, with no data rewrite |
| **D3** | Checking mobile and email at sign-up | (a) format and uniqueness only; (b) email code; (c) email + SMS codes | **(a) for launch**, with "Email not verified" shown to the admin on password sign-ups (Google = verified). Add (b) once SMTP is set in production. SMS (c) needs a DLT gateway |
| **D4** | What a pending partner may use | Status page only; status + Help & Support; or General User features while waiting | **Status page + Help & Support**, so they can ask about their application. The section 2 fix makes General User features safe too, if you prefer to offer them |
| **D5** | Existing accounts with no mobile, and admin-made accounts | Ask once after login with a Skip; or required before the next chat | **Ask once with Skip, and ask again after 7 days.** Mobile optional in Admin > Add user. Never block work |
| **D6** | A new member for an approved partner's team | Admin approves each member; adding a pending partner approves them (owner vouches); or members skip the review | **Admin approves each member.** The team screen says "waiting for 9paisa approval", and the queue shows "wants to join team X" |
| **D7** | Who decides | Admins only, or Support Managers too | **Admins only.** Support Managers see the queue masked, without deciding |
| **D8** | Becoming a partner later, and applying again | A General User can apply from their account; a rejected applicant can reapply | **Both yes:** "Apply to be a Channel Partner" on the General User Home (type changes to partner, status `pending`). Reapply allowed 30 days after a rejection |
| **D9** | Extra details on the partner form | Nothing extra; or PIN code (fills city/state) + firm name (optional) + DSA code / referred by (optional) | **PIN code + optional firm name + optional "referred by"**, so the admin has something to decide on. Keeps `changes_requested` useful |
| **D10** | Notices | Email on approve / reject / changes; push alert to admins on each application; SMS later | **As listed.** Emails need SMTP and `PUBLIC_BASE_URL` in production, so check both before switching on. Until then the status page is the notice |
| **D11** | A rejected applicant's details | Keep; or delete the account after N days (the decision record stays) | **Delete after 90 days** with the existing `delete_user` path, in the same start-up sweep the bankers use |
| **D12** | Mobile app | Update `RegisterScreen.tsx` in Stage 2 and send old versions a clear "update the app" message; or leave the app for later | **Update it in Stage 2.** Tell me whether the app is already in users' hands |
| **D13** | `PARTNER_APPROVAL=off` after being on | Pending applicants become partners; or they stay pending until an admin decides | **They stay pending.** Off only means new sign-ups are approved at once |

### 9a. Answers (2026-12-12)

The user accepted **all thirteen recommendations as written**. D12 was not answered on whether the app is already
installed by users, so the build assumes it may be: old app versions get a clear "update the app" message.
