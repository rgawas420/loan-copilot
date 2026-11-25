# Response instructions: Stage 0 audit (2026-11-25)

This is Stage 0 of [RESPONSE_INSTRUCTIONS_PROMPT.md](RESPONSE_INSTRUCTIONS_PROMPT.md). No product code changed and
nothing on the server was changed: production was read only. It covers:
1. what the code does;
2. what production holds and how it has been used;
3. usability problems, with screenshots;
4. the decisions for the user;
5. the baseline.

---

## 1. The code (prompt section 2 confirmed)

Prompt section 2 is accurate, with these additions:

- **Admin tabs have no address.** The router knows `#/admin` and `#/admin/support` only (`frontend/src/App.jsx`
  `readRoute`). Response instructions, Lender preferences and Playground cannot be linked, bookmarked, or kept after
  a refresh. On a laptop the tab is chosen in the console's side list; on a phone, from the title's drop-down
  ("Overview ▾").
- **The answer trace records the rule used** (`chat.py`: `response_rule` in the trace), and `playground.stats()`
  counts turns, rules applied, conflicts and verification outcomes from the last 300 New Chat traces. Nothing joins
  partner feedback (thumbs, the feedback queue) to the rule that shaped an answer.
- **Lender preferences match named lenders through `banker_directory.canonical_lender`.** A name the directory does
  not know matches no lender, and nothing tells the admin.
- **The lint accepts instructions that filter lenders.** Checked on 2026-11-25:

  | Instruction | Result |
  |---|---|
  | "Shows only public bank and public bank bankers" | accepted |
  | "Only show HDFC and ICICI" | accepted |
  | "Do not show NBFCs" | accepted |
  | "Hide lenders that are Not eligible" | accepted |

  Such text asks the model to drop lenders from an answer. That changes the shortlist a partner sees, which the
  feature promises never to do. The validators check claims, not omissions.

## 2. Production (read only, 2026-11-25)

**Rules.** There are 6 rules; all were created between 2026-11-13 and 2026-11-23 by two admins (names withheld here).

| Kind | Name | Status | What it holds |
|---|---|---|---|
| Response | Home loan | inactive (published 13 Nov 04:58, deactivated 13:16) | Text: "Shows only public bank and public bank bankers". 13 of the 14 question types ticked; Home Loan; salaried. |
| Lender | Home loan | inactive | Public banks first, for Pune salaried Home Loan cases with credit score 700-860 |
| Lender | Personal loan | inactive | Public banks first for Personal Loan; property type "Plot" ticked |
| Lender | xyz | inactive | Private banks and NBFCs first |
| Lender | **cibil issue** | **published, until 30 Nov 2026** | For credit score 300-700, Home Loan and LAP in Pune: NBFCs and private banks first, then 5 named lenders |
| Lender | **insurance nil** | **published, until 25 Aug 2028** | For credit score 650-850, Home Loan and LAP in Pune: public and private banks first, then 11 named lenders |

**Use.** Of the last 300 New Chat traces, 44 were recorded by the engine. A rule applied to 16 of them; there were
0 conflicts, 5 validation failures and 5 "Not verified".

**Named lenders that match no lender** (checked with `canonical_lender` on the server). 8 of the 16 names match no
lender, so they move nothing:

| Rule | Name | Why |
|---|---|---|
| cibil issue | "1. Anand Rathi Global Finance Ltd" | the "1." typed in |
| cibil issue | "SRG Housing Finance Ltd" | not in the lender list |
| insurance nil | "KOTAK-COMMERCIAL PURCHASE" | a product, not a lender |
| insurance nil | "HDFC HL", "HDFC LAP", "AXIS LAP", "FEDERAL BANK HL", "GODREJ LAP" | lender plus product |

**What this shows**
- **The only response rule ever published asked for something rules must not do:** filter lenders. It passed the
  lint, went live for 8 hours and was deactivated. Its 13 ticked question types (calculation, GST, banker lookup ...)
  suggest the conditions were not understood.
- **The two live lender rules are named after policy topics ("cibil issue", "insurance nil").** They use the
  conditions as a way to say "for low-CIBIL cases prefer these lenders". That is a legitimate ordering use, but:
  - half the names match no lender;
  - the intent ("lenders that accept low CIBIL", "lenders with no compulsory insurance") is lender policy. Policy
    facts (minimum CIBIL, checkpoint 12 insurance) would make the rules engine decide it, not just reorder.
- "cibil issue" expires on 30 Nov 2026, so the admin will meet the screen again within days.

## 3. Usability problems (screenshots: laptop 1280 px and phone 390 px, light)

Screenshots are taken on a local test server with `AI_ENGINE=on` and kept outside the repo, as
`scratchpad/ri_shots/*.png`.

1. **No starting point.** "New rule" opens a blank form. "Add today's layouts as drafts" is the only template, and
   it restates the current layouts (so publishing it changes nothing).
2. **The form starts with the least important fields.** Priority (100) and effective dates come first, before what
   the rule does. On a phone, the conditions start below the first screen.
3. **The conditions are internal categories.** There are 14 question types with no explanation or example ("Table
   lookup", "Gst analysis", "Document cross check", "Policy check" against "Policy question"). Chat types include
   "Recommendation" against "Recommendation follow-up". Production shows an admin ticking nearly all of them.
4. **Nothing says what the rule will do.** There is no "Applies to: ..." sentence, no warning when another rule always
   wins, and no warning when the rule changes nothing.
5. **The preview is on another screen.** The Playground is a separate tab: an admin writes the rule, saves a draft,
   goes to Playground, picks the draft, then comes back.
6. **Free text accepts filtering** (section 1), and the refusal messages that do fire explain what is forbidden but
   not what to write instead.
7. **Named lenders are free text, never checked against the lender list** (section 2).
8. **Lender preferences look like an eligibility form.** They have ranges for amount, credit score, income and tenure,
   and every property type. Admins use them to express policy, and the screen does not say "this only reorders".
9. **No measure of effect.** The KPI tiles count turns and rules applied across all rules. There is nothing per rule,
   and no partner feedback.
10. **No address per tab** (section 1). Docs and support messages cannot link to "Instructions".

**What works.** The engine state is shown at the top; drafts, versions, roll back and History work; the screen
does not scroll sideways at 390 px; conflicts are refused; the lint blocks the plain forbidden phrases it targets.

## 4. Decisions for the user

1. **Templates (prompt 3a).** Proposed: "Shorter answers for one loan type", "Lead with eligibility and EMI",
   "Documents as a checklist", "Bank statement summary first", "Plain wording", plus today's layouts. Add or remove
   any.
2. **The after-answer section check (with `RESPONSE_RULES_V2=on`).** It checks that a rule's required sections
   appeared. Should it:
   - (a) trigger the existing single rewrite when a section is missing (proposed); or
   - (b) only record the miss?
3. **"cibil issue" and "insurance nil".** Options:
   - (a) leave them until their author decides (proposed);
   - (b) deactivate them now;
   - (c) fix the 8 unmatched names now.

   In every case the screen will flag unmatched names (Stage 1). Changing production needs your explicit OK.
4. **A "suggest wording" helper that calls a model** in the editor, with the cost shown first. Proposed: no. The
   templates and the layout builder cover it at no cost.
5. **Hinglish-friendly wording as a tone option.** Proposed: yes, as "simple words; common Hindi loan terms allowed",
   never changing figures or names.
6. **New: filtering instructions.** Refuse text that asks to show only, hide, or drop lenders or bankers (proposed).
   The message would point to Lender preferences, which reorder but never hide.
7. **New: addresses for admin tabs** (`#/admin/ai_response` and so on), so the guide and support can link to a
   screen. Proposed: yes, in Stage 1 (admin screens only, no switch needed).

### Decided 2026-11-25 (user: "go with all recommended options")

1. **Templates:** shorter answers for one loan type, lead with eligibility and EMI, documents as a checklist, bank
   statement summary first, plain wording, and today's layouts.
2. **Missing required section:** triggers the existing single rewrite, with `RESPONSE_RULES_V2=on`.
3. **"cibil issue" and "insurance nil":** left as they are until their author decides. The screen flags unmatched
   names.
4. **No model helper** in the editor.
5. **Hinglish-friendly tone** offered as an option.
6. **Filtering instructions** are refused, with a pointer to Lender preferences.
7. **Admin tabs get addresses** (`#/admin/<tab>`).

## 5. Baseline

Non-golden unit and integration suite (`tests/`, without golden, gate, system and E2E), 2026-11-25 at `41a2e28`,
before any change: **3,288 passed, 0 failed** in 12 min.
