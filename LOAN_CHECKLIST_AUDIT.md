# Loan checklist: Stage 0 audit (2026-11-23)

Stage 0 of `LOAN_CHECKLIST_PROMPT.md`: what New Chat asks today, what the 21 checkpoints need, and the decisions
needed before any code is written. Nothing in the app has changed. Figures come from walking today's questionnaire
in code (`app/rag/questionnaire.py`, car intake included) for every loan type and profile, with no server and no
model calls, and from searching the app's code for where each answer is read.

Baseline: the full non-golden test run passed on 2026-11-23 at `f1c1d0d` (2,615 passed, 1 known expected failure:
`/docs` public in production).

## 1. Summary

- Today New Chat asks **216 different questions** across 14 loan types: 21 to 38 per case, and 65 to 70 for a car
  loan (the car intake built from the lender flowcharts).
- Many checkpoint questions **already exist, but only for some loan types**: constitution (WC, BL, car), business
  PIN (WC, BL), office PIN (PL), average bank balance (WC, BL), bounces in 6 months (WC, car), enquiries (BL, but 3
  months), qualification / registration / gross receipts (Professional Loan), salary mode (PL), ownership (car, LAP,
  LRD, professional premises), tenure (car), regular salary credits (car). The new flow mostly **extends these to
  every loan type, with the same keys**; 13 questions are new.
- Proposed: **123 keep** (each under its checkpoint), **28 drop** (no checkpoint uses them; none is read by the app's
  rules or formulas), **65 for your decision** (customer name and mobile, 7 lender-specific details, and 56 questions
  that only the car intake asks).
- **The count goes up, not down**: a salaried home loan goes from 28 to **35**, a self-employed LAP from 30 to 42, a
  personal loan from 23 to 32-36. The prompt's estimate ("about 30") was too low and is corrected. Section 4 shows how
  to bring it back to about 31.
- **"Do Not Know" already exists** in today's questions (overdue, settled, legal category, CMR). The new questions
  should use the same words, not a new "Not known". The prompt is corrected.

## 2. Corrections to the prompt's section 2 table

| # | Prompt said | The code has |
|---|---|---|
| 4 | no per-address PINs | `biz_pin` (WC, BL), `office_pin` (PL), `install_pin` (machinery), `project_pin` (CF) |
| 5 | no ownership question | `prop_owner` + `owner_relation` (LAP, LRD), `owns_premises` (Professional), `property_owner` + `owner_name` + `address_docs` (car), `land_owned` (CF) |
| 6 | no 6-month counts or enquiries | `bounces_6m` (WC, car; read by the rules engine), `enquiries_3m` (BL; rules and red flags), `bounce_overdue` (BL), `cmr` (BL, machinery, CE) |
| 7 | only `existing_emi` | also `unsecured_running`, `bl_running`, `ccod_util`, existing mortgage / project loan details |
| 8 | partly | `itr_income`, `itr_turnover`, `turnover`, `turnover_3y`, `profit_3y`, `gst_registered`, `gst_turnover_12m`, `gst_sales_latest`, `credits_12m`, `credits_annual`, `abb`, WC drawing-power figures |
| 9 | none | `existing_ccod`, `ccod_limit` (WC) |
| 11 | none | `tenure_months` (car) |
| 13 | no salary-credit count | `salary_regular`, `joining_date`, `employment_type` (car) |
| 14 | salary mode answer | `salary_mode` (PL only; options Bank Transfer, Cheque, Cash) |
| 16 | none | `constitution` (WC, BL, car) |
| 17 | partly | `profession`, `practice_years`, `qualification`, `registration`, `gross_receipts`, `specialization` (Professional Loan only) |
| 21 | partly | `existing_pl`, `pl_outstanding` (PL; red flags) |

Lender side, unchanged from the prompt: `Program` has no fields for checkpoints 5, 8, 9, 12, 16, 17, 20, 21, the
6-month bureau limits, FOIR income basis, valuation basis, occupancy or salary-credit count; `policy_facts.FACTS`
has none of them either.

## 3. Car loans (decision 2)

The car intake (`app/rag/car_intake.py`, built 2026-10-24 from the lenders' flowcharts) asks 65-70 questions in the
flowchart's order and already covers checkpoints 1-7, 11, 13 and 18 in more detail than the checklist (bureau
report date, restructuring, rejections, KYC match, document review). Replacing it with the general flow would lose
that detail. Recommended: **keep the car intake** as it is, file each of its questions under a checkpoint for the
Checklist tab, and add only the checkpoint questions it lacks (6-month DPD and enquiries counts, card dues,
insurance, salary-credit months). That is +5 to +8 questions on 65-70.

## 4. Keeping the count down (decision 3)

| Change | Saves (salaried home loan) |
|---|---|
| Ask the highest DPD only when the 6-month overdue count is more than 0 or "Do Not Know" | 1 for most customers |
| Do not ask insurance: checkpoint 12 is a lender term (compulsory / optional, premium), shown in the Checklist tab | 1 |
| Drop customer name and mobile (personal details no lender rule uses) | 2 |
| Replace `enquiries_3m` with `enquiries_6m` where both would be asked (Business Loan) | 1 there |
| Ask `bounces_6m` and `overdue_6m` as one question ("EMI, NACH or cheque bounces, or payments overdue, in the last 6 months: how many?") | 1 |

With all of them a salaried home loan is **about 31** questions (today 28).

## 5. Lender rules to add (Stage 2), for your review

New optional `Program` fields and `policy_facts` fact kinds (an empty field means "no rule", never a default):

| Checkpoint | Field | Type / values |
|---|---|---|
| 2 | `age_max_at_maturity` | years |
| 4 | `pins_allowed`, `pins_excluded`, `location_applies_to` | PIN lists; residence / workplace / business / property |
| 5 | `ownership_proof_required`, `ownership_docs_accepted`, `ownership_proof_waivable` | yes/no; list; yes/no |
| 6 | `overdue_6m_max_count`, `overdue_max_dpd`, `enquiries_6m_max` | counts; days |
| 7 | `foir_income_basis`, `foir_obligations_counted` | gross / net; list (EMIs, card dues, ...) |
| 8 | `assessment_methods` | ITR, banking surrogate, GST surrogate, other program |
| 9 | `facility_types` | TL, CC, OD |
| 10 | `roi_min`, `roi_max` | % a year |
| 11 | `tenure_min`, `tenure_max`, `renewal_months` | months |
| 12 | `insurance`, `insurance_premium`, `insurance_collection` | compulsory / optional / none; amount; text |
| 13 | `min_salary_credits` | months |
| 14 | `salary_modes` (exists), `salary_mode_proof` | list; text per mode |
| 16 | `constitutions_allowed` | proprietorship, partnership, LLP, private limited, other |
| 17 | `qualifications_accepted`, `registration_required`, `min_gross_receipts` | list; yes/no; rupees a year |
| 18 | `occupancy_allowed` | self-occupied, rented, vacant |
| 19 | `valuation_basis` | purchase price / lender valuation / lower of the two |
| 20 | `employer_categories`, `approved_company_list`, `min_salary_by_category` | list; list id; rupees per category |
| 21 | `bt_app_loans`, `bt_credit_card`, `bt_conditions` | yes/no; yes/no; text |

## 6. Decisions (answered 2026-11-23: "go with recommended")

| # | Decision |
|---|---|
| 1 | Keep / drop list approved as in section 7. |
| 2 | Car loans keep the car intake; its questions are filed under checkpoints; only the missing checkpoint questions are added. |
| 3 | All five reductions in section 4 (about 31 questions for a salaried home loan). |
| 4 | Customer name and mobile are dropped. |
| 5 | `prop_age`, `industry`, `rto`, `institute`, `academic_score` are kept (no recommendation was given: kept as today). `enquiries_3m` is replaced by `enquiries_6m` (reduction 4). |
| 6 | Checklist tab defaults (no recommendation was given): "Compare lenders" shows the top 5 with "Show all"; "rule not loaded" is a count that expands into rows; the tab opens from its button and the result link, not by itself. |
| 7 | Open: who supplies personal-loan approved company lists. The admin import is built; the data waits for a supplier. |
| 8 | Draft wording to be written into this file for review before Stage 3. |

## 6b. Draft wording of the new and changed questions (decision 8: for your review before Stage 3)

Each question is shown under its checkpoint heading ("6 of 21 · CIBIL criteria"). **DNK** = the answer chip
"Do Not Know" (the same words as today's overdue question): it counts as answered, is never a pass, and the item is
listed under "Details to ask". Answers can also be typed; "pata nahi", "nahi pata" and "don't know" mean Do Not Know.

| # | Key | Question | Answers | Asked for |
|---|---|---|---|---|
| 2 | `tenure_months` | For how many months does the customer want the loan? | A number of months (e.g. 240); "20 years" is also accepted | Every loan except car (the car intake already asks it) |
| 4 | `biz_pin` | What is the PIN code of the business or office? | 6-digit PIN | Self-employed (today only Working Capital and Business Loan) |
| 5 | `ownership_proof` | Which ownership proof does the customer have? | Residence · Business premises · Residence and business premises · The property or asset being financed · None · DNK | Every loan except car (the car intake asks its own) |
| 6 | `overdue_6m` | In the last 6 months, how many times was an EMI, card payment, NACH or cheque overdue or bounced? | A number (0 if none) · DNK | Every loan. Replaces "Were there cheque/EMI bounces in the last 6 months?" (reduction 5) |
| 6 | `max_dpd_6m` | What was the most days past due (DPD) in those 6 months? | A number of days · DNK | Only when the answer above is more than 0 or DNK (reduction 1) |
| 6 | `enquiries_6m` | How many loan or credit card enquiries are on the credit report in the last 6 months? | A number · DNK | Every loan. Replaces the 3-month question (reduction 4) |
| 7 | `card_dues` | How much does the customer pay towards credit cards each month? | Amount (0 if none) · DNK | Every loan |
| 8 | `income_method` | How will the customer's income be shown to the lender? | ITR · Bank statement (banking surrogate) · GST returns (GST surrogate) · Other program | Self-employed |
| 9 | `facility` | Which facility does the customer need? | Term loan (TL) · Cash credit (CC) · Overdraft (OD) | Business Loan, Working Capital, LAP, Machinery |
| 13 | `salary_credits` | How many months of salary credits are in the customer's bank account? | A number of months · DNK | Salaried |
| 14 | `salary_mode` | How is the salary paid? | Bank Transfer (NEFT, IMPS or RTGS) · Cheque · Cash | Salaried, every loan (today personal loans only). Stored as today's "Bank Transfer", so lender rules keep matching |
| 16 | `constitution` | What is the business constitution? | Proprietorship · Partnership · LLP · Private Limited · Public Limited | Self-employed business, every loan. **"Pvt Ltd" and "Ltd" become "Private Limited" and "Public Limited"**, the words lender rules use; old answers are read the same way |
| 17 | `qualification` | What is the customer's professional qualification? | Text (e.g. MBBS, CA, B.Arch) | Self-employed professional, every loan (today Professional Loan only) |
| 17 | `registration` | Is the professional registration (e.g. medical council, ICAI) available? | Yes · No · DNK | As above |
| 17 | `gross_receipts` | What are the customer's yearly gross professional receipts? | Amount a year | As above |
| 18 | `occupancy` | Is the property self-occupied, rented or vacant? | Self-occupied · Rented · Vacant | Home Loan, LAP, LRD, Other (property) |
| 19 | `market_value` | What is the property's market value, if a valuation has been done? | Amount · DNK | Home Loan (LAP and LRD already ask it). Added 2026-11-23 after the on-screen check: a lender whose LTV is on its valuation, or the lower of price and valuation, could not be checked without it |
| 20 | `employer_category` | What kind of company does the customer work for? | Listed company · Unlisted company · MNC · Government / PSU · Other · DNK | Personal Loan |
| 21 | `bt_app_loan` | Is there a loan from a lending app (an instant digital loan) to be transferred? | Yes · No · DNK; if Yes: "How much is outstanding on it?" | Personal Loan |
| 21 | `bt_credit_card` | Is a credit card balance or credit card EMI to be transferred? | Yes · No · DNK; if Yes: "How much is to be transferred?" | Personal Loan |

**Not asked** (reductions 2 and 3): insurance (a lender term shown in the Checklist tab), customer name and mobile.
The rate of interest (10) and CC/OD renewal (11) are lender terms, not questions.

The questions as first asked:

## 6a. Decisions that were needed

1. **Approve the keep / drop list** (section 7): 28 dropped questions, none read by the app's rules or formulas.
2. **Car loans**: keep the car intake and add the missing checkpoint questions (recommended), or replace it.
3. **Count**: which of the section 4 changes to make (recommended: all five, about 31 for a salaried home loan).
4. **Customer name and mobile**: keep them at the end for the case sheet, or drop them.
5. **The 7 lender-specific details** marked Decide (`prop_age`, `industry`, `rto`, `institute`, `academic_score`,
   `enquiries_3m`, and car-only questions in decision 2): keep the ones your lenders actually check.
6. **Checklist tab**: "Compare lenders" with every lender checked or the top 5; "rule not loaded" as rows or a count;
   open by itself after a recommendation or only from its button.
7. **Personal-loan approved company lists**: who supplies them, and in what form.
8. **Question wording**: approve the wording and answer options of the 13 new questions (section 7, last table)
   before Stage 3.

## 7. The inventory

### Question count today and in the new flow

| Loan type | Profile | Today | Dropped | Your decision | New questions | New flow |
|---|---|---|---|---|---|---|
| Home Loan | Salaried | 28 | 4 | 2 | 11 | 35 (+7) |
| Home Loan | Self-Employed Professional | 28 | 3 | 2 | 14 | 39 (+11) |
| Home Loan | Self-Employed Business | 28 | 3 | 2 | 12 | 37 (+9) |
| LAP | Salaried | 30 | 4 | 3 | 12 | 38 (+8) |
| LAP | Self-Employed Professional | 30 | 3 | 3 | 15 | 42 (+12) |
| LAP | Self-Employed Business | 30 | 3 | 3 | 13 | 40 (+10) |
| Working Capital | Salaried | 38 | 5 | 3 | 10 | 43 (+5) |
| Working Capital | Self-Employed Professional | 38 | 5 | 3 | 12 | 45 (+7) |
| Working Capital | Self-Employed Business | 38 | 5 | 3 | 9 | 42 (+4) |
| Business Loan | Salaried | 28 | 3 | 3 | 11 | 36 (+8) |
| Business Loan | Self-Employed Professional | 28 | 3 | 3 | 13 | 38 (+10) |
| Business Loan | Self-Employed Business | 28 | 3 | 3 | 10 | 35 (+7) |
| Personal Loan | Salaried | 23 | 3 | 2 | 12 | 32 (+9) |
| Personal Loan | Self-Employed Professional | 23 | 3 | 2 | 16 | 36 (+13) |
| Personal Loan | Self-Employed Business | 23 | 3 | 2 | 14 | 34 (+11) |
| Professional Loan | Salaried | 21 | 2 | 2 | 10 | 29 (+8) |
| Professional Loan | Self-Employed Professional | 21 | 2 | 2 | 10 | 29 (+8) |
| Professional Loan | Self-Employed Business | 21 | 2 | 2 | 11 | 30 (+9) |
| Machinery Loan | Salaried | 27 | 6 | 2 | 11 | 32 (+5) |
| Machinery Loan | Self-Employed Professional | 27 | 6 | 2 | 14 | 35 (+8) |
| Machinery Loan | Self-Employed Business | 27 | 6 | 2 | 12 | 33 (+6) |
| Car Loan | Salaried | 65 | 2 | 50 | 7 | 70 (+5) |
| Car Loan | Self-Employed Professional | 70 | 2 | 52 | 10 | 78 (+8) |
| Car Loan | Self-Employed Business | 70 | 2 | 52 | 7 | 75 (+5) |
| Commercial Vehicle | Salaried | 21 | 4 | 3 | 10 | 27 (+6) |
| Commercial Vehicle | Self-Employed Professional | 21 | 4 | 3 | 13 | 30 (+9) |
| Commercial Vehicle | Self-Employed Business | 21 | 4 | 3 | 11 | 28 (+7) |
| Construction Equipment | Salaried | 24 | 4 | 2 | 10 | 30 (+6) |
| Construction Equipment | Self-Employed Professional | 24 | 4 | 2 | 13 | 33 (+9) |
| Construction Equipment | Self-Employed Business | 24 | 4 | 2 | 11 | 31 (+7) |
| Education Loan | Salaried | 28 | 4 | 4 | 10 | 34 (+6) |
| Education Loan | Self-Employed Professional | 28 | 4 | 4 | 13 | 37 (+9) |
| Education Loan | Self-Employed Business | 28 | 4 | 4 | 11 | 35 (+7) |
| LRD | Salaried | 25 | 3 | 2 | 11 | 33 (+8) |
| LRD | Self-Employed Professional | 25 | 3 | 2 | 14 | 36 (+11) |
| LRD | Self-Employed Business | 25 | 3 | 2 | 12 | 34 (+9) |
| Construction Finance | Salaried | 29 | 3 | 2 | 10 | 36 (+7) |
| Construction Finance | Self-Employed Professional | 29 | 3 | 2 | 13 | 39 (+10) |
| Construction Finance | Self-Employed Business | 29 | 3 | 2 | 11 | 37 (+8) |
| Other | Salaried | 26 | 2 | 2 | 11 | 35 (+9) |
| Other | Self-Employed Professional | 26 | 2 | 2 | 14 | 38 (+12) |
| Other | Self-Employed Business | 26 | 2 | 2 | 12 | 36 (+10) |

### Every question asked today

Action: **Keep** (asked under the checkpoint shown), **Drop** (no checkpoint uses it), **Decide** (your call).
Read by: app modules that use the answer, outside the question definitions.

| Key | Question | Asked for | Action | Checkpoint | Read by | Note |
|---|---|---|---|---|---|---|
| `loan_type` | What type of loan does the customer require? **(needed to match)** | HL LAP WC BL PL PRL ML CAR CV CE EDU LRD CF OTH | Keep | 3 | answer_log,answer_quality,bands,banker_directory,bankers,... |  |
| `loan_amount` | How much loan does the customer require? **(needed to match)** | HL LAP WC BL PL PRL ML CAR CV CE EDU LRD CF OTH | Keep | 3 | answer_log,case_memory,case_sections,case_sheet,doc_lende... | formula input |
| `pin` | What is the customer's current residential PIN code? **(needed to match)** | HL LAP WC BL PL PRL ML CAR CV CE EDU LRD CF OTH | Keep | 4 |  |  |
| `age` | What is the customer's age? **(needed to match)** | HL LAP WC BL PL PRL ML CAR CV CE EDU LRD CF OTH | Keep | 2 | attachment_search,calc_masters,case_flags,case_memory,cas... |  |
| `profile` | What is the customer profile? **(needed to match)** | HL LAP WC BL PL PRL ML CAR CV CE EDU LRD CF OTH | Keep | 1 | case_flags,case_sheet,chat,context,doc_checklist,doc_poli... |  |
| `cibil` | What is the customer's CIBIL score? (number, or 'Not Checked') **(needed to match)** | HL LAP WC BL PL PRL ML CAR CV CE EDU LRD CF OTH | Keep | 6 | attachment_search,case_flags,case_memory,case_sheet,doc_l... |  |
| `overdue` | Is there any current overdue or DPD in any loan or credit card? **(needed to match)** | HL LAP WC BL PL PRL ML CAR CV CE EDU LRD CF OTH | Keep | 6 | case_flags,rules,workflow |  |
| `settled` | Has any loan or credit card ever been settled or written off? **(needed to match)** | HL LAP WC BL PL PRL ML CAR CV CE EDU LRD CF OTH | Keep | 6 | case_flags,rules,workflow |  |
| `existing_emi` | What is the total monthly EMI of all existing loans? **(needed to match)** | HL LAP WC BL PL PRL ML CAR CV CE EDU LRD CF OTH | Keep | 7 | calc_masters,case_flags,case_memory,case_sheet,doc_calc,d... | formula input |
| `hl_purpose` | What is the purpose of the Home Loan? **(needed to match)** | HL | Keep | 3 | doc_checklist,workflow | HL sub-type; document checklist |
| `prop_pin` | What is the property PIN code? **(needed to match)** | HL LAP LRD OTH | Keep | 4 |  |  |
| `agreement_value` | What is the agreement/purchase value of the property? **(needed to match)** | HL | Keep | 19 | calculators,case_sheet,formulas,lender_eligibility,profil... | LTV input |
| `possession` | Is the property Ready Possession or Under Construction? **(needed to match)** | HL | Keep | 18 | rules,workflow | RERA rule |
| `legal_cat` | What is the property legal category? **(needed to match)** | HL LAP | Keep | 18 | rules,workflow | legal-category rule |
| `net_salary` | What is the monthly net/in-hand salary? **(needed to match)** | HL(S) LAP(S) PL CAR(S) | Keep | 7 | calc_masters,case_flags,case_sheet,doc_calc,eligibility,f... | income for FOIR |
| `name` | What is the customer's name? | HL LAP WC BL PL PRL ML CAR CV CE EDU LRD CF OTH | Decide |  |  | personal; case sheet |
| `mobile` | What is the customer's mobile number? | HL LAP WC BL PL PRL ML CAR CV CE EDU LRD CF OTH | Decide |  |  | personal; case sheet |
| `urgency` | How urgent is the case? | HL LAP WC BL PL PRL ML CV CE EDU LRD CF OTH | Drop |  |  | no checkpoint |
| `prop_type` | What type of property is it? | HL | Keep | 18 | case_sheet,rules | property-type rule |
| `own_contribution` | How much own contribution will the customer bring? | HL | Keep | 19 | calc_masters,formula_masters,products | LTV / margin |
| `builder` | What is the builder/project name? | HL | Drop |  |  | no checkpoint |
| `rera` | Is the project RERA registered? **(needed to match)** | HL CF | Keep | 18 | rules,workflow | RERA rule |
| `employer` | Which company/employer does the customer work for? **(needed to match)** | HL(S) LAP(S) PL CAR(S) | Keep | 20 |  | PL approved-company list (personal) |
| `designation` | What is the designation? | HL(S) LAP(S) PL CAR(S) | Drop |  |  | no checkpoint |
| `gross_salary` | What is the monthly gross salary? | HL(S) LAP(S) PL CAR(S) | Keep | 7 | case_flags,case_sheet,income_docs | gross vs net FOIR |
| `salary_bank` | Which bank receives the salary? | HL(S) LAP(S) PL CAR(S) | Drop |  |  | no checkpoint |
| `current_job_years` | How long has the customer worked in the current company (years)? **(needed to match)** | HL(S) LAP(S) PL | Keep | 13 | case_flags,rules | job-years rule |
| `total_exp_years` | What is the total work experience (years)? | HL(S) LAP(S) PL | Keep | 13 | rules | experience rule |
| `itr_income` | What is the latest ITR income? **(needed to match)** | HL(BP) LAP(BP) PRL CAR(BP) | Keep | 8 | case_sheet,eligibility,lender_eligibility | ITR method figure |
| `business_nature` | What business does the customer operate? | HL(BP) LAP(BP) CAR(BP) | Drop |  |  | no checkpoint |
| `business_years` | How many years has the business been operating? **(needed to match)** | HL(BP) LAP(BP) WC BL ML CAR(BP) CE OTH | Keep | 15 | case_sheet,rules,workflow | vintage rule |
| `turnover` | What is the latest annual turnover? **(needed to match)** | HL(BP) LAP(BP) BL ML CE OTH | Keep | 8 | attachment_search,case_sheet,doc_policy,formula_masters,f... | turnover rule |
| `net_profit` | What is the latest net profit? **(needed to match)** | HL(BP) LAP(BP) BL ML CAR(BP) OTH | Keep | 8 | eligibility,profit | income |
| `gst_registered` | Is the business GST registered? | HL(BP) LAP(BP) WC | Keep | 8 |  | GST surrogate |
| `gst_turnover_12m` | What is the last 12-month GST turnover? | HL(BP) LAP(BP) WC BL OTH | Keep | 8 | eligibility,rules | GST surrogate figure |
| `prop_use` | Is the property Residential, Commercial or Industrial? **(needed to match)** | LAP LRD OTH | Keep | 18 | case_sheet,rules,workflow | property-use rule (LAP/LRD) |
| `market_value` | What is the approximate market value? **(needed to match)** | LAP LRD OTH | Keep | 19 | calculators,case_sheet,formulas,rules | LTV input |
| `mortgage_prop` | Which property will be mortgaged? | LAP | Drop |  |  | description only |
| `prop_owner` | In whose name is the property? | LAP LRD | Keep | 5 |  | ownership (personal) |
| `owner_relation` | What is the relationship between property owner and applicant? | LAP | Keep | 5 |  | ownership |
| `prop_age` | How old is the property (years)? | LAP | Decide | 18 |  | some lenders cap property age |
| `existing_mortgage` | Is there any existing loan/mortgage on the property? | LAP | Keep | 7 |  | obligation / BT |
| `mortgage_lender` | Which lender and what is the outstanding? | LAP | Keep | 7 |  | obligation / BT |
| `end_use` | What is the end-use of the loan? | LAP | Keep | 3 |  | LAP end use |
| `wc_limit` | How much Working Capital limit is required? **(needed to match)** | WC | Keep | 3 |  | WC amount |
| `turnover_3y` | What was the turnover in each of the last 3 financial years? (oldest t **(needed to match)** | WC CAR(BP) | Keep | 8 | eligibility,rules | WC assessment |
| `biz_name` | What is the business name? | WC | Drop |  |  | description (personal) |
| `biz_does` | What exactly does the business do? | WC BL | Drop |  |  | description |
| `industry` | Which industry does the business belong to? | WC | Decide | 16 |  | some lenders exclude industries |
| `constitution` | What is the constitution? | WC BL CAR(BP) | Keep | 16 | doc_checklist,workflow | now for every self-employed business |
| `biz_pin` | What is the business/factory PIN code? | WC BL | Keep | 4 |  | now for every self-employed applicant |
| `profit_3y` | What was the net profit in each of the last 3 financial years? (oldest | WC CAR(BP) | Keep | 8 | eligibility | WC / ITR assessment |
| `net_worth` | What is the latest Net Worth/Capital? | WC | Keep | 8 | doc_calc,formulas | WC assessment |
| `debtors` | What are the current Debtors? | WC | Keep | 8 | calc_masters,formula_masters,products | WC drawing power |
| `creditors` | What are the current Creditors? | WC | Keep | 8 | calc_masters,formula_masters,products | WC drawing power |
| `stock` | What is the current Stock/Inventory? | WC | Keep | 8 | calc_masters,formula_masters,products | WC drawing power |
| `gst_sales_latest` | What are the latest month GST sales? | WC | Keep | 8 |  | GST surrogate |
| `main_bank` | Which bank holds the main current account? | WC BL CAR(BP) | Drop |  |  | no checkpoint |
| `credits_12m` | What are the total banking credits for the last 12 months? | WC BL | Keep | 8 |  | banking surrogate |
| `abb` | What is the approximate Average Bank Balance (ABB)? | WC BL | Keep | 8 | calc_masters,calc_question,doc_policy,entities,formula_ma... | banking surrogate (now any self-employed) |
| `bounces_6m` | Were there cheque/EMI bounces in the last 6 months? | WC CAR | Keep | 6 | rules | now for every loan |
| `existing_ccod` | Is there an existing CC/OD facility? | WC | Keep | 9 |  | facility |
| `ccod_bank` | Which bank? | WC | Drop |  |  | description |
| `ccod_limit` | What is the sanctioned CC/OD limit? | WC | Keep | 9 |  | facility / BT |
| `ccod_util` | What is the current utilization/outstanding? | WC | Keep | 7 |  | obligation |
| `collateral` | Is collateral property available? | WC | Keep | 18 |  | secured or not |
| `collateral_value` | What is the approximate market value of the collateral? | WC | Keep | 19 |  | LTV input |
| `itr_turnover` | What is the latest ITR turnover? | BL | Keep | 8 |  | ITR method |
| `cmr` | What is the CMR? (score, or 'Do Not Know') | BL ML CE OTH | Keep | 6 |  | MSME bureau score |
| `bl_running` | How many existing Business Loans are running? | BL | Keep | 7 |  | obligations |
| `unsecured_running` | How many unsecured loans are currently running? | BL | Keep | 7 | rules | unsecured-loans rule |
| `enquiries_3m` | How many loan enquiries were made in the last 3 months? | BL | Decide | 6 | case_flags,rules | replace with enquiries_6m (checkpoint asks 6 months) |
| `bounce_overdue` | Is there any EMI/cheque bounce or overdue? | BL | Keep | 6 | case_flags,rules | overdue rule |
| `salary_mode` | Is salary received by Bank Transfer, Cheque or Cash? **(needed to match)** | PL | Keep | 14 | case_flags,rules,workflow | now for every salaried applicant; add IMPS/RTGS/NEFT |
| `office_pin` | What is the office PIN code? | PL | Keep | 4 |  | workplace PIN (salaried) |
| `existing_pl` | Is there an existing Personal Loan? | PL | Keep | 21 | case_flags | PL BT |
| `pl_outstanding` | What is the outstanding on the existing Personal Loan? | PL | Keep | 21 | case_flags | PL BT |
| `profession` | What is the profession? **(needed to match)** | PRL | Keep | 17 |  |  |
| `practice_years` | How many years has the customer been practicing? **(needed to match)** | PRL | Keep | 17 | rules | practice-years rule |
| `qualification` | What is the qualification? | PRL | Keep | 17 |  | now for every professional |
| `specialization` | What is the specialization? | PRL | Drop |  |  | no checkpoint |
| `registration` | Is professional registration available? | PRL | Keep | 17 |  | now for every professional |
| `owns_premises` | Does the customer own the clinic/office? | PRL | Keep | 5 |  | ownership of premises |
| `gross_receipts` | What are the annual gross receipts? | PRL | Keep | 17 |  | now for every professional |
| `credits_annual` | What are the annual banking credits? | PRL | Keep | 8 |  | banking surrogate |
| `machine` | Which machine is being purchased? **(needed to match)** | ML | Keep | 3 |  | asset |
| `invoice_amt` | What is the invoice amount including GST? **(needed to match)** | ML | Keep | 19 | rules | asset value |
| `machine_cond` | Is the machine New or Used? | ML | Keep | 18 |  | new / used asset |
| `brand` | Who is the manufacturer/brand? | ML | Drop |  |  | description |
| `model` | What is the machine model? | ML CE | Drop |  |  | description |
| `supplier` | Who is the supplier? | ML CE | Drop |  |  | description |
| `supplier_loc` | Where is the supplier located? | ML | Drop |  |  | description |
| `basic_cost` | What is the basic machine cost? | ML | Keep | 19 |  | asset value |
| `margin` | How much margin will the customer contribute? | ML | Keep | 19 |  | LTV / margin |
| `install_pin` | Where will the machine be installed? (PIN code) | ML | Keep | 4 |  | asset location |
| `machine_use` | What will the machine be used for? | ML | Drop |  |  | description |
| `city` | What is the customer's current city? | CAR | Decide |  |  | car intake (see decision 2) |
| `res_address` | What is the customer's current residential address? | CAR | Decide |  |  | car intake (see decision 2) |
| `perm_address_diff` | Is the permanent address different from the current address? | CAR | Decide |  |  | car intake (see decision 2) |
| `perm_address` | What is the permanent address? | CAR | Decide |  |  | car intake (see decision 2) |
| `years_at_address` | How long has the customer lived at the current address (years)? | CAR | Decide |  |  | car intake (see decision 2) |
| `applicant_type` | What is the applicant type? | CAR | Decide |  |  | car intake (see decision 2) |
| `tenure_months` | For what tenure (months)? | CAR | Decide |  |  | car intake (see decision 2) |
| `affordable_emi` | What EMI can the customer afford each month? | CAR | Decide |  |  | car intake (see decision 2) |
| `down_payment` | How much down payment can the customer contribute? (0 for a refinance) | CAR | Decide |  | profile | car intake (see decision 2) |
| `down_payment_source` | What is the source of the down payment? | CAR | Decide |  |  | car intake (see decision 2) |
| `car_txn` | Which type of car-loan requirement does the customer have? **(needed to match)** | CAR | Decide |  |  | car intake (see decision 2) |
| `car_make` | What is the car's make? **(needed to match)** | CAR | Decide |  |  | car intake (see decision 2) |
| `car_model` | What are the model and variant? **(needed to match)** | CAR | Decide |  |  | car intake (see decision 2) |
| `fuel_type` | What is the fuel type? | CAR | Decide |  |  | car intake (see decision 2) |
| `exshowroom` | What is the ex-showroom price? | CAR | Decide |  |  | car intake (see decision 2) |
| `onroad` | What is the on-road price? **(needed to match)** | CAR | Decide |  | rules | car intake (see decision 2) |
| `dealer` | Which dealer is selling the car (name and location)? | CAR | Decide |  |  | car intake (see decision 2) |
| `quotation` | Is there a dated quotation / proforma invoice? | CAR | Decide |  |  | car intake (see decision 2) |
| `quotation_expiry` | When does the quotation expire? | CAR | Decide |  |  | car intake (see decision 2) |
| `vehicle_use` | Is the car for personal or commercial use? **(needed to match)** | CAR | Decide |  |  | car intake (see decision 2) |
| `joining_date` | When did the customer join this employer? | CAR(S) | Decide |  |  | car intake (see decision 2) |
| `employment_type` | Is the job permanent, contractual or on probation? | CAR(S) | Decide |  |  | car intake (see decision 2) |
| `salary_fixed_variable` | How much of the salary is fixed, and how much variable? | CAR(S) | Decide |  |  | car intake (see decision 2) |
| `salary_regular` | Are the salary credits regular? | CAR(S) | Decide |  |  | car intake (see decision 2) |
| `salary_docs` | Can the customer provide recent salary slips and bank statements? | CAR(S) | Decide |  |  | car intake (see decision 2) |
| `job_change` | Any recent job change, employment gap or notice period? | CAR(S) | Decide |  |  | car intake (see decision 2) |
| `job_change_detail` | What are the details? | CAR(S) | Decide |  |  | car intake (see decision 2) |
| `residence_type` | Which residence / business-premises profile applies? **(needed to match)** | CAR | Decide |  |  | car intake (see decision 2) |
| `property_owner` | Is the property owned by the customer, jointly, or by a family member? | CAR | Decide |  | profile | car intake (see decision 2) |
| `owner_name` | Whose name is on the ownership proof? | CAR | Decide |  |  | car intake (see decision 2) |
| `prop_in_city` | Is the property in the customer's current city? | CAR | Decide |  |  | car intake (see decision 2) |
| `address_docs` | What current-address and property documents can the customer provide? | CAR | Decide |  |  | car intake (see decision 2) |
| `private_only` | Is the car strictly for private use? | CAR | Decide |  |  | car intake (see decision 2) |
| `attached_operation` | Will it be attached to a company, aggregator, rental service or paid o **(needed to match)** | CAR | Decide |  |  | car intake (see decision 2) |
| `bureau_report` | Which bureau's report is it, and of what date? | CAR | Decide |  |  | car intake (see decision 2) |
| `active_loans` | Which loans and cards are active, with EMI, outstanding and repayment  | CAR | Decide |  |  | car intake (see decision 2) |
| `restructured` | Any restructuring, or a default on a loan the customer guaranteed? | CAR | Decide |  |  | car intake (see decision 2) |
| `bounce_detail` | When, and have they been regularised? | CAR | Decide |  |  | car intake (see decision 2) |
| `rejections_enquiries` | Any recent loan rejections or multiple enquiries? | CAR | Decide |  |  | car intake (see decision 2) |
| `rejection_detail` | What are the details (lenders, when, how many enquiries)? | CAR | Decide |  |  | car intake (see decision 2) |
| `bureau_consent` | Does the customer authorise a bureau check and agree to clarify any di **(needed to match)** | CAR | Decide |  |  | car intake (see decision 2) |
| `doc_kyc` | Can the customer provide PAN and a valid ID / address proof? | CAR | Decide |  |  | car intake (see decision 2) |
| `kyc_match` | Do the names and addresses match across the documents? | CAR | Decide |  |  | car intake (see decision 2) |
| `doc_income` | Which income proofs and bank statements are available? | CAR | Decide |  |  | car intake (see decision 2) |
| `doc_quote` | Is the dealer quotation available? | CAR | Decide |  |  | car intake (see decision 2) |
| `answers_conflict` | Do any answers conflict with the documents? **(needed to match)** | CAR | Decide |  |  | car intake (see decision 2) |
| `conflict_detail` | Which answers conflict, and how? | CAR | Decide |  |  | car intake (see decision 2) |
| `exceptions_reviewed` | Have these points been reviewed with the customer? **(needed to match)** | CAR | Decide |  |  | car intake (see decision 2) |
| `business_city` | Where is the business located? | CAR(BP) | Decide |  |  | car intake (see decision 2) |
| `ownership_share` | What is the customer's ownership share in the business (%)? | CAR(BP) | Decide |  |  | car intake (see decision 2) |
| `income_amt` | What is the customer's monthly net income after business expenses? **(needed to match)** | CAR(BP) | Decide |  | eligibility | car intake (see decision 2) |
| `turnover_ytd` | What is the turnover in the current financial year to date? | CAR(BP) | Decide |  |  | car intake (see decision 2) |
| `has_current_account` | Does the business have a current account? | CAR(BP) | Decide |  |  | car intake (see decision 2) |
| `registrations` | Which registrations does the business have (ITR, GST, Udyam, Shop Act, | CAR(BP) | Decide |  |  | car intake (see decision 2) |
| `files_itr` | Does the customer file ITR? **(needed to match)** | CAR(BP) | Decide |  |  | car intake (see decision 2) |
| `itr_years` | For which financial years has ITR been filed? | CAR(BP) | Decide |  |  | car intake (see decision 2) |
| `itr_docs` | Can the customer provide ITR acknowledgements, computation and financi | CAR(BP) | Decide |  |  | car intake (see decision 2) |
| `veh_cost` | What is the vehicle cost? **(needed to match)** | CV | Keep | 19 | rules | asset value |
| `buyer_type` | Is the customer a First-Time Buyer or Fleet Owner? **(needed to match)** | CV | Keep | 15 |  | CV fleet experience |
| `biz_income` | What is the monthly business income? **(needed to match)** | CV | Keep | 7 | eligibility | income |
| `veh_cond` | Is the vehicle New or Used? | CV | Keep | 18 |  | new / used |
| `veh_type` | What is the vehicle type? | CV | Keep | 18 |  | asset type |
| `veh_model` | What are the make and model? | CV | Drop |  |  | description |
| `dealer_loc` | Where is the dealer located? | CV | Drop |  |  | description |
| `rto` | What is the RTO location? | CV | Decide | 4 |  | some CV lenders restrict by RTO |
| `veh_use` | What will the vehicle be used for? | CV | Drop |  |  | description |
| `equip_cost` | What is the equipment cost? **(needed to match)** | CE | Keep | 19 | rules | asset value |
| `equipment` | Which equipment is required? | CE | Keep | 18 |  | asset type |
| `equip_cond` | Is it New or Used? | CE | Keep | 18 |  | new / used |
| `manufacturer` | Who is the manufacturer? | CE | Drop |  |  | description |
| `customer_contribution` | What is the customer contribution? | CE | Keep | 19 |  | margin |
| `units_owned` | How many equipment units does the customer currently own? | CE | Keep | 15 |  | CE experience |
| `work_orders` | Are Work Orders/Contracts available? | CE | Keep | 8 |  | CE cash-flow assessment |
| `course` | Which course will the student pursue? **(needed to match)** | EDU | Keep | 3 |  | EDU |
| `country` | In which country? **(needed to match)** | EDU | Keep | 3 |  | EDU |
| `course_cost` | What is the total course cost? **(needed to match)** | EDU | Keep | 19 | calc_masters,formula_masters,products | EDU amount basis |
| `coapp_income` | What is the co-applicant's annual income? **(needed to match)** | EDU | Keep | 7 | eligibility | EDU income |
| `student_age` | What is the student age? | EDU | Keep | 2 |  | EDU |
| `institute` | Which university/institute? | EDU | Decide | 3 |  | lenders keep approved-institute lists |
| `admission` | Is admission confirmed? | EDU | Keep | 3 |  | EDU |
| `course_duration` | What is the course duration? | EDU | Drop |  |  | description |
| `prev_qualification` | What is the previous qualification? | EDU | Drop |  |  | description |
| `academic_score` | What is the academic percentage/CGPA? | EDU | Decide | 3 |  | some lenders set a minimum |
| `tuition` | What are the tuition fees? | EDU | Keep | 19 |  | EDU amount basis |
| `living_exp` | What are the estimated living expenses? | EDU | Keep | 19 |  | EDU amount basis |
| `edu_secured` | Is a Secured or Unsecured loan required? | EDU | Keep | 18 |  | secured or not |
| `coapplicant` | Who is the co-applicant? | EDU | Drop |  |  | personal |
| `coapp_cibil` | What is the co-applicant CIBIL score? | EDU | Keep | 6 |  | co-applicant CIBIL |
| `edu_collateral_value` | What is the collateral property value? | EDU | Keep | 19 |  | LTV |
| `tenant_cat` | What is the tenant category? **(needed to match)** | LRD | Keep | 8 |  | LRD assessment |
| `monthly_rent` | What is the monthly rent? **(needed to match)** | LRD | Keep | 8 | calc_masters,eligibility,formula_masters,products | LRD income |
| `tenant` | Who is the tenant? | LRD | Drop |  |  | personal |
| `lease_start` | When did the lease start? | LRD | Keep | 8 |  | LRD |
| `lease_expiry` | What is the lease expiry date? | LRD | Keep | 11 |  | LRD tenure is capped by lease |
| `lockin_expiry` | When does the lock-in period expire? | LRD | Keep | 8 |  | LRD |
| `rent_escalation` | What is the rent escalation percentage? | LRD | Keep | 8 |  | LRD |
| `rent_bank` | Which bank receives the rent? | LRD | Drop |  |  | no checkpoint |
| `existing_loan` | Is there an existing loan on the property? | LRD | Keep | 7 |  | obligation / BT |
| `project_cost` | What is the total project cost? **(needed to match)** | CF | Keep | 19 | calc_masters,formula_masters | CF |
| `pct_complete` | What percentage of construction is complete? **(needed to match)** | CF | Keep | 18 |  | CF |
| `developer` | What is the developer/builder name? | CF | Drop |  |  | personal / description |
| `dev_years` | How many years has the developer been in business? | CF | Keep | 15 |  | CF developer vintage |
| `proj_completed` | How many projects have been completed? | CF | Keep | 15 |  | CF track record |
| `proj_ongoing` | How many projects are ongoing? | CF | Keep | 15 |  | CF |
| `project_name` | What is the project name? | CF | Drop |  |  | description |
| `project_pin` | What is the project PIN code? | CF | Keep | 4 |  | CF |
| `land_owned` | Is the land owned by the developer? | CF | Keep | 5 |  | CF land ownership |
| `promoter_contribution` | How much promoter contribution has been invested? | CF | Keep | 19 |  | CF margin |
| `units_total` | How many total units are there? | CF | Keep | 8 |  | CF cash flow |
| `units_sold` | How many units are sold? | CF | Keep | 8 |  | CF |
| `collection` | How much collection has been received? | CF | Keep | 8 |  | CF |
| `receivables` | What are the pending receivables? | CF | Keep | 8 | calc_masters,formula_masters | CF |
| `existing_proj_loan` | Is there an existing project loan? | CF | Keep | 7 |  | obligation / BT |
| `proj_loan_detail` | Who is the lender and what is the outstanding? | CF | Keep | 7 |  | obligation / BT |
| `other_kind` | What kind of 'Other' loan is this? | OTH | Keep | 3 |  |  |
| `cip_property` | Which property is being purchased? | OTH | Drop |  |  | description |
| `midc` | Is it located in MIDC/Industrial Zone? | OTH | Keep | 18 |  | industrial zone |
| `land_building` | Is it Land Only or Land + Building? | OTH | Keep | 18 |  |  |
| `purchase_price` | What is the purchase price? | OTH | Keep | 19 |  | LTV input |
| `own_business` | Will the property be used for the customer's own business? | OTH | Keep | 18 |  | occupancy |

Totals: 123 keep, 28 drop, 65 decide (216 questions).

### New checkpoint questions

| Key | Checkpoint | Asked for | Note |
|---|---|---|---|
| `tenure_months` | 2 | every loan except car (already asked there) | car's tenure_months, for every loan |
| `biz_pin` | 4 | self-employed | existing for WC/BL |
| `ownership_proof` | 5 | every loan except car (the car intake asks it) | new |
| `overdue_6m` | 6 | every loan | new; Do Not Know allowed |
| `max_dpd_6m` | 6 | every loan | new; Do Not Know allowed |
| `enquiries_6m` | 6 | every loan | new; Do Not Know allowed |
| `bounces_6m` | 6 | every loan | existing for WC/car |
| `card_dues` | 7 | every loan | new; Do Not Know allowed |
| `income_method` | 8 | self-employed | new |
| `facility` | 9 | BL, WC, LAP, machinery | new |
| `insurance_wanted` | 12 | every loan | new |
| `salary_credits` | 13 | salaried | new; Do Not Know allowed |
| `salary_mode` | 14 | salaried | existing for PL |
| `constitution` | 16 | self-employed business | existing for WC/BL/car |
| `qualification` | 17 | self-employed professional | existing for PRL |
| `registration` | 17 | self-employed professional | existing for PRL |
| `gross_receipts` | 17 | self-employed professional | existing for PRL |
| `occupancy` | 18 | HL, LAP, LRD, Other (property) | new |
| `employer_category` | 20 | personal loan | new; Do Not Know allowed |
| `bt_app_loan` | 21 | personal loan | new |
| `bt_credit_card` | 21 | personal loan | new |
