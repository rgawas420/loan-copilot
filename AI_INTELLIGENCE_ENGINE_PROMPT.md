# 9paisa Loan Copilot: AI Intelligence Layer (staged build prompt)

You are working in the existing 9paisa Loan Copilot repo (FastAPI + React, branch `byok`). Add three admin-controlled
capabilities on top of what already exists:

1. **Response Instructions**: admins control how answers are structured and presented.
2. **Answer validation**: every lender claim and figure in an answer is checked against what the app computed.
3. **Lender Preference Rules**: admins control the order of lenders, without ever changing who is eligible.

This is an upgrade, not a rebuild. Work one stage at a time. After each stage, stop and report what changed, the test
results and anything you found. Do not start the next stage until the user says so.

---

## 1. Rules that cannot be broken

**Accuracy**
- Preference never overrides eligibility. Ranking happens only inside an eligibility band, never across bands.
- Unknown stays unknown. A lender with no rule for a criterion is "not verified", never a pass, a fail or a score.
- Final figures come from the app's formula code, never from the model. No new formula engine, RAG system, lender
  database or AI provider layer.
- Approved does not mean verified. See the status rules in section 5.
- Admin instructions change presentation only. They cannot change a figure, an eligibility result, a restriction, a
  citation rule or a permission.

**Decision order** (when two things conflict, the higher one wins and the resolution is recorded in the trace):
1. Security and access controls
2. Verified facts, formula outputs, confirmed customer data
3. Eligibility and exclusions, then preference ranking
4. Admin response instructions
5. User preferences (language, length, format)

**Process**
- Do not run golden tests, golden seeds or the release gate without the user's explicit OK. They call the live LLM.
  A full 49-case run costs about Rs 420 and saves nothing if stopped early. Ordinary unit tests are fine.
- Do not deploy, change the server `.env`, or touch production data without the user's explicit OK.
- Do not commit unless asked. Leave unrelated working-tree changes alone (check `git status` first).
- Add no new LLM call to the answer path without asking first. Production has a Rs 50,000/month hard cap
  (`app/services/spend.py`), and partners are on a per-user token allowance. Prefer deterministic code.
- Every behaviour change sits behind a flag and is off by default. With the flag off, answers must be unchanged.

**Decisions the user already made: do not reopen or undo these**
- Document Chat does not search the knowledge base. It reads the attached files. One customer per Document Chat.
- File names and sources are shown to admins only. PDF exports stay without the sources section. Web links stay.
- Customer-case answers keep the approved 7-section layout, including the "UM codes" heading.
- The questionnaire case sheet stays separate from case memory.
- A conflicting typed value replaces the old one and the answer says so.
- Formulas are never marked Verified automatically. Lender facts are approved only by admins.
- DSCR, drawing power, builder funding and LRD 85%/90% decisions stay as recorded in `FORMULA_MASTERS_AUDIT.md` and
  `DOCUMENT_CHAT.md`.
- Answer monitoring: partner notice and acknowledgement stay; 90-day retention; no document contents copied; no chat
  data used to train models.
- Doc Chat follow-ups are hybrid: passages for specific questions, full structured data for whole-period figures.

---

## 2. What already exists: reuse it

| Need | Use this |
|---|---|
| New Chat (`mode="kb"`; this is also "Knowledge Base Chat", there is no second path) | `app/rag/chat.py` `stream()` / `run()` |
| Follow-ups on a recommendation (`mode="ask"`) | same, with `grounding.ASK_RULES` |
| Document Chat | `app/rag/doc_chat_answer.py` `answer_stream()` |
| Full recommendation | `app/rag/workflow.py` (LangGraph), `/api/recommend` |
| Case memory | `app/services/loan_cases.py`, `app/rag/case_memory.py` (tables `loan_cases`, `loan_case_facts`) |
| Question understanding | `evidence_router`, `followup`, `retrieval.understand`, `language`, `spelling`, `doc_route` |
| Retrieval | `app/rag/retrieval.py`, `rerank.py`, `localvectors.py`, `doc_chat_search.py` |
| Calculations | `formulas.py`, `formula_masters.py`, `calc_masters.py`, `doc_calc.py`, `eligibility.py`, `typed_calc.py` |
| Eligibility | `rules.py`, `lender_eligibility.py`, `policies.py`, `fact_programs.py` |
| Lender facts and history | `app/services/policy_facts.py` (`replaces`, effective dates, `source_type`), `fact_search.py` |
| Lender types | `app/services/institutions.py` (`type`, `type_checked`) |
| Checks on answers | `grounding.verify_figures`, `verify_contacts`, citation checks, `live_check.py`, `evidence.py`, `judge.py` |
| Answer states | `app/rag/states.py` |
| Traces and evaluation | `rag_debug.py` (`rag_traces`, `rag_golden`, `rag_eval_runs`), `answer_log.py`, `evals/` |
| Admin test bench | `app/api/rag_admin.py` (`chat.run(..., origin="test")`) |
| Audit | `accounts` `activity`, `kb_audit`, `billing_audit` |
| Provider failover and spend | `failover.py`, `spend.py`, `metering.py` |
| Database | `app/services/db.py` `connect()` (must work on SQLite and Postgres) |
| Admin UI | `frontend/src/components/AdminConsole.jsx` tab groups |

---

## 3. Constraints in this codebase

Check each of these yourself in Stage 0.

- **No single pipeline, and do not create one.** `chat.stream()` has many early exits, `answer_stream()` is a separate
  flow, and `workflow.py` is a third. Add a thin shared layer called at fixed seams. Do not move these flows.
- **Answers stream before they are checked.** Keep streaming. Corrections use the existing `replace` event.
- **Some answers are written by the app with no model** (banker table, `ask_answer`, noted details, clarifications,
  not-found). Response Instructions cannot reach them. List them in the admin UI as "fixed by the app".
- **Follow-ups parse earlier answer text.** `followup.read_table` looks for "Customer Profile" and `read_lenders` needs
  a heading containing "bankers" with `| # | Lender |` rows. A template that renames these breaks follow-ups silently.
  Treat these as protected anchors.
- **Document Chat reuses earlier answers** keyed on question, files and case version (`doc_chat_answer.py` near line
  361). Add the published rule version to that key, or admins will see old answers after publishing.
- **The main profile answer ranks lenders by RM availability**, not eligibility (`Profile.ranking_basis`). Module 3
  must change what is ordered here, not just add a sort elsewhere.
- **`Program` has no property-type or location field**, and `case_from_profile` passes neither, nor `legal_cat`.
  Commercial, agricultural or location-based restrictions cannot be expressed yet.
- **There are no tenants.** Isolation is per user (`owner` / `user_id`). `organisations` exists for billing seats only.
  The KB, facts and rules are global. Do not add `tenant_id`. Rules are platform-wide.
- **Roles are `user`, `admin`, `support_manager`.** Only `admin` manages rules.
- **The web and mobile apps are live clients.** Stream events and API responses may only gain fields.
- **In-process caches go stale** (`sources._admin_sites` did). Read the published rule version from the database.
- **Tests write to the real `var/doc_chat.db`** (`conftest` does not isolate it). Use unique ids and clean up.
- Known failures before this work: `test_billing::test_renewal_failed_payment_grace_and_expiry`, and the
  `test_products` seed test (reads the local DB). Confirm them at Stage 0 and do not count them as regressions.

---

## 4. Stages

### Stage 0: Confirm and baseline (no product code)
- Check sections 2 and 3 against the code and report anything that differs.
- Run the unit suite without golden tests and record the result.
- Report rule coverage: programs by loan type and lender from `fact_programs.rebuild(write=False)`, and approved facts
  by `source_type` and `by`. Give the local numbers and ask the user for the production ones.
- Ask the user to decide the four open engine findings (section 6), because Module 3 relies on them.
- Ask for permission for a golden baseline. Offer a gpt-5-mini judge to reduce cost.

**Done when:** the user has the report and has answered the questions in section 6.

### Stage 1: Shared turn context, in shadow mode
- Add a small package `app/intelligence/`. `TurnContext` holds chat type, intent, product, case id and version, rule
  versions applied, calculations used (formula id, inputs, result, assumptions), lender outcomes and verification status.
- Fill it at the seams in all three flows and save it in the existing trace (`rag_traces`) and Document Chat message
  `meta`. Save ids, versions and outcomes only: no document text.
- Flag: `AI_ENGINE=off|shadow|on` (default `off`). `shadow` records but changes nothing.

**Done when:** tests prove answers and events are identical with the flag off and in shadow mode.

### Stage 2: Rule store
- Add `ai_rules` and `ai_rule_versions` through `db.connect()`, one store for both `response` and `lender` rules.
- States: draft, published, inactive. Published versions are never edited. Rollback publishes an older version as a
  new version. Effective dates are supported.
- Admin API under `/api/admin/ai-rules`, admin-only: list, create, edit draft, validate, publish, deactivate, roll
  back, history. Every change goes to the audit log with actor, time, old and new version.
- Reject on save: unknown fields, conflicting priority with the same conditions, and anything failing the Stage 3
  lint. Publishing twice has no second effect.

**Done when:** API tests cover draft/publish/rollback, non-admin refusal, and concurrent publish.

### Stage 3: Response Instructions
- Match in a fixed order: chat type, product, intent, customer profile, explicit conditions. The most specific match
  wins, then priority, then newest version. Same inputs always give the same result.
- Intents come from a fixed catalogue mapped from the existing routers. No model call in matching. Embedding match may
  only suggest a rule to the admin while editing, never select one at answer time.
- Inject through the existing seams: `extra_rules` in `grounding.messages()`, and `_messages()` in
  `doc_chat_answer.py`. In New Chat, text goes after the system prompt. In Document Chat it goes under "RULES FOR THIS
  QUESTION", after the documents, so the provider's prompt cache keeps working. Either way it is labelled as
  presentation only and subordinate to the fixed rules.
- Lint on save: reject text that tries to change figures, drop citations, reveal sources or file names, promise
  approval, or rename protected anchors.
- Seed rules that reproduce today's layouts exactly, so publishing the seed changes nothing.
- Add the rule version to the Document Chat reuse key.

**Done when:** a seeded rule gives the same prompt as today; a test rule changes structure without changing any figure
or lender status; follow-ups still work after a template change.

### Stage 4: Eligibility bands and missing criteria
- One shared function returns, for each lender: **Eligible**, **Conditional** (deviation or missing customer detail),
  **Not verified** (no rule, or the rule is silent), or **Not eligible** (confirmed failure), with the reasons and policy
  date. Build it on `lender_eligibility.evaluate_lender`. Do not fork the rules.
- Add optional `Program` fields for property types and locations, read them through `fact_programs`, and pass the
  customer's values through `case_from_profile`. A blank field is never a pass or a fail.
- Apply the user's decisions on the open engine findings.

**Done when:** new boundary cases pass `tests/test_golden_coverage.py`, and existing programs give identical outcomes.

### Stage 5: Lender Preference Rules
- Conditions: product, employment type, property type, location, amount, credit score, income, tenure, lender type.
- Action: an ordered list of lender types and/or named lenders. Applied only inside a band. Bands always appear in the
  order Eligible, Conditional, Not verified, Not eligible.
- No numeric weights in this version. A weight on an unknown factor is an invented score.
- Payout must not be a ranking factor unless the user says otherwise.
- Lender type comes from `institutions`. Where `type_checked` is false, the lender is unclassified, not assumed.
- Wire into the profile answer, `doc_lenders`, and `workflow.py`. The explanation names the rule version, and states
  plainly when an order comes from a 9paisa preference and not from the lender's terms.

**Done when:** a randomised test shows no preference rule can move a lender across a band or change a lender's status,
and all three flows return the same order for the same case.

### Stage 6: Answer validation
- Extend the existing checks, do not replace them. Add a deterministic lender check: any lender status, rate, LTV,
  FOIR or tenure in the answer must match the Stage 4 result or an approved fact.
- Bring Document Chat up to New Chat's level where it costs no new model call. It runs `verify_figures` only, not
  `live_check`. Ask before adding `live_check` there (it is an extra LLM call).
- Map results to one status using `states.py`: **Verified**, **Conditional / Requires Confirmation**, **Insufficient
  Evidence**, **Not Verified**. The status leads; the existing confidence card stays secondary and must not stand in
  for evidence.
- Failures use the existing single-rewrite path, then fall back to the app's own section. Never show an unchecked
  lender claim as verified.

**Done when:** tests with invented rates, wrong lender status and altered figures are all caught, on both chats.

### Stage 7: Admin Console
- New group "AI Intelligence" in `AdminConsole.jsx`: Response Instructions, Lender Preferences, Playground. Reuse Answer
  quality and RAG quality for metrics. Add only the missing counts: rule conflicts, validation failures, unverified use.
- Playground: synthetic details only. Runs a draft against the published version and shows both side by side: evidence,
  calculations, bands, order, rule versions. It must write nothing to case memory, usage allowance, answer log or partner
  data, and must not open partner documents. Spend still counts against the cap, so show the cost before each run.
- Follow the existing admin console layout, light and dark themes, and mobile behaviour.

**Done when:** checked in a browser, including a publish, a rollback and a before/after comparison.

### Stage 8: Hardening and release plan
- Tests across users (not tenants): no access to another user's cases, documents or chats through any new path; non-admin
  refusal on every new endpoint; restricted source and file-name leakage; prompt injection in KB passages, uploaded
  documents, web pages and admin instruction text.
- Update `README.md`, `DOCUMENT_CHAT.md`, and add an admin guide for the new tabs.
- Write the rollout plan: flag order, migration notes, backup, rollback, what to watch. Then ask before any golden run
  or deploy.

**Done when:** unit suite passes, the user has decided on golden and deployment.

---

## 5. Verification status

Do not call a value "Verified" just because it is approved.

- **Verified**: approved, in force, and from an official lender or regulator source or an approved policy document.
  A rate sheet counts as a policy document only when it is the lender's own (user's decision, 2026-11-06).
- **Conditional / Requires Confirmation**: approved but from a weaker source (pasted flyers, chat history, unknown
  `source_type`), stale, pending change, or `missing_since` set.
- **Insufficient Evidence**: part of the answer is supported and part is not.
- **Not Verified**: no approved value. Say so, and never fill the gap.

Keep the existing wording rules: indicative only, no promise of approval, no invented banker contacts.

---

## 6. Decisions

Decided by the user on 2026-11-06: all six as recommended (the answer in brackets).

1. **Scope of rules:** platform-wide, or per organisation? [platform-wide]
2. **Meaning of Verified:** does section 5 stand? This will downgrade many approved facts that came from chat history.
   [yes]
3. **Lender order:** may the partner-facing lender table change from RM-availability order to band then preference,
   behind the flag? [yes, RM details stay]
4. **Payout in ranking:** keep it out? [yes]
5. **Golden budget:** approve a baseline before Stage 1 and a run before release, and with which judge?
   [baseline with gpt-5-mini judge]
6. **Open engine findings:** LTV rounding (80.3% shown as 80%), very high salary getting Strong Match, loan amount 0,
   age at maturity against current age. [fix the first three; the credit team rules on age]

---

## 7. Final acceptance

- With `AI_ENGINE=off`, the app behaves as it does today.
- New Chat, recommendations and Document Chat all use the same rule store, bands and status labels.
- Preference changes order only inside a band. Unknown policies are never filled in.
- Instructions change presentation only, and follow-ups survive template changes.
- Calculations in answers trace to a formula id, inputs and result.
- Admins can draft, test, publish and roll back without a code change, and every change is audited.
- User isolation, admin-only sources and PDF restrictions are unchanged.
- Unit suite passes apart from the recorded known failures. The golden result is reported against the new baseline,
  or stated as not run.
