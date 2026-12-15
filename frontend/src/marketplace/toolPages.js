// The Tools section (/marketplace/tools): one public page for each tool in 9paisa Tools (the signed-in Tools page,
// frontend/src/components/ToolsPage.jsx). Calculators work on the page; the checks open in the signed-in app.
// Plain JS only (seo.js loads it in Node).
export const toolPath = (slug) => slug ? `/marketplace/tools/${slug}` : "/marketplace/tools";

/** Where a tool opens in the signed-in app (#/tools/<id>). */
export const toolAppHref = (appId) => `/copilot#/tools/${appId}`;

export const toolGroups = ["Loan calculators", "Credit report", "Personal loan checks"];

export const toolPages = [
  {
    slug: "emi-calculator", appId: "emi", group: "Loan calculators", name: "EMI Calculator", icon: "₹", calculator: "emi",
    seoTitle: "EMI Calculator: EMI, interest and schedule",
    summary: "The monthly EMI, total interest and the repayment schedule for any loan.",
    intro: "An EMI (equated monthly instalment) repays the loan and its interest in equal monthly amounts. Early EMIs are mostly interest; later ones are mostly principal. Change the amount, rate or tenure to see how the EMI and the total interest move.",
    formula: "EMI = P × r × (1 + r)^n ÷ ((1 + r)^n − 1), where P is the loan amount, r the monthly rate and n the number of months.",
    steps: [
      "Enter the loan amount, the yearly interest rate and the tenure in years or months.",
      "Read the EMI, the total interest and the total you repay.",
      "In 9paisa Tools, open the month-by-month schedule, add part-prepayments and download the result as a PDF.",
    ],
    gets: ["Monthly EMI", "Total interest and total repayment", "Principal and interest split", "Month-by-month schedule with part-prepayments (in the app)"],
    faq: [
      ["Does a longer tenure lower the cost of a loan?", "It lowers the EMI but raises the total interest, because the balance is outstanding for longer. Choose the shortest tenure whose EMI fits comfortably in your budget."],
      ["Is the EMI the same for a floating-rate loan?", "When the rate changes, the lender usually changes the tenure first and keeps the EMI the same, or changes the EMI if the tenure cannot stretch. The calculator shows the EMI at today's rate."],
      ["Does the EMI include processing fees or insurance?", "No. Fees, insurance and GST are charged separately. Add them to the cost when you compare offers."],
    ],
  },
  {
    slug: "foir-calculator", appId: "foir", group: "Loan calculators", name: "FOIR Calculator", icon: "%", calculator: "foir",
    seoTitle: "FOIR Calculator: EMI burden on your income",
    summary: "How much of the monthly income goes to EMIs, before and after the new loan.",
    intro: "FOIR (fixed obligations to income ratio) is the share of monthly income already committed to EMIs. Lenders use it to decide how much more EMI an applicant can carry. Many salaried loans are approved up to roughly 50% to 65% FOIR, depending on the lender and the income level.",
    formula: "FOIR = (Existing EMIs + EMI of the new loan) ÷ Net monthly income × 100.",
    steps: [
      "Enter the net monthly income (take-home for salaried applicants).",
      "Add the EMIs already running and the EMI of the loan being applied for.",
      "Compare the FOIR with the limit the lender uses. In 9paisa Tools you can list each EMI by name.",
    ],
    gets: ["FOIR before and after the new loan", "EMI room left at a chosen FOIR limit", "Each existing EMI listed by name (in the app)"],
    faq: [
      ["Which obligations count in FOIR?", "Running loan EMIs nearly always count. Many lenders also count a share of credit card outstanding, and some count rent or EMIs of loans you have guaranteed. Ask the lender which ones it includes."],
      ["Is FOIR worked out on gross or net income?", "Most lenders use net (take-home) income for salaried applicants. Some use gross income, and then the ratio is often called DBR. The same EMIs give a lower ratio on gross income."],
      ["How can I bring my FOIR down?", "Close small loans before you apply, pay down card balances, add an earning co-applicant or choose a longer tenure so the new EMI is lower."],
    ],
  },
  {
    slug: "ltv-calculator", appId: "ltv", group: "Loan calculators", name: "LTV Calculator", icon: "⌂", calculator: "ltv",
    seoTitle: "LTV Calculator: loan to property value",
    summary: "The loan as a share of the property value, and the most a lender could fund.",
    intro: "LTV (loan to value) compares the loan with the value of the property or asset that secures it. RBI caps home loan LTV by loan size (up to 90% for loans up to ₹30 lakh, 80% up to ₹75 lakh and 75% above that), and each lender sets its own limit within these caps.",
    formula: "LTV = Loan amount ÷ Property value × 100. The value can be the valuer's market value, the agreement value or the lower of the two.",
    steps: [
      "Enter the loan amount and the property value the lender will use.",
      "Read the LTV and compare it with the lender's limit.",
      "In 9paisa Tools, choose market value, agreement value or the lower of the two.",
    ],
    gets: ["LTV as a percentage", "The own contribution needed", "Market value, agreement value or the lower of the two (in the app)"],
    faq: [
      ["Which value do lenders use for LTV?", "Home loan lenders usually take the lower of the valuer's market value and the agreement value. For a loan against property, it is usually the valuer's market value."],
      ["Are stamp duty and registration part of the property value?", "Usually not. RBI does not allow stamp duty, registration and other document charges to be counted in the property cost for LTV on most home loans, so plan to pay them yourself."],
      ["What LTV is common for a loan against property?", "Many lenders fund about 50% to 70% of the market value for a loan against property, lower for commercial or special-use property."],
    ],
  },
  {
    slug: "dscr-calculator", appId: "dscr", group: "Loan calculators", name: "DSCR Calculator", icon: "↗", calculator: "dscr",
    seoTitle: "DSCR Calculator for business loans",
    summary: "Whether a business earns enough to cover its loan repayments.",
    intro: "DSCR (debt service coverage ratio) compares the cash a business has for repaying loans with the principal and interest due in the year. A DSCR of 1 means it just covers the repayments. Many lenders look for 1.25 or more for term loans.",
    formula: "DSCR = (Profit after tax + Depreciation + Interest) ÷ (Principal + Interest due in the year).",
    steps: [
      "Take the profit after tax, depreciation and interest from the latest financials.",
      "Add up the principal and interest due in the year on all term loans, including the new one.",
      "Read the DSCR. In 9paisa Tools you can also work out the cash flow a loan needs at a DSCR floor.",
    ],
    gets: ["DSCR from the financials", "Cash available for debt service", "Cash flow needed at a DSCR floor (in the app)"],
    faq: [
      ["What is a good DSCR?", "Above 1.25 is usually comfortable for a term loan. Between 1 and 1.25 a lender may ask for more security or a lower amount. Below 1 the business does not earn enough to repay from its operations."],
      ["Why are depreciation and interest added back?", "Depreciation is a cost that does not use cash, and interest is part of the repayment being covered, so both are added back to profit to find the cash available for debt service."],
      ["Do lenders use one year or several?", "For a new term loan, lenders usually look at the past two or three years and project DSCR over the whole loan tenure, then check the average and the lowest year."],
    ],
  },
  {
    slug: "cibil-check", appId: "cibil", group: "Credit report", name: "CIBIL Check", icon: "◎",
    seoTitle: "CIBIL Check in 9paisa Tools: credit report",
    summary: "A credit report pulled with the person's OTP consent, read the way lenders read it.",
    intro: "CIBIL Check in 9paisa Tools pulls a credit bureau report inside a signed-in 9paisa account. The person whose report it is gives consent with an OTP on their mobile, and the check costs ₹100 + GST. The report shows the score, the accounts, late payments and the points a lender is likely to notice.",
    steps: [
      "Sign in and open CIBIL Check in Tools.",
      "Enter the name and date of birth as on the PAN, the PAN and the mobile number.",
      "The person gets an OTP on that mobile and gives consent.",
      "Pay ₹100 + GST. The report is pulled once the payment is confirmed.",
    ],
    gets: ["Credit score", "Accounts, balances and late payments", "Enquiries", "What lenders will notice, in plain language", "GST invoice for the payment"],
    faq: [
      ["Is the payment refunded if no report is found?", "Yes. If the bureau has no record for the details or the bureau does not answer, the full amount is refunded."],
      ["Can I check someone else's report?", "Only with their consent. The OTP goes to their mobile, and the report is pulled only after they share it."],
      ["Does a CIBIL Check lower the score?", "Checking your own report is a soft enquiry and does not affect the score. Hard enquiries come from lenders when you apply for credit."],
      ["How long is the report kept?", "The report is deleted after the retention period shown in the tool."],
    ],
  },
  {
    slug: "company-category-check", appId: "company", group: "Personal loan checks", name: "Company Category Check", icon: "▦",
    seoTitle: "Company Category Check for personal loans",
    summary: "An employer's category with each lender, and that lender's minimum salary.",
    intro: "Personal loan lenders group employers into categories (for example CAT A, CAT B or Super A). The category decides the minimum salary, the rate and sometimes the loan amount. Company Category Check looks up an employer in each lender's company list loaded in 9paisa.",
    steps: [
      "Sign in and open Company Category Check in Tools.",
      "Type the employer's name, and the monthly take-home salary if you want it compared.",
      "See the category with each lender, the lender's minimum salary and whether the salary meets it.",
    ],
    gets: ["The employer's category with each lender", "Each lender's minimum salary for that category", "Salary meets or falls below the minimum", "Spelling suggestions for the company name"],
    faq: [
      ["Which lenders' lists are used?", "Only company lists that 9paisa has checked and approved. A lender with no list loaded is shown as not loaded."],
      ["What if the company is not in a lender's list?", "It means the company is not in the list loaded in the app. The lender may still consider it under its own rules, often with a higher salary requirement."],
      ["Is the salary stored?", "No. The salary is compared on the page and not stored."],
    ],
  },
  {
    slug: "bank-pincode-list", appId: "pincode", group: "Personal loan checks", name: "Bank-wise PIN Code List", icon: "⌖",
    seoTitle: "Bank-wise PIN Code List for personal loans",
    summary: "Which lenders serve a PIN code, which mark it a negative area and which have no list.",
    intro: "Lenders lend only in the areas they serve and avoid areas on their negative list. Bank-wise PIN Code List checks a PIN code against each lender's PIN lists loaded in 9paisa, or lists one lender's PIN codes for a city, district or PIN prefix.",
    steps: [
      "Sign in and open Bank-wise PIN Code List in Tools.",
      "Type a PIN code to see how each lender lists it, or pick a lender to see its PIN codes for a city or district.",
      "Check the list date before you rely on it.",
    ],
    gets: ["Serviceable, negative or not in the list, by lender", "Branch or area where the list gives one", "One lender's PIN codes for a city, district or PIN prefix", "The date of each list"],
    faq: [
      ["Does a PIN missing from a list mean the lender will not lend there?", "No. It means the PIN is not in that lender's list loaded in the app. Ask the lender before you decide."],
      ["How current are the lists?", "Each result shows the date of the list it came from. Lenders change their lists, so confirm with the lender for a live case."],
      ["Which loans do the lists cover?", "Mainly personal loans. Where a lender's list covers another loan type, you can choose it in the tool."],
    ],
  },
];
