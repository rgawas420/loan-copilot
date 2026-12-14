# Loan Health enquiries

The "Talk to a loan expert" form on the Loan Health pages (`/marketplace/loan-health`) and **Admin console → Customers → Enquiries**.
Code: `app/services/enquiries.py`, `app/api/enquiries.py`, `frontend/src/marketplace/EnquiryModal.jsx`,
`frontend/src/components/EnquiriesAdmin.jsx`.

## Two kinds of sender

| Sender | How we know | What the form asks | Where the reply goes |
|---|---|---|---|
| **General user**: a visitor, or a signed-in User account | everyone who is not a signed-in Channel Partner | name, email, mobile, topic, problem, consent | **email** + **WhatsApp**, and always on the private link (`/marketplace/loan-health?enquiry=<token>`) |
| **Channel Partner** | signed in as a Channel Partner (approved or under review). Never from the email or mobile typed in. | client's name, loan amount, topic, the case, consent | the partner's **Help & Support** inbox: the first reply opens a conversation, later replies add to it |

Staff (admins, Support Managers) who try the form count as general users.

## Sending the reply to a general user

- **Email** works once email sending is set up (`NOTIFY_EMAIL_PROVIDER=smtp` and the `SMTP_*` settings).
  Until then the reply is saved on the private link and the admin screen says the email was not sent.
- **WhatsApp** has two modes (`NOTIFY_WHATSAPP_PROVIDER`):
  - `link` (default, no setup): after you save the reply, **Send this reply on WhatsApp** opens your own WhatsApp
    (web or phone) with the reply already typed in. You press Send.
  - `meta`: sent automatically through the WhatsApp Business Cloud API.

### Switching on automatic WhatsApp (`meta`)

1. In Meta Business Manager, set up WhatsApp Business with a phone number and a business verification.
2. Create a **Utility** message template named `enquiry_reply` (language English) with this body, then wait for approval:

   ```
   Hello {{1}}, the 9paisa team has replied to your enquiry {{2}}: {{3}} See all replies: {{4}} Thank you, team 9paisa.
   ```

   {{1}} name, {{2}} reference (EQ-0001), {{3}} the reply (new lines become spaces; up to 900 characters),
   {{4}} the private link. Meta does not approve a template that starts or ends with a variable, so keep the fixed
   words around them.
3. Set in the server's `.env`, then restart the app:

   ```
   NOTIFY_WHATSAPP_PROVIDER=meta
   WHATSAPP_TOKEN=<a permanent access token>
   WHATSAPP_PHONE_NUMBER_ID=<the number's id from WhatsApp Manager>
   WHATSAPP_REPLY_TEMPLATE=enquiry_reply
   WHATSAPP_TEMPLATE_LANGUAGE=en
   PUBLIC_BASE_URL=https://9paisa.com
   ```

Meta charges per conversation started by the business. If Meta refuses a message (for example, the template is not
approved yet), the reply is still saved and the admin screen shows why WhatsApp failed; the one-click WhatsApp button
in the enquiry still works.

## Privacy

The form records consent (text version `CONSENT_VERSION`). Internal notes are never shown to the sender. Logs never
hold a name, email, mobile or message.
