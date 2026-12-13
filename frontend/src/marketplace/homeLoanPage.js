import { calculatorPath } from "./calculators.js";

// Content for the dedicated Home Loan page (HomeLoanPage.jsx). Plain JS (no JSX) so seo.js can read the FAQs.
// Same rules as businessLoanPage.js: offers are SAMPLE profiles by type of lender, never live quotes from a named
// lender; rates, fees, tax and scheme figures are indicative, with a pointer to the lender's Key Facts Statement or
// the official source; no invented customer counts, partner counts, testimonials or bylines.

const loan = (slug) => `/marketplace/loans/${slug}`;

// RBI loan-to-value caps for housing loans: 90% up to ₹30 lakh, 80% above ₹30 lakh up to ₹75 lakh, 75% above ₹75 lakh.
// The slab follows the loan amount; from a property value, the highest loan each slab allows decides the share.
export const homeLoanToValue = (propertyValue) =>
  propertyValue * 0.9 <= 3000000 ? 0.9 : propertyValue * 0.8 <= 7500000 ? 0.8 : 0.75;

export const homeLoanPage = {
  hero: {
    title: "Plan and apply for a Home Loan up to ₹10 crore",
    copy: "Buy, build, extend or renovate your home with a loan of up to 30 years. Check how much you could borrow without a credit check, compare sample offers from banks and housing finance companies, and get your documents ready before you apply.",
    points: [["☺", "Guided by Loan Copilot"], ["⚖", "Sample offers compared"], ["%", "Free calculators"], ["✓", "No credit check"]],
  },

  glance: [
    ["Interest rate", "From about 7.5% a year", "%"],
    ["Loan amount", "Up to ₹10 crore", "₹"],
    ["Tenure", "Up to 30 years", "▦"],
  ],

  promise: {
    title: "Compare before you commit",
    badge: "✓",
    copy: "Home loan rates differ more between lenders than most buyers expect. Line up the offers for the same amount and tenure, and compare the full cost, not only the headline rate.",
    points: [
      "Compare sample offers from banks and housing finance companies in one place",
      "Check the APR and every fee in each lender’s Key Facts Statement",
      "Use every 9paisa calculator free, with no credit check",
    ],
    note: "Offers on this page are samples. Your rate depends on the lender, your credit profile, income, the property and the loan amount and tenure.",
  },

  quickCheck: {
    title: "How much home loan could you get?", incomeLabel: "Monthly take-home income (₹)", incomeWord: "income",
    income: 100000, existing: 10000, years: 20, yearOptions: [5, 10, 15, 20, 25, 30], rate: 8.5, age: 32,
    calculator: "home-loan-eligibility", propertyNote: "RBI’s limit of 75% to 90% of the property value, by loan size",
  },

  // Sample profiles for the comparison list. `days` = typical working days to sanction, `max` in lakh.
  offers: [
    { id: "A", name: "Public sector bank, floating rate", rate: 7.6, fee: 0.35, max: 1000, days: 10 },
    { id: "B", name: "Private bank, floating rate", rate: 8.1, fee: 0.5, max: 1000, days: 7 },
    { id: "C", name: "Housing finance company", rate: 8.5, fee: 0.5, max: 500, days: 6 },
    { id: "D", name: "Affordable housing finance company", rate: 10, fee: 1, max: 50, days: 7 },
    { id: "E", name: "Public sector bank, women borrower", rate: 7.55, fee: 0.25, max: 1000, days: 10 },
    { id: "F", name: "Private bank, fixed rate for first years", rate: 9.25, fee: 0.5, max: 500, days: 7 },
    { id: "G", name: "Small finance bank, self-employed", rate: 10.5, fee: 1, max: 75, days: 8 },
    { id: "H", name: "Private bank, balance transfer", rate: 8, fee: 0.25, max: 1000, days: 5 },
    { id: "I", name: "NBFC, plot and construction loan", rate: 9.5, fee: 1, max: 300, days: 9 },
  ],

  what: [
    "A home loan is a secured loan to buy a house or flat, build one on your own plot, buy a plot to build on, or renovate or extend your home. The property itself is mortgaged to the lender until the loan is repaid.",
    "Because it is secured and long, a home loan has some of the lowest interest rates of any loan and tenures of up to 30 years. Lenders fund only part of the property value, so you pay a down payment of at least 10% to 25% yourself, plus stamp duty and registration.",
  ],

  helps: [
    ["⚖", "Compare sample costs", "See rate, fee and loan size side by side before you speak to a lender."],
    ["✎", "Check the property file", "Loan Copilot lists the income and property papers your lender will ask for and flags gaps."],
    ["%", "Free calculators", "EMI, eligibility and prepayment tools that do not touch your credit score."],
  ],

  features: [
    ["Loan amount", "Up to 90% of the property value for loans up to ₹30 lakh, 80% up to ₹75 lakh and 75% above that, as RBI allows."],
    ["Tenure", "Up to 30 years at most lenders, usually ending by age 60 to 70."],
    ["Interest rate", "About 7.5% to 10% a year at banks; housing finance companies can be higher."],
    ["Rate type", "Floating (linked to an external benchmark such as the repo rate), fixed, or fixed for some years then floating."],
    ["Processing fee", "Commonly 0.25% to 1% of the loan amount, often with a cap, plus 18% GST."],
    ["Prepayment", "No prepayment or foreclosure charge on floating-rate home loans to individuals."],
    ["Tax benefits", "Deductions on principal and interest under the old tax regime, and on interest for a let-out home."],
  ],

  types: [
    ["Home purchase loan", "Buy a new flat or house from a builder, or a resale property.", null],
    ["Home construction loan", "Build a house on a plot you own; the money is paid out in stages as work progresses.", loan("home-construction-loan")],
    ["Plot loan", "Buy a residential plot, often with a commitment to build within a set period.", loan("plot-loan")],
    ["Composite loan", "One loan to buy a plot and build on it.", null],
    ["Home renovation loan", "Repair, repaint, re-floor or upgrade your existing home.", loan("home-renovation-loan")],
    ["Home extension loan", "Add a room, floor or other space to your current home.", loan("home-extension-loan")],
    ["Balance transfer", "Move your existing home loan to another lender for a lower rate.", loan("home-loan-balance-transfer")],
    ["Top-up loan", "Borrow more on your existing home loan, usually at a rate close to it.", loan("top-up-home-loan")],
    ["NRI home loan", "For non-resident Indians buying property in India, repaid from NRE or NRO accounts.", loan("nri-home-loan")],
    ["Joint home loan", "Borrow with a spouse or close family member to raise eligibility; each co-owner can claim tax benefits.", null],
    ["Bridge loan", "A short loan to buy a new home before the sale of your current one completes.", null],
    ["Home loan for women", "Some lenders offer a slightly lower rate, and some states lower stamp duty, for women owners.", loan("home-loan-for-women")],
  ],

  rateTypes: {
    head: ["", "Floating rate", "Fixed rate", "Hybrid (fixed, then floating)"],
    rows: [
      ["How it works", "Moves with the lender’s external benchmark, usually the RBI repo rate", "Stays the same for the agreed period", "Fixed for the first few years, then floating"],
      ["Starting rate", "Usually the lowest", "Usually higher", "Between the two"],
      ["When rates fall", "Your EMI or tenure goes down", "No change", "Benefit only after the fixed period"],
      ["When rates rise", "Your EMI or tenure goes up", "No change", "Protected during the fixed period"],
      ["Prepayment charge", "None for individual borrowers", "May apply", "May apply during the fixed period"],
      ["Best for", "Long loans, if you can absorb some change", "A fixed budget and certainty", "Certainty in the early years"],
    ],
  },

  rateFactors: [
    ["Credit score", "A score of 750 or more usually gets the lowest rates."],
    ["Income and employer", "Stable, higher income and a well-known employer lower the lender’s risk."],
    ["Loan-to-value ratio", "A bigger down payment, so a smaller loan against the property, can bring a lower rate."],
    ["Loan amount", "Some lenders price larger loans differently from smaller ones."],
    ["Rate type and benchmark", "Floating rates are set as a spread over the benchmark; ask what the spread is and whether it can change."],
    ["Property", "Approved projects and clear titles are quicker and can be cheaper to finance."],
    ["Applicant profile", "Some lenders offer women borrowers or their own customers a small concession."],
  ],

  rateRanges: [
    ["Public sector banks", "About 7.5% to 9.5%", "Linked to the repo rate; often the lowest spreads"],
    ["Private banks", "About 7.8% to 10%", "Quick processing; rates vary more with profile"],
    ["Housing finance companies", "About 8% to 11%", "Flexible on income documents and property types"],
    ["Affordable housing finance companies", "About 9.5% to 14%", "Smaller loans, informal or self-employed incomes"],
    ["Small finance banks", "About 9.5% to 13%", "Smaller towns and self-employed borrowers"],
  ],

  eligibility: [
    ["Nationality", "Resident Indians; NRIs and OCIs through NRI home loans"],
    ["Age", "21 years or more when you apply; the loan usually ends by 60 for salaried and 65 to 70 for self-employed applicants"],
    ["Income", "A lender-set minimum; total EMIs are usually kept within 50% to 60% of take-home income"],
    ["Work experience", "Usually 2 years or more in total for salaried; 3 years or more in business for self-employed"],
    ["Credit score", "Usually 700 or more; 750+ gets better rates"],
    ["Property", "A clear, marketable title and approved building plans; for a builder project, an approved project helps"],
    ["Down payment", "At least 10% to 25% of the property value from your own funds, plus stamp duty and registration"],
  ],

  amountFactors: [
    ["Income", "Lenders cap all your EMIs, including the new one, at a share of your take-home income."],
    ["Existing EMIs", "Car, personal or card EMIs reduce how much you can borrow."],
    ["Age and tenure", "A longer tenure lowers the EMI and raises the amount; your age caps the tenure."],
    ["Property value", "RBI limits the loan to 75% to 90% of the property value, depending on the loan size."],
    ["Co-applicant", "Adding a co-applicant with income can raise the amount."],
    ["Credit score", "A higher score can bring both a better rate and a higher amount."],
  ],

  documents: [
    ["Identity and address", "PAN, Aadhaar, passport, voter ID or driving licence; for NRIs, passport and visa"],
    ["Income: salaried", "Last 3 months’ salary slips, Form 16 for 2 years, 6 months of salary account statements"],
    ["Income: self-employed", "Income tax returns with computation for 2 to 3 years, balance sheet and profit and loss account, 12 months of bank statements, and business proof"],
    ["Property: new from builder", "Allotment letter, builder–buyer agreement, payment receipts, approved plan and project approvals"],
    ["Property: resale", "Sale agreement, full chain of title documents, society or builder NOC, latest tax and utility receipts"],
    ["Property: construction", "Plot title documents, approved building plan and the architect’s or engineer’s cost estimate"],
    ["Other", "Passport-size photos, processing fee cheque, and statements of any existing loans"],
  ],

  apply: [
    "Fix your budget: the property price plus stamp duty, registration and interiors, and the EMI you can manage.",
    "Check your credit report and estimate your eligibility; add a co-applicant if you need a larger amount.",
    "Compare lenders’ Key Facts Statements for the same amount and tenure, including the rate type and all fees.",
    "Apply with your KYC and income documents to get a sanction letter, ideally before you finalise the property.",
    "Submit the property papers for the lender’s legal and technical checks, sign the loan agreement and register the property.",
  ],

  thingsToKnow: [
    ["Down payment and extra costs", "Budget for the down payment, stamp duty, registration, brokerage and interiors; lenders do not finance these."],
    ["Rate type", "Ask how a floating rate is set and how often it resets, and what happens to your EMI or tenure when it changes."],
    ["Spread over the benchmark", "Two floating-rate loans on the same benchmark can cost different amounts; compare the spread."],
    ["Under-construction property", "The loan is paid out in stages; you pay interest only (pre-EMI) on what has been paid until full EMIs begin."],
    ["Insurance", "Lenders may offer property or loan protection cover. Buying it from the lender is your choice, not a condition."],
    ["Prepayment", "Small part-prepayments early in the loan save a lot of interest; floating-rate loans to individuals carry no charge."],
    ["Tenure", "A longer tenure lowers the EMI but sharply raises the total interest."],
  ],

  timeline: [
    ["Application", "You submit the form with KYC and income documents."],
    ["Sanction", "The lender checks your credit and income and issues a sanction letter, often within 3 to 7 working days."],
    ["Property checks", "Legal check of the title and a technical valuation of the property."],
    ["Agreement", "You sign the loan agreement and the mortgage is created or registered."],
    ["Disbursal", "Paid to the seller in full for a ready property, or in stages to the builder as construction progresses."],
  ],

  fees: [
    ["Processing fee", "Usually 0.25% to 1% of the loan amount, often capped, plus GST"],
    ["Legal and technical fees", "For checking the title and valuing the property; sometimes included in the processing fee"],
    ["Stamp duty on the loan", "State stamp duty on the loan agreement or mortgage deed, as set by your state"],
    ["CERSAI charge", "A small fee to register the mortgage on the central registry"],
    ["Prepayment and foreclosure", "Nil on floating-rate loans to individuals; may apply on fixed-rate loans"],
    ["Rate conversion fee", "To switch to a lower spread or another rate type with the same lender"],
    ["Penal charges", "For late or missed EMIs; RBI requires a disclosed fixed charge, not extra interest"],
  ],

  emiExample: { rate: 8.5, amounts: [2500000, 5000000, 7500000, 10000000], years: [15, 20, 30] },

  tax: {
    intro: "Home loan repayments can reduce your income tax. Most of these deductions are available only if you choose the old tax regime.",
    rows: [
      ["Principal repayment", "Up to ₹1.5 lakh a year, within the overall limit that also covers PF, PPF, life insurance and similar items (Section 80C)", "Old regime only"],
      ["Interest on a self-occupied home", "Up to ₹2 lakh a year (Section 24(b))", "Old regime only"],
      ["Interest on a let-out home", "The full interest is deducted from rental income; under the old regime, a resulting loss of up to ₹2 lakh can be set off against other income", "Both regimes, with limits"],
      ["Stamp duty and registration", "Counted within the principal repayment limit in the year you pay them", "Old regime only"],
      ["Joint home loan", "Each co-owner who is also a co-borrower can claim their own limits", "As per each person’s regime"],
    ],
    notes: [
      "Construction must be completed within five years for the full interest deduction on a self-occupied home; interest paid before completion is claimed in five equal parts from that year.",
      "Section numbers are from the Income-tax Act, 1961; the Income-tax Act, 2025, which applies from April 2026, renumbers them. Confirm the current rules with a tax adviser before you file.",
    ],
  },

  pmay: {
    title: "PMAY-Urban 2.0 interest subsidy",
    copy: "Under the Pradhan Mantri Awas Yojana–Urban 2.0 interest subsidy scheme, first-time buyers from economically weaker, low and middle income groups can get an interest subsidy on a home loan.",
    list: [
      "For families with an annual income of up to ₹9 lakh who do not own a pucca house anywhere in India",
      "A 4% subsidy on the first ₹8 lakh of a loan of up to ₹25 lakh, for a home costing up to ₹35 lakh",
      "Up to ₹1.8 lakh in total, paid into your loan account in yearly instalments",
    ],
    note: "Apply through a participating lender or the official PMAY-U portal, and confirm current terms there.",
  },

  segments: [
    ["Salaried", ["Salary slips, Form 16 and salary account statements are the main income proof.", "A stable employer and a few years of service help."], loan("home-loan-for-salaried")],
    ["Self-employed", ["Two to three years of returns and financial statements are usually needed.", "Housing finance companies can be more flexible on income proof."], loan("home-loan-for-self-employed")],
    ["Women", ["Some lenders offer a small rate concession; some states charge lower stamp duty.", "Being a co-owner also lets you claim your own tax benefits."], loan("home-loan-for-women")],
    ["NRIs", ["Apply with your passport, visa or work permit and overseas income proof.", "A power of attorney in India can complete formalities."], loan("nri-home-loan")],
    ["Low credit score", ["Check your report for errors first and pay down card balances.", "A co-applicant or a bigger down payment can help."], loan("home-loan-low-credit-score")],
    ["Existing borrowers", ["Compare your current rate with new offers; a balance transfer can cut interest.", "A top-up can fund renovation at a home loan rate."], loan("home-loan-balance-transfer")],
  ],

  choose: [
    ["Lowest total cost", "Compare the APR and total repayment in each Key Facts Statement, not only the headline rate"],
    ["A fixed budget", "A fixed or hybrid rate, accepting a higher starting rate"],
    ["A larger amount", "A joint loan with an earning co-applicant, or a longer tenure if your age allows"],
    ["Paying off early", "A floating rate, which carries no prepayment charge for individuals"],
    ["Irregular or informal income", "A housing finance company or affordable housing lender"],
    ["An under-construction home", "A lender that has approved the project, to avoid delays"],
    ["Already paying a high rate", "A balance transfer, after counting the new lender’s fees"],
  ],

  improve: [
    ["Keep a good credit score", "Pay every EMI and card bill on time and keep card use low before you apply."],
    ["Lower existing EMIs", "Close small loans first, so more of your income is available for the home loan."],
    ["Make a larger down payment", "A smaller loan against the property lowers the lender’s risk."],
    ["Add a co-applicant", "An earning spouse or parent can raise the amount you qualify for."],
    ["Pick an approved property", "Clear titles and lender-approved projects pass checks faster."],
    ["Keep documents consistent", "Make sure your income on payslips, returns and bank statements matches."],
  ],

  faq: [
    ["How much home loan can I get?", "It depends on your income, existing EMIs, age, credit score and the property value. Lenders cap your total EMIs at a share of income, and RBI caps the loan at 75% to 90% of the property value."],
    ["What is the maximum tenure of a home loan?", "Usually 30 years, though the loan normally has to end by age 60 for salaried or 65 to 70 for self-employed borrowers."],
    ["Is a floating or fixed rate better?", "A floating rate usually starts lower and has no prepayment charge for individuals, but your EMI can rise. A fixed rate costs more but keeps your EMI certain."],
    ["How much down payment do I need?", "At least 10% of the property value for loans up to ₹30 lakh, 20% up to ₹75 lakh and 25% above that, plus stamp duty and registration, which lenders do not fund."],
    ["Can I prepay my home loan?", "Yes. Lenders cannot charge a prepayment or foreclosure fee on floating-rate home loans to individuals. Fixed-rate loans may carry a charge."],
    ["What tax benefits does a home loan give?", "Under the old tax regime, up to ₹1.5 lakh a year on principal and up to ₹2 lakh on interest for a self-occupied home. Interest on a let-out home can be deducted from rent under both regimes, with limits."],
    ["Can I get a home loan with a low credit score?", "Some lenders may approve it at a higher rate. Fixing errors on your report, adding a co-applicant or making a larger down payment can help."],
    ["What is a home loan balance transfer?", "Moving your outstanding home loan to another lender at a lower rate. Count the new lender’s fees and stamp duty before deciding."],
    ["Does using the calculators affect my credit score?", "No. The calculators on this page use only the figures you enter and do not request a credit report."],
  ],

  guides: [
    ["Home loan EMI calculator", "See the EMI and total interest for different amounts and tenures.", calculatorPath("home-loan-emi"), "%"],
    ["Home loan eligibility", "Estimate how much you could borrow from your income and EMIs.", calculatorPath("home-loan-eligibility"), "✓"],
    ["Home loan prepayment", "See how much interest a part-prepayment saves.", calculatorPath("home-loan-prepayment"), "↘"],
  ],
};

// The page as LongLoanPage.jsx renders it.
const h = homeLoanPage;
export const homeLoanLong = {
  name: "Home loan", crumbs: [["Home Loan", null]], seoTitle: "Home Loan: interest rates, eligibility, documents, EMI and tax benefits",
  hero: h.hero, quickCheck: { ...h.quickCheck, propertyShare: homeLoanToValue },
  jump: [["blp-offers", "Compare offers"], ["blp-emi", "EMI calculator"], ["blp-types", "Types"], ["blp-rates", "Interest rates"],
    ["blp-eligibility", "Eligibility"], ["blp-documents", "Documents"], ["blp-fees", "Fees and charges"], ["blp-tax", "Tax benefits"], ["blp-faq", "FAQs"]],
  body: [
    { kind: "what", title: "What is a home loan?", paragraphs: h.what },
    { kind: "glance", title: "Home loan at a glance", intro: "Typical terms across lenders.", items: h.glance },
    { kind: "promise", ...h.promise },
    { kind: "offers", title: "Compare home loan offers", list: h.offers,
      intro: "Sample offers by type of lender, to compare rate, fee and loan size. They are illustrations, not live quotes; your rate depends on your income, credit score and property." },
    { kind: "features", title: "Features of home loans", intro: "The main terms to compare before you choose a home loan.", items: h.features, helps: h.helps },
    { kind: "section", id: "blp-emi", className: "pl-emi", title: "Home loan EMI calculator",
      intro: "Enter the amount, interest rate and repayment period. Try a shorter tenure too: it raises the EMI but saves a lot of interest.",
      blocks: [{ kind: "emi", presets: [25, 50, 75, 100, 200], start: { amount: 5000000, rate: 8.5, months: 240 }, example: h.emiExample,
        note: "Illustration only, excluding fees, insurance and taxes." }] },
    { kind: "section", id: "blp-types", title: "Types of home loans", intro: "Pick the loan that matches what you are buying or building, and how you want to repay it.",
      blocks: [{ kind: "cards", items: h.types }] },
    { kind: "section", id: "blp-rates", title: "Home loan interest rates",
      intro: "Home loans are among the cheapest loans because the property secures them. Your rate depends on the factors below.",
      blocks: [{ kind: "subtitle", text: "What affects your interest rate" }, { kind: "terms", items: h.rateFactors },
        { kind: "subtitle", text: "Typical rates by type of lender" },
        { kind: "table", caption: "Typical home loan rates by type of lender", head: ["Lender type", "Rate a year", "Notes"], rows: h.rateRanges },
        { kind: "note", text: "Indicative ranges, not quotes; floating rates move with the benchmark. Every lender must give you a Key Facts Statement with the annual percentage rate (APR) and all charges before you sign: compare those." }] },
    { kind: "section", title: "Floating vs fixed home loan rates", intro: "The rate type decides what happens to your EMI when interest rates change.",
      blocks: [{ kind: "table", caption: "Floating, fixed and hybrid rates compared", head: h.rateTypes.head.map((cell) => cell || "Feature"), rows: h.rateTypes.rows }] },
    { kind: "section", id: "blp-eligibility", title: "Home loan eligibility criteria", intro: "Criteria vary by lender. These are the most common.",
      blocks: [{ kind: "table", caption: "Home loan eligibility", head: ["Criteria", "Usual requirement"], rows: h.eligibility }] },
    { kind: "section", title: "How much home loan can I get?", intro: "The amount depends on several things together. The quick check at the top of this page gives a first estimate.",
      blocks: [{ kind: "terms", items: h.amountFactors }, { kind: "link", href: calculatorPath("home-loan-eligibility"), label: "Estimate your amount with the eligibility calculator" }] },
    { kind: "section", id: "blp-documents", title: "Documents required for a home loan", intro: "You need documents about yourself, your income and the property. Lenders may ask for more.",
      blocks: [{ kind: "table", caption: "Documents required", head: ["Requirement", "Documents"], rows: h.documents }] },
    { kind: "section", title: "How to apply for a home loan", blocks: [{ kind: "steps", items: h.apply }] },
    { kind: "section", title: "Things to know before applying", blocks: [{ kind: "terms", items: h.thingsToKnow }] },
    { kind: "section", title: "How long does a home loan take?", intro: "Sanction is usually quick; the property checks take longer. Clear property papers are the biggest thing you control.",
      blocks: [{ kind: "timeline", steps: h.timeline }] },
    { kind: "section", id: "blp-fees", title: "Home loan fees and charges", intro: "Besides interest, these charges add to the cost. Ask for all of them in writing.",
      blocks: [{ kind: "table", caption: "Home loan fees and charges", head: ["Charge", "What to expect"], rows: h.fees }] },
    { kind: "section", id: "blp-tax", title: "Home loan tax benefits", intro: h.tax.intro,
      blocks: [{ kind: "table", caption: "Home loan tax benefits", head: ["Benefit", "Deduction", "Tax regime"], rows: h.tax.rows }, { kind: "list", items: h.tax.notes },
        { kind: "highlight", ...h.pmay }] },
    { kind: "section", title: "Home loans for different borrowers", blocks: [{ kind: "pointCards", items: h.segments }] },
    { kind: "section", title: "How to choose the right home loan", blocks: [{ kind: "table", caption: "Choosing a home loan", head: ["If your priority is", "Consider"], rows: h.choose }] },
    { kind: "section", title: "How to improve your approval chances", blocks: [{ kind: "terms", items: h.improve }] },
  ],
  faq: h.faq, guides: h.guides, bottom: "Planning a home loan?",
  next: ["Ready to prepare your home loan application?", "Loan Copilot works through your income and the property with you, lists the documents your lender will ask for and flags gaps before you apply."],
};
