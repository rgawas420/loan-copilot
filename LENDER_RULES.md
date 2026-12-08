# Lender screening rules: guide and release plan

When a customer's details meet a configured condition, the matching lender options appear on the New Chat result,
each with a **Why this lender matched** section: the rules behind it, the conditions met (with the case's value) and
what is still to verify. Examples: CIBIL 750+ with a clean history shows the prime lists; CIBIL below 700 or any
adverse history opens the CIBIL Call module; a Personal Loan card balance transfer shows the PL card BT lenders; a
Home Loan overdraft shows the HL OD banks with each bank's product; an applicant outside 21–65 gets an age warning.

These are **screening and referral rules, never approvals.** Every result ends with "Indicative only. The lender
makes the final decision." Code decides every rule; no model is asked.

**Nothing here is in production yet.** The build plan is [LENDER_RULES_PROMPT.md](LENDER_RULES_PROMPT.md); the audit
with the owner's decisions is [LENDER_RULES_AUDIT.md](LENDER_RULES_AUDIT.md).

## 1. The switch

`LENDER_RULES` in `.env`:

| Value | What partners see | What admins see | What happens |
|---|---|---|---|
| `off` (default) | Exactly today's app | Exactly today's app | Nothing runs. The three extra intake questions are not asked. Admin › Lender rules is hidden |
| `shadow` | Exactly today's app | Admin › Lender rules | The intake asks the three extra questions. Every recommendation is screened and logged (Runs); nobody sees a result |
| `admin` | Exactly today's app | The screening block on New Chat results, with the lenders not shown and why | As shadow |
| `on` | The screening block, without the lenders not shown | As admin | As shadow. Screened lenders also join the Bank Fit universe (`BANK_COMPARE=on`) |

Customers (User accounts) never see screening. The permission is `lender_screening` (partners only).

**The three extra questions** (decision 2 of the audit), asked only while the switch is not `off`, in all four
languages: DPD older than 6 months (every loan type), PL in OD format (Personal Loan), Home Loan overdraft (Home
Loan). Adverse bureau remarks, the date of the last DPD and the 12-month history wait for the CIBIL report.

## 2. How a case is screened

1. The case's answers become facts (`app/rag/screening_eval.py` `facts`). A missing answer or "Do Not Know" is
   **unknown**. CIBIL −1 / 0 / NTC is "new to credit": its own band, never a low score.
2. Each **active** rule's conditions are checked, three-valued: a rule fires only when its conditions are true. An
   unknown is never a match and never hides a lender; the rule shows "needs answers" with the questions that decide it.
3. A fired rule names lender lists, a category, the CIBIL Call module, standard matching or a warning. When several
   rules fire, the lists are joined: each lender appears once and names every rule that brought it in.
   **Property (Home Loan, LAP)** is a filter, never a source: the property-type list (*9Paisa_Simple_Lender_List*,
   per lender and product) brings in no lender of its own. Each lender the other rules bring in is checked against
   it: "Property listed in the lender's screening data: confirm with the lender", or "Property eligibility
   confirmation required" when the type is unknown, not listed, or the lender has no property list for the product.
   Only a loaded program's own property rule hides a lender. (Decided 2026-12-08, after the shadow review showed the
   list adding about 9 lenders to every Home Loan case even with the CIBIL unknown.)
4. Each lender then goes through the lender's **own** checks wherever its program is loaded (`rules.py`, the
   checklist, company and PIN lists). A screening list never overrides them. Each lender gets one class:

| Class | When |
|---|---|
| Screening option | A loaded program passed every check, and nothing is left to verify |
| Verification required | A check is unknown, the lender's policy is not loaded, the list needs confirmation, or the property is not confirmed |
| Credit deviation confirmation required | The list says the lender takes the profile only as a deviation |
| Not shown (admins only) | Every loaded program of the lender failed a check, or the case is below the list's own floor / outside its profile. The reason is kept |

5. The run is logged (`sr_runs`): rule keys and outcomes, lender classes, and the names of failed checks. **Never the
   case's answers, names, PAN, Aadhaar or mobile.**

The case is screened again whenever the recommendation is made again, so a question edit or a case-memory rewind
gives a new screening from the edited case.

## 3. Admin › Content › Lender rules

Shown while the switch is `shadow`, `admin` or `on`. Admins only. Every change is in the Activity log.

- **Load the starter rules.** On first use the page offers the rules and lists from the 9paisa documents (14 rules,
  28 lender lists and the property-type list): **Add them as drafts**. They arrive once; your later edits are never overwritten.
- **Rules tab.** Each rule with its status (Active vN, Draft, "Draft waiting"), verification (Screening list, Policy
  verified, Needs confirmation) and date, source file, and when it last matched. Open one to edit it:
  - **When:** ALL / ANY groups of field / operator / value lines (fields such as CIBIL score, DPD in the credit history,
    Current overdue, Applicant's age, Home Loan overdraft wanted).
  - **Then:** category, lender lists to show, open the CIBIL Call module, standard matching, a warning for partners.
  - Loan types (none ticked = every loan type) and priority.
- **Lender lists tab.** Each named list with its rows (lender, product, CIBIL floor, loan types, profiles, deviation,
  condition, note, "availability needs confirmation"). On save, every name is read through the lender-name matcher:
  a name the app does not know, or the same lender twice, is flagged. Fix the spelling, or confirm it is a lender the
  app does not have yet (it still screens under the name as written, but never meets that lender's loaded policy).
- **Lifecycle.** Only a draft can be changed. **Approve** makes it the key's next active version (the one before is
  archived). **Archive** stops the active version. **Restore** brings an archived version back. **Copy as new draft**
  starts the next change. **Reject** drops a draft. Approve the lists before the rules that name them; a rule naming a
  list that does not exist cannot be approved.
- **Try a case.** Fill in a made-up case (no names), tick "Use the drafts" to check drafts before approving, and see
  every rule's result and the final lender list with classes, reasons and the lenders not shown. Nothing is saved or
  logged.
- **Runs.** Recent screenings: which rules fired, each lender's class, and why lenders were not shown. No case answers.

## 4. Rollout

1. **Deploy with `LENDER_RULES=off`.** Nothing changes for anyone. Run the full non-golden regression first.
2. **`shadow`.** Admin › Lender rules: add the starter drafts, check each list and rule against its source, approve
   them (lists first). Partners now answer the three extra questions; nobody sees screening. After some days, read
   **Runs**, and run the shadow review over saved cases:

   ```
   python scripts/lender_rules_shadow.py               # active rules (or drafts, or the seed file if none loaded)
   ```

   It writes `data/policy_review/lender_rules_shadow_<date>.md`: how often each rule fired or waited for an answer,
   lenders today against lenders screening shows per loan type, the classes, and why lenders were not shown. Counts
   only; read-only; no run is logged.
3. **`admin`.** Admins see the block on real New Chat results. Check a spread of cases per loan type, in English,
   Hindi and Marathi, on a phone and in dark mode.
4. **`on`.** Partners see it.

## 5. Rolling back

- **One rule or list wrong:** Admin › Lender rules › open it › **Archive**, or **Restore** the earlier version. It
  takes effect on the next recommendation; no deploy.
- **Everything:** set `LENDER_RULES=off` and restart. Screening stops, the extra questions stop, the admin page hides.
  Rules, lists and runs stay in the database for when it is switched back on. Answers already given to the extra
  questions are dropped from new recommendations.

## 6. Open points

- **The separate affordable LAP list** (decision 5) is not in `rules.pdf`. Until it is provided, LAP uses the
  affordable list from *9paisa_Affordable_Lenders*.
- **The CIBIL Call module and Tools › CIBIL Check (Rs 100)** are linked in the CIBIL Check stage (decision 7).
