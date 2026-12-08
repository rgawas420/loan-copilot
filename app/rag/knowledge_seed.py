"""The 9paisa Knowledge Series starter lessons (PARTNER_TOOLS_PROMPT.md Stage 2, TOOLS_AUDIT.md decision 9).

Written for partners and borrowers, loans only. They are loaded once as DRAFTS (app/services/knowledge.py): nobody
outside the admins sees one until an admin reads, edits and approves it. Figures are general market practice or a
named RBI rule, never a lender's own rule; lessons point to the calculators (tools) where one helps.

Each lesson: slug, topic, level (Basic / Advanced), tools (calculator ids), title, summary, body (Markdown)."""

TOPICS = ("Credit score", "Loan basics", "Loan types", "Documents and process")

LESSONS = [
    dict(slug="cibil-score", topic="Credit score", level="Basic", tools=[],
         title="What a CIBIL score is",
         summary="The three-digit number lenders check first, and what it says about a borrower.",
         body="""A **CIBIL score** is a number from **300 to 900** that sums up a person's repayment history. TransUnion CIBIL works it out from the loans and credit cards reported to it by banks and NBFCs. Experian, Equifax and CRIF High Mark run similar bureaus with their own scores.

**How lenders read it**
- **750 and above:** usually treated as good; the best rates and the widest choice of lenders.
- **700 to 749:** acceptable to many lenders, sometimes at a higher rate or with closer checks.
- **Below 700:** fewer lenders; the reason (a late payment, a settlement) matters more than the number.
- **-1 or NH (no history):** the person has no credit record yet. This is not a bad score, but some lenders need other proof of repayment ability.

**What the report shows besides the score**
- Every loan and card: the lender, the amount, the balance and the payment history month by month.
- **DPD (days past due):** how late each payment was.
- Accounts **written off** or **settled**: a serious negative even after they are closed.
- **Enquiries:** each time a lender pulled the report for a new application.

**Tip for partners:** look at the full report, not only the score. A 760 with a recent settlement can be harder to place than a 710 with a clean record.""",
         ),
    dict(slug="improve-cibil", topic="Credit score", level="Basic", tools=[],
         title="What moves a credit score up or down",
         summary="The habits that build a score, the mistakes that hurt it, and how long it takes to recover.",
         body="""**What helps**
- **Paying every EMI and card bill on time.** Repayment history matters most.
- **Low card use:** keeping the outstanding below about **30% of the card limit** is a common guideline.
- **A long, steady record:** older accounts in good standing help; closing your oldest card can shorten your history.
- **A mix of credit:** a secured loan (home, car) alongside cards shows you can handle different kinds of debt.

**What hurts**
- **Late payments,** even by a few days. 30, 60 and 90 days late are each worse.
- **Settling a loan** for less than the full amount. The account shows "settled" for years.
- **Many applications at once:** each one adds an enquiry, and many enquiries in a few months look like a credit hunger.
- **High card use** month after month.
- **Being a guarantor or co-borrower** on a loan that goes overdue: it shows on your report too.

**Recovering**
There is no quick fix. Pay on time from now on, bring card use down, and avoid new applications for a few months. Errors on the report (a loan that is not yours, a closed loan still shown open) can be disputed with the bureau.

**Be careful of** anyone who promises to "clean" a credit report for a fee.""",
         ),
    dict(slug="foir", topic="Loan basics", level="Basic", tools=["foir"],
         title="FOIR: how much of the income can go to EMIs",
         summary="The ratio behind most salaried eligibility, worked out step by step.",
         body="""**FOIR (Fixed Obligations to Income Ratio)** is the share of monthly income that already goes to EMIs and other fixed payments, including the new loan.

**Formula**
FOIR = (existing EMIs + new EMI) ÷ monthly income

**Example**
- Net monthly salary: ₹1,00,000
- Existing car loan EMI: ₹15,000
- New personal loan EMI: ₹30,000
- FOIR = (15,000 + 30,000) ÷ 1,00,000 = **45%**

**Limits**
Lenders set their own FOIR limit, commonly **40% to 70%**, higher for larger incomes. Some count credit card dues (often a small percentage of the outstanding) as an obligation. Some work on **net** (take-home) income, others on **gross**.

**Turning FOIR into a loan amount**
1. Income × FOIR limit = most total EMI allowed.
2. Take away existing EMIs = room for the new EMI.
3. That EMI, at the rate and tenure, gives the loan amount.

**To improve eligibility:** close or reduce small loans first, add an earning co-applicant, or choose a longer tenure so the EMI is lower.""",
         ),
    dict(slug="ltv", topic="Loan basics", level="Basic", tools=["ltv"],
         title="LTV: loan to value",
         summary="How much a lender will lend against a property, and why the customer must bring the rest.",
         body="""**LTV (Loan to Value)** is the loan as a percentage of the property's value.

**Formula**
LTV = loan amount ÷ property value

**Which value?** Lenders use the valuer's **market value**, the **agreement value**, or the **lower of the two**. Stamp duty and registration are usually not part of the value (for low-value homes RBI lets lenders include them).

**RBI ceilings for home loans** (lenders may set lower caps):
- Loan up to ₹30 lakh: up to **90%**
- Above ₹30 lakh up to ₹75 lakh: up to **80%**
- Above ₹75 lakh: up to **75%**

**Example**
Flat agreement value ₹60 lakh, loan ₹48 lakh: LTV = 80%. The customer pays the other ₹12 lakh (the **margin money** or own contribution) plus stamp duty and registration.

**Loan against property (LAP)** and commercial property usually get a lower LTV, often 50% to 70%, depending on the property type and the lender.

**Partner tip:** confirm early that the customer can pay the margin money and the registration costs. A shortfall here stalls many cases after sanction.""",
         ),
    dict(slug="emi-tenure", topic="Loan basics", level="Basic", tools=["emi"],
         title="EMI and tenure: the trade-off",
         summary="Why a longer tenure lowers the EMI but raises the total interest.",
         body="""An **EMI (Equated Monthly Instalment)** is the fixed monthly payment that repays a loan with interest over its tenure. In the early years most of each EMI is interest; towards the end most of it is principal.

**Formula**
EMI = P × r × (1 + r)^n ÷ ((1 + r)^n − 1), where P is the loan, r the monthly rate (annual rate ÷ 12 ÷ 100) and n the number of months.

**Example: ₹25 lakh at 9.5%**
| Tenure | EMI | Total interest |
|---|---:|---:|
| 10 years | ₹32,349 | ₹13.8 lakh |
| 20 years | ₹23,303 | ₹30.9 lakh |

The 20-year loan has a ₹9,000 smaller EMI but more than twice the interest.

**Choosing a tenure**
- A **longer tenure** helps eligibility (a smaller EMI fits the FOIR) and leaves room in the monthly budget.
- A **shorter tenure** saves interest. Part-prepayments later can shorten a long loan.
- Lenders cap the tenure by product and by **age at maturity** (often 60 for salaried, 65 to 70 for self-employed).

Use the EMI Calculator to compare tenures and see the full repayment schedule.""",
         ),
    dict(slug="fixed-floating", topic="Loan basics", level="Basic", tools=["emi"],
         title="Fixed and floating interest rates",
         summary="How each rate type behaves when market rates change, and what to ask the lender.",
         body="""**Floating rate**
The rate is linked to a benchmark: for banks, usually an **external benchmark such as the RBI repo rate (EBLR)**; for NBFCs and HFCs, their own reference rate. When the benchmark changes, the loan rate changes at the next reset.
- Most home loans in India are floating.
- When rates rise, the lender usually extends the tenure first; the borrower can ask to raise the EMI instead.

**Fixed rate**
The rate stays the same for the period stated in the agreement. Some "fixed" loans are fixed only for the first few years and then become floating. Fixed rates are usually higher than floating rates at the start.

**What to check in the sanction letter and Key Fact Statement**
- The benchmark and the **spread** (margin) over it.
- How often the rate resets.
- Whether the borrower can switch between fixed and floating, and at what charge.
- Prepayment and foreclosure charges: **RBI does not allow** these on floating-rate loans taken by individuals for non-business purposes.

**Partner tip:** when comparing offers, compare the **spread over the same benchmark** and the fees, not only today's headline rate.""",
         ),
    dict(slug="bt-topup", topic="Loan types", level="Advanced", tools=["emi"],
         title="Balance transfer and top-up",
         summary="When moving a loan to another lender saves money, and how a top-up works.",
         body="""A **balance transfer (BT)** moves an existing loan to a new lender at a lower rate. The new lender pays off the old loan; the borrower then pays EMIs to the new lender.

**When a BT makes sense**
- A clear rate gap (often 0.5% or more) with a **long tenure still left**: most of the saving comes from the remaining interest.
- A clean repayment record on the current loan, usually 6 to 12 EMIs or more.

**Costs to weigh**
- Processing fee, legal and valuation charges, stamp duty on the new mortgage.
- Foreclosure charge at the old lender (not allowed by RBI on floating-rate loans to individuals for non-business purposes).
- Work out the **break-even**: the months of savings needed to cover these costs.

**Top-up**
A **top-up** is an extra loan on the same property, given with the BT or later by the existing lender. It is limited by:
- the **LTV** on the current property value (existing loan + top-up), and
- the borrower's **FOIR** with the new, larger EMI.

**Documents** usually needed: the current loan's sanction letter, a statement of the last 12 months, a list of documents held by the old lender (LOD), and the foreclosure letter.""",
         ),
    dict(slug="home-loan-stages", topic="Documents and process", level="Basic", tools=["emi", "ltv"],
         title="A home loan from application to disbursement",
         summary="The stages a home loan passes through, and what can hold up each one.",
         body="""1. **Lead and eligibility check:** income, existing EMIs, credit score, property details. A quick FOIR and LTV check avoids surprises.
2. **Application and login:** application form, KYC, income documents and the login fee where charged.
3. **Credit appraisal:** the lender checks the bureau report, verifies income and employment, and may visit the office or home.
4. **Sanction:** the lender issues a **sanction letter** with the amount, rate, tenure and conditions. This is approval in principle, not payment.
5. **Technical and legal check:** a valuer values the property; a lawyer checks the title chain and approvals.
6. **Agreement and documents:** the borrower signs the loan agreement; original property papers are deposited (mortgage).
7. **Disbursement:** the lender pays the seller or builder. For an under-construction flat, payment is made in stages as construction progresses.

**Common delays**
- Missing or unclear title documents, or approvals not in place.
- The valuation coming in lower than the agreement value (LTV falls short).
- A sanction condition not met (a loan to close first, a document still pending).

**Partner tip:** collect the property papers early and send them for legal review alongside the credit appraisal.""",
         ),
    dict(slug="lap", topic="Loan types", level="Basic", tools=["ltv", "emi"],
         title="Loan against property (LAP)",
         summary="Borrowing against a home or commercial property already owned.",
         body="""A **loan against property (LAP)** is a secured loan against a residential or commercial property the borrower already owns. The money can be used for business, education, a wedding or to consolidate other loans (not for speculation).

**Key points**
- **LTV** is lower than a home loan: commonly **50% to 70%** of the market value, lower for commercial or special properties.
- **Tenure** up to about 15 years with many lenders.
- **Rates** are higher than a home loan but much lower than unsecured loans.
- **Eligibility** depends on income (FOIR for salaried, cash flow for self-employed) and on the property's legal and technical clearance.

**Properties that are hard to fund**
- Unapproved or unauthorised construction, agricultural land, properties without a clear title chain.
- Self-occupied properties of some trusts or societies with transfer restrictions.

**Documents**
KYC, income proof (salary slips or ITRs and financials), bank statements, and the property chain documents with approved plans and tax receipts.

**Partner tip:** a LAP is often the better option for a self-employed customer who needs a large amount at a lower rate than an unsecured business loan.""",
         ),
    dict(slug="personal-loan", topic="Loan types", level="Basic", tools=["foir", "emi"],
         title="Personal loan basics",
         summary="What lenders look at for an unsecured personal loan.",
         body="""A **personal loan** is unsecured: there is no collateral, so the lender relies on income and credit history.

**What lenders check**
- **Credit score and report:** often 700 to 750 or more, and no recent overdue or settlement.
- **Employer:** many lenders grade companies into **categories** (for example CAT A, B, C). The category decides the minimum salary, the rate and the amount.
- **Net salary and FOIR:** the salary credited to the bank account, and the share already going to EMIs.
- **Job stability:** commonly at least 1 to 2 years of total experience and some months with the current employer.
- **City or PIN code:** lenders lend only in the locations they serve.

**Typical terms**
- Tenure usually **1 to 5 years**.
- Amount often a multiple of monthly salary, limited by FOIR.
- Rate depends on the employer category, the score and the lender's own pricing.

**Watch out for**
- Many personal loan enquiries in a short time: lenders read this as stress.
- Loans from lending apps: some lenders do not take these over or count them strictly.

**Partner tip:** check the customer's employer category and the lender's serviceable PIN codes before logging in a file.""",
         ),
    dict(slug="business-loan", topic="Loan types", level="Basic", tools=["dscr", "emi"],
         title="Business loan basics",
         summary="Unsecured and secured business loans, and how lenders judge repayment capacity.",
         body="""Business loans fund working capital, expansion or equipment for a proprietor, partnership or company.

**How lenders assess a business**
- **Vintage:** how long the business has run, commonly 2 to 3 years or more.
- **ITRs and financials:** turnover, profit after tax, depreciation and existing loans.
- **Bank statements:** credits, average balance, bounces and how cash moves through the account.
- **GST returns:** turnover reported to GST should support what the financials show.
- **Credit reports:** of the business and of the promoters.

**DSCR**
Lenders want the business's cash flow to cover its loan repayments with room to spare. **DSCR = (PAT + depreciation + interest) ÷ (principal + interest due in the year)**. Many lenders look for **1.25 or more**.

**Types**
- **Unsecured business loan:** quicker, higher rate, shorter tenure.
- **Secured term loan or LAP:** lower rate, larger amount, needs property.
- **Working capital (CC/OD):** a limit drawn and repaid as needed.
- **Machinery loan:** the machine itself is the security.

**Partner tip:** look for gaps between GST turnover, bank credits and ITR figures early; lenders will ask about them.""",
         ),
    dict(slug="car-loan", topic="Loan types", level="Basic", tools=["emi", "foir"],
         title="Car loan basics",
         summary="New and used car loans: LTV, tenure and what lenders check.",
         body="""A **car loan** is secured by the vehicle itself, which is **hypothecated** to the lender until the loan is closed. The registration certificate shows the lender's lien.

**New car**
- Funding is usually a percentage of the **on-road** or **ex-showroom** price, depending on the lender; some fund up to 100% of ex-showroom for strong profiles.
- Tenure commonly up to **7 years**.

**Used car**
- Funding is a percentage of the **valuation**, lower than for a new car.
- Lenders limit the car's age at the end of the loan.
- The vehicle needs a valuation report and a clean ownership and insurance history.

**What lenders check**
- Income and FOIR, or business cash flow for self-employed.
- Credit score and report.
- For commercial use (taxi, goods vehicle), the permit and the expected earnings.

**Costs besides the EMI**
Processing fee, insurance (often required to be comprehensive), and RTO charges for the lien entry.

**Partner tip:** check whether the quote the customer has is on-road or ex-showroom; it changes the loan amount and the margin the customer must pay.""",
         ),
    dict(slug="gold-loan", topic="Loan types", level="Basic", tools=["emi"],
         title="Gold loan basics",
         summary="Quick secured loans against gold jewellery: how the amount and repayment work.",
         body="""A **gold loan** is a secured loan against gold jewellery or coins pledged with a bank or NBFC.

**How the amount is worked out**
- The lender values the gold by its **purity and weight**, at its own gold rate.
- **RBI caps the LTV** on gold loans; the cap depends on the loan size. Stones and other metal in jewellery are not counted.

**Repayment options**
- **Regular EMI** of principal and interest.
- **Interest monthly, principal at the end** (bullet).
- **Bullet repayment** of principal and interest together at the end, usually for short tenures.

**Points to know**
- Approval is fast because the gold secures the loan; the credit score matters less but is still checked.
- If the loan is not repaid, the lender can **auction the gold** after notice.
- Gold prices change: a fall can lead the lender to ask for more gold or a part-payment.

**Partner tip:** compare the rate, the per-gram amount offered and the charges. Remind the customer to keep the pledge receipt safe and to check the gold's weight when it is returned.""",
         ),
    dict(slug="msme-cgtmse", topic="Loan types", level="Advanced", tools=["dscr"],
         title="MSME loans and the CGTMSE guarantee",
         summary="How Udyam registration and the CGTMSE scheme help small businesses borrow without collateral.",
         body="""**MSME** means micro, small and medium enterprises. A business proves its MSME status with an **Udyam registration**, which classifies it as micro, small or medium by investment and turnover.

**Why it matters for loans**
- Banks have **priority sector** targets for MSME lending, so many offer special schemes.
- Some schemes need Udyam registration before the loan.

**CGTMSE**
The **Credit Guarantee Fund Trust for Micro and Small Enterprises** guarantees part of a loan to a micro or small enterprise. Because of the guarantee, the lender can lend **without collateral or a third-party guarantee**, up to the ceiling the scheme sets.
- The lender pays a **guarantee fee**, which is often passed on to the borrower.
- The guarantee covers a share of the loss if the loan defaults; the borrower still owes the full amount.
- Both term loans and working capital can be covered.

**What the lender still checks**
The business's cash flow (DSCR), financials, bank statements, GST returns and the promoters' credit reports. CGTMSE replaces collateral, not repayment capacity.

**Partner tip:** ask early whether the customer has Udyam registration and whether the lender offers CGTMSE cover for the amount needed.""",
         ),
    dict(slug="documents", topic="Documents and process", level="Basic", tools=[],
         title="Documents lenders usually ask for",
         summary="The common checklist for salaried and self-employed borrowers.",
         body="""Every lender has its own list; this is the usual core.

**Everyone**
- **KYC:** PAN, and address and identity proof (Aadhaar, passport, voter ID or driving licence).
- **Photographs** and the signed application form.
- **Bank statements:** usually the last 6 to 12 months of the main account.

**Salaried**
- Salary slips for the last 3 to 6 months.
- **Form 16** or ITRs for the last 1 to 2 years.
- Employment proof (offer letter, appointment letter or employee ID), especially for a recent job change.

**Self-employed**
- **ITRs** with computation of income for the last 2 to 3 years.
- **Audited financials** (balance sheet and profit and loss) where applicable.
- **GST returns** and registration.
- Business proof: Udyam registration, shop licence, partnership deed or company documents.

**For secured loans, the property or asset papers**
- Home loan or LAP: sale agreement, title chain, approved plan, tax receipts, society NOC.
- Car loan: the quotation (new) or RC, insurance and valuation (used).

**Partner tip:** a complete, legible file logged in once moves faster than one sent in parts.""",
         ),
    dict(slug="salaried-vs-self-employed", topic="Loan basics", level="Advanced", tools=["foir", "dscr"],
         title="Salaried and self-employed: how income is assessed",
         summary="Why the same income can give different loan amounts depending on the profile.",
         body="""**Salaried**
- Income is the **net salary** credited to the bank (some lenders use gross).
- Lenders may count part of **variable pay or incentives**, often an average over recent months.
- Eligibility is mostly **FOIR** based.
- Stability matters: total experience and time with the current employer.

**Self-employed professional** (doctor, CA, architect)
- Income from **ITRs**, sometimes with gross receipts as a check.
- Some lenders have special programmes with simpler income checks for qualified professionals.

**Self-employed business**
- Income from **ITRs and financials**: profit after tax, plus depreciation and interest added back.
- Lenders may also use **banking** (average balance, credits) or **GST turnover** programmes, each with its own method.
- Eligibility uses **FOIR on assessed income** or **DSCR** on the business's cash flow.

**Why amounts differ**
The same ₹1 lakh a month can mean a larger loan for a salaried person with a stable job than for a business whose ITR shows lower profit after expenses. Self-employed borrowers often show lower taxable income than the cash their business generates; lenders go by the documents.

**Partner tip:** for self-employed customers, look at the last two years' ITRs together; a sharp fall in the latest year can cut eligibility.""",
         ),
    dict(slug="co-applicant", topic="Loan basics", level="Advanced", tools=["foir"],
         title="Co-applicants and guarantors",
         summary="How adding a person changes eligibility, and the responsibility they take on.",
         body="""**Co-applicant (co-borrower)**
- Signs the loan and is **equally responsible** for repaying it.
- Their income can be added to the main applicant's to improve eligibility.
- Their EMIs are added to the obligations, and their credit report is checked too.
- For a home loan, the property's co-owners are usually required to be co-applicants.

**Guarantor**
- Promises to repay **if the borrower does not**.
- Their income is usually **not** added to eligibility.
- Lenders ask for a guarantor when the profile or the security needs support.

**Effect on credit reports**
The loan appears on the co-applicant's report, and a guarantor's report can show the guarantee. If the EMIs are missed, **everyone's score suffers**.

**Tax note**
For home loans, each co-owner who is also a co-borrower may be able to claim tax benefits on their share, subject to tax rules; the customer should confirm with their tax adviser.

**Partner tip:** add a co-applicant with a clean report and steady income; a co-applicant with overdue loans can make a file worse, not better.""",
         ),
    dict(slug="rejection-reasons", topic="Documents and process", level="Basic", tools=["foir", "ltv"],
         title="Common reasons loans are rejected",
         summary="What usually goes wrong, so it can be checked before a file is logged in.",
         body="""**Credit**
- Low score, or recent **overdue (DPD)** on any loan or card.
- **Settled or written-off** accounts.
- Too many **recent enquiries**.

**Income**
- **FOIR too high** after the new EMI.
- Income on the documents lower than stated; cash salary not shown in the bank.
- Unstable employment or a business with too little vintage.

**Property or asset**
- Title not clear, or approvals missing.
- **Valuation below** the expected value, so the LTV is too high.
- A property type or location the lender does not fund.

**Profile and policy**
- Employer category, PIN code or business type outside the lender's policy.
- Age at the end of the tenure above the lender's limit.

**Documents and verification**
- Mismatches between the application, the documents and the verification visit.
- Incomplete or unclear documents.

**Partner tip:** run the FOIR and LTV checks and read the full credit report before logging in. Logging a weak file with many lenders adds enquiries and makes the next application harder.""",
         ),
    dict(slug="prepayment", topic="Loan basics", level="Basic", tools=["emi"],
         title="Prepayment and foreclosure",
         summary="Paying a loan off early: the choices, the charges and the savings.",
         body="""**Part-prepayment** pays an extra amount towards the principal. Afterwards the borrower usually chooses to:
- keep the **same EMI** and **shorten the tenure** (saves the most interest), or
- keep the **same tenure** and **lower the EMI**.

**Foreclosure** closes the loan completely by paying the full outstanding.

**Charges**
- **RBI does not allow** prepayment or foreclosure charges on **floating-rate loans taken by individuals** for non-business purposes.
- Fixed-rate loans and business loans may carry a charge; the **sanction letter and Key Fact Statement** state it.

**When prepaying helps most**
Early in the loan, when most of each EMI is interest. Prepaying in the last years saves much less.

**After closing a loan**
- Collect the **no dues certificate (NOC)** and all original documents.
- For a property loan, make sure the **charge on the property is removed** from the records.
- For a car loan, get the **hypothecation removed** from the RC.
- Check the credit report a month or two later: the loan should show as closed.

Use the EMI Calculator's part-prepayment option to see the new EMI or the months saved.""",
         ),
    dict(slug="sanction-letter", topic="Documents and process", level="Advanced", tools=["emi"],
         title="Sanction, disbursement and reading a sanction letter",
         summary="What a sanction letter commits to, and the terms to check before accepting it.",
         body="""**Sanction** is the lender's approval of the loan on stated terms. **Disbursement** is when the money is actually paid. A sanction is not a payment: conditions must be met first, and the sanction has a **validity period**.

**What to check in the sanction letter**
- **Amount, rate and tenure,** and whether the rate is fixed or floating (benchmark and spread).
- **EMI** and the first EMI date.
- **Fees:** processing fee, legal and valuation charges, documentation charges.
- **Insurance:** whether any is bundled, and whether it is optional.
- **Conditions before disbursement:** documents to submit, loans to close, own contribution to pay.
- **Prepayment and foreclosure** terms.
- **Validity** of the sanction.

**Key Fact Statement (KFS)**
RBI requires lenders to give a **Key Fact Statement** for retail and MSME loans: a standard summary with the **APR (all-in annual cost)**, the fees and the repayment schedule. Use it to compare offers like for like.

**Partner tip:** walk the customer through the conditions on the sanction letter on the day it arrives; unmet conditions are the most common reason a sanctioned loan is not disbursed on time.""",
         ),
]
