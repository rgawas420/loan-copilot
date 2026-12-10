# Knowledge Gaps: Stage 0 audit

Audit of KNOWLEDGE_GAPS_PROMPT.md against the code on branch byok (last commit 04698c3), 2026-12-10. Nothing was
changed. Section 9 lists the decisions needed before Stage 1; section 10 the stages proposed.

## 1. What matters most

1. **The safety rule the prompt asks for is already the app's rule, but it is applied unevenly.** The rules engine,
   bands and screening already say "missing policy is never a rejection" (app/rag/lender_eligibility.py,
   app/intelligence/bands.py, app/services/screening.py). What is missing is one shared status model: there are six
   status vocabularies today (section 3), and two of them mix up "a customer detail is missing" with "the lender
   needs a deviation".
2. **Most lenders have no structured rules.** Locally, data/policies/approved_facts.yaml covers 4 lenders (DBS Bank,
   Equitas SFB, ICICI Bank, Jio Finance; 7 programs) of the 106 in entities.BANKS. Production may have more approved
   facts, but most lenders will be POLICY_NOT_AVAILABLE for most cases. So the value of this work is mostly
   Phases 4-7 (next action, gap records, verification requests), not the status names.
3. **About half the prompt already exists in some form** (section 2). Building it as written would duplicate
   tables and workflows, which the prompt itself forbids. The plan reuses them.
4. **"RETRIEVAL_FAILURE" does not fit lender statuses.** Lender statuses come from structured rules, not from a
   search. New Chat already has RETRIEVAL_FAILURE as an answer state (app/rag/states.py): the search failed, so
   "not found" could not be established. For a lender, the useful split is different: *rules not loaded but the
   lender's document is in the knowledge base* (an ingestion gap) versus *nothing at all* (decision 3).
5. **Golden tests need your permission** (standing rule). The rules golden cases (evals/golden_cases.yaml, 201
   cases, tests/test_golden_cases.py) assert the current status names in 191 places, so a rename touches them.

## 2. What already exists, per phase

| Phase | Existing code | Gap |
|---|---|---|
| 2 Statuses | rules.py: program status Strong Match / Possible - Credit Check Required / Not Suitable. lender_eligibility.py: eligible, credit_check, not_eligible, missing_input, policy_unavailable. bands.py: Eligible / Conditional / Not verified / Not eligible | No single model; outdated policy is only a warning; conflict is not a status |
| 3 Gaps | states.py KNOWLEDGE_BASE_GAP and RETRIEVAL_FAILURE (chat answers); answer_log.py records answers with `not_found`, groups unanswered questions (group_key), `quality_tasks` (kinds kb, policy) and `answer_gap_fixed`; redaction of personal data | Records exist only when answer monitoring is on and the partner acknowledged the notice; no per-lender gap record with missing fields |
| 4 Next action | bank_compare.missing_details(): details the rules could not check, ranked by how many lenders need them and the points they add; checklist.py (21 points); questionnaire (all mandatory, never re-asks); case memory (New Chat keeps the case) | No "ask the most important one first" step; the answer lists everything |
| 5 Comparison | bank_compare.build()/table(): app-built markdown table, 8-9 columns, "Not in policy data" per empty cell; ResultView.jsx (questionnaire result); fit_score.py; "Show all lenders" | Wide table, repeated "Not in policy data", no expandable detail |
| 6 Verification | banker_portal.py: a Banking Partner's policy update waits for an admin, KB is a separate click; kb_staging / KB import approval; policy_facts pending -> approved; Data Quality "policy gaps" list; banker_directory RMs | No request record that ties "this lender, these fields" to an owner and a response |
| 7 Dashboard | Admin › Answer quality (overview, unanswered groups, tasks, golden conversion: answer_quality.py `/golden`); Feedback queue lifecycle with fix type golden_added (feedback.py); Data Quality policy-gap and checklist-coverage CSVs; lender_eligibility.coverage() | No knowledge-gap view by lender / loan type / location / gap type |
| 8 Retrieval | rag_debug.py: per-answer traces (scores, kept/dropped), diagnosis that walks extraction -> chunking -> retrieval -> filters -> rerank -> context -> generation; KB golden tests | Diagnosis needs an expected document; nothing runs it for a lender gap |
| 9 Safety | Rules engine decides; validator.py checks the model's words against the bands; source_policy (sources admin-only); rm_contacts feature PARTNER_ONLY; fact_programs refuses ambiguous facts | Already in line; keep |
| 10 Tests | tests/test_golden_cases.py (rules, no LLM), test_golden_coverage.py, rag_debug golden (LLM), unit/integration/e2e suites | Status rename affects 191 golden expectations |

## 3. Where every lender status shown today comes from

| Where shown | Source | Values |
|---|---|---|
| Questionnaire result (ResultView.jsx, PDF) | rules.py `evaluate()` line ~668 | Strong Match; Possible - Credit Check Required (**any deviation OR unknown**); Not Suitable |
| New Chat profile answers, banker table | lender_eligibility.evaluate_lender() LABELS | Policy Match; Conditional Match; Not Suitable; Unverified - a detail is missing; Unverified - rules not loaded |
| AI engine ordering, playground | bands.py | Eligible; Conditional (**deviation OR missing detail**); Not verified; Not eligible |
| Bank comparison table / fit score | bank_compare.py, fit_score.py | band + score; "Policy not loaded"; cell "Not in policy data" |
| No-lender message | bank_recommend.py line ~130 | "No lender can be recommended on the rules loaded in the app" |
| Lender Rules screening | screening.classify() | Not shown; Credit deviation confirmation required; Verification required; Screening option |
| Checklist | checklist.py | ... "Lender rule not loaded" |
| Document Chat lenders | doc_lenders.py | "rules are not loaded (nothing concluded about them)" |
| Model-text check | validator.py regex per band | words such as unverified / not loaded |
| Voice | speech_text._KEEP | keeps "lender rule not loaded", "Unverified" when shortening |

Two accuracy findings:
- **A missing customer detail and a lender deviation get the same status** in rules.py and bands.py. The prompt's
  MORE_INFORMATION_REQUIRED vs POSSIBLE_MATCH split fixes exactly this.
- **An outdated policy can give Strong Match.** rules.py adds a WARN "Policy freshness" (policy_last_verified older
  than POLICY_STALE_DAYS) and the status is unchanged. The prompt says it must not.

Customer facts vs lender policy: the case (questionnaire / chat profile / case memory) holds customer facts; lender
policy comes only from data/policies (hand-written YAML) and approved policy_facts (fact_programs.py); Document Chat
extracts document facts separately (doc_chat_*). bank_compare marks each cell's origin (lender rule, approved fact,
verified parameter). There is no "assumption" category today because the engine never assumes.

## 4. Outdated and conflicting policy today

- policy_facts has effective_from / effective_until and status EXPIRED (never used once expired), plus
  `_conflicts()` which lists two values for one fact in the passage the RAG reads.
- fact_programs.py skips a fact with two different values for the same customers ("the report says so"), so a
  conflict silently means "no rule" today: the lender shows as not loaded, not as POLICY_CONFLICT.
- bank_compare shows two approved values for one cell, both marked to confirm.
- Hand-written programs carry policy_last_verified; rules.py warns past POLICY_STALE_DAYS.

## 5. Gap records: what to reuse, and privacy

- answer_log already stores a redacted record with not_found, state, loan type and lenders, but only with answer
  monitoring on and the partner's acknowledgement, and it is per answer, not per lender. A lender-gap record is a
  different thing: lender + loan type + missing policy fields, counted.
- Proposed: a new table pair, deduplicated: `kg_gaps` (one row per lender + loan type + gap type + field set, with
  counts, first/last seen, resolution status) and `kg_gap_hits` (each occurrence: time, district / city only, the
  conversation id, customer fields still missing as field *names*, retrieval status). No customer values, names or
  contact details are stored. Hits deleted after the answer-monitoring retention period (default 90 days).
- Opening the conversation stays owner-only; admins see the id and the redacted answer_log row when there is one.

## 6. Verification requests: who is the RM

- banker_directory RMs are contact records, not app users. Approved Banking Partners are app users with a portal
  that already sends policy files to admins (banker_portal.py).
- RM contacts are a partner feature (permissions "rm_contacts": PARTNER_ONLY); customers never see them. A request
  should show the RM's contact to staff only, and a Banking Partner should see only requests for their own lender.
- The prompt's states fit, with one change proposed: PUBLISHED is not a separate data store but the existing
  approval step (approve policy facts -> fact_programs rebuilds rules; or add to KB through the approval that
  exists), recorded on the request. An RM response never changes policy by itself.

## 7. Regression tests on policy change (acceptance 8)

- rag_debug golden tests already run automatically when documents or configuration change, and they call the LLM.
- The rules golden cases need no LLM and run in seconds; running them (plus test_golden_coverage) automatically
  when facts are approved would catch a new rule that breaks a case. This is a golden run, so it needs decision 7.

## 8. Risks

- Renaming statuses everywhere at once would break the mobile app, PDFs, voice and 191 golden expectations. Keep
  the current fields and labels, add a `status_code` field, switch display labels behind the switch.
- "Mandatory rule": the rules engine has no mandatory/optional split; every FAIL is a hard check and deviations are
  DEV. Treat every FAIL on a current rule as mandatory (decision 5).
- Hindi / Marathi labels for every new status and message (MULTILINGUAL is on in production).
- Size: about the size of the Lender Rules plan (8 stages).

## 9. Decisions for the user

1. **Switch.** New setting KNOWLEDGE_GAPS = off / admin / on, default off, like the other plans.
   *Recommended: yes.*
2. **Status codes.** Add the 8 codes as a new `status_code` on each lender result and keep today's fields and
   labels for old clients; new labels shown only with the switch on. *Recommended: yes.*
3. **RETRIEVAL_FAILURE for a lender.** Use it only when a read actually failed (rules file, facts database, KB
   search error), as states.py does. Add a gap reason "document in the KB, rules not extracted" under
   POLICY_NOT_AVAILABLE so ingestion gaps are visible. *Recommended: yes.*
4. **Outdated policy.** A program past POLICY_STALE_DAYS (or with only expired facts) gets POLICY_OUTDATED, never
   STRONG_MATCH, and a failed check on it is shown as "to confirm", not DOES_NOT_MATCH. *Recommended: yes.*
5. **DOES_NOT_MATCH.** Only a FAIL on a current, non-sample rule; every FAIL counts as mandatory (no
   mandatory/optional split is added). *Recommended: yes.*
6. **Conflict.** Two approved values for the same fact and customers make the lender POLICY_CONFLICT (today it
   silently becomes "not loaded") and open a verification request automatically. *Recommended: yes.*
7. **Regression on policy change.** Run the rules golden cases + coverage automatically after facts are approved
   or a request is published (no LLM, no cost); leave the LLM golden runs as they are. This is a standing
   permission for that one suite. *Recommended: yes, if you allow it.*
8. **Who answers a request.** (a) an internal owner records the RM's reply and evidence; (b) an approved Banking
   Partner of that lender can also answer in the portal. *Recommended: (a) first, (b) in a later stage.*
9. **Who can create and publish.** Create / assign / record: admins and Support Managers. Verify and publish:
   admins only. *Recommended: yes.*
10. **Gap records privacy.** Store lender, loan type, district / city, field names and the conversation id only;
    never customer values; delete hits after the answer-monitoring retention period. Recording does not depend on
    answer monitoring being on (it holds no chat text). *Recommended: yes.*
11. **Targeted question.** Ask one question: the top of bank_compare.missing_details() not already in the case;
    show the rest folded under "Other details that would help". *Recommended: yes.*
12. **Comparison layout.** Compact rows (lender, coverage, evaluation, one-line next action) with an expandable
    detail; columns with no value for any shown lender are dropped; "Not in policy data" becomes one grouped line
    per lender. Applies to the New Chat answer table and the questionnaire result. *Recommended: yes.*
13. **Golden suite expansion.** Add realistic rules cases for the new statuses (missing policy, outdated,
    conflict, missing customer detail, verified failure) to evals/golden_cases.yaml, and run that suite while
    building with your permission each time (or decision 7's standing one). *Recommended: yes.*
14. **Screenshots.** Before/after screenshots by script (desktop + 390 px) of the New Chat answer, questionnaire
    result and the two admin screens. *Recommended: yes.*

### 9a. Decisions taken (2026-12-10)

The user accepted all 14 recommendations. Decision 7 is a standing permission to run the rules golden suite
(tests/test_golden_cases.py, tests/test_golden_coverage.py: rules engine, no LLM) automatically after policy changes
and while building this plan. LLM golden runs (rag_debug golden, Document Chat golden, golden seed, the release gate)
still need the user's permission each time.

## 10. Stages proposed

0. This audit.
1. Status model: status_code, coverage status (verified / outdated / conflict / not available / read failed) and
   evaluation status (match / possible / more information / does not match / not evaluated); the more-information
   vs deviation split; outdated and conflict rules. Old fields unchanged. Unit tests for acceptance 1, 2, 4, 5, 6.
2. Gap detection and records: kg_gaps / kg_gap_hits, written from the rules results, Document Chat lenders and New
   Chat KB gaps; dedupe; retention sweep; privacy tests.
3. Smart next action: what we know / what is missing / why no recommendation / one question / next action, in
   New Chat answers and the questionnaire result; case kept; acceptance 3 and 10.
4. Compact lender comparison and expandable detail (ResultView, New Chat table, PDF), mobile 390 px.
5. Verification requests: table, states, assign, record RM response, evidence upload, publish through the existing
   approvals; audit events; Support Manager masking.
6. Knowledge gap dashboard and conversion (to KB task, policy facts, retrieval test, golden case draft).
7. Retrieval diagnosis per gap: document present? lender / loan-type mapping? version and dates? scores and
   passages (rag_debug); result "ingestion / retrieval / genuinely missing" on the gap.
8. Hindi / Marathi, guide KNOWLEDGE_GAPS.md, golden cases, e2e, screenshots, full non-golden run.

Nothing is deployed without your approval.
