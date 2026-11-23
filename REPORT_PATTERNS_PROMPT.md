# 9paisa Loan Copilot: loan assessment reports in New Chat, learned from approved examples (staged build prompt)

Act as a principal SaaS architect, senior full-stack developer, AI/RAG engineer and loan credit expert, working in the
existing 9paisa Loan Copilot repo (FastAPI + React, branch `byok`).

The owner has supplied `data/Sample question and answer.pdf`: 424 pages, 107 approved cases ("Case no. 1" to "Case
No. 107"), each a partner's question and an expert's answer. Use them as **reference patterns**. When a partner enters
a new loan case in New Chat, the answer must be a professional loan assessment report. It should have the examples'
structure, depth, financial explanation, lender comparison, documentation checklist and practical recommendations,
built entirely from the **new customer's data** and the lender policies the app **holds and has verified today**.

The goal is to learn **how** the examples analyse and present a case, never **what** they say. No sentence, figure,
lender, rate, banker, payout or customer detail from an example may appear in a new answer because it was in the
example.

This is an upgrade, not a new application. Build it into what exists: New Chat, the questionnaire and case sheet,
loan-case memory, the 21-point checklist, the rules engine and bands, the formula code, the banker table, UM codes and
payouts, and the AI Intelligence layer (response rules, validator). Work one stage at a time. After each stage, stop
and report what changed, the test results and anything you found. Do not start the next stage until the user says so.

---

## 1. Rules that cannot be broken

**Accuracy**
- The examples are a style and method source, never a fact source. A rate, LTV, FOIR limit, product name, loan
  amount, branch, banker, phone number, UM code, payout, TAT or regulation found in an example is not evidence for
  anything. The examples quote September 2026 booklets, public web pages and July 2026 payout grids that may be out of
  date. Lender facts come only from admin-approved policy facts and hand-written YAML programs, as today.
- The rules engine decides; the model explains. Eligibility, bands, checklist results and lender order come from code
  (`app/rag/rules.py`, `app/rag/checklist.py`, `app/intelligence/bands.py`). A report never upgrades a lender
  because an example recommended that lender for a similar case.
- Every figure comes from the formula code (`app/rag/calculators.py`, `formulas.py`, `formula_masters.py`,
  `eligibility.py`), never from the model. This covers EMI, FOIR at several incomes, the income needed at a FOIR
  limit, DSCR, LTV, the minimum property value at several LTVs, own contribution, moratorium interest and the
  maximum eligible amount. Where the examples use a calculation the app does not have, add it to the formula code
  (Stage 3). The model does not work it out.
- Assumptions are visible. When a report uses an assumed figure, as the examples do ("assume 60% FOIR", "illustrative
  13%"), it is labelled as an assumption, and the app's own figure is used whenever one exists. Unknown stays
  unknown, and the report says what is needed to settle it ("Maximum eligible amount: cannot be established from the
  information given").
- Banker names, mobiles, UM codes and payouts come only from the app's own tables (`app/rag/bankers.py`,
  `app/rag/case_sections.py`), exactly as today.

**Privacy**
- The PDF holds real people's details: business and customer names and places, and about 450 mobile numbers of
  bankers and RMs, with UM codes and payout figures. `data/` is git-ignored. Keep it so. Never commit the PDF, its
  raw text, or any file that still contains a name, phone number, PAN, account number, address, UM code or payout
  taken from it.
- Nothing from the PDF goes into the knowledge base, the vector store or web search. It must never be retrieved as
  a source, shown under Sources, or reach Document Chat.
- Anything committed to the repo or sent to a model (the pattern library, prompt text, test fixtures) is redacted
  first (Stage 1). Redaction is checked by a test that fails on any phone number, PAN, email or listed name.

**Process**
- Do not run golden tests, golden seeds or the release gate without the user's explicit OK. They call the live models
  and cost money (a full run is about Rs 420 and 1.5 hours).
- Do not deploy, change a server `.env`, or touch production data without the user's explicit OK.
- Do not commit unless asked. Check `git status` first and leave unrelated changes alone.
- **No new model call in the answer path** without asking first. Production has a Rs 50,000/month hard cap
  (`app/services/spend.py`) and partners have a per-user token allowance (the Free plan is about 2 questions). The
  extra prompt text per answer has a hard token budget (Stage 4), and its cost is reported before `on`.
- Any one-off **offline** model use to analyse the 107 cases (Stage 2) needs the user's OK, with a cost estimate
  first. It runs on redacted text only.
- Every behaviour change sits behind a flag, `REPORT_PATTERNS=off|shadow|on` (default `off`). With the flag off,
  answers, screens and API responses are exactly as before.

**Decisions already made: do not reopen or undo these**
- Customer-case answers keep the approved 7-section layout, including the "UM codes" heading and the customer
  profile table (`app/rag/profile.py`, `instructions.keep_anchors`). Stage 0 maps the examples' sections onto that
  layout. Any change to the layout itself is the owner's decision (section 6, decision 1).
- Statuses keep their stored values. People see Policy Match, Conditional Match, Not Suitable and Unverified
  (`app/rag/state.py` STATUS_LABEL, mirrored in `frontend/src/format.js`).
- The 21-point checklist, its flag and its Checklist tab stay as built (`LOAN_CHECKLIST.md`). With both flags on,
  the report reads open checkpoints from the checklist and never contradicts it.
- Intake: every question is mandatory, unusual answers are confirmed, red flags are raised.
- Sources and file names are shown to admins only.
- Lender facts and formulas are approved by admins only. Nothing is marked Verified automatically.
- Document Chat stays separate.

---

## 2. What the examples show (read in Stage 0, confirm in the audit)

The audit must check the following against all 107 cases, not just this sample:

- **Loan types.** Personal loan (including BT + top-up and OD); unsecured and secured business loan (including BT +
  top-up and OD); LAP (including BT, and school or HUF property); home loan (including BT top-up, plot +
  construction, and construction); domestic and abroad education; new and used car; commercial vehicle and
  equipment; working capital CC.
- **Opening.** A one-line verdict ("Promising profile, subject to financial and property verification") and the
  amount and purpose. Then the assumptions made about unclear inputs ("I have assumed MSc DS means MSc Data
  Science and ₹25,000 is net monthly income").
- **Customer profile assessment.** A parameter table, then an initial credit view that separates the positives from
  what is not yet proven ("₹1 crore turnover is not the same as ₹1 crore net income").
- **Financial eligibility.**
  - The EMI at a stated rate and tenure.
  - A FOIR table across several incomes, and the income needed at a FOIR limit.
  - DSCR with its formula and the required cash flow.
  - LTV scenarios, the minimum property value at 60/65/70%, and own contribution at each LTV.
  - Education loans: moratorium interest, margin and eligible expenses.
  - The rule that the final amount is the lowest of the income limit, the product cap, the collateral limit and the
    policy limits.
  - Each figure is labelled illustrative or assumed where it is.
- **Recommended lenders.**
  - A priority table: lender and product, indicative ROI, and why the lender suits the case.
  - A short "best placement" paragraph for each of the top 2 or 3.
  - Lenders that do not fit, with the reason (for example "₹50L minimum, not suitable for ₹30L").
  - A "higher-rate impact" check of FOIR at the top of the rate range.
- **Banker contacts, UM codes and payout**, with the caution that they need confirming before login.
- **Documents to prepare** by category: applicant, income, business, banking, existing loans, property,
  contribution, plus admission documents for education loans.
- **What will decide approval.** The few open points that decide the case, each with the evidence that settles it.
- **Expected TAT**, as a planning estimate and not a lender SLA, and **next steps**.
- **Tone.** Direct and specific to the case. The examples don't use filler. Every caution belongs to the case, and
  none is boilerplate.

---

## 3. Design in one paragraph

An offline pipeline turns the 107 redacted cases into a **pattern library**: one **report blueprint** per loan
family and customer profile. Each blueprint gives the section plan, the calculations to show, the comparison
columns, the document categories, the decisive-point checklist, the red flags to look for and the caution
wording, plus 1 or 2 short **abstracted exemplars** (structure kept, every value replaced by a slot such as `{emi}`
or `{lender_1}`). An admin reviews and approves each blueprint, with versions, as with KB imports. At answer time,
code picks the blueprint for the case's product and profile and fills its calculation slots from the formula code.
It passes the blueprint and filled figures to the existing answer prompt as presentation guidance, inside the
existing 7-section anchors, under a token budget. There is no new model call. A post-check catches leaked example
content and claims the app cannot back.

---

## 4. Stages

### Stage 0: audit (no app code)

1. Extract the PDF with `pymupdf` (pinned `<2.0`; see the PyMuPDF memory note on garbled numbers). Split it into 107
   cases. Record each case's question fields, loan type, profile, section headings in order, table kinds,
   calculations used, number of lenders compared, document categories and length.
2. Write `REPORT_PATTERNS_AUDIT.md` (redacted and aggregated only, with no names, numbers or contacts). Include:
   - cases per loan family;
   - the common section plan per family and how far cases differ from it;
   - the calculations used and which ones the formula code already has (`file:function`), with the gaps;
   - how each example section maps onto today's 7 sections;
   - what the examples do that the app cannot back today (web-sourced rates, public scheme pages, local
     co-operative banks with no program, TAT);
   - inconsistencies between examples;
   - cases that look unsuitable as patterns (contradictions, missing answer, outdated rules);
   - the token cost of a blueprint and exemplar per answer, and the cost per 1,000 answers at today's model prices.
3. List the decisions in section 6 with a recommendation for each. Stop.

### Stage 1: private case store and redaction

- `scripts/report_patterns_extract.py` writes `var/report_patterns/cases.jsonl` (git-ignored; check `.gitignore`
  covers it). Each record holds the case number, question fields, answer sections and tables as structured JSON.
- `app/services/report_redact.py` replaces names, places below district level, phone numbers, emails, PAN, account
  numbers, UM codes, payout figures and banker names with typed slots. Reuse `app/rag/privacy.py` where it already
  does this. The redacted copy goes to `var/report_patterns/redacted.jsonl`.
- Tests:
  - a redaction test over all 107 redacted cases fails on any 10-digit mobile, PAN pattern, email, or a name from a
    deny list built at extraction time;
  - a test that the KB import, vector store and Document Chat can't read `var/report_patterns/`.

### Stage 2: pattern library (blueprints)

- A blueprint is a YAML file under `app/report_patterns/<family>[_<profile>].yaml`. It is committed, redacted and
  human-readable. Fields:
  - `family`, `products`, `profiles`;
  - `opening` (verdict line rules);
  - `sections` (each maps to one of the 7 anchors and lists its sub-blocks);
  - `calculations` (ids of formula-code functions, with the scenario grids, such as FOIR at 4 incomes or LTV at
    60/65/70);
  - `lender_table_columns`;
  - `placement_notes` (how to explain the top 2 or 3 and the non-fits);
  - `document_categories`, `decisive_points`, `red_flags`, `cautions`;
  - `exemplars` (at most 2, abstracted, at most about 250 words each);
  - `source_cases` (case numbers only), `version`, `approved_by`, `approved_at`.
- Derive the blueprints with code from the Stage 1 records: counts of headings, tables and calculations per family.
  If the user approves an offline model pass (cost first), it may draft the wording of `placement_notes`,
  `cautions` and `exemplars` from redacted text only. A person then edits them. Nothing is used until it is
  approved.
- Store approval and versions like KB import approval (`kb-import-approval`). Each answer records the blueprint
  version it used, so it can be traced.
- Hold out about 20 cases, spread across families, for evaluation. Their text is never used to build a blueprint.

### Stage 3: calculations the examples use that the app lacks

**Updated after Stage 2 (2026-11-24):** the formula catalogue holds 162 formulas once the formula masters are
loaded. That includes loan.required_income, loan.stress_emi / stress_foir, loan.bt_savings, loan.top_up,
loan.tenure_by_age, loan.indicative, education.moratorium_interest and loan.lrd, so the audit's gap list was too
long. The blueprints ask for only four new ones (`report_blueprints.PLANNED_CALCS`):

- loan.foir_grid;
- loan.dscr_required_cash;
- loan.min_property_value;
- card.utilisation.

The text below is the original plan.

Add only what the audit lists, as deterministic functions with unit tests and the formula masters' "not verified"
status until an admin verifies them. Likely candidates:
- FOIR across an income grid, and the income needed at a FOIR limit;
- DSCR from annual obligations and the cash flow needed at a DSCR floor;
- the minimum property value and own contribution at several LTVs;
- EMI at the top of a lender's rate range (higher-rate impact);
- education moratorium interest and the balance when repayment starts; margin and eligible expenses;
- BT + top-up: the new EMI against the old, and the combined FOIR;
- the lowest-of rule (income, product cap, collateral, policy).

Every assumed input (rate, tenure, FOIR or DSCR floor) comes from the matched lender's rule when one exists.
Otherwise it comes from a single assumptions table that admins can edit, and the report labels it as an
assumption.

### Stage 4: answer path

- `app/rag/report_patterns.py`:
  - `pick(product, profile)` returns the approved blueprint, or none;
  - `fill(blueprint, case, result)` runs the listed calculations and returns the filled figures with their labels,
    and with `unknown` where an input is missing;
  - `guidance(blueprint, filled)` returns the prompt block.
- Wire it where the customer-case answer prompt is built. Find it next to `instructions.for_turn` and
  `profile.py`, and confirm the place in the Stage 4 report. The block sits under the existing admin presentation
  rules and anchors. It says that the anchors win, that figures must be copied exactly from the filled block, and
  that lenders, statuses and open items come only from the rules output.
- Token budget: the blueprint block plus exemplars is at most about 1,200 tokens (confirm in Stage 0). Exemplars
  are dropped first when the context budget (`app/rag/context_budget.py`) is tight.
- Lender comparison, banker table, UM codes, payouts and documents keep coming from today's code. The blueprint
  only sets their order, columns and the explanation around them.
- With `LOAN_CHECKLIST=on`, "What will decide approval" lists the checklist's open checkpoints for the top lenders
  and adds nothing of its own.
- `shadow`: build the block and log its size and blueprint id only (no customer details). Don't send it.
- Follow-up turns ("explain the FOIR", "why not lender X") use the same filled figures from the case. Don't
  recompute them differently.

### Stage 5: guards

- **Leakage check (code, no model):**
  - flag any run of 12 or more words shared with an example answer;
  - flag any phone number, banker name, UM code or business name from the deny list;
  - flag any lender named in the answer that is not among today's matched lenders or banker table.
  - A flagged line goes through the existing one rewrite, then is removed (`validator.repair`). Log the counts.
- **Figure check:** every rupee amount, percentage and ratio in the calculation section must match a filled figure
  or a typed customer value. Reuse the validator's number matching.
- **Status and checkpoint claims:** the existing validator and `checkpoint_issues` apply unchanged.

### Stage 6: admin and evaluation

- Admin › AI rules (or Data quality) › **Report patterns**:
  - a list of blueprints with family, version, status, source case count and the last used date;
  - a preview with a sample case (filled with code, with no model call);
  - approve, deactivate and roll back, with history.
- `scripts/report_patterns_eval.py` (no model unless the user OKs a run):
  - a **structure score** per answer: required sections present, required calculations shown, comparison table
    columns, document categories covered, decisive points present;
  - the leakage and figure-check counts;
  - run it on the 20 held-out cases' questions, comparing today's answers with `on`. A model run of these 20
    costs money and needs the user's OK, with the estimate first.
- Answer monitoring (`answer-monitoring`): add the blueprint id and version to the stored answer so a reported
  answer can be traced to its pattern.

### Stage 7: tests, docs, release plan

- Unit tests:
  - redaction;
  - blueprint schema and approval;
  - `pick` and `fill` for every family;
  - each new calculation;
  - the leakage and figure checks;
  - flag off = byte-identical prompt and answer path.
- HTTP and system tests: the admin screens, and `shadow` logging with no customer data.
- E2E: one case per main family with `REPORT_PATTERNS=on` against the fake model. Check the anchors are kept and
  the filled figures appear.
- `REPORT_PATTERNS.md`: what it does, how to add or refresh examples (a new PDF goes through the same extract,
  redact, blueprint and approval steps), and how to read the eval. Release plan:
  1. off;
  2. shadow, one week;
  3. golden run with the owner's OK;
  4. on for an admin-only allowlist;
  5. on for everyone.
  Include rollback.
- A README section.

---

## 5. Definition of done

- A new New Chat case gives a report that follows its family's approved blueprint inside the 7-section layout.
- Every figure in the report comes from the formula code or the customer's typed data.
- Every lender comes from today's rules output, and every banker detail from today's tables.
- The leakage check finds 0 lines on the held-out set, and the redaction test passes on all 107 cases.
- Nothing from the PDF is in git, the knowledge base, the vector store, Sources or Document Chat.
- With the flag off, nothing changes. With `on`, the extra prompt cost per answer is measured and reported.

---

## 6. Decisions for the owner (Stage 0 recommends; the owner decides)

**Decided 2026-11-23: every decision as recommended in [REPORT_PATTERNS_AUDIT.md](REPORT_PATTERNS_AUDIT.md),
section 11.** That includes three new decisions (8–10) and the pattern structure in audit section 9: 7 product
blueprints plus cross-cutting issue modules, instead of one blueprint per family and profile. Where the list below
differs from the audit, the audit wins. The original questions are kept below for reference.

1. **Layout:** fit the examples' sections into today's 7 sections (recommended), or change the approved layout to
   match the examples (for example, separate "What will decide approval", "Expected TAT" and "Next steps"
   sections).
2. **Assumed figures:** show illustrative EMI, FOIR and LTV grids when the lender rule is missing, labelled as
   assumptions (as the examples do), or show only figures backed by a loaded rule.
3. **Lenders the app holds no program for:** the examples name public schemes and local co-operative banks. The
   app's rule is that only approved facts count. Either keep that rule (recommended), or allow a "worth asking"
   line with no rate and no status.
4. **TAT:** leave it out, or show a fixed planning range that admins can edit, labelled "estimate, not a lender
   SLA".
5. **The offline model pass in Stage 2:** allow it (cost first, redacted text only), or build the blueprints by
   hand from the audit.
6. **Length:** the examples run 3 to 5 pages. Keep that depth, or set a word limit per family (this affects cost
   and the Free plan's allowance).
7. **Which cases to exclude** as patterns (the audit lists the candidates).
