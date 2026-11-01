# Prompt: Loan eligibility formula engine in Document Chat

## Context

The 9paisa Loan Copilot Document Chat already has a deterministic calculation layer. **Extend it. Do not build a second engine.**

| Piece | File | What it does today |
|---|---|---|
| Formula registry | `app/rag/formulas.py` | Each `Formula` has an id, version, expression, inputs with units, source, `source_kind`, test `Case`s, assumptions, limitations, a `lender_configurable` flag and keywords. Status is Verified / Pending approval / Lender-configurable / Failing. Admins approve formulas in the UI. |
| Calculators | `app/rag/calculators.py` | Pure functions that return `calc.Result`. |
| Document Chat calculations | `app/rag/doc_calc.py` | `facts()` pulls values from documents. `_plan()` lets the LLM choose a formula and inputs from the catalogue. `resolve()` matches inputs to document facts. `run()` computes. `previous_calc()` handles follow-ups. |
| Financial statements | `app/rag/financials.py` | `financials.analyse` (ratios, DSCR table, signals) |
| Policy checks | `app/rag/doc_policy.py` | Policy Match / Conditional Match / Not Suitable / Unverified |
| Docs | `DOCUMENT_CHAT.md` §8 | Financial calculations and policy checks |

## Source workbooks (17 formula masters + the BL JSON dictionary, all dated 2026-11-01)

The files are in `C:\Users\admin\Downloads\`. Copy each `.xlsx` into `data/formula_masters/`; they are reference material and are not served to users.

Several files have duplicates (`(1)`, `(2)`, `-1`, `_All_Formulas.pdf`):
- Use the `.xlsx` as the source of truth.
- Where two `.xlsx` copies differ, report the differences and ask the user which one is current before using it.
- For the two masters that exist only as PDF, use the PDF extraction.

| # | Workbook | Product | Key sheets / content |
|---|---|---|---|
| 1 | `Unsecured_PL_Eligibility_Formula_Master_9paisa.xlsx` | Personal loan (unsecured) | Live Calculator, FOIR Matrix, Scenario Library, Formula Dictionary (27 formulas), Backend Field Schema, QA Golden Tests |
| 2 | `9paisa_Unsecured_Business_Loan_Eligibility_Master.xlsx` + `9paisa_BL_Backend_Formula_Dictionary.json` | Business loan (unsecured) | BL Calculator, **Program Methods**, Scenario Calculator, Lender Policy Pending, Backend Fields |
| 3 | `Home_Loan_Eligibility_Master_Formula_Backend.xlsx` | Home loan | Live Calculator (co-applicant income, FOIR + LTV, lender cap), DSR/DTI/NDI, BT top-up, stress EMI, Amortization 360M, Policy Evidence, Implementation Notes |
| 4 | `LAP_Eligibility_Formula_Master_9paisa.xlsx` (and `(1)` / `(2)` copies) | Loan against property | Formula_Catalog F001…, **Property_Types** (13 types, LTV by type), Policy_Examples, Calculator (legal/policy-accepted gate), **Decision_Rules R001…**, Backend_Fields |
| 5 | `LRD_Rental_Only_90_FOIR_9paisa` (PDF only) | Lease rental discounting | Rental-only income, 90% FOIR, Backend Rules |
| 6 | `9paisa_Working_Capital_Formula_Master_Database_DP_Updated-1.xlsx` | Working capital CC/OD | Formula Database **WC001–WC048**, Input Variables, Live Calculator, DP margin scenarios (creditors deducted before vs after margin), MPBF and DP cautions |
| 7 | `MSME_SME_CGTMSE_Eligibility_Master_9paisa.xlsx` | MSME / SME term loan + CGTMSE | Loan Calculator, Financial Ratios, Working Capital (Nayak, MPBF method I, DP), **CGTMSE Screening**, Sources & Governance |
| 8 | `9paisa_Loan_Eligibility_Formula_Master_RECHECKED.xlsx` | Cross-product catalogue | 52-formula catalogue (term loan, income, secured, ratios, GST, banking, professional, WC, LRD, BT), Live_Calculator, **Professional_Eligibility**, Decision_Logic, Audit_Notes |
| 9 | `Machinery_Loan_Eligibility_Master_2026.xlsx` | Machinery term loan | Eligibility Engine (LTV / FOIR / DSCR / lender cap / requested, promoter margin and shortfall), Lender Policy Evidence (8 lenders with URLs), Backend Formula Registry |
| 10 | `Industrial_Machinery_Finance_Refinance_Master` (PDF only) | Machinery finance + refinance | Eligibility Engine, LTV x FOIR Matrix, Scenario Guide, Formula Catalog, Lender Policy Template |
| 11 | `Construction_Equipment_Loan_Eligibility_Master.xlsx` | Construction equipment | Formula Dictionary F01…, Live Calculator, Case Scenarios (used / refinance / BT / GST funded / seasonal), Underwriting Checklist, Backend Metadata |
| 12 | `Medical_Equipment_Finance_Eligibility_Master-1.xlsx` | Medical equipment | GST-finance fraction, salvage value, LTV / FOIR / DSCR, equity-constrained finance, Business Ratios, ROI x tenure scenarios |
| 13 | `Commercial_Vehicle_Loan_Eligibility_Master.xlsx` | Commercial vehicle | LTV, FOIR or DSCR from operating receipts minus costs, balloon, revenue per km, break-even utilisation, QA Test Cases |
| 14 | `Car_Loan_Eligibility_Master_9paisa.xlsx` | Car loan | LTV on valuation, FOIR, lender cap, down payment, flat-to-reducing, BT / top-up, residual-value balloon, used vehicle |
| 15 | `Education_Loan_Eligibility_Formula_Master_9paisa.xlsx` | Education loan | Net course cost, funding need, collateral with distress haircut and senior lien, FOIR on parent / co-applicant income, **moratorium simple vs compound capitalisation**, Backend Formula Registry, Policy Configuration |
| 16 | `Construction_Finance_Eligibility_9paisa_Master-1.xlsx` | Self-construction (retail) + project | Retail_Calculator (FOIR, LTV, cost-funding share, equity gap), Project_Calculator (LTC, LTV, DSCR, IDC, stage shortfall), Formula_Catalog, QA_Test_Cases T01… |
| 17 | `Builder_Developer_Project_Finance_Formula_Eligibility_9paisa.xlsx` | Builder / developer project finance | LTV on GDV, LTC, FOIR, DSCR, funding gap, binding constraint, 180-cell Monthly Cash Flow, sales absorption, collection efficiency, Case Scenarios |


Inspect every sheet of every workbook:
- formula catalogues and ids
- input variables and units
- backend expressions
- validation rules
- policy evidence
- README and implementation notes
- QA cases and worked examples

**Do not replace a supplied formula with a generic one, and do not invent rules.** If a formula, input definition or lender rule is missing or ambiguous, list it and ask.

The workbooks themselves say:
- Excel formulas are reference only.
- The backend must recompute everything with tested code.
- Example thresholds (FOIR, LTV, DSCR, card factor, multipliers, haircuts) are illustrative and not lender policy.

## Objective

When a user uploads financial documents in Document Chat and asks something that needs a calculation, the system must do nine things:

1. Work out the **product** the question is about. Use the user's words, the documents or the conversation. If it is still unclear, ask.
2. Work out which calculation is being asked for: eligibility, max loan, EMI, FOIR, LTV, LTC, DSCR, DP, MPBF, BT saving, margin, moratorium interest, ratios and so on.
3. Extract the input values from the uploaded documents. Every value must carry its source (file, page, label).
4. Choose the formula from the registry, never from the LLM's own knowledge.
5. Validate the inputs: units, ranges and required fields.
6. Calculate in backend Python code.
7. Answer with:
   - the result
   - the formula
   - step-by-step working with the actual numbers
   - the binding constraint
   - assumptions
   - caveats
8. Ask for any missing input by name instead of guessing a value.
9. Label every result as an **indicative calculation**, not lender eligibility or sanction.

**Core rule:** the LLM never invents a formula and never produces a final number.
- The LLM interprets the question, helps map document text to named inputs, and explains the numbers the backend returns.
- Any number in the answer that the backend did not compute or extract is a bug.

## Binding decisions (from earlier approvals; do not reopen)

- **Verified status.** A formula becomes "Verified" only when all four of these hold:
  - an authoritative source
  - a defined method
  - independently checked test cases
  - approval by the user or credit team

  Claude never marks a formula Verified. Every formula imported from these workbooks starts as **Pending approval**. Anything with a lender-specific parameter is **Lender-configurable (unverified)**.
- **Statuses.** Document Chat statuses stay Policy Match / Conditional Match / Not Suitable / Unverified. Workbook decision enums (NUMERIC_PASS / NUMERIC_FAIL / REVIEW_POLICY / INVALID_INPUT, "PASS - NUMERIC ONLY", "INDICATIVE ONLY" and so on) are internal fields only. Map them explicitly:
  - A numeric pass without a verified policy is never shown as a match.
  - Invalid input means "please provide / correct".
- **Evidence.** Whole-document context stays for questions and summaries. Calculations use structured extracted values and code. Never silently truncate.
- **Scope.** Change only Document Chat and the reusable backend. Do not change Loan Assistant behaviour.
- **Tests.** Run unit and integration tests. Run golden tests only with the user's explicit OK, asked each time. Never deploy without being asked.

## What to build

### Stage 0: inventory and audit (report before coding)

For each workbook produce a short table:
- every formula
- whether the registry already has it (formula id), or it is new
- its inputs and units
- its test cases
- any **issue** found: a bug, inconsistency, wrong label, illustrative value presented as policy, or a conflict between workbooks on the same formula

Deduplicate across workbooks. EMI, PMT factor, reverse EMI, FOIR, available EMI, LTV, DSCR and most ratios appear in nearly all of them: they become **one** registry formula with several sources. Where workbooks define the same metric differently, list the definitions side by side and ask the user which one wins. Examples: FOIR denominator (gross vs net vs assessed income), DSCR numerator (CFADS vs PAT + depreciation + interest), and creditors deducted before vs after the DP margin.

Send this report to the user and wait for answers on any conflicts before stage 1.

### Stage 1: registry additions (`app/rag/formulas.py` + `calculators.py`)

For each formula that survives deduplication:
- If the registry already has it (e.g. `loan.emi`, `loan.foir`, `loan.max_by_foir`, `ratio.dscr`, `business.mpbf.*`), reuse it and add the workbook as an extra source or test case.
- If it is new, add it with:
  - id and version
  - inputs with units
  - expression
  - source ("9paisa formula master, <workbook>/<sheet>/<row or id>, 2026-11-01")
  - `source_kind`
  - assumptions and limitations from the workbook's notes and caution columns
  - keywords
  - at least one test `Case` whose expected value is worked out by hand in the `note`

Keep the workbook's own ids (WC001, F001, R001, NET_COST and so on) as aliases so the user can cross-check.

Coverage includes, at least:

- **Term-loan maths**
  - PMT factor with the zero-rate case
  - principal from EMI
  - tenure from EMI (valid only if EMI > P·r)
  - rate solve (bisection)
  - total interest and repayment
  - effective annual rate
  - part-prepayment outstanding
  - flat-to-reducing (numerical)
  - stress-test EMI
  - balloon / residual-value EMI
  - amortisation schedule
- **Income assessment**
  - salaried eligible income × recognition fraction
  - co-applicant income
  - variable salary
  - professional cash profit (PAT + optional add-backs)
  - the BL Program Methods: ITR net profit, ITR gross profit, ITR EBITDA, cash profit, GST margin, GST multiplier, banking credit surrogate, ABB multiplier, banking EMI multiplier, low-income / assessed, rental supplement, professional receipts, co-borrower
  - LRD rental-only income
  - CV operating surplus (receipts − operating costs)
  - education future-income factor
- **Obligations:** existing EMI + card outstanding × card factor + other obligations − verified BT EMI
- **Caps**
  - FOIR cap
  - LTV cap, including by property type, valuation haircut and senior lien
  - LTC cap
  - DSCR cap
  - cost-funding share
  - equity-constrained cap
  - product cap / ticket cap
  - requested amount
- **Final indicative loan:** min(applicable caps). Apply the minimum ticket as a gate, not a cap.
- **Margins:** own contribution, including stamp duty when not financed; promoter margin required and shortfall (a funding gap, never a higher loan); down payment
- **Secured extras:** collateral coverage; tenure from age; residual-life check for used assets
- **Working capital:** the WC001–WC048 set, covering:
  - operating cycle; inventory, receivable and payable days
  - working-capital gap
  - MPBF methods I and II
  - Nayak turnover method
  - drawing power and its margin variants
  - utilisation
  - CC credits
- **CGTMSE:** eligible allocation, guarantee coverage, remaining ceiling, indicative guarantee amount (screening only)
- **Construction / project**
  - funding gap
  - IDC approximation
  - cost to complete
  - stage shortfall
  - sales absorption
  - collection efficiency
  - break-even realisation
  - the monthly cash-flow schedule
- **Education:** net course cost, funding need, simple vs compound moratorium interest, repayment EMI after capitalisation
- **BT:** monthly relief; break-even months (only if savings > 0); top-up net cash; net disbursal; processing fee
- **Ratios:** current, quick, NWC, D/E, TOL/TNW, Debt/EBITDA, ISCR (EBIT), cash interest cover (EBITDA), margins, ROCE, fixed asset turnover, break-even sales; average and minimum DSCR (weighted, not the mean of the yearly ratios)
- **CV-specific:** revenue per km; break-even utilisation

Guards, following the workbooks' validation rules. Each of these returns an explicit `invalid` or `unavailable` result with a reason. None of them returns 0 dressed up as an answer.
- Zero or negative income, negative EMI, tenure ≤ 0, rate < 0
- FOIR, LTV or LTC outside 0..1
- Zero valuation, zero debt service, zero sales
- Non-positive TNW or EBITDA
- LAP property not legally accepted

Zero income must never read as "eligible ₹0". It reads as "cannot be calculated: no eligible income".

Use full precision internally. Round only for display, to the nearest rupee.

### Stage 2: products and lender parameters

**Product profiles.** One profile per product (PL, BL, HL, LAP, LRD, WC, MSME/CGTMSE, professional, machinery, machinery refinance, construction equipment, medical equipment, CV, car, education, self-construction, builder project finance) defines four things:
- the income method(s) allowed
- the **cap set** applied in the final MIN. LTV applies only to secured products and LTC only to construction / project. **No LTV on unsecured PL / BL / professional unsecured.**
- the gates: minimum ticket, legal acceptance, residual life, age, tenure max
- the questions to ask when an input is missing

**Lender parameters.** Store a versioned parameter set with these fields:
- policy_id, lender, product, segment, property / collateral type
- FOIR, LTV, LTC, tenure limits
- min income, min / max loan, min DSCR
- card factor, recognition fraction, multipliers, haircuts
- verification_status (VERIFIED / PENDING / ILLUSTRATIVE)
- effective date, source URL or document page, notes

Seed it as follows:
- Workbook EXAMPLE / sample rows go in as **ILLUSTRATIVE**.
- Lender evidence rows go in as **PENDING**, with their URLs and caution text. These come from Policy Evidence (HL), Policy_Examples (LAP), Lender Policy Pending (BL), Lender Policy Evidence (machinery), Policy Matrix (CV) and Sources & Governance (CGTMSE).
- Store these through the existing admin approval mechanism. Where it does not fit, add a small admin table.

Rules for using parameters:
- When the documents or the user give a lender's parameter, use it and cite it.
- Otherwise, use the illustrative default **and say so in the answer**. For example: "FOIR 60% is an illustrative assumption, not <lender>'s policy".
- Never silently default an unknown lender limit.

### Stage 3: Document Chat flow (`app/rag/doc_calc.py`)

1. **Detect.** Extend `wanted()` and the keywords so that questions like these route to calculation: "how much loan can he get", "max eligibility", "FOIR after this loan", "can we do 15 lakh", "machinery loan for this invoice", "DP for this stock statement", "BT saving", "promoter margin", "LTC for this project", "moratorium interest".
2. **Route.** Pick the product profile, then plan formula ids using only the registry catalogue and that profile's cap set.
3. **Extract.** Reuse `facts()` and the existing ITR / Form 16 / salary slip / bank statement / GST / financials readers. Add readers only where a product needs new inputs, such as a stock statement, invoice, valuation report, sanction letter or project cost sheet. Every input gets four things:
   - its value
   - its unit
   - its source (file, page, label)
   - how it was obtained: extracted / computed / user-given / assumed

   Follow the workbooks' income rules:
   - lender-accepted recurring income only
   - do not add variable or co-applicant income automatically
   - an EMI counts as BT-removed only if the closure is verified
   - recoverable GST is not financed unless the lender allows it
4. **Validate.** Check ranges and units: monthly vs annual, % vs decimal, lakh / crore. Check for missing required inputs.
   - If a required input is missing, the answer is a short **"To calculate this I need:"** list. Each item names the field and where it is usually found.
   - Where some caps can still be computed, give the partial results computed so far.
5. **Compute.** Compute every applicable cap independently, then take the minimum. Report **every** binding constraint.
   - The workbooks' `IF(X=Y,…)` tie order hides ties, so do not copy it.
6. **Explain.** The LLM receives the structured result and writes the answer in the existing ChatGPT-style layout:
   - **Result:** the headline number, and status Unverified unless a verified policy matched
   - **Inputs used:** a table with columns value / source / extracted-or-assumed
   - **Formula:** the expression and its formula id and version
   - **Working:** each step with the real numbers
   - **Binding constraint**, and what would change it. Optionally a small sensitivity row, e.g. FOIR 50/60/70% or tenure 48/60/84, computed by the backend.
   - **Assumptions and caveats.** Always include: "Indicative calculation only. Lender eligibility needs current lender policy, bureau, DPD, enquiries, employer, KYC, title and fraud checks."
   - **Please provide**, for anything missing

   Post-check: every number in the LLM text must match a backend value, allowing for formatting. If one does not match, fall back to the template answer.
7. **Follow-ups.** "What if tenure is 84 months?", "what if FOIR 70%?", "without the card" and "as LAP instead of HL" re-run through `previous_calc()` with the changed input. The answer states what changed.
8. **Audit.** Persist on the message:
   - the inputs
   - formula ids and versions
   - product profile
   - parameter set id and version
   - outputs
   - timestamp

   Never store or trust Excel cached values.

### Stage 4: tests and docs

- Each new formula needs ≥ 1 independently derived `Case`. Edge cases: zero rate, zero income, negative headroom, 100% obligation.
- Port **every** workbook's QA sheet, scenario rows and worked examples as unit tests. Work out each expected value by hand in the test note; never copy it from code output. These sheets are:
  - PL QA Golden Tests
  - CV QA Test Cases
  - Construction Finance T01…
  - Car / BL / HL / LAP / Medical / MSME scenario sheets
  - Machinery Worked Examples A–G
  - DP margin scenarios
  - RECHECKED Live_Calculator defaults
- Integration tests through Document Chat, one per product family, covering:
  - salary slip + bank statement PL
  - ITR-based BL
  - HL with co-applicant
  - LAP with a property type
  - WC DP from a stock statement
  - machinery invoice with LTV vs DSCR binding
  - car with down payment
  - education with moratorium
  - a missing-input question
  - a follow-up recalculation
  - an unsecured product, to assert LTV is not applied
- Run the full unit suite. Do **not** run golden tests without asking.
- Update `DOCUMENT_CHAT.md` §8. Cover:
  - products and their cap sets
  - the formula list
  - parameter sets
  - status mapping
  - the "indicative only" rule
  - how an admin approves a formula or parameter set

## Workbook issues already found (handle them, do not copy them)

- RECHECKED Live_Calculator B18 / B23 applies the LTV cap to every loan, while its own Decision_Logic step 4 says not to for unsecured products.
- Binding-constraint labels use exact equality with a fixed order, so ties are mislabelled. Report all binding caps.
- Machinery Eligibility Engine B8 ("Promoter contribution ceiling") equals min(cost, promoter funds), and B9 is labelled "NOT a cap". Neither one may cap the loan.
- RECHECKED Professional_Eligibility B32 computes proposed debt service from the *unsecured* eligibility (B23), even for the secured case. Use the loan actually being tested.
- DSCR principal from annual CFADS ÷ 12 assumes level EMIs. State this in limitations.
- RECHECKED C39 (MPBF illustrative) reduces to 0.75 × CA − OCL, which is the existing `business.mpbf.tandon_2`. Do not duplicate it.
- Card factor 5%, FOIR 0.35–1.0, LTV 0.4–1.0, DSCR 1.25 and the multipliers are illustrative and must never appear as a lender's rule.
- Professional and business add-backs (depreciation, interest) apply only when the lender permits, so they are toggles that default to off.
- The existing financials engine averages two years' cash accrual, while ChatGPT used the latest year. Expose this as an explicit assumption and do not change the default.

Add every new issue found in Stage 0 to this list in your report.

## Deliverables and reporting

- Work stage by stage:
  - Stage 0: inventory + audit report. **Stop and wait for the user.**
  - Stage 1: registry + calculators + tests
  - Stage 2: product profiles + parameter sets
  - Stage 3: Document Chat flow
  - Stage 4: integration tests + docs
- Commit each stage separately on `byok` with a clear message.
- After each stage, report:
  - files changed
  - formulas added or reused (ids and aliases)
  - test results (counts and failures)
  - open questions
  - risks
- Do not deploy, run golden tests, or mark anything Verified without the user's explicit approval.
