# Improve 9paisa: Missing Knowledge Base Handling and Smart User Experience

(Prompt as given by the user on 2026-12-10. Stage 0 audit: KNOWLEDGE_GAPS_AUDIT.md.)

## Objective

Improve the existing 9paisa RAG-based lender recommendation and loan eligibility experience.

The current application displays messages such as:
- Not verified
- Not in policy data
- No lender can be recommended
- Policy not loaded

Although these messages may be technically correct, they do not guide users toward the next useful action.

Build a comprehensive Knowledge Gap Handling and Smart Next Action System without compromising lender-policy accuracy.

## Phase 1: Audit the Existing Application

Before modifying anything:

1. Inspect the complete existing repository.
2. Understand the current RAG pipeline, retrieval, lender database, policy rules, eligibility engine, document ingestion and frontend.
3. Identify how missing lender policy is currently represented.
4. Identify how the application distinguishes customer information from lender policy.
5. Inspect the existing admin console and feedback workflows.
6. Identify the source of every lender status displayed in the UI.
7. Preserve existing APIs and functionality wherever possible.

Do not assume the framework, database schema, models or architecture.

## Phase 2: Implement Standard Lender Statuses

Introduce clear statuses:

- STRONG_MATCH
- POSSIBLE_MATCH
- MORE_INFORMATION_REQUIRED
- POLICY_NOT_AVAILABLE
- RETRIEVAL_FAILURE
- POLICY_OUTDATED
- POLICY_CONFLICT
- DOES_NOT_MATCH

Important:
- Missing policy must never mean ineligible.
- Unavailable information must never be interpreted as a failed rule.
- A lender can be marked DOES_NOT_MATCH only when a verified mandatory rule demonstrably fails.
- A lender must not receive STRONG_MATCH unless all applicable mandatory conditions are supported by current verified policy.

## Phase 3: Intelligent Knowledge Gap Detection

When RAG cannot produce sufficient evidence, identify the exact missing fields.

Classify gaps into:

1. CUSTOMER_DATA_MISSING
2. LENDER_POLICY_MISSING
3. RETRIEVAL_FAILURE
4. POLICY_OUTDATED
5. POLICY_CONFLICT
6. SOURCE_VERIFICATION_REQUIRED

Generate structured gap records containing:
- Loan category
- Lender
- Customer location
- Missing policy fields
- Customer fields still required
- Source documents retrieved
- Retrieval status
- Reason for the gap
- Conversation reference
- Created date
- Resolution status

Never invent missing lender criteria.

## Phase 4: Smart Customer Experience

Instead of only displaying an error or no-match message:

1. Explain what the system knows.
2. Explain what information is missing.
3. Ask only the most important missing customer question first.
4. Show which lenders have verified policies and which do not.
5. Explain why a recommendation cannot yet be made.
6. Give the user a clear next action.
7. Preserve the customer case so the user does not need to enter information again.

Support targeted questions such as:
- What are the customer's existing EMIs?
- What is the employer category?
- What is the monthly net salary?
- What is the customer's employment duration?

Do not ask questions for information already available in the case.

## Phase 5: Lender Comparison UI

Replace the current oversized table with a compact responsive lender comparison.

Display:
- Lender name
- Policy coverage status
- Eligibility evaluation status
- Verified conditions
- Missing conditions
- Failed verified conditions
- Recommended next action

Provide an expandable lender detail view with:
- Policy source
- Document name
- Effective date
- Last verification date
- Evidence references
- Conditions passed
- Conditions failed
- Conditions not evaluated

Do not show 'Not in policy data' repeatedly in every column. Group missing information into a readable explanation.

## Phase 6: RM Policy Verification Workflow

Build an internal Lender Policy Verification Request module.

Allow authorized employees to:
- Create a request for a lender and loan category.
- Specify missing policy fields.
- Add relevant customer-case context with appropriate privacy controls.
- Assign a relationship manager or internal owner.
- Record RM responses.
- Upload supporting evidence.
- Track verification status.

Workflow:

PENDING → UNDER_REVIEW → EVIDENCE_RECEIVED → ADMIN_VERIFICATION → VERIFIED → PUBLISHED

Also support:
- REJECTED
- NEEDS_MORE_INFORMATION
- EXPIRED

An RM response must not automatically become verified policy.

Only authorized administrators or policy reviewers can approve and publish policy data.

## Phase 7: Admin Knowledge Gap Dashboard

Create a dashboard showing:
- Total knowledge gaps
- Pending verification
- Under review
- Resolved
- Most frequently missing lender policies
- Loan categories with insufficient coverage
- Retrieval failures
- Outdated policies
- Conflicting policy facts

Allow filtering by lender, loan category, location, gap type and status.

Add a feedback workflow to convert resolved gaps into:
- Verified knowledge-base content
- Structured lender rules
- Retrieval test cases
- Golden test cases

## Phase 8: Improve RAG and Retrieval

When policy is unavailable:
- Check whether the relevant document exists.
- Check metadata filters.
- Check lender and loan-category mapping.
- Check document version and effective date.
- Check retrieval scores and relevant passages.
- Identify whether the issue is ingestion, retrieval or genuinely missing knowledge.

Do not solve every retrieval problem by adding more documents.

Avoid duplicate knowledge records and conflicting rules.

Preserve citations and source traceability.

## Phase 9: Accuracy and Financial Safety

- Never invent lender eligibility criteria, ROI, FOIR, LTV, minimum income, CIBIL thresholds or pincode coverage.
- Use deterministic backend calculations for financial formulas.
- LLM must not perform authoritative eligibility calculations.
- Clearly distinguish customer-provided facts, extracted document facts, verified lender policies, assumptions and unknown values.
- No AI-generated lender approval or sanction.
- Preserve tenant isolation, RBAC, audit logs and customer-data privacy.
- Do not expose banker personal contact details to unauthorized users.

## Phase 10: Testing and Acceptance Criteria

Create automated tests proving:

1. Missing policy does not become DOES_NOT_MATCH.
2. A verified mandatory rule failure becomes DOES_NOT_MATCH.
3. Missing customer information produces a targeted question.
4. Retrieval failure is distinguishable from missing policy.
5. Outdated policy is not treated as current.
6. Conflicting rules trigger verification.
7. Only approved policy data can be published.
8. Policy updates trigger relevant regression tests.
9. Existing RAG and loan calculation functionality continues working.
10. The UI clearly explains why a recommendation is unavailable and what to do next.

Use the existing golden test suite and expand it with realistic cases.

## Implementation Instructions

- Implement in controlled phases.
- Reuse existing architecture and components.
- Do not rewrite the entire RAG system.
- Do not duplicate existing database tables or workflows.
- Add migrations safely.
- Provide before-and-after screenshots.
- Provide test results and implementation notes.
- Do not deploy to production without explicit approval.

The final result should make 9paisa useful even when some lender policies are missing, while never sacrificing financial accuracy or presenting unverified eligibility as fact.
