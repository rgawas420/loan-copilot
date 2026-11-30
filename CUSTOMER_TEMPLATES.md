# Customer input templates: guide and release plan

New Chat asks partners the loan-wise questions of **9PAISA.pdf** (Standard Customer Loan Case Input Templates).
Admins edit these questions in the Admin console, without a code change. The PDF replaced the earlier
questionnaires (owner decision, 2026-11-30).

- [CUSTOMER_TEMPLATES_PROMPT.md](CUSTOMER_TEMPLATES_PROMPT.md) is the build prompt.
- [CUSTOMER_TEMPLATES_AUDIT.md](CUSTOMER_TEMPLATES_AUDIT.md) is the audit. It lists every PDF question with its key,
  the keys the engine reads, the owner's decisions and the measured lengths.

## 1. The switch

`QUESTION_TEMPLATES` in `.env` is `off` by default.

| Value | What partners see |
|---|---|
| `off` | New Chat as before, with the old questions. Admins can still edit, check and preview templates; nothing reaches partners. |
| `on` | Every loan type asks its 9PAISA template. "Fill the form" is offered next to the chat and free text, and partners can upload case documents. |

The templates' Hindi and Marathi wording appears only where `MULTILINGUAL` is on as well.

## 2. Partners (switch on)

**Answering:** partners can answer the template in three ways, and all three fill the same case:
- question by question in the chat;
- by describing the case in free text (the reader fills the template's keys);
- with **Fill the form**.

**What is asked:**
- Part 1's common questions come first: basic details, then the salaried, business-owner or professional block that
  fits the profile.
- Then come the category's own sections, and Part 3's document rows last.
- A question is asked only where its branch applies (Builder purchase, Resale, BT, Used car, Tipper, Study abroad …),
  and never twice.

**Partial cases (decision 1):**
- Required questions come first.
- **Find suitable banks** is offered once the engine minimum is answered: the details lenders are matched on.
- Optional questions can be skipped, and required ones cannot.
- The result lists anything still unanswered under "Missing information".

**The form:**
- Required questions are open, and optional ones are folded under "More details" (decision 2).
- A box shows what lenders still need, with links to those fields.
- Answers are checked as in the chat. A refused answer is marked on its field, and the rest of the form still saves.
  An unusual answer asks for a tick to confirm it.
- **Save draft** keeps the answers with the chat; they survive a page reload or reopening the chat. **Review** shows
  every answer with the changes marked. **Save and close** finishes.

**Stored values:**
- Each option stores the engine's value, and the partner's wording is kept beside it. For example, "NEFT" is stored
  as "Bank Transfer" and still shows as "NEFT".
- A case keeps the template version it started on.

**Documents:**
- Each document row can be marked available or not, and a file can be uploaded for it.
- An upload waits for an admin. The partner then sees **Verified**, or **Rejected** with the admin's reason.
- The result's next steps list documents marked not available, and those not answered yet.

**Questions the PDF does not ask (decision 8):**
- current overdue;
- settled / written off;
- 6-month enquiries;
- months of salary credits;
- credit-card payments;
- income method;
- the Home Loan legal category;
- the PL card / app-loan BT.

The lender checks that need these answers report **not verified**, never a pass.

## 3. Admins

**Admin console → Loan management → Customer input templates**

- **Templates.** Each row shows the question count, how many questions feed calculations versus information only, the
  conditions, the status, the live version, any open draft, and who changed it.
  - **Duplicate** makes a new, inactive template for a new loan type. Its answers are information only until the
  engine has rules for that type.
  - **Deactivate** stops offering a template.
- **Editor.** Every edit goes to a draft.
  - Sections: retitle, reorder, add, remove.
  - Questions: add from the library, reorder, required or optional, a label for this template only.
  - **Show only when** builds a condition from AND / OR rules, with one nesting level, or from JSON.
  - Set in code and shown read-only: the engine minimum, the values worked out from answers, and the profile.
- **Check, Publish.** The checks walk every path through the draft, a second time answering only the required
  questions, and re-run every saved scenario. Publishing is blocked when a detail lenders need becomes unreachable or
  depends on an optional question, or when a scenario fails. A published version never changes.
- **Preview & scenarios.**
  - Pick a case (profile, requirement, subcategory …) to see exactly what a partner is asked, required first, plus
    every hidden question with its reason. A phone-width view is included.
  - Save a scenario with the questions that must be asked or must stay hidden. It is re-run before every publish.
- **Versions.** List and compare any two versions (or a version with the draft). Rolling back to a version publishes
  it again as a new version, and only if it passes today's checks.
- **Question library.** Each question exists once and is reused by every template that lists it. You can edit its
  wording, help, options (label and stored value), validation, personal flag, active flag, and Hindi / Marathi
  wording.
  - "Calculations" means the engine reads the answer.
  - "Info only" means the answer is stored and given to the AI as context, but no lender check reads it until code
    does (decision 3).
  - A key never changes. A question that is used cannot change type or be deleted (deactivate it instead), and a
    personal question stays personal.

**Admin console → Loan management → Document verification** (admins only, decision 5)

- Lists Waiting / Rejected / Verified. Open each file before you verify it.
- **Reject** needs a reason, and the partner sees it.
- Every time an admin opens a file, it is recorded in the activity log.

## 4. Data and privacy

| What | Where | Kept |
|---|---|---|
| Library, translations, templates, versions, scenarios, answer history | `qt_*` tables in the main database (the Postgres copy script creates them) | Templates and versions: always. The answer history masks personal values |
| A case's answers | the chat's own case, as before (`_template` pin, `_original` wording, `_skipped`) | with the chat |
| Uploaded documents | `CASE_DOCUMENTS_DIR`, under generated names; served only to the uploader and admins | `CASE_DOCUMENTS_RETENTION_DAYS` (180) after upload; deleted with the account |

**What never reaches a model:**
- names, mobile numbers, addresses, employer, business and tenant names, promoters;
- the case's bookkeeping;
- the documents.

Version 1 is seeded from `app/rag/qtemplates/seed.py` on first start; later starts never change it. **Before the first
deploy**, a change to the seed reaches new databases only. After it, change questions in the Admin console.

## 5. Hindi and Marathi

- An admin's wording in the Question library is used first: in the chat, the form, the headings, and the options
  (typed back too: "एनईएफटी" is read as "NEFT").
- The app's catalogue (`app/assets/language/questions.json`) comes next. `scripts/draft_language_catalogue.py` now
  collects the template wording.
  - It was drafted on 2026-11-30 with the fast model. Every entry has status `draft`, and drafts are shown as soon as
    they are written.
  - **Review:**
    1. `python scripts/draft_language_catalogue.py --review review.csv`
    2. Correct the sheet and set `status` to `approved`.
    3. `python scripts/draft_language_catalogue.py --apply review.csv`
- With neither, the English text shows.

## 6. Where the code is

| File | What it holds |
|---|---|
| `app/rag/qtemplates/seed.py` | 9PAISA.pdf as data: the library, 17 templates, the engine minimum per category |
| `app/rag/qtemplates/conditions.py` | show / hide conditions as JSON; the evaluator and validator (no eval, no model) |
| `app/rag/qtemplates/derive.py` | the engine keys worked out from the answers (turnover, hl_purpose, facility, veh_cost …) |
| `app/rag/qtemplates/walk.py` | which questions apply, the next one, what is missing |
| `app/rag/qtemplates/flow.py` | New Chat on the templates: version pin, wording, skips, history, result gaps |
| `app/rag/qtemplates/keymap.py`, `engine_keys.py` | saved chats' old answers; which keys the engine reads |
| `app/services/question_templates.py` | storage, seed, translations index, answer history |
| `app/services/qt_admin.py`, `qt_checks.py`, `qt_preview.py` | editor, publish checks, preview / scenarios / diff / rollback |
| `app/services/case_documents.py` | case documents: upload checks, verification, retention |
| `app/api/qtemplates_admin.py`, `qtemplates_form.py`, `case_documents_api.py` | the routes |
| `frontend/src/components/CustomerTemplates.jsx`, `CaseForm.jsx`, `DocumentVerification.jsx` | the screens |

## 7. Tests

| Suite | Covers |
|---|---|
| `tests/test_qtemplates_stage1.py` - `stage7.py` | every path of every template: the engine minimum is reachable, also with only the required questions answered; no question asked twice; no question from another profile; derived values; storage; the switch; the chat and form APIs; editor, checks, preview, scenarios, diff, rollback; documents; translations; result gaps |
| `tests/test_integration_ownership.py` | an intruder cannot list, open or delete another partner's case documents |
| `tests/e2e/test_e2e_customer_templates.py` | in the browser: admin edit → publish → preview → compare; editor and preview at 390 px light and dark; a partner answering the template; the form with a draft, a reload, resume and review; upload → reject with reason → verify |

**Last full non-golden run (2026-11-30):** 4,075 passed. The 13 failures were present before this work: 9 from the
developer's `.env` flags, and 4 from uncommitted edits to `openai_max_output_tokens` and `routes.py`. Golden tests
were not run: they need the owner's OK.

## 8. Release plan

Each step needs the owner's go-ahead.

**Before the first deploy**

| # | Step | Why |
|---|---|---|
| 1 | The owner reviews the Hindi / Marathi review sheet (section 5) | the drafts are shown as soon as `MULTILINGUAL` is on |
| 2 | The owner walks one case per category locally with `QUESTION_TEMPLATES=on`: the chat, the form, a document | the length and wording are the owner's call (audit section 4) |
| 3 | Full non-golden run, plus `pytest tests/e2e/test_e2e_customer_templates.py` | covers the switch both on and off |

**Step 1: deploy with `QUESTION_TEMPLATES=off`.**
- Back up first (`deploy/backup.sh`).
- Add `QUESTION_TEMPLATES=off` to the server `.env`.
- Version 1 is seeded on start. Partners see no change.
- Admins can open the editor and preview the templates.

**Step 2 (optional, owner's OK and cost):** a golden run with the switch on, on a staging copy, to check that
existing outcomes did not move.

**Step 3: `QUESTION_TEMPLATES=on`, then restart.** As an admin, run one case per category. For about two weeks,
watch:
- cases abandoned partway (LAP and Home Loan are the longest: 66–96 questions, of which 27–34 are required);
- thumbs-down and support messages on New Chat cases;
- the document verification queue;
- saved chats continued after the switch.

**Step 4: remove the old question code** in a separate change, after the owner confirms production runs well with
the switch on (decision 10). That code is:
- `categories.py`;
- the old `questionnaire.py` sets;
- the car and business intakes' questions;
- `checklist_flow`'s reordering;
- their switch-off tests.

**Rollback**

| Problem | What to do | Time |
|---|---|---|
| The flow or answers misbehave | `QUESTION_TEMPLATES=off` in `.env`, restart | about a minute |
| One template's edit is wrong | Admin console → Versions → roll back | immediate |
| The code itself | redeploy the previous commit | one deploy |

With the switch off, a case started on a template still opens with its answers. If it is continued, the old flow
asks whatever it lacks. Nothing is migrated or deleted either way.

## 9. Open points

- **Lender-specific documents.** Document rows can depend on category, profile, requirement and subcategory, but
  not on a particular lender.
- **Golden run.** Not run with the switch on (decision 7).
- **Old code removal.** When, is the owner's call (decision 10).
