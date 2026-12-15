// The Marketplace's top-level pages (/marketplace/<slug>), shared by the page, the menu, search and seo.js.
export const products = [
  { slug: "personal-loan", name: "Personal Loan", icon: "₹", category: "Loans", description: "Plan for a large expense or consolidate existing debt.", details: "Compare the annual interest rate, processing fee and repayment term. Longer terms can reduce the monthly payment while increasing total interest." },
  { slug: "business-loan", name: "Business Loan", icon: "↗", category: "Loans", description: "Explore financing for working capital or expansion.", details: "Match the repayment schedule to your business cash flow. Lenders may review turnover, business vintage and recent bank statements." },
  { slug: "home-loan", name: "Home Loan", icon: "⌂", category: "Loans", description: "Plan financing for buying or building a home.", details: "Budget for your down payment, registration costs and changes to floating rates. Check whether your lender finances construction in stages." },
  { slug: "loan-against-property", name: "Loan Against Property", icon: "▤", category: "Loans", description: "Understand borrowing against an owned property.", details: "The lender values your property and checks title documents before assessing the loan amount. Review the cost and obligations of secured borrowing." },
  { slug: "credit-score", name: "Credit Score", icon: "◎", category: "Credit", description: "Understand credit reports and how lenders use them.", details: "Review repayment history, outstanding balances and recent enquiries. If an entry looks incorrect, contact the bureau and the lender that reported it." },
  { slug: "loan-health", name: "Credit Health", icon: "✓", category: "Credit", description: "Check loan readiness, EMI burden and what to do after a rejection.", details: "Free checks and guides for before you apply, after a rejection and while loans are running. Nothing you enter leaves the page." },
  { slug: "emi-calculator", name: "EMI Calculator", icon: "%", category: "Tools", description: "Estimate monthly payments and total interest.", details: "Enter a loan amount, annual interest rate and repayment period to estimate monthly payments." },
  { slug: "tools", name: "Tools", icon: "▣", category: "Tools", description: "EMI, FOIR, LTV and DSCR calculators, CIBIL Check and lender list checks.", details: "Loan calculators that work on the page, and checks that open in your 9paisa account." },
  { slug: "learn", name: "Learn & Resources", icon: "✎", category: "Resources", description: "Short guides on loans, credit, planning and safety.", details: "Practical guides on loans, credit and planning." },
];

export const productUrl = (slug) => `/marketplace/${slug}`;
