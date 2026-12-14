# Leads CRM plan

Written 2026-12-14. Status: plan only, nothing built. All decisions below use the recommended option, as the owner asked.

## 1. Goal

When a General User (customer account) asks about a loan case in New Chat, the request becomes a **lead**.
The 9paisa team then works the lead in one place, from first call to disbursal:
- who it is assigned to;
- the next follow-up and when it is due;
- each lender the case was logged in with, and the status there;
- every call, note and reply.

Channel Partners are not leads: they work their own clients (decision L3).

## 2. What already exists and is reused

| Piece | Where | Used for |
|---|---|---|
| Enquiries: statuses, follow-up date, notes, timeline, email + WhatsApp replies, private status link | app/services/enquiries.py, app/api/enquiries.py, EnquiriesAdmin.jsx | The lead record and follow-up tools are built on the same pattern. Enquiries move into Leads (L2). |
| Loan case memory, one case per chat | app/services/loan_cases.py | The lead's key: one lead per case, so a follow-up in the same chat updates the lead. |
| General User case answer and card | app/rag/decision_card.py (`general` card), bankers.find_for_case | The lead's summary: loan type, amount, city, income, employment, 3 lenders, eligibility, "clear first". |
| Customer contact numbers, "To apply, contact the 9paisa team" | support.contact_numbers(), DecisionCard TeamContact | Where the "Yes, contact me" button goes. |
| Web Push alerts, Support Manager role | notify.py, permissions.STAFF_ROLES | New-lead and due-follow-up alerts; team members who work leads. |
| Help & Support chat | app/services/support.py | A lead can open a conversation with the user. |

## 3. Decisions (all on the recommended option)

| # | Question | Decision |
|---|---|---|
| L1 | Consent | Every case question from a User creates a lead, but the team contacts the user only after consent. Consent is the **"Yes, contact me"** button on the card, with the same consent text as Enquiries (versioned, time-stamped). A lead without consent is listed as **Not asked** and its phone and WhatsApp buttons are disabled. |
| L2 | Loan Health enquiries | Moved into Leads, source "Enquiry". Admin > Enquiries becomes a filter of Admin > Leads; existing enquiries are copied over once, with their timeline. The public enquiry link keeps working. |
| L3 | Partner cases | Not leads. Partners already get RM contacts and do their own follow-up. |
| L4 | Assignment | Manual: an admin assigns each lead to an admin or Support Manager. Round-robin is a later setting, not in this plan. |
| L5 | Mobile number | A User who signed in with Google may have no mobile. "Yes, contact me" asks for the mobile when the account has none, and saves it to the lead only (not the account). |
| L6 | Duplicates | Matched on mobile, then email. A new case from the same person within 30 days is added to the open lead as another case, not a new lead. |
| L7 | Where leads come from | New Chat case answers (General User card), "Find suitable banks" results for Users, Loan Health enquiries. Each lead shows its source. |
| L8 | Switch | `LEADS_CRM` = off / admins / on, off by default. "admins" means only admins see Admin > Leads while leads are being captured. |
| L9 | What the user sees | A "My loan requests" page showing the stage of each request (stage names are simplified for the user). Internal notes, owner and lost reasons are never shown. |
| L10 | Privacy | Nothing logs a name, email, mobile or message (same rule as Enquiries). Deleting a User account deletes its leads. CSV export is admin-only and every export is recorded in the timeline. |

## 4. The lead

**Fields:**
- reference (LD-0001), created, updated, source (new_chat / find_banks / enquiry), user id;
- name, email, mobile (from the account, or given with "Yes, contact me");
- consent: version, time, or "not asked";
- case: loan type, amount asked, city, monthly income, employment, indicative maximum, amount status, the 3 lenders, "clear first", missing details, link to the chat;
- stage, owner, Hot flag, follow-up date, lost reason;
- lender log: one row per lender the case is logged in with: lender, login date, status (pending / query / sanctioned / rejected / disbursed), amount sanctioned, note.

**Stages:**
New → Contacted → Documents collected → Logged in → Sanctioned → Disbursed, or Lost (reason: not reachable, not eligible, went elsewhere, not interested, duplicate, other).

**Hot:** the user tapped "Yes, contact me". Hot leads sort first.

**Timeline events:** created, case added, consent given, stage changed, assigned, follow-up set, note, call logged, WhatsApp sent, email reply, lender login, lender status changed, exported.

## 5. Stages of work

Each stage is committed on its own, with tests, behind `LEADS_CRM`.

### Stage 1: lead capture
- New `app/services/leads.py`: tables `leads`, `lead_events`, `lead_lenders` (SQLite and Postgres, as Enquiries).
- After a General User case answer in New Chat, `create_or_update(user, case_id, card)` runs once the card is built. It never blocks or slows the answer; a failure is logged without personal data.
- "Find suitable banks" results for Users create a lead the same way.
- "Yes, contact me" on the card: `POST /api/leads/contact`, asks for the mobile when the account has none, records consent and marks the lead Hot.
- Tests: one lead per case, follow-up updates it, the 30-day duplicate rule, partners and staff create none, switch off creates none, nothing personal in the logs.

### Stage 2: Admin > Leads list and lead page
- List: search, filters (stage, source, loan type, city, owner, Hot, consent), counts per stage, "Due today" and "Overdue".
- Lead page: the case summary, stage, owner, follow-up date, notes, and the timeline.
- Phone and WhatsApp buttons (disabled without consent), email reply (reuses the Enquiries reply code and notify.py).
- Push alert to admins for each new Hot lead.

### Stage 3: lender log and documents
- Add lenders the case is logged in with (the 3 suggested ones are offered first), each with status and amount.
- Document checklist per loan type (from the existing loan-type document lists), ticked by the team.
- Stage changes suggested from the lender log (for example, any lender sanctioned → suggest "Sanctioned").

### Stage 4: board, assignment and reminders
- Kanban board by stage, drag to move.
- Assign to an admin or Support Manager. "My leads" filter. A Support Manager sees only leads assigned to them, plus unassigned ones.
- Daily push alert to each owner for follow-ups due today and overdue.

### Stage 5: enquiries into Leads, and the user's page
- One-time copy of enquiries into leads, with their timeline; new enquiries create leads directly.
- Admin > Enquiries becomes the "Enquiry" source filter in Leads.
- "My loan requests" page for Users, with simplified stages.

### Stage 6: reports and export
- Funnel from New to Disbursed and conversion rate.
- Leads by source, loan type and city.
- Time to first contact, and overdue follow-ups per owner.
- Lost reasons; sanctioned and disbursed amounts by lender.
- CSV export (admin only, recorded in the timeline).
- Guide `LEADS_CRM.md` for the team: how to work a lead, and how to switch the CRM on.

## 6. Release

1. Deploy with `LEADS_CRM=admins` once Stages 1 and 2 are done: leads start building up and only admins see them.
2. Check a week of real leads: one lead per case, no duplicates, consent recorded.
3. Switch on for Support Managers (`LEADS_CRM=on`) after Stage 4.

Needs before going live: CUSTOMER_CASE_ANSWERS (the General User card) must be on in production, since that card is what creates New Chat leads and holds the "Yes, contact me" button.

## 7. Not in this plan

- Round-robin or rule-based assignment (L4).
- Sending leads to lenders' systems or APIs.
- Automatic WhatsApp campaigns or bulk messages.
- Partner leads (L3).

## 8. Progress

### Stage 1: lead capture (committed 9e829da, 2026-12-14)
- `app/services/leads.py`: tables `leads`, `lead_cases`, `lead_events`. `lead_lenders` is left to Stage 3.
- New Chat: `chat._lead_for` records the case when a General User's card is built. One lead case per chat case (`new_chat:<conversation>:<case>`). A what-if never changes the case. The card gets `lead` (id, ref, consented, has_mobile).
- "Find suitable banks": `routes._with_lead` records a General User's result. The result gets `lead`, and the result filter keeps it.
- Same person (L6): an open lead active in the last 30 days, matched by account, then mobile, then email. A closed or older lead starts a new one.
- "Yes, contact me" (`LeadContact.jsx`, `POST /api/leads/{id}/contact`):
  - asks for the mobile only when neither the lead nor the account has one;
  - requires the consent tick, and records consent version 1 and the time;
  - marks the lead Hot.
- The first consent sends a Web Push alert to admins with the reference, loan type and city only. This was planned for Stage 2 and moved forward, because it is one call.
- `GET /api/leads/mine` returns the account's own leads (id and consent only).
- Deleting the account deletes its leads (`accounts.delete_user` → `leads.forget_user`).
- Switch `LEADS_CRM` = off / admins / on (off by default). Both admins and on record leads.
- Tests: tests/test_leads.py, 19 tests. Related files: 317 pass, with the 2 known failures that were there before.
- Browser check (faked stream) at 1366 and 390 px: Send stays disabled until the box is ticked, the thank-you shows the reference, no overflow, no page errors.

### Stage 2: Admin > Leads (committed 98e9358, 2026-12-14)
- Admin > Customers > Leads (`LeadsAdmin.jsx`), listed only while LEADS_CRM is not off.
- **List:**
  - view chips with counts: Open, Hot, Follow-up today, Overdue, Not asked to contact, All;
  - filters for stage, source and loan type;
  - search by LD-0001, name, mobile, email, city or loan type;
  - Hot leads first, then the most recently active.
- **Lead page:**
  - every case the app worked out: amount asked, eligible amount, "income not verified", income, employment, suggested lenders, "Clear first", what's missing;
  - stage (Lost asks for a reason), follow-up date and a Hot toggle;
  - a history of every change.
- **Contact only with consent (L1):**
  - Call, WhatsApp, Email, "Message customer" and "Log a call" open only after "Yes, contact me", and the server refuses them before;
  - internal notes and stage changes are always allowed.
- **Messages** go by email (template `lead_reply`) and WhatsApp (the Business API when set up, otherwise one click from the admin's own WhatsApp).
- **Automatic stage change:** an answered call or a sent message moves a New lead to Contacted.
- **Routes:** `/api/admin/leads` (list, get, patch, notes, calls, replies). Admins only; they answer 404 while LEADS_CRM is off.
- **Support Managers** get Leads with assignment in Stage 4. Until then, LEADS_CRM=on also shows Leads to admins only.
- **Tests:** tests/test_leads.py, now 26. Related files: 151 pass, with 1 failure that was there before.
- **Browser check** (faked data) at 1366 and 390 px:
  - the lists, lead page, call log and Lost reason work;
  - a lead without consent shows no call links and a note explaining why;
  - no overflow, no page errors.

### Stage 3: lender log and documents (committed e923cec, 2026-12-14)
- **Lender log** (table `lead_lenders`):
  - one row per lender: login date, status, sanctioned amount and a note;
  - statuses: Pending, Query raised, Sanctioned, Rejected, Disbursed, Withdrawn;
  - Sanctioned and Disbursed need an amount, and Disbursed keeps the sanctioned one;
  - the case's suggested lenders are offered as one-click buttons, and any other lender can be typed in;
  - each lender can be logged once per lead;
  - every change goes on the history, including the amount ("Tata Capital: Sanctioned ₹18.00 lakh").
- **Documents** (table `lead_documents`):
  - the standard checklist from Admin's document checklist, for the latest case's loan type and the profile read from its employment (Salaried, Self-Employed Business or Self-Employed Professional);
  - the team ticks each document received, with who ticked it;
  - ticks of items no longer on the checklist are kept under "Other".
- **Suggested stage:**
  - a disbursed lender suggests Disbursed, a sanctioned one Sanctioned, any lender logged in (not only withdrawn ones) Logged in, and every document received Documents collected;
  - it is offered only when it is further on than the current stage, never for Lost or Disbursed leads;
  - a "Move to …" button applies it, so the team decides.
- **Routes:** `POST/PATCH/DELETE /api/admin/leads/{id}/lenders[/{row}]` and `PUT /api/admin/leads/{id}/documents`, admins only.
- **Account deletion** also removes the lead's lender log and document ticks.
- **Tests:** tests/test_leads.py now has 31.
- **Browser check** (faked data) at 1366 and 390 px:
  - status, amount, add lender and document ticks send the right requests;
  - the suggestion and its Move button show;
  - no page overflow or errors. On phones the lender table scrolls sideways inside its box, like the other admin tables.

### Stage 4: board, owners and reminders (committed 37039b4, 2026-12-14)
- **Board** (List / Board switch): one column per stage, drag a card to move it.
  - Each card also has a stage picker, for phones.
  - Dropping a card on Lost opens the lead, since Lost needs a reason.
- **Owners:** a lead belongs to an admin or a Support Manager, or is unassigned.
  - An admin assigns anyone ("Assign to me" is one click).
  - A Support Manager can take an unassigned lead ("Take this lead") or hand their own back. They cannot give a lead to someone else.
  - Every change goes on the history, and the new owner gets a push alert.
- **Who sees leads:**
  - Admins, whenever LEADS_CRM is admins or on.
  - Support Managers only with LEADS_CRM=on, in a Leads tab on their Support desk, and then only their own and unassigned leads. Another person's lead answers "not found", so it doesn't reveal that the lead exists.
  - Counts and lists cover only what the viewer may see.
  - Owner filter: My leads, Unassigned, and (for admins) each team member.
- **Hot lead alert** goes to the lead's owner, or, for an unassigned lead, to the people who see Leads. With LEADS_CRM=admins that means admins only.
- **Daily reminder** at 9:00 India time: each owner gets one push alert with their follow-ups due today and overdue; unassigned ones go to the admins.
  - Table `lead_reminders` holds one row per day, so a restart or several server processes send it only once.
  - The check runs every 10 minutes in a background thread started with the app, never in tests.
- **Routes** use a new guard `lead_staff`. `PUT /api/admin/leads/{id}/owner` assigns.
- **tests/test_support_manager.py** now checks that every lead route carries `lead_staff`.
- **Tests:** tests/test_leads.py now has 36. The route-guard tests pass too.
- **Browser check** (faked data) at 1366 and 390 px: owner change, board drag and the stage picker send the right requests; no overflow, no page errors.

### Stage 5: enquiries into Leads, "My loan requests" (committed 81fa5b8, 2026-12-14)
- **Enquiries in Leads (L2):** every General User's or visitor's Loan Health enquiry is now also a case on that person's lead, with source "Enquiry".
  - This happens for new enquiries, and once at start-up for enquiries sent before the switch was on.
  - The enquiry form's consent counts, recorded as "on the enquiry form", and asking for help makes the lead Hot.
  - The 30-day same-person rule joins an enquiry and a New Chat case from the same mobile or email.
  - Channel Partners' enquiries and staff tests are not leads (L3).
- **Change from the plan, to avoid two copies:** the enquiry is linked, not copied.
  - Admin > Enquiries stays as it is, with replies, the private link and partner replies in Help & Support.
  - The lead page shows the enquiry (topic, message, a link to answer it) and reads its replies, notes and status changes into the lead's history live.
  - Nothing is duplicated, and nothing can fall out of step.
- **"My loan requests" (L9):** page `#/requests` for General Users. The sidebar link shows once they have a request.
  - Each request shows its reference, dates, a simple stage (Received, In touch with you, Collecting documents, With lenders, Sanctioned, Disbursed, Closed) and a progress bar.
  - It also shows the cases and each lender's simple status (Under review, Lender has a question, Sanctioned with amount, Not approved, Disbursed). Withdrawn lenders are not shown.
  - "Yes, contact me" is offered where consent wasn't given.
  - Never shown: owner, notes, calls, Hot, lost reason, email.
- **Messages from Leads** now carry a link: "My loan requests" for an account, or the enquiry's private link for a visitor.
- **Tests:** tests/test_leads.py now has 43. The enquiry and Support Manager test files pass too (77 in the run).
- **Browser check** of "My loan requests" (faked data) at 1366 and 390 px: no overflow, no page errors.

### Stage 6: reports and export (built 2026-12-14, not committed)
- **Reports** (`leads.report`, `GET /api/admin/leads/report?period=30|90|365|all`; Leads › Reports):
  - over the leads created in the period, scoped like the list (a Support Manager: own and unassigned);
  - the funnel counts the stages each lead *reached* (from its stage history), so a sanctioned-then-lost lead still counts as sanctioned;
  - conversion = reached Disbursed / all;
  - leads by source, loan type and city (top 12);
  - time to first contact: median hours from consent to the first call or message, how many within a day, and open consented leads not contacted yet;
  - follow-ups due today and overdue, per owner (open leads);
  - lost reasons;
  - per lender: logins, sanctions and disbursals with amounts.
- **CSV export** (`leads.export_csv`, `GET /api/admin/leads/export.csv`; Export CSV button): admins only (a Support Manager gets 403).
  - It exports the list's current view and filters, up to 5,000 leads.
  - Cells that a spreadsheet would run as formulas are prefixed with `'`.
  - Each exported lead gets an "exported" event with who and when.
- **Charts:** plain CSS bars with one hue (the Traffic purple, checked for light and dark). The number and share are written on each row.
- **Guide:** `LEADS_CRM.md` for the team: how to work a lead, reports, export, and the switch.
- **Tests:** tests/test_leads.py now has 46. Leads + enquiries + Support Manager + accounts: 80 passed.
- **Browser check** of Reports and the export (faked data) at 1366 and 390 px, light and dark: no overflow, no page errors.
