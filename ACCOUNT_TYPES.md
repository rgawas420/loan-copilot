# Account types: Channel Partner and General User

Two kinds of account, each with its own Home page, menus and permissions, and an admin approval for new Channel
Partners. The audits, decisions and design are in [AUTH_ROLES_AUDIT.md](AUTH_ROLES_AUDIT.md) and
[CHANNEL_PARTNER_AUDIT.md](CHANNEL_PARTNER_AUDIT.md) (decisions D1-D13). This file covers what is built and how to
switch it on. (The third type, Banking Partner, has its own guide.)

| Type | Stored as | Who | Gets |
|---|---|---|---|
| **Channel Partner** | `partner` | DSA / channel partner. Every account made before this change. | Everything available today, once approved |
| **General User** | `customer` | A borrower asking about their own loan | New Chat (own loan), Document Chat, case document upload, voice (when on), Help & Support |

The type is separate from the staff role (`Standard` / `Support Manager` / `Admin`). Admins and Support Managers
keep every feature whatever their type.

## Switches

| Setting | Default | Meaning |
|---|---|---|
| `ACCOUNT_TYPES` | `off` | `on`: types apply (permissions, Home pages, the sign-up choice). `off`: everyone is treated as a Partner, exactly as before. The stored type is kept either way. |
| `PARTNER_APPROVAL` | `off` | Needs `ACCOUNT_TYPES=on`. `on`: a Channel Partner who signs up waits for an admin's approval and the form asks the PIN code, firm and "referred by"; a General User can apply to become one. `off`: new partner sign-ups are approved at once. An applicant already waiting **stays waiting** when it is switched off (D13). |
| `PARTNER_RETENTION_DAYS` | `90` | Decision D11: a rejected Channel Partner applicant who has not applied again this many days after the rejection is removed at the next start-up. See "Rejected applicants" below. |
| `TRUSTED_ORIGINS` | empty | Extra sites (full origins, comma-separated) allowed to send state-changing API requests with the login cookie. The app's own domains need no entry. |

## What a User (customer) does not get

The server enforces all of this; the menus only follow it.

- **Pages and API, partner-only** (403 `not_for_account`):
  - billing: plans, subscription, invoices, usage history
  - team and seats
  - own AI provider keys
  - the 21-point checklist
  - "Show more bankers"
- **The usage meter stays** (`/api/usage/current`). Users run on the Free plan limits.
- **In answers:**
  - no bank RM names or numbers (they see: *"Bank RM names and contact numbers are shared by your 9paisa partner…"*)
  - no bank compare
  - knowledge-base **Payout, Codes, Contacts and Company list** documents are never used as evidence
- **Teams:** a User account cannot be added to a partner's team.

## Channel Partner approval

**Mobile and email on every sign-up.** Both forms (and the mobile app) ask a 10-digit Indian mobile (`+91`, stored as
10 digits in `users.mobile`) and an email. One account per mobile. Mobile and email are checked for format and
uniqueness only: there are no codes, because there is no SMS gateway and no email check yet (D3). Admins see "Email
not verified" on password sign-ups. Mobiles and emails are masked in lists, and never sent to a model, the logs or a
web search.

**Status (`users.review_status`):**

| Status | Meaning | The account can use |
|---|---|---|
| empty | Approved before this change, or made by an admin (D2) | Everything for its type |
| `pending` | Waiting for review | Its application page and Help & Support only |
| `changes_requested` | The admin asked for changes (with a message) | The same |
| `rejected` | Not approved (with a reason) | The same; may apply again 30 days later (D8) |
| `approved` | Approved by an admin | Everything a Channel Partner gets |

The limit for an applicant applies on every request, in routes **and** in answers (no RM names, partner sheets or bank
compare), whatever the switches say. A test walks every API route to prove it (`test_partner_approval.py`). An
applicant never holds a team seat (D6). When a team owner or team admin adds one, it becomes a **seat request**:
- it keeps a seat free for them but gives them nothing;
- the Team panel shows them as "Waiting for 9paisa approval", with **Cancel**;
- the admin queue and detail show "Wants to join team X", and the applicant's details show the team;
- the admin's approval seats them in that team (the panel says "Joined the team …"), a rejection drops the request, and "ask for changes" keeps it.

A rejected applicant cannot be asked for again.

**The applicant:**
- Home is the status of the application: what happens next, the admin's message or reason, their details (editable
  while waiting or after changes were asked), **Send again**, and **Apply again** from 30 days after a rejection.
- The admins get a push alert for each application, and the applicant gets an email for each decision (D10). The email
  needs SMTP and `PUBLIC_BASE_URL` in production; without them the status page is the only notice.
- After approval, Home shows "Your Channel Partner account is active." once.
- A **General User** can apply at `#/partner-apply` (switch on): the account becomes a waiting applicant at once. Home
  no longer shows a **Become a Channel Partner** card (removed 2026-12-13).
- An account with no mobile (made before this change, or by an admin) is asked for one on Home. **Skip** asks again
  after 7 days. Nothing is ever blocked for it (D5).
- A deactivated account is told: "This account is deactivated. Contact the 9paisa team for help."

**Rejected applicants (D11).** At each start-up, `partner_review.sweep()` looks for applicants rejected more than
`PARTNER_RETENTION_DAYS` (90) days ago who have not applied again since:
- someone who **signed up as a Channel Partner** is deleted with everything the account holds (`accounts.delete_user`);
- someone who **was a General User before applying** keeps the account and becomes a General User again, so their own loan chats stay. Only the partner details go.

In both cases the decision history stays, with the messages and reasons blanked. The activity log records
`partner_application_expired`. The status page and the rejection email tell the applicant this beforehand, with
the date on the status page. Waiting, changes-requested and approved accounts are never touched.

**Admin steps** (Admin > **Channel Partners**, also reached from the "…: review" link in an Admin > Users row):
1. The queue lists applicants, waiting longest first, with masked contacts and a search box. Each row shows how many
   days they have waited since applying.
2. Open one to see their details in full, the history, and possible duplicates (same firm; same name and PIN).
3. **Approve**, **Ask for changes** (message required) or **Reject** (reason required), then confirm. The account follows
   on its next request, and the history and activity log keep who decided, when and why. The panel says whether the
   email was sent.
4. **Deactivate** blocks sign-in (with a note); **Activate** undoes it.

Only admins decide. Support Managers see the queue masked in the Support Desk, without deciding (D7).

## Login

- Login is unchanged: Google sign-in plus email and password, the same sessions and roles.
- When `ACCOUNT_TYPES=on`:
  - The **sign-up** screen asks *General User* or *Channel Partner* (D1), plus the mobile. The choice is required.
  - A new account made with the Google button goes through a short step that asks the type and the mobile (and, for an applicant, the partner details).
  - An old mobile-app version that sends no type or mobile is told to update the app.
  - The AI routes that used to answer visitors who were not logged in (questionnaire, intake, recommend, chat, KB ask, templates form) now require a login.
- Every state-changing `/api` request that a browser sends from another website is refused, whatever the switch (`app/core/csrf.py`). Requests with no `Origin` header still pass: the mobile app, scripts and the payment webhook.

## Home pages

With the switch on, opening the app lands on **Home** (`#/home`). `#/` is still New Chat.

- **Partner Home:** New case, Analyse documents, Team and plan, Help & Support, recent cases, Document Chat files, plan and usage.
- **User Home:** Ask about my loan, Check my documents, Help & Support, my loan chats, my documents.
- **Channel Partner applicant Home:** the application status page (see above).
- Under the person's name, the sidebar shows **Channel Partner**, **Channel Partner (applied)** or **General User**.
- The Hindi and Marathi screen text for these pages is a **draft** in `frontend/src/i18n/hi.js` and `mr.js`, to be reviewed with the other translations.

## Admin

- **Admin > Users** has an **Account type** column (Channel Partner / General User), an approval filter, and a "…: review" link on each applicant's row.
  - Changing the type applies from the person's next request, without logging them out.
  - Each change is in the activity log (`type=customer`).
- **Add user** also asks for the type and, optionally, the mobile. A Channel Partner made by an admin is approved at once.
- The role option that used to be called "User" is now **"Standard"**. The role is unchanged; only its label changed, so it does not clash with the new User account type.

## Rollout

1. **Deploy with `ACCOUNT_TYPES=off`.**
   - The migration adds `users.account_type`, and every existing account becomes `partner`.
   - Nothing changes for anyone, except that cross-site API writes are refused.
2. **Check in production that nothing changed:**
   - Log in as a partner: New Chat opens as before.
   - Billing and Document Chat work.
3. **Set `ACCOUNT_TYPES=on` and restart.** Then:
   - Sign up a test customer and check that their Home has no Team and plan and no billing menu item.
   - Ask "HDFC home loan RM in Pune" as that customer: the answer must not show RM names.
   - Switch the test account to Partner in Admin > Users and reload: the partner Home appears.
4. **Rollback:** set `ACCOUNT_TYPES=off` and restart. Everyone is a partner again. The stored types stay for the next try, and no data migration is needed.

### Channel Partner approval rollout

1. **Before switching on:** check that SMTP and `PUBLIC_BASE_URL` are set in production. Without them decisions are
   still made, but the applicant only learns of them from the status page.
2. **Deploy with `PARTNER_APPROVAL=off`.** The migration adds `users.mobile` (with its unique index) and the
   `partner_profiles` and `account_reviews` tables. Existing partners keep an empty status, which counts as approved.
   Check that:
   - a current partner logs in and New Chat, RM names and billing work as before;
   - sign-up asks for the mobile, and a new Channel Partner opens with partner features straight away.
3. **Set `PARTNER_APPROVAL=on` and restart.** Then, with a throwaway email and mobile:
   - sign up as a Channel Partner: the form asks the PIN; Home is the status page; `#/billing` and `#/docs` lead back to it; asking "HDFC home loan RM in Pune" is refused;
   - in Admin > Channel Partners: ask for changes, edit and send again as the applicant, then approve: the partner Home appears on the next page load, and "Your Channel Partner account is active." shows once;
   - sign up a General User, open `#/partner-apply`, apply, and reject them: the reason and the apply-again date show;
   - deactivate the throwaway accounts at the end.
4. **Rollback:** set `PARTNER_APPROVAL=off` and restart. New sign-ups are approved at once again. Anyone already
   waiting stays waiting (D13), so decide them in Admin > Channel Partners. No data needs to change.

**Known limits:**
- No SMS or email codes (D3): an SMS needs a DLT gateway.
- The Hindi and Marathi text is a draft.
- Server error messages on the application page follow the server's own catalogue.

## Tests

| Area | Tests |
|---|---|
| Unit and integration | `tests/test_account_types.py`, `tests/test_account_permissions.py`, `tests/test_csrf.py` |
| Channel Partner approval | `tests/test_partner_approval.py` (mobile, permissions, route walk, answers), `tests/test_partner_review.py` (admin queue and decisions), `tests/test_partner_application.py` (the applicant's side, D11 sweep), `tests/test_partner_team_requests.py` (D6 seat requests), `tests/test_partner_screens_i18n.py` (hi/mr entries) |
| E2E (own server, both switches on) | `tests/e2e/test_e2e_account_types.py`: General User sign-up and Home, partner Home, admin switching a type, Channel Partner sign-up at 1280 and 390 px, admin approval in the console, the status page (pending, changes and send again, rejected), deactivated sign-in, a General User applying, the notices, a team owner's seat request approved |

The full non-golden regression on 2026-12-08 had 11 failures. They fail the same way on the commit before this work
(5002d5a), because the developer `.env` switches `AI_ENGINE`, `BANK_COMPARE` and `MULTILINGUAL` on, plus the known
`test_ai_security.py::test_a_preview_stays_inside_its_own_request`.

## Code map

| Where | What |
|---|---|
| `app/core/permissions.py` | The feature map, `effective_type`, `allowed`, `features` |
| `app/api/deps.py` | `require_feature`, `feature_caller` |
| `app/services/accounts.py` | Column, migration, `register` / `google_login` / `update_user(kind=)` |
| `app/rag/metering.py` | `account_type()` / `shows()`: the request's type, from its usage reservation |
| `app/rag/bankers.py`, `lookup.py`, `retrieval.py`, `app/intelligence/bank_case.py` | Hiding RM contacts, partner sheets and bank compare |
| `app/core/csrf.py` | The cross-site request check |
| `app/services/contacts.py` | Mobile and email cleaning and masks |
| `app/services/partner_review.py` | Partner details, the review history, queue, decisions, the applicant's view, apply / send again |
| `app/api/partner_admin.py`, `app/api/partner.py` | The admin's and the applicant's routes; `PUT /api/account/mobile` |
| `frontend/src/components/PartnerReview.jsx`, `PartnerApplication.jsx`, `AccountNotices.jsx`, `SignUpDetails.jsx` | Admin review, status / apply page, Home notices, the shared details fields |
| `frontend/src/components/Dashboard.jsx` | Both Home pages |
| `frontend/src/App.jsx` | Access from `/api/auth/me`, the Home route, page guards |
