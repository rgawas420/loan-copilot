# Account types: Partner and User (customer)

Two kinds of account, each with its own Home page, menus and permissions. The audit, decisions and design are in
[AUTH_ROLES_AUDIT.md](AUTH_ROLES_AUDIT.md). This file covers what is built and how to switch it on.

| Type | Stored as | Who | Gets |
|---|---|---|---|
| **Partner** | `partner` | DSA / channel partner. Every account made before this change. | Everything available today |
| **User** | `customer` | A borrower asking about their own loan | New Chat (own loan), Document Chat, case document upload, voice (when on), Help & Support |

The type is separate from the staff role (`Standard` / `Support Manager` / `Admin`). Admins and Support Managers
keep every feature whatever their type.

## Switches

| Setting | Default | Meaning |
|---|---|---|
| `ACCOUNT_TYPES` | `off` | `on`: types apply (permissions, Home pages, the sign-up choice). `off`: everyone is treated as a Partner, exactly as before. The stored type is kept either way. |
| `TRUSTED_ORIGINS` | empty | Extra sites (full origins, comma-separated) allowed to send state-changing API requests with the login cookie. The app's own domains need no entry. |

## What a User (customer) does not get

The server enforces all of this; the menus only follow it.

- **Pages and API, partner-only** (403 `not_for_account`):
  - billing: plans, subscription, invoices, usage history
  - team and seats
  - own AI provider keys
  - the 21-point checklist
  - "Show more bankers"
  - the "Fill the form" templates
- **The usage meter stays** (`/api/usage/current`). Users run on the Free plan limits.
- **In answers:**
  - no bank RM names or numbers (they see: *"Bank RM names and contact numbers are shared by your 9paisa partner…"*)
  - no bank compare
  - knowledge-base **Payout, Codes, Contacts and Company list** documents are never used as evidence
- **Teams:** a User account cannot be added to a partner's team.

## Login

- Login is unchanged: Google sign-in plus email and password, the same sessions and roles.
- When `ACCOUNT_TYPES=on`:
  - The **sign-up** screen asks *"I am: A customer / A 9paisa partner"*, and the choice is required.
  - Someone who creates an account with the Google button on the **login** screen is not asked, so they become a Partner. An admin can switch them.
  - The AI routes that used to answer visitors who were not logged in (questionnaire, intake, recommend, chat, KB ask, templates form) now require a login.
- Every state-changing `/api` request that a browser sends from another website is refused, whatever the switch (`app/core/csrf.py`). Requests with no `Origin` header still pass: the mobile app, scripts and the payment webhook.

## Home pages

With the switch on, opening the app lands on **Home** (`#/home`). `#/` is still New Chat.

- **Partner Home:** New case, Analyse documents, Team and plan, Help & Support, recent cases, Document Chat files, plan and usage.
- **User Home:** Ask about my loan, Check my documents, Help & Support, my loan chats, my documents.
- Under the person's name, the sidebar shows **Partner** or **User**.
- The Hindi and Marathi screen text for these pages is a **draft** in `frontend/src/i18n/hi.js` and `mr.js`, to be reviewed with the other translations.

## Admin

- **Admin > Users** has an **Account type** column (Partner / User (customer)) and a filter.
  - Changing the type applies from the person's next request, without logging them out.
  - Each change is in the activity log (`type=customer`).
- **Add user** also asks for the type.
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

## Tests

| Area | Tests |
|---|---|
| Unit and integration | `tests/test_account_types.py`, `tests/test_account_permissions.py`, `tests/test_csrf.py` |
| E2E (own server, switch on) | `tests/e2e/test_e2e_account_types.py`: customer sign-up and Home, partner Home, admin switching a type |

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
| `frontend/src/components/Dashboard.jsx` | Both Home pages |
| `frontend/src/App.jsx` | Access from `/api/auth/me`, the Home route, page guards |
