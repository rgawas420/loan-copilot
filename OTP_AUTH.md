# OTP sign-up and sign-in

One-time codes (OTP) to the email and the mobile:
- **Sign-up** first proves the email and the mobile, then asks the details.
- **Sign-in** can use a code instead of the password.

Password and Google sign-in stay as they are. Everything is behind the `OTP_AUTH` switch, which is off by default.

## What people see (switch on)

**Sign-up** has two steps:
1. **Verify email & mobile number.**
   - For each one: type it, tap **Get OTP**, type the 6-digit code, tap **Verify**. It then shows **Verified**, and **Change** starts that one again.
   - **Continue** opens only when both are verified.
   - The account type (General User / Channel Partner) is chosen above the steps, as before.
2. **Enter details.** The verified email and mobile are shown, with **Change**. Then the name, the password and, for a Channel Partner applicant, the PIN, firm and referrer.

**Sign-in:** **Log in with a one-time code instead**, under the password form. Choose Mobile or Email, then Get OTP, type the code, and tap **Log in**.

**A new Google account:** Google has proved the email, so the details step only verifies the mobile by code.

## The rules

| | |
|---|---|
| Code | 6 digits, valid 10 minutes, used once. A new code replaces the earlier one. |
| Wrong codes | 5 tries, then a new code is needed. The screen counts the tries left down. |
| Sends | 3 an hour per email or mobile, and 20 an hour per network. "Resend" waits 30 seconds. |
| Sign-up codes | Only for an email or mobile with no account yet (otherwise: "Log in instead"). |
| Sign-in codes | Only for an active account's email or mobile. A deactivated account is told to contact the team. |
| Proof | Verifying a sign-up code gives the screen a proof for that very email or mobile. It is valid 30 minutes, used once, and a code for one number cannot prove another. |
| Storage | Codes and proofs are stored only as hashes, with no contact in clear. Nothing logs a code or a full number. |
| Verified flags | `users.email_verified` / `mobile_verified` record when each was last proved (an OTP sign-in sets them too). Admins see "verified by code" or "checked by Google" in the Channel Partner review. |

Sign-up and sign-in codes are separate: a sign-in code never proves a sign-up, and the other way round.

## Settings

| Setting | Default | Meaning |
|---|---|---|
| `OTP_AUTH` | `off` | `on`: the flow above. `off`: the screens and API work exactly as before, and `/api/auth/otp/*` answers 404. |
| `NOTIFY_SMS_PROVIDER` | `mock` | `msg91` for real SMS. `mock` is refused in production. |
| `SMS_API_KEY` | | MSG91 auth key (secret: only in `.env`) |
| `SMS_OTP_TEMPLATE_ID` | | The MSG91 flow (template) id of the OTP SMS |
| `SMS_OTP_VAR` | `otp` | The variable name of the code in that MSG91 template |
| `NOTIFY_EMAIL_PROVIDER` + `SMTP_*` | `mock` | Email codes go by SMTP (see `notify.py`) |

## Setting up MSG91 (once)

1. **Create the MSG91 account** for 9paisa, and complete **DLT registration** (principal entity id, a 6-letter sender id / header). MSG91 guides this step.
2. **Register the OTP template with DLT**, word for word as the app's text in `app/services/notify.py` (`TEMPLATES["verify_code"]["sms"]`):
   `{code} is your 9paisa verification code. It is valid for {minutes} minutes. Do not share it with anyone. - 9paisa`
   In MSG91 the values become variables. Name the code `otp` (or set `SMS_OTP_VAR`) and the minutes `minutes`.
3. **Create the flow** in MSG91 with that DLT template and sender id. Copy its id into `SMS_OTP_TEMPLATE_ID`, and the auth key into `SMS_API_KEY`.
4. Set `NOTIFY_SMS_PROVIDER=msg91` and restart. On the server, `notify.ready()` then reports `"sms": true` once the key and the flow id are set.

Only the verification-code SMS is registered. Other SMS (the Banking Partner notices) are refused under MSG91, and their emails still go.

## Rollout

1. **Deploy with `OTP_AUTH=off`.** The migration adds `users.email_verified` and `users.mobile_verified` and the `otp_proofs` table. Nothing changes on screen.
2. **Prove both channels send in production:**
   - Email: SMTP set (`SMTP_HOST`, `SMTP_FROM`, SPF/DKIM on the domain).
   - SMS: MSG91 set as above. Send yourself a code with the switch still off, using the Banking Partner mobile check, or a one-off call to `notify.send_sms` on the server.
3. **Set `OTP_AUTH=on` and restart.** With a throwaway email and mobile:
   - sign up (both codes, then the details);
   - log out, then log in with a code to the mobile, and again to the email;
   - check that a wrong code counts down, and that a second sign-up with the same mobile says "Log in instead".
4. **Rollback:** set `OTP_AUTH=off` and restart. Sign-up goes back to the form without codes, and nothing needs to change in the data.

## Known limits

- **The mobile app** (`mobile/`, RegisterScreen / LoginScreen / OtpField) has the same two steps and OTP sign-in. Older app versions that send no proofs are refused at sign-up with "Update it to the latest version", so publish the new app build before switching on.
- There is no "forgot password" by OTP yet; OTP sign-in covers a forgotten password.
- Codes go only to Indian mobiles (+91), like the mobile field itself.

## Tests

| Area | Tests |
|---|---|
| Service, API, MSG91 stand-in | `tests/test_otp_auth.py` |
| Mobile app | `mobile/__tests__/contacts.test.ts`, `errors.test.ts` (contacts, codes, OTP error messages) |
| E2E (own server, switch on, development sender) | `tests/e2e/test_e2e_otp.py`: two-step sign-up at 1280 and 390 px with a wrong code, and OTP sign-in |

## Code map

| Where | What |
|---|---|
| `app/services/otp_auth.py` | Send, verify (proofs), check and use proofs, OTP sign-in, sweep |
| `app/api/otp.py` | `/api/auth/otp/send`, `/verify`, `/login` |
| `app/api/accounts.py` | `/auth/register` and `/auth/google` require the proofs when the switch is on; `/auth/config` `otp_auth` |
| `app/services/verification.py` | The codes and their limits (shared with the Banking Partner checks) |
| `app/services/notify.py` | `msg91` SMS provider (Flow API) |
| `frontend/src/components/OtpField.jsx`, `AuthScreen.jsx` | The Get OTP / code / Verified field, the two steps, OTP sign-in |
