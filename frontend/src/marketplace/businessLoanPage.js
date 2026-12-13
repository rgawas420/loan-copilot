import { calculatorPath } from "./calculators.js";

// Content for the dedicated Business Loan page (BusinessLoanPage.jsx). Plain JS (no JSX) so seo.js can read the FAQs.
// Rules for this page, as for every Marketplace loan page:
//  - offers are SAMPLE profiles, labelled so; never present them as live quotes from a named lender;
//  - rates, fees and scheme limits are indicative ranges with a pointer to the lender's Key Facts Statement;
//  - no invented customer counts, partner counts, testimonials or "expert" bylines.

const loan = (slug) => `/marketplace/loans/${slug}`;

export const businessLoanPage = {
  hero: {
    title: "Business Loan up to ₹5 crore for working capital and growth",
    copy: "Fund working capital, stock, machinery or expansion. Estimate what your business can borrow without a credit check, compare sample offers from banks and NBFCs, and get your records ready before you apply.",
    points: [["☺", "Guided by Loan Copilot"], ["⚖", "Sample offers compared"], ["%", "Free calculators"], ["✓", "No credit check"]],
  },

  glance: [
    ["Interest rate", "From about 9% a year", "%"],
    ["Loan amount", "₹50,000 to ₹5 crore+", "₹"],
    ["Tenure", "Up to 5 years unsecured", "▦"],
  ],

  promise: {
    title: "Compare before you commit",
    badge: "✓",
    copy: "Business loan costs vary widely between banks, NBFCs and digital lenders. Compare offers for the same amount and tenure, and look at the full cost, not only the headline rate.",
    points: [
      "Compare sample offers from banks, NBFCs and digital lenders in one place",
      "Check the APR and every fee in each lender’s Key Facts Statement",
      "Use every 9paisa calculator free, with no credit check",
    ],
    note: "Offers on this page are samples. Your rate depends on the lender, your business’s turnover and vintage, your credit profile and any security.",
  },

  // Sample profiles for the comparison list. `days` = typical working days to disburse, `max` in lakh.
  offers: [
    { id: "A", name: "Private bank, unsecured term loan", rate: 14.5, fee: 2, max: 75, days: 5 },
    { id: "B", name: "Small finance bank, unsecured", rate: 16.5, fee: 2, max: 30, days: 4 },
    { id: "C", name: "NBFC, digital business loan", rate: 18, fee: 2.5, max: 50, days: 2 },
    { id: "D", name: "Public sector bank, secured term loan", rate: 10.5, fee: 0.5, max: 500, days: 21 },
    { id: "E", name: "Private bank, loan against property", rate: 11.25, fee: 1, max: 300, days: 15 },
    { id: "F", name: "NBFC, unsecured for traders", rate: 21, fee: 3, max: 25, days: 3 },
    { id: "G", name: "Fintech lender, short-term loan", rate: 24, fee: 2, max: 10, days: 1 },
    { id: "H", name: "Bank, Mudra loan (scheme)", rate: 10, fee: 0, max: 20, days: 14 },
    { id: "I", name: "Bank, CGTMSE-covered term loan", rate: 12, fee: 1, max: 200, days: 14 },
  ],

  what: [
    "A business loan is credit given to a business, or its owner, for a business purpose: buying stock, paying suppliers and salaries while waiting for customers to pay, buying machinery, renovating premises or opening a new branch.",
    "It is repaid from the business’s own earnings, so lenders judge it mainly on turnover, profit, banking behaviour, years in business and the owners’ credit history. It can be unsecured, or secured against property, machinery or other assets, which usually brings a larger amount, a longer tenure and a lower rate.",
  ],

  helps: [
    ["⚖", "Compare sample costs", "See rate, fee, amount and speed side by side before you speak to a lender."],
    ["✎", "Prepare your file", "Loan Copilot lists the records your business type needs and checks them for gaps."],
    ["%", "Free calculators", "EMI, eligibility and prepayment tools that do not touch your credit score."],
  ],

  features: [
    ["Loan amount", "From ₹50,000 for small working capital needs up to several crore for secured or project loans."],
    ["Tenure", "Usually 1 to 5 years for unsecured loans; secured term loans can run up to 15 years."],
    ["Interest rate", "Roughly 9% to 30% a year. Secured and scheme-backed loans sit at the lower end."],
    ["Processing fee", "Commonly 0.5% to 3% of the loan amount, plus 18% GST."],
    ["Collateral", "Not required for unsecured loans; property, machinery or deposits for secured ones."],
    ["Credit score", "A score of 700 to 750 or more is preferred by most lenders, for the business and its owners."],
    ["Repayment", "Monthly EMIs for term loans; interest only on the amount used for overdraft and cash credit limits."],
  ],

  types: [
    ["Unsecured term loan", "A fixed amount without collateral, repaid in EMIs over 1 to 5 years. Used for short and medium-term needs.", loan("small-business-loan")],
    ["Secured term loan", "Backed by property, machinery or deposits. Larger amounts, longer tenure and lower rates.", "/marketplace/loan-against-property"],
    ["Working capital loan", "Funds day-to-day running costs: stock, payroll, rent and supplier payments.", loan("working-capital-loan")],
    ["Business overdraft", "A limit on your current account; interest is charged only on the amount you use.", loan("business-overdraft")],
    ["Cash credit", "A revolving limit secured by stock and receivables, renewed every year.", loan("working-capital-loan")],
    ["Professional loan", "For doctors, chartered accountants and other professionals to set up or grow a practice.", loan("professional-loan")],
    ["Bill or invoice discounting", "Get paid now against unpaid invoices; the lender collects from your customer on the due date.", null],
    ["Machinery and equipment loan", "Buys plant, machinery or equipment, often secured by the asset itself.", null],
    ["Letter of credit", "A bank’s guarantee of payment to your supplier, common in domestic and import trade.", loan("letter-of-credit")],
    ["POS or merchant loan", "Repaid from your daily card and UPI collections, sized on past sales through the terminal.", null],
    ["Startup loan", "For businesses with a short trading history, often through a government scheme or with security.", loan("startup-loan")],
    ["MSME loan", "Term loans and limits for Udyam-registered micro, small and medium enterprises.", loan("msme-loan")],
  ],

  securedVsUnsecured: {
    head: ["", "Unsecured business loan", "Secured business loan"],
    rows: [
      ["Collateral", "Not required", "Property, machinery, stock, deposits or other assets"],
      ["Risk to you", "Your credit record and any personal guarantee", "The pledged asset can be taken if you default"],
      ["Loan amount", "Smaller, usually up to ₹50 lakh to ₹1 crore", "Larger, often up to several crore, based on the asset value"],
      ["Interest rate", "Higher, about 14% to 30% a year", "Lower, about 9% to 15% a year"],
      ["Tenure", "1 to 5 years", "Up to 15 years"],
      ["Approval time", "Quicker, often within a week", "Slower, as the asset is valued and its papers checked"],
      ["Best for", "Stock, short gaps and urgent needs", "Expansion, premises and machinery"],
    ],
  },

  schemes: [
    ["PM Mudra Yojana (PMMY)", "Non-farm micro and small businesses: manufacturing, trading and services", "Collateral-free loans in four bands up to ₹20 lakh", loan("mudra-loan")],
    ["CGTMSE", "New and existing micro and small enterprises", "A government trust guarantees collateral-free loans, so you do not pledge property", loan("cgtmse-loan")],
    ["PMEGP", "First-time entrepreneurs setting up a new unit", "A capital subsidy of 15% to 35% of the project cost", loan("pmegp-loan")],
    ["Stand-Up India", "SC, ST and women entrepreneurs starting a new (greenfield) enterprise", "Bank loans from ₹10 lakh to ₹1 crore", null],
    ["PSB Loans in 59 Minutes", "GST-registered and other MSMEs, through an online portal", "In-principle approval from public sector and other banks within minutes", null],
    ["PM SVANidhi", "Street vendors", "Small working capital loans in stages, with an interest subsidy and digital payment cashback", null],
  ],

  schemeDetails: [
    {
      title: "PM Mudra Yojana",
      copy: "Mudra loans are given by banks, NBFCs and microfinance institutions to non-farm income-generating businesses. No collateral is taken.",
      list: [
        "Shishu: up to ₹50,000",
        "Kishore: above ₹50,000 and up to ₹5 lakh",
        "Tarun: above ₹5 lakh and up to ₹10 lakh",
        "Tarun Plus: above ₹10 lakh and up to ₹20 lakh, for borrowers who have repaid a Tarun loan",
      ],
    },
    {
      title: "CGTMSE",
      copy: "The Credit Guarantee Fund Trust for Micro and Small Enterprises guarantees a large part of a lender’s loss on a collateral-free loan, so banks can lend without property security.",
      list: [
        "Covers term loans and working capital for new and existing micro and small enterprises",
        "Your lender pays an annual guarantee fee, which is usually passed on to you; ask for it in writing",
        "The per-borrower ceiling has been raised over the years; confirm the current limit with your bank",
      ],
    },
    {
      title: "PMEGP",
      copy: "The Prime Minister’s Employment Generation Programme, run through KVIC, gives a subsidy on bank loans for new manufacturing and service units.",
      list: [
        "Subsidy of 15% to 25% of project cost in urban areas and 25% to 35% in rural areas, depending on category",
        "Own contribution of 5% to 10% of project cost",
        "Project cost limits are higher for manufacturing than for service units; check current limits on the KVIC portal",
      ],
    },
  ],

  rateFactors: [
    ["Credit score", "A strong score for the business and its owners gets lower rates and higher amounts."],
    ["Turnover and profit", "Higher, steadier turnover and profit show the business can carry the EMI."],
    ["Years in business", "Lenders see a business that has run for three years or more as lower risk."],
    ["Banking behaviour", "Regular credits, healthy balances and no cheque bounces help your case."],
    ["Existing debt", "Fewer existing EMIs leave more room for a new loan at a better rate."],
    ["Security", "Pledging property or other assets lowers the lender’s risk and your rate."],
    ["Industry", "Some sectors are seen as riskier and priced higher, or not funded at all."],
  ],

  // Indicative ranges by kind of lender, not quotes from a named lender.
  rateRanges: [
    ["Public sector banks", "About 9% to 14%", "Mostly secured or scheme loans; rates linked to a benchmark such as the repo rate or MCLR"],
    ["Private banks", "About 11% to 24%", "Unsecured and secured; quicker processing"],
    ["Small finance banks", "About 13% to 26%", "Smaller businesses and newer borrowers"],
    ["NBFCs", "About 14% to 30%", "Flexible on documents; often faster decisions"],
    ["Fintech and digital lenders", "About 18% to 36%", "Small, short loans decided on bank and GST data"],
    ["Government schemes (Mudra, CGTMSE)", "Usually near the bank’s secured rate", "Collateral-free; the scheme sets eligibility and caps"],
  ],

  eligibility: [
    ["Citizenship", "Indian resident"],
    ["Age", "21 years or more when you apply; usually not above 65 to 70 when the loan ends"],
    ["Years in business", "At least 1 to 3 years, depending on the lender and loan"],
    ["Turnover", "A lender-set minimum, often stated as annual turnover or monthly bank credits"],
    ["Credit score", "Usually 700 or more; 750+ gets better terms"],
    ["Income tax returns", "Filed for at least the last 1 to 2 years"],
    ["Profitability", "Profit in the last one or two years for most unsecured loans"],
    ["Eligible applicants", "Proprietors, partnerships, LLPs, private limited companies and self-employed professionals"],
  ],

  amountFactors: [
    ["Turnover", "Unsecured loans are often sized as a share of annual turnover or average monthly bank credits."],
    ["Profit and cash flow", "The EMI must fit what the business earns after expenses and existing repayments."],
    ["Credit score", "A higher score can raise the amount a lender will offer."],
    ["Years in business", "Longer-running businesses usually qualify for larger amounts."],
    ["Existing debt", "Lenders look at total repayments against income; high existing EMIs reduce the new amount."],
    ["Security", "Secured loans are sized on the asset’s value, often 50% to 70% of the property’s market value."],
  ],

  documents: [
    ["Proof of identity", "PAN, Aadhaar, passport, voter ID or driving licence of the owners or directors"],
    ["Proof of address", "Aadhaar, passport, utility bill or rent agreement, for the business and its owners"],
    ["Business proof", "Udyam registration, GST certificate, shop and establishment licence, partnership deed, or certificate of incorporation with MOA and AOA"],
    ["Income and financials", "Income tax returns with computation for 2 to 3 years, balance sheet and profit and loss account (audited where required), 6 to 12 months of business bank statements, and GST returns for the last 12 months"],
    ["Other documents", "Sanction letters and statements of existing loans, property papers for a secured loan, and passport-size photos"],
  ],

  apply: [
    "Decide how much you need and what for, and check the EMI against your slowest months.",
    "Check your eligibility and credit report, and fix any errors before applying.",
    "Shortlist lenders and compare their written offers for the same amount and tenure.",
    "Upload your KYC, business proof, bank statements, returns and financial statements.",
    "Read the Key Facts Statement, then sign the agreement; the money is credited to your business account.",
  ],

  thingsToKnow: [
    ["Interest rate type", "A fixed rate keeps the EMI the same; a floating rate moves with the lender’s benchmark. Ask how often a floating rate resets."],
    ["Type of lender", "Banks are usually cheaper but stricter; NBFCs and fintech lenders are faster and more flexible but cost more."],
    ["Credit score", "Check your own and your business’s credit report first, and avoid many applications in a short time."],
    ["Processing charges", "Fees are often deducted from the loan, so you receive less than the sanctioned amount."],
    ["Prepayment rules", "Ask whether you can prepay or close early, and what it costs. RBI rules bar prepayment charges on many floating-rate loans to individuals and micro and small enterprises."],
    ["EMI affordability", "Keep total EMIs comfortably inside your monthly cash surplus, with a cushion for slow months."],
    ["Tenure", "A longer tenure lowers the EMI but raises the total interest you pay."],
  ],

  timeline: [
    ["Application", "You submit the form and documents, online or at a branch."],
    ["Eligibility check", "The lender pulls credit reports and reads your bank statements, returns and GST data."],
    ["Verification", "Documents are checked; there may be a call or a visit to your business, and a valuation for a secured loan."],
    ["Approval", "The lender issues a sanction letter and Key Facts Statement with the final amount, rate and charges."],
    ["Disbursal", "Unsecured digital loans can be paid out in 1 to 7 working days; secured loans often take 2 to 4 weeks."],
  ],

  fees: [
    ["Processing fee", "Usually 0.5% to 3% of the loan amount, plus GST"],
    ["Prepayment and foreclosure", "Up to about 2% to 5% of the amount prepaid on fixed-rate loans; often nil on floating-rate loans to individuals and micro and small enterprises"],
    ["Penal charges", "Charged on a missed or late EMI. RBI requires these to be a disclosed fixed charge, not extra interest added to your rate"],
    ["Cheque or mandate bounce", "A fixed charge for each bounced EMI"],
    ["Documentation and stamp duty", "Fixed charges and state stamp duty on the loan agreement"],
    ["Valuation and legal fees", "For secured loans, to value the property and check its title"],
    ["Guarantee fee", "For CGTMSE-covered loans, an annual fee on the guaranteed amount"],
  ],

  emiExample: { rate: 15, amounts: [500000, 1000000, 2500000, 5000000], years: [2, 5] },

  segments: [
    ["Startups", ["Mudra, Stand-Up India and CGTMSE help businesses with little trading history.", "Lenders look at the owners’ experience, credit record and a cash-flow plan."], loan("startup-loan")],
    ["Women entrepreneurs", ["Some banks and schemes, including Stand-Up India, offer women-owned businesses easier terms or lower rates.", "Compare any concession against the full cost, not only the rate."], null],
    ["Manufacturers", ["Machinery loans, term loans and cash credit against stock suit manufacturing units.", "Plant and machinery can be pledged as security for a larger amount."], null],
    ["Traders and retailers", ["Working capital limits, overdrafts and POS loans match buying and selling cycles.", "GST returns and bank credits are the main proof of turnover."], loan("working-capital-loan")],
    ["Doctors and professionals", ["Professional loans fund clinics, equipment and office set-up.", "Your degree, registration and practice income are assessed."], loan("business-loan-for-doctors")],
    ["MSMEs", ["Udyam-registered enterprises can use CGTMSE, PSB Loans in 59 Minutes and priority-sector lending.", "Both unsecured and secured options are available."], loan("msme-loan")],
    ["Self-employed", ["Self-employed people without a registered company can still borrow on their income tax returns and bank statements.", "Two to three years of filed returns help most."], null],
  ],

  choose: [
    ["Lowest total cost", "Compare the APR and total repayment in each lender’s Key Facts Statement, not only the headline rate"],
    ["No collateral to offer", "Unsecured loans, or a CGTMSE-covered loan from a bank"],
    ["A large amount for growth", "A secured term loan or loan against property"],
    ["Short gaps in cash flow", "A working capital limit or overdraft, so you pay interest only on what you use"],
    ["Money needed quickly", "Digital lenders and NBFCs, after checking the full cost"],
    ["Buying machinery", "An equipment or machinery loan secured by the asset"],
    ["Flexible withdrawals", "Cash credit or an overdraft"],
  ],

  improve: [
    ["Keep a good credit score", "Pay every EMI and card bill on time, for the business and for yourself."],
    ["Keep steady bank credits", "Route sales through your business account and avoid cheque bounces."],
    ["File returns on time", "Keep income tax and GST returns filed and consistent with your bank statements."],
    ["Keep existing debt low", "Close small loans and keep card balances low before you apply."],
    ["Apply for the right amount", "Ask for what the business can repay, with a clear purpose."],
    ["Offer security or a co-applicant", "Property or a co-applicant with steady income can raise approval chances and the amount."],
  ],

  faq: [
    ["What is a business loan?", "A business loan is credit for a business purpose such as working capital, stock, machinery or expansion, repaid from the business’s earnings in instalments or through a revolving limit."],
    ["Can I get a business loan without collateral?", "Yes. Many banks, NBFCs and digital lenders offer unsecured business loans. Banks can also lend without collateral under the CGTMSE guarantee or the Mudra scheme."],
    ["What credit score do I need?", "Most lenders prefer a score of 700 or more; 750+ usually gets better rates. Lenders may also check your business’s commercial credit report."],
    ["How long does my business need to have run?", "Many lenders ask for one to three years of operations and filed returns. Newer businesses may need a scheme loan, a co-applicant or security."],
    ["How much business loan can I get?", "It depends on turnover, profit, existing EMIs, credit score and security. Unsecured loans are often sized on annual turnover or monthly bank credits; secured loans on the asset’s value."],
    ["What is the difference between a term loan and working capital finance?", "A term loan funds a specific expense and is repaid on a fixed schedule. Working capital finance, such as an overdraft or cash credit, covers recurring gaps between paying expenses and receiving payments."],
    ["Does GST registration matter?", "Where it applies, GST returns help a lender verify turnover. Keep them consistent with your bank statements and income tax returns."],
    ["Can I repay a business loan early?", "Usually, yes. Check the prepayment and foreclosure charges in your agreement. RBI rules bar these charges on many floating-rate loans to individuals and micro and small enterprises."],
    ["Does using the calculators affect my credit score?", "No. The calculators on this page use only the figures you enter and do not request a credit report."],
  ],

  guides: [
    ["Business loan EMI calculator", "Compare amounts and tenures against your monthly receipts.", calculatorPath("business-loan-emi"), "%"],
    ["Business loan eligibility", "Estimate how much you could borrow from your business income.", calculatorPath("business-loan-eligibility"), "✓"],
    ["Business loan interest rates", "What drives your rate and how to compare offers fairly.", loan("business-loan-interest-rates"), "↗"],
  ],
};

// The page as LongLoanPage.jsx renders it.
const b = businessLoanPage;
export const businessLoanLong = {
  name: "Business loan", crumbs: [["Business Loan", null]], seoTitle: "Business Loan: interest rates, eligibility, documents and EMI",
  hero: b.hero,
  quickCheck: { title: "How much could your business borrow?", incomeLabel: "Monthly business profit (₹)", incomeWord: "profit",
    income: 150000, existing: 20000, years: 3, yearOptions: [1, 2, 3, 4, 5], rate: 16, calculator: "business-loan-eligibility" },
  jump: [["blp-offers", "Compare offers"], ["blp-emi", "EMI calculator"], ["blp-types", "Types"], ["blp-schemes", "Government schemes"],
    ["blp-rates", "Interest rates"], ["blp-eligibility", "Eligibility"], ["blp-documents", "Documents"], ["blp-fees", "Fees and charges"], ["blp-faq", "FAQs"]],
  body: [
    { kind: "what", title: "What is a business loan?", paragraphs: b.what },
    { kind: "glance", title: "Business loan at a glance", intro: "Typical terms across lenders.", items: b.glance },
    { kind: "promise", ...b.promise },
    { kind: "offers", title: "Compare business loan offers", list: b.offers,
      intro: "Sample offers by type of lender, to compare cost, size and speed. They are illustrations, not live quotes; your rate depends on your business and credit profile." },
    { kind: "features", title: "Features of business loans", intro: "The main terms to compare before you choose a business loan.", items: b.features, helps: b.helps },
    { kind: "section", id: "blp-emi", className: "pl-emi", title: "Business loan EMI calculator",
      intro: "Enter the amount, interest rate and repayment period. Check the EMI against your slowest trading months, not only your best ones.",
      blocks: [{ kind: "emi", presets: [5, 10, 25, 50, 100], start: { amount: 1000000, rate: 16, months: 36 }, example: b.emiExample }] },
    { kind: "section", id: "blp-types", title: "Types of business loans in India",
      intro: "Lenders offer different products for different needs. Pick the one that matches what the money is for and how you will repay it.",
      blocks: [{ kind: "cards", items: b.types }] },
    { kind: "section", title: "Unsecured vs secured business loans", intro: "The main difference is whether you pledge an asset. That changes the amount, rate, tenure and risk.",
      blocks: [{ kind: "table", caption: "Unsecured and secured business loans compared", head: b.securedVsUnsecured.head.map((cell) => cell || "Feature"), rows: b.securedVsUnsecured.rows }] },
    { kind: "section", id: "blp-schemes", title: "Government loan schemes for small businesses",
      intro: "Central government schemes help micro and small businesses borrow with little or no collateral. Banks and other lenders give the loans; the scheme sets who qualifies.",
      blocks: [{ kind: "table", caption: "Government loan schemes", head: ["Scheme", "Who it is for", "Key benefit"], rows: b.schemes.map((scheme) => scheme.slice(0, 3)) },
        { kind: "schemeCards", items: b.schemeDetails },
        { kind: "note", text: "Scheme limits and subsidies change. Confirm current terms with your bank or the scheme’s official portal." },
        ...b.schemes.filter(([, , , href]) => href).map(([name, , , href]) => ({ kind: "link", href, label: `${name.replace(/ \(.*\)/, "")} guide` }))] },
    { kind: "section", id: "blp-rates", title: "Business loan interest rates",
      intro: "Rates range from about 9% a year for secured and scheme-backed loans to 30% or more for small, short unsecured loans. Your rate depends on the factors below.",
      blocks: [{ kind: "subtitle", text: "What affects your interest rate" }, { kind: "terms", items: b.rateFactors },
        { kind: "subtitle", text: "Typical rates by type of lender" },
        { kind: "table", caption: "Typical business loan rates by type of lender", head: ["Lender type", "Rate a year", "Notes"], rows: b.rateRanges },
        { kind: "note", text: "Indicative ranges, not quotes. Every lender must give you a Key Facts Statement with the annual percentage rate (APR) and all charges before you sign: compare those." }] },
    { kind: "section", id: "blp-eligibility", title: "Eligibility criteria for a business loan", intro: "Criteria vary by lender and loan type. These are the most common.",
      blocks: [{ kind: "table", caption: "Business loan eligibility", head: ["Criteria", "Usual requirement"], rows: b.eligibility }] },
    { kind: "section", title: "How much business loan can I get?", intro: "The amount depends on several things together. The quick check at the top of this page gives a first estimate.",
      blocks: [{ kind: "terms", items: b.amountFactors }, { kind: "link", href: calculatorPath("business-loan-eligibility"), label: "Estimate your amount with the eligibility calculator" }] },
    { kind: "section", id: "blp-documents", title: "Documents required for a business loan", intro: "The exact list depends on your business type and the loan. Having these ready speeds up approval.",
      blocks: [{ kind: "table", caption: "Documents required", head: ["Requirement", "Documents"], rows: b.documents }] },
    { kind: "section", title: "How to apply for a business loan", blocks: [{ kind: "steps", items: b.apply }] },
    { kind: "section", title: "Things to know before applying", blocks: [{ kind: "terms", items: b.thingsToKnow }] },
    { kind: "section", title: "How long does it take to get a business loan?", intro: "Times vary by lender and loan. A complete, consistent file is the biggest thing you control.",
      blocks: [{ kind: "timeline", steps: b.timeline }] },
    { kind: "section", id: "blp-fees", title: "Business loan fees and charges", intro: "Besides interest, lenders charge fees that add to the cost. Ask for all of them in writing.",
      blocks: [{ kind: "table", caption: "Business loan fees and charges", head: ["Charge", "What to expect"], rows: b.fees }] },
    { kind: "section", title: "Business loans for different businesses", blocks: [{ kind: "pointCards", items: b.segments }] },
    { kind: "section", title: "How to choose the right business loan", blocks: [{ kind: "table", caption: "Choosing a business loan", head: ["If your priority is", "Consider"], rows: b.choose }] },
    { kind: "section", title: "How to improve your approval chances", blocks: [{ kind: "terms", items: b.improve }] },
  ],
  faq: b.faq, guides: b.guides, bottom: "Planning a business loan?",
  next: ["Ready to prepare your application?", "Loan Copilot works through your business’s numbers with you, lists the documents your lender will ask for and flags gaps before you apply."],
};
