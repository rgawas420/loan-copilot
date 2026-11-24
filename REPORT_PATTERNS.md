# Report patterns: guide and release plan

New Chat answers a described customer case ("salaried, ₹1.45 lakh a month, wants a ₹98 lakh home loan in Pune…") with
the approved seven-section layout. Report patterns make that answer read like the owner's 107 approved example
reports: the same depth, the calculations they show, the points that decide a case, the documents by category. The
facts never come from the examples. Figures come from the formula code, lenders from the rules engine and the RM lists,
exactly as before. The build prompt is [REPORT_PATTERNS_PROMPT.md](REPORT_PATTERNS_PROMPT.md); the audit of the
examples and the owner's decisions are in [REPORT_PATTERNS_AUDIT.md](REPORT_PATTERNS_AUDIT.md).

## 1. The switches

| Setting | Values | What it does |
|---|---|---|
| `REPORT_PATTERNS` | `off` (default) | Nothing changes. The prompt and the answer path are byte-identical to before (tested). |
| | `shadow` | The blueprint block is built for each customer case and logged as ids and sizes only (`Report pattern shadow: home_loan v1, …`). Nothing reaches the model. |
| | `on` | Approved blueprints shape customer-case answers. |
| `REPORT_PATTERNS_ONLY` | empty (default) | With `on`: everyone. |
| | `admins` | With `on`: admin accounts only. Everyone else gets today's answer (logged as shadow). |
| | `a@x.com,b@y.com` | With `on`: these accounts only. |

`/api/health` shows `"report_patterns"`. Admin › AI Intelligence › Report patterns shows both settings.

Neither setting changes Document Chat, the questionnaire recommendation, what-if and "why not" follow-ups, or
construction-equipment reports. Those keep their own layouts.

## 2. What an answer gets with `on`

For a customer case whose loan type has an **approved** blueprint, the app adds two things to the existing prompt. It
makes no extra model call.

1. **Guidance**, under the fixed layout rules. It covers:
   - what goes inside each of the seven sections, and in what order;
   - the lender table columns, the placement notes and the decisive points;
   - the issue blocks this case needs, such as balance transfer, adverse credit, card utilisation or co-borrower
     income;
   - the document categories, the cautions and one or two exemplars (shape only).

   It holds no figure and no lender. The layout keeps its headings, the Customer Profile table, the bankers table
   and the UM codes. One heading changes: "Missing information" becomes **"What decides this case"** (owner's
   decision 1). With `LOAN_CHECKLIST=on`, that section lists only the checklist's open checkpoints for the top lenders.
2. **REPORT FIGURES**, worked out by the formula code: the FOIR grid, the property value needed at several LTVs, the
   cash flow needed at a DSCR floor, the lowest-of rule, card utilisation, moratorium interest and others.
   - The rate, tenure and FOIR are the eligibility table's own, so an answer never shows two EMIs for one loan.
   - Anything else assumed comes from the **assumptions table** and is labelled as an assumption.
   - A figure the eligibility table already shows is not repeated.
   - A missing input stays "unknown", with what would settle it.

The block is held to **2,300 tokens** (owner's decision, 2026-11-24). When a case needs more, the app leaves things
out in this order: exemplars, the opening notes, red flags, unknown lines, decisive points beyond four, document items,
module detail, then modules. Figures are never left out. A follow-up about the same case ("explain the FOIR") gets the
same figures again.

**Guards** (code, no model) check every answer written with a blueprint:
- a run of 12 or more words copied from an example answer;
- a name from the examples' deny list (only where the private case store exists, see section 4);
- a lender the app did not match;
- an amount or percentage in "Eligibility calculation" that neither the app calculated nor the partner typed.

A flagged line gets the existing one rewrite. If it still fails, it is removed, with a note in the answer. The trace
records the counts. Answer quality records which blueprint version each answer followed (`home_loan v1`).

**Cost:** about 1,500 to 2,300 extra input tokens a customer-case answer, which is about ₹0.2 on gpt-5. Answers run
about 300 to 500 tokens longer (decision 6), which is about ₹0.35 more. Longer answers also use more of each partner's
allowance.

## 3. Admin › AI Intelligence › Report patterns

- **Store new file versions:** copies blueprint files whose version number is new into the store, as unapproved
  drafts. A file changed without a new version number is refused.
- **Approve vN:** that version is used from the next question on. The one in force before is retired.
- **Roll back to vN** puts an earlier stored version back. **Deactivate** takes a blueprint out of use: answers for
  that loan type go back to today's layout. Every action is in the History and the activity log.
- **Preview on a made-up case:** shows any stored version, including an unapproved one, with the guidance and figures
  exactly as an answer would get them. No AI, nothing stored. Use made-up figures only.
- **Assumptions:** FOIR limits, the LTV grid, the DSCR floor, the illustrative rate and the default tenure, per loan
  family, with a default row. A value nobody has saved shows as "default, not confirmed by an admin". **The built-in
  values still need the owner's confirmation** (set in Stage 3). Saving a value confirms it.
- The list shows each blueprint's state, approver, source-case count and **last used** date.

Nothing is approved automatically. Blueprints live in `app/report_patterns/*.yaml`: 8 products (education is split
into domestic and abroad) and 8 issue modules.

## 4. Adding or refreshing examples (a new PDF)

The PDF holds real people's details. It stays in `data/` (git-ignored) and never goes into the knowledge base, the
vector store, Sources or Document Chat.

1. Put the PDF in `data/`. Run `python scripts/report_patterns_extract.py`. It writes the private case store
   `var/report_patterns/` (cases, deny list, redacted copy) and fails on any leak. Add new case numbers to `FAMILIES`
   or `EXCLUDED` in `app/services/report_cases.py`, and keep the held-out set fixed.
2. `python scripts/report_patterns_stats.py` gives the per-family counts that blueprints are built from.
3. Optional drafting pass: `python scripts/report_patterns_draft.py --estimate`, then a run **only with the owner's OK
   on the cost**. It sends redacted text only. A person edits every draft.
4. Edit the YAML in `app/report_patterns/` and **raise its `version`**. `pytest tests/test_report_blueprints.py`
   checks the files: no figures, no lender names, no deny-list names, no ten-word copy from an example, source cases
   from the build split only.
5. `python scripts/report_patterns_fingerprints.py` rebuilds `app/report_patterns/fingerprints.bin`: keyed hashes of
   every 12-word run, with no text. The copying check reads it on the server.
6. Before committing, scan every changed file against `var/report_patterns/denylist.json`. Made-up names in test
   fixtures have matched real ones before.
7. Deploy, then Store new file versions, Preview and Approve on the admin screen.

The deny-list name check needs `var/report_patterns/denylist.json`. It is not copied to the server, because it is a
list of real people. On the server, phone numbers, codes and payouts are still caught by the figure and code check
every answer gets, and the model never sees an example's names.

## 5. Reading the evaluation

`scripts/report_patterns_eval.py` answers the **20 held-out cases** (never used to build a blueprint) twice, with
`off` and with `on`, using their redacted questions. It scores each answer in code (`app/services/report_eval.py`).

| Part | Meaning |
|---|---|
| `sections` | Share of the seven headings present |
| `calculations` | Share of the app's filled figures the answer shows |
| `lender_table` | The blueprint's lender columns are used (1 when no lender table was due) |
| `documents` | Share of the blueprint's document categories named |
| `decisive` | "What decides this case" holds at least two points |
| `structure` | The mean of the parts above |
| `guards` | Copied runs, deny-list names, unmatched lenders, uncalculated figures (all should be 0) |
| `unsupported_figures` | The source check's own count |

```
python scripts/report_patterns_eval.py                       # cost estimate only (default)
python scripts/report_patterns_eval.py --run --accept-cost   # live model; owner's OK first
python scripts/report_patterns_eval.py --score FILE          # re-score a saved run, no model
```

The last estimate is 40 answers on gpt-5, about ₹150 (up to about ₹226). A run refuses to start without
`--accept-cost`, or when no blueprint is approved. Results go to `var/report_patterns/eval/` (git-ignored).

**Pass mark for release:** `on` scores clearly above `off` on structure. All guard counts are 0 after the rewrite.
`unsupported_figures` is no higher than `off`.

## 6. Release plan

Each step needs the owner's go-ahead. Golden tests and the evaluation run call the live model and cost money; they
run only with the owner's OK.

**Before the first deploy**

| # | Step | Why |
|---|---|---|
| 1 | Merge the report-pattern commits on `byok` with the branch going out | Deploys use `git archive`; uncommitted work does not ship |
| 2 | Full non-golden test run, plus `pytest tests/system tests/e2e` | System and E2E include report patterns on and shadow. Last run: 3,106 passed, plus 8 report system/E2E tests (2026-11-24) |
| 3 | Owner confirms or edits the built-in assumptions, and previews each product blueprint | The assumptions appear in answers, labelled |

**Step 1: deploy with `REPORT_PATTERNS=off`.** Partners see no change. Back up first (`deploy/backup.sh`). Add
`REPORT_PATTERNS=off` to the server `.env` so the setting is explicit. Check that `/api/health` shows
`"report_patterns": "off"` on every domain and that the admin tab opens. Then use Store new file versions, Preview, and
Approve each blueprint the owner accepts. Approving does nothing for partners while the switch is off.

**Step 2: `REPORT_PATTERNS=shadow` for about a week.** Partners see no change. Read the log lines
`Report pattern shadow: …` and the tab's "Latest shadow builds". They show which blueprints customer cases pick, their
size and what the budget left out. A loan type partners ask about often with no blueprint is a gap to note.

**Step 3: the evaluation run, then the golden run** (owner's OK and cost for each). Evaluation first (section 5). Then
the golden suite with `REPORT_PATTERNS=on` on a staging copy, checking that the outcomes of the existing cases did not
move. A full golden run is about ₹420 and 1.5 hours.

**Step 4: `REPORT_PATTERNS=on` with `REPORT_PATTERNS_ONLY=admins`** (or a few named partners) for about a week. Read
the reports in Answer quality: the "report blueprint" line on each answer traces it to its version. Watch:
- answers with the "could not confirm was removed" note (the guards' last resort);
- thumbs-down and support messages about customer-case answers;
- answer length and the AI spend line in Billing;
- Free-plan partners: longer answers use their allowance faster.

**Step 5: `REPORT_PATTERNS_ONLY` emptied: on for everyone.**

**Rollback**

| Problem | What to do | Time |
|---|---|---|
| Answers misbehave | `REPORT_PATTERNS=off` (or back to `shadow`) in `.env`, restart | About a minute |
| One blueprint is wrong | Admin tab: Deactivate it, or Roll back to the earlier version | Seconds, from the next question |
| An assumption is wrong | Admin tab: edit it, or Reset to the default | Seconds |
| The code itself | Redeploy the previous commit | One deploy |

The answer log's `report_pattern` column, the blueprint tables and the assumptions table are only added to. Switching
off leaves them in place, and the old code ignores them.

## 7. Open points

- The built-in assumption values await the owner's confirmation (section 3).
- The evaluation run (section 5) has not been run yet: it needs the owner's OK on about ₹150.
- In a balance-transfer case, the eligibility table reads the partner's quoted rate as the new loan's rate, though it
  is usually the existing loan's. This predates report patterns. The report shows the same rate, labelled as the
  customer's.
- The 14 specialised products (TReDS, LC, BG, KCC…) have no blueprint (decisions 7 and 8).
