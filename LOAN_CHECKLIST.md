# 21-point loan checklist: guide and release plan

The checklist checks a loan case against the 21 standard lender checkpoints (customer profile, age, loan type, PIN
code, ownership proof, CIBIL, FOIR, assessment method, facility type, rate, tenure, insurance, employment, salary mode,
business history, constitution, professional qualification, property type, LTV, employer category, balance transfer).
Code works out every result. No model is asked, and the same case always gives the same results.

**Nothing here is in production yet.** The build plan is [LOAN_CHECKLIST_PROMPT.md](LOAN_CHECKLIST_PROMPT.md) and the
question inventory with the owner's decisions is [LOAN_CHECKLIST_AUDIT.md](LOAN_CHECKLIST_AUDIT.md).

## 1. The switch

`LOAN_CHECKLIST` in `.env`:

| Value | What partners see | What happens |
|---|---|---|
| `off` (default) | Exactly today's app | Nothing is computed |
| `shadow` | Exactly today's app | Each recommendation also works out the checklist and logs counts only (no customer details): how many programs, how many disagree with the rules engine, how many would change status |
| `on` | The new question flow, the Checklist tab, the start-screen card, the result's link line | The new lender rules are checked |

The answer checks added on 2026-11-23 (impossible salary-credit months, property values in rupees instead of lakh, a
digit typed as a name) apply whatever the switch says.

## 2. What partners get (`on`)

- **One question flow for every loan type**, in checkpoint order, with a heading such as "6 of 21 · CIBIL criteria".
  Seven number questions take "Do Not Know". That counts as answered, never as a pass, and the lender rule it touches
  stays open.
- **The Checklist tab** beside the chat, opened from the "Checklist" button in the header (with a met / applicable
  count), the chat options menu on a phone, the "Loan checklist" card on the start screen, or the link under a
  recommendation. It shows:
  - each lender's 21 results (Met, Needs credit approval, Not met, Detail needed, Lender rule not loaded);
  - Compare lenders;
  - "Details to ask", once the questions are done. Each item is a button that puts the question in the chat box.
- **The recommendation** is unchanged apart from one link line, "Open the checklist (14 of 18 met, 2 details
  needed)". The top lender's open details are also listed under Missing information.
- **"What is still pending?"** (also "kya baaki hai") about the chat's case is answered from the checklist, without a
  model call.
- A checkpoint with no loaded rule is never shown as met or failed.

## 3. For the data team: filling the gaps

**Where to look:** Admin › Data quality › **Checklist coverage**. One line per lender program, one column per
checkpoint: ✓ rule loaded, – no rule (partners see "Lender rule not loaded"), blank when the checkpoint does not apply
to the loan type. Filter by lender, loan type, a missing checkpoint, or how old the source is. **Download CSV** gives
the filtered matrix. The same file comes from `GET /api/admin/rag/checklist-coverage?format=csv`.

**What to load:** policy facts, through the existing import and approval:

1. Admin › Data quality › Policy facts. Open "21-point loan checklist facts: how to write each value" and download
   the **CSV template**. It has one example row per fact kind for a made-up lender.
2. Fill one row per lender, product and fact. Write each value as the table says (for example `overdue_6m` = `1`,
   `valuation_basis` = `Lower of the two`, `salary_credits` = `3`). Set `customer_category` to `Salaried`,
   `Self-Employed Business` or `Self-Employed Professional` for a rule that applies to one profile only.
3. **Import CSV.** Every row arrives as pending. Nothing is used until approved.
4. **Who approves:** an admin, after checking each value against its source document. On approval the facts are read
   into lender rules (`app/services/fact_programs.py`). A value the reader cannot read with certainty is refused and
   listed under Lender rules › approved fact notes, never guessed.
5. Check Checklist coverage again. The cell turns ✓.

**What the local data lacks today** (5 programs: 3 home loan, 2 LAP. Production may have more programs built from
approved facts, so read the coverage screen there before planning):

| Covered by every program | Covered by some | Covered by none |
|---|---|---|
| 3 Loan type, 6 CIBIL | 1 Profile (4 of 5), 2 Age (2), 7 FOIR (2), 10 Rate (2), 11 Tenure (3), 19 LTV (3) | 4 PIN code, 5 Ownership proof, 8 Assessment method, 9 Facility type, 12 Insurance, 13 Employment history, 14 Salary mode, 15 Business history, 16 Constitution, 17 Professional qualification, 18 Property type |

Checkpoints 20 and 21 apply to personal loans only, and no personal-loan program is loaded locally.

Fields that only qualify another rule (proof documents per salary mode, accepted ownership documents, a CIBIL
deviation floor, which address a PIN rule applies to, the LTV valuation basis) do not count as a rule on their own.

## 4. With the AI Intelligence engine (`AI_ENGINE=on`)

- **Bands:** a lender with a checkpoint still open in the checklist (a detail to ask on a rule it has, or a deviation)
  is Conditional, never Eligible. The open checkpoints are its reasons.
- **Answer checks:** a sentence or table row that names one lender and one checkpoint and calls it met (or failed)
  must match the checklist. If it doesn't, it goes through the usual one rewrite, and the line is removed if it still
  fails.
- **Response instructions:** a rule for the question type "loan checklist" can set the reply's order (the detail most
  lenders need first, or by checkpoint number) and detail (full, or the questions only). It never changes which items
  are open.

## 5. Release plan

Each step needs the owner's go-ahead. Golden tests run only with the owner's OK: they call the live model and cost
money.

**Before the first deploy**

| # | Step | Why |
|---|---|---|
| 1 | Merge the checklist commits on `byok` with the rest of the branch that is going out | Deploys use `git archive`; uncommitted work does not ship |
| 2 | Full non-golden test run, plus `pytest tests/e2e` | Last full run: 2,942 passed (2026-11-23, before stages 5-7) |
| 3 | Owner's choice: run the golden suite with `LOAN_CHECKLIST=off`, then `shadow` | Proves the old flow's outcomes did not move. Costs money |
| 4 | Read Checklist coverage on a copy of the production data | Decides whether `on` is useful yet (see section 3) |

**Step 1: deploy with `LOAN_CHECKLIST=off`.** Partners see no change. Back up first (`deploy/backup.sh`). Add
`LOAN_CHECKLIST=off` to the server `.env` so the setting is explicit. Check `/api/health` (`"loan_checklist": false`)
on every domain, 0 restarts, and Admin › Data quality › Checklist coverage opens.

**Step 2: `LOAN_CHECKLIST=shadow` for about a week.** Partners still see no change. Read the log lines
`Loan checklist (shadow): ...` each day. "disagree with the rules engine" should be 0. "would change status" is how many
recommendations the new rules would move. Each one is a case to look at before `on`.

**Step 3: load data.** Fill the gaps that matter most (section 3), for the lenders partners use most. Approve them.

**Step 4: `LOAN_CHECKLIST=on`.** Watch for a week:

- answer-quality reports about the new questions;
- the time a case takes to complete (the flow asks a few more questions);
- support messages that mention "Do Not Know" or "rule not loaded".

**Step 5:** remove the old question sets (questionnaire, car and CE intakes) only after the owner has used the new flow
on screen and agreed. The car intake stays (audit decision 1).

**Rollback**

| Problem | What to do | Time |
|---|---|---|
| The flow or tab misbehaves | `LOAN_CHECKLIST=off` in `.env`, restart | About a minute |
| A loaded fact is wrong | Delete or change it in Policy facts; rules are rebuilt on approval | Seconds |
| The code itself | Redeploy the previous commit | One deploy |

Cases started with the switch on keep their extra answers (the new keys) after a switch-off. The old flow ignores them.

## 6. Open decisions

- **Approved company lists (audit decision 7):** the lender rule field exists. There is no fact import for it yet,
  and no supplier of the lists.
- **Market value question:** it is asked with "Do Not Know" so a lender's "lower of price and valuation" LTV rule can
  be checked. Confirm it should stay.
- **RERA for ready resale property:** still asked (UAT decision 3).
- **A typed "NA" on a Yes/No question** is read as "No".
- **"What is still pending?" about a case typed in chat** (not filled through the questions) is answered by the
  model, not the checklist. The Checklist tab does cover such a case.
