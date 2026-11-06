# AI Intelligence: rollout plan

**Nothing here has been deployed or committed.** Each step below needs the owner's go-ahead. The admin guide is
[AI_INTELLIGENCE.md](AI_INTELLIGENCE.md).

Production is on `0c51096`. This work adds code only. It ships switched off, and turning it off again takes about a
minute.

## 1. Before anything ships

| # | Step | Cost | Why |
|---|---|---|---|
| 1 | Commit the work, keeping the owner's `profile.py` edit and `tests/test_profile.py` separate | None | Deploys use `git archive`, so uncommitted work does not ship. `app/rag/profile.py` holds both sets of changes, so stage it by hunk. |
| 2 | Run `tests/test_golden_cases.py` | Free, no AI, needs the owner's OK | The real proof that existing outcomes did not move. Not run during this work. |
| 3 | Add the new boundary cases to the golden suite | None | Stage 4's boundary cases are in `tests/test_bands.py`, not yet in the suite. |
| 4 | Run the new tables on Postgres, if Postgres is planned | None | Tested on SQLite only. Production is SQLite. |

## 2. Rollout order

Move to the next step only when the one before it is clean.

**Step 1: deploy with `AI_ENGINE=off`.** Partners see no change. Admins see the new section.

- Back up first (`deploy/backup.sh`), as for every deploy.
- At startup the app adds three tables and one nullable column (`audit.intelligence`). No existing row changes.
- Add `AI_ENGINE=off` to the server `.env` so the setting is explicit. Keep a dated `.env` backup.
- Check: `/api/health` is healthy on all domains, 0 restarts, Admin > AI Intelligence opens.

**Step 2: `AI_ENGINE=shadow` for a few days.** Answers do not change; each turn is recorded in the trace. Check that normal
traffic is recorded with no errors in the logs, and that answer times have not moved.

**Step 3: prepare the data.** This decides how useful `on` will be.

- Confirm lender types in Admin > Institutions.
- Read the production rule counts in Admin > Data quality > Lender rules.
- Mark `source_type` on facts that come from a lender's own document, or they stay Conditional.
- Review which documents are filed under Policy or Eligibility, because that category is what makes a source count as an
  official policy.
- Decide how chat should capture overdue and settled accounts.

**Step 4: test with real AI in the Playground.** About ₹6 a run by the default estimate. Use at least 5 rate-heavy questions
and several customer cases, across lenders. Read each answer and check:

- No correct line was removed. **This is the main risk.** The lender check has only been replayed on 1 real answer holding
  a lender value.
- The model follows the rule text, and the follow-up tables are still there.
- The lender order note reads correctly.

**Step 5: golden run with the engine on.** About ₹100-150 and 1.5 hours, with the owner's OK. Compare with run 27 (43/49)
using the same gpt-5-mini judge. Do not compare with run 25: its judge was stricter. The PC runs gpt-5 for answers, while
production mostly uses gpt-5-mini, so this is not an exact match for production.

**Step 6: `AI_ENGINE=on`.** It applies to every partner at once. Pick a quiet time and watch closely for the first day.

**Step 7: publish rules one at a time.** Publish the layout seeds first (they change nothing), then real rules after trying
each in the Playground.

## 3. What to watch after `on`

| Watch | Where | Act when |
|---|---|---|
| Correct lines removed | Answers carrying "A lender detail the app could not confirm was removed" | Any correct line removed: switch off and fix. |
| Validation failures | Rule screens, Admin > RAG quality traces | A sudden rise. |
| Partner feedback | Admin > Answer quality | Complaints about lender order or missing detail. |
| AI spend | Billing & usage | Rewrites add a call when a check fails, so spend may rise. The Rs 50,000 monthly cap still applies. |
| Answer time | Traces | A clear rise. Each lender check reads approved facts per lender. |
| Errors | Server logs: "Lender check failed", "Response instructions failed", "Lender preference rules failed" | Any repeat. These fail safely, so the answer still goes out without the check. |

## 4. Rolling back

| Problem | What to do | Time |
|---|---|---|
| One rule is wrong | Deactivate it, or roll back to its earlier version, in the admin screen | Seconds |
| The engine is causing trouble | Set `AI_ENGINE=off` in the server `.env` and restart the app | About a minute |
| The code itself | Redeploy `0c51096` | One deploy |

**Rolling back the code is safe for data.** The old code ignores the new tables and the new column. Rows stay in place and
are used again if the code returns.

**Facts of the new kinds** (property types, locations) stay in `policy_facts` after a rollback. The old code cannot read
them, so it skips them and lists them in its report.

**Answers saved while the engine was on** keep their text and status. Turning the engine off does not rewrite them.

## 5. Known limits at release

- `on` has no partial rollout.
- Real-model behaviour is untested: rule following, the partner notes, and the check's false-alarm rate.
- The lender check skips sentences comparing several lenders. In Document Chat it runs only on lender-matching answers.
- A value found in a passage about that lender passes the check, so a wrong document can still supply a wrong rate. The
  answer cannot then be Verified unless its source counts as official.
- The "official policy" label comes from a document's category, which an admin assigns.
- Document Chat cannot reach Verified without the claim check, which adds an AI call per answer.
- Recommendations carry the lender order note but no verification status.
- Age at maturity is waiting on the credit team.
- The status counts on the rule screens cover New Chat only.
