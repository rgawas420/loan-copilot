# Customer input templates: stage 0 audit

This is the audit for [CUSTOMER_TEMPLATES_PROMPT.md](CUSTOMER_TEMPLATES_PROMPT.md), written 2026-11-30, with
nothing built yet. The source is **9PAISA.pdf** (60 pages). It **replaces** today's questionnaires and categories:
the owner decided this on 2026-11-30.

**Stop here.** Section 6 needs the owner's answers before stage 1.

---

## 1. What exists today (measured)

| Item | Count | Notes |
|---|---|---|
| Categories in the code registry (`categories.py`, `NEW_QUESTIONNAIRE=on`) | 14 | Project, Machinery, Medical and MSME come through `business_intake.py` |
| Question keys in the registry | 475 | These questions are all replaced by the PDF's |
| Keys the **engine** reads | 115 | Read by rules, eligibility, checklist, formulas, business figures, Bank Fit Score / `bank_case`, case flags, case memory / sheet, documents list and reports. Listed in section 3 |
| Keys worked out in code (`derive`) | 25 | `turnover`, `net_profit`, `itr_income`, `gross_receipts`, `facility`, `prop_type`, `prop_use`, `occupancy`, `income_amt`, `loan_amount`, `veh_cost`, `equip_cost`, `course_cost`, `edu_secured`, `monthly_rent`, `receivables`, `rera`, `promoter_contribution` … |
| Other keys | ~360 | Used only by the question flow, the case sheet and the AI context. These can be renamed freely, but are reused where the meaning is the same |

How the scan was done: a script found every key that `app/` code quotes outside the question-definition files. A
key counts as **engine** when a file other than the question definitions reads it.

**Rule for stage 1:** wherever a PDF question means the same thing as an engine key, it takes that key and stores
the same **values**. For example, `hl_purpose` stays `New Purchase / Resale / Balance Transfer / Self
Construction`. Without this, the rules, figures and Bank Fit Score stop working.

---

## 2. 9PAISA.pdf questions → keys

Notation:
- `key`: an existing key, reused.
- `key*`: a new key.
- **E**: an engine key (its stored value must match today's).
- `→ derive`: a code formula builds the engine key from it.
- *(P)*: personal; never sent to a model, a web query or the logs.

Answer types:
- `₹`: currency
- `n`: number
- `y/n`: Yes / No
- `ynd`: Yes / No / Do not know
- `doc`: Available / Not available / Not applicable
- `sel`: single choice
- `multi`: several choices
- `date`
- `pin`
- `mob`: mobile number
- `txt`: text
- `dur`: years and months

### Part 1 – Common customer information

**A. Basic details.** These are asked in every category, once.

| PDF question | Key | Type | Notes |
|---|---|---|---|
| Customer Name | `name` *(P)* | txt | |
| Mobile Number | `mobile` *(P)* **E** | mob | |
| Customer Age | `age` **E** | n | |
| Current Residential Address | `res_address`* *(P)* | txt | new |
| Current Location | `location`* | txt | city / town, used for the RM list (town → district) |
| PIN Code | `pin` **E** | pin | |
| Customer Profile | `profile` **E** | sel | Salaried / Self-Employed Business / Self-Employed Professional (stored values unchanged; labels follow the PDF) |
| CIBIL Score | `cibil` **E** | n or "Not checked" | |
| Any DPD in any loan during the last 6 months? | `dpd_6m_any`* | y/n | **Yes → follow-ups** `max_dpd_6m` **E** and `overdue_6m` **E** (the engine needs the numbers) |
| Any EMI or cheque bounce? | `bounces_6m` **E** | ynd | |
| Number of credit enquiries in the last month | `enquiries_1m` | n | The engine reads `enquiries_6m`: see decision 8 |
| Ownership Proof Available | `ownership_proof` **E** | sel | existing options |
| Loan Requirement | `requirement`* | sel | Fresh / BT / BT + Top-up / Top-up / Enhancement / Refinance / Additional Funding → derive the category's engine key (`hl_purpose`, `lap_bt`, `lrd_kind`, `car_txn`, `cv_request`, `ce_request`, `wc_request`, `od_request`, `bt_kind`) |

**B. Salaried** (`profile = Salaried`)

| PDF question | Key | Type | Notes |
|---|---|---|---|
| Employer / Company Name | `employer` *(P)* **E** | txt | |
| Employer Category | `employer_category` **E** | sel | The PDF has Government / Public Sector / Listed / Non-listed Private / Other. Today's engine values are Listed company / Unlisted company / MNC / Government / PSU. Store the engine value and keep the PDF wording as the original (decision 9) |
| Employment Status | `employment_status`* | sel | Permanent / Contractual / Probation / Other |
| Designation | `designation`* | txt | |
| Monthly Gross Salary | `gross_salary`* | ₹ | |
| Monthly Net Salary | `net_salary` **E** | ₹ | |
| Monthly EMI Obligations | `existing_emi` **E** | ₹ | |
| Salary Credit Mode | `salary_mode` **E** | sel | The PDF has NEFT / RTGS / IMPS / Other. The engine stores Bank Transfer / Cheque / Cash, so NEFT, RTGS and IMPS store "Bank Transfer" and "Other" asks which (decision 9) |
| Total Work Experience | `total_exp_years`* | dur | |
| Current Employer Experience | `current_job_years` **E** | dur | |
| PF Deducted | `pf_deducted`* | ynd | |
| Bank Statement / Salary Slips / Form 16-ITR available | `doc_bank_statement`*, `doc_salary_slips`*, `doc_form16_itr`* | doc | the same keys as Part 3 |

**C. Self-employed business owner**

| PDF question | Key | Type | Notes |
|---|---|---|---|
| Business Name | `biz_name`* *(P)* | txt | |
| Business Activity | `biz_does` | txt | |
| Business Constitution | `constitution` **E** | sel | Proprietorship / Partnership / LLP / Private Limited (Public Limited kept as an option) |
| Business Vintage | `business_years` **E** | dur | |
| Annual ITR Turnover | `itr_turnover`* → derive `turnover` **E** | ₹ | |
| Annual GST Turnover | `gst_turnover`* | ₹ | |
| Monthly Business Income | `biz_income` **E** | ₹ | |
| Monthly Net Income / Profit | `monthly_net_profit`* → derive `net_profit` **E** (yearly) | ₹ | the stage-1 test checks the unit |
| Monthly EMI Obligations | `existing_emi` **E** | ₹ | |
| Business Premises | `premises_owned` → derive `owns_premises` **E** | sel | Owned / Rented |
| ITR / GST Returns / Bank Statements available | `doc_itr`*, `doc_gst`*, `doc_bank_statement`* | doc | |
| Current Account Bank Name | `main_bank` | txt | |
| Average Monthly Business Credits | `credits_monthly` | ₹ | |
| Average Bank Balance (ABB) | `abb` **E** | ₹ | |
| Existing CC/OD Facility | `existing_ccod` **E** | y/n | Yes → limit and utilisation |
| Existing CC/OD Sanctioned Limit | `ccod_limit` | ₹ | |
| Current CC/OD Utilisation | `ccod_util` | ₹ | |

**D. Self-employed professional**

| PDF question | Key | Type | Notes |
|---|---|---|---|
| Profession | `profession` **E** | sel | |
| Professional Degree / Qualification | `qualification` **E** | txt | |
| Professional Registration | `registration` | ynd | |
| Professional Experience | `prof_exp_years` | dur | |
| Annual Professional Receipts | `receipts_annual`* → derive `gross_receipts` **E** | ₹ | |
| Monthly Professional Income | `prof_income_monthly`* | ₹ | |
| Monthly Net Income | `prof_net_monthly`* → derive `income_amt` **E** | ₹ | |
| Monthly EMI Obligations | `existing_emi` **E** | ₹ | |
| Firm Constitution | `constitution` **E** | sel | |
| Business Vintage | `practice_years` **E** | dur | |
| Independent Practice or Partnership | `practice_mode` | sel | |
| Share in Practice Income | `practice_share` | % | Partnership only |
| ITR / Bank Statements available | `doc_itr`, `doc_bank_statement` | doc | |

### Part 2 – Category templates

Each template asks Part 1 (A plus the profile block B, C or D) first. It then asks only its own questions. A
category question that repeats Part 1 (for example "Age", "CIBIL" or "Business Vintage") reuses Part 1's key and is
**not asked again**, as Part 5 rule 7 requires. The tables below list only what each category adds.

#### 1. Home Loan (`loan_type` Home Loan)

- **Requirement (subcategory):** `hl_purpose` **E**. The PDF options and their stored values:
  - Fresh Purchase, Builder Purchase → New Purchase
  - Resale Purchase → Resale
  - Seller BT → Resale + `seller_loan`=Yes
  - Balance Transfer, BT + Top-up → Balance Transfer (+ `bt_topup`)
  - Self-construction → Self Construction
- **Loan:**
  - `loan_amount` **E**, `tenure_months` **E**
  - `product`* TL / OD → derive `facility` **E**
- **Income (Salaried):** Employer, Net Salary, Work Exp, Existing EMI, Salary Mode, Bank Statement, 3 Salary Slips.
  These all come from Part 1 B, with nothing new.
- **Income (Self-employed):** Business Name, Firm Type, ITR / GST turnover, Monthly Income, Vintage, EMI, ABB,
  ITR + GST. These all come from Part 1 C or D, with nothing new.
- **Property:**
  - `prop_type` **E**, `prop_location`*, `prop_pin` **E**
  - `market_value` **E**, `agreement_value` **E**
  - `prop_ownership`*, `prop_age`, `floor`, `occupancy` **E**
  - `doc_property`*
- **A. Builder Purchase:**
  - `builder` **E**, `prop_type`
  - `possession` **E** (Under construction / Ready possession)
  - `valuation` **E**, `agreement_value` **E**, `own_contribution` **E**
  - `rera_no` → derive `rera` **E**
- **B. Resale Purchase:**
  - Fresh / Seller BT (from the subcategory), `prop_type`, `prop_age`, `floor`, `occupancy` **E**
  - `valuation` **E**, `own_contribution` **E**, `agreement_value` **E**
  - `seller_loan` (y/n). If Yes: `seller_lender`*, `seller_foreclosure`, `doc_lod`*, `doc_foreclosure`*
- **C. Existing HL Balance Transfer:**
  - `bt_lender`, `bt_outstanding`, `bt_roi`, `bt_emi`, `bt_tenure_left`, `bt_emis_paid`, `bt_bounce_12m`
  - `topup_required`* (y/n). If Yes: `bt_topup` and `bt_topup_purpose`
  - `market_value` **E** (current value)
  - `doc_loan_statement`*, `doc_foreclosure`, `doc_lod`
- **D. Self-construction:**
  - `plot_owner`, `title_registered`, `plot_charge`, `plot_area`, `plot_legal`, `plot_value` **E**
  - `plan_authority`, `approved_plan`, `construction_permission`
  - `builtup_area`, `floors`, `building_use`
  - `constr_cost` **E**, `architect_est`, `constr_stage`
  - `spent_so_far`, `more_contribution`, `next_stage_funding`, `completion_date`
- **Documents:** KYC, PAN, Aadhaar, 3 salary slips, 6 months' bank statements, Form 16 / ITR, property agreement,
  title documents, sanctioned plan, RERA, existing loan statement. These are Part 3 rows plus the Home Loan rows of
  `doc_checklist`.

#### 2. Personal Loan

- **Customer:** Part 1 A, plus:
  - `enquiries_1m` (Part 1)
  - `app_loans_count`, a count of app loans availed
- **Loan:**
  - `loan_amount` **E**, `pl_purpose`* (txt), `tenure_months` **E**
  - `product` TL / OD → `facility` **E**
- **Employment / income:**
  - Part 1 B
  - `employer_type`* (PDF options: Proprietorship / Private Limited / LLP / Partnership / Government). This is a
    different question from `employer_category`, so both are kept (decision 9)
  - Permanent / Contractual → `employment_status`
- **Government employee** (when `employer_type` = Government):
  - `designation`, `pf_deducted`
  - `department`*, `work_location`*, `work_pin`*
- **Credit:**
  - Enquiries (already asked) and app loans (already asked)
  - Recent DPD (Part 1)
  - `emi_details`* (txt), the details of the existing EMIs
- **Documents:** KYC, PAN, Aadhaar, Salary Slips, Bank Statements, Form 16, ITR, Existing Loan Statements. All come
  from Part 3.
- **Gone from today's Personal Loan:** the credit-card and app-loan balance-transfer questions (`bt_credit_card`
  **E**, `bt_app_loan` **E**). See decision 8.

#### 3. Business Loan

**A. Business owner** (`profile` Self-Employed Business):
- **Customer:** Part 1 A + C.
- **Loan:**
  - `loan_amount` **E**, `end_use` **E** (purpose)
  - Fresh / BT / Top-up / Enhancement (from `requirement`)
  - `facility` **E** (TL / OD / CC), `tenure_months` **E**
- **Business:** everything in Part 1 C, with nothing new.
- **BT details** (BT, Top-up or Enhancement):
  - `bt_lender`, `bt_orig_amount`, `bt_outstanding` **E**, `bt_emi`, `bt_roi`
  - `topup_required`. If Yes: `bt_topup` **E** and `bt_topup_purpose`
- **Documents:** KYC, Business Proof, Udyam (`doc_udyam`*), ITR, GST, Financial Statements, Bank Statements,
  Existing Loan Statements.

**B. Professional** (`profile` Self-Employed Professional):
- Part 1 A + D
- The loan questions as in A
- BT: `bt_lender`, `bt_outstanding`, `topup_required`, `bt_topup`, `bt_topup_purpose`
- **Documents:** Qualification Certificate (`doc_qualification`*), Registration (`doc_registration`*), ITR, Bank
  Statements, Financial Statements, Existing Loan Statements

#### 4. LAP

- **Requirement:**
  - Fresh LAP / BT + Top-up → `lap_bt` **E**
  - TL / OD → `facility` **E**
  - `loan_amount` **E**, `end_use` **E**, `tenure_months` **E**
- **Customer:** Part 1 A + profile block. Monthly Income comes from the profile block; Monthly EMI is `existing_emi`.
- **Property:**
  - `prop_location`*, `prop_pin` **E**, `market_value` **E**
  - `lap_prop_type`* (Flat / House / Shop / Office / Mixed-use / Factory / Warehouse / Open Plot / School /
    Hospital / Hotel / Hostel) → derive `prop_type` **E** and `prop_use` **E**
  - `prop_occupancy` → derive `occupancy` **E**
  - `prop_owner` **E** *(P)*, `owner_relation`, `all_owners_mortgage`
  - `plot_area`, `builtup_area`, `prop_age`, `constr_stage`
  - `land_class`* (NA / R-Zone / Gaothan / Gunthewari / Other) → derive `legal_cat` **E**
  - `existing_mortgage`. If Yes: `mortgage_lender` and `mortgage_outstanding`
  - `monthly_rent` **E** (only if rented)
- **Property documents:**
  - `doc_registered_deed`*, `doc_title_chain`*, `doc_property_card`* (7/12), `doc_sanctioned_plan`*, `doc_oc`*,
    `other_approvals`* (txt)
  - `title_issues`, a multi-choice of: dispute / leasehold / POA / inheritance
- **A. TL:**
  - `loan_amount`, `tenure_months` (both already asked)
  - `affordable_emi`, `disbursal`, `income_source`, `income_regular`
- **B. OD:**
  - `od_limit`* → `loan_amount` **E**
  - `od_use_normal`, `od_use_peak`, `od_purpose`
  - `credits_monthly`, `abb` (from Part 1 C if already asked)
  - `od_type` (Regular / Dropline / Hybrid)
  - `od_repay_monthly`*
  - `existing_ccod`, `ccod_avg_util`, `ccod_peak_util`, `ccod_renewal`, `ccod_excess`
- **C. BT + Top-up:**
  - `bt_lender`, `bt_facility` (TL / OD), `bt_orig_amount`, `bt_outstanding`, `bt_closure`
  - `bt_roi`, `bt_emi`, `bt_tenure_left`, `bt_renewal`
  - `bt_topup`, `bt_topup_purpose`, `bt_switch` (preferred new facility)
  - `doc_sanction_letter`*, `doc_loan_statement` (12 months), `doc_foreclosure`, `doc_original_list`*

#### 5. Working Capital

- **Customer:**
  - Part 1 A + C
  - `biz_pin` **E** (business PIN)
  - `promoters_cibil`* (txt)
  - DPD / EMI bounce / cheque bounce come from Part 1
- **Loan:**
  - `wc_facility` **E** (CC / OD / WCTL / LC / BG)
  - `loan_amount` **E**, `end_use` **E**
  - `wc_request` (Fresh / Enhancement / Takeover, from `requirement`)
- **Financials:**
  - `turnover_2y` **E**, `profit_2y` **E** (→ derive `turnover` and `net_profit`)
  - `gst_sales_ytd`, `credits_monthly`, `abb` **E**, `existing_emi` **E**
  - `existing_limits` **E**, `existing_outstanding` **E**
- **Cycle:**
  - `stock_days` **E**, `debtor_days` **E**, `creditor_days` **E**
  - `stock` **E**, `debtors` **E** (→ `receivables`), `creditors` **E**
  - `overdue_receivables`*, `peak_need`
- **Banking:**
  - `existing_banks`*
  - `doc_current_account_statements`*
  - `credits_monthly` and `abb` (already asked)
- **Collateral:**
  - `collateral` **E** (y/n)
  - If Yes: `collateral_type`*, `collateral_owner`, `collateral_value` **E**, `collateral_mortgaged`
  - `collateral_free_wanted`*
- **Documents:** ITR, GST, Audited Financials, Bank Statements, Stock Statements (`doc_stock_statement`*),
  Debtor / Creditor details (`doc_debtors_creditors`*), Existing Sanction Letters.

#### 6. Professional Loan

The facility, `prof_facility` **E** (Overdraft / Equipment), is chosen first. The PDF has no professional term
loan: see decision 8.

**A. Professional OD:**
- **Customer:**
  - Part 1 A + D
  - `practice_type`*, `install_pin` **E** (practice PIN), `premises_owned`
- **Financial:**
  - `receipts_2y` → derive `gross_receipts` **E**
  - `income_2y` **E**
  - `doc_itr_3y`*, `fee_bank`*, `credits_monthly`, `abb`
  - `existing_emi` **E**, `cibil`, DPD / bounce
  - `enquiries_6m` **E**. The PDF asks this one over 6 months.
- **OD requirement:**
  - `od_limit`* → `loan_amount` **E**
  - `od_purpose`, `od_request`
  - `bt_lender`, `ccod_limit`, `ccod_util`
  - `od_type`, `collateral` **E**

**B. Professional Equipment Finance:**
- **Equipment:**
  - `equipment_name`, `model`, `equip_cond` (New / Used) → derive the engine's condition key
  - `install_pin` **E**
  - `quotation`, `invoice_amt` **E** (→ `equip_cost` **E**), `margin` **E**
  - `loan_amount`, `tenure_months`
- **Used equipment only:** `mfg_year`, `machine_condition`, `valuation` **E**, `residual_life`
- **Purpose and income:**
  - `equip_use`, `revenue_start`
  - `receipts_2y`, `income_2y`, `monthly_gain`
  - `existing_emi`, `emi_capacity` **E**
  - CIBIL and DPD come from Part 1

#### 7. Machinery Loan (replaces `business_intake` Machinery)

- **Customer:**
  - Part 1 A + C
  - `biz_profile`* (txt)
  - `biz_pin` **E**
- **Loan:**
  - `loan_amount`, `end_use`
  - Fresh / Refinance / BT (from `requirement`)
  - `tenure_months`
- **Machine:**
  - `equipment_name`, `manufacturer`, `model`, `capacity`
  - `equip_cond` (New / Used), `machine_origin`* (Indian / Imported)
  - `supplier`, `quotation`
  - `invoice_amt` **E**, `gst_amt`*, `freight`*, `installation`*, `import_duty`*
  - `margin` **E**, `advance_paid` **E**
- **Used machinery only:** `mfg_year` **E**, `machine_condition` **E**, `valuation` **E**, `residual_life` **E**
- **Financials:**
  - `constitution`, `business_years`
  - `turnover_2y` **E**, `profit_2y` **E**
  - `doc_itr`, `doc_financials`*, `main_bank`, `credits_monthly`, `abb`
  - `existing_emi` **E**, `machine_loans_outstanding`*, `ccod_util`
  - `monthly_gain` **E** (expected additional monthly profit), `cost_savings`*, `doc_purchase_orders`*

#### 8. Car Loan (replaces the car intake's `car_*` / `refi_*` keys)

- **Customer:** Part 1 A + profile block, and `existing_emi`.
- **Requirement:** `car_txn` **E** (New / Used / Refinance / BT / BT + Top-up).
- **Common financials:** `income_amt` **E** (derived), Employer or Business Name, Vintage (Part 1), Bank Statements,
  ITR / Salary Slips.
- **A. New car:**
  - `car_make`, `car_model`, `variant`*, `fuel_type`
  - `applicant_type` (Individual / Business registration), `vehicle_use` (Private / Commercial)
  - `dealer`, `dealer_city`*, `reg_city`
  - `exshowroom`, `reg_cost`, `insurance_premium` **E**, `accessories`
  - `onroad` **E** (→ `veh_cost` **E**), `discounts`*, `exchange_value`*
  - `booking_advance`, `down_payment` **E**
  - `delivery_date`, `payment_due`
- **B. Used car:**
  - make / model / variant, `mfg_year`, `reg_date`, `rc_owner` *(P)*, `seller_type`
  - `car_price`, `valuation` **E**, `loan_amount` **E**, `down_payment` **E**, `tenure_months` **E**
  - `owner_no`, `km_run`, `car_issues`
  - `doc_rc`*, `doc_insurance`*, `doc_service_records`*
  - `reg_state`*, `noc_status`
  - `existing_hypo`. If financed: `hypo_outstanding` and `lender_noc`
  - `vehicle_use`
- **C. Refinance of owned car:**
  - `rc_owner`, `applicant_is_owner`
  - make / model / variant, `mfg_year`, `reg_date`, `purchase_date`, `owner_no`, `km_run`
  - `reg_city`, `vehicle_location`*, `vehicle_use`
  - `market_value_car`*, `valuation` **E**, `car_issues`
  - `existing_hypo`. If Yes: `refi_lender`, `refi_outstanding`, `lender_noc`
  - `doc_rc`, `doc_insurance`
- **D. BT / Top-up:**
  - `bt_kind` **E**, `refi_lender`, `borrowers`
  - `refi_disb_date`, `refi_orig_amount`, `refi_orig_tenure`, `refi_outstanding`, `bt_roi`, `refi_emi`
  - `bt_tenure_left`, `refi_emis_paid`, `refi_delays`
  - `bt_closure`, `quote_valid_till`
  - `topup_amount`, `topup_purpose`
  - `valuation` **E**, make / model, `reg_date`, `km_run`
  - `doc_rc`, `doc_insurance`, `doc_sanction_letter`, `doc_loan_statement`, `doc_repayment_schedule`*,
    `doc_foreclosure`
  - Derive `loan_amount` = closure + top-up (as today)

#### 9. Commercial Vehicle

- **Customer:**
  - Part 1 A + C
  - `buyer_type`, `cv_experience_role`, `cv_experience_years`
  - `fleet_total`, `fleet_financed`, `fleet_emi`*
  - `enquiries_1m`, DPD / bounce
- **Loan:**
  - `loan_amount`, `veh_use` (purpose), `tenure_months`
  - `cv_request` **E** (New / Used / Refinance / BT / Top-up)
- **Vehicle:** `veh_model` (make / model / variant), `mfg_year`, `fuel_type`, `veh_type` (8 PDF types)
- **Financial:**
  - `turnover` → derive `turnover` **E**
  - `net_profit` **E**, `biz_income` **E**
  - `net_monthly` (cash after expenses and EMIs)
  - `doc_bank_statement`, `existing_vehicle_loans`*
- **Per vehicle type:**
  - **Pickup:** `cv_goods`, `payload`*, `routes`*, `delivery_contracts`*, `trips_month`, `rate_per_trip`,
    `cost_payer`
  - **Heavy truck:** `cv_goods`, `payload`, `routes`, `loaded_trips`*, `freight_rate`*, `empty_return_pct`,
    `payment_days`, `chassis_cost`, `body_cost`, `trailer_cost`*
  - **Tipper / dumper / transit mixer:** `hirer`, `work_orders`, `contract_months_left`, `pay_basis`, `min_work`,
    `working_days`, `cost_payer`
  - **Refrigerated:** `cv_goods`, `temperature`*, `transport_contract`*, `chassis_cost`, `body_cost`, `reefer_cost`,
    `contract_revenue`, `opex_monthly`*
  - **Tanker:** `liquid_type`*, `tank_capacity`*, `routes`, `hirer`, `rate_per_trip`, `tank_builder`,
    `cargo_approvals`
  - **Bus:** `bus_use`, `seats`, `transport_contract`, `permit`, `permit_expiry`, `trips_day`, `contract_revenue`,
    `opex_monthly`
  - **Taxi:** `operation_model`, `driver`, `trips_month`, `km_day`*, `net_monthly`
- **Per request:**
  - **New:** `onroad` **E**, `chassis_cost`, `body_cost`, `reg_cost`, `insurance_premium`, `accessories`,
    `advance_paid`, `down_payment`, `dealer_due`
  - **Used:** `seller_price`, `valuation` **E**, `reg_date`, `km_run`, `car_issues`, `veh_docs_current` (RC /
    fitness / permit / insurance), `seller_noc_pending`
  - **Refinance:** `rc_owner`, `valuation`, `topup_amount`, `refi_lender`, `closure_proof`
  - **BT / Top-up:** `refi_lender`, `bt_closure`, `bt_roi`, `refi_emi`, `bt_tenure_left`, `topup_amount`,
    `topup_purpose`

#### 10. Construction Equipment

- **Customer:**
  - Part 1 A + C
  - `ce_role`* (Contractor / Operator / Owner)
  - `industry_years`*, `units_owned`, `ce_financed`, `existing_emi`
  - CIBIL / DPD / enquiries from Part 1
- **Loan:** `ce_request` **E**, `loan_amount`, `tenure_months`.
- **Machine:**
  - `equipment_name`, `manufacturer`, `model`, `capacity`, `mfg_year`
  - `ce_use` (Own project / Hiring), `work_orders`
  - `expected_revenue`*, `net_monthly`
  - `equipment` (7 types)
- **Per equipment type:**
  - **Excavator:** `ce_work`, `bucket_capacity`*, `attachments`*, `billable_month`, `rate_unit`, `guaranteed_hours`*,
    `cost_payer`
  - **Loader / bulldozer:** `terrain`*, `bucket_capacity`, `pay_basis`, `workload`, `shifts`, `maint_cost`*
  - **Crane:** `load_capacity`*, `lift_height`*, `radius`*, `hirer`, `hire_period`*, `hire_monthly`*,
    `mobilisation_cost`*
  - **Concrete:** `output_required`*, `workload`, `rate_unit`, `supplier`, `site_setup_cost`*
  - **Road:** `project`*, `work_orders`, `contract_months_left`, `machine_specs`*, `billable_days`*, `rate_unit`
  - **Crusher:** `material`*, `capacity`, `raw_material`, `site_permissions`, `monthly_orders`*,
    `margin_per_tonne`*
  - **Piling:** `pile_diameter`*, `drill_depth`*, `ground`*, `workload`, `rate_unit`, `payment_terms`,
    `mobilisation_cost`
- **Per request:**
  - **New:** `invoice_amt` **E**, `gst_amt`, `attachments_cost`*, `freight`, `installation`, `advance_paid`,
    `margin` **E**, `supplier_due`
  - **Used:** `seller_price`, `valuation` **E**, `mfg_year`, `operating_hours`, `repair_history`,
    `doc_ownership_invoice`*, `serial_no`*, `seller_noc_pending`
  - **Refinance:** `topup_amount`, `valuation`, `machine_condition`, `operating_hours`, `doc_ownership`*,
    `charge_released`
  - **BT / Top-up:** `refi_lender`, `bt_closure`, `bt_roi`, `refi_emi`, `bt_tenure_left`, `topup_amount`,
    `topup_purpose`

#### 11. Education Loan

The path, `edu_path` **E** (India / Abroad / BT or Additional funding), is chosen first.

**A. India:**
- **Student:**
  - `name` *(P)*, `student_age`, `location`, `pin`
  - `course`, `specialization`, `institute`, `campus`
  - `admission`, `admission_letter`
  - `academic_score`, `entrance_rank`, `backlogs`*, `study_gaps`*
  - `course_start`, `course_end`, `course_mode`
- **Costs:**
  - `tuition`, `hostel_fees`, `equipment_fees`, `other_fees` (→ `course_cost` **E**)
  - `edu_paid`, `family_contribution`, `scholarship` **E**
  - `loan_amount` **E**, `first_payment`
- **Co-applicant:**
  - `coapplicant` *(P)*, `coapp_age`, `coapp_relation`, `coapp_occupation`*, `coapp_years`
  - `coapp_income` **E**, `doc_coapp_income`*, `coapp_emi`*, `coapp_cibil`, `coapp_overdues`*
- **Security:** `edu_security` (→ `edu_secured` **E**), `collateral_type`, `collateral_owner`, `edu_collateral_value`.
- **Repayment:** `interest_during_course`, `emi_start_pref`, `tenure_months`.

**B. Abroad:** the same as A, plus:
- `citizenship`, `perm_pin`, `country`, `intake`
- `offer_type`, `pending_conditions`, `test_scores`
- `living_exp`, `travel_cost`*, `insurance_cost`*, `cost_currency`
- `first_due`, `payment_currency`*, `payment_deadline`*
- `visa_status`, `visa_needs` (sanction letter / proof of funds)
- `coapp_pin`, `other_dues`
- `interest_payer`
- **Rule kept:** costs are in rupees only and never converted.

**C. BT / Additional funding:**
- `bt_lender`, `borrower`* *(P)*, `coapplicant`, `edu_bt_goal`
- `course`, `institute`, `country`, `course_status`, `student_location`, `coapp_pin`
- `bt_orig_amount`, `bt_disbursed`, `bt_undrawn`, `bt_outstanding`, `unpaid_interest`, `bt_closure`, `bt_roi`
- `edu_stage`, `bt_emi`, `bt_tenure_left`, `bt_bounce_12m`
- `topup_amount`, `topup_purpose`
- `student_employed`, `student_employer`, `student_job_country`, `student_salary`, `salary_currency`
- `coapp_income`, `existing_emi`, `student_cibil`, `coapp_cibil`
- `collateral_details`*, `originals_held`
- `doc_sanction_letter`, `doc_disbursement_history`*, `doc_loan_statement`, `doc_repayment_schedule`,
  `doc_foreclosure`

#### 12. LRD

- **Loan:** `lrd_kind` **E** (Fresh / BT / Top-up), `loan_amount`, `end_use`, `tenure_months`.
- **Borrower:**
  - `name`, `constitution` (legal structure)
  - `prop_owner` **E**, `co_owners`* *(P)*, `coowners_consent`
  - `existing_emi`, `cibil`, DPD
- **Property:**
  - `prop_type` **E**, `prop_location`, `prop_pin` **E**, `market_value` **E**
  - `leased_area`*, `existing_loan`
  - `mortgage_lender`, `mortgage_outstanding`, `rent_assigned`*
- **Rental:**
  - `tenant` *(P)*, `rent_per_tenant`* (→ `gross_rent` **E**)
  - `lease_registered`, `lease_start`, `lease_expiry`
  - `lockin_left_months`, `early_exit`, `notice_months`, `renewal_option`
  - `base_rent`, `net_rent_credited` (→ `monthly_rent` **E**)
  - `next_escalation`, `rent_escalation`, `rent_free_due`
  - `security_deposit`, `advance_rent`*
- **Documents:** lease deeds, amendments, rent statements, title, sanctioned plan, OC, property tax.

#### 13. Construction Finance

- **Borrower:**
  - `developer` **E**, `constitution`, `promoters` *(P)*
  - `proj_completed`, `project_location`*, `project_pin` **E**, `project_use`
- **Loan:** `loan_amount` (required finance), `project_phase`, `first_disbursement`.
- **Land and approvals:**
  - `land_owner`* → derive `land_owned` **E**
  - `doc_title_deed`*, `doc_development_agreement`*, `doc_landowner_consent`*
  - `rera_no` (→ `rera` **E**), `doc_sanctioned_plan`, `doc_commencement`*, `other_approvals`
- **Project:**
  - `units_total`, `saleable_area` **E**, `developer_share`
  - `project_cost` **E**, `land_cost`*, `construction_cost`*, `approval_cost`*, `interest_cost`*
  - `cost_to_complete` **E**, `promoter_land` **E**, `promoter_cash` **E**, `promoter_balance`*
  - `pct_complete`, `remaining_work`, `completion_date`
- **Sales:**
  - `units_booked`*, `units_sold`, `sold_value`
  - `collection`, `collections_overdue`, `unsold_units`, `recent_rate`, `sold_6m`
- **Cash flow:** `cash_plan`, `expected_collections`*, `repay_start`.
- **Existing finance:**
  - `existing_proj_loan`, `proj_loan_detail`
  - `charge_land`*, `charge_units`*, `charge_collections`*
  - `other_commitments`, `group_overdue`
- **Documents:** project report, engineer's cost-to-complete, unit-wise sales, collections, project bank statements.

#### 14. Project Funding (replaces `business_intake` Project Finance)

- **Project:**
  - `project_name`, `project_activity`*, `project_kind`* (New / Expansion / Modernisation)
  - `borrowing_entity`*, `promoters`, `proj_completed`
  - `project_location`, `project_pin` **E**
  - `site_owned`*, `lease_left_months`, `renewal_rights`*
- **Loan:** `project_funding_total`*, `loan_amount` **E** (term loan), `initial_wc`*, `first_disbursement`.
- **Cost:**
  - `land_cost`, `civil_cost`*, `equipment_cost`*, `contingency`*, `idc`*, `project_cost` **E**
  - `promoter_land` **E**, `promoter_cash` **E**, `promoter_balance`
- **Other funding:** `subsidies`*, `grants`*, `other_funding`*, `funding_received`*.
- **Approvals:** `approvals_available`*, `pending_permissions`*, `approval_dates`*.
- **Execution:** `work_completed`*, `remaining_work`, `cod_date`*.
- **Revenue:**
  - `customers`*, `purchase_orders`*, `sales_agreements`*
  - `breakeven_util`*, `breakeven_date`*
  - `cash_for_repayment`* (→ DSCR), `delayed_sales_scenario`*
- **Liabilities:** `existing_loans`*, `guarantees`*, `overdues`*, `existing_security`*, `assets_pledged`*.
- **Documents:** DPR, cost estimates, projected cash flows, financials, promoter contribution proof.

#### 15. Medical Equipment (replaces `business_intake` Medical)

- **Borrower:**
  - `name`, `borrower_kind`* (Individual / Clinic / Diagnostic Centre / Hospital)
  - `lead_practitioner`* *(P)*, `qualification` **E**, `registration`, `specialty`*, `practice_years` **E**
  - `install_pin` **E**, `premises_owned`
- **Equipment:**
  - `equipment_name`, `manufacturer`, `model`
  - `equip_cond`* (New / Refurbished / Imported), `equip_use` (New facility / Replacement / Additional service)
  - `operational_date`*, `supplier`, `quotation`
  - `invoice_amt` **E**, `gst_amt`, `accessories`, `installation`, `site_prep_cost`*
  - `margin` **E**, `loan_amount`, `tenure_months`, `payment_due`
- **Refurbished only:** `equip_age`*, `service_history`*, `warranty`*, `residual_life` **E**, `valuation` **E**.
- **Revenue:**
  - `qualified_operators`*, `equipment_approvals`*
  - `procedures_month`*, `existing_volumes`*, `fee_per_procedure`*
  - `consumables_cost`*, `staff_cost`*, `maint_cost`
  - `payment_sources`*, `collection_cycle`
  - These feed `monthly_gain` **E**
- **Financial:**
  - `receipts_2y` (→ `gross_receipts` **E**), `income_2y` **E**
  - `doc_itr`, `doc_bank_statement`
  - `existing_loans`, `equipment_leases`*, `emi_capacity` **E**
  - CIBIL / DPD / enquiries

#### 16. MSME / SME / CGTMSE (replaces `business_intake` MSME)

- **Enterprise:**
  - `biz_name`, `biz_does`, `udyam_class`* (Micro / Small / Medium), `constitution`
  - `promoters`, `business_years`
  - `registered_office`* *(P)*, `operating_unit`*, `biz_pin` **E**, `premises_owned`
- **Loan:**
  - `loan_amount`, `end_use`
  - `facility` **E** (TL / CC / OD / Both), Fresh / Enhancement / Takeover (from `requirement`)
  - `needed_by`
- **Term loan:** `assets_to_buy`*, `doc_quotations`*, `invoice_amt`, `margin`.
- **Working capital:** `stock_days`, `debtor_days`, `creditor_days`, `stock`, `debtors`, `overdue_receivables`,
  `creditors`.
- **Financial:**
  - `turnover_2y`, `profit_2y`, `gst_sales_ytd`, `credits_monthly`, `abb`
  - `existing_banks`, `existing_limits` **E**, `existing_outstanding` **E**, `existing_emi` **E**, `ccod_util`
- **CGTMSE:**
  - `cgtmse_in_sanction`*, `cgtmse_lender`*, `cgtmse_facility`*, `cgtmse_amount`*
  - `collateral_free_wanted`, `charged_assets`*
- **Credit:** `promoters_cibil`, `overdues`, `cheque_returns`*, `excess_drawings` **E**, `enquiries_6m` **E**.
- **Documents:** Udyam, financials, ITR, GST, bank statements, sanction letters.

### Part 3 – Document availability (every category)

Each document is one row with the type `doc`: Available / Not available / Not applicable.

| Document | Key |
|---|---|
| PAN | `doc_pan` |
| Aadhaar / KYC | `doc_kyc` |
| Bank Statement | `doc_bank_statement` |
| ITR | `doc_itr` |
| Salary Slips | `doc_salary_slips` |
| Form 16 | `doc_form16` |
| GST Returns | `doc_gst` |
| Financial Statements | `doc_financials` |
| Business Proof | `doc_business_proof` |
| Property Documents | `doc_property` |
| Loan Statement | `doc_loan_statement` |
| Foreclosure Letter | `doc_foreclosure` |
| Other | `doc_other` |

Each category's own document lines extend this list. Whether a row is required comes from `doc_checklist`, which
already filters by loan type, profile, purpose and constitution; its filter gains `requirement` and the
subcategory.

### Part 4 – Output

Part 4's 12 sections map onto today's report and checkpoints. Stage 7 checks the mapping, and no new engine is
built:

| Part 4 section | Today's source |
|---|---|
| Summary, Requirement, Profile, Financial | the case report sections |
| Collateral | the LTV figures |
| Missing information | the checklist's missing items |
| Policy match | the rules engine with sources |
| Fit score and Comparison | `BANK_COMPARE` |
| Recommended lenders | the result card |
| Risks | case flags / red flags |
| Next steps | the documents list and next actions |

---

## 3. Engine keys that the PDF no longer asks

These keys are read by the rules, checks, flags or bank matching today, but **no 9PAISA question supplies them**:

| Key | Read by | Impact if missing | Proposal |
|---|---|---|---|
| `overdue` (current overdue) | rules, case_flags, bank_case, workflow | the "current DPD" red flag never fires | decision 8 |
| `settled` (settled / written off) | rules, case_flags, bank_case, workflow | the written-off check never fires | decision 8 |
| `enquiries_6m` | rules, case_flags, fact programs, bank_case | lender enquiry limits cannot be checked. The PDF asks **1 month**, except Professional, Medical and MSME | decision 8 |
| `salary_credits` (months of credits) | rules, case_flags, fact programs | the salary-vintage rules go unchecked | decision 8 |
| `bt_credit_card`, `bt_app_loan` | rules, bank_case, checklist | the PL card / app-loan BT path disappears | decision 8 |
| `card_dues` (credit-card payments) | FOIR in rules / fact programs | FOIR is understated for card users | decision 8 |
| `urgency` | business intake, report | not shown | drop it (low value) |
| `income_method` (ITR / banking / GST surrogate) | rules, checklist | surrogate programs cannot be told apart | derive it from which documents are available, or decision 8 |
| `legal_cat` (Home Loan) | rules, checklist | the authority category is not asked for Home Loan property (LAP has Land Classification) | add the LAP `land_class` question to Home Loan property, or decision 8 |
| Professional **term loan** | `prof_facility` = Term loan | the PDF offers only OD and Equipment | decision 8 |

The derived keys (`turnover`, `net_profit`, `gross_receipts`, `income_amt`, `prop_type`, `occupancy`, `veh_cost`,
`equip_cost`, `course_cost`, `monthly_rent`, `rera` …) all get their inputs from the PDF questions above. The stage-1
**engine test** walks every path and fails if any of the 115 engine keys a category needs is unreachable.

---

## 4. Lengths (estimated from the PDF; stage 1 measures them exactly)

The longest paths are 60 or more answers before documents:
- **LAP:** OD ≈ 65, BT ≈ 70.
- **Home Loan self-construction:** ≈ 60.
- **Construction Finance:** ≈ 60.
- **Project Funding:** ≈ 65.

Today's longest path is 71 answers (LAP).

Part 3 adds about 13 document rows. Part 1 asks every customer about 14 (A) plus 12–17 (profile block) answers.

---

### Measured in stage 1 (2026-11-30)

The stage-1 walker answers every path through each template: every option of every branch question. The counts
include Part 1 and the Part 3 documents.

| Template | Paths | Questions on a path | Of which required |
|---|---|---|---|
| Personal Loan | 10 | 42–48 | 18–20 |
| Business Loan | 72 | 44–58 | 21–25 |
| Home Loan | 90 | 56–71 | 23–30 |
| LAP | 480 | 66–96 | 27–34 |
| Working Capital | 4 | 59–64 | 28–31 |
| Professional Loan | 20 | 53–60 | 21–27 |
| Machinery | 8 | 59–66 | 22–25 |
| Car Loan | 36 | 52–57 | 13–18 |
| Commercial Vehicle | 56 | 55–65 | 17–20 |
| Construction Equipment | 56 | 56–62 | 16–18 |
| Education Loan | 16 | 58–73 | 15–18 |
| LRD | 12 | 63–73 | 18–21 |
| Construction Finance | 4 | 78–81 | 15–17 |
| Project Funding | 4 | 71–75 | 13–15 |
| Medical Equipment | 6 | 65–72 | 17–20 |
| MSME | 24 | 63–75 | 22–30 |
| Other | 10 | 39–46 | 19–22 |

With decision 2 (required first, the rest folded), a partner sees 13–34 questions open on a path. Every path
reaches the engine minimum, and no path asks a key twice.

## 5. Things the scan found that stage 1 must handle

1. **Stored values.** Option labels follow the PDF wording, but the stored value stays the engine's. The original
   wording is kept next to it, as Part 5 rule 10 requires. Examples:
   - salary mode: NEFT → Bank Transfer
   - employer category: Public Sector → Government / PSU
   - Home Loan Builder Purchase → New Purchase
   - the LAP property list → `prop_type` / `prop_use`
2. **Units.** The PDF asks *monthly* net profit (Part 1 C) but *yearly* figures elsewhere. `net_profit` is stored
   yearly, and the derive step converts the monthly answer. Each currency question carries its period.
3. **Personal fields.** The PDF adds more personal fields:
   - residential address, business name, registered office
   - tenant names, co-owners, promoters
   - lead practitioner, borrower
   All are marked personal, so none reaches a model, a web query or the logs.
4. **Business intakes.** `business_intake.py` (Project, Machinery, Medical, MSME) has its own questions and its own
   figures (`business_figures.py`). The PDF replaces the questions. The figures stay and read the same keys.
5. **Car intake.** `car_intake.py`'s questions are replaced. Its keys are read only by itself, so the old intake is
   retired with the old flow.
6. **Saved chats.** The key map (old key → new key) covers each renamed meaning. Examples: `prop_occupancy` stays;
   `hl_purpose` and its values stay; `bt_needed` goes into `requirement`.

---

## 6. Decisions for the owner (please answer each)

| # | Question | Options | Recommendation |
|---|---|---|---|
| 1 | **Required vs partial.** Today every answer is required (2026-11-04). The PDF says partners may enter partial details. | a) keep all required; b) save a partial draft and assess only when the engine minimum is answered | **b** |
| 2 | **Form length.** Show all applicable questions, or required ones first with the optional ones folded under "More details"? | all / folded | **folded** |
| 3 | **Admin-added questions** count in calculations only after a code change (they are "information only" until then). Acceptable? | yes / no | **yes** |
| 4 | **Condition builder.** AND / OR groups with one nesting level on screen, with JSON for anything deeper. Acceptable? | yes / no | **yes** |
| 5 | **Document verification.** Who marks a document verified or rejected? | admin / Support Manager / the partner's team lead | **admin and Support Manager** |
| 6 | **"Other" loan type.** The PDF has none (it covered standalone BT and commercial property purchase). | Part 1 questions only / remove the chip | **Part 1 only** |
| 7 | **Golden run** (≈ ₹420, ≈ 1.5 h) before switching on? | yes / later / no | **yes, before `on`** |
| 8 | **The engine gaps in section 3.** Should the questions the PDF dropped be kept as a short "Checking points" section at the end of every category? This is the approach of earlier decision 10. It covers current overdue, settled / written off, 6-month enquiries, months of salary credits, credit-card payments, income method, Home Loan property category, and the PL card / app-loan BT. Should the Professional term loan be kept? | keep as checking points / drop and accept the weaker checks | **keep as checking points (≈ 4–8 answers); keep Professional TL** |
| 9 | **Changed options.** Should the employer category, salary mode and employer type use the PDF options on screen, with the engine values stored underneath (as in section 5 item 1)? | yes / change the engine values | **yes** |
| 10 | **Old flow removal.** When should the old question code be removed: after N weeks of `on` in production? | 2 weeks / 4 weeks / owner says | **owner says** |

### Answers (2026-11-30)

| # | Decision |
|---|---|
| 1 | **Partial draft.** The assessment runs once the engine minimum is answered; the rest shows as Missing (owner) |
| 2 | **Required first, optional folded** under "More details" (owner) |
| 3 | Admin-added questions are **information only** until code reads them (recommendation, not objected to) |
| 4 | **AND / OR with one nesting level** on screen, JSON for deeper conditions (recommendation) |
| 5 | **Admins only** verify or reject documents (owner) |
| 6 | **"Other"** asks Part 1 only (recommendation) |
| 7 | Golden run: **ask again before `on`** (it has a cost) |
| 8 | **Drop the engine gaps** (owner). Ask exactly the PDF. The lender checks that read `overdue`, `settled`, `enquiries_6m`, `salary_credits`, `card_dues`, `income_method`, Home Loan `legal_cat`, and the PL card / app-loan BT become **"not verified"** in the assessment. They are never assumed to pass. A partner who types such a fact in free text still has it read. The Professional **term loan** path goes too: the PDF has OD and Equipment only. `urgency` is dropped |
| 9 | **PDF options on screen, engine values stored** (recommendation) |
| 10 | Old code removal: **the owner says when** |

Consequence of decision 8 for stage 1:
- The engine test changes from "every engine key is reachable" to "every engine key is either reachable or on the
  accepted-gap list (section 3)".
- The rules engine must report an unanswered key as **not verified**, never as pass. The stage-1 tests check this
  for each gap key.

**Checked in the code (2026-11-30).** `rules.py` already reports each gap key as UNKNOWN ("Not known yet …")
when it is missing:
- `_yes_no_check` for `overdue` / `settled`;
- `_count_check` for `enquiries_6m`;
- `_min_check` for `salary_credits`;
- `_list_check` for `income_method`;
- the FOIR card-dues branch.
`case_flags.py` raises a red flag only on a "Yes" or on a count, so a missing answer raises no flag. **No engine
change is needed.** The stage-1 tests pin this behaviour.

Also, `rules.py` (line 547) already reads `gross_salary` for lenders whose FOIR is on gross salary. The PDF's
"Monthly Gross Salary" uses that key, so this check becomes answerable.
