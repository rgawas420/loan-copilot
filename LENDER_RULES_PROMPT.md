# 9paisa Loan Copilot: Rule-Based Lender Screening (staged build prompt)

Act as a principal backend architect, senior full-stack developer and Indian retail, mortgage and MSME credit expert,
working in the existing 9paisa Loan Copilot repo (FastAPI + React, branch `byok`).

Source: the user's rules document `rules.pdf` (2026-12-08). It sums up the 9paisa source files *make rule.docx*,
*9paisa_CIBIL_KPI_Developer_Requirements*, *9paisa_HL_LAP_CIBIL_Call_Master_List*, *Home_Loan_OD_Banks-1*,
*9Paisa_Simple_Lender_List*, *9paisa_Code_Verified_Prime_Lenders* and *9paisa_Affordable_Lenders*. Ask the user for
any of these files that are not already in the knowledge base.

**The goal:** when a customer's details meet a configured condition, the matching lender options appear
automatically, each with a **Why this lender matched** section. That section shows the conditions met and anything
still to be verified. For example:

- CIBIL 750+ with a clean history shows the prime list.
- CIBIL below 700, or any adverse credit history, opens the CIBIL Call module.
- A Personal Loan balance transfer request shows the PL BT lenders.
- A Home Loan overdraft request shows the HL OD lenders.
- An applicant outside 21–65 gets an age warning.

These are **screening and referral rules**. They are not approvals.

**This is an upgrade, not a new engine.** Build on what exists, and add no second matcher, rules engine, lender
master, PIN lookup or approval flow:

- **Hard checks:** the lender rules engine in `app/rag/rules.py`, including `checkpoint_checks`, the PASS / FAIL /
  UNKNOWN / DEV results and `unknown_answer`.
- **The 21-point checklist:** `app/rag/checklist.py`.
- **Lender programs:** `app/rag/policies.py` `Program`, including `min_cibil`, `cibil_deviation_floor`, `age_min`,
  `age_max`, `age_max_at_maturity`, `amount_min`, `amount_max`, `max_ltv`, `ltv_slabs`, `property_types_allowed`,
  `property_types_excluded`, `locations_*`, `pins_*`, `no_overdue`, `no_settled`, `no_bounces`, `overdue_*`,
  `facility_types` and `tenure_*`.
- **Admin-approved policy facts:** `app/services/fact_programs.py`.
- **Lender names:** `canonical_lender` in `app/services/banker_directory.py`.
- **Lists:** the admin-approved company and PIN lists in `app/services/lender_lists.py` and `pin_lists.py`.
- **Ranking:** the Bank Fit Score and comparison (`BANK_COMPARE`).
- **Bankers:** the banker / RM directory.
- **Intake:** the New Chat intake and questionnaire (`app/rag/categories.py`). It already asks `bt_kind`,
  `coapp_age`, settled / written off, and property types including Gram Panchayat, Gunthewari, Gaothan, R-Zone and
  Sheti.

Work one stage at a time. After each stage, stop and report what changed, the test results and anything you found.
Do not start the next stage until the user says so.

---

## 1. Rules that cannot be broken

**Accuracy**
- **Never invent a threshold.** Use only a number the source gives. If a lender's minimum CIBIL is not in the source,
  it is unknown. The source says this plainly about SMFG.
- **Missing details are UNKNOWN, never YES or NO.** A missing answer or "Do not know" is UNKNOWN. An UNKNOWN
  condition never makes a rule match, and it never excludes a lender. It becomes a "still to verify" line.
- **A screening match is never "approved", "eligible" or "guaranteed".** Use these labels:
  - **Screening option:** the rule matched and the lender's known checks passed.
  - **Verification required:** the rule matched, but a check is unknown or the lender's policy is not loaded.
  - **Credit deviation confirmation required:** the lender considers the profile only as a deviation.
  - **Not shown:** a known check failed. The reason is kept in the log.

  Every result ends with "Indicative only. The lender makes the final decision."
- **A screening list widens the search; it never overrides a lender's own policy.** A lender from a rule's list still
  goes through the existing hard checks (`rules.py`, the checklist, PIN and company lists) wherever its program or
  facts are loaded. Where nothing is loaded for that lender and product, show it as **Verification required**, never
  as a confirmed match.
- **When several rules match, show the union.** Each lender appears once and names every rule that brought it in.
- **Property:**
  - An unknown property type is never a confirmed property match.
  - A lender whose loaded policy excludes the customer's property type is not shown.
  - A lender with no property policy for that product shows **Property eligibility confirmation required**.
  - Never assume all of a lender's products accept the same property types.
- **Lender names go through `canonical_lender`.** The source writes them in several ways:
  - "Bajaj Finance" and "Bajaj Finserv", but Bajaj Housing Finance is separate.
  - "Utkarsh Finance" and "Utkarsh Small Finance Bank".
  - "Chola" and "Cholamandalam".
  - "IDFC Bank" and "IDFC First Bank".
  - "Kotak Bank" and "Kotak Mahindra Bank".

  List every name you could not map in the Stage 0 audit; do not guess.
- **No model call.** Rule evaluation is code only, and no model decides whether a rule matched.

**Rules are data, not code**
- **Storage:** rules live in the database, not in React components or Python constants. Admins activate,
  deactivate, edit and version them without a code change.
- **Only an admin can approve a rule.** The rules from `rules.pdf` are seeded as **drafts**, and an admin approves
  each one. This is the same principle as lender facts.
- **What each rule keeps:** its policy source (file name), verification date and verification status. The status is
  one of SCREENING_LIST, POLICY_VERIFIED or NEEDS_CONFIRMATION. Sources and file names are shown to admins only.
- **Conditions are evaluated by a small, safe evaluator.** Never use `eval`.
  - It works on a whitelist of case fields and operators: `==`, `!=`, `>=`, `>`, `<=`, `<`, `between`, `in`,
    `is_unknown` and `is_known`.
  - It supports `all` / `any` nesting.
  - It uses three-valued logic. Under `all`, an UNKNOWN part with no FALSE part gives UNKNOWN. Under `any`, an
    UNKNOWN part with no TRUE part gives UNKNOWN.
- **Every evaluation is logged:** the rules that matched, did not match or were unknown, and why each lender was
  shown or left out. These logs are what admins see. They hold no PAN, Aadhaar, mobile or names.

**Privacy and process**
- **Personal data never goes to a model, a web query or the logs.**
- **Golden tests:** do not run golden tests, golden seeds or the release gate without the user's explicit OK.
- **Production:** do not deploy, change a server `.env` or touch production data without the user's explicit OK.
- **Commits:** do not commit unless asked. Check `git status` first and leave unrelated changes alone. `.claude/`,
  `language-review-2026-11-30.csv` and `sarvam_chat.py` are untracked today, and the `mobile` submodule is not
  touched.
- **Switch:** everything sits behind one switch, `LENDER_RULES`, default `off`:
  - `off`: the app is exactly as before.
  - `shadow`: rules are evaluated and logged, and nothing is shown.
  - `admin`: only admins see the results.
  - `on`: partners see them.

**Decisions the user already made: do not reopen or undo these**
- Every intake question is mandatory; unusual answers are confirmed; red flags are raised.
- Lender facts are approved only by admins.
- The 21-point checklist, the Bank Fit Score and the company and PIN list checks keep working as they do. Screening
  feeds them and does not replace them.
- Answers and screens come in the user's language (English, Hinglish, Hindi, Marathi).
- The Free plan limits, the spend cap and the usage meter stay as they are.

---

## 2. The rules to seed (from `rules.pdf`, as drafts)

Seed each of these as one rule. A rule has a stable `rule_id`, a name, the loan types it applies to, a priority,
its conditions, its actions, its source file and the verification status SCREENING_LIST.

| # | rule_id (suggested) | When | Then |
|---|---|---|---|
| 1 | `CIBIL_750_CLEAN` | CIBIL ≥ 750, no historical DPD, active overdue 0, no settlement, no write-off, no EMI bounce | Prime screening list: HDFC Bank, ICICI Bank, Kotak, Axis, IndusInd, Deutsche Bank, DBS, Bandhan Bank, Bajaj Finserv (subject to product and lender-code availability) |
| 2 | `CIBIL_700_749_CLEAN` | 700 ≤ CIBIL < 750 and the same clean history (EMI bounce is not in this rule's source) | Standard matching on the normal lender database with the product, income, amount, location and property filters; **do not** show rule 1's list as an exclusive list |
| 3 | `CIBIL_BELOW_700` | CIBIL < 700 | CIBIL Call module, plus the score band below |
| 4 | `ADVERSE_CREDIT` | **Any** of: historical DPD, EMI bounce, settlement, write-off, active overdue > 0, credit card overdue > 0, adverse bureau remarks | CIBIL Call module **regardless of score**; do not drop the case on score alone; show the exact adverse issue; match the CIBIL Call lenders (below) |
| 5 | `PL_APP_LOAN_BT` | Personal Loan and requirement = app loan balance transfer | Tata Capital, Poonawalla Fincorp, Cholamandalam, SMFG, IDFC First Bank, L&T Finance |
| 6 | `PL_CC_BT` | Personal Loan and requirement = credit card balance transfer | IDFC First Bank, Poonawalla Fincorp, Cholamandalam, Tata Capital, Piramal Finance, SMFG, ICICI Bank, Utkarsh SFB |
| 7 | `PL_OD` | Personal Loan and requirement = OD format | Bajaj Finance, Poonawalla Fincorp, Cholamandalam, Piramal Finance, Tata Capital, Kotak |
| 8 | `PL_CIBIL_ISSUE` | Personal Loan and (CIBIL issue or DPD) | Utkarsh (CIBIL 650+), SMFG (no threshold in the source: show "minimum score not loaded"), Piramal Finance (CIBIL 680+) |
| 9 | `HL_OD` | Home Loan and requirement = overdraft | The HL OD table below, with each bank's product name and condition |
| 10 | `AGE_RANGE` | Applicant or co-applicant age < 21 or > 65 | Age warning (separately for applicant and co-applicant); suggest replacing an ineligible co-applicant where permitted; check each lender's own `age_min` / `age_max` / `age_max_at_maturity` exceptions; show the longest tenure the age allows where the lender's policy is loaded |
| 11 | `PROPERTY_TYPE` | HL or LAP | Keep only lenders whose loaded property policy for **that product** includes the customer's property type (table below); then the location, amount and LTV checks |
| 12 | `HL_PRIME` | Home Loan, CIBIL ≥ 750 and a clean history (as rule 2) | Search the prime HL banks (SBI, Bank of Maharashtra, Bank of India, Canara, PNB, Union Bank, HDFC Bank, ICICI Bank, Axis, Kotak, HSBC, Federal Bank) and the prime NBFC / HFCs (Bajaj Housing Finance, LIC HFL, PNB Housing, Tata Housing Finance, L&T Finance, Jio Finance, ICICI Home Finance, Aditya Birla Housing Finance), filtered by product, amount, property and location |
| 13 | `AFFORDABLE` | CIBIL < 750, **or** income profile = non-prime, **or** the profile needs flexible credit | Search the affordable lender database. HL: Axis ASHA, Kotak Bharat Mortgages, Equitas SFB, AU SFB, Jana SFB, Ujjivan SFB, Utkarsh SFB, Aadhar Housing, Aavas, Vastu Housing, Piramal, Grihum, Chola, Muthoot Housing, TruHome, NIDO, KIFS, MAS Rural Housing. LAP: the **separate** affordable LAP list (ask for it), never the HL list. This is search routing, not underwriting: CIBIL < 750 alone does not make a lender eligible |

**CIBIL score bands (rule 3, from the CIBIL KPI requirements).** Show the band as the system action for the case:

| Score | Action |
|---|---|
| 750–900 | Normal matching |
| 700–749 | Standard matching |
| 650–699 | CIBIL Call module |
| 600–649 | Flexible-credit screening |
| 550–599 | Restricted screening |
| below 550 | Manual credit assessment |
| −1 / 0 | Separate NTC (new to credit) assessment |

**The CIBIL Call module (rules 3 and 4)** checks and shows:
- Historical DPD, with the highest DPD and the date of the last DPD.
- Active overdue.
- Settlement and write-off history.
- The latest 6-month and 12-month repayment history.

It then matches lenders by the screening floors in the HL/LAP CIBIL Call master list:

| Lender | Floor |
|---|---|
| Muthoot Housing Finance | 550+ |
| Sundaram Home Finance | 600+, salaried only |
| Truhome Finance | 630+ |
| KIFS Housing Finance | 650+ |
| NIDO Home Finance | 650+ |
| Utkarsh SFB | 650+ |
| Kissht | 650+ |
| MAS Rural Housing | 650+, with justification: show "Credit deviation confirmation required" |
| Equitas SFB | Case-to-case: show "Credit deviation confirmation required" |

Some lenders are listed only as **for discussion**: Ramkrishna Pure Finance, Arka Fincap, Motilal Oswal Home Finance,
Godrej Housing Finance – Affordable, HDB Financial Services – Prime LAP, Anand Rathi Global Finance, SRG Housing
Finance, Fedfina, InCred Finance, Kogta Financial and MAS Financial Services.
- Always show them as **Credit deviation confirmation required**.
- Never show them as confirmed adverse-credit acceptance.

The master list is for HL and LAP. The audit confirms which loan types it applies to; Personal Loan uses rule 8.

**HL OD (rule 9)**

| Bank | Product | Condition to show |
|---|---|---|
| SBI | MaxGain / MaxGain Hybrid | — |
| Bank of Baroda | Baroda Max Savings | Ready properties only |
| Axis Bank | Super Saver Home Loan | Profile-based eligibility |
| PNB | PNB Max-Saver | Drawing power reduces monthly |
| HSBC | Smart Home DLOD | Salaried and self-employed |
| Union Bank | Union Smart Save | — |
| Kotak Mahindra Bank | Smart Home Loan | — |
| ICICI Bank | Home Overdraft | Its mortgage / top-up OD is **not** a purchase home loan OD |
| Standard Chartered | Home Saver | Availability requires confirmation |
| HDFC Bank | Home Saver | Availability requires confirmation |
| Central Bank of India | Cent Home Double Plus | Availability requires confirmation |

**Property types (rule 11).** The customer's type must be explicitly in the lender's policy for that product:

| Customer's property type | The lender's policy must include |
|---|---|
| Flat, House, Shop, Factory, Warehouse, Industrial Shed | The same type |
| Gram Panchayat, Gunthewari, Gaothan, R-Zone | The same type |
| NA Plot | NA-TP, or the applicable NA plot type |
| Sheti Na Vikas | An explicit match for that lender and product (no general rule) |

How each case is decided:
- **Shown:** the property, location and loan amount all match.
- **Not shown:** the lender's loaded policy excludes the type.
- **Property eligibility confirmation required:** the type is unknown, or the lender has no property policy for the
  product.

Where the property-wise lender database (*9Paisa_Simple_Lender_List*) has a lender's collateral categories (Axis,
AU SFB, Aditya Birla Capital, Cholamandalam and others), load them as admin-approved facts per product. Do not
assume one product's list applies to another.

**Execution order (every evaluation, on every change to the case)**
1. Check the input: loan type, requirement, CIBIL, ages, income and the other mandatory details. A missing detail is
   UNKNOWN.
2. Special requirements: app loan BT, credit card BT, PL OD, HL OD.
3. CIBIL assessment: score band, DPD, overdue, settlement, write-off, EMI bounce.
4. Routing: prime, standard, affordable or CIBIL Call.
5. Property eligibility.
6. Financial eligibility: income, FOIR, amount, LTV. Use the existing code.
7. Age and tenure.
8. Final list: union, de-duplicate, drop failed lenders (keeping the reason), and classify the uncertain ones.

Re-evaluate whenever the case changes, including a question edit or a case-memory rewind.

---

## 3. Stages

### Stage 0: Audit (no code). Write `LENDER_RULES_AUDIT.md`
- **Field map.** For every condition field in section 2, give the existing case key (`cibil`, `overdue`, `settled`,
  `overdue_6m`, `max_dpd_6m`, `bounces_6m`, `bt_kind`, `facility`, `coapp_age`, the property type key and so on).
  Mark the fields the intake does not ask today:
  - written off, separately from settled
  - credit card overdue
  - adverse bureau remarks
  - last DPD date
  - 12-month repayment history
  - "income profile non-prime"
  - "needs flexible credit"
  - the PL requirement (app loan BT / CC BT / OD)

  Every intake question is mandatory, so each new question needs the user's OK.
- **Lender map.** For each lender named in section 2, give its `canonical_lender` name, and whether it has a loaded
  program or approved facts for each loan type the rule needs. Include `min_cibil`, property types, age and amount.
  List the names that do not map.
- **Conflicts and overlaps** in the source, each with a recommended answer:
  - Rule 1's nine lenders against rule 12's prime HL list for a clean Home Loan case. Union or one list? The
    source's own sample result shows rule 1's list for a Home Loan.
  - Rule 1 includes "EMI bounce = NO", but rule 2 does not.
  - Rule 4 says not to reject on score alone, while the existing `min_cibil` hard check fails a lender below its
    floor. Recommended: the customer is never dropped from screening, and each lender's own floor still applies.
  - Rule 13 makes every CIBIL < 750 case affordable, while rule 2 routes 700–749 to standard matching.
  - The Utkarsh 650+ floor in rule 8 (PL) against rule 4 (HL/LAP).
- **What the existing engine and the Bank Fit Score already do** for each rule, so nothing is built twice.
- **Where it shows:** the New Chat result, the checklist panel, the PDF report, and mobile.
- **Tables.** Map the document's proposed tables (section 9 of `rules.pdf`) onto the tables that already exist
  (programs, policy facts, lender lists, banker directory). Propose only what is truly new:
  - recommended: `sr_rules`, `sr_rule_versions` and `sr_runs`
  - plus the lender lists rules point to, `sr_lender_sets`, versioned like the company and PIN lists
- **Decisions for the user** (section 5), each with a recommendation.

### Stage 1: Rule store and evaluator (backend only)
- **Store:** the tables from the audit. Each rule is versioned: draft → active → archived, with restore. Lender sets
  (the named lists in section 2) are versioned and admin-approved.
- **Evaluator:** the safe three-valued evaluator from section 1. It takes the case dict and returns, per rule, TRUE /
  FALSE / UNKNOWN with the conditions behind it.
- **Seed:** the 13 rules, the bands, and the CIBIL Call, HL OD, prime, affordable and PL lists. All are drafts with
  their source file and SCREENING_LIST status. Seeding is idempotent and never overwrites an admin's edit.
- **Switch:** `LENDER_RULES` (off / shadow / admin / on).
- **Tests:** each operator, each `all` / `any` / UNKNOWN combination, every seeded rule against cases written for it,
  boundaries (exactly 750, 700, 650, 21 and 65), `-1` / `0` as NTC, and union with de-duplication.

### Stage 2: Case fields
- Add only the questions the user approved in Stage 0. Use the existing intake, questionnaire and templates, in all
  four languages. Confirm unusual answers, as today.
- Parse what partners already type ("no DPD", "settled 2022", "CC overdue 5k") into the fields, with code and tests.

### Stage 3: Screening in the matching pipeline
- Run the execution order of section 2 after the existing hard checks. Each lender gets one class (Screening option,
  Verification required, Credit deviation confirmation required, or Not shown) and the list of rules that brought it
  in.
- **Why this lender matched:**
  - the rule names
  - each condition met, with the case's value
  - each condition still unknown
  - each check still to verify: lender code, property policy, availability, deviation

  This is built in code, with no model.
- Log every run to `sr_runs`. In `shadow`, nothing on screen changes.
- Feed the classes to the Bank Fit Score and the checklist. Never let a screening match raise a lender above what its
  own failed checks allow.

### Stage 4: What partners see (New Chat)
- **Screening options block** in the result, grouped Screening option → Verification required → Credit deviation
  confirmation required. Each lender opens its **Why this lender matched**.
- **CIBIL Call panel** when rule 3 or 4 fires: the band, the adverse issues found, the six checks with their status,
  and the CIBIL Call lenders with their floors.
- **Special requirements** (BT, OD): the lender with the product name and the condition from the table.
- **Age warnings** for the applicant and co-applicant separately, with each lender's longest allowed tenure where its
  policy is loaded.
- Works on mobile, in light and dark themes, and in all four languages. It appears in the PDF report. "Not shown"
  lenders and their reasons are visible to admins only.

### Stage 5: Admin > Lender rules
- **List rules** with their status, version, source, verification date and status, and when each last matched.
- **Editor** for conditions (field / operator / value, `all` / `any` groups) and actions (lender set, category, CIBIL
  Call on or off, warning text). Save as a draft, approve, archive, restore. Every change goes in the activity log.
- **Lender sets:** edit and version the named lists, with name matching and an unmapped-name warning.
- **Try a case:** an admin fills in a sample case and sees every rule's result and the final list with reasons, before
  approving.
- **Runs:** recent evaluations, showing which rules fired and why each lender was shown or not. No personal data.

### Stage 6: Tests, shadow review and release guide
- **Tests:** unit tests for every rule and edge case; integration tests (switch modes, admin-only access, union,
  UNKNOWN handling, re-evaluation after a question edit); a browser check of the result and the admin pages on
  desktop and phone.
- **Shadow comparison:** run the rules in `shadow` over saved cases (anonymised). Report how often each rule fires and
  how the lists differ from today's results. Ask before running anything golden.
- **Release guide:** write `LENDER_RULES.md` covering what each switch value does, how to edit and approve rules, the
  rollout (off → shadow → admin → on) and how to roll back.

---

## 4. Done means
- Every rule in section 2 is in the database as an approved version. An admin can switch it off or edit it without
  a deploy.
- For any case, each lender shown names the rule(s) behind it and the conditions met. Nothing unknown is shown as met.
- A missing detail never shows or hides a lender on its own. It is listed as "still to verify".
- No threshold appears that the source or an approved fact does not give.
- With `LENDER_RULES=off`, the app and all existing tests behave exactly as before. The full non-golden regression is
  green.

## 5. Decisions for the user (ask in Stage 0, with a recommendation each)
1. **Rule 1 against rule 12** for a clean Home Loan case: show the union, or one list? Recommended: the union, with
   each lender labelled by its rule.
2. **Adding questions.** Which new intake questions to add (section 3, Stage 0, field map)? Recommended: written off,
   credit card overdue and the PL requirement now; adverse remarks, last DPD date and 12-month history only when a
   CIBIL report is attached.
3. **"Non-prime income profile" and "needs flexible credit"** are not defined in the source. Should they be defined
   (for example cash salary, informal income, thin file), or dropped from rule 13 for now? Recommended: drop them
   until defined.
4. **Rule 13 against rule 2** for CIBIL 700–749: run both standard matching and the affordable search, or standard
   only? Recommended: both, with affordable lenders labelled "Affordable search".
5. **The separate affordable LAP list** is not in `rules.pdf`. Please provide it. Until then, LAP shows no
   affordable list.
6. **Who sees screening** when it is `on`: partners only, or customers (User accounts) too? Recommended: partners
   only.
7. **Where the CIBIL Call module lives:** inside New Chat only, or also tied to Tools > CIBIL Check (Rs 100) when
   that ships? Recommended: New Chat now, and link the two in the CIBIL Check stage.
