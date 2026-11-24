# Four business loan types: Stage 0 audit (2026-11-24)

Stage 0 of `NEW_LOAN_TYPES_PROMPT.md`. No product code changed. This lists:
- where loan types live in the code;
- how each of the 60 questions becomes answers;
- the question count for each loan type;
- the decisions the user needs to make.

---

## 1. Where a loan type lives today (each new type needs an entry)

| Place | File | What it holds | Notes for the four types |
|---|---|---|---|
| Product list | `app/rag/questionnaire.py` `LOAN_TYPES`, `CASE_LOAN_TYPES` | the loan-type chips, saved-case validation | add 3 (Machinery Loan exists) |
| Frontend list | `frontend/src/format.js` `LOAN_TYPES` | admin filters (Admin, Ads, KB, RAG quality) | mirror the 3 |
| Question modules | `questionnaire.py` (`MACH` = 15 old machinery questions) | per-loan questions | 4 new modules; `MACH` kept for flag off |
| Amount range, "Needed to match lenders" | `AMOUNT_RANGE`, `MIN_BY_LOAN` | unusual-amount check, readiness gate | entries per type |
| Personal data | `PERSONAL_KEYS`, `NAME_KEYS`, `llm_safe_case` | never sent to a model | promoters, buyers, supplier, existing lenders |
| Answer types | `kind_of`, `validate`, `_check` | validation, confirmations | no multi-select today (see decision 4) |
| Product words | `app/rag/entities.py` `PRODUCTS` | routing, KB ranking, RM-list matching | **"msme loan" and "sme loan" map to Business Loan today**; "Project Finance" and "CGTMSE" exist as KB topics only |
| Case memory | `app/rag/case_memory.py` (`_NOT_LOAN_TYPES` holds "CGTMSE") | typed details, loan type from text | CGTMSE must stay a scheme, not a type; MSME words must move |
| Indicative formula defaults | `app/rag/eligibility.py` `ASSUMPTIONS`, `INCOME_SOURCES`, `NOT_COMPUTED` | FOIR / rate / tenure illustrations, income source | per type; Project Finance like Construction Finance (no FOIR formula) |
| Formula profiles | `app/rag/products.py` `PROFILES` | `machinery`, `medical`, `msme`, `wc`, `builder` (Document Chat) | reuse; add `project` |
| Lender parameter sets | `app/rag/lender_params.py` | 26 sets; 6 machinery sets (Indian Bank, IDBI, IOB, Union, IndusInd, Aditya Birla), all PENDING | none for medical, MSME or project |
| Lender rules | `data/policies/*.yaml`, approved facts | rules engine | **no rules for any of the four**: every lender will be "lender rule not loaded" / Unverified |
| 21-point checklist | `app/rag/checklist.py` `ASSET_LOANS`, `FACILITY_LOANS`; `checklist_flow.py` `facility` question | applicability | add Medical to asset loans, MSME to facility loans; Project Finance to secured |
| Documents list | `app/services/doc_checklist.py` (`BUSINESS`, asset lines) | the documents section | per-type lines (DPR, Udyam, AERB, quotation ...) |
| Answer words | `app/rag/profile.py` `CASE_TOPICS`, `_CASE_WORDS` ("Hospital" = hospital/nursing home/clinic) | special-segment lender fit | a medical-equipment case must not be filed as a "Hospital" project |
| RM lists | `app/rag/bankers.py` via `entities.product_aliases` | banker table | local RM rows: "Machinery loan" 440, "Term Loan" 958, "SME Loan" 135, "MSME" 109, "MSME-LAP" 121, "Doctor Loan" 233, "Medical Equipment Loan(s)" 2, no "Project" rows (production has 3.6x more rows: check there) |
| Policy research | `app/services/policy_research.py` | official-site search words | per type |
| Report blueprints | `app/services/report_cases.py`, `app/report_patterns/*.yaml` | example cases per type (flag off) | none for the new types; leave them out of blueprints |
| Doc Chat words | `app/rag/doc_policy.py` `_LOAN_TYPES` | Document Chat loan-type words | unchanged (Document Chat stays separate) |
| Tests that loop over every type | `tests/test_checklist_flow.py` (`COMBOS` over `CASE_LOAN_TYPES`) | | will cover the new types automatically |

Constitution options already differ between two places: Working Capital and Business Loan offer "Pvt Ltd" and "Ltd",
while the checklist offers "Private Limited" and "Public Limited". The new types will use the checklist's wording, and
`match_option` will accept both.

---

## 2. Proposed answers per question

How this works:
- A question is one answer when its parts are a description, or a fixed list of amounts. For example, "land /
  civil / equipment / contingency / IDC" is answered as one amount list, the way the 3-year turnover question is
  today.
- A question is split where its parts are of different kinds (a choice, an amount and a date).
- Existing keys are in `code`, so the rules engine, case memory and the case sheet keep working.
- **M** = needed to match lenders.
- **DK** = "Do Not Know" is offered.

The questions every loan already asks (`COMMON`) are not asked twice:
- **The type's own question takes the common key at its own place:** `loan_amount` in A6 / B2 / C7 / D4, `cibil`
  in A14 / B15 / C15 / D14, and `existing_emi` in A14 / B14 / C14 / D11.
- **Asked as today:** `name` (the borrower's name), `mobile`, `pin` (the main promoter's home PIN), `age` (the main
  promoter's age), `overdue`, `settled`, `urgency`.
- **`profile` is set by the loan type, not asked:** Project Finance, Machinery and MSME are filed as Self-Employed
  Business. Medical is filed as Self-Employed Professional (practitioner or clinic) or Self-Employed Business
  (diagnostic centre or hospital), from answer C1.

### A. Project Finance (`Project Finance`, new)

| # | Answer key(s) | Type / options | Asked when |
|---|---|---|---|
| 1 | *`pf_output`*; *`pf_stage`* | text; New venture / Expansion / Modernisation | always |
| 2 | `constitution`; *`promoters`* (personal); *`similar_projects`* | choice; text; count (0 if none) | always |
| 3 | *`project_location`* (town); `project_pin` **M**; *`site_tenure`* **M** | text; PIN; Owned / Leased / Allotted (MIDC or other industrial body) | always |
| 4 | *`lease_years_left`*; *`lease_renewal`* | years; Renewal right / No renewal right / DK | site leased or allotted |
| 5 | *`cost_heads`* **M** | money list: land / civil works / equipment / contingency / IDC (0 for none); `project_cost` = the total, shown back to confirm | always |
| 6 | `loan_amount` **M** (term loan); *`wc_needed`*; *`first_disbursement`* | money; money (0 if none); date | always |
| 7 | *`promoter_land`*; *`promoter_cash`* **M**; *`promoter_balance`*; *`promoter_balance_by`* | money ×3; date (if balance > 0) | always |
| 8 | *`subsidy_expected`*; *`subsidy_received`* (DK); *`subsidy_source`*; *`other_funding`* | money; money; text (if expected > 0); money (0 if none) | always |
| 9 | *`approvals_in_place`*; *`approvals_pending`*; *`approvals_delay`* | text; text ("None" allowed); Yes / No / DK (if pending) | always |
| 10 | `pct_complete`; *`cost_to_complete`*; *`cod_date`* **M** | percent; money; date (first revenue) | always |
| 11 | *`offtake_evidence`*; *`order_value`*; *`buyers`* (personal) | Purchase orders or agreements / Letters of intent / Existing customers / None yet; money (if orders or LOI); text | always |
| 12 | *`breakeven_util`*; *`breakeven_by`* | percent; date | always |
| 13 | `cfads` **M** (yearly cash for repayment after operating costs); *`late_start_cover`* | money; Promoter funds or reserve / Moratorium covers it / Not covered / DK | always |
| 14 | `existing_emi` **M**; *`guarantees`*; *`security_pledged`* | money; money (0 if none); text ("None" allowed) | always |
| 15 | *`pf_docs`* | documents choice: DPR / cost estimates / projected cash flows / financial statements / promoter contribution proofs | always |

**Count:** 36 type questions, 40 if the site is leased, plus 8 common, so **44 to 48**. Construction Finance asks
16 + common.

### B. Industrial machinery finance or refinance (`Machinery Loan`, existing key, new questions)

| # | Answer key(s) | Type / options | Asked when |
|---|---|---|---|
| 1 | *`mach_request`* **M** | New machine / Used machine / Refinance of owned machine / Takeover of machinery loan | always |
| 2 | `loan_amount` **M**; *`mach_purpose`*; `tenure_months` | money; Expansion / Replacement / New unit or line / Other; months | always |
| 3 | `biz_does`; `constitution`; `business_years` **M** | text; choice; years | always |
| 4 | `install_pin` **M**; *`premises`* | PIN; Owned / Leased / Rented | always |
| 5 | `machine` (make and model); *`capacity`*; `mfg_year`; *`origin`* | text; text; year; Made in India / Imported | always |
| 6 | `supplier` (personal); `basic_cost`; `invoice_amt` **M** | text; money before GST; money incl. taxes, freight, duty, installation | new or used purchase |
| 7 | *`advance_paid`*; `margin`; *`supplier_due`* | money ×2; date | new or used purchase |
| 8 | *`extra_output`*; *`monthly_gain`*; *`gain_basis`* | text; money a month; Orders in hand / Past sales / Supplier or consultant estimate / Promoter's estimate | purpose Expansion or Replacement |
| 9 | *`machine_condition`*; *`operating_hours`* (DK); *`residual_life`* (DK); `valuation` (DK) | Good / Average / Poor; count; years; money | used, refinance, takeover |
| 10 | *`ownership_docs`* | documents choice: purchase invoice / payment proof / fixed asset register / serial number on invoice | refinance |
| 11 | *`machine_charged`* | No / Existing machinery loan / Bank's charge on fixed assets / DK | used, refinance, takeover |
| 12 | `bt_lender`; `bt_outstanding` (foreclosure amount); `bt_topup` (additional cash) | text; money; money (0 if none) | takeover |
| 13 | *`turnover_2y`* **M**; *`profit_2y`* **M**; *`credits_monthly`* | money list (2 years); money list; money a month | always |
| 14 | `existing_emi` **M**; *`ccod_util_pct`*; *`emi_capacity`* | money; percent (0 if no CC/OD); money a month | always |
| 15 | `cibil` **M**; `overdue_6m` (DK); `bounces_6m`; `enquiries_6m` (DK) | CIBIL; count; Yes / No / DK; count | always |

**Count:**
- new machine: 25 type questions + 8 common = **33**;
- used machine: about 35 + 8;
- refinance: 30 + 8;
- takeover: 32 + 8.

The old machinery set asks 15 + common.

### C. Medical equipment finance (`Medical Equipment Loan`, new)

| # | Answer key(s) | Type / options | Asked when |
|---|---|---|---|
| 1 | *`med_borrower`* **M** | Individual practitioner / Clinic / Diagnostic centre / Hospital (sets `profile`) | always |
| 2 | `qualification`; `registration`; `specialization`; `practice_years` **M** | text; Yes / No / DK; text; years | always |
| 3 | `install_pin` **M**; *`premises`* | PIN; Owned / Leased / Rented | always |
| 4 | *`equipment_name`*; `machine` (make and model); *`med_cond`* **M** | text (e.g. "1.5T MRI"); text; New / Refurbished / Imported new / Imported refurbished | always |
| 5 | *`med_use`*; *`operational_by`* | New facility / Replacement / Additional service; date | always |
| 6 | `supplier` (personal); *`cost_items`* **M** | text; money list: equipment / taxes / accessories / installation / site preparation (0 for none); `invoice_amt` = the total | always |
| 7 | `margin`; `loan_amount` **M**; `tenure_months`; *`supplier_due`* | money; money; months; date | always |
| 8 | *`equip_age`*; *`service_history`*; *`warranty_months`*; *`residual_life`* (DK); `valuation` (DK) | years; OEM-serviced with records / Partial records / No records; count; years; money | refurbished |
| 9 | *`site_prep`*; *`approvals_pending`*; *`operator_available`* | text; text ("None"; e.g. AERB licence, PCPNDT registration); Yes / No / DK | always |
| 10 | *`procedures_month`*; *`volume_basis`* | count; Current volumes / Referral tie-ups / Estimate only | always |
| 11 | *`fee_per_procedure`*; *`cost_per_procedure`*; *`fixed_costs_month`* | money; money (consumables); money (staff and maintenance) | always |
| 12 | *`payers`*; *`collection_days`* | Mostly patients / Hospitals / Insurers or TPA / Government schemes / Mixed; count | always |
| 13 | *`receipts_2y`* **M**; *`income_2y`* **M**; *`itr_bank_available`* | money list; money list; Both / ITR only / Bank statements only / Neither | always |
| 14 | `existing_emi` **M**; *`lease_rentals`*; *`emi_capacity`* | money; money (0 if none); money a month | always |
| 15 | `cibil` **M**; `overdue_6m` (DK); `bounces_6m`; `enquiries_6m` (DK) | as B15 | always |

**Count:** 34 type questions, 39 if refurbished, plus 8 common, so **42 to 47**.

### D. MSME and SME loans, CGTMSE (`MSME Loan`, new)

| # | Answer key(s) | Type / options | Asked when |
|---|---|---|---|
| 1 | `biz_does`; *`udyam_class`* **M** | text; Micro / Small / Medium / Not registered / DK | always |
| 2 | `constitution`; *`promoters`* (personal); `business_years` **M** | choice; text; years | always |
| 3 | *`regd_pin`*; `biz_pin` **M** (operating unit); *`premises`* | PIN; PIN; Owned / Rented / Leased | always |
| 4 | `loan_amount` **M**; *`msme_purpose`*; *`needed_by`* | money; text; date | always |
| 5 | *`msme_facility`* **M**; *`request_kind`* **M** | Term loan / CC or OD / Both; Fresh / Enhancement / Takeover | always |
| 6 | *`assets_to_buy`*; *`quotation_total`*; `margin` | text; money; money | term loan or both |
| 7 | *`stock_days`*; *`debtor_days`*; *`creditor_days`* | count ×3 | CC/OD or both |
| 8 | `stock`; `debtors`; `creditors`; *`debtors_overdue`* | money ×4 | always |
| 9 | *`turnover_2y`* **M**; *`profit_2y`* **M**; `gst_registered`; *`gst_sales_cy`* | money list ×2; Yes / No; money (if GST) | always |
| 10 | *`credits_monthly`*; `abb` | money ×2 | always |
| 11 | *`existing_lenders`*; *`existing_limits`*; *`existing_outstanding`*; `existing_emi` **M**; *`ccod_util_pct`* | text ("None"); money ×3; percent | always (the last 4 skipped when "None") |
| 12 | *`cgtmse_existing`*; *`cgtmse_detail`*; *`cgtmse_amount`* | No / Yes / DK; text; money (if Yes) | always |
| 13 | *`assets_charged`*; *`collateral_free`*; `collateral_value` | text ("None"); Without collateral / Collateral available; money (if available) | always |
| 14 | `cibil` **M**; `overdue_6m` (DK); `bounces_6m` (cheque returns); *`excess_drawings`* | CIBIL; count; Yes / No / DK; Yes / No / DK | always |
| 15 | *`msme_docs`* | documents choice: Udyam / financials / ITRs / GST returns / bank statements / sanction letters | always |

**Count:**
- term loan only: about 38 + 8 common = **46**;
- CC/OD only: about 38 + 8;
- both: 41 + 8 = **49**.

Today the Business Loan set asks 16 + common, and Working Capital about 27 + common.

---

## 3. Figures each answer feeds (all from code)

| Loan | Figures |
|---|---|
| Project Finance | total cost; means of finance and funding gap; promoter share (%), with the balance still due; debt-equity; DSCR from `cfads` against the new EMI plus `existing_emi`; months to COD and the moratorium it implies; break-even utilisation flag |
| Machinery | eligible asset value (`basic_cost`, GST financed or not, valuation haircut); LTV; margin share and funding gap; machine age at maturity against `residual_life`; takeover amount = `bt_outstanding` + `bt_topup`; EMI room from `profit_2y` / `credits_monthly` and `existing_emi`; payback from `monthly_gain` |
| Medical | eligible equipment value; margin share; monthly surplus = procedures × (fee − consumables) − fixed costs; new EMI ÷ surplus; DSCR from `income_2y`; collection lag from `collection_days` |
| MSME | term loan on `quotation_total` − `margin`; working capital by turnover method (20%), drawing power (stock + debtors − creditors, with margins) and holding period from the days; existing limits and utilisation; DSCR / FOIR from `profit_2y`; CGTMSE screen (Micro/Small, collateral-free, no existing cover on the same facility; ceiling as an assumption, not a rule) |

The existing `calc_masters.py` functions cover `eligible_asset_value`, `drawing_power`, `final_cap`, `cash_available`,
`asset_tenure_check` and `pv`. The new ones are Project Finance means-of-finance and DSCR-by-year, and Medical
procedure surplus. They are small and follow the same pattern.

---

## 4. Decisions for the user

1. **Screen names:** "Project Finance", "Machinery Loan", "Medical Equipment Loan", "MSME Loan (CGTMSE)"? The stored
   names can be shorter ("MSME Loan").
2. **Machinery.** The proposal: the new questions replace the old 15 under the same "Machinery Loan" name, because
   the 6 lender parameter sets, the RM lists (440 rows), the checklist and Document Chat use it. The alternative is
   a separate "Industrial Machinery" type next to the old one.
3. **MSME words.** Today "msme loan" and "sme loan" typed in chat mean Business Loan. Should they mean the new MSME
   Loan (proposed), with "unsecured business loan" staying Business Loan?
4. **Question length.** The four types ask about 33 to 49 questions, compared with about 25 to 35 for most types
   today. The options:
   - (a) keep the split above (proposed: every figure is checked and used);
   - (b) one free-text answer per question (15 + common), with code reading the figures and asking back only the
     ones it can't find. This is shorter, but the readings are less reliable.
5. **Document questions** (A15, B10, C13, D15):
   - (a) a new tick-several chip question (proposed; needs a small frontend change);
   - (b) one Yes / No / Do Not Know question per document, which adds 5 to 6 questions each.
6. **CGTMSE wording:** "Looks eligible to be screened for CGTMSE cover; the lender applies for it". The scheme
   ceiling is shown as a dated assumption the admin can edit, not as a current rule.
7. **A credit report per type**, like Construction Equipment's 8 sections: now, later, or never? The proposal is
   later. They use the normal 7-section answer first.
8. **The "5 of 15 · Project cost" headings:** show them (proposed), or plain questions?

---

### Decided 2026-11-24 (user)
- Machinery: the new questions **replace** the old 15 under "Machinery Loan" (flag on); the old set stays for flag off.
- Length: **split into checked figures** (section 2 as proposed).
- Documents: **tick-several chips** (a new multi-choice question kind).
- MSME words: "msme", "sme", "Udyam" and "CGTMSE" typed in chat **mean the new MSME Loan**; "unsecured business loan"
  stays Business Loan.
- Not asked, proposals stand unless the user says otherwise: the screen names in point 1, the CGTMSE wording in
  point 6, the credit report later (point 7), the "5 of 15" headings shown (point 8).

## 5. Baseline

Non-golden unit and integration suite (`tests/`, without golden, gate, system and E2E), 2026-11-24, before any
Stage 1 code: **3,115 passed** in 20 min 27 s.
