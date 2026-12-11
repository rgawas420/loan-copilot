import { calculatorPath } from "./calculators.js";

// Content for the four main loan pages (LoanProductPage.jsx). Each product has its own copy: the plan
// (MARKETPLACE_PROMPT.md §6) asks for page-specific content, not one generic text. Offers are SAMPLE data and are
// labelled so on the page; never present them as live lender quotes.

const loan = (slug) => `/marketplace/loans/${slug}`;

export const productPages = {
  "personal-loan": {
    name: "Personal loan",
    hero: {
      title: "Personal loans for what comes next",
      copy: "Estimate your monthly EMI, compare example terms, and prepare for your personal loan application.",
      chips: [["%", "EMI calculator"], ["≡", "Cost comparison"], ["✓", "Eligibility guide"]],
      image: "personal",
    },
    calculator: { slug: "personal-loan-emi", presets: true, start: { amount: 500000, rate: 10, months: 36 },
      extra: [calculatorPath("personal-loan-prepayment"), "Compare personal loan prepayment options"] },
    offers: {
      fields: [["rate", "Annual interest", "%"], ["fee", "Processing fee", "%"], ["max", "Maximum amount", "lakh"], ["days", "Processing time", "days"]],
      filters: ["days", "fee"],
      list: [
        { id: "A", rate: 10.5, fee: 1, max: 20, days: 2 }, { id: "B", rate: 12, fee: 0, max: 10, days: 1 },
        { id: "C", rate: 11.25, fee: 1.5, max: 25, days: 3 }, { id: "D", rate: 13.5, fee: 2, max: 8, days: 1 },
        { id: "E", rate: 14, fee: 1, max: 5, days: 2 }, { id: "F", rate: 12.75, fee: 0.5, max: 15, days: 4 },
        { id: "G", rate: 10.75, fee: 2, max: 30, days: 5 }, { id: "H", rate: 15, fee: 0, max: 7, days: 3 },
      ],
    },
    how: {
      title: "How a personal loan works",
      copy: "A personal loan is usually unsecured and repaid in instalments. Decide how much you need and compare the total cost before choosing a term.",
      stepsTitle: "How to prepare for an application",
      steps: ["Estimate the amount and monthly payment you can afford.", "Review your credit report and confirm the lender’s eligibility criteria.", "Gather the requested documents and review the lender’s written terms before accepting."],
    },
    rates: {
      copy: "Ask for the lender’s Key Facts Statement and check the APR and fee breakdown before accepting an offer.",
      rows: [
        ["Interest and APR", "Compare the annual rate, APR and total repayment for the same amount and tenure."],
        ["Processing charges", "Check the fee, applicable taxes and whether it is deducted before disbursal."],
        ["Prepayment and closure", "Check fees, limits and any minimum repayment period."],
        ["Late payment", "Review the charges and consequences of missing an instalment."],
      ],
      example: { amount: 500000, label: "₹5 lakh", rate: 10, tenures: [24, 36, 48, 60], unit: "months" },
    },
    eligibility: {
      copy: "Lenders commonly review income, employment or business history, existing repayments, and credit history. Requirements vary by lender.",
      documents: ["Identity and address proof requested by the lender", "Recent income proof, such as salary slips or income-tax returns", "Recent bank statements and employment or business information"],
      listTitle: "Common uses for a personal loan",
      list: ["Medical or other unexpected expenses", "Home improvements or a planned event", "Debt consolidation, after comparing total borrowing costs"],
    },
    faq: [
      ["How does a personal loan work?", "You receive an approved lump sum and repay it in scheduled instalments. For a fixed-rate loan, each instalment generally includes principal and interest."],
      ["How much can I borrow?", "The lender decides based on your income, existing obligations, credit profile, and its lending criteria. Use the EMI calculator to test what fits your budget."],
      ["What should I check besides the interest rate?", "Check the APR, processing charges, total repayment, late fees, and prepayment terms in the lender’s written disclosure."],
      ["Does using the calculator check my credit score?", "The public calculator uses the figures you enter and does not request a credit report."],
      ["Can I repay a personal loan early?", "Check whether your lender allows part-prepayment or full closure and whether it applies a fee or a minimum repayment period."],
    ],
    guides: [
      ["Estimate your monthly repayment", "Test different amounts and repayment terms to see how they affect interest.", calculatorPath("personal-loan-emi"), "%"],
      ["Understand your credit report", "Review payment history, balances and recent enquiries before applying.", "/marketplace/credit-score", "◉"],
      ["Estimate your borrowing budget", "Use your income and existing payments to estimate an affordable EMI.", calculatorPath("personal-loan-eligibility"), "✓"],
    ],
    bottom: ["Planning a personal loan?", "Estimate your EMI"],
  },

  "business-loan": {
    name: "Business loan",
    hero: {
      title: "Business loans that fit your cash flow",
      copy: "Estimate repayments against your monthly receipts, compare example terms, and get your business records ready before you apply.",
      chips: [["%", "EMI calculator"], ["↗", "Working capital and term loans"], ["✓", "Document checklist"]],
      example: { amount: 1000000, label: "₹10 lakh", rate: 16, months: 36 },
    },
    calculator: { slug: "business-loan-emi", presets: [5, 10, 25, 50, 100], start: { amount: 1000000, rate: 16, months: 36 } },
    offers: {
      fields: [["rate", "Annual interest", "%"], ["fee", "Processing fee", "%"], ["max", "Maximum amount", "lakh"], ["years", "Maximum tenure", "years"]],
      filters: ["fee"],
      list: [
        { id: "A", rate: 15.5, fee: 2, max: 50, years: 5 }, { id: "B", rate: 17, fee: 1.5, max: 30, years: 4 },
        { id: "C", rate: 14.25, fee: 2.5, max: 75, years: 5 }, { id: "D", rate: 19.5, fee: 1, max: 20, years: 3 },
        { id: "E", rate: 16.75, fee: 0, max: 15, years: 3 }, { id: "F", rate: 18, fee: 2, max: 40, years: 4 },
        { id: "G", rate: 21, fee: 1, max: 10, years: 2 },
      ],
    },
    how: {
      title: "How a business loan works",
      copy: "A business loan funds a specific need, such as stock, equipment or expansion, and is repaid in instalments from the business’s income. Unsecured loans rely on turnover, vintage and credit history; secured loans also take property or other assets as security.",
      stepsTitle: "How to prepare for an application",
      steps: ["Work out what the money is for, and separate one-time costs from recurring ones.", "Check that the EMI fits your slowest trading months, not only your best ones.", "Keep your bank statements, tax returns and GST filings current and consistent with each other."],
    },
    rates: {
      copy: "Business loan pricing depends on turnover, years in business, credit history, security and the lender’s policy. Compare written quotes for the same amount and tenure.",
      rows: [
        ["Interest and APR", "Compare the annual rate, the APR and the total repayment; check whether the rate is fixed or linked to a benchmark."],
        ["Processing and documentation charges", "Ask for every upfront charge in writing, including stamp duty and taxes."],
        ["Security and guarantees", "Check whether property, a personal guarantee or a credit guarantee cover is required, and what it costs."],
        ["Prepayment and foreclosure", "Check the charges for paying early and any lock-in period."],
      ],
      example: { amount: 1000000, label: "₹10 lakh", rate: 16, tenures: [12, 24, 36, 60], unit: "months" },
    },
    eligibility: {
      copy: "Lenders usually look at how long the business has operated, its turnover and profitability, banking behaviour, existing debt and the owners’ credit history. Requirements vary by lender and by loan type.",
      documents: ["KYC for the business and its owners or directors", "Business registration, such as Udyam, GST or partnership and company documents", "12 months of business bank statements", "Income-tax returns and financial statements for the last two years", "Details of existing loans and their repayments"],
      listTitle: "Common types of business finance",
      list: ["Term loans for equipment, renovation or expansion", "Working capital limits for stock and receivables", "Government-backed schemes such as Mudra, PMEGP and CGTMSE cover"],
    },
    faq: [
      ["What is the difference between a term loan and working capital finance?", "A term loan typically funds a specific expense and repays on a fixed schedule. Working capital finance can address recurring gaps between expenses and receipts."],
      ["Do business loans require collateral?", "It depends on the lender and the facility. Ask what security or guarantees apply and how they affect costs and terms."],
      ["How long does my business need to have operated?", "Many lenders look for a track record of one to three years of operations and filed returns. Newer businesses may need a scheme loan, a co-applicant or security."],
      ["Does GST registration matter?", "Where it applies, GST returns help a lender verify turnover. Keep them consistent with your bank statements and income-tax returns."],
      ["Does the EMI estimate include fees?", "The estimate uses the amount, interest rate and tenure you enter. Ask the lender for a written breakdown of fees and total repayment."],
    ],
    guides: [
      ["Estimate your monthly repayment", "Compare amounts and tenures against your monthly receipts.", calculatorPath("business-loan-emi"), "%"],
      ["Working capital loan", "Cover the gap between paying suppliers and collecting from customers.", loan("working-capital-loan"), "↗"],
      ["MSME loan", "See which records a lender may ask an MSME for.", loan("msme-loan"), "▤"],
    ],
    bottom: ["Planning a business loan?", "Estimate your EMI"],
  },

  "home-loan": {
    name: "Home loan",
    hero: {
      title: "Home loans, planned before you house-hunt",
      copy: "Work out an EMI you are comfortable with, see how much the bank may lend against the property, and prepare your documents early.",
      chips: [["%", "EMI calculator"], ["✓", "Eligibility estimate"], ["↘", "Prepayment planner"]],
      example: { amount: 5000000, label: "₹50 lakh", rate: 8.5, months: 240 },
    },
    calculator: { slug: "home-loan-emi", presets: [25, 50, 75, 100, 200], start: { amount: 5000000, rate: 8.5, months: 240 },
      extra: [calculatorPath("home-loan-eligibility"), "Estimate how much you could borrow"] },
    offers: {
      fields: [["rate", "Annual interest", "%"], ["fee", "Processing fee", "%"], ["max", "Maximum amount", "lakh"], ["years", "Maximum tenure", "years"]],
      filters: ["fee"],
      list: [
        { id: "A", rate: 8.4, fee: 0.5, max: 500, years: 30 }, { id: "B", rate: 8.75, fee: 0, max: 300, years: 30 },
        { id: "C", rate: 8.6, fee: 0.25, max: 1000, years: 25 }, { id: "D", rate: 9.25, fee: 0.5, max: 200, years: 30 },
        { id: "E", rate: 9.5, fee: 1, max: 150, years: 20 }, { id: "F", rate: 8.95, fee: 0.35, max: 400, years: 30 },
        { id: "G", rate: 10.1, fee: 1, max: 100, years: 20 },
      ],
    },
    how: {
      title: "How a home loan works",
      copy: "A home loan is secured by the property you buy or build. The bank lends a share of the property’s value and you pay the rest as a down payment, along with stamp duty and registration. Most home loans in India have a floating rate linked to an external benchmark, so the EMI or the tenure can change over time.",
      stepsTitle: "How to prepare",
      steps: ["Fix a budget that leaves room for the down payment, stamp duty, registration and furnishing.", "Check your credit report and clear any errors months before you apply.", "Have the seller’s title documents and approvals reviewed before you pay a large advance."],
    },
    rates: {
      copy: "Your rate depends on the benchmark, the lender’s spread, your credit profile and the loan-to-value ratio. Ask how the rate resets and whether a rate change alters your EMI or your tenure.",
      rows: [
        ["Interest rate and reset", "Check the benchmark, the spread over it, and how often the rate is reset."],
        ["Processing fee", "Compare the fee and taxes; some lenders run fee offers for a limited period."],
        ["Prepayment", "RBI rules do not allow prepayment charges on floating-rate home loans to individual borrowers; check the terms for fixed-rate loans."],
        ["Other costs", "Budget for legal and valuation charges, stamp duty on the loan agreement, and any property insurance the lender requires."],
      ],
      example: { amount: 5000000, label: "₹50 lakh", rate: 8.5, tenures: [120, 180, 240, 300], unit: "years" },
    },
    eligibility: {
      copy: "Lenders look at your income and its stability, age and remaining working years, existing EMIs, credit history and the property itself. Under RBI rules a bank can lend up to 90% of the property value for loans up to ₹30 lakh, 80% up to ₹75 lakh, and 75% above that.",
      documents: ["KYC for every applicant and co-applicant", "Salary slips and Form 16, or income-tax returns and financials if self-employed", "Six to twelve months of bank statements", "Sale agreement, title chain and approved building plan", "For under-construction homes, the builder’s approvals and payment schedule"],
      listTitle: "Common home loan needs",
      list: ["Buying a ready or under-construction home", "Building on your own plot or buying a plot", "Renovation, extension or a top-up on an existing loan", "Moving your loan to another lender for a lower rate"],
    },
    faq: [
      ["How much home loan can I get?", "It depends on your income, existing EMIs and the property’s value. Lenders usually keep all EMIs within a share of your net income, and RBI caps how much of the property value they can lend."],
      ["Should I add a co-applicant?", "Adding an earning co-applicant, such as a spouse, can raise the amount you qualify for. Every co-applicant’s credit history is also checked."],
      ["Fixed or floating rate?", "Floating rates move with the benchmark and carry no prepayment charge for individual borrowers; fixed rates give a steady EMI but may cost more and carry prepayment terms. Ask how long a fixed rate actually stays fixed."],
      ["Can I prepay my home loan?", "Yes. Part-prepayments reduce the outstanding principal; ask whether the lender reduces the EMI or the tenure. The prepayment calculator shows the interest you could save."],
      ["What happens when the benchmark rate changes?", "Your lender resets the rate at fixed intervals. Most extend the tenure first; you can usually ask to raise the EMI instead."],
    ],
    guides: [
      ["Estimate your eligibility", "See how income and existing EMIs affect the loan amount.", calculatorPath("home-loan-eligibility"), "✓"],
      ["Plan prepayments", "See how part-payments shorten your loan or reduce interest.", calculatorPath("home-loan-prepayment"), "↘"],
      ["Home loan balance transfer", "Compare savings after closure and processing costs.", loan("home-loan-balance-transfer"), "⇄"],
    ],
    bottom: ["Planning a home loan?", "Estimate your EMI"],
  },

  "loan-against-property": {
    name: "Loan against property",
    hero: {
      title: "Loan against property, with the costs in view",
      copy: "Borrow against a home or commercial property you own. Estimate the EMI, understand how the property is valued, and know what you are pledging.",
      chips: [["%", "EMI calculator"], ["▤", "Valuation and title"], ["✓", "Document checklist"]],
      example: { amount: 3000000, label: "₹30 lakh", rate: 10, months: 180 },
    },
    calculator: { slug: "loan-against-property-emi", presets: [10, 25, 50, 100, 200], start: { amount: 3000000, rate: 10, months: 180 } },
    offers: {
      fields: [["rate", "Annual interest", "%"], ["fee", "Processing fee", "%"], ["ltv", "Lends up to", "% of value"], ["years", "Maximum tenure", "years"]],
      filters: ["fee"],
      list: [
        { id: "A", rate: 9.5, fee: 1, ltv: 60, years: 15 }, { id: "B", rate: 10.25, fee: 0.5, ltv: 65, years: 15 },
        { id: "C", rate: 9.85, fee: 1, ltv: 70, years: 20 }, { id: "D", rate: 11.5, fee: 1.5, ltv: 60, years: 12 },
        { id: "E", rate: 12, fee: 0.75, ltv: 55, years: 10 }, { id: "F", rate: 10.75, fee: 1, ltv: 65, years: 15 },
      ],
    },
    how: {
      title: "How a loan against property works",
      copy: "You pledge a residential or commercial property you own and the lender lends a share of its assessed market value. Because the loan is secured, it usually costs less and runs longer than an unsecured loan, but the property is at risk if you do not repay.",
      stepsTitle: "Before you apply",
      steps: ["Decide how much you need, not the most you can get: interest runs on the full amount.", "Check that the title is clear and every owner can join the loan as a co-applicant.", "Ask how the property will be valued and what the lender will do with the original documents."],
    },
    rates: {
      copy: "Rates depend on the property type, its value, your income and the lender. Residential property often gets a lower rate than commercial property or land.",
      rows: [
        ["Interest rate", "Check whether the rate is floating and how it resets, and compare the total repayment."],
        ["Processing, legal and valuation charges", "Ask for all three in writing; valuation and legal checks are done on your property."],
        ["Prepayment and foreclosure", "Check the charges, which can differ for individual and business borrowers."],
        ["Document handling", "Ask how the original title documents are stored and how quickly they are returned after closure."],
      ],
      example: { amount: 3000000, label: "₹30 lakh", rate: 10, tenures: [60, 120, 180, 240], unit: "years" },
    },
    eligibility: {
      copy: "Lenders assess both your repayment capacity and the property: its market value, title, approvals and location. They usually lend only part of the assessed value, and every owner of the property generally joins the loan.",
      documents: ["KYC for every applicant and property owner", "Income proof: salary slips and Form 16, or income-tax returns and financials", "Twelve months of bank statements", "The property’s title deeds, previous chain of documents and tax receipts", "Approved building plan and occupancy or completion certificate, where applicable"],
      listTitle: "Common uses",
      list: ["Business expansion or working capital", "Large planned expenses such as education or a wedding", "Consolidating costlier loans into one secured loan, after comparing total cost"],
    },
    faq: [
      ["How much can I borrow against my property?", "Lenders usually lend a portion of the assessed market value, commonly well below its full value, and also check that your income supports the EMI."],
      ["Can I use a property that is still on a home loan?", "Some lenders allow it by taking over the existing loan and adding a top-up. Ask the current and new lender how the outstanding balance is handled."],
      ["Does the property need to be in my name?", "Yes, or in the name of a co-applicant. Every owner of the property is usually required to join the loan."],
      ["Is a commercial property treated differently?", "Often yes: lenders may lend a smaller share of its value and charge a different rate than for a self-occupied home."],
      ["What happens if I miss payments?", "The lender can take recovery action against the pledged property. Borrow an amount whose EMI you can keep paying through a lean period."],
    ],
    guides: [
      ["Estimate your monthly repayment", "Compare tenures for the amount you need.", calculatorPath("loan-against-property-emi"), "%"],
      ["Gold loan", "A shorter secured option against gold jewellery.", loan("gold-loan"), "◈"],
      ["Understand your credit report", "Check it before the lender does.", "/marketplace/credit-score", "◉"],
    ],
    bottom: ["Planning to borrow against property?", "Estimate your EMI"],
  },
};
