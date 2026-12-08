# Lender Screening Rules: Stage 0 audit

Stage 0 of `LENDER_RULES_PROMPT.md` (2026-12-08). No code was changed.

**What was read**
- The user's `rules.pdf`.
- Its seven source files in `~/Downloads`: *make rule.docx*, *9paisa_CIBIL_KPI_Developer_Requirements*,
  *9paisa_HL_LAP_CIBIL_Call_Master_List*, *Home_Loan_OD_Banks-1*, *9Paisa_Simple_Lender_List*,
  *9paisa_Code_Verified_Prime_Lenders* and *9paisa_Affordable_Lenders*.
- The intake (`app/rag/categories.py`), the rules engine (`app/rag/rules.py`), lender programs and facts, the lender
  name matcher, and the Bank Fit Score lender universe (`app/intelligence/bank_case.py`).

All counts below are from the **local** database and files. The server was not looked at; that needs your OK.

---

## 1. The short version

1. **Most of what the rules need is already asked**, but four gaps matter:
   - Home Loan overdraft is not one of the Home Loan purposes.
   - Personal Loan "in OD format" is not asked.
   - DPD older than 6 months is not asked.
   - Adverse bureau remarks are not asked.

   The app loan BT and credit card BT questions already exist (`bt_app_loan`, `bt_credit_card`).
2. **Almost no lender has a loaded policy to check against.** Locally there are 7 lender programs from 4 lenders
   (ICICI Bank, Equitas SFB and Jio Finance for Home Loan; DBS for LAP). None of them has property rules.

   So for nearly every lender a rule brings in, the honest label today is **Verification required**, not "Screening
   option". The rules will still show the right lenders for the right case. They just cannot yet confirm amount,
   property or age for most of them.
3. **The source files are fuller than `rules.pdf`.** `rules.pdf` shortened them:
   - The affordable HL list has 36 names, not 18.
   - The affordable LAP list exists (decision 5 in the prompt is answered: it is in *9paisa_Affordable_Lenders*).
   - The CIBIL Call master has 21 lenders, and `rules.pdf` drops Mahindra Home Finance (700+ or case-to-case).
   - The prime shortlist has lists for every loan type, not only Home Loan.

   Recommended: seed from the source files, not from the PDF summary.
4. **"Property type NOT AVAILABLE, do not show the lender" means something else in the source.** In
   *9Paisa_Simple_Lender_List*, "Not available" means "no property policy in the extracted source". It is not a
   lender refusing a property.
   - Hiding those lenders would hide 154 of the 189 rows.
   - Recommended: show them as **Property eligibility confirmation required**. This also matches the PDF's own
     safeguard 3.
5. **The name matcher merges four pairs of different companies.** This needs fixing before any list is seeded:
   - Muthoot Housing Finance with Muthoot Finance.
   - MAS Rural Housing Finance with MAS Financial Services.
   - Bajaj Housing Finance with Bajaj Finserv.
   - Aditya Birla Housing Finance with Aditya Birla Capital.

   See section 3.
6. **Bug: a CIBIL of `-1` or `0` (new to credit) fails every lender with a minimum score today.** It is read as a
   score of 0 (`rules.py` lines 504–514). The source says NTC must be assessed separately and never read as a low
   score.

---

## 2. Field map: the rule conditions against today's intake

The status column uses:
- **Asked**: the intake already asks it.
- **Partly**: the intake asks something close but coarser.
- **Missing**: not asked anywhere today.

| Condition in the rules | Case key today | Status | Note |
|---|---|---|---|
| CIBIL score | `cibil` | Asked | Every loan type. "Not Checked" is UNKNOWN. **-1 / 0 is read as a score (bug, section 7)** |
| Active overdue (loan **or card**) | `overdue` (Yes / No / Do not know) | Partly | One question: "any current overdue or DPD in any loan or credit card". Covers active overdue and card overdue together, with no amount. Enough for rule 4 (any yes fires it) |
| Credit card overdue > 0 | `overdue` | Partly | As above. A separate question is not needed for the rules (same action) |
| Historical DPD | `overdue_6m`, `max_dpd_6m` | Partly | Only the last 6 months. DPD older than that is **not asked** |
| Max DPD, date of last DPD | `max_dpd_6m` / none | Partly / Missing | The last DPD date is not asked |
| Settlement | `settled` (Yes / No / Do not know) | Asked | One question: "settled **or written off**" |
| Written off | `settled` | Partly | Asked together with settlement. Rules 1, 2 and 4 treat both the same, so no split is needed |
| EMI bounce | `bounces_6m` (some loan types), `overdue_6m` (PL counts bounces in it) | Partly | Not asked separately for Personal Loan |
| Adverse bureau remarks | none | Missing | Only knowable from a CIBIL report |
| 6- and 12-month repayment track | `overdue_6m` / none | Partly / Missing | 12 months is not asked |
| PL: app loan BT | `bt_app_loan` (+ `bt_app_amount`) | Asked | Asked when the customer has app loans |
| PL: credit card BT | `bt_credit_card` (+ `bt_card_amount`) | Asked | Asked when the customer has cards |
| PL: OD format | none | Missing | |
| PL: "CIBIL issue" | derived | n/a | Can be worked out from `cibil`, `overdue`, `settled` and `overdue_6m` (no new question) |
| HL: overdraft | `hl_purpose` has New Purchase / Resale / BT / Self Construction | Missing | HL OD is a way to take any of these, not a fifth purpose. Better asked as its own question |
| Applicant age | `age` | Asked | Every loan type |
| Co-applicant age | `coapp_age` | Asked | Home Loan (and the categories that ask co-applicants); not Personal Loan |
| Property type (building) | `prop_type` | Asked | HL: Flat / Independent House / Row House / Other. LAP: Flat, House, Shop, Office, Mixed-use, Factory, Warehouse, Open plot, Special-use. **No "Industrial shed"** |
| Property legal category | `legal_cat` | Asked | HL `LEGAL`: NA, NA-TP, Municipal, Gram Panchayat, Gaothan, Gunthewari, R-Zone, Sheti Na Vikas, City Survey, 8A, Patra, Common Agreement, MHADA. LAP `LAP_LEGAL`: NA, GP, Gaothan, Gunthewari, Industrial, R-Zone. **LAP has no NA-TP or Sheti Na Vikas** |
| "Income profile non-prime", "needs flexible credit" | none | Missing | Not defined in any source file |
| Number of recent enquiries, NOC / clearance proof, reason for adverse history | `enquiries_6m` / none | Partly / Missing | Listed in the CIBIL Call master as assessment inputs, not as rule conditions |

**Mapping the PDF's property types.**
- The building types go to `prop_type`: Flat, House, Shop, Factory, Warehouse and Industrial Shed.
- The legal categories go to `legal_cat`: Gram Panchayat, Gunthewari, Gaothan, NA Plot (NA-TP), R-Zone and Sheti Na
  Vikas.

The rules engine today folds `prop_type` into five broad groups (Residential, Commercial, Industrial, Plot,
Agricultural). It checks `legal_cat` only against a program's `legal_allowed`. Rule 11 needs the exact types, so it
reads both keys as they are.

---

## 3. Lender map

Every lender in the seven files was put through `canonical_lender`.

**Merged wrongly.** Each pair below is two different companies, but the matcher gives them one name:

| Name in the source | Becomes | Problem |
|---|---|---|
| Muthoot Housing Finance | Muthoot Finance | The housing finance company is merged with the gold-loan company |
| MAS Rural Housing Finance | MAS Financial Services | Subsidiary merged with parent; the source lists both, with different products |
| Bajaj Housing Finance | Bajaj Finserv | The prime HL list names Bajaj Housing Finance; Bajaj Finance / Finserv is the PL and LAP lender |
| Aditya Birla Housing Finance | Aditya Birla Capital | Acceptable if the RM lists file them together; confirm |
| Godrej Housing Finance | Godrej Capital | As above |

**Not known to the matcher** (kept as written, so they still show; they just are not merged with other spellings):
- Kissht Finance
- Ramkrishna Pure Finance
- Anand Rathi Global Finance
- SRG Housing Finance
- Tata Housing Finance

The source files also write two known lenders with a note in brackets, which the matcher does not strip:
- "Truhome Finance (Shriram)" is not matched to TruHome Finance.
- "Ramkrishna Pure Finance (RKPF)" is not matched to Ramkrishna Pure Finance.

Seeding should store the plain name. The other spellings are fine:
- Mahindra Home Finance → Mahindra Rural Housing Finance (the same company).
- Tata Capital Housing Finance → Tata Capital (merged into Tata Capital).

**Programs, not separate lenders.** Axis Bank ASHA, Kotak Bharat Mortgages, IndusInd Affordable, YES Bank Micro LAP,
IDFC FIRST Suvidha, Godrej BLAP and Bajaj Affordable LAP are a lender's affordable program. Recommended: keep the
program name as a label on the lender ("Axis Bank – ASHA") so it is neither lost nor counted as a new lender.

**Mapped correctly** (the spellings in the files resolve to one name):
- Kotak Bank → Kotak Mahindra Bank
- IDFC Bank → IDFC First Bank
- Chola, Cholamandalam → Cholamandalam (Chola)
- SMFG → SMFG India Credit
- Utkarsh Finance → Utkarsh Small Finance Bank
- SBI → State Bank of India
- PNB → Punjab National Bank
- Fedfina → Fedbank Financial Services

**What is loaded for these lenders today (locally):**

| Data | Lenders |
|---|---|
| Lender programs (`policies.load_programs`) | 7 programs: ICICI Bank HL ×2, Equitas SFB HL, Jio Finance HL ×2, DBS LAP ×2. All have a minimum CIBIL, 2 have age rules, none has property or legal rules |
| Property types per lender (*9Paisa_Simple_Lender_List*) | 189 rows. Only **35** have any property policy (HL 16, LAP 30, WC 4); the other 154 say "Not available". Every row says "all listed acceptance claims require lender confirmation", and most come from posters and banker messages |
| Company and PIN lists | None for these rules (Stages 3–4 of the Tools) |

---

## 4. What the source files say that `rules.pdf` leaves out or changes

| Topic | `rules.pdf` | Source file | Recommended |
|---|---|---|---|
| Rule 1 scope | Shows the nine lenders; the sample is a Home Loan | *make rule.docx*: "DPD no and CIBIL 750+: these options", with **no loan type** | Apply to every loan type, each lender subject to "offers this product" (Verification required where unknown) |
| Prime lists | HL only | *Code_Verified_Prime_Lenders* has a prime list per loan type: HL, LAP, PL, business, professional, LRD, car, education and more | Seed one prime set per loan type |
| Affordable HL | 18 names | 36 names (adds IndusInd Affordable, Suryoday, ESAF, Shubham, Capri, Motilal Oswal, Easy Home, Mahindra Rural, ICICI HFC, Repco, Niwas, Home First, Hinduja, Umeed, Wonder, Creditworld, Sammaan, JM Financial) | Seed the full list |
| Affordable LAP | "Ask for it" | Present: 35 names (Axis ASHA, Kotak Bharat, Equitas, AU, Jana, Ujjivan, Utkarsh, Suryoday, ESAF, YES Micro LAP, IDFC FIRST Suvidha, Piramal, Chola, Godrej BLAP, Bajaj Affordable LAP, Hero Fincorp, Protium, Credit Saison, Arka, MAS Financial, Ratnaafin, Kogta and others) | Seed it; also the other 20 affordable loan-type lists in the file |
| CIBIL Call lenders | 9 with floors, 11 "for discussion" | 21: Category A (9 documented or user-confirmed), B (9 for discussion), C (3 score-based, including **Mahindra Home Finance 700+ or case-to-case**) | Seed all 21 with their category and note |
| CIBIL Call notes per lender | Floors only | Each lender has a note: "Truhome: old write-off cases under LAP"; "HDB: historical issues with the latest 12 months clear"; "NIDO: overdue and settled / write-off cases subject to justification" | Show the note in "Why this lender matched" |
| CIBIL KPI weightage | Not mentioned | 30 / 20 / 15 / 15 / 10 / 5 / 5 %, called "illustrative, unvalidated" by the file itself | Do not build it (decision 12) |
| Incorrect bureau reporting | Not mentioned | "suggest a correction request and supporting documents" | Add as a CIBIL Call note when the partner marks the report as wrong (later) |
| HL OD | Conditions as in the PDF | Also the loan amounts: BoB ₹30 lakh+, PNB ₹10 lakh+, HSBC up to ₹45 crore | Keep these as the lender's condition text; do not turn them into hard checks until confirmed |

---

## 5. Conflicts and overlaps, with a recommendation each

1. **Rule 1 against rule 12 (clean HL, 750+):** different lists. Rule 1's nine are the user's own wish
   (*make rule.docx*); rule 12's are the code-verified prime list. **Recommended:** show the union, with each
   lender labelled by the rule that brought it in.
2. **Rule 1 has "EMI bounce = NO", rule 2 does not.** **Recommended:** keep both as written. A bounce fires rule 4
   (CIBIL Call) anyway, so the case is never left unrouted.
3. **"Do not reject on score alone" (rule 4) against the engine's `min_cibil` hard check.** **Recommended:** the
   customer is never dropped from screening. Each lender's own documented floor still applies to that lender, as
   the source asks ("match the actual score against lender-specific minimum criteria").
4. **Rule 13 (every CIBIL < 750 is affordable) against rule 2 (700–749 is standard matching).** **Recommended:**
   run both for 700–749, and label the affordable ones "Affordable search".
5. **Utkarsh 650+ in rule 8 (PL) and in rule 4 (HL / LAP).** These do not conflict: it is the same floor stated for
   two products. Seed it per product.
6. **The CIBIL Call master is for HL and LAP.** **Recommended:** rules 3 and 4 open the CIBIL Call module for every
   loan type (the checks and the band). The HL/LAP lender list shows only for HL and LAP. Personal Loan uses
   rule 8's lenders.
7. **"Property NOT AVAILABLE, do not show"** (section 1, point 4). **Recommended:** Property eligibility
   confirmation required.
8. **Rule 10 says 21–65 for everyone.** **Recommended:** keep it as a warning only, never a fail. Each lender's own
   `age_min` / `age_max` / `age_max_at_maturity`, where loaded, decides for that lender (as today).

---

## 6. What exists today for each rule (so nothing is built twice)

| Rule | Already in the app | Missing |
|---|---|---|
| 1, 2, 12, 13 (CIBIL routing, prime, affordable) | Per-lender `min_cibil` and deviation floor checks; the Bank Fit Score universe, which gathers lenders from programs, RM lists, approved facts and the KB, each with a "found in" label | Lender sets per rule and the routing itself. Add "screening rule" as one more "found in" source in `bank_case.universe`, not a second universe |
| 3, 4 (CIBIL Call) | Checks for `overdue`, `settled`, `overdue_6m`, `max_dpd_6m` and bounces against each lender's flags (`no_overdue`, `no_settled`, `no_bounces`, `overdue_*`); checklist checkpoint 6 | The module (band, issue summary, CIBIL Call lender list with notes) |
| 5, 6, 7 (PL BT / OD) | The BT questions | The lender sets; the OD question |
| 8 (PL CIBIL issue) | — | The lender set with per-lender floors |
| 9 (HL OD) | — | The question and the bank / product / condition table |
| 10 (age) | Per-lender age and age-at-maturity checks; `age_at_maturity` | A general 21–65 warning, and the longest tenure the age allows |
| 11 (property) | Broad property-group and legal-category checks per program (`property_types_*`, `legal_allowed`, `legal_case_to_case`) | Exact property types per lender **per product**, loaded from *Simple_Lender_List* as screening data |
| Safeguards: UNKNOWN, no invented numbers, deviation label | PASS / FAIL / UNKNOWN / DEV in `rules.py`; `unknown_answer` | Three-valued rule conditions; the union; the run log; "Why this lender matched" |

---

## 7. Bugs found (not fixed: Stage 0 changes no code)

1. **NTC read as a low score.** `rules.evaluate` reads `cibil` "-1" or "0" as the number 0 and fails every lender
   with a minimum score. It should be UNKNOWN with "New to credit: separate NTC assessment".
2. **Name merges** (section 3): Muthoot Housing / Muthoot Finance, MAS Rural Housing / MAS Financial, Bajaj Housing
   Finance / Bajaj Finserv.
3. **Missing options.** LAP's legal list has no NA-TP or Sheti Na Vikas, although the property-wise lender list uses
   both for LAP; and no property list has "Industrial shed".

---

## 8. Where it shows, and storage

**Where it shows**
- **New Chat result:** a "Screening options" block above or beside the current lender list, and a CIBIL Call panel
  when the module fires.
- **Checklist panel:** checkpoint 6 gets the CIBIL band.
- **PDF report:** the same blocks.
- **Mobile:** the same cards as the Tools' result tables.

**Storage.** The PDF proposes 13 tables. Most of them already exist:

| PDF table | Already exists as |
|---|---|
| loan_products, lenders, lender_products | Loan types in `categories.py`; lender names via `canonical_lender`; programs and facts |
| lender_eligibility_rules, cibil_rules, loan_amount_rules, ltv_rules | `Program` fields and approved policy facts |
| location_eligibility | PIN lists (Tools Stage 4) and `pins_*` / `locations_*` |
| lender_contacts | The banker / RM directory |
| property_eligibility | Partly (`property_types_*`, `legal_*`). The exact per-product types are new screening data |

What is truly new:
- **`sr_rules` + `sr_rule_versions`:** the rules, their conditions and actions, versioned (draft → active →
  archived) like the lender lists.
- **`sr_lender_sets` + `sr_lender_set_rows`:** the named lists. Each row holds the lender, an optional program
  label, a floor or condition, a note, the category (A / B / C, discussion only), a source and a verification
  status.
- **`sr_property`:** lender × product × property type, from *Simple_Lender_List*, with a status of
  SCREENING_LIST.
- **`sr_runs`:** every evaluation, holding the rules fired and the lenders with their reasons. No personal data.

---

## 9. Decisions for you

Each has a recommended answer. Decisions 5, 7 and 8 in the prompt are answered by the source files, so the list
below is renumbered.

1. **Rule 1 against rule 12, for a clean Home Loan:** the union or one list? **Recommended: the union, each lender
   labelled by its rule.**
2. **Rule 1 for every loan type?** *make rule.docx* gives no loan type. **Recommended: yes**, each lender marked
   Verification required where it is not known to offer the product.
3. **New intake questions.** Every question is mandatory, so each needs your OK. **Recommended: add only these
   three now:**
   - Personal Loan: "Does the customer want it as an overdraft (OD / flexi)?"
   - Home Loan: "Does the customer want the home loan as an overdraft (OD / MaxGain-type)?"
   - Every loan with a credit step: "Any DPD older than 6 months?" (Yes / No / Do not know)

   Leave adverse remarks, the last DPD date and the 12-month track for when a CIBIL report is attached (Tools >
   CIBIL Check). Keep "settled or written off" as one question, since the rules treat both the same.
4. **"Non-prime income profile" and "needs flexible credit"** (rule 13) are defined nowhere. **Recommended: drop
   them for now**, so rule 13 fires on CIBIL < 750 only.
5. **CIBIL 700–749:** standard matching only, or the affordable search too? **Recommended: both**, with the
   affordable ones labelled "Affordable search".
6. **Seed from the source files, not the PDF summary?** That means the full affordable lists (HL 36, LAP 35 and the
   other loan types), all 21 CIBIL Call lenders including Mahindra Home Finance, and the prime list per loan type.
   **Recommended: yes.**
7. **Property "Not available":** hide the lender (the PDF) or show "Property eligibility confirmation required"
   (the source's meaning)? **Recommended: show it with the confirmation label.**
8. **Load the 35 lenders' property types from *Simple_Lender_List*?** They would be screening data (never a
   confirmed match, since the file says every claim needs lender confirmation), shown as "Property type listed for
   this lender: confirm". **Recommended: yes, as drafts for an admin to approve.**
9. **Fix the name merges** (Muthoot Housing, MAS Rural Housing, Bajaj Housing Finance) so they become separate
   lenders? This also changes how the RM lists group those names. **Recommended: yes**, with a check of the RM list
   matches before and after.
10. **Fix the NTC bug for everyone now, or only under the new switch?** **Recommended: for everyone.** Today a "-1"
    score wrongly fails lenders.
11. **Who sees screening** when it is on: partners only? **Recommended: partners only** (customers see no lender
    lists today).
12. **The CIBIL KPI weightage** (30 / 20 / 15 ...): the file itself calls it unvalidated. **Recommended: do not
    build it.**
13. **Look at the server's approved lender facts** (read only), to see how many lenders really have policies there?
    The local copy has 7 programs; production may have more. **Recommended: yes, read only, with your OK.**

---

## 10. Decisions taken (2026-12-08)

The user said "go with the recommendations", so every recommendation in section 9 is decided as written:

1. Show the union for a clean Home Loan.
2. Rule 1 applies to every loan type.
3. Add three questions: PL OD, HL OD, and DPD older than 6 months.
4. Rule 13 fires on CIBIL < 750 only.
5. Run both standard matching and the affordable search for 700–749.
6. Seed from the source files.
7. Show "Property eligibility confirmation required" instead of hiding the lender.
8. Load the property-wise lender list as drafts.
9. Fix the name merges.
10. Fix the NTC bug for everyone.
11. Partners only.
12. No KPI weightage.
13. Read-only look at the server.

**Decision 13, the server (read only, 2026-12-08):**
- 39 lender programs from 26 lenders: Personal Loan 20, Business Loan 10, Home Loan 6, Professional Loan 3.
- All 39 have a minimum CIBIL and 26 have age rules. None has property or legal-category rules.
- Approved facts name 58 lenders for Home Loan, 54 for LAP and 24 for Personal Loan.

So the server can check more than the local copy. Property is still unconfirmable everywhere, which makes decisions 7
and 8 matter.
