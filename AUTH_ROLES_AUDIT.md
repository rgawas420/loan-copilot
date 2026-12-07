# Auth & roles audit: "User" and "Partner User" (Stage 0)

Date: 2026-12-07 · Branch: `byok` · No code changed. This file is the only addition.

## 1. How login works today

| Step | Where | What happens |
|---|---|---|
| Screen | `frontend/src/components/AuthScreen.jsx` | A "Continue with Google" button (shown when `GOOGLE_CLIENT_ID` is set), plus an email and password form. The sign-up link shows when `ALLOW_REGISTRATION=true`. |
| Google | `POST /api/auth/google` → `google_auth.verify` → `accounts.google_login` | Looks up the account by Google id, then by email (and links the Google id to it), or creates a new account with no password. |
| Password | `POST /api/auth/login` / `POST /api/auth/register` | Passwords are hashed with scrypt. A failed login takes the same time whether or not the email exists. |
| Role at sign-up | `accounts._new_role` | Emails listed in `ADMIN_EMAILS` and the very first account become `admin`. Everyone else becomes `user`. |
| Session | `api/accounts._set_session` | Random token in the `um_session` cookie: HttpOnly, SameSite=Lax, Secure in production, lasts 7 days (`SESSION_DAYS`). Only the token's SHA-256 is stored. |
| Each request | `deps.optional_user` → `accounts.session_user` | Joins the session to `users`, checking `active=1` and that the session has not expired. **The role is re-read on every request**, so a role change or deactivation applies on the next request. |
| Logout | `POST /api/auth/logout` | Deletes the session row and the cookie, and forgets keys added for that session only. |
| Frontend gate | `App.jsx:346-360` | Calls `api.me()`. With no user it shows `AuthScreen`. |

Note: my memory notes say production was switched to Google-only login on 2026-11-02 (943fe98). The current `AuthScreen` still shows the password form, and nothing in `app/core/config.py` turns it off. Either it was undone, or production hides it some way I can't see from here. **Please confirm (see D5).**

## 2. Roles that exist today

There are two separate kinds of role:

**A. Platform role:** the `users.role` column, `ROLES = ("user", "admin", "support_manager")`.

| Role | Can reach |
|---|---|
| `user` | Everything a signed-in person can use: New Chat, Document Chat, case memory, checklist, templates form, bank compare, RM list, voice (when switched on for them), billing, usage and team, own API keys, Help & Support, language and theme. |
| `support_manager` | Everything `user` can, plus the Support desk (`support_staff`, 21 routes). |
| `admin` | Everything, plus the Admin console (`admin_user`, 222 routes; `require_admin`, 6 routes, which also accept `ADMIN_API_KEY`). |

**B. Team role:** `org_members.role` in `app/services/teams.py`, with values `owner`, `admin` and `member`. One subscription per organisation. The owner pays, and admins add or remove members. Every account is an organisation of one until it joins a team.

**Every non-staff account is already treated as a "partner".** The sign-in page says *"Indicative lender matching for 9paisa channel partners."* Support, answer monitoring (the "partner notice"), feedback and BYOK all call these accounts partners. In practice, the `user` role is today's Partner.

## 3. Routes and their guards (368 routes in `app/api`)

| Guard | Routes | Notes |
|---|---|---|
| `admin_user` | 222 | Admin console |
| `require_admin` | 6 | Admin user or `ADMIN_API_KEY` |
| `support_staff` | 21 | `/api/admin/support/*` |
| `current_user` | 91 | All signed-in features (listed below) |
| `voice_user` / `voice_v2_user` | 9 | Signed in, plus voice switched on for that account |
| `optional_user` | 9 | Anonymous callers allowed (see gaps) |
| None | 10 | Auth endpoints, health, PIN lookup, payment webhook, `/api/case/*` (protected by an access token) |

Signed-in routes by feature. These are the ones a User/Partner split would gate:

| Feature | Routes |
|---|---|
| Account | `/api/auth/me`, `/api/auth/password`, `/api/language` |
| New Chat | `/api/conversations*` (incl. cases, to-sheet, checklist), `/api/chat/stream`, `/api/conversations/{cid}/edit`, `/api/checklist`, `/api/bankers/more`, `/api/feedback`, `/api/attachments*` |
| New Chat (anonymous allowed) | `/api/questionnaire/next`, `/answer`, `/form`, `/form/save`, `/api/intake`, `/api/recommend`, `/api/recommend/stream`, `/api/chat`, `/api/kb/ask` |
| Document Chat | `/api/doc-chat/*` (21 routes) |
| Case documents | `/api/case-documents*` (4) |
| Billing / team | `/api/usage/*`, `/api/team*`, `/api/invoices*`, `/api/plans`, `/api/subscription/*` (20) |
| Own API keys | `/api/byok*` (6) |
| Help & Support | `/api/support/*` (13) |
| Voice | `/api/voice/*` (9) |
| Ads, answer monitoring | `/api/ads/*` (4), `/api/monitoring/notice*` (2) |

The full list, with each route's guard, is in the scratch file `routes.tsv`. I can add it here if you want it.

### Gaps and findings

1. **Nothing is guarded by account type yet.** There is no such concept. Every signed-in person can reach every non-admin feature.
2. **Nine AI routes accept anonymous callers** (`optional_user`). They are only limited by `usage._reserve_anonymous`: when `anonymous_daily_tokens` is 0 they return 401 "Log in to use AI features"; otherwise there is a shared daily budget. The frontend never calls them without a login, but the API allows it. **Decide whether to close this (D8).**
3. `/api/case/save` and `/api/case/{id}`: no login, but each case needs its own random token. This is acceptable as built.
4. **CSRF:** there is no token. The cookie is SameSite=Lax and nearly all state-changing routes take JSON bodies. Cross-site risk is low; an Origin-header check would close what remains (Stage 3).
5. **Login rate limit:** `auth_rate_limited` (per IP) covers login, register and Google. OK.
6. **Session fixation:** not possible. The server issues a new token at every login. However, old sessions are not ended when a role or account type changes. This is harmless, because the role is re-read on every request.
7. **Security headers:** HSTS and `X-Frame-Options: DENY` are set in `deploy/Caddyfile`. There is no Content-Security-Policy (CSP), except on support downloads.

## 4. Screens and menus today (React, `frontend/src`)

| Item | Who sees it | Controlled by |
|---|---|---|
| New chat, chat list, search, archived, voice-only filter | everyone | — |
| Document Chat + its sessions | everyone when it is switched on | `docsOn` (server config) |
| Help & Support | everyone | — |
| Support desk | `support_manager` | `user.role` in `Sidebar.jsx:231` |
| Admin console (badge for unread support and feedback) | `admin` | `Sidebar.jsx:238`, `App.jsx:311` |
| User menu: Usage & billing | everyone when billing is on | `billingOn` |
| User menu: AI provider keys | everyone when BYOK is on | `ownKeys` |
| User menu: change password, install app, language, theme, log out | everyone | — |
| Admin > Users: role dropdown | admin | `AdminConsole.jsx:317` (User / Support Manager / Admin) |

There is **no dashboard page** today. After login everyone lands in New Chat (`#/`). Menu items are decided in the frontend from `user.role` plus feature flags. No permission list comes from the server.

## 5. Risks

- **Existing accounts:** if they are not all set to Partner, current partners lose features on the day of release.
- **Two "admin"s:** the platform admin and the team admin are different roles. The new account type must not be confused with either one.
- **Teams:** if a User can never join a partner organisation (or the reverse), `teams.add_member` needs a type check.
- **Billing:** today plans, the Free plan and seats apply to everyone. A separate User plan touches `billing.py` and `usage.py`.
- **Menus:** they are hard-coded in `Sidebar.jsx` and `App.jsx`. Moving them to a list sent by the server is the cleanest way to keep the frontend and server in step.

## 6. My proposed design (for Stages 1-4, after your answers)

- New column `users.account_type` with values `'partner'` or `'user'`, kept separate from `role`. The migration sets every existing row to `'partner'`.
- One permission map in `app/core/permissions.py`, for example `{"doc_chat": {"partner"}, "new_chat": {"partner","user"}, ...}`. Staff (admin, support_manager) keep their current access whatever their type.
- `deps.require_feature("doc_chat")` built on `current_user`. `/api/auth/me` returns `account_type` and the `features` list, and the sidebar and dashboards are drawn from that list.
- A switch `ACCOUNT_TYPES=off`: when off, everyone is treated as a partner, which is today's behaviour.

## 7a. Decisions taken (2026-12-07)

| # | Decision |
|---|---|
| D1 | **User = borrower / customer.** Stored as `account_type='customer'` and shown as "User", so it never clashes with the staff `role='user'`. |
| D2 | All existing accounts become **Partner**: the migration default is `'partner'`. |
| D3 | The type is **chosen at sign-up**. Admins can change it in Admin > Users. Existing Google accounts keep their type. |
| D4 | One type per account. |
| D5 | Login methods unchanged (Google + email/password, as today). |
| D6 | **User gets:** New Chat for their own loan (no RM names or contacts, bank compare, checklist or templates form), Document Chat, case document upload, and voice (when on). **Partner keeps** everything. |
| D6b | User menu: **no** Usage & billing and **no** AI provider keys. Help & Support, language, theme and log out stay. Teams and seats are partner-only. |
| D7 | Same plans. Users run on the Free plan limits. |
| D8 | The 9 anonymous AI routes will **require login**. |

## 8. What was built

**Stage 1 (data):**
- `users.account_type` column, with values `partner` and `customer`. Existing rows become `partner`, and the migration is safe to run more than once on SQLite and Postgres.
- `register`, `google_login` and `update_user` take a `kind` argument.
- `ACCOUNT_TYPES` setting, off by default.

**Stage 2 (server permissions):**
- `app/core/permissions.py` holds the feature map.
- `deps.require_feature` and `deps.feature_caller` are the guards. `feature_caller` requires login on the old anonymous AI routes when the switch is on.
- Partner-only routes: billing, plans, invoices and usage history; teams; own API keys; checklist; "Show more bankers"; the templates form. `/api/usage/current` stays open to everyone for the quota meter.
- In a borrower's answers:
  - `bankers.find` returns a hidden match ("Bank RM names and contact numbers are shared by your 9paisa partner…").
  - Bank compare is off.
  - Retrieval drops Payout / Codes / Contacts / Company list documents.
  - The table lookup is not used.
- A borrower's account can't join a partner team.
- `/api/auth/me` returns `account_types` and `features`, and `/api/auth/config` returns `account_types`.
- Admins can change the type through `PATCH /api/admin/users/{id}` (`account_type`), and the change is logged.

**Stage 3 (hardening):**
- `app/core/csrf.py`: state-changing `/api` requests whose `Origin` names another site get 403. Requests without an `Origin` (mobile app, scripts) pass, the payment webhook is exempt, and localhost is allowed outside production (Vite proxy).
- `TRUSTED_ORIGINS` lists any extra allowed origins.
- Already fine, so not changed: cookie flags, session expiry and logout, login rate limit, no session fixation, role/type re-read on every request.
- Not done: a Content-Security-Policy header. Google sign-in, the PWA files and inline styles make it risky; I suggest a report-only policy first.

## 7. Decisions needed before Stage 1 (answered above)

| # | Question | My suggestion |
|---|---|---|
| D1 | Who is a **User**? A borrower or customer checking their own loan, a single person (not a DSA), a bank RM, or something else? | Borrower / customer |
| D2 | Do all existing accounts become **Partner User**? | Yes |
| D3 | How is the type set for new accounts? A choice at sign-up, assigned by an admin, an invite from a partner, or a sign-up code? | A choice at sign-up; admins can change it |
| D4 | Can one person be both types? | No. One type per account, and an admin can switch it |
| D5 | Login method for each type: Google only, or also email + password (or OTP) for Users? | Keep what exists (Google + password); no OTP for now |
| D6 | Which features does each type get? See the proposal below. | — |
| D7 | Does each type have its own plans or allowances? | Same plans for now |
| D8 | Close anonymous access to the 9 AI routes (require login)? | Yes |

Proposal for D6:

| Feature | Partner User | User |
|---|---|---|
| New Chat (loan questions, case sheet, lender suggestions) | ✔ | ✔ (simpler answers?) |
| Bank compare / Bank Fit Score, RM names and contacts | ✔ | ✘ |
| Document Chat (bank statements, ITR, GST analysis) | ✔ | ✔ own documents only? |
| Case memory, checklist, templates form | ✔ | ✘ |
| Case documents upload | ✔ | ✔ |
| Voice assistant | ✔ (when switched on) | ✔ |
| Team and seats | ✔ | ✘ |
| Usage & billing, own API keys | ✔ | billing only? |
| Help & Support | ✔ | ✔ |
| Dashboard | Cases, Document Chat files, team, usage, quick actions | My loan enquiries, documents, support |
