# Build prompt: editable loan-wise customer input templates

Source: **9PAISA.pdf** (9PAISA – Standard Customer Loan Case Input Templates, 60 pages). It has five parts:
- Part 1: common questions.
- Part 2: templates for 16 loan categories.
- Part 3: the document availability format.
- Part 4: the expected AI output (12 sections).
- Part 5: implementation rules.

Do not deploy, do not run golden tests or the golden gate, and do not delete stored data without the owner's
explicit OK. Build in stages, commit after each stage, and stop for review where a stage says so.

---

## 0. What already exists (read first; do not rebuild)

The machinery exists in code today: reuse it. The question content is replaced by 9PAISA.pdf (see below).

| Need | Already in the app | Where |
|---|---|---|
| 16 category questionnaires, sections, branches (builder / resale / BT / self-construction, LAP TL/OD/BT, car new/used/refi/BT, CV and CE types, education India/abroad/BT …) | ~378 questions from an earlier version of the partner's PDF, behind `NEW_QUESTIONNAIRE` (off) | `app/rag/category_flow.py` (engine), `app/rag/categories.py` (content), `NEW_QUESTIONNAIRE.md`, `NEW_QUESTIONNAIRE_AUDIT.md` |
| Question model | `Q(key, text, options, when, section, label, kind)`; `when` is a Python function | `app/rag/question_spec.py` |
| Old question sets + flow | the general questionnaire, used when the switch is off | `app/rag/questionnaire.py` |
| Business loans (Project, Machinery, Medical, MSME) | intakes behind `NEW_LOAN_TYPES` | `app/rag/business_intake.py`, `NEW_LOAN_TYPES.md` |
| Free text → case fields | the intake reader (one model call), category-aware when the loan type is known | `app/rag/intake.py` |
| Derived values and formulas (latest-year turnover, LRD net rent, BT amount, LTV base …) | code-only `derive` functions | `categories.py` `derive=` (13) |
| Mandatory answers, confirming unusual ones, red flags | "every question required" (owner decision, 2026-11-04) | memory: intake-all-mandatory |
| Document list by loan type / profile / purpose / constitution, admin-editable | `doc_checklist` table + admin screen | `app/services/doc_checklist.py` |
| 21 checkpoints, rules engine, Bank Fit Score + comparison | `LOAN_CHECKLIST`, `AI_ENGINE`, `BANK_COMPARE` (off) | `LOAN_CHECKLIST.md`, `BANK_RECOMMENDATION_PROMPT.md` |
| Case memory per chat, case sheet, saved-chat key migration | live | `app/services/loan_cases.py`, `category_flow.KEY_MAP` |
| Hindi / Marathi questions and screens | `MULTILINGUAL` | `app/assets/language/questions.json`, `MULTILINGUAL_PROMPT.md` |
| Teams / tenants, roles, audit log | live | `app/services/accounts.py`, `billing.py` |

**Owner decision (2026-11-30): 9PAISA.pdf replaces the existing questionnaires and categories.**
- The PDF is the only source of the questions, sections and branches.
- The questions in `categories.py`, the old `questionnaire.py` sets and the business intakes are **not** carried
  over as content.
- What is reused is the machinery: the engine, keys, formulas, rules, case memory, documents and reports.

**Stage 0 output:** write `CUSTOMER_TEMPLATES_AUDIT.md` before any build. It must contain:
1. Every 9PAISA.pdf question, in PDF order, with the key it will use.
   - Reuse an existing key only when the meaning is the same, so saved chats, rules and reports keep working.
   - Otherwise give it a new key.
   - List the existing keys that no longer have a question. For each one, say what reads it today (rules,
     formulas, reports), and what will read it after the change or what replaces it.
2. The keys the engine depends on: the rules engine, the formulas / `derive`, the checklist, the Bank Fit Score,
   the case sheet, PDF reports and RM lists. These are the **mapped keys**.
3. A count of `when` conditions that can be expressed as data, and those that cannot.
4. The owner decisions listed in section 9 below, with a recommendation for each.

Stop after stage 0 for the owner's answers.

---

## 1. Goal

Admins manage every loan category's questions in Admin Console without a code change for ordinary edits:
- the wording, translations and help text;
- the options, the order, required / optional and validation;
- show / hide conditions;
- new questions and new sections.

Partners fill a case through the template, or by describing it in free text that fills the template, inside New
Chat. The completed case goes to the existing assessment, the rules engine and the Bank Fit Score.

**Limit (write it in the UI and the guide):** a question an admin adds is stored, shown on the case sheet and
given to the AI as context. It only changes lender matching, FOIR, LTV or the Bank Fit Score if its key is a
**mapped key**. A new mapped key needs a code change: a formula or rule that reads it. The builder shows each key
as "used in calculations" or "information only".

---

## 2. Data model (the same tables on SQLite and Postgres; additive migrations only)

The tables below are a guide; adapt them to the code, and reuse `doc_checklist` for documents.

- `qt_questions`: the library.
  - `key` (stable, unique, never renamed)
  - `type`: text, long_text, number, currency_inr, percent, date, single, multi, yes_no, pin, mobile, email, duration_ym, doc_status
  - `label`, `help`, `placeholder`
  - `options` (JSON, each with a stored value and a label)
  - `validation` (JSON: min / max / length / pattern / message)
  - `personal` (never sent to a model)
  - `mapped` (read-only, set from the code's list of mapped keys)
  - `active`
- `qt_translations`: `(question_key, lang in en|hi|mr, label, help, option_labels)`. There is one key for all
  languages. Hinglish is not a label language; the free-text reader already understands it.
- `qt_templates`: one row per loan category: `category`, `loan_type` (the stored value the app uses), `status`
  (draft / published / inactive), `current_version`.
- `qt_template_versions`: an immutable snapshot (JSON) of the sections, steps, question refs, overrides and
  conditions, with `version`, `published_by`, `published_at`, `change_note` and a diff against the previous
  version.
- Inside a version:
  - **sections**: `key`, title, order, condition.
  - **items**: `question_key`, order, required, condition, and per-template overrides of the label and options.
    An override never changes the library entry.
- `qt_cases` / `qt_answers`: do **not** add a parallel case store. Answers stay in the existing case (chat case
  and `loan_cases`). Add `template_category` + `template_version` to the case, and store each answer's **original
  text** next to its normalised value.
- An answer history: who changed which key, from what to what, and when. Use the existing audit pattern, and keep
  the values in it to non-personal keys.

**Conditions as data, not code.** Use a small JSON expression:

```json
{"all": [{"key": "loan_type", "eq": "Home Loan"},
         {"any": [{"key": "purpose", "in": ["New Purchase", "Resale"]},
                  {"key": "bt_topup", "eq": "Yes"}]}]}
```

- **Operators:** `eq`, `ne`, `in`, `not_in`, `gt`, `gte`, `lt`, `lte`, `answered`, `not_answered`, plus `all`,
  `any` and `not`, nested.
- **Evaluation:** in one pure function with unit tests. No `eval`, no model.
- **Functions that cannot be data:** register them by name as code predicates (for example
  `{"fn": "is_bt_case"}`). The builder shows them as read-only.

**Formulas stay code.** `derive` functions keep their keys and run after every answer. The builder lists them as
"worked out" fields that cannot be edited.

---

## 3. Seed and switch

- **Seed:** a one-time, re-runnable seed builds version 1 of every template **from 9PAISA.pdf only**: Part 1's
  common blocks, the 16 categories in Part 2 and the documents in Part 3. The keys follow the stage-0 audit.
- **Switch:** `QUESTION_TEMPLATES=off|on`.
  - `off`: today's flow, unchanged.
  - `on`: the 9PAISA templates drive New Chat for every category.
  - The old question code stays only as the rollback. A separate change removes it once the owner confirms
    production runs well with `on`.
- **Coverage test:** for every category and branch in the PDF, walking the seeded template asks exactly the PDF's
  questions for that path, with no question from another profile or branch.
- **Engine test:** every mapped key that a category's rules or formulas need is reachable on every path. If it
  is not, the audit says which PDF question now supplies it, or the owner accepts the gap.
- **Saved chats:** a case started on the old questions still opens with its result. If it is continued, old
  answers move to their new keys through the audit's key map, and only the new template's unanswered questions
  are asked. Nothing stored is deleted.

---

## 4. Admin Console → Loan management → Customer input templates (admins only)

1. **Templates:** one row per category with the name, loan type, questions, mapped / info-only counts, conditions,
   status, version, updated by / at. Actions: edit (opens a draft), preview, duplicate, activate / deactivate,
   history, and delete. Delete is allowed only for a draft or a never-used template; otherwise the template is
   deactivated.
2. **Question library:** search, filters, create / edit, translations (en / hi / mr side by side), and "used in N
   templates". Editing a shared question shows which templates it changes. A key can never be renamed or
   hard-deleted once it has been answered; such a question is deactivated instead.
3. **Template editor:**
   - Sections and items, drag to reorder (with keyboard alternatives), required toggles and overrides.
   - A condition builder: AND / OR groups, one level of nesting in the UI, and the JSON visible for anything deeper.
   - "Information only" warnings.
4. **Preview and test:**
   - Pick a scenario: profile × requirement × subcategory (salaried / business / professional; fresh / BT /
     BT + top-up / top-up / refinance / enhancement / additional funding; property and asset types).
   - The preview shows exactly the questions asked, in order, and which are hidden and why.
   - Saved scenarios are a regression check that runs before publish.
   - Publishing is blocked when a mapped key the engine needs for that category becomes unreachable or optional.
5. **Versions:** the list, a side-by-side diff, the change note, and publish / roll back (a rollback publishes
   the old snapshot as a new version).

---

## 5. New Chat for partners

- **Template form:** after the loan type is chosen, offer **"Fill the form"** next to today's question-by-question
  chat and free text. All three write the same case.
  - The form is grouped by section, follows the conditions live, and works at 390 px in light and dark.
  - It has save draft and resume. A draft is the chat's case, kept by case memory, so no new store is needed.
  - Before submit there is a "Missing" panel and a preview.
- **Free text:** the existing intake reader fills the template's keys. The partner sees the extracted values with
  their original wording, can confirm or edit them, and is then asked only what is still missing. Nothing is asked
  twice.
- **Required vs partial:** follow the owner's decision in section 9.1. Until then, a case can be saved partly
  filled, but the assessment runs only when the category's mapped minimum is answered. The missing list shows
  everything else.
- **Mid-case changes:** a case keeps the template version it started on. When a newer version is published
  mid-case, the partner finishes on their version, and a "newer questions available" note offers the new ones.
- **Documents (Part 3):** one row per document, with Available / Not available / Not applicable. Required or
  optional comes from `doc_checklist` by category, profile, requirement and subcategory. An upload reuses the
  existing attachments. Uploaded does not mean verified: verification status, who verified it and any rejection
  reason are set by staff only (section 9.5).

---

## 6. Assessment output (Part 4)

When a case is complete, the existing pipeline runs: the checklist, the rules engine, the formulas, the Bank Fit
Score and the comparison. Do not add a new engine.

Check that the report has Part 4's 12 sections, and map them onto the existing report and checklist output:
1. Case summary
2. Requirement
3. Profile
4. Financial assessment
5. Collateral / asset
6. Missing information and the top follow-up questions
7. Verified policies, with sources
8. Bank Fit Score (computed in code)
9. Comparison
10. Recommended lenders
11. Risks
12. Next steps and documents

Part 5's rules apply:
- Never invent eligibility, ROI, FOIR, LTV or amounts.
- Never recommend a lender whose mandatory condition is known to fail.
- Names and mobile numbers never go to a model.
- Bank Fit Score and comparison follow `BANK_COMPARE`. With it off, keep today's lender list.

---

## 7. Security and audit

- Only admins edit templates. A Support Manager has no access. Partners use published templates only.
- Cases stay owner- and team-scoped, as today (the ownership tests must cover the new endpoints).
- Every template change and publish is logged (`accounts.log`), and so is every answer change (key, old → new,
  who, when; personal keys masked).
- Validate on the server too. Never trust the form's own "hidden / required" state.

---

## 8. Stages (commit after each one; tests in every stage)

| # | Stage | Done when |
|---|---|---|
| 0 | Audit + decisions (section 0) | `CUSTOMER_TEMPLATES_AUDIT.md`; owner answers |
| 1 | Tables, condition evaluator, seed from 9PAISA.pdf, key map for saved chats, `QUESTION_TEMPLATES` switch | coverage + engine tests green; `off` unchanged |
| 2 | Engine reads DB templates when `on`, versions pinned to cases, original + normalised answers, answer history | every category walked to a result in tests |
| 3 | Admin: library, template editor, condition builder, translations | admin can change a label / option / order / condition and publish |
| 4 | Admin: preview, scenarios, publish checks, versions + diff + rollback | publish blocked on a broken mapped key |
| 5 | New Chat form, draft / resume, missing panel, free text → form confirm | E2E: Home Loan, LAP OD, Car used, Education abroad via form and via free text |
| 6 | Document availability + staff verification | per-category doc rows from `doc_checklist` |
| 7 | Part 4 report mapping, Bank Fit Score hand-off, Hindi / Marathi labels | system test: form case → result with both switches |
| 8 | Guide `CUSTOMER_TEMPLATES.md`, full non-golden regression, release plan (off → on, then remove the old question code in a separate change) | owner walks one case per category locally |

---

## 9. Decisions the owner must make (stage 0 asks them)

1. **Required vs partial.** The app currently requires every answer (2026-11-04). The PDF says partners may enter
   partial details. Recommended: save partial, but assess only when the mapped minimum is answered.
2. **Length.** 9PAISA.pdf is longer than today's flow (Home Loan and LAP are already 48–71 answers). Should the
   form show all applicable questions with optional ones collapsed, or only the required ones by default?
3. **Admin-added questions.** Are "information only" questions acceptable, with a code change needed to make a
   question count in calculations? Recommended: yes.
4. **Condition builder depth.** Flat AND / OR plus one nesting level in the UI, with JSON for anything deeper?
   Recommended: yes.
5. **Document verification.** Who verifies a document: an admin, a Support Manager, or the partner's own team
   lead?
6. **"Other" loan type.** 9PAISA.pdf has no "Other" category (standalone BT, commercial property purchase).
   Should "Other" get Part 1's common questions only, or be removed from the chips?
7. **Golden run.** Approve one golden run, with its cost, before switching to `on`?

---

## 10. Acceptance

- All 16 categories in 9PAISA.pdf are published as editable templates.
- They replace the old questionnaires, and each category asks exactly the PDF's questions for its path.
- Common questions live in the library once and are reused.
- Profile, requirement and subcategory conditions work as data.
- No question is asked twice, and none is asked for the wrong profile.
- An admin edit appears in New Chat after publish, with no deploy.
- Old cases keep their version and answers.
- Form, chat and free text all fill the same case, and an extracted value can be edited before submit.
- Drafts resume.
- Document status is tracked, and verification is by staff only.
- Labels are available in English, Hindi and Marathi.
- A complete case reaches the existing assessment and the Bank Fit Score. The Bank Fit Score is computed in code,
  and no policy value is invented.
- With `QUESTION_TEMPLATES=off`, the full non-golden regression passes and New Chat behaves exactly as before.
