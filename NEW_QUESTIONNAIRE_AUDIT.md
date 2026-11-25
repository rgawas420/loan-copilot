# New category-wise questionnaire: Stage 0 audit (2026-11-25)

This is Stage 0 of [NEW_QUESTIONNAIRE_PROMPT.md](NEW_QUESTIONNAIRE_PROMPT.md). No product code changed. It covers:
1. where the old questionnaire is used;
2. what today's flow asks;
3. how each PDF question becomes answers, and which checkpoint each answers;
4. the question count per path;
5. the keys the code reads that the new questions would no longer fill;
6. other findings;
7. the decisions for the user.

The counts in sections 2 and 3 were measured from the code (scripts walked `questionnaire.next_question` for every
loan type and profile, and searched the readers for key names). They were not estimated.

---

## 1. Where the old questionnaire is used (confirmed by code search)

Section 2 of the prompt is confirmed, with these additions and corrections.

| Place | Use | Change needed |
|---|---|---|
| `app/api/accounts.py` (`next_payload`, `prune_case`) | copies a loan case into the case sheet; the case checklist route | read through the registry |
| `app/intelligence/rule_store.py`, `app/rag/official_answer.py`, `app/rag/lender_eligibility.py`, `app/services/report_blueprints.py` | import `LOAN_TYPES` | unchanged unless a type is added or removed (decisions 1, 2, 4) |
| `app/services/support.py` (`label_of`, `llm_safe_case`) | the case preview in Help & Support | labels for the new keys; new personal keys stay out |
| `app/services/answer_log.py` (`PERSONAL_KEYS`) | strips names from the answer log | add the new name keys |
| `app/rag/intake.py` (`field_catalogue`) | the free-text reader's **existing model call** lists every question key | see finding F3 |
| `app/rag/equipment.py` | the CE credit report | **no change**: it reads its own fields, extracted from the chat text, not questionnaire keys |

Every other file in prompt section 2 is confirmed as listed.

---

## 2. What today's flow asks (measured)

Questions asked per loan type, all three profiles together, with the first option taken at each branch:

| Loan type | Today | Today with `LOAN_CHECKLIST=on` |
|---|---|---|
| Home Loan | 33 | 42 |
| LAP | 35 | 44 |
| Working Capital | 36 | 41 |
| Business Loan | 26 | 33 |
| Personal Loan | 21 | 34 |
| Professional Loan | 19 | 26 |
| Machinery Loan (old set, switch off) | 25 | 32 |
| Car Loan (flowchart intake) | 79 | 84 |
| Commercial Vehicle | 19 | 27 |
| Construction Equipment | 22 | 30 |
| Education Loan | 26 | 34 |
| LRD | 23 | 33 |
| Construction Finance | 27 | 36 |
| Other | 24 | 35 |

Across all modules there are **304 question keys**:
- **96 are read by code that decides or calculates**: rules, eligibility, checklist, red flags, the documents list.
  These must stay filled (section 5).
- **201 are read by no code at all.** They only reach the answer as case context for the model.

---

## 3. Proposed answers per PDF question

How to read the tables:
- `key` is an existing key, kept with its meaning. `key`* is a new key.
- Types: money, yrs (years), count, pin, age, cibil, %, date, text, choice [..], list (amount list "previous year /
  latest year"), tick (tick-several chips), YND (Yes / No / Do Not Know).
- **M** means the answer is needed to match lenders. **DK** means "Do Not Know" is offered.
- CP is the app checkpoint it answers (`app/rag/checklist.py`): 1 profile, 2 age, 3 loan type, 4 PIN,
  5 ownership proof, 6 CIBIL, 7 FOIR, 8 assessment, 9 facility, 10 rate, 11 tenure, 12 insurance, 13 employment,
  14 salary mode, 15 business history, 16 constitution, 17 professional, 18 property, 19 LTV, 20 employer
  category, 21 BT.
- "Two-year" money lists reuse the business intakes' keys (`turnover_2y`, `profit_2y`, `receipts_2y`,
  `income_2y`). The readers' `turnover` / `net_profit` / `gross_receipts` are then derived from the latest year
  (section 5).
- Name keys (people, firms, lenders, institutions) are marked (name). They go into `PERSONAL_KEYS` / `NAME_KEYS`.

The common customer details (name, mobile, current-overdue, settled, urgency) are not in the PDF. Decision 5.

### 3.1 Personal Loan (PDF p2), 12 questions; profile fixed: Salaried

| # | Answers | CP |
|---|---|---|
| 1 | `loan_amount` money **M** | 3 |
| 2 | `net_salary` money **M** | 7, 20 |
| 3 | `pin` pin **M** | 4 |
| 4 | `perm_pin`* pin | 4 |
| 5 | `age` **M** | 2 |
| 6 | `current_job_years` yrs **M** | 13 |
| 7 | `cibil` **M** | 6 |
| 8 | `overdue_6m` count DK; `max_dpd_6m` count DK (only when overdues > 0) | 6 |
| 9 | `enquiries_1m`* count DK | 6 |
| 10 | `existing_emi` money **M** | 7 |
| 11 | `salary_mode` choice [NEFT / IMPS / RTGS, Cheque, Cash] (stored as today's values) **M** | 14 |
| 12 | `app_loans_count`* count; `cards_count`* count; `bt_app_loan` YND, `bt_app_amount`; `bt_credit_card` YND, `bt_card_amount` | 21 |

**18 answers.** Page-1 points the PL list does not ask:
- company category (`employer_category`, page-1 point 18);
- months of salary credits (point 3);
- ownership proof (point 4);
- tenure (point 15).

### 3.2 Business Loan A, self-employed business owner (p3), 12 questions; profile fixed: Self-Employed Business

| # | Answers | CP |
|---|---|---|
| 1 | `loan_amount` **M**; `end_use` choice; `tenure_months` | 3, 11 |
| 2 | `age` **M** | 2 |
| 3 | `pin` **M**; `perm_pin`*; `biz_pin` | 4 |
| 4 | `biz_does` text; `constitution` choice **M** | 16 |
| 5 | `business_years` yrs **M**; `premises_owned` choice [Owned, Rented] | 15, 5 |
| 6 | `turnover_2y` list **M**; `profit_2y` list **M** | 8 |
| 7 | `itr_income` money **M**; `biz_itr_gst`* tick [Business ITR, GST returns] | 8 |
| 8 | `main_bank` (name); `credits_monthly` money; `abb` money **M** | 8 |
| 9 | `cibil` **M**; `enquiries_1m`* DK; `overdue_6m` DK; `max_dpd_6m` DK (when > 0) | 6 |
| 10 | `existing_emi` **M**; `bl_outstanding`*; `app_loan_outstanding`* DK; `card_dues` DK | 7 |
| 11 | `existing_ccod` Yes/No; `ccod_limit`, `ccod_util` (when Yes) | 7, 9 |
| 12 | `bt_needed`* Yes/No; `bt_lender` (name), `bt_outstanding`, `bt_topup` (when Yes) | 21 |

**Up to 33 answers.** Not asked: the assessment program (`income_method`, point 13) and the facility TL/CC/OD
(point 14).

### 3.3 Business Loan B, self-employed professional (p3-4), 12 questions; profile fixed: Self-Employed Professional

| # | Answers | CP |
|---|---|---|
| 1 | `loan_amount` **M**; `end_use`; `tenure_months` | 3, 11 |
| 2 | `age` **M** | 2 |
| 3 | `pin` **M**; `perm_pin`*; `office_pin` | 4 |
| 4 | `profession` choice; `qualification` text; `registration` YND | 17 |
| 5 | `prof_exp_years`* yrs; `practice_years` yrs **M** | 15 |
| 6 | `practice_mode`* choice [Independently, Through a firm]; `practice_share`* % (firm) | 17 |
| 7 | `receipts_2y` list **M**; `income_2y` list **M** | 17, 8 |
| 8 | `prof_credits_monthly`* money; `main_bank` (name) | 8 |
| 9 | `cibil` **M**; `enquiries_1m`*; `overdue_6m`; `max_dpd_6m` | 6 |
| 10 | `existing_emi` **M**; `prof_loan_outstanding`*; `equip_loan_outstanding`*; `app_loan_outstanding`*; `card_dues` | 7 |
| 11 | `income_docs`* tick [ITRs, 6 months' bank statements, Fee receipts, Retainer agreements] | 8 |
| 12 | `bt_needed`*; `bt_lender` (name), `bt_outstanding`, `bt_topup` | 21 |

**Up to 32 answers.** Not asked: the constitution (point 20).

### 3.4 Home Loan (p5-7): 10 common questions + one of A-D (7 each)

**Common questions**

| # | Answers | CP |
|---|---|---|
| 1 | `loan_amount` **M**; `tenure_months`; `affordable_emi` | 3, 11, 7 |
| 2 | `profile` **M**; `age` **M**; `applicants`* choice [Alone, With co-applicant(s)]; `coapp_count`*, `coapp_age`*, `income_considered`* (with co-applicants) | 1, 2 |
| 3 | `pin` **M**; `perm_pin`*; `office_pin`; `prop_pin` **M** | 4 |
| 4 | salaried: `employer` (name); `current_job_years` **M**; `net_salary` **M**; `salary_mode` **M**; `salary_bank` (name) | 13, 14, 7 |
| 5 | self-employed: `business_nature` / `profession`; `constitution` **M**; `business_years` / `practice_years` **M** | 15, 16 |
| 6 | self-employed: `turnover_2y` / `receipts_2y` list **M**; `income_2y` list **M** | 8 |
| 7 | `cibil` **M**; `coapp_cibil` (co-applicants); `enquiries_1m`* DK; `enquiries_6m` DK | 6 |
| 8 | `overdue_6m` DK; `max_dpd_6m` DK; `bounces_6m` YND | 6 |
| 9 | `existing_emi` **M**; `card_dues` DK; `app_loan_outstanding`* DK | 7 |
| 10 | `income_docs`* tick [Salary slips, Form 16, ITRs, GST returns, Bank statements] | 8 |

Then `hl_purpose` choice [Builder purchase, Resale purchase, Balance transfer, Self-construction] **M** (today's key,
with new options).

**A. Builder purchase**

| # | Answers | CP |
|---|---|---|
| 1 | `builder` (name); `project_name` (name); `project_wing`* text | 18 |
| 2 | `prop_type` choice **M**; `carpet_area`* ; `floor`* | 18 |
| 3 | `possession` **M**; `possession_date`* (under construction) | 18 |
| 4 | `agreement_value` **M**; `extra_charges`*; `own_paid`* | 19 |
| 5 | `rera` YND; `rera_no`*; `approved_banks`* text | 18 |
| 6 | `builder_docs`* tick [Allotment letter, Agreement for sale, Sanctioned plan, Commencement certificate, Demand letter] | 5 |
| 7 | `demand_now`*; `demand_due`* date; `oc_available`* YND (ready) | 18 |

**B. Resale purchase**

| # | Answers | CP |
|---|---|---|
| 1 | `prop_type` **M**; `prop_age`; `floor`*; `occupancy` | 18 |
| 2 | `legal_cat` choice **M** | 18 |
| 3 | `agreement_value` **M**; `market_value` DK; `own_contribution` | 19 |
| 4 | `owners_count`*; `all_owners_sign`* YND; `inheritance_poa`* YND | 5 |
| 5 | `resale_docs`* tick [Registered deed, Previous title documents, Sanctioned plan, Occupancy certificate] | 5 |
| 6 | `seller_loan`* Yes/No; `mortgage_lender` (name); `seller_foreclosure`* | 18 |
| 7 | `token_paid`*; `registration_date`* date; `final_payment_date`* date | |

**C. Balance transfer**

| # | Answers | CP |
|---|---|---|
| 1 | `bt_lender` (name); `bt_sanction_date`; `bt_orig_amount` | 21 |
| 2 | `bt_outstanding` **M**; `bt_roi`; `bt_emi`; `bt_tenure_left` | 21 |
| 3 | `bt_reason`* choice [Lower rate, Lower EMI, Top-up] | 21 |
| 4 | `bt_emis_paid`*; `bt_bounce_12m` YND | 6 |
| 5 | `bt_topup`; `bt_topup_purpose`; `market_value` DK | 19 |
| 6 | `bt_docs`* tick [Loan statement, Foreclosure letter, List of original documents] | |
| 7 | `fully_disbursed`* Yes/No; `undisbursed`*, `builder_payable`* (when No) | |

**D. Self-construction**

| # | Answers | CP |
|---|---|---|
| 1 | `plot_owner` (name); `title_registered`* YND; `plot_charge`* YND | 5 |
| 2 | `plot_area`; `plot_legal`; `plot_value` | 18, 19 |
| 3 | `plan_authority`*; `approved_plan` YND; `construction_permission`* YND | 18 |
| 4 | `builtup_area`*; `floors`*; `building_use`* [Residential, Mixed-use] | 18 |
| 5 | `constr_cost` **M**; `architect_est` YND | 19 |
| 6 | `constr_stage`; `spent_so_far`*; `more_contribution`* | 19 |
| 7 | `next_stage_funding`*; `completion_date`* | |

**Home Loan totals:**
- 26 to 29 common answers;
- 1 purpose question;
- 17 to 20 answers for the chosen section.

That is **about 45 to 49 answers**, compared with 33 today. Not asked: salary credits (point 3), ownership proof
(point 4) except for resale, the assessment program (point 13), and the PL-only points.

### 3.5 LAP (p8-10): A + B for everyone, then C (TL) or D (OD), and E for a BT / top-up

**A. Customer profile**

| # | Answers | CP |
|---|---|---|
| 1 | `loan_amount` **M**; `end_use`; `needed_by`* date | 3 |
| 2 | `profile` **M**; `age` **M**; `applicants`*; `coapp_count`*, `coapp_age`*, `income_considered`* | 1, 2 |
| 3 | `pin` **M**; `perm_pin`*; `office_pin` / `biz_pin` | 4 |
| 4 | salaried: `employer` (name); `current_job_years` **M**; `net_salary` **M**; `salary_mode` **M** | 13, 14 |
| 5 | business: `biz_does`; `constitution` **M**; `business_years` **M** | 15, 16 |
| 6 | professional: `qualification`; `practice_years` **M** | 17 |
| 7 | self-employed: `turnover_2y` / `receipts_2y` **M**; `profit_2y` **M** | 8 |
| 8 | `income_docs`* tick [Salary slips, ITRs, GST returns, Rent agreements, Bank statements] | 8 |
| 9 | `existing_emi` **M**; `card_dues` DK; `existing_ccod`; `ccod_limit`, `ccod_util` (Yes) | 7, 9 |
| 10 | `cibil` **M**; `coapp_cibil`; `enquiries_1m`* DK; `overdue_6m` DK; `max_dpd_6m` DK | 6 |

**B. Property offered as security**

| # | Answers | CP |
|---|---|---|
| 1 | `prop_pin` **M**; `market_value` **M** DK | 4, 19 |
| 2 | `prop_type` choice [Flat, House, Shop, Office, Mixed-use, Factory, Warehouse, Open plot, Special-use] **M**; `special_use`* (special-use) | 18 |
| 3 | `occupancy` [Self-occupied, Rented, Partly rented, Vacant] | 18 |
| 4 | `prop_owner` (name); `owner_relation`; `all_owners_mortgage`* YND | 5 |
| 5 | `plot_area`; `builtup_area`*; `prop_age`; `constr_stage` | 18 |
| 6 | `approving_authority`*; `legal_cat` **M** | 18 |
| 7 | `prop_docs`* tick [Registered deed, Title chain, Property card / 7-12, Sanctioned plan, Occupancy certificate] | 5 |
| 8 | `title_issues`* tick [None, Title dispute, Inheritance, Power of attorney, Leasehold restriction, Differs from plan] | 18 |
| 9 | `existing_mortgage`; `mortgage_lender` (name), `mortgage_outstanding`* (Yes) | 18 |
| 10 | rented: `monthly_rent`; `tenant` (name); `lease_left_months`*; `lockin_left_months`* | 8 |

Then `facility` [Term loan (TL), Overdraft (OD)] (today's checkpoint-9 key) and `lap_bt`* [Fresh, Balance transfer
/ top-up].

**C. TL**

| # | Answers |
|---|---|
| 1 | `tenure_months` |
| 2 | `affordable_emi` |
| 3 | `disbursal`* [At once, In stages]; `stage_dates`* |
| 4 | `income_source`*; `income_regular`* [Regular, Seasonal] |

**D. OD**

| # | Answers |
|---|---|
| 1 | `od_use_normal`*; `od_use_peak`* |
| 2 | `od_purpose`*; `collection_cycle`* |
| 3 | `credits_monthly`; `abb` |
| 4 | `od_type`* [Regular, Dropline, Hybrid] |
| 5 | `monthly_repay_capacity`* (dropline / hybrid) |
| 6 | existing CC/OD: `ccod_avg_util`*; `ccod_peak_util`*; `ccod_renewal`*; `ccod_excess`* |

**E. BT or top-up**

| # | Answers |
|---|---|
| 1 | `bt_lender` (name); `bt_facility`* [TL, OD]; `bt_sanction_date` |
| 2 | `bt_orig_amount`; `bt_outstanding`; `bt_closure`* |
| 3 | `bt_roi`; TL: `bt_emi`, `bt_tenure_left`; OD: `bt_limit`*, `bt_renewal`* |
| 4 | `bt_transfer_amount`*; `bt_topup`; `bt_topup_purpose` |
| 5 | `bt_switch`* [Same facility, TL to OD, OD to TL] |
| 6 | `bt_priority`* [Lower total cost, Lower EMI, Higher limit, Flexibility] |
| 7 | `bt_docs`* tick |

**LAP totals:** A has about 22-27 answers and B about 15-23. A TL case is **about 45-58 answers**, an OD case about
50-64, and a BT adds about 15. Today it is 35.

### 3.6 Working Capital (p11), 10 questions; profile fixed: Self-Employed Business

| # | Answers | CP |
|---|---|---|
| 1 | `wc_facility`* [CC, OD, WC term loan, LC, BG]; `end_use`; `loan_amount` **M** | 9, 3 |
| 2 | `biz_does`; `constitution` **M**; `business_years` **M** | 15, 16 |
| 3 | `biz_pin` **M**; `collateral_pin`* (with collateral) | 4 |
| 4 | `turnover_2y` **M**; `profit_2y` **M**; `gst_sales_ytd`* | 8 |
| 5 | `stock_days`; `debtor_days`; `creditor_days` | 8 |
| 6 | `stock`; `debtors`; `creditors`; `peak_need`* | 8 |
| 7 | `main_bank` (name); `credits_monthly`; `abb` **M**; `existing_emi` **M** | 7, 8 |
| 8 | `existing_limits`; `existing_outstanding`; `wc_request`* [Fresh, Enhancement, Takeover] | 9 |
| 9 | `cibil` **M**; `overdue_6m` DK; `bounces_6m` YND; `excess_drawings` YND; `enquiries_6m` DK | 6 |
| 10 | `collateral` [Property available, Collateral-free]; `collateral_owner`* (name), `collateral_value`, `collateral_mortgaged`* | 18, 19 |

**About 34 answers.** Not asked: **age** (point 2), the main promoter's or proprietor's.

**Professional OD (p11-12)**, profile Self-Employed Professional:

| # | Answers |
|---|---|
| 1 | `loan_amount`; `od_purpose`* |
| 2 | `age`; `profession`; `qualification`; `registration` |
| 3 | `practice_years`; `constitution` |
| 4 | `pin`; `office_pin`; `premises_owned` |
| 5 | `receipts_2y`; `income_2y`; `itr_available`* |
| 6 | `main_bank`; `credits_monthly`; `abb` |
| 7 | `od_use_normal`*; `od_use_peak`*; `collection_cycle`* |
| 8 | `od_request`* [Fresh, Enhancement, Takeover]; `bt_lender`; `ccod_limit`; `ccod_util`; `existing_emi` |
| 9 | `cibil`; `overdue_6m`; `enquiries_6m` |
| 10 | `od_type`* [Regular, Dropline]; `collateral`; `collateral_value` |

About 32 answers.

**Professional equipment finance (p12)**:

| # | Answers |
|---|---|
| 1 | `equipment_name`; `model`; `equip_cond` [New, Used] |
| 2 | `age`; `qualification`; `registration`; `practice_years` |
| 3 | `purchaser`* [Individual, Firm / company]; `install_pin` |
| 4 | `supplier` (name); `quotation` YND |
| 5 | `invoice_amt`; `margin`; `loan_amount`; `tenure_months` |
| 6 | used: `mfg_year`; `machine_condition`; `valuation` DK; `residual_life` DK |
| 7 | `equip_use`* [New practice, Expansion, Replacement]; `revenue_start`* |
| 8 | `receipts_2y`; `income_2y`; `monthly_gain` |
| 9 | `existing_emi`; `emi_capacity` |
| 10 | `cibil`; `overdue_6m`; `enquiries_6m` |

About 29-33 answers. Not asked: the constitution.

### 3.7 Machinery Loan (p13), 15 questions; profile fixed: Self-Employed Business

| # | Answers |
|---|---|
| 1 | `machine`; `model`; `capacity`* |
| 2 | `machine_cond` [New, Used]; `origin` [India, Imported] |
| 3 | `biz_does`; `constitution` **M**; `business_years` **M** |
| 4 | `install_pin` **M**; `premises_owned` |
| 5 | `mach_purpose` [New unit, Expansion, Replacement]; `production_start`* |
| 6 | `supplier` (name); `quotation` YND |
| 7 | `invoice_amt` **M**; `basic_cost` (before GST, for the eligible value) |
| 8 | `margin`; `advance_paid` |
| 9 | `loan_amount` **M**; `tenure_months`; `emi_capacity` |
| 10 | used: `mfg_year`; `machine_condition`; `valuation` DK; `residual_life` DK |
| 11 | `turnover_2y` **M**; `profit_2y` **M**; `fin_docs`* tick |
| 12 | `main_bank`; `credits_monthly`; `abb` |
| 13 | `existing_emi` **M**; `mach_loan_outstanding`*; `ccod_util_pct` |
| 14 | `cibil` **M**; `overdue_6m`; `enquiries_6m` |
| 15 | `monthly_gain`; `gain_basis`* |

About 35-39 answers. Compare **p29-30 industrial machinery, already built: 41**. See decision 1.

### 3.8 Car Loan (p14-16): `car_txn` [New car, Used car, Refinance of owned car, BT / top-up], then one section of 15

**A. New car**

| # | Answers |
|---|---|
| 1 | `car_make`; `car_model`; `fuel_type` |
| 2 | `applicant_type`; `vehicle_use` |
| 3 | `age`; `pin`; `office_pin` |
| 4 | salaried: `employer`; `current_job_years`; `net_salary` |
| 5 | self-employed: `business_years`; `turnover`; `income_amt` |
| 6 | `main_bank`; `income_docs`* |
| 7 | `existing_emi`; `card_dues` |
| 8 | `cibil`; `enquiries_1m`*; `overdue_6m` |
| 9 | `dealer` (name); `reg_city`* |
| 10 | `exshowroom`; `reg_cost`*; `insurance_premium`*; `accessories`* |
| 11 | `onroad` |
| 12 | `booking_advance`*; `down_payment` |
| 13 | `loan_amount`; `loan_covers`* tick |
| 14 | `tenure_months`; `affordable_emi` |
| 15 | `delivery_date`*; `payment_due`* |

About 34 answers plus `car_txn` and `profile`.

- **B. Used car:** about 36 answers. It adds `mfg_year`, `reg_date`, `seller_type`, `car_price`, `valuation`,
  `owner_no`, `km_run`, `car_issues`, `used_docs`*, `reg_state`*, `noc_status`*, `existing_hypo`, `hypo_lender`*,
  `hypo_outstanding`, `lender_noc`*, `rc_shows_lender`*, `current_reg_use`*.
- **C. Refinance:** about 35 answers, with the `refi_*` keys reused.
- **D. BT / top-up:** about 38 answers, with the `refi_*` and `topup_*` keys reused.

Today's flowchart intake asks about 79-84 questions, so the PDF Car is **shorter**. But it drops these flowchart
steps:
- the documents consistency check;
- residence type and rent agreement;
- bureau consent;
- the "who provides the missing items by when" step.

Not asked in any car section: the salary mode and the constitution.

### 3.9 Commercial Vehicle (p17-20): 10 common + 3 for the vehicle type + 2 for the loan type; profile fixed: Self-Employed Business

**Common questions**

| # | Answers |
|---|---|
| 1 | `loan_amount` **M**; `veh_use`; `tenure_months` |
| 2 | `applicant_type`; `age` **M** (the constitution is read from `applicant_type`) |
| 3 | `pin`; `biz_pin`; `op_base_pin`*; `rto` |
| 4 | `buyer_type`; `cv_experience_years`*; `cv_experience_role`* [Driver, Owner, Fleet operator] |
| 5 | `fleet_total`; `fleet_financed`; `existing_emi` **M** (the fleet EMI) |
| 6 | `veh_model`; `mfg_year`; `fuel_type` |
| 7 | `turnover`; `net_profit`; `biz_income` |
| 8 | `emi_capacity` |
| 9 | `cibil` **M**; `enquiries_1m`*; `overdue_6m` |
| 10 | `cv_records`* tick |

That is 27 answers. Then `veh_type` with 7 options (today 6), and 4 to 9 answers per type:

| Type | Answers |
|---|---|
| A. Light goods | goods, payload, routes, trip source, trips a month, rate per trip, who pays fuel |
| B. Heavy truck | cargo and routes, loaded trips, freight rate, empty-return share, payment days, whether the quote covers the whole vehicle |
| C. Tipper | hirer, months left on the work order, pay basis, minimum work, working days, who pays fuel |
| D. Refrigerated | goods and temperature, contract customer, chassis / body / refrigeration unit costs, contract revenue, months left, net after costs |
| E. Tanker | liquid, capacity, routes, hirer, rate, months left, tank builder, tank cost, approvals |
| F. Bus | use, seats, permit and its expiry, trips a day, net collections |
| G. Taxi | `operation_model`, driver, trips a day, net income |

Then `cv_request`* [New, Used, Refinance, BT / top-up] with 4 to 9 answers. **About 37 to 47 answers in total**,
compared with 19 today.

### 3.10 Construction Equipment (p21-23): 10 common + 3 for the equipment type + 2 for the loan type; profile fixed: Self-Employed Business

**Common questions**

| # | Answers |
|---|---|
| 1 | `loan_amount` **M**; `end_use`; `tenure_months` |
| 2 | `applicant_type`; `age` **M** |
| 3 | `biz_pin`; `site_pin`*; `site_by_date`* |
| 4 | `first_machine`* Yes/No; `ce_experience_years`* |
| 5 | `units_owned`; `ce_financed`*; `existing_emi` **M** |
| 6 | `manufacturer`; `model`; `capacity`*; `mfg_year` |
| 7 | `ce_use`* [Own project, Hired out]; `work_orders` YND |
| 8 | `turnover_2y`; `profit_2y`; `credits_monthly` |
| 9 | `emi_capacity` |
| 10 | `cibil` **M**; `enquiries_1m`*; `overdue_6m` |

That is 26 answers. Then `equipment` with the PDF's 7 types (today 5) and about 5 to 7 answers per type. Then
`ce_request`* [New, Used, Refinance, BT / top-up] with 4 to 6 answers. **About 37 to 40 answers**, compared with 22
today. The CE credit report is unaffected (section 1).

### 3.11 Education Loan (p24-26): `edu_path`* [Study in India, Study abroad, BT / extra funding], 15 each

**A. Study in India**

| # | Answers |
|---|---|
| 1 | `student_age`; `pin`; `perm_pin`* |
| 2 | `course`; `specialization`; `institute` (name); `campus`* |
| 3 | `admission` [Confirmed, Provisional, Not yet]; `admission_letter`* |
| 4 | `academic_score`; `entrance_rank`*; `backlogs_gaps`* YND |
| 5 | `course_start`*; `course_end`*; `course_mode`* |
| 6 | `edu_cost_items`* list [tuition / hostel / equipment / other]; `course_cost` is their sum |
| 7 | `edu_paid`*; `family_contribution`*; `scholarship`* |
| 8 | `loan_amount` **M**; `first_due`* |
| 9 | `coapplicant` (name); `coapp_age`*; `coapp_relation`* |
| 10 | `profile` (the co-applicant's occupation) **M**; `coapp_years`* |
| 11 | `coapp_income` **M**; `income_docs`* |
| 12 | `existing_emi` **M**; `other_dues`* |
| 13 | `cibil` (the co-applicant's) **M**; `student_cibil`* [score, Not available]; `overdue_6m` |
| 14 | `edu_secured` [Secured, Collateral-free]; `collateral_owner`*; `edu_collateral_value` |
| 15 | `interest_during_course`* YND; `emi_start_pref`* |

About 38 answers.

- **B. Study abroad:** about 40 answers. It adds `citizenship`*, `country`, `offer_type`*, `test_scores`*,
  `cost_currency`* with the costs in that currency (never converted at a guessed rate), `visa_status`* and
  `visa_needs`* tick.
- **C. BT / extra funding:** about 38 answers. It uses `bt_*` plus `edu_stage`* [Study, Moratorium, EMI],
  `unpaid_interest`*, `student_employer`* (name), `student_salary`*, `salary_currency`* and `edu_docs`* tick.

Today's Education flow is 26 questions. Not asked: the salary mode for a salaried co-applicant, and ownership proof.

### 3.12 LRD (p27), 15 questions

| # | Answers |
|---|---|
| 1 | `lrd_kind`* [Fresh, BT, Top-up]; `loan_amount` **M**; `end_use`; `tenure_months` |
| 2 | `prop_owner` (name); `constitution` [Individual + the usual options] **M**; `coowners_consent`* |
| 3 | `prop_type` **M**; `prop_pin` **M**; `market_value` **M** |
| 4 | `leased_share`* %; `tenant` (name); `tenants_count`*; `monthly_rent` **M** (the total credited, see 7) |
| 5 | `lease_registered`*; `lease_start`; `lease_expiry`; `lockin_expiry` |
| 6 | `early_exit`* YND; `notice_months`*; `renewal_option`* |
| 7 | `base_rent`*; `net_rent_credited`* (feeds `monthly_rent`) |
| 8 | `next_escalation`* date; `rent_escalation` %; `rent_free_due`* |
| 9 | `security_deposit`*; `deposit_adjustable`* |
| 10 | `rent_bank` (name); `rent_delays_12m`* YND |
| 11 | `escrow_ok`*; `tenant_ack`* |
| 12 | `owner_expenses_year`* |
| 13 | `existing_loan`; `mortgage_lender`; `mortgage_outstanding`*; `bt_emi`; `bt_closure`* |
| 14 | `existing_emi` **M**; `overdue_6m` |
| 15 | `lrd_docs`* tick |

About 41 answers, compared with 23 today. Not asked: **CIBIL score, age**, the borrower's own income, and
`profile`.

### 3.13 Construction Finance (p28), 15 questions; profile fixed: Self-Employed Business

| # | Answers |
|---|---|
| 1 | `loan_amount` **M**; `project_phase`*; `first_disbursement`* date |
| 2 | `developer` (name); `promoters` (name); `proj_completed`; `on_time_completed`* |
| 3 | `project_pin` **M**; `project_use`* [Residential, Commercial, Mixed-use] |
| 4 | `land_owned` [Developer owns, Development agreement, Landowner consent] (changed options); `land_docs`* tick |
| 5 | `approvals`* tick [RERA, Sanctioned plans, Commencement, Other]; `rera` derived |
| 6 | `units_total`; `saleable_area`*; `developer_share`* % |
| 7 | `project_cost` **M**; `cost_to_complete`* |
| 8 | `promoter_land`; `promoter_cash`; `promoter_balance_by`; `promoter_contribution` derived |
| 9 | `pct_complete`; `remaining_work`*; `committed_completion`* |
| 10 | `units_sold`; `sold_value`*; `collection`; `collections_overdue`* |
| 11 | `unsold_units`*; `recent_rate`*; `sold_6m`* |
| 12 | `cash_plan`* text (quarter by quarter); `repay_start`* |
| 13 | `existing_proj_loan`; `proj_loan_detail`; `charge_holder`* |
| 14 | `other_commitments`*; `group_overdue`* YND |
| 15 | `cf_docs`* tick |

About 37 answers, compared with 27 today. Not asked: **CIBIL, age, EMIs** and `dev_years` (today's key).

### 3.14 Project Finance, industrial machinery, Medical Equipment, MSME (p29-32)

These are the same text as `NEW_LOAN_TYPES_PROMPT.md` section 8 and are already built:
- Project Finance: 40 answers;
- Machinery Loan: 41;
- Medical Equipment Loan: 43;
- MSME Loan: 45.

No change.

---

## 4. Length per path (typical path, one applicant)

| Path | Today | New |
|---|---|---|
| Personal Loan | 21 | 18 |
| Business Loan A / B | 26 / 19 | 33 / 32 |
| Home Loan A-D | 33 | 45-49 |
| LAP TL / OD (+BT) | 35 | 45-58 / 50-64 (+15) |
| Working Capital / Prof. OD / Prof. equipment | 36 | 34 / 32 / 29-33 |
| Machinery (p13) | 25 | 35-39 |
| Car A-D | 79-84 | 34-38 |
| Commercial Vehicle | 19 | 37-47 |
| Construction Equipment | 22 | 37-40 |
| Education A-C | 26 | 38-40 |
| LRD | 23 | 41 |
| Construction Finance | 27 | 37 |

**Measured after Stage 2 (2026-11-25).** These counts include the 5 customer details (decision 5) and the checking
points (decision 10), which the estimates above leave out. The first figure is the simplest case; the second has
branches such as a co-applicant, an existing CC/OD or a BT open:
- Personal Loan: 23 / 27;
- Business Loan: 36 / 42;
- Professional Loan: 34-37 / 39-41;
- Home Loan: 48-52 / 50-55;
- LAP: 51-65 / 56-71.

**Measured after Stage 3 (2026-11-25)**, on the same basis:
- Working Capital: 38-43;
- Car Loan A-D: 46-50 (the flowchart intake asked about 79-84);
- Commercial Vehicle: 46-53;
- Construction Equipment: 47-50.

In Stage 3, Working Capital's eligibility (20% of the latest turnover) was found not to read the new two-year
turnover. `eligibility.indicative_eligibility` now reads `turnover_2y` after `turnover_3y`.

**Measured after Stage 4 (2026-11-25):**
- Education Loan A-C: 46-53;
- LRD: 45-51;
- Construction Finance: 47;
- the business loans through the registry (with both switches on): Project Finance 42, Machinery Loan 39, Medical
  Equipment Loan 45, MSME Loan 49.

The business loans are served from the registry only when `NEW_LOAN_TYPES=on`. They need that switch for their
figures, red flags and lender checks. With `NEW_QUESTIONNAIRE=on` and `NEW_LOAN_TYPES=off`, Machinery Loan keeps its
old questions. **Release order: `NEW_LOAN_TYPES=on` before or together with `NEW_QUESTIONNAIRE=on`** (decision 1).

For Stage 5: the Checklist tab shows "detail needed" on checkpoint 7 (EMIs and FOIR) for Construction Finance and
Project Finance. These are project appraisals, so eligibility has no income formula for them (`NOT_COMPUTED`). This
predates the new questionnaire. The checkpoint should say "project appraisal" instead.

**Stage 5 (2026-11-25), the downstream code.** All of these apply only with the switch on.

- **F3, done.** The free-text reader's existing model call lists only the category's questions once the loan type is
  known, from the case or from the typed words (no model). It drops from about 4,500 tokens to about 640 (Personal
  Loan) to 2,000 (Home Loan). An unknown type gets today's list, unchanged.
- **Case sheet.** Rows are grouped under their category section.
- **Documents list.** An admin can keep a line to one branch: the car request, CV / CE request, education path, LRD
  kind, Professional / WC facility or LAP fresh-or-transfer.
- **Checkpoint 7 for a project appraisal** (Construction Finance, Project Finance) now reads "repayment is judged on
  the project's cash flows (DSCR)" as information, instead of asking for income. The lender status is unchanged, so
  no project lender becomes a Strong Match without an appraisal.
- **Self-construction Home Loan LTV** is worked on the plot value plus the construction estimate, labelled as such.
  It stays unknown when either is missing.
- **Nothing needed** for "Missing information" in the 7-section answer (built from typed chat details, not the
  questionnaire, whose result needs every question answered), RM lists or knowledge-base search (loan-type names
  unchanged).

Known gap, which predates this work (fixed in Stage 5, switch on): for a self-construction Home Loan the LTV check stays unknown, because the LTV
code does not read the plot value or the construction cost. The old flow behaves the same way.

Only Personal Loan and Car get shorter. Every other path gets longer, Home Loan and LAP by about 50%. This is the
cost of splitting the compound questions. One free-text answer per PDF question (decision 7) would give 10-15
answers per path, but with less reliable readings.

---

## 5. Keys the code reads that the new questions would no longer fill

Of the 96 keys that rules, figures, the checklist, red flags or documents read, these are not filled by any
category in section 3. For each, the proposal is: **derive** it, **keep asking** it, or **drop** it.

| Key | Read by | Proposal |
|---|---|---|
| `turnover`, `net_profit`, `turnover_3y`, `profit_3y`, `gross_receipts`, `itr_turnover` | rules (min turnover), eligibility, checklist 8/17 | **derive**: latest year of `turnover_2y` / `profit_2y` / `receipts_2y`; the 3-year lists are dropped |
| `wc_limit`, `veh_cost`, `equip_cost`, `customer_contribution` | eligibility, LTV base | **derive** from `loan_amount`, `onroad` / `invoice_amt`, `margin` |
| `course_cost`, `edu_secured` | eligibility, checklist 18/19 | **derive** from `edu_cost_items`, collateral answer |
| `promoter_contribution`, `rera` (CF) | case flags | **derive** from `promoter_*`, `approvals` |
| `enquiries_3m` | rules `max_enquiries_3m` | **derive** only "≤ 6-month count" as today; `enquiries_1m` never fills it (finding F1) |
| `overdue`, `settled` | rules `no_overdue`, `no_settled` (CIBIL criteria) | **keep asking** (decision 5): no PDF question asks a current overdue or a settlement |
| `employer_category`, `salary_credits`, `ownership_proof`, `income_method` | checklist 3/4/13/18 rules, lender facts | **keep asking** as the category's "checking points" section (decision 10) |
| `gross_salary` | FOIR on gross basis (lender rule) | **keep asking** for salaried where a lender works FOIR on gross, or drop and leave that rule unknown |
| `total_exp_years` | rules `min_total_exp_years` | drop: the rule is then unknown for those lenders |
| `bl_running`, `unsecured_running`, `existing_pl`, `pl_outstanding`, `bounce_overdue` | rules (max unsecured loans), flags | **derive** from the new outstanding-loan answers where possible; else unknown |
| `gst_turnover_12m`, `credits_12m` | rules (GST surrogate), eligibility | **derive** from `gst_sales_ytd` / `credits_monthly × 12`, labelled |
| `cmr`, `prop_use`, `purchase_price`, `other_kind` | rules, CIP module | depends on decision 4 ("Other") |
| `name`, `mobile`, `urgency` | case list, CRM, answer header | decision 5 |
| `dev_years` | flags | drop, or ask in CF Q2 |
| `owns_premises` | checklist 5 (ownership proof), professional rules | **derive** from `premises_owned` (Owned) |
| `property_owner` | checklist 5 for car cases (the flowchart's residence step) | **keep asking** in the checking-points section (decision 10), or unknown |
| `receivables` | Construction Finance flags | **derive**: `sold_value` − `collection` |

This list was checked by script: every key read by rules, figures, the checklist, red flags or documents is either
filled by a section 3 answer or a business intake, or appears in this table.

A test in Stage 5 will prove every checkpoint and every lender-rule field has a filling key per category, or is
listed here as unknown by design.

---

## 6. Other findings

- **F1. "Past month" enquiries.** The PDF asks enquiries in the past month (PL, BL, LAP, Car, CV, CE). Lender rules
  and checkpoint 6 use 6 months and 3 months. A 1-month count cannot show a 6-month limit is met, so with only
  `enquiries_1m` those checks become unknown. Home Loan asks both 1 and 6 months. Proposal: ask the 6-month count
  as well everywhere (one more question per path), or accept unknown.
- **F2. Page 1 asks for more than the category lists do.** Page 1 says every category must answer 21 points, but
  most category lists omit some of them:
  - salary credits and company category for PL;
  - age for WC, LRD and CF;
  - CIBIL score for LRD and CF;
  - the assessment program for almost all categories;
  - the constitution for Car and the professional paths.

  Today's `checklist_flow` adds missing checkpoint questions at the end of a flow. Decision 10.
- **F3. The free-text reader's cost grows.** `intake.py` already makes one model call. It sends the full field
  list: 263 fields, about 4,500 tokens. The new questionnaire adds about 250 keys, so the prompt roughly doubles.
  Proposal: once the loan type is known, send only that category's fields (smaller than today). The model-call
  count stays the same.
- **F4. The CE credit report is safe.** It reads fields extracted from the chat text, not questionnaire keys.
- **F5. Personal Loan is salaried-only** in the PDF. A self-employed customer asking for a PL would be routed to
  Business Loan A. Today the PL flow accepts all profiles.
- **F6. Co-applicants.** Home Loan, LAP and Education ask "each applicant". Today a case has one `coapplicant` with
  `coapp_income` / `coapp_cibil`. The proposal is one co-applicant with age, income and CIBIL, plus a count. Lender
  FOIR then uses the combined income only when `income_considered` says so.
- **F7. 201 of today's 304 keys are read by no code.** Dropping them loses nothing that decides a result. Only the
  context the model sees changes.
- **F8. "Other" has no PDF section.** It covers CIP (commercial/industrial purchase) and standalone BT. Decision 4.

---

## 7. Decisions for the user

1. **Machinery appears twice:** p13 (35-39 answers) and p29-30 industrial machinery (built, 41). The options:
   - (a) p29-30 for everyone (proposed: it is built, tested and covers new, used, refinance and takeover);
   - (b) p13 for everyone;
   - (c) p13 for small machines and p29-30 for industrial machines.
2. **Professional paths:** Business Loan B, Professional OD and Professional equipment finance. The options:
   - one "Professional Loan" type with a first question "Term loan / Overdraft / Equipment" (proposed);
   - three separate chips.
3. **Car:** replace the car flowchart intake with PDF Car A-D? It is shorter (34-38 answers against about 80), but
   loses the consistency and documents steps (section 3.8).
4. **"Other":** the options are:
   - (a) drop it; CIP is then asked as LAP or Home Loan;
   - (b) keep "Other" as it is today (proposed until the PDF covers it);
   - (c) map standalone BT to Home Loan C / LAP E / Car D.
5. **Common details not in the PDF:** name, mobile, current overdue, ever settled / written off, urgency. The
   proposal is to keep them as the first questions:
   - name and mobile identify the case;
   - overdue and settled are lender rules;
   - urgency orders the work.
6. **Co-applicants:** one co-applicant with age, income and CIBIL plus a count (proposed, F6), or full details per
   applicant (more questions)?
7. **Question length:**
   - (a) split into checked answers as in section 3 (proposed): accurate, with the lengths in section 4;
   - (b) one free-text answer per PDF question, with code reading the figures and asking back only what it can't
     find: 10-15 answers, less reliable.
8. **Headings:** show "Section · n of N" headings (proposed)?
9. **Release:** behind `NEW_QUESTIONNAIRE` (proposed), then delete the old code once production runs with it on?
10. **Page-1 points a category omits (F2, F1):** add a short "Checking points" section at the end of each category
    asking only what its list lacks (proposed: lender rules need them). The alternative is to leave them unknown.

---

### Decided 2026-11-25 (user: "go with all recommended options")

1. **Machinery:** p29-30 industrial machinery (already built) for everyone. The p13 set is not built.
2. **Professional:** one "Professional Loan" type. Its first question is [Term loan, Overdraft, Equipment], leading
   to Business Loan B, Professional OD or Professional equipment.
3. **Car:** PDF Car A-D replace the flowchart intake. The flowchart's documents check and "who provides the
   missing items by when" move into Car's checking-points section (decision 10). No recommendation was marked
   here, so this choice was made in line with the others; the user may override it.
4. **"Other":** kept as today (CIP and standalone BT) until a PDF section covers it.
5. **Name, mobile, current overdue, settled / written-off and urgency** stay as the first questions of every
   category.
6. **Co-applicants:** one co-applicant with age, income and CIBIL, plus a count (F6).
7. **Length:** split into checked answers (section 3).
8. **Headings:** "Section · n of N" headings are shown.
9. **Release:** behind `NEW_QUESTIONNAIRE` (default off). The old code is deleted once production runs with it on.
10. **Checking points:** each category ends with a short section that asks only the page-1 points its own list
    lacks (F2). This includes the 6-month enquiry count where only the past month is asked (F1).

## 8. Baseline

The non-golden unit and integration suite (`tests/`, without golden, gate, system and E2E) was run on 2026-11-25 at
`ab8226f`, before any change: **3,179 passed, 0 failed** in 8 min 33 s.
