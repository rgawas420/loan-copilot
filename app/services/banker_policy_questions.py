"""Registration questionnaire based on the 9paisa banker credit-policy form."""

MAX_TEXT = 1500
PROPERTY = ("Home Loan", "LAP", "LRD", "Construction Finance")
WORKING_CAPITAL = ("Working Capital", "Business Loan", "MSME Loan")

# The empty product tuple means a common question, shown once per application.
QUESTIONS = [
    ("1", "Lender, product, scheme and policy effective date", ()),
    ("2", "Banker name, designation, branch, official mobile and email", ()),
    ("3", "Locations or PIN codes covered, and latest PIN-code list or policy note if available", ()),
    ("4", "Eligible applicants, age at loan maturity, minimum income or turnover, and minimum job or business history", ()),
    ("5", "Accepted CIBIL or business CMR, and limits and lookback periods for late payments, enquiries, and EMI bounces", ()),
    ("6", "Loan amount range, tenure, interest rate and fees", ()),
    ("7", "Documents needed at login and typical working days to sanction and disbursement", ()),
    ("8", "Cases eligible for direct login, prior credit approval or decline, and who approves exceptions", ()),
    ("P1", "Accepted property types by location, including Gram Panchayat, Gaothan, Gunthewari, R-Zone, NA plots and industrial properties", PROPERTY),
    ("P2", "Maximum LTV, valuation basis, title papers and approvals for each accepted property type", PROPERTY),
    ("H1", "Customer contribution for purchase or self-construction, and construction instalment release milestones", ("Home Loan",)),
    ("H2", "Minimum paid EMIs for balance transfers or top-ups, and how the extra amount is calculated after the existing loan", ("Home Loan", "LAP")),
    ("L1", "Accepted income proof for LAP or commercial or industrial purchase, and how the amount is calculated after existing EMIs", ("LAP",)),
    ("L2", "Qualifying tenants, eligible monthly rent, and remaining lease or lock-in for lease rental discounting", ("LRD",)),
    ("W1", "Limits, repayment, collateral, margin and CGTMSE eligibility for CC, OD, dropline OD or term loans", WORKING_CAPITAL),
    ("W2", "Limit, cash margin and maximum period for letters of credit and bank guarantees", WORKING_CAPITAL),
    ("F1", "Promoter contribution, approvals, repayment capacity, and progress or bookings required for release of funds", ("Project Finance", "Construction Finance")),
    ("M1", "Funding percentage and valuation basis for new or used machinery, eligible asset age and business income", ("Machinery Loan",)),
    ("V1", "Funding percentage and price basis for new and used cars, and maximum car age at the final EMI", ("Car Loan",)),
    ("V2", "Margin and experience for commercial vehicles or construction equipment, and first-time owner eligibility with a route contract or work order", ("Commercial Vehicle", "Construction Equipment")),
    ("E1", "Eligible courses, institutes and countries, and secured and unsecured limits for domestic and overseas studies", ("Education Loan",)),
    ("E2", "Family contribution, co-borrower income, collateral and when repayment starts", ("Education Loan",)),
    ("PL1", "Minimum take-home salary by employer category and city, FOIR by salary slab, and which existing dues count", ("Personal Loan",)),
    ("BL1", "Unsecured business loan amount calculation using GST sales, bank balances or tax returns, with minimums and lookback periods", ("Business Loan", "MSME Loan")),
    ("PR1", "Eligible qualifications and years of practice, and loan amount with or without income proof", ("Professional Loan",)),
    ("G1", "Accepted gold items and purity, deductions, amount per gram, maximum LTV and repayment options", ("Gold Loan",)),
]


def catalogue():
    return [{"id": key, "label": label, "products": products} for key, label, products in QUESTIONS]


def applicable(products):
    selected = set(products)
    return {key for key, _, choices in QUESTIONS if not choices or selected.intersection(choices)}
