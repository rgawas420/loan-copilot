# Leads: how the 9paisa team works a loan request

For admins and Support Managers who follow up loan requests in **Admin console › Leads**. The last section is for whoever runs the server.

## What a lead is

A lead is one person who asked 9paisa about a loan. It is created automatically when:

- a General User gets a case answer in **New Chat**;
- a General User runs **Find suitable banks**;
- someone sends the **"Talk to a loan expert"** enquiry form on the website.

One person has one open lead. If the same person comes back within 30 days with another case, matched by their account, mobile or email, the new case is added to the same lead. Channel Partners, bankers and staff never become leads.

Each lead has a reference such as **LD-0012**. Search for it, or for a name, mobile, email or city, in the search box.

## The one rule: call or message only people who asked

Call or message a person only after they ask to be contacted. They ask by tapping **"Yes, contact me"** on their answer or by sending the enquiry form. Until then:

- the lead shows a grey **Not asked** tag;
- the call, WhatsApp and message buttons are switched off, and the server refuses them as well.

You can still read the case and write internal notes.

When someone asks, the lead is marked **Hot**. The owner gets a phone alert. If the lead has no owner yet, the alert goes to the admins, and to Support Managers too when the switch is `on`. Hot leads are always at the top of the list.

## Working a lead, step by step

1. **Pick it up.** Open the lead from the **Hot** or **Open** view. If it is unassigned, set **Owner** to yourself. A Support Manager can take unassigned leads and hand their own back; only an admin can give a lead to someone else.
2. **Read the case** before you call. It shows the loan type, city, amount asked, income, employment, what the app worked out (eligible amount, suitable lenders) and what is missing. For an enquiry, it shows the topic and message.
3. **Call.** Use the call or WhatsApp button, then record it under **Log a call** with the outcome (Answered, No answer, Busy, Switched off, Wrong number) and a short note. An answered call moves a New lead to **Contacted**.
4. **Or send a message** under **Message customer**. It goes by email and WhatsApp, with a link to the person's "My loan requests" page (or their enquiry link). This also moves a New lead to Contacted.
5. **Set the next follow-up date** every time you finish with a lead. Leads with a follow-up today or overdue appear in the **Follow-up today** and **Overdue** views, and each owner gets a reminder on their phone at 9:00 every morning.
6. **Collect documents.** Tick each document as it arrives in **Documents**. The checklist matches the loan type and whether the person is salaried or self-employed.
7. **Log in with lenders.** Add each lender in the **Lender log** with the login date. Update the lender's status as it changes: Pending, Query raised, Sanctioned (with the amount), Rejected, Disbursed (with the amount), Withdrawn.
8. **Move the stage.** The stages are New, Contacted, Documents collected, Logged in, Sanctioned, Disbursed and Lost. The lead page suggests a stage from the documents and lender log, but you set it yourself. You can also drag a card on the **Board**.
9. **Close it.** Set **Disbursed** when the money is paid, or **Lost** with a reason (Not reachable, Not eligible, Went elsewhere, Not interested, Duplicate, Other). Closed leads leave the Open view but stay under **All**.

Use **Internal note** for anything the team should know. Notes are never shown to the customer.

## What the customer sees

General Users have a **My loan requests** page with:

- each request with a simple stage: Received, In touch with you, Collecting documents, With lenders, Sanctioned, Disbursed or Closed;
- each lender's simple status.

They never see the owner, notes, calls, the Hot tag or the lost reason. Keep the stage up to date, because the customer is looking at it.

## Enquiries

An enquiry from the website appears as a lead with source **Enquiry**. Reply to it in **Admin › Enquiries** as before. The lead page links there, and the enquiry's replies, notes and status show in the lead's history.

## Reports

Open **Leads › Reports** and choose a period: 30 days, 90 days, 1 year or all time. It counts the leads created in that period.

- **Leads, Disbursed %, First contact (median), Asked but not contacted yet.** The last of these should be close to zero; anything there is someone waiting for our call.
- **Funnel:** how many leads reached each stage. A lead that was sanctioned and later lost still counts as sanctioned.
- **Lost reasons, by source, by loan type, by city.**
- **Follow-ups due today and overdue**, per owner.
- **Lenders:** logins, sanctions and disbursals with amounts.

A Support Manager's report covers only their own and unassigned leads.

## Export to a spreadsheet (admins only)

**Export CSV** in the list downloads the leads in the current view, with the current filters, as a CSV file. The file holds names, mobiles and emails:

- keep it on a company device;
- don't forward it;
- delete it when you are done.

Every export is written into each exported lead's history with your name and the time.

## Switching it on (for whoever runs the server)

The switch is `LEADS_CRM` in the server's `.env`. Restart the app after changing it.

| Value | What happens |
|---|---|
| `off` | Nothing is recorded. The Leads tab and "My loan requests" are hidden. |
| `admins` | Leads are recorded. Only admins see Admin › Leads. |
| `on` | Support Managers see Leads too: their own and unassigned ones. |

Before switching on in production:

1. `CUSTOMER_CASE_ANSWERS` must be on. The General User answer card creates New Chat leads and holds the "Yes, contact me" button.
2. Start with `LEADS_CRM=admins` and check a week of real leads: one lead per case, no duplicates, consent recorded.
3. Then set `LEADS_CRM=on` so Support Managers can work leads.
4. For the morning reminders and Hot alerts to reach phones, each owner must allow notifications in the browser where they use the Admin console or Support desk.

Enquiries sent before the switch was turned on are added as leads once, the first time the app starts with the switch on.

Deleting a user's account deletes their leads, cases, lender log, documents and history.
