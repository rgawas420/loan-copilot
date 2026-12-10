# Banking Partners

A third account type, next to Individual User (customer) and Channel Partner: a bank or NBFC employee registers,
verifies their mobile and email, sends their products and latest policy, and waits for an admin. Once approved, they
use a small portal to keep their policy and profile up to date. Plan: `BANKING_PARTNER_PROMPT.md`. Audit and the 14
decisions: `BANKING_PARTNER_AUDIT.md` (all taken as recommended on 2026-12-10).

## What it does

| Who | What they get |
|---|---|
| Applicant (not yet approved) | The 7-screen registration and, after submitting, only their application's status. No New Chat, Document Chat, Tools or anything else. |
| Approved Banking Partner | Home = the portal: policy in force, "Send a newer policy", history of what they sent, profile (name, work email, mobile change with a code), Help & Support, and the Tools calculators and Knowledge Series when Tools is on. Never New Chat, Document Chat, payout grids, codes, RM contacts, lender lists or billing. |
| Admin | Admin console > Customers > Banking Partners: the queue, each application (duplicates and work-email hint), the policy file, Approve / Ask for changes / Reject, "Add the policy to the Knowledge Base", and the Policy updates list. |
| Support Manager | The same list on the Support desk ("Banking Partners" tab), view only: contacts masked, no files, no decisions. |

A banker account is always a banker, even with `ACCOUNT_TYPES=off`: it never falls back to partner features.

### The registration (screens 1 to 7)

1. Sign-up type picker: Individual User / Channel Partner / Banking Partner.
2. Personal and login details: full name, mobile, personal email (the sign-in), optional official work email, and a
   password (or Google, where the Google email needs no code).
3. Contact verification: a 6-digit code by SMS and by email. Codes last 10 minutes, allow 5 tries, and are limited to
   3 sends per contact and 20 per IP address each hour. Only a hash of each code is stored.
4. Bank and professional details: lender (106 from the lender list, or Other), designation, loan category, branch PIN
   (fills city, district and state), branch.
5. Products and policy: products (the design's nine plus the app's loan types), the policy file (PDF, Excel or Word,
   up to 10 MB) and key benefits.
6. Review, with Edit for each section and an authorisation tick (starts unticked).
7. Status: Under review / Changes requested (with the admin's message and Edit) / Approved / Rejected (with the reason).

The draft lives on the server; a reload continues where it stopped.

### What reaches answers

Nothing a banker sends is used in answers by itself. The first policy, and every newer policy, reaches the Knowledge
Base only when an admin:

1. approves the application (or the policy update), and then
2. clicks "Add the policy to the Knowledge Base" (or "Add to the Knowledge Base" on the update).

That runs the normal admin upload in the admin's name, into `Banking Partner Policies/<lender>` by default (the
admin can change the folder). The document then waits in Knowledge base > Pending like any other upload.

A newer policy that is still waiting is replaced if the banker sends another one; the earlier file is deleted.

### Messages

Every message comes from a fixed template in `app/services/notify.py`. No message carries model output; nothing
logs a code, a message body or a full contact.

| Event | SMS | Email |
|---|---|---|
| Verification code | yes | yes |
| Application approved / changes asked / rejected | yes (fixed text) | yes, with the admin's message or reason |
| Policy update approved / rejected | no | yes, with the reason |

Admins get a Web Push alert for each new application and each policy update.

## The switches

| Setting | Values | Meaning |
|---|---|---|
| `ACCOUNT_TYPES` | off / on | Must be `on` for the registration and the portal. |
| `BANKING_PARTNER` | off / admin / on | `off`: nobody sees it and every banker route answers 404. `admin`: the review works and signed-in admins can try the registration at `#/banker-apply`; the sign-up does not offer it. `on`: the sign-up offers Banking Partner to everyone. |
| `BANKER_RETENTION_DAYS` | 90 | A rejected application's personal details, file and account are deleted this long after the decision; unsubmitted drafts too. The decision record stays. |
| `PUBLIC_BASE_URL` | e.g. `https://9paisa.com` | The sign-in link in the emails. Without it, emails go out without a link. |
| `NOTIFY_SMS_PROVIDER` | mock | No SMS gateway is wired yet (see below). |
| `NOTIFY_EMAIL_PROVIDER` | mock / smtp | Email via any SMTP service. |
| `SMS_SENDER_ID`, `SMS_DLT_ENTITY_ID`, `SMS_OTP_TEMPLATE_ID`, `SMS_API_KEY` | | For the SMS gateway once chosen. |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_SECURITY`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM` | | Email sending. |

`mock` keeps messages in memory and, in development only, shows the code on the screen. It is refused in
production: with `APP_ENV=production` and a mock provider, sending a code fails with "SMS sending is not set up
yet." (or "Email sending is not set up yet.").

## Setting up the providers

### SMS (needed before `BANKING_PARTNER=on`)

Indian SMS needs DLT registration (TRAI rules):

1. Register 9paisa as a principal entity on a DLT portal (Jio, Vodafone Idea, Airtel or BSNL). Note the entity id.
2. Register a 6-letter sender header (for example `NINEPS`).
3. Register each template, word for word as in `notify.py` (`TEMPLATES[...]["sms"]`), with `{#var#}` in place of
   each value: the verification code, and the approved / changes / rejected texts. Changing a template's text means
   approving it again (bump its `version`).
4. Choose a gateway (for example MSG91) and add its sender in `notify.py` (the `SMS_*` settings are ready).

Decision 3: there is no "email only" fallback. Without SMS, keep `BANKING_PARTNER=admin`.

### Email

Any SMTP service (Amazon SES, ZeptoMail or the domain's mail host). The sending domain needs SPF and DKIM records,
and preferably DMARC, or the codes land in spam. Set `NOTIFY_EMAIL_PROVIDER=smtp` and the `SMTP_*` settings.
`SMTP_FROM` looks like `9paisa <no-reply@9paisa.com>`.

## Reviewing an application (admins)

1. Admin console > Customers > Banking Partners. The list shows how many days each one has waited (red from 3 days).
2. Open it. Check:
   - **Check before deciding**: the same mobile, email or name on another application or account.
   - **Work email domain**: whether the work email's domain is one of the lender's known official domains. It is a
     hint only, never an approval by itself.
   - The policy file (opening it is logged).
3. Approve, Ask for changes (the applicant sees your message) or Reject (the applicant sees your reason). The applicant
   is told by email and SMS. An approval can later be withdrawn (Reject).
4. After approving, if the policy should be used in answers: check the folder and click "Add the policy to the
   Knowledge Base", then finish it in Knowledge base > Pending.
5. Policy updates (lower on the same page): approve (it becomes the banker's policy in force) or reject with a reason,
   then optionally add it to the Knowledge Base the same way.

## Release steps

Nothing here is deployed yet. On the server, in order:

1. Deploy the code. New tables are created at start-up (`ba_applications`, `ba_events`, `ba_policy_updates`,
   `vc_codes`); `scripts/migrate_to_postgres.py` knows them.
2. Set `PUBLIC_BASE_URL`, `NOTIFY_EMAIL_PROVIDER=smtp` and the `SMTP_*` settings; send a test code to yourself with
   `BANKING_PARTNER=admin` from `#/banker-apply`.
3. Keep `BANKING_PARTNER=admin` until the SMS gateway and DLT templates are live; check one full registration with
   real SMS on a real phone.
4. Then `BANKING_PARTNER=on` (with `ACCOUNT_TYPES=on`).

Turning it off again (`BANKING_PARTNER=off`) hides everything; stored applications stay.

## Known limits

- No SMS gateway is wired in yet: production cannot send SMS until one is chosen and DLT is done.
- The retention sweep runs at server start-up, not on a timer: on a server that is rarely restarted, deletion can
  run later than 90 days.
- Error messages from the server (for example "This mobile number is already registered.") are in English; the
  screens' labels are in Hindi and Marathi (draft translations, to be reviewed with the rest of the catalogue).
- A banker cannot change their personal email (it is their sign-in); an admin has to help.
- Leads (anonymised enquiries that fit a banker's products) and showing bankers as RM contacts are not built
  (decision 4: later, they need consent rules).

## Tests

- `tests/test_banker_accounts.py`, `test_banker_verification.py`, `test_banker_registration.py`,
  `test_banker_review.py`, `test_banker_portal.py`: permissions, codes, the wizard, the admin review and the portal.
- `tests/e2e/test_e2e_banking_partner.py`: all 7 screens in the browser with the mock sender, admin approval, the
  portal and a policy update; the changes-requested and rejected paths; the same at 390 px with no sideways scroll.
