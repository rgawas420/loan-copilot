# Formula masters: inventory and audit (Stage 0)

Date: 2026-11-01. This covers all 17 workbooks in `C:\Users\admin\Downloads\` plus `9paisa_BL_Backend_Formula_Dictionary.json`. Nothing has been coded yet. The plan is in `DOC_CHAT_FORMULA_ENGINE_PROMPT.md`.

## 1. Files

- **Duplicate copies are identical.** The three LAP `.xlsx` files, the two Home Loan files and the two Working Capital files have the same cells and the same formulas. One copy of each will be used.
- **The BL JSON is the same as the BL workbook.** It matches the BL workbook's Formula Dictionary sheet row for row (30 metrics), so it adds nothing new.
- **Two masters exist only as PDF:** LRD and Industrial Machinery Refinance. They are read from the PDF extraction.
- **Formula counts.** The 17 workbooks hold about 6,000 Excel formula cells. Most are repeated scenario-grid rows; the HL amortisation sheet alone has 1,800. After removing repeats and merging formulas that appear in several workbooks, there are **about 120 distinct formulas**.
- **Already in the app (25).** The registry (`app/rag/formulas.py`) has 25 formulas: EMI, total interest, FOIR, DBR, LTV (2), margin money, loan by FOIR, ABB (2), BTO (2), obligations, reconciliation, current, quick, D/E, NWC, interest cover, DSCR, net margin, EBITDA margin, MPBF Tandon II, Nayak and annualised turnover.

## 2. Distinct formulas, merged across workbooks

Legend:
- **R** = reuse the existing registry formula and add the workbook as a source or test case.
- **N** = new formula.
- **C** = lender-configurable; its inputs include a lender's number (FOIR, LTV, multiplier, haircut and so on).

| Family | Formulas | Status | Found in |
|---|---|---|---|
| Amortisation | EMI (zero-rate P/n) · EMI factor · principal from EMI (PV) · total interest / repayment | R | all 17 |
| | tenure from EMI · rate solve (bisection) · effective annual rate · outstanding after k EMIs · part-prepayment · balloon/residual EMI (zero-rate (P−B)/n) · step-up PV · stress EMI (rate + shock) · interest-only monthly · amortisation schedule · flat-to-reducing (IRR) · APR/XIRR of dated cash flows · NPV / IRR | N | PL, RECHECKED, CV, Car, CE, Medical, HL, LAP, Edu, IndMach, Builder |
| Income | salaried eligible income × recognition fraction · income haircut · joint/co-applicant income · variable salary | N (C) | PL, HL, Car, Edu |
| | BL **Program Methods** (13): ITR net profit, ITR gross profit × factor, ITR EBITDA, cash profit, GST margin, GST multiplier, banking-credit surrogate, ABB multiplier (gives principal), banking EMI multiplier (gives EMI), low-income assessed, rental supplement, professional receipts, co-borrower | N (C) | BL, LAP F020–F024, MSME, RECHECKED |
| | professional cash profit (PAT + optional add-backs) → recognised monthly income | N (C) | RECHECKED Professional |
| | net rental income (rent × (1 − vacancy) − expenses) · LRD eligible rent (rent × (1 − haircut)) · rental capitalisation | N (C) | LAP F013/F015, LRD, RECHECKED |
| | CV / equipment operating surplus (receipts − fuel − driver − repairs …) · equipment monthly contribution | N | CV, CE, Medical |
| | education recognised income (parents + co-applicant + student future income × factor) | N (C) | Edu |
| Obligations | existing EMI + card outstanding × card factor + other obligations − verified BT EMI | N (C) | PL, LAP F004, Edu, IndMach |
| FOIR family | FOIR · DBR | R | all |
| | available EMI · post-loan FOIR · required income · residual / net disposable income · FOIR threshold reverse · DTI · DSR · stress FOIR · EMI burden (before the loan) · annual FOIR (builder, on annual debt service) | N | PL, HL, Car, Edu, Builder, BL |
| Income cap | loan by FOIR | R | all |
| | LRD loan by 90% of rent | N (C) | LRD |
| Collateral | LTV (market, lower-of) | R | |
| | LTV cap (value × LTV) · LTV with haircut · **property-type LTV** (13 LAP types) · blended/aggregate LTV with prior lien · collateral coverage · NRV · used-asset advance (min(valuation, cost basis) × LTV) · refinance LTV · **RBI-style HL LTV slabs** (seen as ICICI/Bandhan evidence) | N (C) | LAP, HL, Edu, CE, CV, IndMach, MSME |
| Cost-based | LTC · LTC headroom · LTV headroom (net of existing debt) · cost-funding share · eligible project cost (invoice ex-GST + financed costs + non-recoverable GST) · eligible asset value (lower of invoice basis and haircut valuation) | N (C) | ConstrFin, Builder, Machinery, Medical, IndMach |
| DSCR family | DSCR | R | |
| | DSCR new debt-service headroom (CFADS ÷ min DSCR − existing) · DSCR principal · post-loan DSCR · weighted average DSCR · minimum DSCR · forward 12-month DSCR · stress DSCR · LLCR · PLCR · debt yield | N (C) | Machinery, MSME, CV, CE, Medical, IndMach, ConstrFin, Builder, BL |
| Final cap | min(applicable caps) with all binding caps reported · min-ticket gate · requested-amount cap | N | all |
| Margins | margin money | R | |
| | promoter margin required · promoter shortfall (funding gap) · down payment / cash needed · own contribution incl. stamp duty · borrower margin ratio | N | HL, Car, CV, Machinery, Medical, CE, ConstrFin |
| Gates | tenure from age · vehicle/asset age at maturity · residual-life check · legal/mortgage acceptance · min ticket | N | RECHECKED, CV, Car, Machinery, LAP, LRD, Builder |
| BT / refinance | BT EMI saving · break-even months · BT NPV · top-up headroom · net BT cash-out · net disbursal · processing fee · refinance funding need / surplus | N (existing `bt_savings`/`top_up` calculators are reused) | PL, HL, LAP, Car, CV, BL, IndMach, RECHECKED |
| Ratios | current, quick, NWC, D/E, EBITDA margin, net margin | R | |
| | cash ratio · TOL/TNW · TNW · Debt/EBITDA · net debt/EBITDA · **ISCR (EBIT ÷ interest)** · gross margin · ROCE · ROE · asset turnover · fixed-asset turnover · inventory/debtor/creditor days · turnovers · cash conversion cycle · break-even sales · debt service / turnover · debt burden (DS ÷ EBITDA) · payback · sales growth · GST growth · GST vs P&L difference · BTO/sales | N | WC, MSME, BL, Medical, CV, IndMach, RECHECKED |
| Working capital | MPBF Tandon II · Nayak | R | |
| | Tandon I · WC gap · gross WC · turnover WC need (25%) · turnover enhancement over existing limit · cost-based cycle funding · projected inventory/debtors/creditors · drawing power (two creditor methods) · usable CC = min(limit, DP) · CC utilisation · CC credit summation | N (C) | WC (WC001–WC049), MSME, RECHECKED |
| CGTMSE | remaining ceiling · unsecured exposure · potential covered exposure · indicative guarantee (screening only) | N (C) | MSME |
| Construction / project | cost to complete with contingency · stage shortfall · IDC approximation · draw balance · receivables borrowing base · funding gap · project equity requirement · sales absorption · collection efficiency · break-even realisation per sq ft · project margin / ROI · sales cover · collection cover · unsold-inventory cover · cash sweep · monthly cash-flow schedule | N | ConstrFin, Builder |
| Education | net course cost (incl. FX) · funding need · eligible collateral (haircut, lien) · moratorium interest simple / compound · post-moratorium EMI and FOIR · **max original principal that still fits FOIR after capitalisation (solver the README asks for)** · FX stress | N | Edu |
| CV / equipment ops | revenue per km · cost per km · fuel cost per km · fleet / equipment utilisation · break-even utilisation · break-even procedures · collection realisation · revenue ÷ EMI | N | CV, CE, Medical |

Every new formula gets at least one hand-worked test case. The workbooks' own QA sheets and worked examples (PL 6, CV 7, ConstrFin T01–T15, Machinery A–G and others) become tests too.

## 3. Product profiles (which limits decide the loan)

| Product | Caps in the final MIN | Gates | Workbook |
|---|---|---|---|
| Personal loan | FOIR, product cap, requested | min income, min ticket, tenure max | PL |
| Business loan (unsecured) | income cap from the chosen program method (or ABB / banking-EMI multiplier directly), product cap, requested | program parameters must exist, otherwise no figure is given | BL |
| Professional | income from cash profit; FOIR; + LTV and DSCR if secured; product cap, requested | | RECHECKED |
| Home loan | FOIR (joint income), LTV on lender-accepted value, lender cap, requested | legal / title, age-tenure | HL |
| LAP | FOIR (incl. other obligations), LTV by property type, product cap | legal acceptance, property type permitted, Decision Rules R001–R014 | LAP |
| LRD | 90% of eligible rent → PV, LTV, ticket | mortgage acceptable, lease term | LRD |
| Working capital | DP, MPBF I/II, Nayak; usable CC = min(limit, DP) | shown side by side, not one MIN (see §5) | WC, MSME |
| MSME term loan | FOIR, LTV (if secured), product cap, requested | CGTMSE screening shown separately | MSME |
| Machinery (new / used / refinance) | LTV, FOIR, DSCR, lender cap, requested | residual life, min ticket | Machinery, IndMach |
| Construction equipment | LTV, FOIR, DSCR, ticket | used-asset age | CE |
| Medical equipment | LTV, FOIR, DSCR, ticket, exposure cap | min ticket, equity gap | Medical |
| Commercial vehicle | LTV, FOIR, DSCR, lender cap, requested | vehicle age at maturity | CV |
| Car | LTV, FOIR, lender cap, other cap | cash shortfall flag | Car |
| Education | funding need, LTV (net of lien), FOIR (incl. post-moratorium), product cap | min loan | Edu |
| Self-construction | FOIR, LTV on completed value, cost-funding share, lender cap | stage shortfall flag | ConstrFin |
| Builder / project | LTV and LTC net of existing debt, DSCR, FOIR (if used), lender cap; funding need: see Q3 | approvals gate | Builder, ConstrFin |

## 4. Bugs and inconsistencies found in the workbooks (not copied into the app)

1. **CV, LTV × FOIR Matrix.** Every cell caps the loan with `Calculator!$B$11`, which is *monthly operating receipts* (₹2.5 lakh), instead of `$B$10` (lender cap ₹50 lakh). The whole grid comes out at ₹2.5 lakh or less.
2. **BL, BL Calculator B10.** The EMI factor is `IF(OR(rate<=0, …),0, IF(rate=0, …))`, so at 0% the factor is 0 and the eligible principal becomes 0. The zero-rate branch can never run.
3. **LAP, Calculator B14.** There is no zero-rate branch, so at 0% it divides by zero and every result downstream errors.
4. **RECHECKED, Live_Calculator B18/B23.** It applies the LTV cap to every loan, while its own Decision_Logic sheet says not to for unsecured products.
5. **RECHECKED, Professional_Eligibility B32.** Proposed debt service uses the *unsecured* eligibility (B23), even in the secured case.
6. **Binding-constraint labels.** Machinery, CE, RECHECKED, Builder and HL use `IF(X=Y, …)` in a fixed order, so ties are mislabelled. HL's B24 also ignores the lender cap.
7. **Machinery, Eligibility Engine B8.** "Promoter contribution ceiling" is really min(cost, promoter funds). Neither it nor B9 may cap the loan.
8. **Construction Finance, Project_Calculator B7.** The debt-service capacity ignores *existing* debt service (its own note admits this), which overstates the loan. Builder and Machinery subtract existing debt service; that is followed.
9. **Education, Calculator C12.** The base eligibility uses the EMI *before* moratorium interest is added to the loan, and nothing rechecks it. C19 shows the real post-moratorium FOIR, which can exceed the cap. The README asks for a solver; that will be built.
10. **Education, C6.** "Other available security" is added at full value, without applying LTV to it.
11. **Industrial Machinery, B23 (refinance).** It adds the outstanding balance back to the FOIR and DSCR caps, but the refinanced loan's EMI is still inside "existing EMI" (B13) and existing debt service (B19/B20). The same loan is counted twice.
12. **MSME, Working Capital B16.** "Conservative indicative limit" = MIN(Nayak, MPBF I, DP) mixes three different methods. They will be shown side by side instead.
13. **Builder, Monthly Cash Flow J.** DSCR shows 0 when there is no debt service; it will be shown as "not applicable" instead. Several sheets also print 0 for "cannot calculate" (IFERROR(…,0)), which the backend will report as unavailable.
14. **Working Capital units.** All values are in ₹ lakh. The README says 45 formulas; there are 48, and WC046 is missing. Values are normalised to rupees.
15. **Home Loan.** The Inputs sheet takes tenure in years while the Backend Schema says months. The Amortisation sheet runs on the *requested* loan, not the eligible one.
16. **Medical.** Salvage value (B6) and the "FOIR uses proposed EMI only" flag (B28) are inputs no formula uses. The break-even procedure count should round up, as the dictionary says.
17. **CV Calculator.** Monthly receipts and costs (B11–B12), fees financed (B17), down payment (B18) and upfront fees (B21) are inputs nothing uses. FOIR runs on a "CFADS proxy" income.
18. **BL, Lender Policy Pending.** MAS Financial "DSCR 0.6" and Karur Vysya "DSCR 1 … up to 50L at 0.90, 25L at 0.80" look mislabelled; they read like FOIR or LTV figures. They are kept PENDING; please check the source pages.

## 5. Conflicts between workbooks or with the app

| # | Topic | Definitions found | Default proposed |
|---|---|---|---|
| Q1 | **DSCR cash numerator** | (a) PAT + depreciation + interest (app today, MSME, RECHECKED Professional); (b) CFADS entered directly (Machinery, CE, Medical, CV, Builder); (c) EBITDA − tax (Industrial Machinery) | **Decided 2026-11-01:** PAT + depreciation + interest by default; CFADS when the documents or the user give it, and the answer says which was used |
| Q2 | **Drawing power creditors** | (a) creditors deducted *before* stock margin, debtor margin default 40% (app today); (b) creditors deducted *after* both margins, margins 20/25/30% (WC, MSME, RECHECKED) | **Decided:** Document Chat shows both, after-margin first (25% illustrative margins); the main Loan Assistant is unchanged |
| Q3 | **Funding need as a cap** | Builder includes "cost − equity − collections" in the MIN (it caps the loan). Construction Finance and Machinery say the funding need is *not* a cap. | **Decided:** the funding need caps the builder/project loan, reported as "funding need"; a promoter shortfall never raises a loan |
| Q4 | **LRD rent share** | LRD master: fixed 90% of rent, rent only, existing EMIs not subtracted ("per user instruction"). App today: 85% default (`ASSUMPTIONS["LRD"]`). | **Decided:** 90%, rent only, in Document Chat; the main Loan Assistant keeps 85% |
| – | MPBF method I | 0.75 × (CA − OCL) (WC, app) vs WC gap − stipulated margin amount (MSME) | keep 0.75 × gap as Method I; add MSME's version as "gap less actual margin" |
| – | Interest coverage | app today: EBITDA ÷ interest; workbooks: EBIT ÷ interest (ISCR) | keep the existing one, labelled "cash interest cover (EBITDA)", and add ISCR (EBIT); show both |
| – | Debt / equity | total debt ÷ TNW, interest-bearing debt ÷ TNW, or ÷ promoter equity (Builder) | interest-bearing debt ÷ TNW; Builder's version labelled "debt ÷ promoter equity" |
| – | Units | workbooks use decimals and months; the app's calculators use % and years | the new code takes both; nothing existing changes |
| – | HL LTV slabs | ICICI and Bandhan evidence rows show 90% / 80% / 75% by loan band (₹30L / ₹75L) | stored as PENDING lender evidence only, not as a rule |

## 6. Lender evidence to seed as PENDING (never shown as policy)

- **HL:** Bajaj Housing (FOIR 80%, LTV 90%), Kotak (FOIR up to 200%, special program → manual), ICICI and Bandhan LTV bands.
- **LAP:** Kotak, Godrej Prime (×3), IDFC FIRST (×4), Chola (×4), Saraswat (×5), Yes Bank Micro LAP (×4). Each row carries the LTV by property type and the PDF page.
- **BL:** Karur Vysya, MAS, Protium, L&T, Poonawalla, Ratnaafin.
- **Machinery:** Indian Bank, IDBI, SBI, J&K Bank, IOB, Union Bank, IndusInd, Aditya Birla (with URLs).
- **CV:** two UNVERIFIED SAMPLE rows.
- **CGTMSE:** the CGS-I 2025 scheme document links.

All workbook EXAMPLE and illustrative values (FOIR 0.35–1.0, LTV 0.4–1.0, DSCR 1.25, card factor 5%, multipliers, haircuts) are stored as ILLUSTRATIVE. Whenever one is used, the answer says so.

## 7. Implementation status (2026-11-02)

| Stage | Commit | What |
|---|---|---|
| 1 | 07bbfa7 | 121 formulas with hand-worked cases; the workbooks' QA sheets and default calculators as tests |
| 2 | 873cc57 | 17 product profiles (`eligibility.<product>`), lender parameter sets with admin approval |
| 3 | c7a4945 | Document Chat routing, the ask-for-product question, the answer layout, the app-table fallback |
| 4 | this commit | `DOCUMENT_CHAT.md` §8 |

All four stages are on the `byok` branch. Still open:
- deploy
- a browser check with the live model
- a golden run (each needs your OK)
- admin approval of formulas and lender sets
