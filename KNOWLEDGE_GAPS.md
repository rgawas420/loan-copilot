# Knowledge gaps: guide and release plan

When the app has no usable policy for a lender, it now says so plainly instead of guessing. Every lender result
carries one of eight status codes. Missing, outdated, conflicting or unreadable policy is never shown as a rejection.
The partner gets one targeted question and one next step. Each gap is recorded (names only, never customer values)
so the team can close it: through a verification request to the lender's RM, a knowledge-base or policy task, or a
check of why the document was not found.

Everything sits behind one switch, `KNOWLEDGE_GAPS`, which starts `off`. With it off the app behaves exactly as
before: nothing is recorded, shown or sent.

**Nothing here is in production yet.** The build plan is [KNOWLEDGE_GAPS_PROMPT.md](KNOWLEDGE_GAPS_PROMPT.md). The
audit, with the owner's 14 decisions (all accepted on 2026-12-10), is
[KNOWLEDGE_GAPS_AUDIT.md](KNOWLEDGE_GAPS_AUDIT.md), section 9.

## 1. The switch

| `.env` key | Values | Meaning |
|---|---|---|
| `KNOWLEDGE_GAPS` | `off` (default) | Nothing is collected or shown. All `/api/admin/kg/*` routes return 404. |
| | `admin` | Gaps are recorded from every account's answers. Only admins see the status codes, the next-step card, the compact comparison and the Knowledge gaps screens. |
| | `on` | Everyone sees the card and the compact comparison. Admins and Support Managers work verification requests. |

The status codes are always worked out, beside today's fields. Old clients (the mobile app, PDFs, voice) keep
reading `status`, `outcome` and `band` unchanged (decision 2).

## 2. The eight lender statuses

Code: [app/intelligence/lender_status.py](app/intelligence/lender_status.py). Each code combines what the app knows
about the lender's policy (coverage) with what the rules engine found (evaluation).

| Code | Shown as | When |
|---|---|---|
| `STRONG_MATCH` | Strong match | Every condition in a current, verified policy is met. Not a sanction. |
| `POSSIBLE_MATCH` | Possible match | No condition fails; one needs the lender's approval as a deviation. |
| `MORE_INFORMATION_REQUIRED` | More information required | Nothing fails yet, but a customer detail is missing, or the case needs a condition the policy does not state. |
| `DOES_NOT_MATCH` | Does not match | A rule in a current, verified, non-sample policy fails. Every failed rule counts as mandatory (decision 5). |
| `POLICY_NOT_AVAILABLE` | Policy not available | No rules for this lender and loan type, or only sample rules. Never a rejection. |
| `POLICY_OUTDATED` | Policy outdated | Last verified more than `POLICY_STALE_DAYS` ago, a hand-written policy with no date, or only expired facts. Never a match; a failed rule only means "to confirm" (decision 4). |
| `POLICY_CONFLICT` | Policy conflict | Two approved facts disagree, so that rule is left out. A failure of a rule that is not in conflict is still `DOES_NOT_MATCH` (decision 6). |
| `RETRIEVAL_FAILURE` | Could not be read | The lender's policy file or facts could not be read. Kept apart from missing policy (decision 3). |

A lender's code is never more positive than the band shown beside it: a "Conditional" band is at best
`MORE_INFORMATION_REQUIRED`.

## 3. What partners see (`on`, or admins with `admin`)

- **Next-step card** under a New Chat customer-case answer and on the questionnaire result
  ([app/intelligence/next_action.py](app/intelligence/next_action.py)). It shows:
  - why no lender can be recommended yet (only when none is a strong or possible match);
  - **one** question: the customer detail most lenders' rules still need, never one the case already holds or one
    the customer said they do not know. "Answer this" puts its label in the composer. The case is kept, so nothing
    is typed twice;
  - one next step, such as confirming named lenders' criteria with their RM in the city;
  - folded: what the case already holds (detail names only), lenders checked on a verified policy, lenders not
    concluded and why, and other details that would help.
- **Compact lender comparison** (BANK_COMPARE=on), in the New Chat answer and the questionnaire result. Columns:
  `# | Lender | Fit | Status | Next step`, with the RM and UM code columns when known. A row opens to show that
  lender's values, with one grouped "Not in policy data" line instead of one cell per column.
- **Hindi and Marathi** (MULTILINGUAL=on): the card's text comes from the catalogue
  [app/assets/language/strings.json](app/assets/language/strings.json) (41 entries, status `draft` until reviewed,
  like the rest of the catalogue). The screen's labels are in `frontend/src/i18n/hi.js` and `mr.js`. Lender names,
  figures and the "Answer this" prefill stay as they are. The questionnaire result screen itself has never been
  translated and stays English.

## 4. Gap records

Code: [app/services/knowledge_gaps.py](app/services/knowledge_gaps.py). Tables: `kg_gaps` (one per gap type, lender,
loan type and set of policy fields) and `kg_gap_hits` (each time it was met).

| Gap type | Written when |
|---|---|
| `LENDER_POLICY_MISSING` | A lender in a New Chat case, a questionnaire result or Document Chat has no usable rules (including sample rules), or its rules never mention the property in the case; or a New Chat search ran and the knowledge base holds no policy document for that lender's product. |
| `POLICY_OUTDATED` / `POLICY_CONFLICT` | The lender's status says so. A conflict also opens a verification request automatically (decision 6). |
| `RETRIEVAL_FAILURE` | The lender's policy file could not be read, or a New Chat search failed (so "not found" is unknown). |
| `CUSTOMER_DATA_MISSING` | The lenders' rules need customer details that were not given (per loan type). |
| `SOURCE_VERIFICATION_REQUIRED` | A New Chat answer had figures that could not be matched to the sources (the count only: the figures may be the customer's). |

Privacy (decision 10): a hit keeps the lender, loan type, city or district as typed, customer **field names** and the
conversation id. It never keeps customer values or chat text. Hits are deleted with the answer-monitoring retention
sweep. An account's hits are deleted when the account is deleted. Recording does not depend on answer monitoring
being on.

A gap that was resolved and is met again opens again by itself.

## 5. Verification requests (Admin console and Support desk › Verification requests)

Code: [app/services/verification_requests.py](app/services/verification_requests.py). A request asks a lender's RM to
confirm the missing policy fields, and keeps the reply and the evidence.

```
PENDING -> UNDER_REVIEW -> EVIDENCE_RECEIVED -> ADMIN_VERIFICATION -> VERIFIED -> PUBLISHED
                 \______ NEEDS_MORE_INFORMATION ______/                 (REJECTED, EXPIRED from open states)
```

- Admins and Support Managers create a request, assign it, record the RM's reply and upload evidence (PDF, Excel,
  Word), then send it for admin verification. Only admins verify, publish, reject or expire (decision 9).
- **Publishing never takes the RM's reply as policy.** A request can be published only through an approval that
  already exists:
  - approved policy facts for that lender (Admin › Policies and audit, then the facts import and approve), or
  - a Knowledge Base upload approved through the KB import approval.

  Publishing resolves the request's gaps. Rejecting or expiring a request reopens them.
- A request nobody has moved for 60 days expires.
- Every change and every opening of an evidence file is in the activity log.

## 6. Dashboard and conversion (Admin console › Knowledge gaps, admins only)

Code: [app/services/kg_dashboard.py](app/services/kg_dashboard.py).

- **Dashboard:**
  - tiles: knowledge gaps (open), verification requested, under review (waiting for an admin), resolved
    (requests published), retrieval failures, outdated policies, conflicting facts;
  - the most-met missing lender policies;
  - coverage by loan type;
  - for open gaps already checked, how many have each "why it is missing" result.

  Filters: lender, loan type, location, gap type, status.
- **Gaps:** the list with a "Why" column. A gap opens to show where it was met, what it was turned into, and the
  "Why is it missing?" check (section 7). From there an admin can:
  - turn it into a **Knowledge-base task** or a **Policy task** (Answer quality tasks);
  - download a **Policy facts CSV to fill** (one row per missing field, values blank; imported rows still wait for
    approval);
  - create a **Retrieval test** (a RAG golden test saved inactive until an admin adds the expected document and
    answer);
  - download a **Rules golden case draft**: YAML with `pending_review: true` and the expected `lender_status_code`,
    to paste into `evals/golden_cases.yaml` after review. The app never writes to the repository;
  - **Ask the lender's RM** (opens a verification request);
  - mark it resolved, dismiss it (a note is required) or reopen it.

## 7. Why is it missing? (retrieval diagnosis)

Code: [app/services/kg_diagnosis.py](app/services/kg_diagnosis.py). The check makes no AI call. It works through
these steps:

1. **Structured rules:** does the lender have rules or approved facts for the loan type? Pending facts mean an
   ingestion problem; expired facts mean outdated.
2. **Document in the knowledge base:** is there one tagged with the lender, or naming it in its path?
3. **Lender and loan type:** are the tag and the product right?
4. **Version in force:** is there an ACTIVE version whose dates cover today?
5. **Indexed:** has the file been indexed into searchable chunks?
6. **Search:** does the normal search (`retrieval.retrieve`, no LLM) find it for this lender and loan type?

The steps give one result, saved on the gap, with the next step:

| Result | Meaning |
|---|---|
| Genuinely missing | No document or rules for this lender and loan type: get the policy (Ask the lender's RM). |
| Ingestion problem | The document is there but a tag, version, index or the rules extraction is missing. If every step passes but there are still no rules, the rules were never extracted as policy facts (decision 3). |
| Retrieval problem | The document is indexed but the search does not find it: make a retrieval test. |
| Outdated | Only expired facts or an old version. |
| Covered now | Rules now exist: resolve the gap. |
| Not a knowledge-base gap | A customer detail or an answer check, not a missing document. |

A search that cannot run is shown as "unknown", not as a retrieval problem.

## 8. Tests

| What | Where | Model calls |
|---|---|---|
| Status model, acceptance 1, 2, 4, 5, 6 | `tests/test_lender_status.py` | none |
| Gap records and privacy | `tests/test_knowledge_gaps.py` | none |
| Next step, one question, acceptance 3 and 10, Hindi / Marathi | `tests/test_next_action.py` | none |
| Compact comparison | `tests/test_bank_compare.py` | none |
| Verification requests, acceptance 7 and 8 | `tests/test_verification_requests.py` | none |
| Dashboard and conversion | `tests/test_kg_dashboard.py` | none |
| Retrieval diagnosis | `tests/test_kg_diagnosis.py` | none |
| **Golden status cases** (15 cases, all 8 codes) | `evals/golden_status_cases.yaml`, `tests/test_golden_status_cases.py`, policies in `tests/fixtures/policies_status` | none |
| Browser: requests, dashboard, diagnosis, 390 px | `tests/e2e/test_e2e_knowledge_gaps.py` | fake model |
| Before / after screenshots | `python scripts/kg_screenshots.py [folder]` | fake model |

**Rules regression after a policy change** (decision 7, standing permission):
[app/services/rules_regression.py](app/services/rules_regression.py) runs three files in the background, with no
model calls and no cost:
- `tests/test_golden_cases.py`
- `tests/test_golden_coverage.py`
- `tests/test_golden_status_cases.py`

It runs when admins approve policy facts and when a request is published. The latest runs are listed on the
Knowledge gaps screen. The golden runs that call the model (the RAG golden tests, the Document Chat golden tests,
the golden seed, the release gate) still need asking each time.

The golden status cases use their own fictitious lenders:
- Verified Bank: current, verified policy.
- Outdated Bank: no verification date.
- Conflict Bank: approved facts disagree on FOIR.
- Sample Bank: sample rules.
- Broken Bank: unreadable file.
- Nobody Bank: no policy at all.

Mixing these lenders into the sample policies would change the top lender of the 201 existing cases. In
`check()` (evals/run_evals.py), the `lender_status_code` expectation reads the lender's best program. For a lender
with no rules for the loan type it reads what the app shows for such a lender. A lender that has rules but was not
checked, because the questionnaire stopped to ask for a mandatory detail, has no code (`null`).

## 9. Release steps

1. Deploy with `KNOWLEDGE_GAPS=off`. Nothing changes for anyone.
2. Set `KNOWLEDGE_GAPS=admin`. Gaps are recorded from every account, and admins see the card, the compact comparison
   and the Knowledge gaps screens. Check:
   - real New Chat customer cases, where the card needs a real model to read the profile;
   - the Hindi and Marathi card with MULTILINGUAL on;
   - the dashboard after a few days of traffic.
3. Review the 41 draft Hindi / Marathi entries with the rest of the catalogue.
4. Work the most-met gaps: verification requests to the RMs, facts CSVs, and "Why is it missing?" on each.
5. Set `KNOWLEDGE_GAPS=on`. Partners see the card and the compact comparison; Support Managers work requests.

Rolling back is setting the switch back. The gap tables stay, and nothing reads them while the switch is off.

## 10. Known limits

- **Top lender for outdated policies.** The old top-lender pick (`status`, `top_lender`) is unchanged
  (decision 2), so it can still name a lender whose policy is outdated: its old label still says "Strong Match".
  That row's code says `POLICY_OUTDATED`, and the card does not count it as a recommendation. Golden status cases
  ks-02 and ks-06 record this. Changing the pick would change answers for every partner; it needs a decision of its
  own.
- **Sample lenders.** With only the sample lenders (local and test servers), every lender is "policy not available".
  The old "best fit under the structured rules" line can then sit above a card saying no lender can be recommended
  yet. Production has no sample lenders.
- **New Chat card in tests.** The New Chat card needs the customer profile read by a model, so the fake model of
  the browser tests cannot show it. The questionnaire result shows the same card.
- **Request answering.** RMs do not answer requests themselves. An approved Banking Partner answering in the portal
  is for a later stage (decision 8b).
